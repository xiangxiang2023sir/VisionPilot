"""A guarded Windows adapter for exploration and one-word local replay."""
from collections import Counter
import time
import uuid
from dataclasses import replace

from core import Halt,Occluded,require
from exploration import NAV,BACK,DENY,PROMPT,Scene,match,parse,short
import local_ocr
from tencent_results import labels
from windows_port import Probe,executable


# Prefer non-navigation section headings for local-only observations.
HEADINGS=('为你推荐','热门推荐','正在热播','电影频道','电视剧频道','电影片库','热播电影','全部电影',
          '全部电视剧','正在追剧','分类筛选','全部类型','设置中心','快捷键列表','播放选项','界面设置',
          '播放记录','观看历史','版本信息','个人中心','常用功能','热门综艺','新片上线')


def readings(frame):
    lines=list(labels(local_ocr.read(frame)))
    counts=Counter(line.text for line in lines)
    sensitive=('扫码登录','登录验证','请输入密码','支付密码','确认支付','确认购买','允许访问','是否删除','确认删除')
    require(not any(any(word in line.text for word in sensitive) for line in lines),
            '遇到登录、付款或权限提示，已停止。请人工处理后继续')
    return {line.text:list(line.box) for line in lines if counts[line.text]==1 and short(line.text)}


def accessible(win,hwnd,frame,guard):
    """Local UIA names are independent evidence. Accelerator strings are hints only."""
    probe=None
    names,keys={},{}
    try:
        probe=Probe()
        limit=time.monotonic()+5
        items=probe.query(hwnd,'@catalog',guard,limit)['items']
        counts=Counter(i['id'] for i in items)
        left,top,w,h=frame.rect
        for item in items[:48]:
            key=item['id']
            if counts[key]!=1 or item['kind']!='ControlType.Button' or time.monotonic()>=limit:
                continue
            data=probe.query(hwnd,key,guard,limit)
            name=data['label'].strip()
            x,y=data['x']-left,data['y']-top
            a,b=x+data['w'],y+data['h']
            if data['kind']!='ControlType.Button' or not short(name) or not (0<=x<a<=w and 0<=y<b<=h):
                continue
            if name in names:
                names[name]=None
                continue
            names[name]=[x,y,a,b]
            if short(data.get('accelerator','').replace('+','-')):
                keys[name]=data['accelerator']
    except (OSError,Halt,ValueError,KeyError,TypeError,AttributeError):
        guard()
    finally:
        if probe:
            probe.close()
    return {n:b for n,b in names.items() if b},keys


def center(b):
    return (b[0]+b[2])//2,(b[1]+b[3])//2


def near(a,b):
    return all(abs(x-y)<=6 for x,y in zip(center(a),center(b)))


def read_labels(win,hwnd,frame,guard):
    try:
        seen=readings(frame)
    except Halt as exc:
        if '已停止' in str(exc):
            raise
        seen={}
    buttons,keys=accessible(win,hwnd,frame,guard)
    for name,box in buttons.items():
        if name not in seen:
            seen[name]=box
        elif not near(box,seen[name]):
            del seen[name]
    return seen,keys


def transition(w,pid,source,previous,owner):
    hwnd=w.foreground()
    require(hwnd and w.pid(hwnd)==pid,'焦点已转到其他程序，请人工检查')
    current=w.process_windows(pid)
    if hwnd==source:
        require(current==previous,'出现未识别的窗口，停止自动探索')
        return hwnd,'same'
    require(hwnd not in previous and current==previous|{hwnd},'新窗口不唯一，无法确认归属')
    parent=w.get_window(hwnd,w.GW_OWNER) or 0
    require(parent in (0,source) and (w.get_window(source,w.GW_OWNER) or 0)==owner,
            '子窗口与来源不匹配')
    return hwnd,'owned' if parent else 'new'


