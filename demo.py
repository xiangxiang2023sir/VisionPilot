"""Offline frontend fixtures. No native desktop, live lessons, APIs or subprocesses."""
import json
import time
import uuid

from core import Frame, Halt, require
import engine
from navigation import matches
from pilot import Pilot
import profiles

CALC = (101, 1001, '计算器')
NOTE = (102, 1002, '示例 - 记事本')
LAB = (103, 1003, 'VisionPilot Lab - Home')
BUTTONS = {'num1Button':'1', 'plusButton':'ADD', 'num2Button':'2', 'equalButton':'ENTER'}
DIGITS = ('abcedf','bc','abdeg','abcdg','bcfg','acdfg','acdefg','abc','abcdefg','abcdfg')


class DemoPilot(Pilot):
    demo = True

    def __init__(self):
        super().__init__()
        self.lessons = {}
        self.number = '3'
        self.text = ''
        self.selected = False

    def _listing(self):
        return [CALC, NOTE, LAB], ['[模拟] 计算器 · 0x65', '[模拟] 示例 - 记事本 · 0x66', '[模拟] 窗口练习 · 0x67']

    def _local_profiles(self):
        for key, doc in self.lessons.items():
            yield key, profiles.Profile(**doc), key

    def _save(self, doc):
        key = uuid.uuid4().hex
        self.lessons[key] = doc
        return key

    def _remove(self, path):
        del self.lessons[path]

    def open_app(self, path, *, confirmed=False):
        raise Halt('演示模式不会启动应用')

    def _prepare_mode(self, mode, vision):
        raise Halt('演示仅支持配置流程、示教及模拟截图')

    def describe_window(self, target):
        self._check_target(target)
        if target == LAB:
            return 'python.exe','TkTopLevel',LAB[2]
        if target == CALC:
            return 'Calculator.exe', 'ApplicationFrameWindow', CALC[2]
        return 'notepad.exe', 'Notepad', NOTE[2]

    def _record_pressed(self, vk):
        return False

    def list_controls(self, target, point=None):
        require(target in self._windows,'请刷新窗口')
        if target != CALC:
            return [], [], None
        hit = button_at(*point) if point else None
        return list(BUTTONS), ['CalculatorResults'], hit

    def anchor(self, target, frame, area):
        self._check_image(target, frame, area)
        x,y = frame.pos(area)
        return dict(method='anchor', anchor='top_left', x=x, y=y,
                    width=400, height=160, dpi=96)

    def _activate(self, target):
        pass

    def _monitor(self):
        pass

    def _frame(self):
        pixels = bytearray(bytes.fromhex('eef3f8') * 400 * 160)
        def box(x, y, w, h, color='18364d'):
            for row in range(y,y+h):
                start = (row*400+x)*3
                pixels[start:start+3*w] = bytes.fromhex(color)*w
        def digit(x,y,number):
            for k,rect in zip('abcdefg',[(0,0,24,4),(20,0,4,24),(20,24,4,24),
                                          (0,44,24,4),(0,24,4,24),(0,0,4,24),(0,22,24,4)]):
                if k in DIGITS[int(number)]:
                    a,b,w,h = rect
                    box(x+a,y+b,w,h)
        if self.target == CALC:
            for i,number in enumerate(reversed(self.number[-10:])):
                digit(355-i*30,12,number)
            for i in range(4):
                box(i*100+4,76,92,76,'ffffff')
            digit(38,90,'1')
            digit(238,90,'2')
            box(136,112,28,4)
            box(148,100,4,28)
            box(336,105,28,4)
            box(336,119,28,4)
        elif self.target == LAB:
            box(32,24,336,18)
            box(32,78,150,54,'388576')
            box(218,78,150,54,'388576')
        elif self.text:
            box(14,20,min(370,len(self.text)*14),16,'2677cc' if self.selected else '18364d')
        return Frame('demo', (0,0,400,160), bytes(pixels), time.monotonic())

    def work(self, mode, term, model, frame, area):
        if mode=='capture':
            self.events.put(('result',(self._frame(),{},'模拟截图')))
            return
        port = DemoPort(self)
        result = engine.run(model,port,lambda line:self.events.put(('log',line)))
        self.events.put(('profile',(result,port.frame)))


