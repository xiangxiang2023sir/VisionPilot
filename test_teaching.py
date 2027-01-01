"""Simulated Windows tests. Never register hooks or send native input."""
import ctypes as C
from ctypes import wintypes as W
import json
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from core import Halt
import engine
import hotkeys
import lessons
import profiles
import test_desktop
import test_profiles


def shortcut(*chords,focus='non_edit'):
    return dict(action='HOTKEY',focus=focus,sequence=list(chords))


def lesson(methods,**kwargs):
    return lessons.build('计算','ApplicationFrameHost.exe','ApplicationFrameWindow',
                         '计算器',methods,**kwargs)


def batch(count,events):
    return [(e.data.k.vk,e.data.k.flags) for e in events[:count]]


class ShortcutTests(unittest.TestCase):
    def test_capture(self):
        self.assertEqual(hotkeys.from_event(65,{16,17}.__contains__),['CTRL','SHIFT','A'])
        self.assertEqual(hotkeys.from_event(32,lambda k:False),['SPACE'])
        self.assertIsNone(hotkeys.from_event(17,lambda k:False))
        with self.assertRaises(ValueError):hotkeys.from_event(119,lambda k:False)
        with self.assertRaises(ValueError):hotkeys.from_event(65,{91}.__contains__)

    def test_invalid_shortcuts(self):
        for keys in ([],[['A']]*9,[['CTRL']],['CTRL','A'],[['ALT','F4']],[['F8']],
                     [['CTRL','CTRL','A']],[['A','B']],[['WIN','R']],[['ALT','TAB']],
                     [['CTRL','ESC']],[['CTRL','SHIFT','F8']],[['ALT','SPACE']]):
            with self.subTest(keys=keys),self.assertRaises(ValueError):
                lesson([shortcut(*keys)])

    def test_down_reverse_up(self):
        w=test_desktop.load_fake()
        calls=[]
        w.send=lambda n,a,size:calls.append(batch(n,a)) or n
        hotkeys.send(w,['CTRL','SHIFT','LEFT'])
        self.assertEqual(calls,[[(17,0),(16,0),(37,1),(37,3),(16,2),(17,2)]])

    def test_partial_send_only_releases(self):
        for accepted in range(4):
            with self.subTest(accepted=accepted):
                w=test_desktop.load_fake()
                calls=[]
                def send(n,a,size):
                    calls.append(batch(n,a))
                    return accepted if len(calls)==1 else n
                w.send=send
                with self.assertRaises(Halt):hotkeys.send(w,['CTRL','A'])
                self.assertEqual(calls[1:], [[],[[(17,2)]],[[(65,2),(17,2)]],[[(17,2)]]][accepted])

    def test_persist_reload_remove_without_images(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,LOCALAPPDATA=tmp):
            doc=lesson([shortcut(['CTRL','A']),dict(method='uia',id='num2Button')])
            path=lessons.save(doc)
            self.assertEqual(json.loads(path.read_text(encoding='utf8')),doc)
            plan=lessons.load(path).compile('W1')
            self.assertLess(plan.preview().index('CTRL+A'),plan.preview().index('num2Button'))
            another=lessons.save(doc)
            self.assertNotEqual(path,another)
            lessons.remove(path)
            self.assertFalse(path.exists())
            self.assertTrue(another.exists())
            another.write_text('{"app":1,"app":2}')
            with self.assertRaises(profiles.Invalid):lessons.load(another)

    def test_catalog_unique_hit(self):
        b=dict(id='num2Button',kind='ControlType.Button',x=100,y=100,w=30,h=30)
        t=dict(b,id='CalculatorResults',kind='ControlType.Text')
        self.assertEqual(lessons.catalog([b,t],(115,115)),(['num2Button'],['CalculatorResults'],'num2Button'))
        self.assertIsNone(lessons.catalog([b,b],(115,115))[2])
        self.assertIsNone(lessons.catalog([b,dict(b,id='duplicate')],(115,115))[2])

    def test_invalid_methods(self):
        for methods in ([],[shortcut(['A'])]*4,[shortcut(['A'],focus='any')],
                        [dict(method='uia',id='??')]):
            with self.assertRaises(profiles.Invalid):lesson(methods)

    def test_version_compatibility(self):
        p=test_profiles.notepad()
        p.app['schema_version']='0.1'
        p.workflows.pop('W002')
        p.workflows.pop('W003')
        p.pages.pop('Find')
        legacy=profiles.Profile(p.app,p.pages,p.controls,p.functions,p.workflows)
        self.assertIn('INPUT',legacy.compile('W001','测试').preview())
        doc=lesson([shortcut(['A'])])
        doc['app']['schema_version']='0.1'
        with self.assertRaises(profiles.Invalid):profiles.Profile(**doc)


