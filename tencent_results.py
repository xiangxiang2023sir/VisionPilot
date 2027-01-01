"""Conservative local evidence for Tencent Video's desktop search results."""
from dataclasses import dataclass
import re

from core import Halt, require


@dataclass(frozen=True)
class Label:
    text: str
    box: tuple


def labels(lines):
    for words in lines:
        group=[]
        for word,box in sorted(words,key=lambda item:item[1][0]):
            if group and box[0]-group[-1][1][2]>max(12,box[3]-box[1]):
                yield label(group)
                group=[]
            group.append((word,box))
        if group:
            yield label(group)


def label(group):
    boxes=[box for _,box in group]
    return Label(''.join(''.join(word.split()) for word,_ in group),
                 (min(b[0] for b in boxes),min(b[1] for b in boxes),
                  max(b[2] for b in boxes),max(b[3] for b in boxes)))


def full_title(title,season):
    require(type(title) is str and 1<=len(title)<=36 and title.isprintable()
            and title.strip()==title,'请输入准确片名')
    if season is None:
        return title
    require(type(season) is int and 1<=season<=10,'季数需为 1 到 10')
    return f'{title}第{"一二三四五六七八九十"[season-1]}季'


def _card(frame,item):
    # In the compact dark results layout a strip between the outer card edge
    # and the poster stays uniform. Card gaps are darker than that strip.
    width,height=frame.rect[2:]
    left,top,right,bottom=item.box
    if not (.30*width<=left<=.57*width and .21*height<=top<.94*height):
        return None
    stripe=int(.170*width)
    mid=(top+bottom)//2
    def bright(row):
        offset=(row*width+stripe)*3
        pixel=frame.rgb[offset:offset+3]
        return len(pixel)==3 and max(pixel)-min(pixel)<=5 and 27<=min(pixel)<=49
    if not bright(mid):
        return None
    start=end=mid
    while start>int(height*.19) and bright(start-1):
        start-=1
    while end<height-1 and bright(end+1):
        end+=1
    return (start,end) if height*.16<=end-start<=height*.48 else None


def find_result(frame,lines,title,season):
    """Return evidence for one exact, visibly actionable result."""
    expected=full_title(title,season)
    items=list(labels(lines))
    matches=[(item,_card(frame,item)) for item in items if item.text==expected]
    matches=[(item,band) for item,band in matches if band is not None]
    require(len(matches)==1,'未唯一识别指定片名及季数的结果卡片')
    item,band=matches[0]
    actions=[line for line in items if
             abs(line.box[0]-item.box[0])<=frame.rect[2]*.025
             and item.box[3]<line.box[1]<=line.box[3]<=band[1]
             and (line.text in ('立即播放','播放正片','预约','预约提醒') or line.text.startswith('立即预约'))]
    reserve=any(line.text.startswith(('立即预约','预约')) for line in actions)
    plays=[line for line in actions if line.text in ('立即播放','播放正片')]
    if reserve:
        return {'title':expected,'status':'RESERVATION','box_px':None}
    if len(plays)!=1:
        return {'title':expected,'status':'UNCONFIRMED','box_px':None}
    return {'title':expected,'status':'PLAYABLE','box_px':plays[0].box}


def player_readout(frame,lines,expected):
    """Check title and elapsed time once, with no input or visual service."""
    width,height=frame.rect[2:]
    items=list(labels(lines))
    title=re.compile(re.escape(expected)+r'(?:第[0-9一二三四五六七八九十]+集)?')
    require(any(title.fullmatch(item.text) and item.box[1]<height*.20 for item in items),
            '播放窗口未显示指定片名及季数')
    require(not any(re.search(r'广告|试看结束|开通会员|立即登录',item.text) for item in items),
            '播放器显示广告或访问限制')
    clocks=[]
    for item in items:
        if item.box[0]<width*.34 and item.box[1]>height*.73:
            match=re.fullmatch(r'(\d{1,2}):([0-5]\d)(?:[/／]\d{1,2}:[0-5]\d)?',item.text)
            if match:
                clocks.append(int(match[1])*60+int(match[2]))
    require(len(clocks)==1,'未唯一识别播放器的已播时间')
    return clocks[0]
