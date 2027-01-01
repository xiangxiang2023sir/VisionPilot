"""Dictionary contract, including real offline dispatch and mock UI consent."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import dictionary as fmt
from demo import CALC, NOTE, LAB, DemoPilot
from test_pilot import drain

KEY = dict(action='HOTKEY', focus='non_edit', sequence=[['ESC']])
WORD = dict(name='清零示例', methods=[KEY], verify='integer', result_id='CalculatorResults',
            expected='0', before='3')


class BookTests(unittest.TestCase):
    def setUp(self):
        self.api = DemoPilot()
        self.api.list_windows()
        self.book = self.api.book
        self.data = fmt.encode('calculator.exe', [WORD])

    def teach(self, word=WORD):
        d = self.api.preview_lesson(CALC, suffix=CALC[2], exact=True, **word)
        return self.api.teach(d['ticket'], confirmed=True)['id']

    def install(self):
        d = self.book.preview_import(self.data, CALC)
        self.book.install(d['ticket'], confirmed=True)
        return self.api.list_skills('calculator.exe')[-1]

    def execute(self, target, key, params=None):
        d = self.api.preview_skill(target, key, params)
        self.api.execute_skill(d['ticket'], confirmed=True)
        return drain(self.api)[-1][1][0]

    def test_curated_atomic_skills_and_legacy_catalog(self):
        self.assertEqual({r['id'] for r in self.api.list_skills()},
                         {'builtin/clear','builtin/write','builtin/select'})
        self.assertEqual(len(self.api.list_actions()), 10)
        self.assertEqual(self.execute(CALC, 'builtin/clear').status, 'SUCCESS')
        self.assertEqual(self.api.number, '0')
        self.assertTrue(self.api.list_skills('calculator.exe')[0]['verified'])

    def test_parameter_and_idempotency(self):
        with self.assertRaises(ValueError):
            self.api.preview_skill(NOTE, 'builtin/write')
        with self.assertRaises(ValueError):
            self.api.preview_skill(CALC, 'builtin/clear', {'cmd':'ESC'})
        for expected in ('SUCCESS', 'ALREADY_DONE'):
            self.assertEqual(self.execute(NOTE, 'builtin/write', {'text':'词典'}).status, expected)
        self.assertEqual(self.execute(NOTE, 'builtin/select').status, 'SUCCESS')
        self.assertEqual(self.api.text, '词典')

    def test_preview_cancel_and_single_use(self):
        d = self.api.preview_skill(CALC, 'builtin/clear')
        for confirmed in (False, True):
            with self.assertRaises(ValueError):
                self.api.execute_skill(d['ticket'], confirmed=confirmed)
        self.assertEqual(self.api.get_status()['job'], 0)
        d = self.api.preview_skill(CALC, 'builtin/clear')
        self.api.list_windows()
        with self.assertRaises(ValueError):
            self.api.execute_skill(d['ticket'], confirmed=True)

    def test_wrong_software_and_changed_window(self):
        with self.assertRaises(ValueError):
            self.api.preview_skill(NOTE, 'builtin/clear')
        with self.assertRaises(ValueError):
            self.book.preview_import(self.data, NOTE)
        with self.assertRaises(ValueError):
            self.book.preview_import(self.data, LAB)
        ticket = self.book.preview_import(self.data, CALC)['ticket']
        with patch.object(self.api, 'describe_window', return_value=('Calculator.exe','Other','计算器')):
            with self.assertRaises(ValueError):
                self.book.install(ticket, confirmed=True)
        self.assertEqual(self.api.get_status()['job'], 0)

    def test_local_rebinding_and_privacy(self):
        key = self.teach()
        self.book.register(CALC, '不应分享的软件别名')
        data = self.book.export('calculator.exe', [key])
        self.assertEqual(fmt.parse(data)['words'], [WORD])
        for private in ('不应分享', '计算器', 'ApplicationFrameWindow', 'dpi', 'verified', 'ticket', key):
            self.assertNotIn(private, data.decode())
        self.assertFalse(self.book.path)
        self.assertEqual(self.api.number, '3')

    def test_import_no_dispatch_verified_only_after_success(self):
        d = self.book.preview_import(self.data, CALC)
        with self.assertRaises(ValueError):
            self.book.install(d['ticket'])
        with self.assertRaises(ValueError):
            self.book.install(d['ticket'], confirmed=True)
        self.assertEqual(len(self.api.list_skills('calculator.exe')), 1)
        row = self.install()
        self.assertFalse(row['verified'])
        self.assertEqual(self.api.get_status()['job'], 0)
        self.assertEqual(self.execute(CALC, row['id']).status, 'SUCCESS')
        self.assertTrue(self.api.list_skills()[-1]['verified'])
        self.assertEqual(self.api.number, '0')
        row = self.install()
        self.assertFalse(row['verified'])
        outcome = self.execute(CALC, row['id'])
        self.assertFalse(outcome.executed)
        self.assertFalse(self.api.list_skills()[-1]['verified'])

    def test_import_replace_preserves_taught_delete_requires_confirmation(self):
        local = self.teach()
        row = self.install()
        self.assertEqual(self.book.preview_import(self.data, CALC)['replaces'], 1)
        self.install()
        self.assertEqual(len(self.api.list_skills('calculator.exe')), 3)
        self.book.rename(row['id'], '重命名')
        self.assertEqual(self.api.list_skills()[-1]['name'], '重命名')
        for key in (row['id'], local):
            with self.assertRaises(ValueError):
                self.book.remove(key)
            self.book.remove(key, confirmed=True)
        with self.assertRaises(ValueError):
            self.book.remove('builtin/clear', confirmed=True)
        self.assertEqual(len(self.api.list_skills('calculator.exe')), 1)

    def test_manual_screenshot_is_unverified(self):
        row = self.install_manual()
        self.assertEqual(self.execute(CALC, row['id']).status, 'PENDING')
        self.assertFalse(self.api.list_skills()[-1]['verified'])

    def install_manual(self):
        self.data = fmt.encode('calculator.exe', [dict(name='清零', methods=[KEY], verify='manual')])
        return self.install()

    def test_builtins_are_references_only(self):
        self.install()
        data = self.book.export('calculator.exe', ['builtin/clear'])
        self.assertEqual(fmt.parse(data)['words'], [dict(builtin='clear')])
        d = self.book.preview_import(data, CALC)
        self.assertEqual((d['count'],d['replaces']), (0,0))
        self.book.install(d['ticket'], confirmed=True)
        self.assertEqual(len(self.api.list_skills('calculator.exe')), 2)

    def test_coordinate_fallback_omitted_but_all_checks_preserved(self):
        anchor = dict(method='anchor',anchor='top_left',x=20,y=110,width=400,height=160,dpi=96)
        key = self.teach(dict(WORD, methods=[KEY, anchor]))
        self.assertTrue(self.api.list_skills()[-1]['omits_anchor'])
        self.assertEqual(fmt.parse(self.book.export('calculator.exe',[key]))['words'], [WORD])
        key = self.teach(dict(WORD, methods=[anchor]))
        self.assertFalse(self.api.list_skills()[-1]['portable'])
        with self.assertRaises(ValueError):
            self.book.export('calculator.exe',[key])

    def test_portable_shortcut_and_control(self):
        word = dict(WORD, methods=[KEY, dict(method='uia',id='clearButton')])
        key = self.teach(word)
        self.assertEqual(fmt.parse(self.book.export('calculator.exe',[key]))['words'],[word])

    def test_illegal_documents(self):
        for data in (b'{}', b'{"x":0,"x":1}', b' '* (fmt.LIMIT+1), b'\xff', b'[]',
                     self.data.replace(b'1.0',b'2.0'), self.data.replace(b'"words"',b'"script"')):
            with self.subTest(data=data[:30]), self.assertRaises(ValueError):
                fmt.parse(data)
        for words in ([], [WORD]*2, [WORD]*65, [None], [dict(builtin='select')],
                      [dict(WORD, api_key='secret')], [dict(WORD, before=None)],
                      [dict(WORD, name='C:/my/path')], [dict(WORD, expected='a@b.net')],
                      [dict(WORD, methods=[dict(method='anchor')])],
                      [dict(WORD, methods=[dict(KEY, sequence=[['F8']])])],
                      [dict(WORD, methods=[dict(KEY, sequence=[['ALT','F4']])])],
                      [dict(WORD, methods=[dict(KEY, sequence=[['1'],['2']])])],
                      [dict(WORD, methods=[dict(method='uia', id='ok', cmd='run')])]):
            with self.subTest(words=str(words)[:80]), self.assertRaises(ValueError):
                fmt.encode('calculator.exe', words)

    def test_real_index_roundtrip_and_atomic_write_failure(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp):
            self.api.demo = False
            from skillbook import SkillBook
            book = SkillBook(self.api)
            book.register(CALC, '计算器别名')
            d = book.preview_import(self.data, CALC)
            book.install(d['ticket'], confirmed=True)
            with patch.object(Path,'replace', side_effect=OSError), self.assertRaises(OSError):
                book.register(CALC, '不应生效')
            copy = SkillBook(self.api)
            self.assertEqual(copy.apps()['calculator.exe'], '计算器别名')
            self.assertEqual(copy.list_skills()[-1]['source'], '导入')
            self.assertEqual(len(list(book.path.parent.iterdir())), 1)

    def test_swapping_previews_invalidates_import(self):
        old = self.book.preview_import(self.data, CALC)
        self.api.preview_skill(CALC, 'builtin/clear')
        with self.assertRaises(ValueError):
            self.book.install(old['ticket'], confirmed=True)
        self.assertEqual(self.api.get_status()['job'], 0)

    def test_playback_uses_guarded_mode_and_no_stale_ticket(self):
        self.api.demo = False
        identity = ('QQLive.exe', 'Player', '腾讯视频')
        with patch.object(self.api,'describe_window',return_value=identity), patch.object(self.api,'operate') as send:
            p = self.api.preview_skill(CALC,'builtin/pause')
            self.api.list_actions()
            with self.assertRaises(ValueError):
                self.api.execute_skill(p['ticket'],confirmed=True)
            send.assert_not_called()
            p = self.api.preview_skill(CALC,'builtin/pause')
            self.api.execute_skill(p['ticket'],confirmed=True)
            send.assert_called_once_with('pause',CALC,confirmed=True)

    def home_module(self):
        spec = importlib.util.spec_from_file_location('home_test', Path(__file__).with_name('home.py'))
        ui = importlib.util.module_from_spec(spec)
        tk = MagicMock()
        with patch.dict(sys.modules, {'tkinter':tk, 'tkinter.simpledialog':tk.simpledialog}):
            spec.loader.exec_module(ui)
        return ui, tk

    def test_ai_requires_consent_before_learning_and_again_before_save(self):
        ui, tk = self.home_module()
        home = ui.Home.__new__(ui.Home)
        home.root, home.api = MagicMock(), MagicMock()
        home.target, home.task = CALC, '清零'
        home.credentials = lambda: ('https://example.invalid/chat/completions', 'model', 'secret')
        home.status = MagicMock()
        image = object()
        home.api.preview_lesson.return_value = dict(name='清零',page='计算器',preview='ESC',ticket='t')
        with patch.object(ui, 'review', side_effect=[False,True,False]) as consent:
            home.stage = 'capture'
            home.finish('result', (image,{},''))
            home.api.learn.assert_not_called()
            home.stage = 'capture'
            home.finish('result', (image,{},''))
            home.api.learn.assert_called_once_with(CALC,'清零',frame=image,
                                                   vision=home.credentials(),confirmed=True)
            self.assertNotIn('secret', str(consent.call_args))
            home.finish('result', (image,{'lesson':WORD},''))
            home.api.teach.assert_not_called()
            home.api.execute_skill.assert_not_called()

    def test_home_routes_and_sample_learning(self):
        ui, tk = self.home_module()
        root = MagicMock()
        root.winfo_screenwidth.return_value, root.winfo_screenheight.return_value = 1280, 720
        root.tk.call.return_value = 2.0
        tk.Listbox.return_value.curselection.return_value = (0,)
        tk.ttk.Treeview.return_value.selection.return_value = ()
        home = ui.Home(root, self.api, MagicMock())
        self.assertEqual(set(home.nav), {'我的软件', '词典库', '设置'})
        home.show('设置')
        home.show('词典库')
        home.show()
        with patch.object(ui,'choose',return_value=['sample']), patch.object(ui,'review') as review:
            review.return_value = False
            home.learn()
            self.assertFalse(self.api.lessons)
            review.return_value = True
            home.learn()
            self.assertEqual(len(self.api.lessons), 1)
            self.assertEqual(self.api.get_status()['job'], 0)
            home.test()
            self.assertEqual(drain(self.api)[-1][1][0].status, 'SUCCESS')
            self.assertEqual(self.api.number, '0')
