"""Windows-only desktop boundary. No third-party packages or global hooks."""
import ctypes as C
from ctypes import wintypes as W
import os
import time
from core import Frame, Halt, Occluded, PatchChanged, require
import hover

U=C.WinDLL('user32',use_last_error=True)
G=C.WinDLL('gdi32',use_last_error=True)
P=C.c_void_p
I=C.c_int
D=W.DWORD

def bind(lib,name,result,*args):
    f=getattr(lib,name)
    f.argtypes=args
    f.restype=result
    return f

def dpi():
    try:
        if bind(U,'SetProcessDpiAwarenessContext',I,P)(-4):
            return
    except AttributeError:
        pass
    bind(U,'SetProcessDPIAware',I)()

class MOUSE(C.Structure):
    _fields_=[('dx',W.LONG),('dy',W.LONG),('data',D),('flags',D),('time',D),('extra',C.c_size_t)]
class KEY(C.Structure):
    _fields_=[('vk',W.WORD),('scan',W.WORD),('flags',D),('time',D),('extra',C.c_size_t)]
class INPUTDATA(C.Union):
    _fields_=[('m',MOUSE),('k',KEY)]
class INPUT(C.Structure):
    _fields_=[('kind',D),('data',INPUTDATA)]

enum_cb=C.WINFUNCTYPE(I,P,W.LPARAM)
enum=bind(U,'EnumWindows',I,enum_cb,W.LPARAM)
pid_of=bind(U,'GetWindowThreadProcessId',D,P,C.POINTER(D))
visible=bind(U,'IsWindowVisible',I,P)
title_of=bind(U,'GetWindowTextW',I,P,W.LPWSTR,I)
class_of=bind(U,'GetClassNameW',I,P,W.LPWSTR,I)
get_window=bind(U,'GetWindow',P,P,W.UINT)
GW_OWNER=4
GA_ROOT=2
PLAYER_TITLE='ViewsPlayerPluginWnd'
PLAYER_CLASS='EVO_WidgetWin_0'
foreground=bind(U,'GetForegroundWindow',P)
activate=bind(U,'SetForegroundWindow',I,P)
minimized=bind(U,'IsIconic',I,P)
show=bind(U,'ShowWindow',I,P,I)
client=bind(U,'GetClientRect',I,P,C.POINTER(W.RECT))
to_screen=bind(U,'ClientToScreen',I,P,C.POINTER(W.POINT))
window_rect=bind(U,'GetWindowRect',I,P,C.POINTER(W.RECT))
at=bind(U,'WindowFromPoint',P,W.POINT)
ancestor=bind(U,'GetAncestor',P,P,I)
metrics=bind(U,'GetSystemMetrics',I,I)
key_state=bind(U,'GetAsyncKeyState',C.c_short,I)
cursor=bind(U,'GetCursorPos',I,C.POINTER(W.POINT))
move=bind(U,'SetCursorPos',I,I,I)
send=bind(U,'SendInput',W.UINT,W.UINT,C.POINTER(INPUT),I)
getdc=bind(U,'GetDC',P,P)
release=bind(U,'ReleaseDC',I,P,P)
make_dc=bind(G,'CreateCompatibleDC',P,P)
delete_dc=bind(G,'DeleteDC',I,P)
make_dib=bind(G,'CreateDIBSection',P,P,P,W.UINT,C.POINTER(P),P,D)
select=bind(G,'SelectObject',P,P,P)
delete=bind(G,'DeleteObject',I,P)
blit=bind(G,'BitBlt',I,P,I,I,I,I,P,I,I,D)
flush=bind(G,'GdiFlush',I)
try:
    cloaked_api=bind(C.WinDLL('dwmapi'),'DwmGetWindowAttribute',W.LONG,P,D,P,D)
except (OSError,AttributeError):
    cloaked_api=None

def cloaked(hwnd):
    v=D()
    return bool(cloaked_api and cloaked_api(hwnd,14,C.byref(v),4)==0 and v.value)

def pid(hwnd):
    v=D()
    pid_of(hwnd,C.byref(v))
    return v.value

def window_class(hwnd):
    buf=C.create_unicode_buffer(256)
    return buf.value if class_of(hwnd,buf,len(buf)) else ''

def window_title(hwnd):
    buf=C.create_unicode_buffer(512)
    return buf.value if title_of(hwnd,buf,len(buf)) else ''

def player_layer(hwnd,other):
    """Only the exact render layer directly owned by this player can pass."""
    if not hwnd or not other or hwnd==other or window_class(other)!=PLAYER_CLASS:
        return False
    proc=pid(hwnd)
    return bool(proc and pid(other)==proc and get_window(other,GW_OWNER)==hwnd
                and window_title(other)==PLAYER_TITLE)

