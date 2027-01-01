"""No native input. Run shipped profiles against simulated window services."""
import ctypes as C
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

from core import Halt
import engine
import lessons
import profiles
from windows_port import WindowsPort, GuiInfo, anchor_point, anchor_config, focused_edit
from dataclasses import replace
from test_vp import shot
import test_desktop


def calculator():
    return profiles.load(profiles.ROOT/'Calculator')


def notepad():
    return profiles.load(profiles.ROOT/'Notepad')


class PlanTests(unittest.TestCase):
    def test_guarded_skill_rejects_ambiguous_effect(self):
        args=('输入 2','Calculator.exe','Calc','计算器',[dict(method='uia',id='num2Button')],
              'integer','CalculatorResults','2')
        with self.assertRaises(profiles.Invalid):
            lessons.build(*args,before='2')
        doc=lessons.build(*args,before='0')
        doc['workflows']['W1']['steps'].pop(0)
        with self.assertRaises(profiles.Invalid):
            profiles.Profile(**doc)

    def test_expand_and_validate(self):
        plan=calculator().compile('W001')
        self.assertEqual(plan.steps[0]['step'],'10.10')
        self.assertEqual(plan.preview().count('CLICK'),4)
        self.assertNotIn('CALL',plan.preview())
        self.assertEqual(plan.steps[-1]['equals'],'3')

    def test_parameter_substitution_is_literal(self):
        profile=notepad()
        value='三体 ${text} 1+2'
        p=profile.compile('W001',value)
        self.assertEqual(p.steps[0]['value'],value)
        self.assertEqual(p.steps[1]['equals'],value)
        self.assertEqual(p.goal['equals'],value)
        self.assertNotEqual(profile.compile('W001','new').steps,p.steps)
        for invalid in (None,'','abc\n','\t','a'*81,1):
            with self.assertRaises(profiles.Invalid):profile.compile('W001',invalid)

    def test_reject_bad_configs(self):
        folder=profiles.ROOT/'Calculator'
        cases=[
            ('app',('schema_version',),'9.9'),
            ('app',('command',),'run'),
            ('app',('processes',),[]),
            ('pages',('P001','titles'),['']),
            ('controls',('C002','locator','id'),'id;exit'),
            ('controls',('C002','page_id'),'P404'),
            ('functions',('F001','steps',0,'key'),'DELETE'),
            ('functions',('F001','steps',0,'action'),'CALL'),
            ('functions',('F001','steps',1,'target'),'C001'),
            ('workflows',('W001','steps',0,'target'),'missing'),
            ('workflows',('W001','steps',0,'step'),True),
            ('workflows',('W001','steps',2,'equals'),'${unknown}'),
            ('workflows',('W001','steps',2,'step'),20)]
        with tempfile.TemporaryDirectory() as tmp:
            for name,path,bad in cases:
                with self.subTest(field=path):
                    for f in folder.glob('*.json'):
                        (Path(tmp)/f.name).write_bytes(f.read_bytes())
                    file=Path(tmp)/(name+'.json')
                    obj=cursor=json.loads(file.read_text(encoding='utf8'))
                    for key in path[:-1]:cursor=cursor[key]
                    cursor[path[-1]]=bad
                    file.write_text(json.dumps(obj),encoding='utf8')
                    with self.assertRaises(profiles.Invalid):profiles.load(Path(tmp))

    def test_duplicates_and_missing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(profiles.Invalid):profiles.load(Path(tmp))
            (Path(tmp)/'app.json').write_text('{"name":1,"name":2}')
            with self.assertRaisesRegex(profiles.Invalid,'重复'):profiles.load(Path(tmp))

    def test_anchor_geometry(self):
        loc=dict(x=20,y=30,width=400,height=300,dpi=144)
        for name,p in [('top_left',(20,30)),('top_right',(379,30)),
                       ('bottom_left',(20,269)),('bottom_right',(379,269))]:
            loc['anchor']=name
            self.assertEqual(anchor_point(loc,(50,90,400,300),144),p)
        with self.assertRaises(Halt):anchor_point(loc,(0,0,400,300),96)
        with self.assertRaises(Halt):anchor_point(loc,(0,0,401,300),144)

    def test_pick_exports_client_anchor(self):
        win=Mock()
        win.bind.return_value.return_value=144
        frame=shot()
        win.box_of.return_value=frame.rect
        loc=anchor_config(win,10,frame,(32,24,33,25))
        self.assertEqual(anchor_point(loc,frame.rect,144),(32,24))
        win.box_of.return_value=(1,1,200,100)
        with self.assertRaises(Halt):anchor_config(win,10,frame,(32,24,33,25))


