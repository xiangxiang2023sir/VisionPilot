"""Manual capture and guarded, one-shot replay for Windows."""
import ctypes as C
from ctypes import wintypes as W
import math
import time
from core import Halt,require
import hotkeys
import points as pt
from windows_port import executable,Probe,focused_edit,focus_info
from dictionary import application


def dpi(w,h):
    return w.bind(w.U,'GetDpiForWindow',W.UINT,W.HWND)(h)


def identify(w,h,pid):
    require(h and w.pid(h)==pid and w.visible(h) and not w.cloaked(h) and not w.minimized(h),
            '窗口已关闭、隐藏或最小化')
    exe=executable(w,pid).casefold()
    cls,title=w.window_class(h),w.window_title(h)
    app=application(exe,cls,title)
    role='owned' if w.get_window(h,w.GW_OWNER) else 'window'
    if exe=='qqlive.exe':
        if any(w.player_layer(h,o) for o in w.process_windows(pid)):
            role='player'
        elif title.strip()=='腾讯视频':
            role='main'
    return app,cls,role


def accepts(w,target,r):
    return identify(w,*target[:2])==(r['app'],r['cls'],r['role'])


def hit(w,h,point):
    top=w.ancestor(w.at(w.W.POINT(*point)),w.GA_ROOT)
    require(top==h or w.player_layer(h,top),'落点被其他窗口遮挡')
    return top


def record(w,target,stop):
    h,pid,_=target
    app,cls,role=identify(w,h,pid)
    d=w.Desktop(target,stop)
    d.arm()
    require(not any(k in w.window_title(h) for k in ('密码','登录','支付','授权')),'敏感窗口不记录')
    pos=d.pointer
    hit(w,h,pos)
    if role=='main':
        from explore_port import first_home_frame
        f,_=first_home_frame(w,d,d.guard,lambda _:None)
    else:
        f=d.capture()
    left,top,width,height=f.rect
    xy=[pos[0]-left,pos[1]-top]
    point=dict(xy=xy,sig=pt.make_signature(f,xy))
    meta=dict(app=app,cls=cls,role=role,size=[width,height],dpi=dpi(w,h))
    d.guard()
    require(meta['dpi'] and w.box_of(h)==f.rect,'窗口布局已改变')
    return meta,point,f


def suggestion(frame,point):
    from local_ocr import read
    from tencent_results import labels
    x,y=point['xy']
    width,height=frame.rect[2:]
    region=[max(0,x-96),max(0,y-36),min(width,x+96),min(height,y+36)]
    names={s.text for s in labels(read(frame,region,timeout=4)) if pt.valid_name(s.text)
           and s.box[0]-5<=x<=s.box[2]+5 and s.box[1]-6<=y<=s.box[3]+6}
    return next(iter(names)) if len(names)==1 else ''


def mouse(w,flag,data=0):
    w.push([w.INPUT(0,w.INPUTDATA(m=w.MOUSE(0,0,data & 0xffffffff,flag,0,0)))])


def drag(w,d,rect,end):
    # Only our left button is held. Never release another user's keys or move after stop.
    start=d.pointer
    require(not w.pressed(1),'鼠标左键已按下')
    try:
        mouse(w,2)
        for n in range(1,25):
            require(not d.cancel.wait(.015) and not w.pressed(0x77),'拖动已停止')
            require(w.pid(d.hwnd)==d.proc and w.foreground()==d.hwnd and w.box_of(d.hwnd)==rect,
                    '拖动中窗口改变')
            require(w.mouse_position()==d.pointer and w.pressed(1) and
                    not any(w.pressed(v) for v in (2,4,16,17,18,91,92)), '拖动被接管')
            target=tuple(round(a+(b-a)*n/24) for a,b in zip(start,end))
            hit(w,d.hwnd,target)
            require(not d.cancel.is_set() and not w.pressed(0x77),'拖动已停止')
            require(w.move(*target),'鼠标移动失败')
            d.pointer=target
    finally:
        mouse(w,4)


def button(w,right=False):
    down,up=(8,16) if right else (2,4)
    try:
        mouse(w,down)
    finally:
        mouse(w,up)


def thumb(r,pts,frame,guard):
    a,b=pts[int(r['local']):][:2]
    signature=r['points'][-1]['sig']
    require(pt.contrast(signature)>=35,'滑钮特征不足，请重新记录滑钮中心')
    length=round(math.dist(a,b))
    hits=[]
    for i in range(length+1):
        if i%24==0:
            guard()
        xy=tuple(round(u+(v-u)*i/length) for u,v in zip(a,b))
        sig=pt.make_signature(frame,xy)
        if pt.contrast(sig)>=28 and pt.distance(signature,sig)<=.48:
            hits.append((pt.distance(signature,sig),i,xy))
    require(hits and hits[-1][1]-hits[0][1]<=14,'当前滑钮没有唯一匹配，已取消拖动')
    return min(hits)[2]


