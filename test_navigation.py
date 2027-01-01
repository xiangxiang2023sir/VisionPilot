"""Use the real profile compiler, engine, WindowsPort, Desk and handoff observer."""
import unittest

from core import Halt, Occluded
from demo import DemoPilot, LAB, NOTE
import engine
import profiles
from test_pilot import drain
import test_profiles


def lab():
    return profiles.load(profiles.ROOT/'WindowLab')


def rebuild(p):
    return profiles.Profile(p.app,p.pages,p.controls,p.functions,p.workflows)


class CompileTests(unittest.TestCase):
    def test_preview_and_references(self):
        plan = lab().compile('W001')
        self.assertIn('新弹窗 → 说明弹窗',plan.preview())
        self.assertIn('回到原窗口 → 详情页',plan.preview())
        self.assertEqual(plan.steps[4]['step'],'50.10')
        self.assertIsNone(test_profiles.notepad().compile('W002').pages)

    def test_invalid_routes(self):
        for path,value in [
            (('app','schema_version'),'0.2'),(('pages','Info','exact'),False),
            (('pages','Info','marker'),{'id':'x','kind':'input'}),
            (('workflows','W001','steps',1,'page'),'missing'),
            (('workflows','W001','steps',1,'via'),'activate'),
            (('workflows','W001','steps',3,'via'),'return'),
            (('workflows','W001','steps',5,'page'),'Home'),
            (('workflows','W001','steps',2,'sequence'),[['F3'],['ENTER']]),
            (('workflows','W001','steps',4,'target'),'OpenDetail'),
            (('workflows','W001','steps',0),{'step':1,'action':'WAIT','ms':120}),
            (('workflows','W001','steps',4),{'step':50,'action':'SCREENSHOT'}),
            (('workflows','W001','goal'),{'target':'missing','equals':'a'}),
            (('functions','CloseInfo','steps',0),
             {'step':10,'action':'TRANSITION','via':'return','page':'Detail'})]:
            with self.subTest(path=path),self.assertRaises(profiles.Invalid):
                p=lab()
                obj=getattr(p,path[0])
                for k in path[1:-1]:
                    obj=obj[k]
                obj[path[-1]]=value
                rebuild(p)

    def test_wrong_page_control_rejected(self):
        p=test_profiles.notepad()
        p.workflows['W003']['steps'][3]={'step':40,'action':'READ_TEXT','target':'C001','equals':'a'}
        with self.assertRaises(profiles.Invalid):
            rebuild(p)

    def test_demo_routes_through_controller(self):
        api=DemoPilot()
        api.list_windows()
        api.list_actions()
        for target,key,text in ((LAB,'WindowLab/W001',''),(LAB,'WindowLab/W002',''),
                                (NOTE,'Notepad/W001','三体测试'),(NOTE,'Notepad/W003','')):
            p=api.preview(target,'profile/'+key,text)
            api.execute(p['ticket'],confirmed=True)
            events=drain(api)
            self.assertEqual(events[-1][1][0].status,'SUCCESS',events)
        self.assertEqual(api.text,'三体测试')


