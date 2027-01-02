"""Manual point dictionary. No desktop imports, network, scripts or recorded input text."""
import json
import math
from pathlib import Path
import re
import tempfile
from copy import deepcopy
from core import Halt, require
import hotkeys
import lessons
import profiles
from dictionary import digest

MODES = {'click':'单击','double':'双击','right':'右击','hover':'悬停','wheel':'滚轮',
         'drag':'拖拽','slider':'滑块 · 点击定位','slide_drag':'滑块 · 拖动滑钮',
         'text':'输入文字','key':'快捷键'}
SLIDERS = ('slider','slide_drag')
ANCHORS = {'auto':'自动','lt':'左上','rt':'右上','lb':'左下','rb':'右下','ratio':'按比例'}
VERSION='manual-1'
LIMIT=1024*1024


def address(r):
    return 'point/'+digest([r['app'],r['name']])


def axes(x,y,w,h,style):
    if style=='auto':
        return ('l' if x<w/3 else 'r' if x>w*2/3 else 'p')+('t' if y<h/3 else 'b' if y>h*2/3 else 'p')
    return 'pp' if style=='ratio' else style


def positions(r,size):
    width,height=size
    w,h=r['size']
    result=[]
    for i,p in enumerate(r['points']):
        x,y=p['xy']
        if i and r['local']:
            ox,oy=r['points'][0]['xy']
            xx,yy=result[0][0]+x-ox,result[0][1]+y-oy
        else:
            a,b=axes(x,y,w,h,r['anchor'])
            xx=x if a=='l' else width-w+x if a=='r' else round(x*(width-1)/(w-1))
            yy=y if b=='t' else height-h+y if b=='b' else round(y*(height-1)/(h-1))
        require(0<=xx<width and 0<=yy<height,'目标越界，请恢复窗口尺寸或重新示教')
        result.append((xx,yy))
    pts=result[int(r['local']):]
    if r['mode'] in SLIDERS:
        original=r['points'][int(r['local']):]
        (a,b),(c,d)=[p['xy'] for p in original[:2]]
        (x,y),(u,v)=pts[:2]
        require(math.dist((x,y),(u,v))>=16 and (u-x)*(c-a)+(v-y)*(d-b)>0,'滑轨过短或方向已改变')
    return result


def parameter(mode,text):
    if mode in SLIDERS:
        require(type(text) is str,'请输入 0 至 100 的百分比')
        token=text.strip().removeprefix('百分之').removesuffix('%').removesuffix('％')
        require(re.fullmatch(r'[0-9]{1,3}(?:[.][0-9]{1,2})?',token) and 0<=float(token)<=100,
                '请输入 0 到 100 的百分比，例如 60%')
        return float(token)/100
    if mode=='text':
        require(type(text) is str and text.strip() and text.isprintable() and len(text)<=80,
                '请输入 1 到 80 个可显示字符')
        return text
    return None


def destination(r,pts,value):
    start=int(r['local'])
    if r['mode'] in SLIDERS:
        return tuple(round(a+(b-a)*value) for a,b in zip(pts[start],pts[start+1]))
    return pts[-1]