def guarded_click(w,desk,frame,box,handles,check):
    check()
    require(w.process_windows(desk.proc)==handles,'窗口列表已变，取消点击')
    x,y=center(box)
    fresh=desk.capture()
    frame.check_patch(fresh,box,time.monotonic(),ttl=90)
    require(0<box[2]-box[0]<=320 and 0<box[3]-box[1]<=120,'按钮区域过大')
    require(w.ancestor(w.at(w.W.POINT(x+frame.rect[0],y+frame.rect[1])),w.GA_ROOT)==desk.hwnd,
            '目标不在原窗口内')
    check()
    desk.perform(fresh,'manual_click',box,'',time.monotonic()+5)


def first_home_frame(w,desk,check,log):
    """A small same-process window is a reason to wait, never to bypass capture guards."""
    hwnd,proc=desk.hwnd,desk.proc
    def identity():
        return w.box_of(hwnd),w.window_class(hwnd),w.get_window(hwnd,w.GW_OWNER) or 0
    original=identity()
    x,y,_,_=original[0]
    handles=w.process_windows(proc)
    waiting=None
    # Limited to the very first frame, before registration or any input.
    for attempt in range(21):
        check()
        desk.guard()
        require(identity()==original,'等待期间主窗口位置或身份已改变，请刷新后重试')
        current=w.process_windows(proc)
        if waiting is not None:
            require(current-{waiting}==handles-{waiting},'等待期间出现其他窗口变化，停止识别')
        try:
            frame=desk.capture()
        except Occluded as exc:
            h=exc.hwnd
            if w.pid(h)!=proc or w.window_class(h)!='EVO_WidgetWin_0':
                raise
            r=w.W.RECT()
            if not w.window_rect(h,w.C.byref(r)):
                raise
            width,height=r.right-r.left,r.bottom-r.top
            if not (0<width<=320 and 0<height<=80) or waiting not in (None,h):
                raise
            owner=w.get_window(h,w.GW_OWNER) or 0
            titled='有标题' if w.window_title(h) else '无标题'
            cx,cy=desk.pointer
            detail=(f'{exc} · 浮窗左上角相对客户区 ({r.left-x},{r.top-y})'
                    f' · 相对鼠标 ({r.left-cx},{r.top-cy}) · 所有者 0x{owner:X} · {titled}')
            if not attempt:
                waiting=h
                log('发现同进程小浮窗，等待遮挡消失。'+detail)
            if attempt==20:
                raise Occluded(h,detail+'。浮窗仍在遮挡，未上传截图。请移开浮条或将鼠标移到窗口外再试。') from None
            desk.delay(.15)
            continue
        if waiting is not None:
            # Require another completely unobstructed observation after settling.
            desk.delay(.2)
            check()
            require(identity()==original and w.process_windows(proc)==current,
                    '遮挡消失后窗口仍在变化，请等待稳定后再试')
            frame=desk.capture()
            log('遮挡已消失，重新截图通过。')
        return frame,current


