"""Replay the reported Tk layout order and exercise the controller without real input."""
import importlib.util
import sys
import os
from windows_runtime import WindowsPilot
import unittest
from pathlib import Path
from unittest.mock import MagicMock,patch
from core import Frame

RECT=(91,120,500,275)


def controller():
    spec=importlib.util.spec_from_file_location('trial_controller',Path(__file__).with_name('main.py'))
    module=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,{'desktop':MagicMock(),'tkinter':MagicMock()}), \
            patch.object(sys,'platform','win32'):
        sys.modules.pop('trial',None)
        spec.loader.exec_module(module)
    return module


class TrialTests(unittest.TestCase):
    def setUp(self):
        self.ui=controller()
        self.ui.tk.TclError=RuntimeError
        self.win=w=MagicMock()
        w.pid.return_value=os.getpid()
        w.pressed.return_value=False
        w.ancestor.return_value=300
        w.box_of.return_value=RECT
        w.foreground.return_value=300
        self.desk=w.Desktop.return_value
        self.frame=Frame('T',RECT,bytes(500*275*3),0)
        self.desk.capture.return_value=self.frame
        self.app=a=self.ui.App.__new__(self.ui.App)
        a.trial=MagicMock()
        a.trial.winfo_exists.return_value=True
        a.trial.winfo_viewable.return_value=True
        a.trial.winfo_width.return_value=500
        a.trial.winfo_height.return_value=275
        a.trial_deadline=4
        a.root=MagicMock()
        a.finish=MagicMock()
        a.write=MagicMock()
        a.api=WindowsPilot(w)
        a.api.begin_trial()
        self.entry=e=MagicMock()
        e.focus_get.return_value=None
        e.get.return_value=''
        self.layout(True,129,250,424,53)
        self.observed={'focus':False,'result':None}
        a.steps=a.api.trial_steps(e,self.observed,a.write)

    def layout(self,mapped,x,y,w,h):
        self.entry.winfo_ismapped.return_value=mapped
        self.entry.winfo_viewable.return_value=mapped
        self.entry.winfo_rootx.return_value=x
        self.entry.winfo_rooty.return_value=y
        self.entry.winfo_width.return_value=w
        self.entry.winfo_height.return_value=h

    def tick(self,*times):
        for t in times:
            with patch.object(self.ui.time,'monotonic',return_value=t):
                self.app.trial_tick()

    def actions(self):
        return [c.args[1] for c in self.desk.perform.call_args_list]

    def test_replay_layout_then_confirm_real_events(self):
        self.layout(False,91,120,1,1)
        self.tick(0,.1)
        self.layout(True,91,120,1,1)
        self.tick(.2,.3)
        self.layout(True,129,250,424,53)
        self.tick(.4)
        self.win.activate.assert_not_called()
        self.tick(.5,.6,1)
        self.assertEqual(self.actions(),['focus'])
        self.assertEqual(self.frame.pos(self.desk.perform.call_args.args[2]),(341,276))
        self.observed['focus']=True
        self.entry.focus_get.return_value=self.entry
        self.tick(1.3)
        self.entry.get.return_value='三'
        self.tick(1.6)
        self.assertEqual(self.actions(),['focus','type'])
        self.entry.get.return_value='三体'
        self.tick(1.8,2.2)
        self.assertEqual(self.actions(),['focus','type','enter'])
        self.app.finish.assert_not_called()
        self.observed['result']='三体'
        self.tick(2.4)
        self.assertEqual(self.app.finish.call_args.args[0],'result')

    def test_layout_timeout_no_click(self):
        self.layout(False,91,120,1,1)
        self.tick(.1,4.2)
        self.assertIn('布局',self.app.finish.call_args.args[1])
        self.assertFalse(self.actions())

    def test_activation_timeout_no_click(self):
        self.win.foreground.return_value=400
        self.tick(0,.1,.3,2.5)
        self.assertIn('激活',self.app.finish.call_args.args[1])
        self.assertFalse(self.actions())

    def test_click_without_focus_never_types(self):
        self.tick(0,.1,.2,.6)
        self.observed['focus']=True
        self.tick(1,3,7)
        self.assertEqual(self.actions(),['focus'])
        self.assertIn('收到点击但焦点未就绪',self.app.finish.call_args.args[1])

    def test_focus_without_click_never_types(self):
        self.entry.focus_get.return_value=self.entry
        self.tick(0,.1,.2,.6,1,7)
        self.assertEqual(self.actions(),['focus'])
        self.assertIn('输入框未收到点击',self.app.finish.call_args.args[1])

    def test_geometry_change_prevents_old_click(self):
        self.tick(0,.1,.2)
        self.layout(True,130,250,424,53)
        self.tick(.6)
        self.assertFalse(self.actions())
        self.assertIn('位置已变化',self.app.finish.call_args.args[1])

    def test_stop_during_layout(self):
        self.tick(0)
        self.app.api.stop()
        self.tick(.1)
        self.assertFalse(self.actions())
        self.assertEqual(self.app.finish.call_args.args[0],'fail')

    def test_no_return_on_wrong_text(self):
        self.tick(0,.1,.2,.6)
        self.observed['focus']=True
        self.entry.focus_get.return_value=self.entry
        self.tick(1)
        self.entry.get.return_value='三体三体'
        self.tick(2,7)
        self.assertEqual(self.actions(),['focus','type'])
        self.assertIn('文字确认',self.app.finish.call_args.args[1])
