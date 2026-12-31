"""Generated fixtures only. No application, network or native input is used."""
import ctypes as C
from ctypes import wintypes as W
import time
import unittest
from unittest.mock import Mock
from core import Frame, Halt, PatchChanged
import test_desktop

POINT=(96,164,97,165)
RECT=(0,0,400,200)


def draw(kind,gray):
    pixels=bytearray(60*36*3)
    for y in range(30):
        for x in range(26):
            inside={'play':x<min(26,4+2*min(y,29-y)),
                    'pause':x<8 or x>=18,
                    'block':True}[kind]
            if inside:
                i=((y+3)*60+17+x)*3
                pixels[i:i+3]=bytes([gray])*3
    return bytes(pixels)


def scene(patch):
    data=bytearray(400*200*3)
    for y in range(36):
        start=((POINT[1]-18+y)*400+POINT[0]-30)*3
        data[start:start+180]=patch[180*y:180*(y+1)]
    return Frame('sample',RECT,bytes(data),time.monotonic())


class PlayerReplay:
    def __init__(self):
        fixture=test_desktop.PlayerWindowTests('test_owned_layer_capture_and_click')
        fixture.setUp()
        self.fixture=fixture
        self.w=w=fixture.w
        self.d=fixture.d
        self.d.delay=Mock()
        w.box_of=lambda h:RECT
        w.mouse_position=lambda:POINT[:2]
        def dimensions(h,ptr):
            rect=C.cast(ptr,C.POINTER(W.RECT)).contents
            rect.right,rect.bottom=400,200
            return 1
        w.window_rect=dimensions

    def run(self,before,first,last,op='manual_click',current=None,box=POINT):
        start=scene(before)
        self.w.grab.side_effect=[scene(p).rgb for p in (current or before,first,last)]
        return self.d.perform(start,op,box,'',time.monotonic()+5)


class HoverTests(unittest.TestCase):
    def setUp(self):
        self.player=PlayerReplay()
        self.gray=draw('play',204)
        self.white=draw('play',255)

    def blocked(self,*args,**kwargs):
        with self.assertRaises(Halt):
            self.player.run(*args,**kwargs)
        self.player.w.click.assert_not_called()

    def test_stable_lightening_play(self):
        msg=self.player.run(self.gray,self.white,self.white)
        self.assertIn('▶',msg)
        self.player.w.click.assert_called_once()
        self.player.d.delay.assert_called_with(.31)
        self.assertEqual(self.player.w.grab.call_count,3)

    def test_stable_lightening_pause(self):
        gray,white=draw('pause',204),draw('pause',255)
        msg=self.player.run(gray,white,white)
        self.assertIn('Ⅱ',msg)
        self.player.w.click.assert_called_once()

    def test_original_check_kept(self):
        with self.assertRaises(PatchChanged):
            scene(self.gray).check_patch(scene(self.white),POINT,time.monotonic())
        self.player.run(self.gray,self.gray,self.gray)
        self.assertEqual(self.player.w.grab.call_count,2)
        self.player.w.click.assert_called_once()

    def test_pre_move_change_never_retried(self):
        self.blocked(self.gray,self.white,self.white,current=self.white)
        self.player.w.move.assert_not_called()

    def test_toggle_on_hover(self):
        bars=draw('pause',255)
        self.blocked(self.gray,bars,bars)

    def test_toggle_during_wait(self):
        self.blocked(self.gray,self.white,draw('pause',255))

    def test_in_app_overlay(self):
        covered=bytearray(self.white)
        covered[:180*4]=bytes([70])*720
        self.blocked(self.gray,covered,covered)

    def test_external_overlay_during_wait(self):
        def overlay(seconds):
            if seconds>.3:
                f=self.player.fixture
                f.order.insert(0,f.POPUP)
                f.pids[f.POPUP]=9876
        self.player.d.delay.side_effect=overlay
        with self.assertRaisesRegex(Halt,'PID 9876'):
            self.player.run(self.gray,self.white,self.white)
        self.player.w.click.assert_not_called()

    def test_no_fallback_for_ai_or_search(self):
        self.blocked(self.gray,self.white,self.white,op='focus')

    def test_no_verified_component(self):
        self.player.fixture.order=[self.player.fixture.PLAYER]
        self.player.w.ancestor=lambda h,f:self.player.fixture.PLAYER
        self.blocked(self.gray,self.white,self.white)

    def test_reject_unknown_shape(self):
        self.blocked(draw('block',204),draw('block',255),draw('block',255))

    def test_button_moved(self):
        shifted=self.white[9:]+bytes(9)
        self.blocked(self.gray,shifted,shifted)

    def test_unstable_lightening(self):
        self.blocked(self.gray,self.white,draw('play',244))

    def test_stop_while_verifying(self):
        def stop(seconds):
            if seconds>.3:
                self.player.d.cancel.set()
        self.player.d.delay.side_effect=stop
        self.blocked(self.gray,self.white,self.white)

    def test_reject_wrong_hover_color(self):
        colored=bytearray(self.white)
        colored[0::3]=bytes(len(colored)//3)
        self.blocked(self.gray,colored,colored)

    def test_ttl_still_enforced(self):
        stale=Frame('old',RECT,scene(self.gray).rgb,time.monotonic()-31)
        with self.assertRaisesRegex(Halt,'过期'):
            stale.check_patch(scene(self.white),POINT,time.monotonic())

    def test_wrong_layer_after_wait(self):
        def changed(seconds):
            if seconds>.3:
                self.player.fixture.owners[self.player.fixture.LAYER]=self.player.fixture.HOME
        self.player.d.delay.side_effect=changed
        self.blocked(self.gray,self.white,self.white)

    def test_threshold_remains_nine_percent(self):
        frame=scene(bytes(6480))
        frame.check_patch(scene(bytes([100])*583+bytes(6480-583)),POINT,frame.stamp)
        with self.assertRaises(PatchChanged):
            frame.check_patch(scene(bytes([100])*584+bytes(6480-584)),POINT,frame.stamp)

    def test_non_point_selection_cannot_bypass(self):
        self.blocked(self.gray,self.white,self.white,box=(95,163,97,165))

    def test_main_hit_with_verified_layer(self):
        self.player.w.ancestor=lambda h,f:self.player.fixture.PLAYER
        self.player.run(self.gray,self.white,self.white)
        self.player.w.click.assert_called_once()

    def test_verified_layer_outside_controls(self):
        def larger(h,ptr):
            r=C.cast(ptr,C.POINTER(W.RECT)).contents
            r.right,r.bottom=400,400
            return 1
        self.player.w.window_rect=larger
        self.blocked(self.gray,self.white,self.white)