def verify(r,pts,frame):
    mode=r['mode']
    checks=[(p['sig'],xy) for p,xy in zip(r['points'],pts)]
    if mode=='slide_drag':
        checks.pop()
    if mode in pt.SLIDERS:
        # A changing fill can invalidate one endpoint. Never trust just a flat patch.
        if r['local']:
            require(pt.match(checks[0][0],frame,checks[0][1]),'局部锚点不匹配')
        require(any(pt.contrast(sig)>=28 and pt.match(sig,frame,xy) for sig,xy in checks),
                '滑轨没有可核对的固定特征，请用 F5 增加参考点')
    else:
        require(all(pt.match(sig,frame,xy) for sig,xy in checks),'按钮或锚点特征变化，请核对页面并重新示教')
        require(any(pt.contrast(sig)>=28 for sig,xy in checks),'位置特征不足，请选有文字或图标的位置，或增加 F5 锚点')



def run(w,d,r,text='',locate=False):
    pt.validate(r)
    value=pt.parameter(r['mode'],text)
    h=d.hwnd
    require(accepts(w,(h,d.proc),r),'程序、窗口类型或播放器身份不符')
    require(dpi(w,h)==r['dpi'],'显示缩放已变，请重新示教')
    d.active=False
    if r['role']=='main':
        from explore_port import first_home_frame
        f,_=first_home_frame(w,d,d.guard,lambda _:None)
    else:
        f=d.capture()
    rect=f.rect
    pts=pt.positions(r,rect[2:])
    dest=pt.destination(r,pts,value)
    def absolute(p):
        return p[0]+rect[0],p[1]+rect[1]
    def guard():
        d.guard()
        require(w.box_of(h)==rect and dpi(w,h)==r['dpi'],'窗口位置、尺寸或缩放已变化')
    def aim(p):
        guard()
        target=absolute(p)
        hit(w,h,target)
        require(w.move(*target),'移动鼠标失败')
        d.pointer=target
        d.delay(.12)
        guard()
    mode=r['mode']
    start=pts[int(r['local'])] if mode=='drag' else dest
    if mode=='slide_drag' and not locate:
        start=thumb(r,pts,f,guard)
    aim(start)
    current=d.capture()
    guard()
    if locate:
        try:
            verify(r,pts,current)
            status='图像特征匹配'
        except Halt as exc:
            status=str(exc)
        return f'仅定位到 {dest}，未点击。{status}'
    verify(r,pts,current)
    if mode=='slide_drag':
        require(pt.match(r['points'][-1]['sig'],current,start),'滑钮已移动')
    require(accepts(w,(h,d.proc),r),'窗口身份已变化')
    hit(w,h,d.pointer)
    guard()
    if mode=='hover':
        return '已悬停，未点击，请核对实际效果'
    if mode=='key':
        info=focus_info(w,h)
        require(not info.caret and not any(s in w.window_class(info.focus).lower()
                for s in ('edit','textbox','combobox')),'焦点在编辑框中，不发送快捷键')
    guard()
    d.manual_sent=True
    if mode in ('drag','slide_drag'):
        drag(w,d,rect,absolute(dest))
    elif mode=='wheel':
        mouse(w,0x800,120*r['option'])
    elif mode=='key':
        hotkeys.send(w,hotkeys.from_accelerator(r['option']))
    else:
        button(w,mode=='right')
        if mode=='double':
            d.delay(.065)
            guard()
            w.unobstructed(h,rect)
            hit(w,h,d.pointer)
            guard()
            button(w)
        if mode=='text':
            d.delay(.22)
            probe=Probe()
            try:
                until=time.monotonic()+6
                def read():
                    guard()
                    w.unobstructed(h,rect)
                    loc,ident,old=focused_edit(w,h,probe,guard,until)
                    x,y,a,b=loc['rect']
                    require(x<=dest[0]<x+a and y<=dest[1]<y+b,'焦点不在所选输入框')
                    return loc,ident,old
                loc,ident,old=read()
                require(old=='','输入框已有内容，请先手动清空')
                require(read()==(loc,ident,''),'输入目标改变')
                guard()
                w.keys(value)
                d.delay(.15)
                require(read()==(loc,ident,value),'文字已发送但未确认，请勿补发')
                return '已读回输入内容，未发送回车'
            finally:
                probe.close()
    return '已执行一次，请核对实际效果，勿自动重试'