def process_windows(proc):
    """All visible top-level handles, including untitled dialogs and owned windows."""
    handles=set()
    @enum_cb
    def collect(hwnd,_):
        if pid(hwnd)==proc and visible(hwnd) and not cloaked(hwnd):
            handles.add(hwnd)
        return 1
    require(enum(collect,0),'无法枚举进程窗口')
    return frozenset(handles)

def listing():
    """Return selectable window tuples and their unique, aligned display labels."""
    items=[]
    players=set()
    @enum_cb
    def collect(hwnd,_):
        if visible(hwnd) and not cloaked(hwnd):
            proc=pid(hwnd)
            if not proc or proc==os.getpid():
                return 1
            title=window_title(hwnd)
            if title==PLAYER_TITLE:
                owner=get_window(hwnd,GW_OWNER)
                if player_layer(owner,hwnd):
                    players.add((owner,proc))
                    return 1  # Select the player, never its render layer.
            if title:
                items.append((hwnd,proc,title))
        return 1
    enum(collect,0)
    return items,window_labels(items,players)

def window_labels(items,players):
    labels=[]
    tencent_players={p for h,p,t in items if (h,p) in players and '腾讯视频' in t}
    candidates=[(h,p) for h,p,t in items if t.strip()=='腾讯视频'
                and (h,p) not in players and p in tencent_players]
    for hwnd,proc,title in items:
        r=W.RECT()
        size='尺寸未知'
        if client(hwnd,C.byref(r)) and r.right>0 and r.bottom>0:
            size=f'{r.right}×{r.bottom}'
        role=''
        if (hwnd,proc) in players:
            role='[播放窗口] '
        elif (hwnd,proc) in candidates and sum(p==proc for _,p in candidates)==1:
            role='[疑似首页] '
        labels.append(f'{role}0x{hwnd:X} · {size} · {title[:48]} · PID {proc}')
    return labels

def box_of(hwnd):
    r,p=W.RECT(),W.POINT()
    require(client(hwnd,C.byref(r)) and to_screen(hwnd,C.byref(p)), '无法读取目标窗口')
    w,h=r.right,r.bottom
    require(w>=100 and h>=60 and p.x>=0 and p.y>=0 and
            p.x+w<=metrics(0) and p.y+h<=metrics(1),'请把完整的目标客户区放到主屏幕内')
    require(w*h<=9000000,'窗口过大，请缩小后重试')
    return p.x,p.y,w,h

