"""Graph, consent, action ownership and persistence without a physical desktop."""
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock,patch
from dataclasses import replace

from core import Frame,Halt
import exploration as ex
import explore_port as native
from explore_ui import Practice,Task,format_map
from windows_runtime import WindowsPilot
from test_pilot import drain


class Fast(Practice):
    def __init__(self):
        self.clicks=[]
        self.returns=[]

    def follow(self,scene,name,manual):
        self.clicks.append(name)
        return self.see(name),'owned' if name=='设置' else 'same'

    def restore(self,child,parent):
        self.returns.append(parent.name)
        return super().restore(child,parent)


class ExploreTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env=patch.dict(os.environ,LOCALAPPDATA=folder.name)
        env.start()
        self.addCleanup(env.stop)
        self.path=ex.path_for('practice.exe')
        self.j=ex.Journal('practice.exe',self.path)
        self.p=Fast()

    def engine(self,**kwargs):
        return ex.Explorer(self.p,self.j,lambda *a:None,lambda:None,**kwargs)

    def test_read_only_and_reversible_walk(self):
        self.engine().run(True)
        self.assertEqual(self.p.clicks,[])
        self.assertEqual(list(ex.catalog()),[])
        self.engine().run()
        self.assertEqual(self.p.clicks,['电影','分类','设置','快捷键'])
        self.assertEqual(self.p.returns,['电影','首页','设置','首页'])
        self.assertEqual(len(list(ex.catalog())),4)
        self.assertIn('禁止 1',format_map(self.j))
        self.assertFalse(list(self.path.parent.glob('*.png')))

    def test_resume_and_incremental_refresh(self):
        self.engine(limit=1).run()
        self.assertEqual(self.p.clicks,['电影'])
        self.j=ex.Journal('practice.exe',self.path)
        self.engine().run()
        self.assertEqual(len(list(ex.catalog())),4)
        self.p.clicks.clear()
        self.engine().run()
        self.assertEqual(self.p.clicks,[])
        self.engine(refresh=True).run()
        self.assertEqual(len(self.p.clicks),4)

    def test_no_retry_after_interruption(self):
        with patch.object(self.p,'follow',side_effect=Halt('F8')):
            with self.assertRaises(Halt):
                self.engine().run()
        self.j=ex.Journal('practice.exe',self.path)
        self.engine().run()
        self.assertNotIn('电影',self.p.clicks)
        self.assertIn('待复核',format_map(self.j))

    def test_no_retry_on_temporary_omission_or_box_drift(self):
        with patch.object(self.p,'follow',side_effect=Halt('F8')):
            with self.assertRaises(Halt):
                self.engine().run()
        missing=self.p.see()
        del missing.items['电影']
        self.j.register(missing)
        moved=self.p.see()
        moved.items['电影']['box']=[60,10,140,42]
        self.assertEqual(self.j.register(moved)['电影']['status'],'待复核')
        self.engine().run()
        self.assertNotIn('电影',self.p.clicks)

    def test_tiny_model_drift_preserves_verified_word(self):
        self.engine().run()
        moved=self.p.see()
        moved.items['电影']['box']=[22,11,101,41]
        self.assertEqual(self.j.register(moved)['电影']['status'],'已验证')
        self.assertEqual(len(list(ex.catalog())),4)

    def test_restoration_stops_on_wrong_window(self):
        wrong=replace(self.p.see(),window=5)
        with patch.object(self.p,'restore',return_value=(wrong,{})),self.assertRaises(Halt):
            self.engine(depth=1).run()
        self.assertEqual(self.p.clicks,['电影'])
        self.assertEqual(list(ex.catalog()),[])

    def test_same_page_does_not_loop(self):
        with patch.object(self.p,'follow',return_value=(self.p.see(),'same')),self.assertRaises(Halt):
            self.engine().run()
        self.assertIn('待复核',format_map(self.j))

    def test_readonly_on_unknown_and_human_demo(self):
        s=self.p.see()
        s.labels.pop('电影')
        self.assertEqual(ex.policy(s,'电影'),'待协助')
        self.assertEqual(ex.policy(s,'购买'),'禁止')
        self.assertEqual(ex.policy(s,'影片列表'),'仅记录')
        original=self.p.see
        with patch.object(self.p,'see',side_effect=lambda name='首页':s if name=='首页' else original(name)), \
             patch.object(self.p,'offer',return_value=True):
            self.p.last_point=[19,42]
            self.engine(depth=1).run()
        self.assertIn('演示',format_map(self.j))
        self.assertNotIn('电影',[title for key,title,word in ex.catalog()])
        self.assertEqual(self.j.data['pages'][s.key]['items']['电影']['demo_point'],[19,42])

    def test_untrusted_screen_and_duplicate_controls(self):
        f=Frame('fresh',(0,0,80,60),bytes(80*60*3),0)
        item=lambda n,k='nav':dict(name=n,kind=k,box=[1,1,40,20])
        reply=dict(frame_id='fresh',page='首页',marker='首页',blocked=False,
            items=[item('支付'),item('电影'),item('电影'),item('内容A','dynamic'),item('内容B','dynamic')])
        items=ex.parse(f,reply)[2]
        self.assertEqual(len(items),3)
        self.assertEqual(items['支付']['kind'],'risk')
        self.assertEqual(items['电影']['kind'],'risk')
        for change in (dict(frame_id='old'),dict(blocked=True),dict(items=[item('设置','execute')]),
                       dict(items=[dict(item('电影'),box=[1,1,81,20])])):
            with self.assertRaises(Halt):
                ex.parse(f,reply|change)

    def test_concurrent_writers(self):
        self.engine().run(True)
        old=ex.Journal('practice.exe',self.path)
        self.engine().run()
        with self.assertRaises(Halt):
            old.save()

    def test_windows_are_owned(self):
        w=MagicMock()
        w.foreground.return_value=5
        w.pid.return_value=10
        w.process_windows.return_value={1,5}
        w.get_window.side_effect=lambda h,k:1 if h==5 else 0
        self.assertEqual(native.transition(w,10,1,{1},0),(5,'owned'))
        w.process_windows.return_value={1,5,6}
        with self.assertRaises(Halt):
            native.transition(w,10,1,{1},0)
        w.pid.return_value=11
        with self.assertRaises(Halt):
            native.transition(w,10,1,{1},0)

    def test_queue_cancellation(self):
        task=Task(None,None,None,10,3,False,True,False)
        task.stop.set()
        task.work()
        self.assertEqual(task.events.get_nowait()[0],'done')

    def test_preview_and_one_shot_replay(self):
        self.engine().run()
        api=WindowsPilot(MagicMock())
        target=(42,100,'模拟')
        api.win.listing.return_value=([target],['窗口'])
        api.list_windows()
        key=next(k for k,n,r in ex.catalog() if n=='电影')
        self.assertEqual(len(api.list_skills('practice.exe')),4)
        with patch.object(api,'describe_window',return_value=('practice.exe','Main','模拟')), \
             patch.object(api,'_start',return_value=1) as start:
            plan=api.preview_skill(target,key)
            self.assertIn('电影片库',plan['preview'])
            with self.assertRaises(ValueError):
                api.execute_skill(plan['ticket'])
            start.assert_not_called()
            plan=api.preview_skill(target,key)
            api.execute_skill(plan['ticket'],confirmed=True)
            self.assertEqual(start.call_args.args[0],'explored')
            with self.assertRaises(ValueError):
                api.execute_skill(plan['ticket'],confirmed=True)
            start.assert_called_once()
        with self.assertRaises(ValueError):
            api.book.export('practice.exe',[key])
        api.book.remove(key,confirmed=True)
        self.assertNotIn(key,[k for k,n,r in ex.catalog()])

    def test_drift_on_replay_blocks_before_input(self):
        self.engine().run()
        route=next(r for _,n,r in ex.catalog() if n=='电影')
        api=MagicMock()
        api.win.window_class.return_value='Main'
        with patch.object(native,'executable',return_value='practice.exe'), \
             patch.object(native,'read_labels',return_value=({'精选':[1,1,50,20],'电影':[300,3,350,20]},{})), \
             self.assertRaises(Halt):
            native.replay(api,route)
        api.desk.perform.assert_not_called()

    def test_local_replay_and_unverified_result(self):
        self.engine().run()
        route=next(r for _,n,r in ex.catalog() if n=='电影')
        api=MagicMock()
        api.win.window_class.return_value='Main'
        api.cancel.wait.return_value=False
        for labels in ({'电影片库':[]},{}):
            with patch.object(native,'executable',return_value='practice.exe'), \
                 patch.object(native,'read_labels',side_effect=[(self.p.see().labels,{}),(labels,{})]), \
                 patch.object(native,'guarded_click') as click,patch.object(native,'transition',return_value=(1,'same')):
                if labels:
                    self.assertIn('核实',native.replay(api,route)[2])
                else:
                    with self.assertRaises(Halt):
                        native.replay(api,route)
                click.assert_called_once()

    def test_no_remote_call_without_model(self):
        w=MagicMock()
        api=MagicMock(win=w)
        api.describe_window.return_value=('practice.exe','Main','首页')
        w.pid.return_value=7
        w.visible.return_value=True
        w.cloaked.return_value=w.minimized.return_value=False
        w.window_title.return_value='首页'
        w.Desktop.return_value.capture.return_value=Frame('old',(0,0,80,60),bytes(80*60*3),0)
        port=native.Windows(api,(1,7,'首页'),None,lambda:None,lambda:False)
        with patch.object(native,'executable',return_value='practice.exe'), \
             patch.object(native,'read_labels',return_value=({'电影':[2,5,40,25]},{})), \
             patch('urllib.request.build_opener') as http:
            self.assertIn('电影',port.see().items)
            http.assert_not_called()