class Windows:
    def __init__(self,api,target,model,check,ask):
        self.api,self.w,self.model,self.check,self.ask=api,api.win,model,check,ask
        self.root,self.pid,_=target
        self.app=api.describe_window(target)[0].casefold()
        self.cancel=api.cancel
        self.pointer=None
        self.calls=0
        self.first=True
        self.log=lambda message:None
        self.snapshot_only=False
        self.notify=lambda message:None

    def desk(self,hwnd):
        w=self.w
        self.check()
        require(w.pid(hwnd)==self.pid and executable(w,self.pid).casefold()==self.app
                and w.visible(hwnd) and not w.minimized(hwnd) and not w.cloaked(hwnd),
                '软件或窗口已改变')
        title=w.window_title(hwnd)
        require(not any(s in title for s in ('登录','支付','授权','密码','购买','确认删除')),
                '请人工处理敏感窗口后重新学习')
        d=w.Desktop((hwnd,self.pid,title),self.cancel)
        d.arm()
        if self.pointer is not None:
            require(d.pointer==self.pointer,'检测到鼠标移动，已停止')
        self.pointer=d.pointer
        return d

    def see(self,hwnd=None,hint='首页'):
        hwnd=hwnd or self.root
        self.current=hwnd
        w=self.w
        desk=self.desk(hwnd)
        initial=self.first and hwnd==self.root and self.app=='qqlive.exe'
        self.first=False
        if initial:
            frame,handles=first_home_frame(w,desk,self.check,self.log)
        else:
            handles=w.process_windows(self.pid)
            frame=desk.capture()
        frame=replace(frame,fid=uuid.uuid4().hex[:12])
        def guard():
            self.check()
            desk.guard()
        visible,shortcuts=read_labels(w,hwnd,frame,guard)
        guard()
        require(w.process_windows(self.pid)==handles,'识别时窗口列表已变化')
        cls,owner=w.window_class(hwnd),w.get_window(hwnd,w.GW_OWNER) or 0
        if self.model:
            require(self.calls<64,'本轮视觉请求已达 64 次上限')
            self.calls+=1
            data=self.model.inspect(PROMPT,frame,self.cancel,self.notify)
            self.check()
            page,marker,items=parse(frame,data,self.log)
        else:
            # OCR-only is intentionally narrower. A hint alone never proves a page.
            page=hint
            marker=next((n for n in HEADINGS if n in visible),hint if hint in visible else '')
            extra={'搜索':'field','搜索框':'field','弹幕':'toggle','静音':'toggle',
                   '音量':'slider','进度':'slider','播放':'action','暂停':'action','下一集':'action',
                   '登录':'risk','购买':'risk','开通会员':'risk','删除':'risk','发送':'risk'}
            items={name:dict(kind=extra.get(name,'back' if name in BACK else 'nav'),box=box)
                   for name,box in visible.items() if name in NAV|BACK or name in extra}
        # A model cannot turn an unverified page title into a replay marker.
        if marker not in visible:
            marker=next((n for n in HEADINGS if n in visible),'')
        # A read-only scan ends at the original snapshot. Interactive use still
        # requires the same foreground window and stationary pointer after inference.
        if not self.snapshot_only:
            require(w.process_windows(self.pid)==handles,'识别时窗口列表已变化')
            guard()
        return Scene(self.app,cls,page,marker,items,visible,hwnd,owner,frame,handles,shortcuts)

    def offer(self,scene,name):
        if not getattr(self,'assist',True):
            return False
        return self.prompt(scene,'无法独立核对「'+name+'」。可跳过，或亲自示范一次安全的页面跳转。')

    def prompt(self,scene,text):
        answer=self.ask(text,scene.window)
        self.pointer=None
        self.check()
        return answer

    def act(self,scene,name,manual=False):
        require(not self.snapshot_only,'首轮识别禁止点击')
        w=self.w
        desk=self.desk(scene.window)
        require(scene.handles==w.process_windows(self.pid) and
                w.window_class(scene.window)==scene.cls,'原窗口已变化')
        if manual:
            require(w.box_of(scene.window)==scene.frame.rect,'示范前目标窗口已变化')
            # Only sample the physical left-click explicitly requested in the prompt.
            end=time.monotonic()+20
            while time.monotonic()<end:
                self.check()
                if w.pressed(1):
                    x,y=w.mouse_position()
                    l,t,a,b=scene.frame.rect
                    require(l<=x<l+a and t<=y<t+b,'示范不在原客户区')
                    box=scene.items.get(name,{}).get('box')
                    if box:
                        require(box[0]-5<=x-l<=box[2]+5 and box[1]-5<=y-t<=box[3]+5,
                                '示范与目标位置不符，未记录')
                    require(w.pid(scene.window)==self.pid,'示范目标已改变')
                    self.last_point=[x-l,y-t]
                    break
                require(w.foreground()==scene.window,'示范前窗口已变化')
                time.sleep(.015)
            else:
                raise Halt('未观察到示范点击，请从首页继续')
            self.pointer=None
        else:
            require(name in NAV|BACK and not DENY.search(name) and match(scene,name),'没有可靠的导航目标')
            guarded_click(w,desk,scene.frame,scene.labels[name],scene.handles,self.check)
            self.pointer=desk.pointer
        self.cancel.wait(.85)
        self.check()

    def follow(self,scene,name,manual):
        self.act(scene,name,manual)
        hwnd,via=transition(self.w,self.pid,scene.window,scene.handles,scene.owner)
        child=self.see(hwnd,name)
        if via=='same':
            require(child.cls==scene.cls and child.owner==scene.owner and child.frame.rect==scene.frame.rect,
                    '页面切换伴随窗口布局变化')
            require(child.marker and child.marker in child.labels and child.marker not in scene.labels,
                    '无法独立确认新页面，请人工返回原页面后继续')
        return child,via

    def restore(self,child,parent):
        # Never close the main application, never send a generic Escape/Alt+F4.
        returns=[parent.name,'返回','上一步','返回首页']
        if child.window!=parent.window:
            returns=['关闭','返回']

        safe=next((n for n in returns if n in NAV|BACK and match(child,n)
                   and child.items[n]['kind'] in ('nav','back') and
                   (n!='返回首页' or parent.name=='首页')),None)
        if safe is not None and child.window==parent.window and safe=='关闭':
            safe=None
        if safe is None:
            require(getattr(self,'assist',True),'没有可证实的返回方法，请人工返回。')
            require(self.prompt(child,'请示范一次返回「'+parent.name+'」的操作，勿关闭主程序。'),
                    '未确认返回方法，请人工恢复首页')
            self.act(child,'人工返回',True)
            method=dict(name='人工返回',point=self.last_point)
        else:
            self.act(child,safe)
            method=dict(name=safe,box=child.labels[safe])
        require(self.w.foreground()==parent.window and self.w.process_windows(self.pid)==parent.handles,
                '原窗口未恢复，停止探索')
        restored=self.see(parent.window,parent.name)
        require(restored.cls==parent.cls and restored.owner==parent.owner and
                restored.frame.rect==parent.frame.rect and
                (child.window!=parent.window or
                 (parent.marker and parent.marker in restored.labels and child.marker not in restored.labels)),
                '无法核实已回到原页面')
        return restored,method


