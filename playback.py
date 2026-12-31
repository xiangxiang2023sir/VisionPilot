"""Local Tencent playback pilot. One learned landmark, no saved screenshots."""
import json
import os
from pathlib import Path
import time

from core import Halt, require
import hover

PLAY='播放'
PAUSE='暂停'


def profile_path():
    base=os.environ.get('LOCALAPPDATA')
    require(base,'找不到本机应用数据目录')
    return Path(base)/'VisionPilot'/'player-v1.json'


def save(anchor):
    path=profile_path()
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(anchor),encoding='utf8')
    tmp.replace(path)


def load():
    path=profile_path()
    require(path.is_file(),'请先选中播放或暂停图标并记住播放键')
    try:
        require(path.stat().st_size<=128,'播放键记忆无效，请重新学习')
        return json.loads(path.read_text(encoding='utf8'))
    except (ValueError,OSError):
        raise Halt('播放键记忆读取失败，请重新学习') from None


def point(x,y):
    return (x,y,x+1,y+1)


def landmark(frame,box):
    """Record the glyph centre relative to the bottom left of the client."""
    ox,oy,w,h=frame.rect
    sx,sy=frame.pos(box)
    x,y=sx-ox,sy-oy
    icon,mask=hover.glyph(hover.sample(frame,point(x,y)))
    xs=[i%hover.WIDTH for i in mask]
    x+=(min(xs)+max(xs)+1)//2-hover.WIDTH//2
    y+=(min(mask)//hover.WIDTH+max(mask)//hover.WIDTH+1)//2-hover.HEIGHT//2
    require(30<=x<w/4 and 18<=h-y<h/4,'未在播放器左下角找到播放键')
    return [x,h-y],icon


def locate(frame,anchor):
    """Small local search. Never return the saved point without image evidence."""
    w,h=frame.rect[2:]
    require(type(anchor) is list and len(anchor)==2 and all(type(n) is int for n in anchor)
            and 30<=anchor[0]<w/4 and 18<=anchor[1]<h/4,'窗口或记忆不匹配，请重新学习')
    matches=set()
    # A 6-pixel grid covers the glyph classifier's centre tolerance.
    for dx in (0,-6,6,-12,12):
        for dy in (0,-6,6,-12,12):
            try:
                (x,bottom),icon=landmark(frame,point(anchor[0]+dx,h-anchor[1]+dy))
                box=point(x,h-bottom)
                (cx,cb),confirmed=landmark(frame,box)
                if confirmed==icon:
                    matches.add((point(cx,h-cb),icon))
            except Halt:
                continue
    require(len(matches)==1,'未唯一定位播放键，请显示控制栏或重新学习')
    return matches.pop()


def suggestion(frame,reply):
    require(type(reply) is dict and reply.get('frame_id')==frame.fid,'识别结果与截图不匹配')
    box=reply.get('box_px')
    frame.pos(box)
    require(12<=box[2]-box[0]<=80 and 12<=box[3]-box[1]<=80,'模型未给出可信的按钮范围')
    anchor,icon=landmark(frame,box)
    require(reply.get('icon')==icon,'模型与本地图标识别不一致')
    return locate(frame,anchor)


def runs(values):
    groups=[]
    for i in sorted(set(values)):
        if not groups or i>groups[-1][-1]+1:
            groups.append([])
        groups[-1].append(i)
    return groups


def digit(mask,cols):
    """Read seven stroke regions of a bright, small MM:SS display."""
    rows=[y for x,y in mask if x in cols]
    left,top=cols[0],min(rows)
    w,h=len(cols),max(rows)-top+1
    require(7<=w<=15 and 16<=h<=22,'进度数字尺寸无法确认')
    def stroke(a,b):
        x,y=left+int(a*w),top+int(b*h)
        return sum((xx,yy) in mask for xx in range(x-1,x+2) for yy in range(y-1,y+2))
    if w<=8 and stroke(.84,.71)>=6 and stroke(.16,.71)<=1:
        return 1
    # Top, upper left/right, middle, lower left/right and bottom.
    probes=((.5,.11),(.16,.29),(.84,.29),(.5,.50),(.16,.71),(.84,.71),(.5,.89))
    scores=[stroke(a,b) for a,b in probes]
    if scores[0]>=6 and scores[1]<=2 and scores[5]<=2 and scores[6]<=3 and scores[2]>=3:
        return 7
    code=''.join('1' if v>=5 else '0' for v in scores)
    digits={'1110111':0,'1011101':2,'1011001':2,'1010101':2,'1011011':3,'0111010':4,'1000110':4,
            '1101011':5,'1101111':6,'1111111':8,'1111011':9}
    require(code in digits,'无法辨认进度数字')
    return digits[code]


def clock(frame,box):
    """Read the elapsed time only, with the icon centre as the reference."""
    x,y=box[:2]
    w,h=frame.rect[2:]
    require(39<=x<=w-31 and 114<=y<h,'进度区域不完整')
    mask=set()
    for row in range(y-114,y-85):
        for col in range(x-39,x+31):
            i=(row*w+col)*3
            if min(frame.rgb[i:i+3])>=160:
                mask.add((col,row))
    parts=runs(a for a,b in mask)
    require(len(parts)==5 and 2<=len(parts[2])<=6 and abs(parts[2][0]-x)<=7,
            '无法确认分秒时间显示')
    dots=runs(b for a,b in mask if a in parts[2])
    require(len(dots)==2 and all(2<=len(d)<=6 for d in dots),'进度分隔符不清晰')
    a,b,c,d=[digit(mask,parts[i]) for i in (0,1,3,4)]
    require(c<6,'进度秒数无效')
    return (a*10+b)*60+c*10+d


def observe(frame,anchor,log):
    box,icon=locate(frame,anchor)
    seconds=clock(frame,box)
    log(f'{frame.fid} · {icon} · 进度 {seconds//60:02}:{seconds%60:02}')
    return box,icon,seconds


def consistent(first,second,goal):
    if first[:2]!=second[:2]:
        return False
    change=second[2]-first[2]
    return ((goal==PLAY and second[1]=='Ⅱ' and 0<change<=8) or
            (goal==PAUSE and second[1]=='▶' and change==0))


def run(desk,goal,anchor,log):
    """Check intent before a single guarded click. All subsequent steps are reads."""
    require(goal in (PLAY,PAUSE),'播放目标无效')
    desk.check_player()
    frame=desk.capture()
    first=observe(frame,anchor,log)
    desk.delay(2.05)
    current=desk.capture()
    frame.check_geometry(current,time.monotonic())
    second=observe(current,anchor,log)
    if consistent(first,second,goal):
        return current,{},f'已处于{goal}状态 · 未点击'
    other=PAUSE if goal==PLAY else PLAY
    require(consistent(first,second,other),'图标和进度未确认当前状态，未点击')
    report=desk.perform(current,'player_click',second[0],'',time.monotonic()+5)
    log((report or '播放键已核实')+' · 已点击一次，只读复查中')
    desk.delay(.55)
    preview=desk.capture()
    current.check_geometry(preview,time.monotonic())
    # The first readback can contain the old icon even when the command succeeded.
    try:
        observe(preview,anchor,log)
    except Halt:
        log('首帧无法判读，等待复读')
    previous=None
    for delay in (.95,2.1,2.1):
        desk.delay(delay)
        latest=desk.capture()
        current.check_geometry(latest,time.monotonic())
        try:
            reading=observe(latest,anchor,log)
        except Halt as exc:
            log('复读不清晰 · '+str(exc))
            previous=None
            continue
        if previous and consistent(previous,reading,goal):
            return latest,{},f'两次复读确认{goal} · 已点击一次'
        previous=reading
    raise Halt('进度与目标未取得一致证据')
