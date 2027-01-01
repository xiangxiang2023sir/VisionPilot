"""Exercise the public API, including asynchronous dispatch, without an OS desktop."""
import ast
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from core import Halt
from demo import DemoPilot
from windows_runtime import WindowsPilot

ROOT = Path(__file__).parent
CALC = 'profile/Calculator/'
NOTE = 'profile/Notepad/'


def drain(api):
    events = []
    end = time.monotonic()+6
    while api.get_status()['busy']:
        events.extend(api.poll())
        if time.monotonic()>end:
            raise AssertionError('missing terminal event')
        time.sleep(.002)
    return events


class APIContract(unittest.TestCase):
    def setUp(self):
        self.api = DemoPilot()
        self.calc, self.note = [r['target'] for r in self.api.list_windows()]
        self.rows = self.api.list_actions()

    def preview(self):
        return self.api.preview(self.calc,CALC+'W004')

    def lesson(self, **opts):
        methods = [{'action':'HOTKEY','focus':'non_edit','sequence':[['ESC'],['7']]}]
        return self.api.preview_lesson(self.calc,'写入 7','计算器',methods,**opts)

    def run_action(self,target,key,value=''):
        p = self.api.preview(target,key,value)
        self.api.execute(p['ticket'],confirmed=True)
        events = drain(self.api)
        self.assertEqual(events[-1][0],'profile')
        return self.api.get_status()['result']

    def test_catalog_separate_same_workflow_id(self):
        self.assertEqual(len(self.rows),7)
        self.assertEqual(len(set(a['id'] for a in self.rows)),7)
        apps = self.api.list_apps()
        self.assertEqual(sorted(len(a['actions']) for a in apps),[2,5])
        json.dumps([apps,self.rows,self.preview(),self.api.get_status()])

    def test_declined_preview_cannot_be_reused(self):
        ticket = self.preview()['ticket']
        for confirmed in (False,True):
            with self.assertRaises(Halt):
                self.api.execute(ticket,confirmed=confirmed)
        self.assertEqual(self.api.get_status()['job'],0)

    def test_refresh_and_new_preview_invalidate_ticket(self):
        for update in (self.api.list_actions,self.api.list_windows,self.preview):
            ticket = self.preview()['ticket']
            update()
            with self.assertRaises(Halt):
                self.api.execute(ticket,confirmed=True)

    def test_preview_data_does_not_change_plan(self):
        plan = self.preview()
        plan.update(name='x', preview='x', target=self.note)
        job = self.api.execute(plan['ticket'],confirmed=True)
        with self.assertRaises(Halt):
            self.api.capture(self.note)
        events = drain(self.api)
        self.assertEqual(events[-1][1][0].status,'SUCCESS')
        self.assertEqual(self.api.number,'3')
        self.assertEqual(self.api.get_status()['job'],job)
        with self.assertRaises(Halt):
            self.api.execute(plan['ticket'],confirmed=True)
        logs = self.api.get_logs()
        self.assertTrue(any('HOTKEY' in row['message'] for row in logs))
        logs[0]['message'] = 'tampered'
        self.assertNotEqual(self.api.get_logs()[0]['message'],'tampered')

    def test_thread_affinity_and_stop(self):
        errors = []
        def other_thread():
            try:
                self.api.capture(self.calc)
            except Halt as exc:
                errors.append(str(exc))
            self.api.stop()
        self.api.execute(self.preview()['ticket'],confirmed=True)
        t = threading.Thread(target=other_thread)
        t.start()
        t.join()
        self.assertTrue(errors)
        self.assertTrue(self.api.get_status()['stopping'])
        drain(self.api)
        self.assertIn(self.api.get_status()['result']['status'],('STOPPED','PENDING'))
        self.assertFalse(self.api.busy)

    def test_no_fake_target_or_wrong_application(self):
        with self.assertRaises(Halt):
            self.api.capture((1234,5678,'计算器'))
        result = self.run_action(self.note,CALC+'W001')
        self.assertFalse(result['executed'])
        self.assertEqual(result['status'],'NEED_LEARNING')

    def test_notepad_goals(self):
        self.assertEqual(self.run_action(self.note,NOTE+'W001','三体')['status'],'SUCCESS')
        self.assertEqual(self.run_action(self.note,NOTE+'W001','三体')['status'],'ALREADY_DONE')
        self.assertEqual(self.run_action(self.note,NOTE+'W002')['status'],'SUCCESS')
        self.assertEqual(self.api.text,'三体')
        self.assertTrue(self.api.selected)

    def test_demo_isolation_and_delete(self):
        with patch('lessons.root',side_effect=AssertionError),patch('lessons.save',side_effect=AssertionError):
            draft = self.lesson()
            saved = self.api.teach(draft['ticket'],confirmed=True)
            self.assertIsNone(saved['job'])
            self.assertEqual(self.api.number,'3')
            self.assertEqual(self.api.list_actions()[-1]['id'],saved['id'])
            self.assertEqual(len(DemoPilot().list_actions()),7)
            with self.assertRaises(Halt):
                self.api.delete_lesson(saved['id'])
            with self.assertRaises(Halt):
                self.api.delete_lesson(CALC+'W001',confirmed=True)
            self.api.delete_lesson(saved['id'],confirmed=True)
            self.assertEqual(len(self.api.list_actions()),7)

    def test_save_and_execute_once(self):
        ticket = self.lesson(verify='integer',result_id='CalculatorResults',expected='7')['ticket']
        self.assertEqual(self.api.teach(ticket,confirmed=True,run=True)['job'],1)
        drain(self.api)
        self.assertEqual(self.api.number,'7')
        self.assertTrue(self.api.get_status()['result']['verified'])
        with self.assertRaises(Halt):
            self.api.teach(ticket,confirmed=True,run=True)

    def test_separate_preview_types(self):
        with self.assertRaises(Halt):
            self.api.execute(self.lesson()['ticket'],confirmed=True)
        with self.assertRaises(Halt):
            self.api.teach(self.preview()['ticket'],confirmed=True)
        self.assertFalse(self.api.lessons)

    def test_pending_manual_image_is_not_an_input_source(self):
        self.api.teach(self.lesson()['ticket'],confirmed=True,run=True)
        kind,(result,frame) = drain(self.api)[-1]
        self.assertEqual((kind,result.status),('profile','PENDING'))
        self.assertIsNotNone(frame)
        with self.assertRaises(Halt):
            self.api.anchor(self.calc,frame,(1,1,2,2))

    def test_demo_capture_and_stale_images(self):
        self.api.capture(self.calc)
        frame = drain(self.api)[-1][1][0]
        self.assertTrue(frame.png().startswith(b'\x89PNG'))
        box = (250,110,251,111)
        self.assertEqual(self.api.anchor(self.calc,frame,box)['x'],250)
        self.assertEqual(self.api.list_controls(self.calc,frame.pos(box))[-1],'num2Button')
        with self.assertRaises(Halt):
            self.api.anchor(self.note,frame,box)
        self.api.list_windows()
        with self.assertRaises(Halt):
            self.api.anchor(self.calc,frame,box)

    def test_demo_never_imports_live_or_ui_modules(self):
        code = """import sys, demo
api = demo.DemoPilot()
api.list_apps()
assert not {'desktop','windows_runtime','tkinter','vision','windows_port'}.intersection(sys.modules)
"""
        subprocess.run([sys.executable,'-c',code],cwd=ROOT,check=True)
        with self.assertRaises(Halt):
            self.api.open_app('app.exe',confirmed=True)
        with self.assertRaises(Halt):
            self.api.operate('play',self.calc,confirmed=True)
        self.assertEqual(self.api.record_chord([],38,4,'a'),['CTRL','A'])

    def test_ui_modules_do_not_call_native_adapters(self):
        for name in ('main.py','profile_ui.py','teach_ui.py','trial.py','ui_kit.py','ui_format.py'):
            tree = ast.parse((ROOT/name).read_text(encoding='utf8'))
            modules = set()
            for node in ast.walk(tree):
                if isinstance(node,ast.Import):
                    modules.update(i.name for i in node.names)
                elif isinstance(node,ast.ImportFrom):
                    modules.add(node.module)
            self.assertFalse(modules.intersection({'desktop','subprocess','ctypes','engine','profiles',
                'windows_port','windows_runtime','lessons','playback','vision','hotkeys'}),name)