class ExecutionTests(unittest.TestCase):
    setUp=test_profiles.PortTests.setUp
    inspect=test_profiles.PortTests.inspect
    execute=test_profiles.PortTests.execute
    note=test_profiles.PortTests.note

    def plan(self,methods=None):
        methods=methods or [shortcut(['2']),dict(method='uia',id='num2Button')]
        doc=lesson(methods,verify='integer',result_id='CalculatorResults',expected='2')
        return profiles.Profile(**doc).compile('W1')

    def capture_keys(self,effect=None):
        self.editor=10
        def send(n,a,size):
            self.command.append(batch(n,a))
            if effect:effect()
            return n
        self.w.send=send

    def test_preferred_key_skips_button_probe(self):
        self.capture_keys(lambda:setattr(self,'display','2'))
        result=self.execute(self.plan())
        self.assertEqual(result.status,'SUCCESS',result)
        self.assertEqual(self.command,[[(50,0),(50,2)]])
        self.assertTrue(all(c.args[1]=='CalculatorResults' for c in self.probe.query.call_args_list))

    def test_inapplicable_scope_can_use_button(self):
        result=self.execute(self.plan())
        self.assertEqual(result.status,'SUCCESS',result)
        self.assertEqual(self.command,[(260,150)])

    def test_click_first(self):
        self.capture_keys()
        plan=self.plan([dict(method='uia',id='num2Button'),shortcut(['2'])])
        self.assertEqual(self.execute(plan).status,'SUCCESS')
        self.assertEqual(self.command,[(260,150)])

    def test_no_fallback_on_timeout(self):
        self.capture_keys()
        result=self.execute(self.plan())
        self.assertEqual(result.status,'PENDING')
        self.assertEqual(len(self.command),1)
        self.assertEqual(self.pos,(1,1))

    def test_missing_control_vs_ambiguous(self):
        self.capture_keys(lambda:setattr(self,'display','2'))
        plan=self.plan([dict(method='uia',id='missing'),shortcut(['2'])])
        def inspect(*args):
            if args[1]=='missing':raise engine.Unavailable('E2002','缺失')
            return self.inspect(*args)
        self.probe.query.side_effect=inspect
        self.assertEqual(self.execute(plan).status,'SUCCESS')
        self.assertEqual(self.command,[[(50,0),(50,2)]])

    def test_ambiguous_button_blocks_all(self):
        self.capture_keys()
        plan=self.plan([dict(method='uia',id='duplicate'),shortcut(['2'])])
        def inspect(*args):
            if args[1]=='duplicate':raise engine.Blocked('E2002','不唯一')
            return self.inspect(*args)
        self.probe.query.side_effect=inspect
        self.assertFalse(self.execute(plan).executed)
        self.assertFalse(self.command)

    def test_no_retry_short_write(self):
        self.editor=10
        self.w.send=Mock(return_value=0)
        result=self.execute(self.plan())
        self.assertEqual(result.status,'PENDING')
        self.w.send.assert_called_once()
        self.assertEqual(self.pos,(1,1))

    def test_sequence(self):
        self.capture_keys(lambda:setattr(self,'display','3'))
        result=self.execute(test_profiles.calculator().compile('W004'))
        self.assertTrue(result.verified,result)
        self.assertEqual([c[0][0] for c in self.command],[27,49,107,50,13])

    def test_cancel_mid_sequence(self):
        self.capture_keys(self.d.cancel.set)
        result=self.execute(self.plan([shortcut(['1'],['2']),dict(method='uia',id='num2Button')]))
        self.assertEqual(result.status,'PENDING')
        self.assertEqual(self.command,[[(49,0),(49,2)]])

    def test_focus_change_mid_sequence(self):
        self.capture_keys(lambda:setattr(self,'editor',39))
        result=self.execute(test_profiles.calculator().compile('W004'))
        self.assertEqual(result.status,'PENDING')
        self.assertEqual(len(self.command),1)

    def test_foreground_lost_before_send(self):
        self.capture_keys()
        self.front=55
        self.assertFalse(self.execute(self.plan()).executed)
        self.assertFalse(self.command)

    def test_guard_stops_on_external_cover(self):
        self.capture_keys()
        self.w.unobstructed.side_effect=Halt('遮挡')
        self.assertFalse(self.execute(self.plan()).executed)
        self.assertFalse(self.command)

    def test_ctrl_a_readback_without_reading_text(self):
        self.note()
        self.capture_keys()
        self.editor=39
        original=self.w.bind
        def selection(h,msg,start,end,flags,timeout,result):
            if msg==0xE:
                C.cast(result,C.POINTER(C.c_size_t)).contents.value=4
            else:
                self.assertEqual(msg,0xB0)
                C.cast(end,C.POINTER(W.DWORD)).contents.value=4
            return 1
        self.w.bind=lambda lib,name,*args:selection if name=='SendMessageTimeoutW' else original(lib,name,*args)
        result=self.execute(test_profiles.notepad().compile('W002'))
        self.assertEqual(result.status,'SUCCESS',result)
        self.assertEqual(self.command,[[(17,0),(65,0),(65,2),(17,2)]])

    def test_manual_snapshot_stays_pending(self):
        self.capture_keys()
        self.w.grab=lambda rect:bytes(rect[2]*rect[3]*3)
        result=self.execute(profiles.Profile(**lesson([shortcut(['1'])])).compile('W1'))
        self.assertEqual(result.status,'PENDING')
        self.assertIsNotNone(self.port.frame)
        self.assertEqual(len(self.command),1)
