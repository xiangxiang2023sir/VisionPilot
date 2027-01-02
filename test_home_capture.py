"""Synthetic Tencent main window with the reported 146 x 32 obstruction."""
import ctypes as C
import threading
import unittest
from unittest.mock import MagicMock,patch

from core import Halt,Occluded
import explore_port
import test_desktop


class HomeFrameTests(unittest.TestCase):
    def setUp(self):
        fixture=test_desktop.PlayerWindowTests('test_owned_layer_capture_and_click')
        fixture.setUp()
        self.f=fixture
        w=self.w=fixture.w
        home=self.home=fixture.HOME
        tip=self.tip=0xF60AFE
        fixture.order=[tip,home]
        fixture.classes[tip]='EVO_WidgetWin_0'
        fixture.pids[home]=fixture.pids[tip]=29872
        fixture.owners[tip]=0
        w.foreground=lambda:home
        w.box_of=lambda hwnd:(200,40,1235,1008)
        w.mouse_position=lambda:(320,160)
        self.size=(146,32)
        def rect(h,ptr):
            r=C.cast(ptr,C.POINTER(w.W.RECT)).contents
            r.left,r.top=333,182
            r.right,r.bottom=r.left+self.size[0],r.top+self.size[1]
            return 1
        w.window_rect=rect
        w.grab.return_value=bytes(1235*1008*3)
        self.d=w.Desktop((home,29872,'腾讯视频'),threading.Event())
        self.d.arm()
        self.d.delay=MagicMock()
        self.log=[]

    def run_capture(self):
        return explore_port.first_home_frame(self.w,self.d,self.d.guard,self.log.append)

    def tearDown(self):
        self.w.move.assert_not_called()
        self.w.keys.assert_not_called()
        self.w.click.assert_not_called()

    def test_small_window_disappears(self):
        self.d.delay.side_effect=lambda _:self.f.order.__setitem__(slice(None),[self.home])
        frame,handles=self.run_capture()
        self.assertEqual(frame.rect,(200,40,1235,1008))
        self.assertEqual(handles,{self.home})
        self.assertIn('相对鼠标 (13,22)',self.log[0])
        self.assertEqual(self.w.grab.call_count,2)

    def test_persistent_same_process_window_stops_before_upload(self):
        api=MagicMock(win=self.w)
        api.describe_window.return_value=('QQLive.exe','EVO_WidgetWin_0','腾讯视频')
        model=MagicMock()
        port=explore_port.Windows(api,(self.home,29872,'腾讯视频'),model,self.d.guard,None)
        with patch.object(port,'desk',return_value=self.d),patch.object(explore_port,'read_labels') as read:
            with self.assertRaisesRegex(Occluded,'146×32.*相对客户区.*未上传'):
                port.see()
            read.assert_not_called()
            model.inspect.assert_not_called()
        self.assertEqual(self.d.delay.call_count,20)
        self.w.grab.assert_not_called()

    def test_other_process_never_waits(self):
        self.f.pids[self.tip]=123
        with self.assertRaisesRegex(Occluded,'PID 123'):
            self.run_capture()
        self.d.delay.assert_not_called()
        self.w.grab.assert_not_called()

    def test_ordinary_dialog_or_large_panel_block_immediately(self):
        self.f.classes[self.tip]='#32770'
        with self.assertRaises(Occluded):
            self.run_capture()
        self.f.classes[self.tip]='EVO_WidgetWin_0'
        self.size=(400,260)
        with self.assertRaises(Occluded):
            self.run_capture()
        self.d.delay.assert_not_called()
        self.w.grab.assert_not_called()

    def test_external_window_behind_same_process_tip(self):
        self.f.order.insert(1,90)
        self.f.pids[90]=901
        self.d.delay.side_effect=lambda _:self.f.order.remove(self.tip)
        with self.assertRaisesRegex(Occluded,'PID 901'):
            self.run_capture()
        self.w.grab.assert_not_called()

    def test_cover_returns_before_confirmation_frame(self):
        def swap(seconds):
            if seconds==.15:
                self.f.order.remove(self.tip)
            else:
                self.f.pids[90]=901
                self.f.order.insert(0,90)
        self.d.delay.side_effect=swap
        with self.assertRaisesRegex(Occluded,'PID 901'):
            self.run_capture()
        self.w.grab.assert_called_once()

    def test_stop_during_wait(self):
        self.d.delay.side_effect=lambda _:self.d.cancel.set()
        with self.assertRaisesRegex(Halt,'停止'):
            self.run_capture()
        self.w.grab.assert_not_called()

    def test_window_moved_during_wait(self):
        def move(_):
            self.w.box_of=lambda hwnd:(300,40,1235,1008)
        self.d.delay.side_effect=move
        with self.assertRaisesRegex(Halt,'位置'):
            self.run_capture()
        self.w.grab.assert_not_called()
