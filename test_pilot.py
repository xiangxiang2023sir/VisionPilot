"""Exercise the public API, including asynchronous dispatch, without an OS desktop."""
import ast
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from core import Frame, Halt
from demo import DemoPilot
from windows_runtime import WindowsPilot

ROOT = Path(__file__).parent
CALC = 'profile/Calculator/'
NOTE = 'profile/Notepad/'


def drain(api):
    events = []
    end = time.monotonic()+6
    while api.get_status()['busy']:
        events.extend(api.poll())
        if time.monotonic()>end:
            raise AssertionError('missing terminal event')
        time.sleep(.002)
    return events


class APIContract(unittest.TestCase):
    def setUp(self):
        self.api = DemoPilot()
        self.calc, self.note, self.lab = [r['target'] for r in self.api.list_windows()]
        self.rows = self.api.list_actions()

    def preview(self):
        return self.api.preview(self.calc,CALC+'W004')

    def lesson(self, **opts):
        methods = [{'action':'HOTKEY','focus':'non_edit','sequence':[['ESC'],['7']]}]
        return self.api.preview_lesson(self.calc,'写入 7','计算器',methods,**opts)

    def run_action(self,target,key,value=''):
        p = self.api.preview(target,key,value)
        self.api.execute(p['ticket'],confirmed=True)
        events = drain(self.api)
        self.assertEqual(events[-1][0],'profile')
        return self.api.get_status()['result']

    def test_catalog_separate_same_workflow_id(self):
        self.assertEqual(len(self.rows),10)
        self.assertEqual(len(set(a['id'] for a in self.rows)),10)
        apps = self.api.list_apps()
        self.assertEqual(sorted(len(a['actions']) for a in apps),[2,3,5])
        json.dumps([apps,self.rows,self.preview(),self.api.get_status()])

    def test_declined_preview_cannot_be_reused(self):
        ticket = self.preview()['ticket']
        for confirmed in (False,True):
            with self.assertRaises(Halt):
                self.api.execute(ticket,confirmed=confirmed)
        self.assertEqual(self.api.get_status()['job'],0)

    def test_refresh_and_new_preview_invalidate_ticket(self):
        for update in (self.api.list_actions,self.api.list_windows,self.preview):
            ticket = self.preview()['ticket']
            update()
            with self.assertRaises(Halt):
                self.api.execute(ticket,confirmed=True)

    def test_preview_data_does_not_change_plan(self):
        plan = self.preview()
        plan.update(name='x', preview='x', target=self.note)
        job = self.api.execute(plan['ticket'],confirmed=True)
        with self.assertRaises(Halt):
            self.api.capture(self.note)
        events = drain(self.api)
        self.assertEqual(events[-1][1][0].status,'SUCCESS')
        self.assertEqual(self.api.number,'3')
        self.assertEqual(self.api.get_status()['job'],job)
        with self.assertRaises(Halt):
            self.api.execute(plan['ticket'],confirmed=True)
        logs = self.api.get_logs()
        self.assertTrue(any('HOTKEY' in row['message'] for row in logs))
        logs[0]['message'] = 'tampered'
        self.assertNotEqual(self.api.get_logs()[0]['message'],'tampered')

    def test_thread_affinity_and_stop(self):
        errors = []
        def other_thread():
            try:
                self.api.capture(self.calc)
            except Halt as exc:
                errors.append(str(exc))
            self.api.stop()
        self.api.execute(self.preview()['ticket'],confirmed=True)
        t = threading.Thread(target=other_thread)
        t.start()
        t.join()
        self.assertTrue(errors)
        self.assertTrue(self.api.get_status()['stopping'])
        drain(self.api)
        self.assertIn(self.api.get_status()['result']['status'],('STOPPED','PENDING'))
        self.assertFalse(self.api.busy)

    def test_no_fake_target_or_wrong_application(self):
        with self.assertRaises(Halt):
            self.api.capture((1234,5678,'计算器'))
        result = self.run_action(self.note,CALC+'W001')
        self.assertFalse(result['executed'])
        self.assertEqual(result['status'],'NEED_LEARNING')

    def test_notepad_goals(self):
        self.assertEqual(self.run_action(self.note,NOTE+'W001','三体')['status'],'SUCCESS')
        self.assertEqual(self.run_action(self.note,NOTE+'W001','三体')['status'],'ALREADY_DONE')
        self.assertEqual(self.run_action(self.note,NOTE+'W002')['status'],'SUCCESS')
        self.assertEqual(self.api.text,'三体')
        self.assertTrue(self.api.selected)

    def test_demo_isolation_and_delete(self):
        with patch('lessons.root',side_effect=AssertionError),patch('lessons.save',side_effect=AssertionError):
            draft = self.lesson()
            saved = self.api.teach(draft['ticket'],confirmed=True)
            self.assertIsNone(saved['job'])
            self.assertEqual(self.api.number,'3')
            self.assertEqual(self.api.list_actions()[-1]['id'],saved['id'])
            self.assertEqual(len(DemoPilot().list_actions()),10)
            with self.assertRaises(Halt):
                self.api.delete_lesson(saved['id'])
            with self.assertRaises(Halt):
                self.api.delete_lesson(CALC+'W001',confirmed=True)
            self.api.delete_lesson(saved['id'],confirmed=True)
            self.assertEqual(len(self.api.list_actions()),10)

    def test_save_and_execute_once(self):
        ticket = self.lesson(verify='integer',result_id='CalculatorResults',expected='7')['ticket']
        self.assertEqual(self.api.teach(ticket,confirmed=True,run=True)['job'],1)
        drain(self.api)
        self.assertEqual(self.api.number,'7')
        self.assertTrue(self.api.get_status()['result']['verified'])
        with self.assertRaises(Halt):
            self.api.teach(ticket,confirmed=True,run=True)

    def test_separate_preview_types(self):
        with self.assertRaises(Halt):
            self.api.execute(self.lesson()['ticket'],confirmed=True)
        with self.assertRaises(Halt):
            self.api.teach(self.preview()['ticket'],confirmed=True)
        self.assertFalse(self.api.lessons)

    def test_pending_manual_image_is_not_an_input_source(self):
        self.api.teach(self.lesson()['ticket'],confirmed=True,run=True)
        kind,(result,frame) = drain(self.api)[-1]
        self.assertEqual((kind,result.status),('profile','PENDING'))
        self.assertIsNotNone(frame)
        with self.assertRaises(Halt):
            self.api.anchor(self.calc,frame,(1,1,2,2))

    def test_demo_capture_and_stale_images(self):
        self.api.capture(self.calc)
        frame = drain(self.api)[-1][1][0]
        self.assertTrue(frame.png().startswith(b'\x89PNG'))
        box = (250,110,251,111)
        self.assertEqual(self.api.anchor(self.calc,frame,box)['x'],250)
        self.assertEqual(self.api.list_controls(self.calc,frame.pos(box))[-1],'num2Button')
        with self.assertRaises(Halt):
            self.api.anchor(self.note,frame,box)
        self.api.list_windows()
        with self.assertRaises(Halt):
            self.api.anchor(self.calc,frame,box)

    def test_demo_never_imports_live_or_ui_modules(self):
        code = """import sys, demo
api = demo.DemoPilot()
api.list_apps()
assert not {'desktop','windows_runtime','tkinter','vision','windows_port'}.intersection(sys.modules)
"""
        subprocess.run([sys.executable,'-c',code],cwd=ROOT,check=True)
        with self.assertRaises(Halt):
            self.api.open_app('app.exe',confirmed=True)
        with self.assertRaises(Halt):
            self.api.operate('play',self.calc,confirmed=True)
        self.assertEqual(self.api.record_chord([],38,4,'a'),['CTRL','A'])

    def test_ui_modules_do_not_call_native_adapters(self):
        for name in ('main.py','profile_ui.py','teach_ui.py','trial.py'):
            tree = ast.parse((ROOT/name).read_text(encoding='utf8'))
            modules = set()
            for node in ast.walk(tree):
                if isinstance(node,ast.Import):
                    modules.update(i.name for i in node.names)
                elif isinstance(node,ast.ImportFrom):
                    modules.add(node.module)
            self.assertFalse(modules.intersection({'desktop','subprocess','ctypes','engine','profiles',
                'windows_port','windows_runtime','lessons','playback','vision','hotkeys'}),name)