class PortTests(unittest.TestCase):
    def setUp(self):
        w=self.w=test_desktop.load_fake()
        self.frame=(50,100,500,600)
        self.title='计算器'
        self.cls='ApplicationFrameWindow'
        self.process='ApplicationFrameHost.exe'
        self.typed=''
        self.display='9'
        self.command=[]
        self.editor=39
        self.front=10
        self.pid=300
        self.hit=10
        w.pid=lambda h:self.pid if h in (10,39,40) else 0
        w.foreground=lambda:self.front
        w.visible=lambda h:True
        w.minimized=w.pressed=lambda h:False
        w.window_title=lambda h:self.title
        w.window_class=lambda h:self.cls if h==10 else 'Edit'
        w.unobstructed=Mock()
        w.box_of=lambda h:self.frame
        w.at=lambda point:self.hit
        w.ancestor=lambda h,flag:10 if h in (39,40) else h
        w.mouse_position=lambda:self.pos
        self.pos=(1,1)
        def move(x,y):
            self.pos=(x,y)
            return 1
        def keypress(items):
            self.command.append(items[0].data.k.vk)
            self.display='0'
        def click():
            self.command.append(self.pos)
            self.display={100:'1',180:'1',260:'2',340:'3'}[self.pos[0]]
        def input_text(value):
            self.command.append('input')
            self.typed+=value
        w.push,w.move,w.click,w.keys=keypress,move,click,input_text
        def gui(thread,ptr):
            info=C.cast(ptr,C.POINTER(GuiInfo)).contents
            info.active=10
            info.focus=self.editor
            return 1
        def read(h,msg,size,buf,flags,timeout,result):
            self.assertEqual(msg,13)
            C.cast(buf,C.POINTER(C.c_wchar*size)).contents.value=self.typed
            return 1
        self.style=4
        w.bind=lambda lib,name,*args:{'GetGUIThreadInfo':gui,'SendMessageTimeoutW':read,
                                      'GetWindowLongW':lambda *args:self.style}[name]
        import threading
        self.d=w.Desktop((10,300,self.title),threading.Event())
        self.t=0
        def wait(t):
            self.t+=t
            self.d.guard()
        self.d.delay=wait
        self.port=WindowsPort(w,self.d)
        self.probe=MagicMock()
        self.probe.query.side_effect=self.inspect
        for target,mock in [('windows_port.Probe',Mock(return_value=self.probe)),
                             ('windows_port.executable',Mock(side_effect=lambda *a:self.process)),
                             ('windows_port.time.monotonic',Mock(side_effect=lambda:self.t))]:
            patcher=patch(target,mock)
            patcher.start()
            self.addCleanup(patcher.stop)

    def inspect(self,hwnd,name,guard,limit):
        if name=='CalculatorResults':
            return dict(kind='ControlType.Text',label='显示为 '+self.display)
        x={'num1Button':100,'plusButton':180,'num2Button':260,'equalButton':340}[name]
        return dict(kind='ControlType.Button',x=x-25,y=130,w=50,h=40)

    def execute(self,plan):
        return engine.run(plan,self.port,Mock(),now=lambda:self.t)

    def note(self):
        self.process='Notepad.exe'
        self.title='无标题 - 记事本'
        self.cls='Notepad'
        return notepad().compile('W001','三体 2027')

    def test_calc_full_sequence_via_same_engine(self):
        result=self.execute(calculator().compile('W001'))
        self.assertEqual(result.status,'SUCCESS',result)
        self.assertTrue(result.verified and result.executed)
        self.assertEqual(self.command,[27,(100,150),(180,150),(260,150),(340,150)])
        self.probe.close.assert_called_once()

    def test_calculator_read_only(self):
        self.display='3'
        outcome=self.execute(calculator().compile('W002'))
        self.assertEqual(outcome.status,'SUCCESS')
        self.assertFalse(outcome.executed)

    def test_text_submission_uses_new_parameter_and_does_not_claim_results(self):
        loc=dict(method='focused_uia_edit',rect=[20,20,200,30],width=500,height=600,dpi=96)
        doc=lessons.build_submission('站内搜索',self.process,self.cls,self.title,loc)
        profile=profiles.Profile(**doc)
        self.w.keys=Mock(side_effect=lambda value=None:
                         self.command.append('Enter') if value is None else setattr(self,'typed',value))
        with patch('windows_port.focused_edit',side_effect=lambda *args:(loc,(3,9),self.typed)):
            for value in ('三体','庆余年'):
                with self.subTest(value=value):
                    self.command.clear()
                    self.typed=''
                    self.port=WindowsPort(self.w,self.d)
                    result=self.execute(profile.compile('W1',value))
                    self.assertEqual((result.status,result.action),('PENDING','SUBMIT_TEXT'))
                    self.assertTrue(result.executed)
                    self.assertFalse(result.verified)
                    self.assertEqual(self.typed,value)
                    self.assertEqual(self.command,['Enter'])

    def test_text_submission_stops_on_nonempty_edit_and_changed_focus(self):
        loc=dict(method='focused_uia_edit',rect=[20,20,200,30],width=500,height=600,dpi=96)
        doc=lessons.build_submission('站内搜索',self.process,self.cls,self.title,loc)
        plan=profiles.Profile(**doc).compile('W1','三体')
        self.w.keys=Mock(side_effect=lambda value:setattr(self,'typed',value))
        self.typed='已有内容'
        with patch('windows_port.focused_edit',side_effect=lambda *args:(loc,(3,9),self.typed)):
            result=self.execute(plan)
        self.assertFalse(result.executed)
        self.w.keys.assert_not_called()
        self.typed=''
        self.port=WindowsPort(self.w,self.d)
        def read(*args):
            return loc,(3,8) if self.typed else (3,9),self.typed
        with patch('windows_port.focused_edit',side_effect=read):
            result=self.execute(plan)
        self.assertEqual((result.status,result.action),('PENDING','READ_TEXT'))
        self.w.keys.assert_called_once_with('三体')

    def test_focused_uia_probe_uses_native_focus_and_rejects_a_changed_handle(self):
        self.w.window_class=lambda hwnd:'Chrome_RenderWidgetHostHWND' if hwnd==39 else self.cls
        def changed(handle,name,guard,limit):
            self.assertEqual((handle,name),(10,'@focused-edit 39'))
            self.editor=40
            return dict(id='Query',runtime=[1,2],value='',x=70,y=120,w=100,h=25)
        self.probe.query.side_effect=changed
        with self.assertRaisesRegex(Halt,'失去焦点'):
            focused_edit(self.w,10,self.probe,lambda:None,1)

    def test_focused_native_single_line_read_does_not_depend_on_uia(self):
        from ctypes import wintypes as W
        self.style=0
        self.typed='三体'
        def window_rect(hwnd,ptr):
            rect=C.cast(ptr,C.POINTER(W.RECT)).contents
            rect.left,rect.top,rect.right,rect.bottom=70,120,170,145
            return True
        self.w.window_rect=window_rect
        bind=self.w.bind
        self.w.bind=lambda lib,name,*args:(lambda hwnd:96) if name=='GetDpiForWindow' else bind(lib,name,*args)
        locator,key,value=focused_edit(self.w,10,self.probe,lambda:None,1)
        self.assertEqual((locator['native_class'],locator['rect'],key,value),('Edit',[20,20,100,25],(39,),'三体'))
        self.probe.query.assert_not_called()
        self.style=0x20
        with self.assertRaisesRegex(Halt,'可用的原生单行输入框'):
            focused_edit(self.w,10,self.probe,lambda:None,1)

    def test_guarded_skill_requires_start_value_and_observed_change(self):
        doc=lessons.build('输入 2',self.process,self.cls,self.title,
                          [dict(method='uia',id='num2Button')],
                          'integer','CalculatorResults','2',exact=True,before='0')
        plan=profiles.Profile(**doc).compile('W1')
        for initial in ('2','3'):
            with self.subTest(initial=initial):
                self.display=initial
                self.port=WindowsPort(self.w,self.d)
                outcome=self.execute(plan)
                self.assertEqual((outcome.status,outcome.error_code),('FAILED','E2005'))
                self.assertFalse(outcome.executed or outcome.verified)
                self.assertEqual(self.command,[])
        self.display='0'
        self.port=WindowsPort(self.w,self.d)
        with patch.object(self.port,'eligible',side_effect=lambda *args:setattr(self,'display','2')):
            outcome=self.execute(plan)
            self.assertEqual((outcome.status,outcome.error_code),('FAILED','E2005'))
            self.assertEqual(self.command,[])
        self.display='0'
        self.port=WindowsPort(self.w,self.d)
        with patch.object(self.w,'click',side_effect=lambda:self.command.append('未生效点击')):
            outcome=self.execute(plan)
            self.assertEqual((outcome.status,outcome.error_code),('PENDING','E3002'))
            self.assertTrue(outcome.executed)
            self.assertFalse(outcome.verified)
            self.assertEqual(self.command,['未生效点击'])
        self.command.clear()
        self.port=WindowsPort(self.w,self.d)
        outcome=self.execute(plan)
        self.assertEqual(outcome.status,'SUCCESS')
        self.assertTrue(outcome.verified and outcome.executed)
        self.assertEqual(self.command,[(260,150)])

    def test_notepad_input_and_no_repeat(self):
        plan=self.note()
        result=self.execute(plan)
        self.assertEqual(result.status,'SUCCESS',result)
        self.assertEqual(self.typed,'三体 2027')
        self.port=WindowsPort(self.w,self.d)
        result=self.execute(plan)
        self.assertEqual(result.status,'ALREADY_DONE')
        self.assertFalse(result.executed)
        self.assertEqual(self.command,['input'])

    def test_nonempty_document_never_edited(self):
        self.typed='已有内容'
        result=self.execute(self.note())
        self.assertFalse(result.executed)
        self.assertFalse(self.command)

    def test_search_password_readonly_fields_blocked(self):
        for style in (0,0x24,0x804):
            self.style=style
            self.assertFalse(self.execute(self.note()).executed)
        self.assertFalse(self.command)

    def test_wrong_window_or_process_never_sends(self):
        plan=calculator().compile('W001')
        for key,value in [('process','other.exe'),('front',19),('pid',99),
                          ('cls','Dialog'),('title','Other')]:
            with self.subTest(key=key),patch.object(self,key,value):
                self.assertFalse(self.execute(plan).executed)
        self.assertFalse(self.command)

    def test_invalid_preflight_stops_before_escape(self):
        self.probe.query.side_effect=engine.Blocked('E2002','控件缺失')
        r=self.execute(calculator().compile('W001'))
        self.assertEqual(r.status,'NEED_LEARNING')
        self.assertEqual(self.command,[])

    def test_external_window(self):
        self.w.unobstructed.side_effect=Halt('遮挡')
        r=self.execute(calculator().compile('W001'))
        self.assertEqual(r.error_code,'E1003')
        self.assertFalse(self.command)

    def test_recheck_point_before_click(self):
        def move(x,y):
            self.pos=(x,y)
            self.hit=75
            return 1
        self.w.move=move
        r=self.execute(calculator().compile('W001'))
        self.assertEqual(r.status,'PENDING')
        self.assertEqual(self.command,[27])

    def test_foreground_lost_after_input(self):
        def type_and_leave(value):
            self.command.append(value)
            self.front=77
        self.w.keys=type_and_leave
        r=self.execute(self.note())
        self.assertEqual(r.status,'PENDING')
        self.assertEqual(self.command,['三体 2027'])
        self.assertFalse(r.verified)

    def test_readback_timeout_does_not_resend(self):
        self.w.keys=Mock()
        r=self.execute(self.note())
        self.assertEqual((r.status,r.error_code),('PENDING','E3002'))
        self.w.keys.assert_called_once()
        self.assertGreaterEqual(self.t,3)

    def test_cancel_before_input(self):
        self.d.cancel.set()
        result=self.execute(self.note())
        self.assertEqual(result.status,'STOPPED')
        self.assertFalse(self.command)

    def test_editor_switch_after_preflight(self):
        original=self.port.preflight
        def switch(plan):
            original(plan)
            self.editor=40
        self.port.preflight=switch
        result=self.execute(self.note())
        self.assertFalse(result.executed)
        self.assertFalse(self.command)

    def test_changed_button_bounds_after_move(self):
        def inspect(*args):
            info=self.inspect(*args)
            if args[1]=='num1Button' and self.pos==(100,150):info['x']+=8
            return info
        self.probe.query.side_effect=inspect
        result=self.execute(calculator().compile('W001'))
        self.assertEqual(result.error_code,'E2003')
        self.assertEqual(self.command,[27])

    def test_anchor_does_not_require_uia_and_no_false_success(self):
        plan=calculator().compile('W001')
        plan.controls['C001']['locator']=dict(method='anchor',anchor='top_left',
            width=500,height=600,dpi=144,x=50,y=50)
        plan=replace(plan,steps=({'step':10,'action':'CLICK','target':'C001'},))
        self.w.bind=lambda *args:lambda h:144
        self.w.grab=lambda rect:bytes(rect[2]*rect[3]*3)
        self.assertEqual(self.execute(plan).status,'PENDING')
        self.assertEqual(self.command,[(100,150)])
        self.probe.query.assert_not_called()

    def test_anchor_blocks_changed_patch(self):
        plan=calculator().compile('W001')
        plan.controls['C001']['locator']=dict(method='anchor',anchor='top_left',
            width=500,height=600,dpi=144,x=50,y=50)
        self.w.bind=lambda *args:lambda h:144
        self.w.grab=lambda rect:bytes([0 if self.pos==(1,1) else 255])*(rect[2]*rect[3])
        plan=replace(plan,steps=({'step':10,'action':'CLICK','target':'C001'},))
        self.assertFalse(self.execute(plan).executed)
        self.assertFalse(self.command)

    def test_wait_page_times_out_without_input(self):
        plan=notepad().compile('W001','xyz')
        plan=replace(plan,steps=({'step':1,'action':'WAIT_PAGE'},)+plan.steps)
        result=self.execute(plan)
        self.assertEqual(result.status,'TIMEOUT')
        self.assertFalse(self.command)