def button_at(x,y):
    if 0<=x<400 and 4<=x%100<96 and 76<=y<152:
        return list(BUTTONS)[x//100]


class DemoPort:
    """Small calculator and document for exercising the real plan interpreter."""
    def __init__(self, api):
        self.api = api
        self.sent = False
        self.frame = self.left = None
        self.replace = False
        self.scene = {LAB:'Home',NOTE:'P001',CALC:'Calculator'}[api.target]
        self.expected = None

    def expect(self,via,dest):
        self.expected = (via,dest)

    def transition(self,via,dest,limit):
        self.wait(.18)
        if self.expected!=(via,dest):
            raise engine.Blocked('E2004','模拟窗口不符合配置')
        self.expected = None
        self.frame = None
        return '模拟窗口 · '+self.scene

    def stopped(self):
        return self.api.cancel.is_set()

    def check(self, app, page, limit):
        require(not self.stopped(),'演示已停止')
        title = self.api.target[2]
        if self.api.target==LAB:title='VisionPilot Lab - '+self.scene
        if self.scene=='Find':title='查找'
        cls={LAB:'TkTopLevel',CALC:'ApplicationFrameWindow',NOTE:'Notepad'}[self.api.target]
        if self.scene=='Find':cls='#32770'
        if not matches(page,cls,title) or 'marker' in page:
            raise engine.Blocked('E2001','请选择对应的模拟窗口')

    def preflight(self, plan):
        pass

    def eligible(self, method, control):
        if method['action']=='HOTKEY':
            if (method['focus']=='editor') != (self.api.target==NOTE):
                raise engine.Unavailable('E2002','模拟焦点不匹配')
        elif self.button(control) not in BUTTONS:
            raise engine.Unavailable('E2002','模拟按钮不存在')

    def button(self, control):
        loc = control['locator']
        if loc['method']=='anchor':
            return button_at(loc['x'],loc['y'])
        return loc['id']

    def read(self, control, limit):
        if control['type']=='input':
            return self.api.text
        require(control['locator']['id']=='CalculatorResults','未知模拟读数')
        return self.api.number

    def all_selected(self, control):
        return bool(self.api.text and self.api.selected)

    def snapshot(self):
        self.frame = self.api._frame()

    def wait(self, seconds):
        require(not self.api.cancel.wait(seconds),'演示已停止')

    def close(self):
        pass

    def dispatch(self, step, control, limit):
        op = step['action']
        if op=='HOVER':
            return
        if op=='INPUT':
            require(self.api.target==NOTE and not self.stopped(),'已停止或目标不符')
            self.sent = True
            self.api.text = step['value']
            self.api.selected = False
            return
        if op=='HOTKEY':
            self.eligible(step, control)
            sequence = step['sequence']
        elif op=='PRESS':
            sequence = [[step['key']]]
        else:
            sequence = [[BUTTONS.get(self.button(control))]]
        for chord in sequence:
            self.wait(.1)
            if self.expected:
                flow = {(LAB,'Home',('F2',)):('same','Detail'),
                        (LAB,'Detail',('F3',)):('owned','Info'),
                        (LAB,'Info',('ESC',)):('return','Detail'),
                        (LAB,'Detail',('ESC',)):('same','Home'),
                        (LAB,'Home',('F5',)):('new','Report'),
                        (LAB,'Report',('ESC',)):('return','Home'),
                        (NOTE,'P001',('CTRL','F')):('owned','Find'),
                        (NOTE,'Find',('ESC',)):('return','P001')}
                via,scene=flow.get((self.api.target,self.scene,tuple(chord)),(None,None))
                require(via==self.expected[0],'模拟场景未定义此操作')
                self.scene=scene
                self.sent=True
                continue
            key = chord[-1]
            if self.api.target==NOTE and chord==['CTRL','A']:
                self.api.selected = True
            elif self.api.target!=CALC or len(chord)!=1 or not key:
                raise Halt('此操作未在演示中模拟')
            elif key=='ESC':
                self.api.number, self.left = '0', None
            elif key=='ADD':
                self.left, self.replace = int(self.api.number), True
            elif key=='ENTER' and self.left is not None:
                self.api.number = str(self.left + int(self.api.number))
                self.left, self.replace = None, True
            elif key.isdigit():
                self.api.number = key if self.replace else str(int(self.api.number+key))
                self.replace = False
            else:
                raise Halt('此按键未在演示中模拟')
            self.sent = True


if __name__=='__main__':
    api = DemoPilot()
    target = api.list_windows()[0]['target']
    print(json.dumps(api.list_apps(),ensure_ascii=False))
    plan = api.preview(target,'profile/Calculator/W004')
    print(plan['preview'])
    api.execute(plan['ticket'],confirmed=True)
    while api.get_status()['busy']:
        api.poll()
        time.sleep(.035)
    print(json.dumps(api.get_status(),ensure_ascii=False))
    print(json.dumps(api.get_logs(),ensure_ascii=False))