class HoverReview:
    """One manual highlight check. Never reused for a subsequent action or preview."""
    def __init__(self,point,layer):
        self.point=point
        self.layer=layer
        self.tip=None

    def allows(self,hwnd,other,r):
        # Tencent 11.196 at 150%: two-character tip 61x38 at cursor + (13,22).
        # Match in physical screen pixels with at most two pixels of rounding.
        cx,cy=self.point
        dx,dy=r.left-cx,r.top-cy
        width,height=r.right-r.left,r.bottom-r.top
        if not (abs(dx-13)<=2 and abs(dy-22)<=2 and
                abs(width-61)<=2 and abs(height-38)<=2 and
                r.top>=cy+hover.HEIGHT//2):
            return False
        proc=pid(hwnd)
        if not (proc and pid(other)==proc and window_class(other)==PLAYER_CLASS
                and not get_window(other,GW_OWNER) and not window_title(other)):
            return False
        candidate=(other,width,height,dx,dy)
        if self.tip is None:
            self.tip=candidate
        return self.tip==candidate

def unobstructed(hwnd,rect,control_point=None,*,review=None):
    if review:
        control_point=review.point
    x,y,w,h=rect
    found=[]
    blockers=[]
    layers=[]
    @enum_cb
    def check(other,_):
        if other==hwnd:
            found.append(True)
            return 0
        r=W.RECT()
        if (visible(other) and not minimized(other) and not cloaked(other)
                and window_rect(other,C.byref(r)) and r.right>r.left and r.bottom>r.top
                and r.left<x+w and r.right>x and r.top<y+h and r.bottom>y):
            if player_layer(hwnd,other):
                if control_point is not None:
                    cx,cy=control_point
                    if (r.left<=cx<r.left+(r.right-r.left)*.25 and
                            r.bottom-(r.bottom-r.top)*.25<=cy<r.bottom):
                        layers.append(other)
                return 1  # Keep checking for other windows above the player.
            if review and review.allows(hwnd,other,r):
                return 1  # A tip never clears any other window in the Z order.
            blockers.append((other,r))
            return 0
        return 1
    enum(check,0)
    if blockers:
        other,r=blockers[0]
        details=f' · {r.right-r.left}×{r.bottom-r.top}'
        if control_point:
            details+=f' · 相对落点 ({r.left-control_point[0]},{r.top-control_point[1]})'
        if review and pid(other)==pid(hwnd):
            details+=f' · 所有者 0x{get_window(other,GW_OWNER) or 0:X}'
            details+=' · 有标题' if window_title(other) else ' · 无标题'
        raise Occluded(other,f'目标窗口可能被遮挡 · HWND 0x{other:X} · PID {pid(other)} · '
                             f'类名 {window_class(other) or "未知"}{details}')
    require(found,'未能确认目标窗口的遮挡状态，请刷新窗口后重试')
    if review:
        require(layers==[review.layer] and
                ancestor(at(W.POINT(*review.point)),GA_ROOT)==review.layer,
                '悬停时未命中原播放组件，取消点击')
    return layers[0] if len(layers)==1 else None

def grab(rect):
    x,y,w,h=rect
    src=getdc(None)
    require(src,'无法访问屏幕')
    dc=bmp=old=None
    try:
        dc=make_dc(src)
        require(dc,'截图设备不可用')
        # Top-down 32-bit BI_RGB. Convert BGRX to RGB in memory.
        info=C.create_string_buffer(44)
        import struct
        struct.pack_into('<IiiHH',info,0,40,w,-h,1,32)
        ptr=P()
        bmp=make_dib(src,info,0,C.byref(ptr),None,0)
        require(bmp and ptr.value,'无法创建截图')
        old=select(dc,bmp)
        require(old and old!=P(-1).value and blit(dc,0,0,w,h,src,x,y,0x00CC0020),'无法复制目标图像')
        flush()
        data=C.string_at(ptr,w*h*4)
        rgb=bytearray(w*h*3)
        rgb[0::3],rgb[1::3],rgb[2::3]=data[2::4],data[1::4],data[0::4]
        require(any(rgb[::151]),'截图为黑屏，停止执行')
        return bytes(rgb)
    finally:
        if old: select(dc,old)
        if bmp: delete(bmp)
        if dc: delete_dc(dc)
        release(None,src)

def mouse_position():
    p=W.POINT()
    require(cursor(C.byref(p)), '无法取得指针位置')
    return p.x,p.y

def push(items):
    inputs=(INPUT*len(items))(*items)
    require(send(len(items),inputs,C.sizeof(INPUT))==len(items),
            'Windows 未完整接受输入。请检查权限和当前界面，勿自动重试')

def click():
    push([INPUT(0,INPUTDATA(m=MOUSE(0,0,0,flag,0,0))) for flag in (2,4)])

def keys(text=None):
    codes=[(13,0,0)] if text is None else []
    if text is not None:
        raw=text.encode('utf-16-le')
        codes=[(0,int.from_bytes(raw[i:i+2],'little'),4) for i in range(0,len(raw),2)]
    push([INPUT(1,INPUTDATA(k=KEY(v,s,f|up,0,0))) for v,s,f in codes for up in (0,2)])

def pressed(vk):
    return bool(key_state(vk)&0x8000)

class Desktop:
    def __init__(self,target,cancel):
        self.hwnd,self.proc,self.title=target
        self.cancel=cancel
        self.index=0
        self.pointer=None
        self.active=False
        self.manual_sent=False
        self.readback_layer=None
        self.layer_focused=False

    def start(self):
        require(pid(self.hwnd)==self.proc and visible(self.hwnd),'目标已关闭，请重新选择')
        if minimized(self.hwnd):
            show(self.hwnd,9)
        activate(self.hwnd)
        for _ in range(25):
            if foreground()==self.hwnd: break
            if self.cancel.wait(.04): raise Halt('已停止')
        self.arm()
        self.delay(.4)

    def arm(self):
        require(foreground()==self.hwnd,'未能激活目标窗口，请手动打开后重试')
        self.pointer=mouse_position()
        self.active=True
        self.guard()

    def check_intervention(self):
        require(not self.cancel.is_set() and not pressed(0x77),'用户停止')
        for vk in (1,2,4,16,17,18,91,92):
            if pressed(vk):
                raise Halt(f'检测到鼠标按键或修饰键，停止 · VK 0x{vk:02X}')
        require(self.pointer is None or mouse_position()==self.pointer,'检测到鼠标移动，已交还控制')

    def guard(self):
        self.check_intervention()
        require(pid(self.hwnd)==self.proc and not minimized(self.hwnd),'目标已退出或最小化')
        front=foreground()
        if front!=self.hwnd:
            # After a manual click only the exact original layer may take focus.
            # This Desktop is now read-only. Never reactivate or trust PID alone.
            if not (self.manual_sent and front and front==self.readback_layer
                    and player_layer(self.hwnd,front)):
                detail=(f'前台 HWND 0x{front:X} · PID {pid(front)} · 类名 {window_class(front)}'
                        if front else '当前无前台窗口')
                raise Halt('目标失去焦点 · '+detail)
            self.layer_focused=True

    def delay(self,seconds):
        end=time.monotonic()+seconds
        while True:
            self.guard()
            remain=end-time.monotonic()
            if remain<=0: return
            self.cancel.wait(min(.04,remain))

    def capture(self,*,review=None):
        self.guard()
        rect=box_of(self.hwnd)
        unobstructed(self.hwnd,rect,review=review)
        stamp=time.monotonic()
        data=grab(rect)
        self.guard()
        require(rect==box_of(self.hwnd),'截图时窗口已移动')
        unobstructed(self.hwnd,rect,review=review)
        self.index+=1
        return Frame(f'F{self.index:03}',rect,data,stamp)

    def check_player(self):
        self.guard()
        layers=[]
        @enum_cb
        def inspect(other,_):
            if visible(other) and not cloaked(other) and player_layer(self.hwnd,other):
                layers.append(other)
            return 1
        enum(inspect,0)
        require('腾讯视频' in window_title(self.hwnd) and len(layers)==1,
                '请在窗口列表中选择腾讯视频播放主窗口')
        return layers[0]

    def perform(self,frame,op,box,term,deadline):
        require(not self.manual_sent,'点击已发出，本次操作只允许截图复查')
        player=op=='player_click'
        manual=op=='manual_click' or player
        if manual:
            op='focus'
        require(op in ('focus','submit','dismiss','type','enter','move'),'动作无效')
        point=frame.pos(box)
        def validate():
            self.guard()
            require(time.monotonic()<deadline and box_of(self.hwnd)==frame.rect,'操作超时或窗口已移动')
            hit=ancestor(at(W.POINT(*point)),GA_ROOT)
            require(hit==self.hwnd or (op in ('move','focus','submit','dismiss') and
                    player_layer(self.hwnd,hit)), '目标点已被其他窗口遮挡')
            return hit
        before=self.capture()
        frame.check_patch(before,box,time.monotonic())
        first_hit=validate()
        control=None
        if manual and box[2]-box[0]==box[3]-box[1]==1:
            control=unobstructed(self.hwnd,frame.rect,point)
        if player:
            require(control and first_hit==control==self.check_player(),'未命中原播放组件')
            expected=hover.glyph(hover.sample(frame,box))
            hover.matching(expected,hover.glyph(hover.sample(before,box)))
        if op in ('focus','submit','dismiss','move'):
            self.pointer=None
            require(move(*point),'鼠标移动失败')
            self.pointer=point
            if op=='move': return
            self.delay(.08)
            # Bind one candidate identity across the first hover, the pre-highlight
            # check and the stable sample. Matching a tip never authorizes input.
            review=HoverReview(point,control) if control and first_hit==control else None
            hovered=self.capture(review=review) if review else self.capture()
            if player:
                hover.matching(expected,hover.glyph(hover.sample(hovered,box)))
            report=None
            ratio=None
            try:
                frame.check_patch(hovered,box,time.monotonic())
            except PatchChanged as change:
                # Only a selected manual point on the verified player control strip.
                if not control or first_hit not in (self.hwnd,control):
                    raise
                ratio=change.ratio
            if ratio is not None or (review and review.tip):
                def verify_control():
                    require(unobstructed(self.hwnd,frame.rect,point,review=review)==control
                            and validate()==first_hit,'播放组件或鼠标落点已改变，取消点击')
                verify_control()
                patch=hover.sample(hovered,box)
                original,current=hover.sample(frame,box),hover.sample(before,box)
                if ratio is not None:
                    icon=hover.highlight(original,current,patch)
                    delta=f'变化 {ratio:.2%}'
                else:
                    # An already highlighted button must still be the same glyph.
                    hover.stable(original,current)
                    hover.stable(current,patch)
                    icon=hover.glyph(patch)[0]
                    delta='图标保持不变'
                self.delay(.31)
                latest=self.capture(review=review)
                frame.check_geometry(latest,time.monotonic())
                hover.stable(patch,hover.sample(latest,box))
                verify_control()
                report=f'悬停复核通过 · {icon} · {delta} · 两帧稳定'
                if review and review.tip:
                    handle,w,h,dx,dy=review.tip
                    report+=f' · 旁侧提示框匹配 0x{handle:X} · {w}×{h} · 相对落点 ({dx},{dy})'
            final_hit=validate()
            if report or player:
                require(final_hit==first_hit,'点击前目标窗口发生变化，取消点击')
            if manual:
                # The worker guards the readback. The UI poller must not mistake
                # our SendInput or the resulting focus handoff for user input.
                self.active=False
                self.manual_sent=True
            click()
            if manual:
                if review and final_hit==control:
                    self.readback_layer=control
            return report
        elif op=='type':
            keys(term)
        else:
            keys()
