"""Generated fixtures only. No application, network or native input is used."""
import ctypes as C
from ctypes import wintypes as W
import time
import unittest
from unittest.mock import Mock, patch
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

    def show_tip(self,dx=13,dy=22,width=61,height=38,handle=13,point=POINT):
        f=self.fixture
        f.classes[handle]='EVO_WidgetWin_0'
        f.owners[handle]=0
        f.pids[handle]=f.pids[f.PLAYER]
        f.order.insert(0,handle)
        previous=self.w.window_rect
        def dimensions(h,ptr):
            if h!=handle:
                return previous(h,ptr)
            r=C.cast(ptr,C.POINTER(W.RECT)).contents
            r.left,r.top=point[0]+dx,point[1]+dy
            r.right,r.bottom=r.left+width,r.top+height
            return 1
        self.w.window_rect=dimensions

    def during_review(self,callback):
        self.d.delay.side_effect=lambda seconds: callback() if seconds>.3 else None

    def cover_button(self):
        f=self.fixture
        f.pids[14]=9876
        f.classes[14]='Static'
        f.order.insert(0,14)
        self.w.ancestor=lambda h,flag:14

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

    def test_side_tip_play_and_pause_only_during_review(self):
        for kind in ('play','pause'):
            with self.subTest(kind=kind):
                p=PlayerReplay()
                p.during_review(p.show_tip)
                white=draw(kind,255)
                report=p.run(draw(kind,204),white,white)
                self.assertIn('旁侧提示框匹配',report)
                p.w.click.assert_called_once()
                self.assertEqual(p.w.grab.call_count,3)
                with self.assertRaisesRegex(Halt,'遮挡'):
                    p.d.capture()

    def test_external_over_button_behind_tip(self):
        p=self.player
        def cover():
            p.cover_button()
            p.show_tip()
        p.during_review(cover)
        with self.assertRaisesRegex(Halt,'PID 9876'):
            p.run(self.gray,self.white,self.white)
        p.w.click.assert_not_called()
        self.assertEqual(p.w.grab.call_count,2)

    def test_tip_lookalikes_blocked(self):
        for field,value in [('pids',9000),('classes','Static'),('titles','确认'),
                            ('owners',11)]:
            with self.subTest(field=field):
                p=PlayerReplay()
                def popup():
                    p.show_tip()
                    getattr(p.fixture,field)[p.fixture.POPUP]=value
                p.during_review(popup)
                with self.assertRaisesRegex(Halt,'遮挡'):
                    p.run(self.gray,self.white,self.white)
                p.w.click.assert_not_called()

    def test_tip_geometry_must_match_and_not_touch_patch(self):
        for dims in [dict(dy=17),dict(dx=-5,dy=-4),dict(dx=60),
                     dict(width=95),dict(height=65)]:
            with self.subTest(**dims):
                p=PlayerReplay()
                p.during_review(lambda:p.show_tip(**dims))
                with self.assertRaisesRegex(Halt,'相对落点'):
                    p.run(self.gray,self.white,self.white)
                p.w.click.assert_not_called()

    def test_pause_tip_between_patch_change_and_highlight(self):
        p=self.player
        original=Frame.check_patch
        def check(*args):
            try:
                original(*args)
            except PatchChanged:
                p.show_tip()
                raise
        white=draw('pause',255)
        with patch.object(Frame,'check_patch',check):
            report=p.run(draw('pause',204),white,white)
        self.assertIn('Ⅱ',report)
        self.assertIn('旁侧提示框匹配',report)
        self.assertEqual(p.w.grab.call_count,3)
        p.w.click.assert_called_once()

    def test_tip_at_first_hover_requires_stable_glyph(self):
        for original,first,last,allowed in [
                (self.gray,self.white,self.white,True),
                (self.white,self.white,self.white,True),
                (self.gray,self.white,draw('pause',255),False),
                (self.gray,draw('pause',255),draw('pause',255),False),
                (bytes(6480),bytes(6480),bytes(6480),False)]:
            with self.subTest(expected=allowed):
                p=PlayerReplay()
                p.d.delay.side_effect=lambda t:p.show_tip() if t<.3 else None
                if allowed:
                    self.assertIn('两帧稳定',p.run(original,first,last))
                    p.w.click.assert_called_once()
                else:
                    with self.assertRaises(Halt):
                        p.run(original,first,last)
                    p.w.click.assert_not_called()

    def test_pre_move_tip_still_blocks(self):
        self.player.show_tip()
        self.blocked(self.gray,self.white,self.white)
        self.player.w.move.assert_not_called()

    def test_early_tip_never_masks_external_cover(self):
        p=self.player
        def cover(seconds):
            p.cover_button()
            p.show_tip()
        p.d.delay.side_effect=cover
        with self.assertRaisesRegex(Halt,'PID 9876'):
            p.run(self.gray,self.white,self.white)
        p.w.click.assert_not_called()

    def test_original_layer_can_receive_focus_only_for_readback(self):
        p=self.player
        p.d.active=True
        def handoff():
            self.assertFalse(p.d.active)
            p.w.foreground=lambda:p.fixture.LAYER
        p.w.click.side_effect=handoff
        p.run(self.gray,self.white,self.white)
        p.w.grab.side_effect=None
        p.w.grab.return_value=scene(self.white).rgb
        self.assertEqual(p.d.capture().rect,RECT)
        with self.assertRaisesRegex(Halt,'只允许截图'):
            p.run(self.gray,self.white,self.white)
        p.w.click.assert_called_once()
        p.fixture.owners[p.fixture.LAYER]=p.fixture.HOME
        with self.assertRaisesRegex(Halt,'前台 HWND'):
            p.d.capture()

    def test_pre_click_layer_focus_still_stops(self):
        p=self.player
        def switch():
            p.w.foreground=lambda:p.fixture.LAYER
        p.during_review(switch)
        self.blocked(self.gray,self.white,self.white)

    def test_post_click_unrelated_focus_cannot_trigger_capture_or_retry(self):
        for front in (None,10,13,14):
            with self.subTest(front=front):
                p=PlayerReplay()
                p.fixture.pids[14]=9876
                p.run(self.gray,self.gray,self.gray)
                p.w.foreground=lambda:front
                with self.assertRaisesRegex(Halt,'前台'):
                    p.d.capture()
                self.assertEqual(p.w.grab.call_count,2)
                p.w.click.assert_called_once()

    def test_tip_cannot_hide_icon_change(self):
        self.player.during_review(self.player.show_tip)
        with self.assertRaisesRegex(Halt,'图标'):
            self.player.run(self.gray,self.white,draw('pause',255))
        self.player.w.click.assert_not_called()

    def test_tip_cannot_hide_changed_hit(self):
        p=self.player
        def popup():
            p.show_tip()
            p.w.ancestor=lambda h,flag:p.fixture.PLAYER
        p.during_review(popup)
        self.blocked(self.gray,self.white,self.white)

    def test_tip_not_allowed_on_parent_hit(self):
        p=self.player
        p.w.ancestor=lambda h,flag:p.fixture.PLAYER
        p.during_review(p.show_tip)
        self.blocked(self.gray,self.white,self.white)

    def test_two_matching_tips_rejected(self):
        p=self.player
        def two_tips():
            p.show_tip()
            p.show_tip(handle=14)
        p.during_review(two_tips)
        self.blocked(self.gray,self.white,self.white)

    def test_late_popup_after_stable_grab(self):
        p=self.player
        original=p.w.grab
        def grab(rect):
            result=original(rect)
            p.fixture.pids[14]=9876
            p.fixture.order.insert(1,14)
            return result
        def hook():
            p.show_tip()
            p.w.grab=grab
        p.during_review(hook)
        with self.assertRaisesRegex(Halt,'PID 9876'):
            p.run(self.gray,self.white,self.white)
        p.w.click.assert_not_called()

    def test_tip_replaced_after_stability_check(self):
        p=self.player
        p.during_review(p.show_tip)
        stable=p.w.hover.stable
        def replace(first,last):
            stable(first,last)
            p.fixture.order.remove(p.fixture.POPUP)
            p.show_tip(handle=14)
        with patch.object(p.w.hover,'stable',side_effect=replace) as check:
            self.blocked(self.gray,self.white,self.white)
            check.assert_called_once()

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
