"""Narrow play/pause hover exception. All analysis stays local, using only RGB."""
from core import require

WIDTH, HEIGHT = 60, 36


def sample(frame, box):
    """Use the same 60 x 36 footprint as a single-pixel manual selection."""
    x,y,w,h=frame.rect
    sx,sy=frame.pos(box)
    x0,y0=sx-x-WIDTH//2,sy-y-HEIGHT//2
    require(box[2]-box[0]==box[3]-box[1]==1 and
            0<=x0<=w-WIDTH and 0<=y0<=h-HEIGHT, '无法完整核对按钮区域')
    start=3*(y0*w+x0)
    return b''.join(frame.rgb[i:i+WIDTH*3]
                    for i in range(start,start+HEIGHT*w*3,w*3))


def glyph(patch):
    """Classify centered, neutral play triangles and paired pause bars by scanlines."""
    require(len(patch)==3*WIDTH*HEIGHT,'按钮图像无效')
    mask=set()
    for i,(r,g,b) in enumerate(zip(patch[::3],patch[1::3],patch[2::3])):
        if min(r,g,b)>=128 and max(r,g,b)-min(r,g,b)<=22:
            mask.add(i)
    error='不能确认播放或暂停图标，取消点击'
    require(mask,error)
    xs=[i%WIDTH for i in mask]
    left,right=min(xs),max(xs)
    top,bottom=min(mask)//WIDTH,max(mask)//WIDTH
    w,h=right-left+1,bottom-top+1
    require(14<=w<=36 and 16<=h<=36 and .68<=w/h<=1.12 and
            abs(left+right+1-WIDTH)<=10 and abs(top+bottom+1-HEIGHT)<=10,error)
    # Fit the central 80% of the glyph. Rounded end caps are checked by mask overlap.
    body=range(top+h//10,bottom+1-h//10)
    triangle=bars=True
    for y in body:
        row=[x-left for x in range(left,right+1) if y*WIDTH+x in mask]
        require(row,error)
        gaps=[(a,b) for a,b in zip(row,row[1:]) if b>a+1]
        u=(y-top+.5)/h
        expected=min(1, .16+1.95*min(u,1-u))
        triangle &= (not gaps and row[0]<=1 and abs(len(row)/w-expected)<.14)
        bars &= (len(gaps)==1 and row[0]<=1 and row[-1]>=w-2 and
                 .18<=(gaps[0][0]+1)/w<=.38 and .18<=(w-gaps[0][1])/w<=.38)
    require(triangle or bars,error)
    return ('▶' if triangle else 'Ⅱ'),mask


def matching(a,b):
    require(a[0]==b[0] and len(a[1]&b[1])>=.94*len(a[1]|b[1]),
            '按钮图标或位置改变，取消点击')


def highlight(original,before,hover):
    """Only allow brightening of the same glyph, with unchanged surroundings."""
    initial=glyph(original)
    old=glyph(before)
    new=glyph(hover)
    matching(initial,old)
    matching(old,new)
    matching(initial,new)
    shared=old[1]&new[1]
    outline=old[1]|new[1]
    bright=0
    for i in range(WIDTH*HEIGHT):
        j=3*i
        diff=[hover[k]-before[k] for k in range(j,j+3)]
        if i in shared:
            require(min(diff)>=-3 and max(diff)<=75 and max(diff)-min(diff)<=20,
                    '图标颜色变化异常，取消点击')
            if min(diff)>30 and min(hover[j:j+3])>=235:
                bright+=1
        elif i not in outline:
            # Allow antialiasing immediately next to the glyph, never a new panel.
            if max(map(abs,diff))>8:
                require(min(diff)>=-3 and max(diff)<=36 and
                        any(i+d in shared for d in (-WIDTH,WIDTH,-1,1)),
                        '按钮周围画面已改变，取消点击')
    require(bright>=.70*len(shared),'未确认灰白悬停高亮，取消点击')
    return new[0]


def stable(hover,latest):
    matching(glyph(hover),glyph(latest))
    require(all(abs(a-b)<=4 for a,b in zip(hover,latest)),
            '悬停画面未稳定，取消点击')
