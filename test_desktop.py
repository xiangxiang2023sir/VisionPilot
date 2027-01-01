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
    def test_intervention_reports_pressed_key(self):
        for vk in (0x01, 0x11, 0x5C):
            with self.subTest(vk=vk):
                self.w.pressed=lambda key:key==vk
                with self.assertRaisesRegex(Halt, f'VK 0x{vk:02X}'):
                    self.d.guard()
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


class PlayerWindowTests(unittest.TestCase):
    """Reproduce the observed two Tencent windows and an untitled render layer."""
    HOME, PLAYER, LAYER, POPUP = 10, 11, 12, 13

    def setUp(self):
        w = self.w = load_fake()
        self.order = [self.LAYER, self.PLAYER, self.HOME]
        self.classes = {self.LAYER:'EVO_WidgetWin_0', self.POPUP:'#32770'}
        self.owners = {self.LAYER:self.PLAYER, self.POPUP:self.PLAYER, self.HOME:99}
        self.pids = {h:4242 for h in (10,11,12,13)}
        self.titles = {self.HOME:'腾讯视频', self.PLAYER:'腾讯视频', self.LAYER:'ViewsPlayerPluginWnd'}
        self.sizes = {self.HOME:(1482,1020), self.PLAYER:(120,75)}
        self.calls = []

        def enumerate_windows(callback, param):
            for h in self.order:
                if not callback(h, param):
                    return 0
            return 1

        def get_owner(hwnd, flag):
            self.calls.append(flag)
            return self.owners.get(hwnd)

        def text_for(values):
            def read(hwnd, buf, length):
                buf.value = values.get(hwnd, '')[:length-1]
                return len(buf.value)
            return read

        def size(hwnd, ptr):
            rect = C.cast(ptr, C.POINTER(W.RECT)).contents
            rect.right, rect.bottom = self.sizes.get(hwnd, (190,140))
            return 1

        w.enum = enumerate_windows
        w.pid = self.pids.get
        w.get_window = get_owner
        w.class_of = text_for(self.classes)
        w.title_of = text_for(self.titles)
        w.visible = lambda h: True
        w.cloaked = w.minimized = w.pressed = lambda h: False
        w.window_rect = w.client = size
        w.foreground = lambda: self.PLAYER
        w.box_of = lambda h: (50,20,120,75)
        w.grab = MagicMock(return_value=shot().rgb)
        w.ancestor = lambda h,flag: self.LAYER
        w.at = lambda p: self.LAYER
        w.move = MagicMock(return_value=True)
        w.mouse_position = lambda: (99,34)
        w.click = MagicMock()
        w.keys = MagicMock()
        self.d = w.Desktop((self.PLAYER,4242,'腾讯视频'),threading.Event())
        self.d.delay = lambda t: None

    def test_owned_layer_capture_and_click(self):
        f=self.d.capture()
        self.d.perform(f,'focus',FIELD,'',time.monotonic()+5)
        self.w.click.assert_called_once()
        self.assertEqual(set(self.calls),{4})

    def test_external_above_or_below_layer_blocks(self):
        self.pids[self.POPUP]=4400
        for index in (0,1):
            self.order=[self.LAYER,self.PLAYER]
            self.order.insert(index,self.POPUP)
            with self.assertRaisesRegex(Halt,'PID 4400'):
                self.d.capture()
        self.w.grab.assert_not_called()

    def test_owned_dialog_blocks(self):
        self.order.insert(1,self.POPUP)
        with self.assertRaisesRegex(Halt,'#32770'):
            self.d.capture()
        self.w.grab.assert_not_called()

    def test_owner_or_pid_mismatch_blocks(self):
        for owner,proc in ((self.HOME,4242),(None,4242),(self.PLAYER,999),(self.PLAYER,0)):
            self.owners[self.LAYER]=owner
            self.pids[self.LAYER]=proc
            with self.subTest(owner=owner,proc=proc), self.assertRaises(Halt):
                self.d.capture()
        self.w.grab.assert_not_called()

    def test_unknown_or_similar_class_blocks(self):
        for name in ('','EVO_WidgetWin_0Extra','evo_widgetwin_0','ViewsPlayerPluginWnd'):
            self.classes[self.LAYER]=name
            with self.subTest(name=name),self.assertRaises(Halt):
                self.d.capture()

    def test_popup_appears_during_grab(self):
        def show_dialog(rect):
            self.order.insert(1,self.POPUP)
            return shot().rgb
        self.w.grab.side_effect=show_dialog
        with self.assertRaises(Halt):
            self.d.capture()

    def test_unrelated_hit_test_blocks(self):
        self.w.ancestor=lambda h,flag:self.POPUP
        with self.assertRaises(Halt):
            self.d.perform(shot(),'focus',FIELD,'',time.monotonic()+5)
        self.w.click.assert_not_called()

    def test_keyboard_not_extended_to_layer(self):
        for op in ('type','enter'):
            with self.assertRaises(Halt):
                self.d.perform(shot(),op,FIELD,'三体',time.monotonic()+5)
        self.w.keys.assert_not_called()

    def test_titled_layer_hidden_and_owned_home_labeled(self):
        with patch.object(self.w.os,'getpid',return_value=1):
            windows,labels=self.w.listing()
        self.assertEqual([t[0] for t in windows],[self.PLAYER,self.HOME])
        self.assertIn('[播放窗口] 0xB · 120×75',labels[0])
        self.assertIn('[疑似首页] 0xA · 1482×1020',labels[1])
        self.assertTrue(all('PID 4242' in s for s in labels))

    def test_ambiguous_home_and_unreadable_dimensions(self):
        self.w.client=lambda h,r:0
        labels=self.w.window_labels([(h,4242,'腾讯视频') for h in (10,11,14)],{(11,4242)})
        self.assertEqual(len(set(labels)),3)
        self.assertFalse(any('首页' in s for s in labels))
        self.assertTrue(all('尺寸未知' in s for s in labels))

    def test_same_widget_class_and_owner_insufficient(self):
        for title in ('', '其他浮窗', 'ViewsPlayerPluginWnd2', 'viewsplayerpluginwnd'):
            self.titles[self.LAYER] = title
            with self.subTest(title=title),self.assertRaises(Halt):
                self.d.capture()
        self.w.grab.assert_not_called()

    def test_external_window_matching_title_and_class_is_blocked(self):
        self.pids[self.LAYER]=8916
        with self.assertRaisesRegex(Halt,'PID 8916'):
            self.d.capture()
        self.w.grab.assert_not_called()

    def test_same_class_toolbar_above_good_layer_is_blocked(self):
        self.classes[self.POPUP]='EVO_WidgetWin_0'
        self.titles[self.POPUP]='浮条'
        self.order.insert(0,self.POPUP)
        with self.assertRaisesRegex(Halt,'EVO_WidgetWin_0'):
            self.d.capture()
        self.w.grab.assert_not_called()

    def test_render_layer_identity_rechecked_at_mouse_hit(self):
        def change_title(point):
            self.titles[self.LAYER]='浮窗'
            return self.LAYER
        self.w.at=change_title
        with self.assertRaises(Halt):
            self.d.perform(shot(),'focus',FIELD,'',time.monotonic()+5)
        self.w.click.assert_not_called()
