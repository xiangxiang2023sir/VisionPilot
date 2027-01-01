"""Private, guarded self-test state machine. No global desktop or GUI imports."""
from core import require


def entry_area(entry, rect):
    # Tk may initially report a 1x1 placeholder at the client origin.
    if not entry.winfo_ismapped() or not entry.winfo_viewable():
        return None
    w,h=entry.winfo_width(),entry.winfo_height()
    if w<=1 or h<=1:
        return None
    left,top,width,height=rect
    x,y=entry.winfo_rootx()-left,entry.winfo_rooty()-top
    if x<0 or y<0 or x+w>width or y+h>height:
        return None
    return x,y,x+w,y+h


class TrialSteps:
    '''Run one GUI-thread observation or action per timer tick.'''
    def __init__(self, entry, observed, log):
        self.entry=entry
        self.observed=observed
        self.log=log
        self.geometry=None
        self.stage='布局'
        self.ready_at=0

    def stable(self,rect):
        area=entry_area(self.entry,rect)
        previous=self.geometry
        self.geometry=(rect,area) if area else None
        return self.geometry is not None and previous==self.geometry

    def tick(self,desk,now,deadline):
        desk.guard()
        if now<self.ready_at:
            return None
        rect,area=self.geometry
        require(entry_area(self.entry,rect)==area,'输入框位置已变化，停止自测')
        if self.stage=='回车确认':
            if self.observed['result'] is None:
                return None
            require(self.observed['result']=='三体','回车收到的文字与预期不符')
            return desk.capture()
        if self.stage=='点击':
            action='focus'
        else:
            if not self.observed['focus'] or self.entry.focus_get()!=self.entry:
                return None
            value=self.entry.get()
            if self.stage=='焦点确认':
                require(not value,'输入框不为空，停止自测')
                action='type'
            else:
                if value!='三体':
                    return None
                action='enter'
        snap=desk.capture()
        require(snap.rect==rect,'练习窗口移动，请重新自测')
        if action!='focus':
            require(self.entry.focus_get()==self.entry,'输入框焦点丢失，取消发送')
        desk.perform(snap,action,area,'三体',deadline)
        self.log(f'本地测试 · 已发出 {action} · 目标 {snap.pos(area)}')
        self.stage={'focus':'焦点确认','type':'文字确认','enter':'回车确认'}[action]
        self.ready_at=now+.25
        return None
