"""Synthetic local playback and no-input vision tests."""
import json
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from core import Frame, Halt
import playback as p
from test_hover import PlayerReplay, POINT, draw, scene
from vision import Model


class LocalTests(unittest.TestCase):
    def setUp(self):
        self.frame=scene(draw('play',204))
        self.anchor,icon=p.landmark(self.frame,POINT)
        self.assertEqual(icon,'▶')

    def test_relocate_and_recognize_both_actions(self):
        for kind,expected in [('play','▶'),('pause','Ⅱ')]:
            frame=scene(draw(kind,255))
            box,icon=p.locate(frame,[self.anchor[0]-8,self.anchor[1]+6])
            self.assertEqual(icon,expected)
            self.assertEqual(box,POINT)

    def test_blank_wrong_or_invalid_location_stops(self):
        for anchor in [self.anchor,[-1,1],[True,True],None,{},[90,800]]:
            with self.subTest(anchor=anchor),self.assertRaises(Halt):
                p.locate(scene(bytes(6480)),anchor)
        with self.assertRaises(Halt):p.clock(self.frame,POINT)

    def test_local_clock_reads_digits_and_rejects_invalid_seconds(self):
        def clock_image(value):
            data=bytearray(self.frame.rgb)
            def bar(x,y,w,h):
                for row in range(y,y+h):
                    i=(row*400+x)*3
                    data[i:i+3*w]=bytes([255])*(3*w)
            for x,ch in zip((62,77,99,114),value):
                for y in (55,70):bar(x,y,12,4)
                for col in (x,x+8):bar(col,55,4,19)
                if ch=='8':bar(x,63,12,4)
            for y in (61,70):bar(92,y,4,4)
            return Frame('clock',self.frame.rect,bytes(data),self.frame.stamp)
        self.assertEqual(p.clock(clock_image('0808'),POINT),488)
        with self.assertRaises(Halt):p.clock(clock_image('0080'),POINT)

    def test_memory_only_contains_two_offsets(self):
        with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,LOCALAPPDATA=directory):
            with self.assertRaises(Halt):p.load()
            p.save(self.anchor)
            self.assertEqual(p.load(),[96,36])
            self.assertEqual(json.loads(p.profile_path().read_text()),[96,36])
            p.profile_path().write_text('broken')
            with self.assertRaises(Halt):p.load()

    def test_invalid_model_suggestions_not_used(self):
        answer=dict(frame_id=self.frame.fid,box_px=[83,149,109,179],icon='▶')
        self.assertEqual(p.suggestion(self.frame,answer),(POINT,'▶'))
        for extra in [dict(frame_id='stale'),dict(box_px=None),dict(icon='Ⅱ'),
                      dict(box_px=[1,2,400,199]),dict(box_px=[0,0,30,30])]:
            with self.assertRaises(Halt):p.suggestion(self.frame,{**answer,**extra})

    @patch('urllib.request.build_opener')
    def test_identification_uses_only_one_preview(self,opener):
        client=opener.return_value.open
        answer=dict(frame_id=self.frame.fid,box_px=[83,149,109,179],icon='▶')
        content=json.dumps(answer)
        client.return_value.__enter__.return_value.read.return_value=json.dumps(
            {'choices':[{'message':{'content':content}}]}).encode()
        model=Model('http://localhost:8080/v1/chat/completions','test','')
        self.assertEqual(model.identify(self.frame,2),answer)
        request=client.call_args.args[0].data
        self.assertEqual(request.count(b'data:image/png;base64,'),1)
        self.assertNotIn(b'keyword',request)
        self.assertNotIn(b'history',request)

    def test_player_click_rejects_parent_and_replaced_state(self):
        for parent in (True,False):
            player=PlayerReplay()
            if parent:player.w.ancestor=lambda hwnd,flag:player.fixture.PLAYER
            changed=draw('pause',204) if not parent else draw('play',204)
            with self.assertRaises(Halt):
                player.run(draw('play',204),changed,changed,op='player_click')
            player.w.click.assert_not_called()

    def test_wrong_window_never_clicked(self):
        player=PlayerReplay()
        player.fixture.titles[player.fixture.PLAYER]='其他软件'
        with self.assertRaises(Halt):p.run(player.d,p.PLAY,self.anchor,Mock())
        player.w.click.assert_not_called()
        player.w.grab.assert_not_called()


def paused(t):return POINT,'▶',t
def playing(t):return POINT,'Ⅱ',t


class GoalTests(unittest.TestCase):
    def setUp(self):
        self.desk=Mock()
        self.desk.capture.side_effect=lambda:scene(draw('play',204))
        self.desk.perform.return_value=None

    def execute(self,goal,*readings):
        with patch.object(p,'observe',side_effect=readings):
            return p.run(self.desk,goal,[96,36],Mock())

    def test_old_first_preview_never_triggers_second_click(self):
        result=self.execute(p.PLAY,paused(1195),paused(1195),paused(1195),
                            playing(1198),playing(1202))
        self.assertIn('确认播放',result[2])
        self.desk.perform.assert_called_once()
        self.assertEqual(self.desk.capture.call_count,5)
        self.assertGreaterEqual(self.desk.delay.call_args.args[0],2)

    def test_pause_requires_two_unchanged_readings(self):
        result=self.execute(p.PAUSE,playing(1208),playing(1210),playing(1211),
                            paused(1212),paused(1212))
        self.assertIn('确认暂停',result[2])
        self.desk.perform.assert_called_once()

    def test_repeat_goal_sends_no_click(self):
        self.execute(p.PAUSE,paused(10),paused(10))
        self.execute(p.PLAY,playing(10),playing(12))
        self.desk.perform.assert_not_called()

    def test_conflicting_or_ambiguous_initial_samples_stop(self):
        for a,b in [(playing(20),playing(20)),(paused(1),playing(3)),
                    (playing(30),playing(1)),(paused(1),paused(2)),(playing(1),playing(99))]:
            with self.assertRaises(Halt):self.execute(p.PAUSE,a,b)
        self.desk.perform.assert_not_called()

    def test_no_confirmation_never_toggles_again(self):
        with self.assertRaisesRegex(Halt,'未取得'):
            self.execute(p.PLAY,*([paused(10)]*6))
        self.desk.perform.assert_called_once()

    def test_unreadable_clock_may_only_add_read(self):
        self.execute(p.PLAY,paused(10),paused(10),Halt('首帧不清'),
                     Halt('读数不清'),playing(14),playing(16))
        self.desk.perform.assert_called_once()
        self.assertEqual(self.desk.capture.call_count,6)

    def test_post_click_overlay_never_retries(self):
        frame=scene(draw('play',204))
        self.desk.capture.side_effect=[frame,frame,Halt('遮挡')]
        with self.assertRaisesRegex(Halt,'遮挡'):
            self.execute(p.PLAY,paused(10),paused(10))
        self.desk.perform.assert_called_once()
