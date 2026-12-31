"""Exercise native adapter logic without accessing any real desktop."""
import ctypes as C
import ctypes.wintypes as W
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import MagicMock, patch
from core import Halt
import threading
import time
from test_vp import shot,FIELD

def load_fake():
    spec=importlib.util.spec_from_file_location('sandbox_desktop', Path(__file__).with_name('desktop.py'))
    module=importlib.util.module_from_spec(spec)
    with patch.object(C,'WinDLL',MagicMock(),create=True), \
         patch.object(C,'WINFUNCTYPE',C.CFUNCTYPE,create=True), \
         patch.object(W,'LONG',C.c_int32),patch.object(W,'DWORD',C.c_uint32):
        spec.loader.exec_module(module)
    return module

class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.w=w=load_fake()
        self.d=w.Desktop((9,30,'测试'),threading.Event())
        w.pid=lambda h:30
        w.foreground=lambda:9
        w.minimized=lambda h:False
        w.pressed=lambda k:False
        w.box_of=lambda h:(50,20,120,75)
        w.ancestor=lambda h,v:9
        w.at=lambda p:9
        w.mouse_position=lambda:(99,34)
        w.move=MagicMock(return_value=True)
        w.click=MagicMock()
        self.d.delay=lambda t:None
        self.d.capture=lambda:shot()
    def test_struct(self):
        self.assertEqual(C.sizeof(self.w.INPUT),40 if C.sizeof(C.c_void_p)==8 else 28)
    def test_send_unicode(self):
        events=[]
        def send(n,data,size):
            events.extend((a.kind,a.data.k.vk,a.data.k.scan,a.data.k.flags) for a in data)
            return n
        self.w.send=send
        self.w.keys('三体')
        self.w.keys()
        self.assertEqual(events,[(1,0,ord('三'),4),(1,0,ord('三'),6),
                                (1,0,ord('体'),4),(1,0,ord('体'),6),(1,13,0,0),(1,13,0,2)])
    def test_click(self):
        self.d.perform(shot(),'focus',FIELD,'三体',time.monotonic()+5)
        self.w.move.assert_called_once_with(99,34)
        self.w.click.assert_called_once()
    def test_blocked(self):
        self.w.ancestor=lambda h,v:8
        with self.assertRaises(Halt):self.d.perform(shot(),'focus',FIELD,'三体',time.monotonic()+5)
        self.w.click.assert_not_called()
    def test_lost_focus(self):
        self.w.foreground=lambda:70
        with self.assertRaises(Halt):self.d.perform(shot(),'focus',FIELD,'三体',time.monotonic()+5)
        self.w.click.assert_not_called()
    def test_stop_hotkey(self):
        self.w.pressed=lambda k:k==0x77
        with self.assertRaises(Halt):self.d.guard()
    def test_mouse(self):
        self.d.pointer=(2,3)
        with self.assertRaises(Halt):self.d.guard()
    def test_hover_change(self):
        self.d.capture=MagicMock(side_effect=[shot(),shot(color=0)])
        with self.assertRaises(Halt):self.d.perform(shot(),'focus',FIELD,'三体',time.monotonic()+5)
        self.w.click.assert_not_called()
    def test_bad_send(self):
        self.w.send=lambda *a:0
        with self.assertRaises(Halt):self.w.keys('三体')