def make_signature(frame,xy):
    # 20 x 12 block averages of a 40 x 24 crop. A small visual reference, not a full screenshot.
    w,h=frame.rect[2:]
    x,y=xy
    require(0<=x<w and 0<=y<h,'示教点不在客户区')
    x0,y0=max(0,min(w-40,x-20)),max(0,min(h-24,y-12))
    data=frame.rgb
    out=bytearray()
    for j in range(y0,y0+24,2):
        for i in range(x0,x0+40,2):
            k=(j*w+i)*3
            out.append((sum(data[k:k+6])+sum(data[k+w*3:k+w*3+6]))//12)
    return out.hex()


def contrast(sig):
    pixels=bytes.fromhex(sig)
    return max(pixels)-min(pixels)


def distance(a,b):
    a,b=bytes.fromhex(a),bytes.fromhex(b)
    # Compare texture after removing uniform brightness changes from hover.
    ma,mb=sum(a)/len(a),sum(b)/len(b)
    norm=sum(abs(v-ma) for v in a)
    return sum(abs((v-ma)-(u-mb)) for v,u in zip(a,b))/max(240,norm)


def match(sig,f,pt):
    now=make_signature(f,pt)
    if contrast(sig)<28:
        return max(abs(a-b) for a,b in zip(bytes.fromhex(sig),bytes.fromhex(now)))<=12
    return contrast(now)>=24 and distance(sig,now)<=.52


def valid_name(name):
    return type(name) is str and name==name.strip() and 0<len(name)<=32 and name.isprintable() and not re.search(r'[\\/:*?"<>|]',name)


def validate(r):
    require(type(r) is dict and set(r)==set('app cls role page name size dpi points mode anchor local option'.split()),'词条字段不符')
    require(type(r['app']) is str and re.fullmatch(r'[\w .()+-]{1,100}\.exe',r['app']) and
            r['app']==r['app'].casefold() and type(r['cls']) is str and 0<len(r['cls'])<=180 and
            r['cls'].isprintable() and r['role'] in ('main','player','owned','window'),'窗口身份无效')
    require(valid_name(r['page']) and valid_name(r['name']),'请填写简短页面与指令名，不含特殊字符')
    require(type(r['size']) is list and len(r['size'])==2 and all(type(v) is int and 60<=v<=32000 for v in r['size'])
            and type(r['dpi']) is int and 48<=r['dpi']<=960,'尺寸或缩放无效')
    mode=r['mode']
    require(type(mode) is str and mode in MODES and type(r['anchor']) is str and r['anchor'] in ANCHORS
            and type(r['local']) is bool,'未知动作或锚点')
    num={'drag':2,'slider':2,'slide_drag':3}.get(mode,1)+int(r['local'])
    require(type(r['points']) is list and len(r['points'])==num,'示教点数量不符')
    for p in r['points']:
        require(type(p) is dict and set(p)=={'xy','sig'} and type(p['xy']) is list and len(p['xy'])==2
                and all(type(v) is int and 0<=v<s for v,s in zip(p['xy'],r['size']))
                and type(p['sig']) is str and re.fullmatch('[a-f0-9]{480}',p['sig']),'坐标或图像特征无效')
    positions(r,r['size'])
    if mode=='slide_drag':
        (x,y),(a,b),(u,v)=[p['xy'] for p in r['points'][-3:]]
        length=math.dist((x,y),(a,b))
        require(abs((u-x)*(b-y)-(v-y)*(a-x))/length<=5 and
                0<=(u-x)*(a-x)+(v-y)*(b-y)<=length**2+1,
                '请沿同一滑轨记录两个端点及当前滑钮')

    opt=r['option']
    if mode=='key':
        require(type(opt) is str and hotkeys.from_accelerator(opt),'快捷键无效，请使用 CTRL+F 这样的格式')
    elif mode=='wheel':
        require(type(opt) is int and 1<=abs(opt)<=20,'请填写滚轮格数，正数向上，负数向下，最多 20 格')
    else:
        require(opt is None,'多余动作参数')
    return r


def describe(r):
    pts=' → '.join('(%d, %d)'%tuple(p['xy']) for p in r['points'])
    return f"{r['page']} · {MODES[r['mode']]} {r['option'] or ''} · {ANCHORS[r['anchor']]}"+('＋局部锚点' if r['local'] else '')+' '+pts


def decode(data):
    require(0<len(data)<=LIMIT,'词典过大或为空')
    obj=json.loads(data.decode('utf-8-sig'),object_pairs_hook=profiles.unique)
    require(type(obj) is dict and set(obj)=={'format','items'} and obj['format']==VERSION
            and type(obj['items']) is list and len(obj['items'])<=256,'非人工示教词典或数量超限')
    rows={}
    for r in obj['items']:
        k=address(validate(r))
        require(k not in rows,'词典中有重复指令')
        rows[k]=r
    return rows


def encode(rows):
    data=json.dumps(dict(format=VERSION,items=list(rows)),ensure_ascii=False,indent=2).encode()
    decode(data)
    return data


class Library:
    def __init__(self,path=None):
        self.path=path or lessons.root().parent/'Points'/'manual.json'
        require(not self.path.is_symlink(),'不能使用链接作为示教词典')
        if self.path.exists():
            require(self.path.stat().st_size<=LIMIT,'词典过大')
        self.original=self.path.read_bytes() if self.path.exists() else None
        self.rows=decode(self.original) if self.original is not None else {}

    def save(self,items,remove=None):
        rows=deepcopy(self.rows)
        if remove:
            require(remove in rows,'原词条已变更')
            del rows[remove]
        for r in items:
            key=address(validate(r))
            require(key not in rows,'已有同名指令，请改名或编辑原词条')
            rows[key]=deepcopy(r)
        data=encode(rows.values())
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.path.parent,delete=False) as f:
            tmp=Path(f.name)
            f.write(data)
        try:
            require(not self.path.is_symlink() and (self.path.read_bytes() if self.path.exists() else None)==self.original,
                    '另一窗口已更新词典，请刷新')
            tmp.replace(self.path)
            self.original,self.rows=data,rows
        finally:
            tmp.unlink(missing_ok=True)
