"""Test the actual UI dispatch methods without a display, Windows, or a model."""
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch


class DispatchTests(unittest.TestCase):
    def setUp(self):
        spec=importlib.util.spec_from_file_location('test_controller',Path(__file__).with_name('main.py'))
        self.ui=importlib.util.module_from_spec(spec)
        mocks={name:MagicMock() for name in ('desktop','tkinter','trial')}
        with patch.dict(sys.modules,mocks), patch.object(sys,'platform','win32'):
            spec.loader.exec_module(self.ui)
        self.app=app=MagicMock()
        app.busy=False
        app.windows=[(10,4242,'腾讯视频'),(11,4242,'腾讯视频')]
        app.combo.current.return_value=1
        app.result_target=app.windows[1]
        app.term.get.return_value=''
        app.selection=(1,2,3,4)
        self.ui.messagebox.askokcancel.return_value=True

    def test_empty_term_allowed_for_nontext_actions(self):
        for mode in ('capture','focus','move','enter'):
            with self.subTest(mode=mode):
                self.app.start.reset_mock()
                self.ui.App.begin(self.app,mode)
                self.app.start.assert_called_once_with(mode,self.app.windows[1],'',None,
                                                       self.app.frame,self.app.selection)
        self.app.term.get.assert_not_called()

    def test_empty_term_refused_for_search_actions(self):
        for mode in ('type','preview','auto'):
            with self.subTest(mode=mode):
                self.app.write.reset_mock()
                self.ui.App.begin(self.app,mode)
                self.assertIn('搜索词',self.app.write.call_args.args[0])
                self.app.start.assert_not_called()

    def test_text_trimmed_for_manual_input(self):
        self.app.term.get.return_value=' 三体 '
        self.ui.App.begin(self.app,'type')
        self.assertEqual(self.app.start.call_args.args[2],'三体')

    def test_multiple_windows_require_selection(self):
        self.ui.win.listing.return_value=(self.app.windows,['0xA','0xB'])
        self.ui.App.refresh(self.app)
        self.app.combo.current.assert_not_called()
        self.app.combo.set.assert_called_once_with('')
        self.app.combo.current.return_value=-1
        self.ui.App.begin(self.app,'capture')
        self.app.start.assert_not_called()

    def test_post_click_capture_stop_reports_sent_action(self):
        desk=self.app.desk
        desk.perform.return_value='悬停复核通过'
        desk.capture.side_effect=self.ui.Halt('目标窗口可能被遮挡')
        self.ui.App.work(self.app,'focus','',None,self.app.frame,self.app.selection)
        desk.perform.assert_called_once()
        desk.capture.assert_called_once()
        sent,failed=[call.args[0] for call in self.app.events.put.call_args_list]
        self.assertIn('已发出一次点击',sent[1])
        self.assertEqual(failed[0],'fail')
        self.assertIn('勿重复点击',failed[1])
        self.assertIn('遮挡',failed[1])