class NativeRoutes(unittest.TestCase):
    inspect=test_profiles.PortTests.inspect
    def setUp(self):
        test_profiles.PortTests.setUp(self)
        self.process='python.exe'
        self.cls='TkTopLevel'
        self.title='VisionPilot Lab - Home'
        self.editor=10
        self.dialog='VisionPilot Lab - Info'
        self.opened={10}
        self.owner=10
        self.child_cls='TkTopLevel'
        self.child_rect=(110,180,300,150)
        self.tick=lambda:None
        self.on_open=lambda:None
        self.on_close=lambda:None
        self.on_same=lambda:None
        self.w.pid=lambda h:300 if h in (10,11,12,39) else 999
        self.w.process_windows=lambda pid:frozenset(self.opened)
        self.w.get_window=lambda h,_:self.owner if h==11 else 0
        self.w.visible=lambda h:h in self.opened or h==39
        self.w.cloaked=lambda h:False
        self.w.box_of=lambda h:self.child_rect if h==11 else self.frame
        self.w.window_class=lambda h:self.child_cls if h==11 else 'Edit' if h==39 else self.cls
        self.w.window_title=lambda h:self.dialog if h==11 else self.title
        self.w.send=self.send
        self.w.push=lambda items:self.key(items[0].data.k.vk)
        self.d.pointer=self.pos
        self.d.cancel.wait=self.wait
        self.logs=[]
        self.plan=lab().compile('W001')

    def wait(self,dt):
        self.t+=dt
        self.tick()

    def send(self,n,items,size):
        self.key(items[n//2-1].data.k.vk)
        return n

    def key(self,vk):
        self.command.append((self.front,vk))
        if vk==113:
            self.title='VisionPilot Lab - Detail'
            self.on_same()
        elif vk in (114,116,70):
            self.opened.add(11)
            self.front=11
            if vk==116:
                self.owner=0
                self.dialog='VisionPilot Lab - Report'
            self.on_open()
        elif vk==27 and self.front==11:
            self.opened.remove(11)
            self.front=10
            self.on_close()
        elif vk==27:
            self.title='VisionPilot Lab - Home'

    def execute(self):
        return engine.run(self.plan,self.port,self.logs.append,now=lambda:self.t)

    def blocked(self,code=None):
        r=self.execute()
        self.assertEqual(r.status,'PENDING',r)
        if code:self.assertEqual(r.error_code,code,r)
        self.assertEqual(self.command,[(10,113),(10,114)])
        self.w.activate.assert_not_called()

    def test_full_roundtrip_and_stability(self):
        self.port.frame=object()
        r=self.execute()
        self.assertTrue(r.verified,r)
        self.assertEqual(self.command,[(10,113),(10,114),(11,27),(10,27)])
        self.assertEqual(self.port.desk.hwnd,10)
        self.assertIs(self.d.cancel,self.port.desk.cancel)
        self.assertIsNone(self.port.frame)
        self.assertGreaterEqual(self.t,.4)
        self.assertEqual(sum('已核实目标页面' in line for line in self.logs),4)
        self.w.activate.assert_not_called()

    def test_new_independent_window(self):
        self.plan=lab().compile('W002')
        self.assertTrue(self.execute().verified)
        self.assertEqual(self.command,[(10,116),(11,27)])

    def test_classic_notepad(self):
        self.process='notepad.exe'
        self.cls='Notepad'
        self.title='样本 - 记事本'
        self.editor=39
        self.child_cls='#32770'
        self.dialog='查找'
        self.typed='三体测试'
        self.plan=test_profiles.notepad().compile('W003')
        r=self.execute()
        self.assertTrue(r.verified,r)
        self.assertEqual(self.command,[(10,70),(11,27)])
        self.assertEqual(self.typed,'三体测试')

    def test_wrong_owner(self):
        self.owner=12
        self.blocked('E2004')

    def test_similarly_named_unknown_popup(self):
        self.dialog='Unexpected - '+self.dialog
        self.blocked('E2004')

    def test_wrong_window_class(self):
        self.child_cls='#32770'
        self.blocked('E2004')

    def test_old_window_cannot_be_adopted(self):
        self.opened.add(11)
        self.blocked('E2004')

    def test_extra_popup(self):
        self.on_open=lambda:self.opened.add(12)
        self.blocked('E2004')

    def test_foreign_focus(self):
        self.on_open=lambda:setattr(self,'front',999)
        self.blocked('E1004')

    def test_external_cover(self):
        def cover(hwnd,rect):
            if hwnd==11:raise Halt('遮挡')
        self.w.unobstructed.side_effect=cover
        self.blocked('E1003')

    def test_expected_popup_appearing_during_source_clear_is_reobserved(self):
        self.on_open=lambda:(self.opened.remove(11),setattr(self,'front',10))
        def cover(hwnd,rect):
            if hwnd==10 and self.command==[(10,113),(10,114)] and 11 not in self.opened:
                self.opened.add(11)
                self.front=11
                raise Occluded(11,'新窗口覆盖了原页面')
        self.w.unobstructed.side_effect=cover
        result=self.execute()
        self.assertEqual(result.status,'SUCCESS',result)
        self.assertEqual(self.command,[(10,113),(10,114),(11,27),(10,27)])

    def test_foreign_blocker_stops_even_if_expected_popup_appears(self):
        self.on_open=lambda:(self.opened.remove(11),setattr(self,'front',10))
        def cover(hwnd,rect):
            if hwnd==10 and self.command==[(10,113),(10,114)] and 11 not in self.opened:
                self.opened.add(11)
                self.front=11
                raise Occluded(99,'其他窗口遮挡了原页面')
        self.w.unobstructed.side_effect=cover
        self.blocked('E1003')

    def test_f8_during_transition(self):
        self.on_open=lambda:setattr(self,'tick',lambda:setattr(self.w,'pressed',lambda k:k==119))
        self.blocked()

    def test_pointer_takeover(self):
        self.on_open=lambda:setattr(self,'pos',(3,8))
        self.blocked()

    def test_timeout_does_not_resend(self):
        def disappear():
            self.opened.remove(11)
            self.front=10
        self.on_open=disappear
        self.blocked('E3003')
        self.assertLess(self.t,5)

    def test_delayed_dialog(self):
        def delay():
            self.opened.remove(11)
            self.front=10
            def arrive():
                if self.t<.55:return
                self.opened.add(11)
                self.front=11
                self.tick=lambda:None
            self.tick=arrive
        self.on_open=delay
        r=self.execute()
        self.assertTrue(r.verified,r)
        self.assertEqual(len(self.command),4)

    def test_replacement_in_stability_wait(self):
        self.on_open=lambda:setattr(self,'tick',lambda:setattr(self,'dialog','Other'))
        self.blocked('E2004')

    def test_no_return_to_similar_app(self):
        self.on_close=lambda:setattr(self,'front',12)
        r=self.execute()
        self.assertEqual(r.status,'PENDING')
        self.assertEqual(self.command,[(10,113),(10,114),(11,27)])

    def test_foreground_without_close_is_not_return(self):
        self.on_close=lambda:self.opened.add(11)
        r=self.execute()
        self.assertEqual(r.error_code,'E3003',r)
        self.assertEqual(len(self.command),3)

    def test_marker_same_title(self):
        p=lab()
        p.pages['Detail']['titles']=p.pages['Home']['titles']
        for name in ('Home','Detail'):
            p.pages[name]['marker']=dict(id='PageName',kind='text',equals=name)
        self.plan=rebuild(p).compile('W001')
        def identify(hwnd,name,guard,limit):
            return dict(kind='ControlType.Text',label='Detail' if len(self.command) in (1,2,3) else 'Home')
        self.probe.query.side_effect=identify
        self.on_same=lambda:setattr(self,'title','VisionPilot Lab - Home')
        r=self.execute()
        self.assertTrue(r.verified,r)

    def test_ambiguous_page_before_trigger(self):
        p=lab()
        p.pages['Detail']['titles']=p.pages['Home']['titles']
        self.plan=rebuild(p).compile('W001')
        self.assertFalse(self.execute().executed)
        self.assertFalse(self.command)

    def test_next_page_controls_are_not_required_on_home(self):
        p=lab()
        p.controls['Confirm']=dict(name='说明',type='text',page_id='Info',
                                   locator=dict(method='uia',id='InfoText'))
        p.workflows['W001']['steps'].insert(4,dict(step=42,action='READ_TEXT',target='Confirm',equals='OK'))
        self.plan=rebuild(p).compile('W001')
        def text(hwnd,name,guard,limit):
            self.assertEqual((self.front,hwnd,name),(11,11,'InfoText'))
            return dict(kind='ControlType.Text',label='OK')
        self.probe.query.side_effect=text
        r=self.execute()
        self.assertTrue(r.verified,r)
        self.assertGreaterEqual(self.probe.query.call_count,2)

    def test_click_can_open_declared_dialog(self):
        p=lab()
        p.controls['More']=dict(name='打开说明',type='button',page_id='Detail',
                                locator=dict(method='uia',id='num2Button'))
        p.workflows['W001']['steps'][2]=dict(step=30,action='CLICK',target='More')
        self.plan=rebuild(p).compile('W001')
        clicks=[]
        def click():
            clicks.append(self.pos)
            self.opened.add(11)
            self.front=11
        self.w.click=click
        result=self.execute()
        self.assertTrue(result.verified,result)
        self.assertEqual(clicks,[(260,150)])
        self.assertEqual(self.command,[(10,113),(11,27),(10,27)])

    def test_undeclared_dialog_does_not_receive_followup(self):
        from dataclasses import replace
        self.plan=replace(self.plan,steps=self.plan.steps[:3]+(dict(step=40,action='PRESS',key='ESC'),))
        self.blocked('E2004')

    def test_foreground_same_but_unexpected_window_appears(self):
        self.on_same=lambda:self.opened.add(11)
        result=self.execute()
        self.assertEqual(result.error_code,'E2004')
        self.assertEqual(self.command,[(10,113)])

    def test_parent_changed_while_dialog_was_open(self):
        self.on_close=lambda:setattr(self,'title','Other')
        result=self.execute()
        self.assertEqual(result.status,'PENDING')
        self.assertEqual(len(self.command),3)

    def test_overlapping_page_markers_stop_after_trigger(self):
        p=lab()
        p.pages['Detail']['titles']=p.pages['Home']['titles']
        for name in ('Home','Detail'):
            p.pages[name]['marker']=dict(id=name,kind='text',equals='visible')
        self.plan=rebuild(p).compile('W001')
        def identify(hwnd,name,guard,limit):
            return dict(kind='ControlType.Text',label='visible' if name=='Home' or self.command else 'absent')
        self.probe.query.side_effect=identify
        self.on_same=lambda:setattr(self,'title','VisionPilot Lab - Home')
        result=self.execute()
        self.assertEqual(result.error_code,'E2004',result)
        self.assertEqual(self.command,[(10,113)])

    def test_owned_popup_cannot_stand_in_for_independent_window(self):
        self.plan=lab().compile('W002')
        self.on_open=lambda:setattr(self,'owner',10)
        result=self.execute()
        self.assertEqual(result.error_code,'E2004')
        self.assertEqual(self.command,[(10,116)])

    def test_no_fallback_or_auto_escape_on_unknown_popup(self):
        p=lab()
        p.controls['More']=dict(name='打开说明',type='button',page_id='Detail',
                                locator=dict(method='uia',id='num2Button'))
        p.workflows['W001']['steps'][2]=dict(step=30,action='CHOOSE',methods=[
            dict(action='HOTKEY',focus='non_edit',sequence=[['F3']]),
            dict(action='CLICK',target='More')])
        self.plan=rebuild(p).compile('W001')
        self.dialog='未知提示'
        self.blocked('E2004')
        self.assertEqual(self.pos,(1,1))

    def test_marker_missing_never_authorizes_escape(self):
        p=lab()
        p.pages['Info']['marker']=dict(id='OnlyInInfo',kind='button')
        self.plan=rebuild(p).compile('W001')
        self.probe.query.side_effect=engine.Unavailable('E2002','特征缺失')
        self.blocked('E3003')

    def test_process_window_enumeration_includes_untitled(self):
        import test_desktop
        win=test_desktop.load_fake()
        def enum(callback,data):
            for hwnd in (1,2,3,4):
                callback(hwnd,data)
            return 1
        win.enum=enum
        win.pid=lambda h:100 if h!=4 else 123
        win.visible=lambda h:h!=2
        win.cloaked=lambda h:h==3
        win.window_title=lambda h:''
        self.assertEqual(win.process_windows(100),{1})
        win.enum=lambda *a:0
        with self.assertRaises(Halt):win.process_windows(100)
