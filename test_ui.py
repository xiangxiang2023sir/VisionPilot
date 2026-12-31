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

    def test_profile_worker_preserves_pending_after_cancel(self):
        import profiles
        plan=profiles.load(profiles.ROOT/'Notepad').compile('W001','test')
        app=self.app
        with patch.object(self.ui,'WindowsPort') as port:
            adapter=port.return_value
            adapter.frame=None
            adapter.sent=False
            adapter.read.side_effect=['','']
            def partial(*args):
                adapter.sent=True
                raise self.ui.Halt('输入后停止')
            adapter.dispatch.side_effect=partial
            self.ui.App.work(app,'profile','',plan,None,None)
            adapter.dispatch.assert_called_once()
        event=app.events.put.call_args.args[0]
        self.assertEqual(event[0],'profile')
        app.cancel.is_set.return_value=True
        self.ui.App.finish(app,*event)
        self.assertIn('PENDING',app.status.set.call_args.args[0])
        app.reset.assert_called_once()
        app.root.lift.assert_not_called()

    def test_profile_activation_failure_is_structured(self):
        app=self.app
        app.desk.start.side_effect=self.ui.Halt('激活失败')
        app.cancel.is_set.return_value=False
        self.ui.App.work(app,'profile','',None,None,None)
        event=app.events.put.call_args.args[0]
        self.assertEqual(event[0],'profile')
        self.assertFalse(event[1][0].executed)
        self.assertEqual(event[1][0].status,'FAILED')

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

    def test_identify_cancel_never_sends(self):
        app=self.app
        app.url.get.return_value='https://example.org/v1/chat/completions'
        app.name.get.return_value='demo'
        app.key.get.return_value=''
        self.ui.messagebox.askokcancel.return_value=False
        self.ui.App.begin(app,'identify')
        self.ui.messagebox.askokcancel.assert_called_once()
        app.start.assert_not_called()

    def test_goal_failure_distinguishes_sent_action(self):
        app=self.app
        with patch.object(self.ui.playback,'load',return_value=[96,56]), \
                patch.object(self.ui.playback,'run',side_effect=self.ui.Halt('读数不清')):
            for sent,kind in [(False,'fail'),(True,'click_pending')]:
                app.desk.manual_sent=sent
                self.ui.App.work(app,'pause','',None,None,None)
                self.assertEqual(app.events.put.call_args.args[0],(kind,'读数不清'))

    def test_goal_event_only_after_verification(self):
        app=self.app
        app.desk.layer_focused=False
        with patch.object(self.ui.playback,'load',return_value=[96,56]), \
                patch.object(self.ui.playback,'run',return_value=(app.frame,{},'确认播放')):
            for sent,kind in [(False,'result'),(True,'playback_verified')]:
                app.desk.manual_sent=sent
                self.ui.App.work(app,'play','',None,None,None)
                self.assertEqual(app.events.put.call_args.args[0][0],kind)

    def test_post_click_capture_stop_reports_sent_action(self):
        desk=self.app.desk
        desk.perform.return_value='悬停复核通过'
        desk.capture.side_effect=self.ui.Halt('目标窗口可能被遮挡')
        self.ui.App.work(self.app,'focus','',None,self.app.frame,self.app.selection)
        desk.perform.assert_called_once()
        desk.capture.assert_called_once()
        sent,failed=[call.args[0] for call in self.app.events.put.call_args_list]
        self.assertIn('已发出一次点击',sent[1])
        self.assertEqual(failed[0],'click_pending')
        self.app.cancel.is_set.return_value=True
        self.ui.App.finish(self.app,*failed)
        self.assertIn('勿重复点击',self.app.status.set.call_args.args[0])
        self.assertIn('遮挡',self.app.write.call_args.args[0])
        self.app.reset.assert_called_once()

    def test_cancel_after_click_preview_does_not_erase_click(self):
        app=self.app
        app.cancel.is_set.return_value=True
        self.ui.App.finish(app,'click_preview',(app.frame,{},''))
        self.assertIn('已点击一次',app.status.set.call_args.args[0])
        app.reset.assert_called_once()
        app.root.focus_force.assert_not_called()

    def test_click_preview_clears_player_toggle_point(self):
        app=self.app
        app.mode='focus'
        app.cancel.is_set.return_value=False
        app.desk.readback_layer=12
        app.desk.layer_focused=True
        app.desk.perform.return_value=None
        app.desk.capture.return_value=app.frame
        app.frame.rect=(0,0,400,200)
        self.ui.App.work(app,'focus','',None,app.frame,app.selection)
        event=app.events.put.call_args.args[0]
        self.assertEqual(event[0],'click_preview')
        self.ui.App.finish(app,*event)
        self.assertIsNone(app.selection)
        app.desk.perform.assert_called_once()
        self.assertIn('核对新截图',app.status.set.call_args.args[0])

    def test_pre_click_failure_is_distinct(self):
        app=self.app
        app.desk.perform.side_effect=self.ui.Halt('目标点被遮挡')
        self.ui.App.work(app,'focus','',None,app.frame,app.selection)
        app.events.put.assert_called_once_with(('fail','目标点被遮挡'))
        app.desk.capture.assert_not_called()

    def test_focus_transfer_during_click_through_worker(self):
        from test_hover import POINT,PlayerReplay,draw,scene
        for front,expected in [(12,'click_preview'),(10,'click_pending')]:
            with self.subTest(front=front):
                p=PlayerReplay()
                app=self.app
                app.desk=p.d
                app.events.put.reset_mock()
                start=scene(draw('pause',204))
                p.w.grab.side_effect=[start.rgb,start.rgb,scene(draw('play',204)).rgb]
                p.w.click.side_effect=lambda:setattr(p.w,'foreground',lambda:front)
                self.ui.App.work(app,'focus','',None,start,POINT)
                p.w.click.assert_called_once()
                event=app.events.put.call_args.args[0]
                self.assertEqual(event[0],expected)
                self.assertEqual(p.w.grab.call_count,3 if front==12 else 2)
                if front==10:
                    self.assertIn('前台 HWND 0xA',event[1])
