"""Portable, bounded search controller. No desktop or network imports."""
import binascii
import struct
import zlib
import time
from dataclasses import dataclass

class Halt(Exception):
    """Known stop condition, safe to display."""

class Occluded(Halt):
    """A specific window was found covering the checked region."""
    def __init__(self,hwnd,message):
        super().__init__(message)
        self.hwnd=hwnd

class PatchChanged(Halt):
    """Only a visual delta, never an expired frame or invalid geometry."""
    def __init__(self,ratio):
        self.ratio=ratio
        super().__init__(f'目标区域发生变化（{ratio:.2%}），已取消旧动作，请重新截图')

def require(ok, why):
    if not ok:
        raise Halt(why)

def png_chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', binascii.crc32(tag+data))

@dataclass(frozen=True)
class Frame:
    fid: str
    rect: tuple  # client origin (screen x,y), physical width, height
    rgb: bytes
    stamp: float

    def __post_init__(self):
        w,h = self.rect[2:]
        require(w>0 and h>0 and len(self.rgb)==3*w*h, '截图尺寸无效')

    def png(self):
        w,h = self.rect[2:]
        header = struct.pack('>IIBBBBB', w,h,8,2,0,0,0)
        scan = b''.join(b'\x00'+self.rgb[i:i+w*3] for i in range(0,len(self.rgb),w*3))
        return (b'\x89PNG\r\n\x1a\n'+png_chunk(b'IHDR',header)+
                png_chunk(b'IDAT',zlib.compress(scan,2))+png_chunk(b'IEND',b''))

    def pos(self, box):
        require(isinstance(box,(tuple,list)) and len(box)==4 and
                all(type(v) is int for v in box), '必须提供四个整数像素坐标')
        x,y,w,h=self.rect
        a,b,c,d=box
        require(0<=a<c<=w and 0<=b<d<=h, '位置超出目标窗口')
        return x+(a+c)//2,y+(b+d)//2

    def check_geometry(self, current, now, ttl=30):
        require(0<=now-self.stamp<=ttl, '截图已过期，请重新截图')
        require(current.rect==self.rect, '窗口位置或大小已变，请重新截图')

    def check_patch(self, current, box, now, ttl=30):
        self.check_geometry(current,now,ttl)
        x,y,w,h=self.rect
        px,py=self.pos(box)
        px-=x
        py-=y
        dx,dy=min(60,max(30,(box[2]-box[0])//2)),18
        left,right=max(0,px-dx),min(w,px+dx)
        count=changed=0
        for j in range(max(0,py-dy),min(h,py+dy)):
            start,end=3*(j*w+left),3*(j*w+right)
            p,q=self.rgb[start:end],current.rgb[start:end]
            count+=len(p)
            changed+=sum(abs(i-k)>30 for i,k in zip(p,q))
        if changed>count*.09:
            raise PatchChanged(changed/count)

def keyword(value):
    require(isinstance(value,str) and 1<=len(value.strip())<=60 and value.isprintable(),
            '搜索词应为 1 到 60 个可显示的字符')
    return value.strip()

def parse(proposal, frame):
    require(type(proposal) is dict and proposal.get('frame_id')==frame.fid,'模型返回的截图编号不匹配')
    op=proposal.get('action')
    require(op in ('focus','dismiss','type','enter','submit','wait','done','empty','stop'),
            '模型返回了未授权的操作')
    for name in ('evidence','expected'):
        t=proposal.get(name)
        require(type(t) is str and t.strip() and len(t)<=500,'模型缺少可见证据或预期结果')
    if op in ('focus','dismiss','submit','type','enter'):
        box=proposal.get('box_px')
        frame.pos(box)
        a,b,c,d=box
        w,h=frame.rect[2:]
        require((c-a)*(d-b)<w*h*.35,'目标框太大，无法确认精确位置')
    return op

class Search:
    def __init__(self, term, log, clock=time.monotonic):
        self.term=keyword(term)
        self.log=log
        self.clock=clock

    def run(self, desktop, model, preview=False):
        deadline=self.clock()+90
        def live():
            desktop.guard()
            require(self.clock()<deadline,'本次任务已超时')
        history=[]
        last=None
        field=None
        typed=submitted=False
        attempts={}
        waits=actions=0
        for _ in range(22):
            live()
            frame=desktop.capture()
            self.log(f'{frame.fid}  已截图，等待模型判断')
            start=self.clock()
            p=model(self.term,frame,last,history[-5:],min(28,deadline-start))
            live()
            op=parse(p,frame)
            self.log(f'{frame.fid}  {op} · {self.clock()-start:.1f}s · '+p['evidence'])
            if preview:
                return frame,p,'仅预览，没有发送鼠标或键盘动作'
            if op=='stop':
                raise Halt('模型无法继续 · '+p['evidence'])
            if op in ('done','empty'):
                require(submitted and p.get('query')==self.term and
                        p.get('page')==('results' if op=='done' else 'empty'),
                        '缺少搜索提交记录或结果页证据，无法确认完成')
                require(self.clock()-frame.stamp<30,'结果截图过期')
                return frame,p,('视觉判断 · 搜索完成' if op=='done' else '视觉判断 · 未找到结果')
            history.append(dict(frame=frame.fid,action=op,expected=p['expected'],evidence=p['evidence']))
            if op=='wait':
                waits+=1
                require(waits<=4,'等待多次仍无法确认状态')
                desktop.delay(1.0)
                continue
            require(not submitted, '已经提交过搜索，仅允许等待或核对结果')
            require(actions<12,'已达到动作上限')
            attempts[op]=attempts.get(op,0)+1
            require(attempts[op]<=3,'相同动作已尝试三次，停止纠错')
            box=tuple(p['box_px'])
            if op in ('focus','dismiss'):
                require(not typed,'已输入搜索词，无法安全重试焦点操作')
                require(p.get('page') in ('home','search','panel'),'页面状态不允许点击')
                if op=='dismiss':
                    require(p['page']=='panel' and field is not None,'无法确认可关闭的搜索辅助面板')
                field=box if op=='focus' else None
            elif op=='type':
                require(field and not typed and p.get('page')=='editing' and p.get('query')=='',
                        '未确认空白输入框获得焦点，停止输入')
                require(overlap(field,box),'输入框位置与上次点击不符')
                typed=True
            elif op in ('enter','submit'):
                require(field and p.get('page')=='editing' and p.get('query')==self.term,
                        '搜索框内容尚未确认，取消提交')
                if op=='enter':
                    require(overlap(field,box),'按回车前输入区域已变化')
                submitted=True
            waits=0
            live()
            desktop.perform(frame,op,box,self.term,deadline)
            actions+=1
            self.log(f'已发出 {op}，待确认 · '+p['expected'])
            last=frame
            desktop.delay(.75)
        raise Halt('任务轮次已达上限')

def overlap(a,b):
    return max(a[0],b[0])<min(a[2],b[2]) and max(a[1],b[1])<min(a[3],b[3])
