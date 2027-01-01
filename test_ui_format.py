"""Display helpers of the redesigned frontend. No GUI, desktop or network needed."""
import math
import unittest

import ui_format
from demo import DemoPilot


class ToneTests(unittest.TestCase):
    def test_pending_never_looks_like_success_or_plain_failure(self):
        for line in ('PENDING · 输入后停止', '已点击一次 · 结果待确认，勿重复点击',
                     '已点击一次 · 请核对新截图，勿盲目重试',
                     '{"status": "PENDING", "message": "已停止"}'):
            self.assertEqual(ui_format.tone(line), 'warn', line)

    def test_known_lines(self):
        cases = {'SUCCESS · 已回读并核实目标值': 'ok', '本地自测通过 · 点击、三体、回车': 'ok',
                 'STOPPED · 演示已停止': 'err', '已停止 · 请查看下方记录': 'err',
                 '正在操作，请勿移动鼠标 · 按住 F8 停止': 'busy', '演示执行中 · 本窗口按 F8 停止': 'busy',
                 '已请求停止，丢弃后续指令': 'warn', '请先截图并在图中选点': 'warn',
                 '10 · HOTKEY ': 'info', '先运行本地自测，无需联网': 'info'}
        for line, tone in cases.items():
            self.assertEqual(ui_format.tone(line), tone, line)


class OutcomeTests(unittest.TestCase):
    def test_pending_outcome_forbids_rerun(self):
        tone, title, message, detail = ui_format.outcome(dict(
            status='PENDING', step=20, action='SCREENSHOT', target='', executed=True,
            verified=False, duration_ms=10, error_code='E3002', message='等待核实'))
        self.assertEqual(tone, 'warn')
        self.assertIn('PENDING', title)
        self.assertEqual(message, '等待核实')
        for word in ('已执行', '未核实', 'E3002', '不要直接重跑'):
            self.assertIn(word, detail)

    def test_success_and_failure(self):
        ok = ui_format.outcome(dict(status='SUCCESS', step=20, action='READ_TEXT', executed=True,
                                    verified=True, duration_ms=645, error_code='', message='完成'))
        self.assertEqual(ok[0], 'ok')
        self.assertIn('645 ms', ok[3])
        self.assertNotIn('重跑', ok[3])
        self.assertEqual(ui_format.outcome(dict(status='FAILED', executed=False))[0], 'err')
        self.assertEqual(ui_format.outcome(dict(status='STOPPED'))[0], 'err')


class GeometryTests(unittest.TestCase):
    def test_large_frames_shrink_and_fit(self):
        for iw, ih, w, h in ((1920, 1080, 800, 500), (801, 10, 800, 500), (400, 1200, 900, 400),
                             (1280, 720, 1000, 560), (400, 160, 380, 200)):
            zoom, step = ui_format.fit(iw, ih, w, h)
            self.assertLess(zoom, step)
            self.assertLessEqual(iw * zoom, w * step)
            self.assertLessEqual(ih * zoom, h * step)
            self.assertLessEqual(iw * ih * zoom * zoom, 4_000_000)
        self.assertEqual(ui_format.fit(400, 160, 380, 200), (3, 4))
        self.assertEqual(ui_format.fit(1280, 720, 900, 560), (2, 3))
        # Big captures never build an enlarged intermediate copy: whole steps as before.
        self.assertEqual(ui_format.fit(1920, 1080, 1400, 800), (1, 2))
        self.assertEqual(ui_format.fit(3840, 2160, 800, 500), (1, 5))

    def test_small_frames_enlarge_but_fit(self):
        for iw, ih, w, h in ((400, 160, 760, 420), (400, 160, 1300, 600), (100, 80, 900, 700), (400, 160, 400, 160)):
            zoom, step = ui_format.fit(iw, ih, w, h)
            self.assertGreaterEqual(zoom / step, 1)
            self.assertLessEqual(zoom / step, 3)
            self.assertLessEqual(iw * zoom, w * step)
            self.assertLessEqual(ih * zoom, h * step)
        self.assertEqual(ui_format.fit(400, 160, 760, 420), (3, 2))
        self.assertEqual(ui_format.fit(0, 160, 760, 420), (1, 1))

    def test_pixel_mapping_is_integer_and_round_trips(self):
        self.assertEqual(ui_format.to_image(130, 57, 10, 7, 1, 3), (360, 150))
        for zoom, step in ((1, 1), (1, 2), (1, 3), (3, 2), (2, 1), (5, 2)):
            for x, y in ((0, 0), (17, 5), (399, 159)):
                cx, cy = ui_format.to_canvas(x, y, 20, 30, zoom, step)
                if zoom >= step:  # every frame pixel is visible and maps back exactly
                    back = ui_format.to_image(math.ceil(cx), math.ceil(cy), 20, 30, zoom, step)
                    self.assertEqual(back, (x, y))
                else:  # shrunk: a screen pixel stands for the first of `step` frame pixels
                    back = ui_format.to_image(math.floor(cx), math.floor(cy), 20, 30, zoom, step)
                    self.assertTrue(0 <= x - back[0] < step and 0 <= y - back[1] < step)
                self.assertTrue(all(type(v) is int for v in back))


