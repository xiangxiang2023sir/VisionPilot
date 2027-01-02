"""A malformed control must neither discard unrelated entries nor authorize a click."""
from unittest import TestCase
from unittest.mock import MagicMock,patch
from dataclasses import replace

from core import Frame,Halt
import exploration as ex
from explore_port import Windows
from explore_ui import Practice


class VisualListTests(TestCase):
    def setUp(self):
        self.frame=Frame('F',(0,0,1235,1008),bytes(1235*1008*3),0)
        self.reply=dict(frame_id='F',page='首页',marker='精选',blocked=False)
        self.movie=dict(name='电影',kind='nav',box=[20,10,100,42])
        self.other=dict(name='设置',kind='nav',box=[20,60,100,92])
        self.logs=[]

    def read(self,*items):
        return ex.parse(self.frame,dict(self.reply,items=list(items)),self.logs.append)[2]

    def test_partial_success_without_raw_values(self):
        items=self.read(self.movie,dict(self.other,name='PRIVATE+'),None,dict(self.other,kind=[]),
                        dict(self.other,kind='untrusted'),dict(self.other,name='a'*33),dict(self.other,name=''))
        self.assertEqual(items,{'电影':dict(kind='nav',box=self.movie['box'])})
        self.assertIn('跳过 6 项',self.logs[0])
        self.assertIn('第 2 项，名称含',''.join(self.logs))
        self.assertNotIn('PRIVATE',str(self.logs))
        self.assertNotIn('untrusted',str(self.logs))

    def test_malformed_coordinates_never_become_actions(self):
        bad=[None,{},[-5,0,5,20],[0,0,1236,900],[1.1,3,9,4],[True,0,2,4],[1,1,1,1]]
        items=self.read(self.movie,*(dict(self.other,box=b) for b in bad))
        self.assertEqual(list(items),['电影'])
        self.assertIn('位置超出目标窗口',str(self.logs))
        self.assertIn('整数像素坐标',str(self.logs))

    def test_invalid_duplicate_in_either_order(self):
        bad=dict(self.movie,box=None,kind='unknown')
        for pair in ((self.movie,bad),(bad,self.movie)):
            self.assertEqual(self.read(*pair)['电影']['kind'],'risk')

    def test_ambiguous_targets_block_navigation_and_back(self):
        for kind in ('nav','back'):
            items=self.read(dict(self.movie,kind=kind),dict(self.movie,name='登录+',kind='risk'))
            self.assertEqual(items['电影']['kind'],'risk')
            self.assertIn('禁止点击',str(self.logs))

    def test_invalid_page_still_stops(self):
        for bad in (dict(frame_id='X'),dict(blocked=True),dict(blocked=0),dict(marker=None),
                    dict(page=''),dict(items={}),dict(items=[self.movie]*65)):
            with self.assertRaises(Halt):
                ex.parse(self.frame,dict(self.reply,items=[self.movie])|bad,self.logs.append)

    def test_all_bad_preserves_explanation(self):
        with self.assertRaisesRegex(Halt,'全部 2 项'):
            self.read(None,dict(self.movie,kind={'nav':1}))
        self.assertIn('第 2 项',str(self.logs))

    def test_empty_rescan_preserves_prior_journal(self):
        port=Practice()
        j=ex.Journal('practice.exe',None)
        engine=lambda:ex.Explorer(port,j,lambda *a:None,lambda:None)
        engine().run(True)
        prior=repr(j.data)
        with patch.object(port,'see',return_value=replace(port.see(),items={})),self.assertRaises(Halt):
            engine().run(True)
        self.assertEqual(prior,repr(j.data))

    def test_learning_keeps_safe_word_and_skips_other_without_retry(self):
        api=MagicMock()
        api.win.window_class.return_value="Main"
        api.describe_window.return_value=('example.exe','Main','首页')
        model=MagicMock()
        def response(prompt,frame,cancel,notify):
            return dict(self.reply,frame_id=frame.fid,items=[self.movie,dict(self.other,kind=None)])
        model.inspect.side_effect=response
        port=Windows(api,(1,5,'首页'),model,lambda:None,lambda *a:False)
        port.log=self.logs.append
        port.snapshot_only=True
        desk=MagicMock()
        desk.capture.return_value=self.frame
        labels={'电影':self.movie['box'],'精选':[110,45,150,73]}
        j=ex.Journal('example.exe',None)
        with patch.object(port,'desk',return_value=desk),patch('explore_port.read_labels',return_value=(labels,{})):
            ex.Explorer(port,j,lambda *a:None,lambda:None).run(True)
        stored=j.data['pages'][j.data['root']]['items']
        self.assertEqual(list(stored),['电影'])
        self.assertEqual(stored['电影']['status'],'待探索')
        self.assertIn('第 2 项',str(self.logs))
        model.inspect.assert_called_once()
        desk.perform.assert_not_called()