class LiveAdapterContract(unittest.TestCase):
    def setUp(self):
        self.win = w = MagicMock()
        self.target = (10,100,'计算器')
        w.listing.return_value = ([self.target],['计算器'])
        w.pid.return_value = 100
        w.pressed.return_value = False
        w.visible.return_value = True
        w.minimized.return_value = False
        w.Desktop.return_value.active = False
        self.api = WindowsPilot(w)
        self.api.list_windows()

    def test_changed_pid_rejected_before_activation(self):
        self.win.pid.return_value = 123
        with self.assertRaises(Halt):
            self.api.capture(self.target)
        self.win.activate.assert_not_called()
        self.assertFalse(self.api.busy)

    def test_exact_desktop_and_same_worker(self):
        import engine
        with patch('lessons.root',side_effect=OSError),patch('windows_runtime.WindowsPort') as port, \
                patch('windows_runtime.engine.run') as run:
            self.api.list_actions()
            ticket = self.api.preview(self.target,CALC+'W004')['ticket']
            run.return_value = engine.Result('PENDING',10,'HOTKEY','',True,False,1,'E3002','未确认')
            port.return_value.frame = None
            self.api.execute(ticket,confirmed=True)
            self.api.stop()
            drain(self.api)
            self.assertEqual(self.api.get_status()['result']['status'],'PENDING')
            run.assert_called_once()
            self.win.Desktop.assert_called_once_with(self.target,self.api.cancel)
            self.assertIn('ESC',run.call_args.args[0].preview())

    def test_confirmation_required_for_model_and_manual_actions(self):
        from core import Frame
        self.win.Desktop.return_value.capture.return_value = Frame('1',(0,0,4,4),bytes(48),0)
        self.api.capture(self.target)
        frame = drain(self.api)[-1][1][0]
        with patch('windows_runtime.Model') as model:
            for mode in ('preview','auto','identify','focus','type','enter','profile','unknown'):
                with self.assertRaises(Halt):
                    self.api.operate(mode,self.target,frame=frame,area=(1,1,2,2),term='三体')
            model.assert_not_called()
            self.win.Desktop.return_value.perform.assert_not_called()
