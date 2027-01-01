"""Read-only observation between a declared trigger and the next guarded action."""
from dataclasses import dataclass
import time

from core import Halt, Occluded
from engine import Blocked


def matches(page, cls, title):
    if cls not in page['classes']:
        return False
    titles = tuple(t.casefold() for t in page['titles'])
    return title.casefold() in titles if page.get('exact') else title.casefold().endswith(titles)


def reject(message):
    raise Blocked('E2004', message + '，停止并检查页面配置')


@dataclass(frozen=True)
class Window:
    hwnd: int
    owner: int
    cls: str
    title: str
    rect: tuple


class Route:
    """A single execution's stack. Never activate, dismiss, move or type here."""
    def __init__(self, win, desk):
        self.win = win
        self.pid = desk.proc
        self.parents = []
        self.current = self.window(desk.hwnd)
        self.expected = None
        self.visible = self.handles()

    def handles(self):
        return self.win.process_windows(self.pid)

    def window(self, hwnd):
        w = self.win
        if not (w.pid(hwnd)==self.pid and w.visible(hwnd) and not w.minimized(hwnd)
                and not w.cloaked(hwnd)):
            reject('目标窗口已退出、隐藏或被替换')
        return Window(hwnd, w.get_window(hwnd,w.GW_OWNER) or 0,
                      w.window_class(hwnd), w.window_title(hwnd), w.box_of(hwnd))

    def clear(self, window):
        try:
            self.win.unobstructed(window.hwnd, window.rect)
        except Halt as exc:
            raise Blocked('E1003', str(exc)) from exc

    def check_bound(self, hwnd):
        # Also catch non-activating, non-overlapping dialogs inside this process.
        added = self.handles() - self.visible
        if added:
            reject(f'未声明的新窗口 HWND 0x{min(added):X}')
        if self.window(hwnd) != self.current:
            reject('已绑定的窗口身份、标题、所有者或位置变化')
        for parent in self.parents:
            if self.window(parent.hwnd) != parent:
                reject('原窗口发生变化')

    def arm(self, port, via, dest):
        d = port.desk
        self.check_bound(d.hwnd)
        source = self.window(d.hwnd)
        if via == 'same' and matches(dest,source.cls,source.title):
            if port.marker(d.hwnd,dest,d.guard,port.limit):
                reject('切换前已匹配目标页，无法区分页面')
        if via == 'return' and not self.parents:
            reject('缺少原窗口')
        self.expected = (via, dest, source)
        d.guard()

    def transition(self, port, via, dest, limit):
        if not self.expected or self.expected[:2] != (via,dest):
            reject('未登记切换')
        _, _, source = self.expected
        self.expected = None
        w, d = self.win, port.desk
        deadline = min(limit,time.monotonic()+4)
        previous = candidate = None
        stable_since = 0

        def awake():
            d.check_intervention()
            if time.monotonic() >= deadline:
                raise Blocked('E3003','等待目标页面稳定超时 · '+dest['name'])

        def sample():
            nonlocal candidate
            awake()
            front = w.foreground()
            if front and w.pid(front) != self.pid:
                raise Blocked('E1004', f'其他进程取得前台 HWND 0x{front:X} · PID {w.pid(front)}')
            visible = self.handles()
            added = visible - self.visible
            if via in ('owned','new'):
                if self.window(source.hwnd) != source:
                    reject('打开新窗口时原窗口发生变化')
                if len(added)>1:
                    reject('同时出现多个新窗口')
                if not added:
                    if candidate or front not in (0,None,source.hwnd):
                        reject('新窗口消失或切换到已有窗口')
                    try:
                        self.clear(source)
                    except Blocked as exc:
                        blocker=exc.__cause__
                        if not isinstance(blocker,Occluded):
                            raise
                        hwnd=blocker.hwnd
                        owner=source.hwnd if via=='owned' else 0
                        # The declared destination may appear between window
                        # enumeration and the source's occlusion check.
                        if (self.handles()-self.visible!={hwnd} or w.pid(hwnd)!=self.pid
                                or (w.get_window(hwnd,w.GW_OWNER) or 0)!=owner
                                or not matches(dest,w.window_class(hwnd),w.window_title(hwnd))):
                            raise
                    return None
                hwnd = next(iter(added))
                if candidate and hwnd != candidate:
                    reject('候选窗口已被替换')
                candidate = hwnd
                if front and front not in (source.hwnd,hwnd):
                    reject('其他窗口取得前台')
                owner = w.get_window(hwnd,w.GW_OWNER) or 0
                if owner != (source.hwnd if via=='owned' else 0):
                    reject(f'新窗口所有者不符 HWND 0x{hwnd:X}')
                if w.window_class(hwnd) not in dest['classes']:
                    reject(f'未知窗口类 HWND 0x{hwnd:X}')
                if front!=hwnd or not w.window_title(hwnd):
                    return None
            else:
                if added:
                    reject(f'意外弹窗 HWND 0x{min(added):X}')
                if via=='return':
                    saved = self.parents[-1]
                    hwnd = saved.hwnd
                    if self.window(hwnd)!=saved:
                        reject('原窗口身份或布局已变化')
                    if front and front not in (source.hwnd,hwnd):
                        reject('未返回原窗口')
                    if source.hwnd in visible or front!=hwnd:
                        return None
                else:
                    hwnd = source.hwnd
                    if front and front!=hwnd:
                        reject('同窗口换页时失去焦点')
                    if not front:
                        return None
            item = self.window(hwnd)
            if via=='same' and (item.rect!=source.rect or item.owner!=source.owner or item.cls!=source.cls):
                reject('同窗口换页时窗口身份或布局变化')
            self.clear(item)
            if not matches(dest,item.cls,item.title):
                if via=='same' and item.title==source.title:
                    return None
                reject(f'未登记的页面或弹窗 HWND 0x{hwnd:X} · 类名 {item.cls}')

            def pinned():
                awake()
                if w.foreground()!=hwnd or w.pid(hwnd)!=self.pid:
                    reject('识别页面时前台窗口已变化')

            if not port.marker(hwnd,dest,pinned,deadline):
                return None
            if via=='same' and matches(port.page,item.cls,item.title) and 'marker' in port.page:
                if port.marker(hwnd,port.page,pinned,deadline):
                    reject('原页面和目标页面特征同时存在')
            pinned()
            if self.window(hwnd)!=item or self.handles()!=visible:
                reject('核对过程中窗口再次变化')
            self.clear(item)
            return item,visible

        while True:
            result = sample()
            awake()
            now = time.monotonic()
            if previous is not None and previous!=result:
                reject('稳定复查期间目标发生变化')
            if result is not None:
                if previous is None:
                    previous,stable_since = result,now
                elif now-stable_since>=.10:
                    break
            d.cancel.wait(.04)

        item,self.visible = result
        if via in ('owned','new'):
            self.parents.append(source)
        elif via=='return':
            self.parents.pop()
        self.current = item
        # Preserve the original cancellation event and mouse position. Do not
        # call Desktop.start/arm on the new HWND or take focus from the user.
        desk = w.Desktop((item.hwnd,self.pid,item.title),d.cancel)
        desk.pointer = d.pointer
        desk.guard()
        port.desk = desk
        port.rect,port.editor,port.frame = item.rect,None,None
        return f"HWND 0x{source.hwnd:X} → 0x{item.hwnd:X} · PID {self.pid}"
