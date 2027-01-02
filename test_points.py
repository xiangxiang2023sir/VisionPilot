"""Synthetic Tencent main window and player. No live desktop, accounts or cloud."""
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock,patch

from core import Frame,Halt
from test_desktop import load_fake
from test_pilot import drain
from windows_runtime import WindowsPilot
import point_ui
import point_win as native
import points as pt

HOME=(11,29872,'腾讯视频')
PLAYER=(12,29872,'腾讯视频')
LAYER=13
SIZE=(1235,1008)


def frame(size=SIZE,xy=(52,268),origin=(15,30),extra=()):
    width,height=size
    data=bytearray(width*height*3)
    for x,y in (xy,*extra):
        for j in range(-8,9):
            k=((j+y)*width+x-4)*3
            data[k:k+27]=bytes([230])*27
    return Frame('new',(*origin,width,height),bytes(data),time.monotonic())


def word(mode='click',xy=((52,268),),local=False,option=None,name='电影频道',role='main'):
    img=frame(xy=xy[0],extra=xy[1:])
    return dict(app='qqlive.exe',cls='EVO_WidgetWin_0',role=role,page='首页',name=name,
            size=list(SIZE),dpi=144,mode=mode,anchor='auto',local=local,option=option,
            points=[dict(xy=list(p),sig=pt.make_signature(img,p)) for p in xy])


class PointTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env=patch.dict(os.environ,LOCALAPPDATA=temp.name)
        env.start()
        self.addCleanup(env.stop)
        self.w=w=load_fake()
        self.front=11
        self.pos=(67,298)
        self.f=frame()
        self.held=False
        self.stopped=False
        self.flags=[]
        self.blocked=False
        self.dpi=144
        w.pid=lambda h:29872
        w.pressed=lambda vk:(vk==1 and self.held) or (vk==0x77 and self.stopped)
        w.visible=lambda h:True
        w.cloaked=w.minimized=lambda h:False
        w.box_of=lambda h:self.f.rect
        w.window_class=lambda h:'EVO_WidgetWin_0'
        w.window_title=lambda h:'腾讯视频'
        w.get_window=lambda h,f:0
        w.process_windows=lambda p:{11,12,13}
        w.player_layer=lambda h,o:h==12 and o==13
        w.listing=lambda:([HOME,PLAYER],['首页','[播放窗口] 腾讯视频'])
        w.foreground=lambda:self.front
        w.activate=lambda h:None
        w.at=lambda p:99 if self.blocked else (13 if self.front==12 else self.front)
        w.ancestor=lambda h,f:h
        w.unobstructed=MagicMock()
        w.grab=lambda rect:self.f.rgb
        w.mouse_position=lambda:self.pos
        w.move=MagicMock(side_effect=self.move)
        def push(items):
            for item in items:
                self.flags.append(item.data.m.flags)
                if item.data.m.flags==2:self.held=True
                if item.data.m.flags==4:self.held=False
        w.push=push
        for mock in [patch.object(native,'dpi',side_effect=lambda w,h:self.dpi),
                     patch.object(native,'executable',return_value='QQLive.exe'),
                     patch('windows_runtime.executable',return_value='QQLive.exe')]:
            mock.start()
            self.addCleanup(mock.stop)
        self.cancel=threading.Event()
        self.d=w.Desktop(HOME,self.cancel)
        self.d.arm()
        self.d.delay=lambda _:self.d.guard()

    def move(self,x,y):
        self.pos=x,y
        return True

    def test_sidebar_teach_move_and_replay(self):
        with patch('urllib.request.build_opener') as cloud:
            meta,p,f=native.record(self.w,HOME,self.cancel)
            self.assertEqual(meta['role'],'main')
            self.assertEqual(p['xy'],[52,268])
            self.assertEqual(self.flags,[])
            r=word()
            self.assertEqual(p,r['points'][0])
            self.f=frame(origin=(300,10))
            native.run(self.w,self.d,r,locate=True)
            self.assertEqual(self.pos,(352,278))
            self.assertEqual(self.flags,[])
            native.run(self.w,self.d,r)
            self.assertEqual(self.flags,[2,4])
            cloud.assert_not_called()

    def test_player_separate_despite_same_title(self):
        self.assertTrue(native.accepts(self.w,PLAYER,word(role='player')))
        self.assertFalse(native.accepts(self.w,PLAYER,word()))
        with self.assertRaises(Halt):
            native.run(self.w,self.d,word(role='player'))
        self.assertFalse(self.flags)

    def test_bottom_bar_after_resize_and_reversed_volume(self):
        r=word('slider',((100,955),(1135,955)))
        pts=pt.positions(r,(1600,900))
        self.assertEqual(pts,[(100,847),(1500,847)])
        self.assertEqual(pt.destination(r,pts,.6),(940,847))
        rev=word('slider',((1100,860),(1100,710)))
        self.assertEqual(pt.destination(rev,pt.positions(rev,SIZE),.8),(1100,740))
        with self.assertRaises(Halt):pt.positions(r,(190,880))

    def test_local_popup_anchor(self):
        r=word('click',((1100,950),(1090,680)),True)
        self.assertEqual(pt.positions(r,(1400,800)),[(1265,742),(1255,472)])

    def test_slider_position_and_click(self):
        r=word('slider',((100,955),(1135,955)))
        self.f=frame((1600,900),(100,847),extra=[(1500,847)])
        native.run(self.w,self.d,r,'60%')
        self.assertEqual(self.pos,(955,877))
        self.assertEqual(self.flags,[2,4])

    def test_input_bounds(self):
        for a in ['101%','NaN','-1','10秒','30;click','',None]:
            with self.assertRaises(Halt):pt.parameter('slider',a)
        self.assertEqual(pt.parameter('slider','百分之80'),.8)
        for v in ('','abc\n', 'x'*81):
            with self.assertRaises(Halt):pt.parameter('text',v)

    def test_dpi_or_covered_or_different_icon_no_click(self):
        self.dpi=96
        with self.assertRaises(Halt):native.run(self.w,self.d,word())
        self.dpi=144
        self.blocked=True
        with self.assertRaises(Halt):native.run(self.w,self.d,word())
        self.blocked=False
        self.f=frame(xy=(300,220))
        with self.assertRaises(Halt):native.run(self.w,self.d,word())
        self.assertEqual(self.flags,[])

    def test_drag_f8_releases_button(self):
        r=word('drag',((52,268),(160,272)))
        self.f=frame(extra=[(160,272)])
        def moved(x,y):
            self.stopped=self.held
            return self.move(x,y)
        self.w.move.side_effect=moved
        with self.assertRaisesRegex(Halt,'停止'):
            native.run(self.w,self.d,r)
        self.assertEqual(self.flags,[2,4])
        self.assertFalse(self.held)
        self.assertNotEqual(self.pos,(175,302))

    def test_click_types(self):
        for op,option,expected in [('hover',None,[]),('double',None,[2,4,2,4]),('right',None,[8,16]),('wheel',-2,[2048])]:
            self.flags.clear()
            native.run(self.w,self.d,word(op,option=option))
            self.assertEqual(self.flags,expected)

    def test_drag_slider_unique_thumb_only(self):
        r=word('slide_drag',((50,300),(300,300),(150,300)))
        pts=pt.positions(r,SIZE)
        self.assertEqual(native.thumb(r,pts,frame(xy=(123,300)),lambda:None),(123,300))
        with self.assertRaises(Halt):
            native.thumb(r,pts,frame(xy=(110,300),extra=[(256,300)]),lambda:None)

    def test_hotkey_and_text_never_blindly_sent(self):
        with patch.object(native,'focus_info',return_value=MagicMock(caret=True)),patch('hotkeys.send') as send:
            with self.assertRaises(Halt):native.run(self.w,self.d,word('key',option='CTRL+F'))
            send.assert_not_called()
        self.w.keys=MagicMock()
        with patch.object(native,'Probe'),patch.object(native,'focused_edit',return_value=({'rect':[20,240,120,64]},(1,),'原文')):
            with self.assertRaisesRegex(Halt,'已有内容'):native.run(self.w,self.d,word('text'),'三体')
        self.w.keys.assert_not_called()

    def test_no_input_on_capture_and_esc(self):
        keys=(116,117,118)
        def fake(*a):
            yield 116
            self.move(115,260)
            yield 117
        with patch.object(point_ui,'hotkey_stream',fake):
            _,r,_,_=point_ui.acquire(self.w,HOME,'click',keys,self.cancel,None)
            self.assertTrue(r['local'])
            self.assertEqual(len(r['points']),2)
        def esc(*a):yield 27
        with patch.object(point_ui,'hotkey_stream',esc),self.assertRaises(Halt):
            point_ui.acquire(self.w,HOME,'click',keys,self.cancel,None)
        self.assertEqual(self.flags,[])

    def test_persistence_reimport_and_tamper(self):
        r=word()
        a,b=pt.Library(),pt.Library()
        a.save([r])
        with self.assertRaises(Halt):b.save([r])
        with self.assertRaises(Halt):a.save([r])
        data=pt.encode(pt.Library().rows.values())
        self.assertEqual(pt.decode(data),a.rows)
        for bad in (dict(r,mode='eval'),dict(r,script=''),dict(r,mode='key',option='ALT+F4'),
                    dict(r,size=[True,100]),dict(r,local=True)):
            with self.assertRaises(Halt):pt.encode([bad])
        a.save([],remove=pt.address(r))
        self.assertFalse(pt.Library().rows)

    def test_actual_worker_one_shot_and_preview_invalidation(self):
        r=word()
        book=pt.Library()
        book.save([r])
        api=WindowsPilot(self.w)
        api.list_windows()
        k=pt.address(r)
        preview=api.preview_skill(HOME,k)
        book.save([dict(r,mode='right')],remove=k)
        with self.assertRaises(ValueError):api.execute_skill(preview['ticket'],confirmed=True)
        self.assertFalse(self.flags)
        ticket=api.preview_skill(HOME,k)['ticket']
        api.execute_skill(ticket,confirmed=True)
        drain(api)
        self.assertEqual(api.get_status()['result']['status'],'PENDING')
        self.assertEqual(self.flags,[8,16])
        with self.assertRaises(ValueError):api.execute_skill(ticket,confirmed=True)
        api.book.remove(k,confirmed=True)
        self.assertNotIn(k,pt.Library().rows)


    def test_owned_popup_can_be_taught_without_recording_main(self):
        self.front=41
        self.w.get_window=lambda h,flag:11 if h==41 else None
        self.w.window_title=lambda h:'设置' if h==41 else '腾讯视频'
        def press(*a):yield 117
        with patch.object(point_ui,'hotkey_stream',press):
            _,record,_,active=point_ui.acquire(self.w,HOME,'click',(116,117,118),self.cancel,None)
            self.assertEqual(record['role'],'owned')
            self.assertEqual(active,(41,29872,'设置'))
            self.w.pid=lambda h:411
            with self.assertRaises(Halt):
                point_ui.acquire(self.w,HOME,'click',(116,117,118),self.cancel,None)
        self.assertFalse(self.flags)

    def test_register_failure_frees_every_claimed_key(self):
        register=MagicMock(side_effect=[1,1,0])
        unregister=MagicMock()
        self.w.bind=MagicMock(side_effect=[register,unregister,MagicMock()])
        with self.assertRaisesRegex(Halt,'占用'):
            next(point_ui.hotkey_stream(self.w,self.cancel,(116,117,118)))
        self.assertEqual([c.args[1] for c in unregister.call_args_list],[116,117])

    def test_text_empty_and_confirmed_focus(self):
        self.w.keys=MagicMock()
        identity=({'rect':[20,234,120,70]},(1,2))
        with patch.object(native,'Probe'),patch.object(native,'focused_edit',
                side_effect=[(*identity,''),(*identity,''),(*identity,'三体')]):
            self.assertIn('已读回',native.run(self.w,self.d,word('text'),'三体'))
        self.w.keys.assert_called_once_with('三体')
