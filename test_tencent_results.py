import time
import unittest

from core import Frame, Halt
from tencent_results import find_result, player_readout


def line(text,x,y):
    return ((text,(x,y,x+len(text)*12,y+19)),)


def frame():
    width,height=980,800
    background=bytes([21,21,21])*width
    card=bytes([32,32,32])*width
    rows=[card if 172<=y<429 or 454<=y<731 else background for y in range(height)]
    return Frame('F1',(0,0,width,height),b''.join(rows),time.monotonic())


class TencentResultsTests(unittest.TestCase):
    def test_exact_season_and_reservation_before_playable_card(self):
        lines=[line('庆余年第三季',358,197),line('立即预约(388.5万人预约)',360,390),
               line('庆余年第二季',358,486),line('立即播放',361,686)]
        result=find_result(frame(),lines,'庆余年',2)
        self.assertEqual((result['status'],result['box_px']),('PLAYABLE',(361,686,409,705)))
        self.assertEqual(find_result(frame(),lines,'庆余年',3)['status'],'RESERVATION')
        with self.assertRaises(Halt):
            find_result(frame(),lines,'庆余年',None)

    def test_play_button_on_another_card_does_not_authorize_click(self):
        lines=[line('三体',360,197),line('其他剧集',360,486),line('立即播放',361,686)]
        result=find_result(frame(),lines,'三体',None)
        self.assertEqual((result['status'],result['box_px']),('UNCONFIRMED',None))
        lines.append(line('三体',360,511))
        with self.assertRaises(Halt):
            find_result(frame(),lines,'三体',None)

    def test_player_needs_exact_title_and_clock_without_advertisement(self):
        lines=[line('庆余年第二季第01集',70,36),line('01:23 / 45:00',80,716)]
        self.assertEqual(player_readout(frame(),lines,'庆余年第二季'),83)
        with self.assertRaises(Halt):
            player_readout(frame(),lines,'庆余年第三季')
        with self.assertRaises(Halt):
            player_readout(frame(),lines+[line('跳过广告',325,650)],'庆余年第二季')