class LiveAdapterContract(unittest.TestCase):
    def setUp(self):
        self.win = w = MagicMock()
        self.target = (10,100,'计算器')
        w.listing.return_value = ([self.target],['计算器'])
        w.pid.return_value = 100
        w.pressed.return_value = False
        w.visible.return_value = True
        w.minimized.return_value = False
        w.Desktop.return_value.active = False
        self.api = WindowsPilot(w)
        self.api.list_windows()

    def test_route_observation_compiles_owned_window_and_saves_without_input(self):
        w=self.win
        w.GW_OWNER=4
        w.Desktop.return_value.hwnd=10
        w.Desktop.return_value.proc=100
        w.cloaked.return_value=False
        w.window_class.side_effect=lambda hwnd:'Lab' if hwnd==10 else 'Dialog'
        w.window_title.side_effect=lambda hwnd:'计算器' if hwnd==10 else '关于计算器'
        w.box_of.side_effect=lambda hwnd:(0,0,450,300) if hwnd==10 else (20,20,220,180)
        w.get_window.side_effect=lambda hwnd,flag:0 if hwnd==10 else 10
        w.foreground.return_value=10
        w.process_windows.return_value={10}
        method=dict(action='HOTKEY',focus='non_edit',sequence=[['F2']])
        with patch('windows_runtime.executable',return_value='Calculator.exe'), \
                patch('lessons.save',return_value=Path('test.json')) as save:
            token=self.api.begin_route_observation(self.target,'打开关于',method)
            method['sequence'][0][0]='F4'
            w.foreground.return_value=20
            w.process_windows.return_value={10,20}
            preview=self.api.finish_route_observation(token)
            self.assertIn('HOTKEY  F2',preview['preview'])
            self.assertIn('新弹窗',preview['preview'])
            self.assertIn('关于计算器',preview['preview'])
            save.assert_not_called()
            w.foreground.return_value=10
            w.process_windows.return_value={10}
            saved=self.api.teach(preview['ticket'],confirmed=True)
            self.assertEqual(saved['id'],'lesson/test/W1')
            self.assertIsNone(saved['job'])
            steps=save.call_args.args[0]['workflows']['W1']['steps']
            self.assertEqual(steps[-1],dict(step=20,action='TRANSITION',via='owned',page='P2'))
            with self.assertRaises(Halt):
                self.api.finish_route_observation(token)
        w.Desktop.return_value.perform.assert_not_called()
        w.activate.assert_not_called()

    def test_route_observation_rejects_preexisting_window_and_new_ambiguous_windows(self):
        w=self.win
        w.GW_OWNER=4
        w.Desktop.return_value.hwnd=10
        w.Desktop.return_value.proc=100
        w.cloaked.return_value=False
        w.window_class.return_value='Lab'
        w.window_title.side_effect=lambda hwnd:'计算器' if hwnd==10 else '详情'
        w.box_of.return_value=(0,0,450,300)
        w.get_window.return_value=0
        method=dict(action='HOTKEY',focus='non_edit',sequence=[['F2']])
        with patch('windows_runtime.executable',return_value='Calculator.exe'):
            for before,after in (({10,20},{10,20}),({10},{10,20,30})):
                with self.subTest(before=before,after=after):
                    w.foreground.return_value=10
                    w.process_windows.return_value=before
                    token=self.api.begin_route_observation(self.target,'打开详情',method)
                    w.foreground.return_value=20
                    w.process_windows.return_value=after
                    with self.assertRaisesRegex(Halt,'唯一新增'):
                        self.api.finish_route_observation(token)

    def test_observed_same_window_route_replays_with_existing_engine(self):
        import engine
        from demo import DemoPort, LAB
        w=self.win
        source=(10,100,LAB[2])
        w.listing.return_value=([source],['练习'])
        self.api.list_windows()
        w.GW_OWNER=4
        w.Desktop.return_value.hwnd=10
        w.Desktop.return_value.proc=100
        w.cloaked.return_value=False
        w.window_class.return_value='TkTopLevel'
        w.window_title.return_value=LAB[2]
        w.box_of.return_value=(0,0,450,300)
        w.get_window.return_value=0
        w.foreground.return_value=10
        w.process_windows.return_value={10}
        with patch('windows_runtime.executable',return_value='python.exe'):
            token=self.api.begin_route_observation(source,'打开详情',
                dict(action='HOTKEY',focus='non_edit',sequence=[['F2']]))
            w.window_title.return_value='VisionPilot Lab - Detail'
            preview=self.api.finish_route_observation(token)
        _,plan,_=self.api._consume(preview['ticket'],True,True)
        demo=DemoPilot()
        demo.target=LAB
        result=engine.run(plan,DemoPort(demo),lambda line:None)
        self.assertEqual(result.status,'SUCCESS')
        self.assertTrue(result.executed and result.verified)

    def test_ai_route_trigger_is_read_only_and_uses_source_button_catalog(self):
        frame=Frame('1',(0,0,8,8),bytes(192),time.monotonic())
        desk=self.win.Desktop.return_value
        desk.capture.return_value=frame
        self.win.window_class.return_value='ApplicationFrameWindow'
        self.win.window_title.return_value='计算器'
        button=dict(id='OpenDetails',kind='ControlType.Button',x=1,y=1,w=4,h=4)
        self.api.capture(self.target)
        drain(self.api)
        with patch('windows_runtime.Model') as model, \
                patch('windows_runtime.Probe') as probe, \
                patch('windows_runtime.executable',return_value='Calculator.exe'), \
                patch('lessons.save') as save:
            options=dict(frame=frame,vision=('url','model','secret'))
            with self.assertRaises(Halt):
                self.api.learn_route_trigger(self.target,'打开详情',**options)
            model.assert_not_called()
            for response in (dict(frame_id='stale',button_id='OpenDetails'),
                             dict(frame_id='1',button_id='Unknown'),
                             dict(frame_id='1',button_id='OpenDetails',action='CLICK')):
                with self.subTest(response=response):
                    probe.return_value.query.side_effect=[dict(items=[button])]
                    model.return_value.route_trigger.return_value=response
                    self.api.learn_route_trigger(self.target,'打开详情',confirmed=True,**options)
                    self.assertEqual(drain(self.api)[-1][0],'fail')
                    self.api.capture(self.target)
                    drain(self.api)
            probe.return_value.query.side_effect=[dict(items=[button]),button]
            model.return_value.route_trigger.return_value=dict(frame_id='1',button_id='OpenDetails')
            self.api.learn_route_trigger(self.target,'打开详情',confirmed=True,**options)
            kind,(_,info,_)=drain(self.api)[-1]
            self.assertEqual(kind,'result')
            self.assertEqual(info['route'],dict(name='打开详情',method=dict(action='CLICK',target='OpenDetails')))
            model.return_value.route_trigger.assert_called_with(frame,'打开详情',['OpenDetails'],20)
            desk.perform.assert_not_called()
            save.assert_not_called()

    def test_changed_pid_rejected_before_activation(self):
        self.win.pid.return_value = 123
        with self.assertRaises(Halt):
            self.api.capture(self.target)
        self.win.activate.assert_not_called()
        self.assertFalse(self.api.busy)

    def test_exact_desktop_and_same_worker(self):
        import engine
        with patch('lessons.root',side_effect=OSError),patch('windows_runtime.WindowsPort') as port, \
                patch('windows_runtime.engine.run') as run:
            self.api.list_actions()
            ticket = self.api.preview(self.target,CALC+'W004')['ticket']
            run.return_value = engine.Result('PENDING',10,'HOTKEY','',True,False,1,'E3002','未确认')
            port.return_value.frame = None
            self.api.execute(ticket,confirmed=True)
            self.api.stop()
            drain(self.api)
            self.assertEqual(self.api.get_status()['result']['status'],'PENDING')
            run.assert_called_once()
            self.win.Desktop.assert_called_once_with(self.target,self.api.cancel)
            self.assertIn('ESC',run.call_args.args[0].preview())

    def test_confirmation_required_for_model_and_manual_actions(self):
        self.win.Desktop.return_value.capture.return_value = Frame('1',(0,0,4,4),bytes(48),0)
        self.api.capture(self.target)
        frame = drain(self.api)[-1][1][0]
        with patch('windows_runtime.Model') as model:
            for mode in ('preview','auto','identify','focus','type','enter','profile','unknown'):
                with self.assertRaises(Halt):
                    self.api.operate(mode,self.target,frame=frame,area=(1,1,2,2),term='三体')
            model.assert_not_called()
            self.win.Desktop.return_value.perform.assert_not_called()

    def test_learning_candidate_requires_review_before_persistence_and_runs_offline(self):
        frame = Frame('1',(0,0,4,4),bytes(48),time.monotonic())
        desk = self.win.Desktop.return_value
        desk.capture.return_value = frame
        self.win.window_class.return_value = 'ApplicationFrameWindow'
        self.win.window_title.return_value = '计算器'
        button = dict(id='num2Button',kind='ControlType.Button')
        readout = dict(id='CalculatorResults',kind='ControlType.Text',label='显示为 0')
        response = dict(frame_id='1',button_id=button['id'],result_id=readout['id'],
                        expected='2',format='plain')
        without_format = {key:value for key,value in response.items() if key!='format'}
        self.api.capture(self.target)
        drain(self.api)
        with patch('windows_runtime.Model') as model, \
                patch('windows_runtime.Probe') as probe, \
                patch('windows_runtime.executable',return_value='Calculator.exe'), \
                patch('lessons.save') as save, patch('windows_runtime.engine.run') as run:
            with self.assertRaises(Halt):
                self.api.learn(self.target,'输入 2',frame=frame,vision=('url','model','secret'))
            model.assert_not_called()
            for invalid in (dict(response,frame_id='old'),dict(response,button_id='unknown'),
                            dict(response,format='command'),dict(response,expected=''),
                            dict(response,expected='0'),
                            dict(response,type='integer'),dict(without_format,type='command'),
                            dict(without_format,action='CLICK'),{'frame_id':'1'}):
                with self.subTest(invalid=invalid):
                    probe.return_value.query.side_effect = [{'items':[button,readout]},button,readout]
                    model.return_value.learn.return_value = invalid
                    self.api.learn(self.target,'输入 2',frame=frame,
                                   vision=('url','model','secret'),confirmed=True)
                    self.assertEqual(drain(self.api)[-1][0],'fail')
                    self.api.capture(self.target)
                    drain(self.api)
            for label, expected in (('显示为 0','显示为 2'),('0','2'),('显示为 1.5','2'),
                                    ('显示为 −1','2'),('第 1 页，共 3 页','2')):
                with self.subTest(label=label,expected=expected):
                    probe.return_value.query.side_effect = [
                        {'items':[button,readout]},button,dict(readout,label=label)]
                    model.return_value.learn.return_value = dict(response,expected=expected)
                    self.api.learn(self.target,'输入 2',frame=frame,
                                   vision=('url','model','secret'),confirmed=True)
                    kind, (_, details, _) = drain(self.api)[-1]
                    self.assertEqual((kind,details['lesson']['verify']),('result','plain'))
                    self.assertEqual(details['lesson']['expected'],expected)
            for inferred in (response,without_format,dict(without_format,format=None),
                             dict(without_format,type='plain'),dict(response,format='integer')):
                with self.subTest(inferred=inferred):
                    probe.return_value.query.side_effect = [{'items':[button,readout]},button,readout]
                    model.return_value.learn.return_value = inferred
                    self.api.learn(self.target,'输入 2',frame=frame,
                                   vision=('url','model','secret'),confirmed=True)
                    kind, (_, details, _) = drain(self.api)[-1]
                    self.assertEqual(kind,'result')
                    self.assertEqual(details['lesson']['verify'],'integer')
                    self.assertEqual(details['lesson']['before'],'0')
                    self.assertIn('整数读数',details['preview'])
                    self.assertIn('必须变化',details['preview'])
            model.return_value.learn.assert_called_with(frame,'输入 2',['num2Button'],['CalculatorResults'],20)
            save.assert_not_called()
            run.assert_not_called()
            desk.perform.assert_not_called()
            preview = self.api.preview_lesson(self.target,**details['lesson'])
            self.assertEqual(preview['preview'],details['preview'])
            self.win.window_title.return_value = '其他计算器'
            with self.assertRaises(Halt):
                self.api.teach(preview['ticket'],confirmed=True)
            save.assert_not_called()

        # The existing offline lesson path accepts and executes the same candidate.
        demo = DemoPilot()
        demo.number = '0'
        target = demo.list_windows()[0]['target']
        preview = demo.preview_lesson(target,**details['lesson'])
        saved = demo.teach(preview['ticket'],confirmed=True)
        self.assertIsNone(saved['job'])
        self.assertEqual(demo.number,'0')
        demo.list_actions()
        replay = demo.preview(target,saved['id'])
        demo.execute(replay['ticket'],confirmed=True)
        self.assertEqual(drain(demo)[-1][1][0].status,'SUCCESS')
        self.assertEqual(demo.number,'2')

    def test_cancelled_learning_discards_late_model_reply(self):
        frame = Frame('1',(0,0,4,4),bytes(48),time.monotonic())
        desk = self.win.Desktop.return_value
        desk.capture.return_value = frame
        self.win.window_class.return_value = 'ApplicationFrameWindow'
        self.win.window_title.return_value = '计算器'
        button = dict(id='num2Button',kind='ControlType.Button')
        readout = dict(id='CalculatorResults',kind='ControlType.Text')
        entered, release, replied = threading.Event(), threading.Event(), threading.Event()

        def request(*args):
            entered.set()
            release.wait(6)
            replied.set()
            return dict(frame_id='1',button_id=button['id'],result_id=readout['id'],
                        expected='2',format='integer')

        def guard():
            if self.api.cancel.is_set():
                raise Halt('用户停止')

        desk.guard.side_effect = guard
        self.api.capture(self.target)
        drain(self.api)
        with patch('windows_runtime.Model') as model, \
                patch('windows_runtime.Probe') as probe, \
                patch('windows_runtime.executable',return_value='Calculator.exe'):
            model.return_value.learn.side_effect = request
            probe.return_value.query.return_value = {'items':[button,readout]}
            self.api.learn(self.target,'输入 2',frame=frame,vision=('url','model','secret'),confirmed=True)
            try:
                self.assertTrue(entered.wait(2))
                self.api.stop()
                self.assertEqual(drain(self.api)[-1][0],'fail')
                self.assertEqual(self.api.get_status()['result']['status'],'STOPPED')
            finally:
                release.set()
            self.assertTrue(replied.wait(2))
            probe.return_value.query.assert_called_once()
            probe.return_value.close.assert_called_once()
            self.assertEqual(self.api.poll(),[])

    def test_learning_orders_shortcut_control_and_coordinate(self):
        frame = Frame('1',(50,20,400,160),bytes(400*160*3),time.monotonic())
        self.win.Desktop.return_value.capture.return_value = frame
        self.win.box_of.return_value = frame.rect
        self.win.bind.return_value.return_value = 96
        self.win.window_class.return_value = 'ApplicationFrameWindow'
        self.win.window_title.return_value = '计算器'
        button = dict(id='num2Button',kind='ControlType.Button',x=254,y=96,w=92,h=76,
                      accelerator='2')
        readout = dict(id='CalculatorResults',kind='ControlType.Text',label='显示为 0')
        result = dict(frame_id='1',result_id=readout['id'],expected='2',format='integer')
        good_box = [235,100,265,120]
        with patch('windows_runtime.Model') as model, \
                patch('windows_runtime.Probe') as probe, \
                patch('windows_runtime.executable',return_value='Calculator.exe'):
            cases = (
                (dict(result,button_id=button['id'],box_px=good_box),button,
                 ['HOTKEY','uia','anchor']),
                (dict(result,button_id=button['id'],box_px=good_box),dict(button,accelerator='Alt+F4'),
                 ['uia','anchor']),
                (dict(result,box_px=good_box),None,['anchor']),
                (dict(result,button_id=button['id'],box_px=[10,10,20,20]),button,[]),
                (dict(result,box_px=[-1,0,40,40]),None,[]),
                (dict(result,box_px=good_box,shortcut=['2']),None,[]),
            )
            for answer, control, expected in cases:
                with self.subTest(answer=answer,control=control):
                    self.api.capture(self.target)
                    drain(self.api)
                    items = [control,readout] if control else [readout]
                    probe.return_value.query.side_effect = [dict(items=items),*items]
                    model.return_value.learn.return_value = answer
                    self.api.learn(self.target,'输入 2',frame=frame,
                                   vision=('url','model','secret'),confirmed=True)
                    kind, data = drain(self.api)[-1]
                    if not expected:
                        self.assertEqual(kind,'fail')
                        continue
                    self.assertEqual(kind,'result')
                    methods = data[1]['lesson']['methods']
                    self.assertEqual([m.get('action') or m['method'] for m in methods],expected)
                    if 'anchor' in expected:
                        self.assertEqual((methods[-1]['x'],methods[-1]['y']),(250,110))
                    if 'HOTKEY' in expected:
                        shortcut_candidate = data[1]['lesson']
        self.win.Desktop.return_value.perform.assert_not_called()
        demo = DemoPilot()
        demo.number = '0'
        target = demo.list_windows()[0]['target']
        draft = demo.preview_lesson(target,**shortcut_candidate)
        saved = demo.teach(draft['ticket'],confirmed=True)
        demo.list_actions()
        replay = demo.preview(target,saved['id'])
        demo.execute(replay['ticket'],confirmed=True)
        events = drain(demo)
        self.assertEqual(events[-1][1][0].status,'SUCCESS')
        self.assertTrue(any(kind=='log' and '选用 HOTKEY' in data for kind,data in events))