class ListingTests(unittest.TestCase):
    def setUp(self):
        self.api = DemoPilot()
        self.target = self.api.list_windows()[0]['target']
        self.api.list_actions()

    def test_groups_cover_every_action_once_in_order(self):
        rows = self.api.list_actions()
        groups = ui_format.action_groups(rows)
        apps = list(dict.fromkeys(row['app'] for row in rows))  # no fixed count of apps
        self.assertEqual([name for name, _ in groups], apps)
        self.assertLess(apps.index('计算器'), apps.index('记事本'))
        self.assertEqual([i for _, items in groups for i in items], list(range(len(rows))))
        for row in rows:
            name = ui_format.action_name(row)
            self.assertNotIn('  /  ', name)
            self.assertTrue(name.endswith(row['id'].rsplit('/', 1)[-1]))

    def test_lessons_are_grouped_separately(self):
        methods = [{'action': 'HOTKEY', 'sequence': [['ESC'], ['7']], 'focus': 'non_edit'}]
        draft = self.api.preview_lesson(self.target, '清零后写七', '计算器', methods, 'integer',
                                         'CalculatorResults', '7')
        self.api.teach(draft['ticket'], confirmed=True)
        rows = self.api.list_actions()
        groups = dict(ui_format.action_groups(rows))
        self.assertEqual(list(groups)[-1], '本机示教 · Calculator.exe')
        lesson = rows[groups['本机示教 · Calculator.exe'][0]]
        self.assertTrue(lesson['local'])
        self.assertTrue(ui_format.action_name(lesson).startswith('清零后写七'))

    def test_preview_lines_keep_every_step(self):
        draft = self.api.preview(self.target, 'profile/Calculator/W004')
        rows = ui_format.preview_lines(draft['preview'])
        self.assertEqual(len(rows), len(draft['preview'].splitlines()))
        self.assertEqual(rows[0][:3], ('step', '10', 'HOTKEY'))
        self.assertEqual(ui_format.preview_lines('20  按顺序选一种方法\n    1. HOTKEY  7'),
                         [('step', '20', '按顺序选一种方法', ''), ('method', '1. HOTKEY  7')])


class ModelSummaryTests(unittest.TestCase):
    def test_key_never_shown(self):
        text = ui_format.model_summary('https://example.org/v1/chat/completions', 'vision', 'sk-secret')
        self.assertEqual(text, 'example.org · vision · 已填密钥')
        self.assertNotIn('secret', text)
        self.assertIn('未配置', ui_format.model_summary('', '', ''))
        self.assertEqual(ui_format.model_summary('http://127.0.0.1:8000/v1', '', ''), '配置不完整')


if __name__ == '__main__':
    unittest.main(verbosity=2)