def replay(api,record):
    """Exactly one navigation, using only local matching and the original safety guards."""
    w,d=api.win,api.desk
    pid,hwnd=d.proc,d.hwnd
    name=record['button']
    require(name in NAV and not DENY.search(name) and executable(w,pid).casefold()==record['app']
            and w.window_class(hwnd)==record['source'],'软件或功能不符')
    handles=w.process_windows(pid)
    owner=w.get_window(hwnd,w.GW_OWNER) or 0
    frame=d.capture()
    visible,_=read_labels(w,hwnd,frame,d.guard)
    require(record['before'] in visible and record['after'] not in visible and
            name in visible and near(visible[name],record['box']),'请恢复学习时的页面和窗口尺寸')
    guarded_click(w,d,frame,visible[name],handles,d.guard)
    require(not api.cancel.wait(.85),'已停止')
    target,via=transition(w,pid,hwnd,handles,owner)
    require(via==record['via'] and w.window_class(target)==record['target'],'页面跳转与学习记录不符')
    after=w.Desktop((target,pid,w.window_title(target)),api.cancel)
    after.arm()
    result=after.capture()
    observed,_=read_labels(w,target,result,after.guard)
    after.guard()
    require(record['after'] in observed and record['before'] not in observed,'未核实目标页标记')
    return result,dict(player_target=(target,pid,w.window_title(target))),'已核实目标页标记'
