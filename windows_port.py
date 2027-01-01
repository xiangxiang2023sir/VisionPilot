"""Guarded Windows backend. Configurations never supply scripts or program paths."""
import ctypes as C
from ctypes import wintypes as W
import os
from pathlib import Path
import queue
import re
import subprocess
import threading
import time

from core import Halt
from engine import Blocked,Unavailable
import hotkeys
import navigation
from profiles import KEYS


def integer_readout(label):
    """Extract the same unsigned decimal display value for learning and replay."""
    match=re.fullmatch(r'[^0-9+−-]*([0-9]+)',label.strip())
    return match[1] if match else None


# Fixed read-only UI Automation helper, on Windows PowerShell 5.1. Pipe input
# contains only the bound numeric window handle and literal AutomationId.
PROBE = r"""
$ErrorActionPreference = 'Stop'
# UIA bounds and desktop.box_of must both use physical screen pixels.
# Set awareness on the PowerShell thread that performs all UIA queries.
Add-Type -Namespace VisionPilot -Name NativeDpi -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("user32.dll")]
public static extern System.IntPtr SetThreadDpiAwarenessContext(System.IntPtr context);
'@
if ([VisionPilot.NativeDpi]::SetThreadDpiAwarenessContext([IntPtr]::new(-4)) -eq [IntPtr]::Zero) {
  throw 'Cannot read UI Automation bounds in physical screen coordinates'
}
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
while ($null -ne ($line = [Console]::ReadLine())) {
  try {
    $parts = $line.Split(' ')
    $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]([long]$parts[0]))
    if ($parts[1] -eq '@catalog') {
      $items = @()
      foreach ($kind in @([System.Windows.Automation.ControlType]::Button,[System.Windows.Automation.ControlType]::Text)) {
        $prop = [System.Windows.Automation.AutomationElement]::ControlTypeProperty
        $filter = [System.Windows.Automation.PropertyCondition]::new($prop,$kind)
        $matchesInWindow = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,$filter)
        foreach ($el in $matchesInWindow) {
          $c = $el.Current
          if ($c.IsPassword -or $c.IsOffscreen -or !$c.IsEnabled -or $c.AutomationId -notmatch '^[A-Za-z][A-Za-z0-9_-]{0,47}$') {continue}
          $r = $c.BoundingRectangle
          $items += @{id=$c.AutomationId;kind=$kind.ProgrammaticName;x=[int]$r.X;y=[int]$r.Y;w=[int]$r.Width;h=[int]$r.Height}
          if ($items.Count -ge 256) {break}
        }
      }
      [Console]::WriteLine((@{items=$items} | ConvertTo-Json -Depth 4 -Compress))
      continue
    }
    if ($parts[1] -eq '@focused-edit') {
      $focusHwnd = [IntPtr]([long]$parts[2])
      $el = [System.Windows.Automation.AutomationElement]::FromHandle($focusHwnd)
      $nativeEdit = ($null -ne $el -and
                    $el.Current.ControlType -eq [System.Windows.Automation.ControlType]::Edit -and
                    $el.Current.NativeWindowHandle -eq $focusHwnd.ToInt64())
      if (!$nativeEdit) { $el = [System.Windows.Automation.AutomationElement]::FocusedElement }
      $reportedKind = if ($null -ne $el) { $el.Current.ControlType.ProgrammaticName } else { 'none' }
      if (!$nativeEdit -and $reportedKind -ne 'ControlType.Edit') {
        # Some hosted accessibility trees report focus on a container from
        # FocusedElement while exposing the focused Edit under the bound root.
        $filter = [System.Windows.Automation.PropertyCondition]::new(
          [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
          [System.Windows.Automation.ControlType]::Edit)
        $edits = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,$filter)
        $focused = @()
        foreach ($edit in $edits) {
          if ($edit.Current.HasKeyboardFocus) { $focused += $edit }
          if ($focused.Count -gt 1) { break }
        }
        if ($focused.Count -ne 1) {
          [Console]::WriteLine((@{edit_error='not_edit'; reported_kind=$reportedKind;
              edit_count=$edits.Count; focused_edit_count=$focused.Count} | ConvertTo-Json -Compress))
          continue
        }
        $el = $focused[0]
      }
      $c = $el.Current
      if ($c.ControlType -ne [System.Windows.Automation.ControlType]::Edit -or
          !$c.IsEnabled -or $c.IsOffscreen -or $c.IsPassword) {
        [Console]::WriteLine((@{edit_error='not_edit'; reported_kind=$reportedKind;
            offscreen=$c.IsOffscreen; enabled=$c.IsEnabled; password=$c.IsPassword} | ConvertTo-Json -Compress))
        continue
      }
      if (!$nativeEdit -and !$c.HasKeyboardFocus) {
        [Console]::WriteLine('{"edit_error":"no_focus"}'); continue
      }
      $rootId = $root.GetRuntimeId() -join ','
      if (!$rootId) { [Console]::WriteLine('{"edit_error":"wrong_window"}'); continue }
      $walk = [System.Windows.Automation.TreeWalker]::RawViewWalker
      $ancestor = $el
      $belongs = $false
      for ($i=0; $i -lt 64 -and $null -ne $ancestor; $i++) {
        if (($ancestor.GetRuntimeId() -join ',') -eq $rootId) { $belongs = $true; break }
        $ancestor = $walk.GetParent($ancestor)
      }
      if (!$belongs) { [Console]::WriteLine('{"edit_error":"wrong_window"}'); continue }
      $value = $null
      if (!$el.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern,[ref]$value) -or
          $value.Current.IsReadOnly) { [Console]::WriteLine('{"edit_error":"no_value"}'); continue }
      if (!$nativeEdit -and !$el.Current.HasKeyboardFocus) {
        [Console]::WriteLine('{"edit_error":"no_focus"}'); continue
      }
      $r = $c.BoundingRectangle
      $item = @{id=$c.AutomationId; runtime=@($el.GetRuntimeId()); value=$value.Current.Value;
                x=[int]$r.X;y=[int]$r.Y;w=[int]$r.Width;h=[int]$r.Height}
      [Console]::WriteLine(($item | ConvertTo-Json -Depth 3 -Compress))
      continue
    }
    $prop = [System.Windows.Automation.AutomationElement]::AutomationIdProperty
    $filter = [System.Windows.Automation.PropertyCondition]::new($prop,[string]$parts[1])
    $all = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,$filter)
    if ($all.Count -eq 0) { [Console]::WriteLine('{"missing":true}'); continue }
    if ($all.Count -ne 1) { throw 'not unique' }
    $c = $all[0].Current
    if ($c.IsOffscreen -or !$c.IsEnabled -or $c.IsPassword) { throw 'not readable' }
    $r = $c.BoundingRectangle
    $item = @{kind=$c.ControlType.ProgrammaticName; x=[int]$r.X; y=[int]$r.Y;
              w=[int]$r.Width; h=[int]$r.Height; label=$c.Name}
    if ($item.kind -eq 'ControlType.Button') {
      try { $item.accelerator = $c.AcceleratorKey } catch {}
    }
    [Console]::WriteLine(($item | ConvertTo-Json -Compress))
  } catch { [Console]::WriteLine('{}') }
}
"""


class Probe:
    def __init__(self):
        exe=Path(os.environ['SystemRoot'])/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe'
        self.child=subprocess.Popen([str(exe),'-NoLogo','-NoProfile','-NonInteractive','-Command',PROBE],
                    creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        self.lines=queue.Queue()
        threading.Thread(target=self.consume,daemon=True).start()

    def consume(self):
        try:
            for line in self.child.stdout:
                self.lines.put(line)
        finally:
            self.lines.put(None)

    def query(self,hwnd,name,guard,limit):
        import json
        until=min(limit,time.monotonic()+6)
        self.child.stdin.write(f'{hwnd} {name}\n'.encode('ascii'))
        self.child.stdin.flush()
        while time.monotonic()<until:
            guard()
            try:
                line=self.lines.get(timeout=.04)
            except queue.Empty:
                continue
            if not line:raise Blocked('E2002','本机 UI Automation 读取器不可用')
            data=json.loads(line.decode('utf-8-sig'))
            if data=={'missing':True}:raise Unavailable('E2002',f'当前页面没有 {name}')
            if not data:raise Blocked('E2002',f'未唯一找到可用控件 {name}')
            return data
        raise Blocked('E3003','读取 Windows 控件超时')

    def close(self):
        if self.child.poll() is None:
            self.child.kill()
        self.child.wait(timeout=1)
        self.child.stdin.close()
        self.child.stdout.close()


class GuiInfo(C.Structure):
    _fields_=[('size',W.DWORD),('flags',W.DWORD)]+[
        (name,W.HWND) for name in ('active','focus','capture','menu','move','caret')]+[('rect',W.RECT)]


def focus_info(win,hwnd):
    info=GuiInfo()
    info.size=C.sizeof(info)
    get=win.bind(win.U,'GetGUIThreadInfo',W.BOOL,W.DWORD,C.POINTER(GuiInfo))
    if not get(0,C.byref(info)):raise Blocked('E2002','无法确认前台输入焦点')
    if not (info.active==hwnd and info.focus and
            win.ancestor(info.focus,win.GA_ROOT)==hwnd and not info.menu):
        raise Blocked('E1004','焦点不在当前窗口或有菜单打开')
    return info


def executable(win,pid):
    k=C.WinDLL('kernel32',use_last_error=True)
    handle=win.bind(k,'OpenProcess',win.P,W.DWORD,W.BOOL,W.DWORD)(0x1000,False,pid)
    if not handle:raise Blocked('E1002','无法读取进程身份')
    try:
        query=win.bind(k,'QueryFullProcessImageNameW',W.BOOL,win.P,W.DWORD,W.LPWSTR,C.POINTER(W.DWORD))
        path=C.create_unicode_buffer(32768)
        length=W.DWORD(len(path))
        if not query(handle,0,path,C.byref(length)):raise Blocked('E1002','无法确定程序路径')
        return os.path.basename(path.value)
    finally:
        win.bind(k,'CloseHandle',W.BOOL,win.P)(handle)


def anchor_point(locator,rect,dpi):
    _,_,w,h=rect
    if (w,h,dpi)!=(locator['width'],locator['height'],locator['dpi']):
        raise Blocked('E2003','客户区大小或 DPI 已变化，请重新确认坐标')
    x,y=locator['x'],locator['y']
    if locator['anchor'].endswith('right'):x=w-1-x
    if locator['anchor'].startswith('bottom'):y=h-1-y
    return x,y


def anchor_config(win,hwnd,frame,box):
    dpi=win.bind(win.U,'GetDpiForWindow',W.UINT,W.HWND)(hwnd)
    if not dpi or win.box_of(hwnd)!=frame.rect:
        raise Blocked('E2003','窗口已改变，请重新截图')
    x,y=frame.pos(box)
    left,top,width,height=frame.rect
    return dict(method='anchor',anchor='top_left',x=x-left,y=y-top,
                dpi=dpi,width=width,height=height)

def focused_edit(win,hwnd,probe,guard,limit):
    guard()
    focus=focus_info(win,hwnd).focus
    x,y,width,height=win.box_of(hwnd)
    cls=win.window_class(focus)
    native=cls.lower()=='edit' or cls.lower().startswith('windowsforms10.edit.')
    if native:
        style=win.bind(win.U,'GetWindowLongW',W.LONG,W.HWND,C.c_int)(focus,-16)
        if (focus==hwnd or win.pid(focus)!=win.pid(hwnd) or not win.visible(focus)
                or style & (0x0004|0x0020|0x0800|0x08000000)):
            raise Blocked('E2002','焦点不是可用的原生单行输入框')
        rect=W.RECT()
        if not win.window_rect(focus,C.byref(rect)):
            raise Blocked('E2002','无法定位原生输入框')
        msg=win.bind(win.U,'SendMessageTimeoutW',C.c_ssize_t,W.HWND,W.UINT,W.WPARAM,
                     win.P,W.UINT,W.UINT,C.POINTER(C.c_size_t))
        buf=C.create_unicode_buffer(164)
        chars=C.c_size_t()
        if (not msg(focus,0x000D,len(buf),C.byref(buf),2,500,C.byref(chars))
                or chars.value>=len(buf)-1):
            raise Blocked('E2002','无法完整读取原生输入框')
        item=dict(x=rect.left,y=rect.top,w=rect.right-rect.left,h=rect.bottom-rect.top,
                  runtime=[focus],value=buf.value,native_class=cls)
    else:
        item=probe.query(hwnd,f'@focused-edit {focus}',guard,limit)
    guard()
    if focus_info(win,hwnd).focus!=focus:
        raise Blocked('E1004','读取期间原输入框失去焦点')
    if 'edit_error' in item:
        messages={'no_focus':'未找到仍持有焦点的输入框',
                  'not_edit':'当前焦点不是可见的普通编辑控件',
                  'wrong_window':'焦点输入框不在目标窗口内',
                  'no_value':'焦点输入框未提供可写的 UIA ValuePattern'}
        reason=messages.get(item['edit_error'],'无法读取焦点输入框')
        if item.get('reported_kind'):
            reason+=f" · 系统焦点类型 {item['reported_kind']}"
        if 'edit_count' in item:
            reason+=f" · 编辑控件 {item['edit_count']} · 有焦点编辑控件 {item['focused_edit_count']}"
        if 'offscreen' in item:
            reason+=f" · 屏外 {item['offscreen']} · 启用 {item['enabled']} · 密码框 {item['password']}"
        raise Blocked('E2002',reason)
    if win.box_of(hwnd)!=(x,y,width,height):
        raise Blocked('E2003','读取期间窗口位置或大小变化')
    rect=[item['x']-x,item['y']-y,item['w'],item['h']]
    left,top,w,h=rect
    if not (w>=4 and h>=4 and 0<=left<=width-w and 0<=top<=height-h):
        raise Blocked('E2003','焦点输入框超出客户区')
    dpi=win.bind(win.U,'GetDpiForWindow',W.UINT,W.HWND)(hwnd)
    if not dpi or not item.get('runtime') or not isinstance(item.get('value'),str):
        raise Blocked('E2002','无法确认焦点输入框的身份或内容')
    locator=dict(method='focused_uia_edit',rect=rect,width=width,height=height,dpi=dpi)
    if item.get('id'):
        locator['id']=item['id']
    if native:
        locator['native_class']=cls
    return locator,tuple(item['runtime']),item['value']


class WindowsPort:
    def __init__(self,win,desk):
        self.win,self.desk=win,desk
        self.sent=False
        self.rect=None
        self.probe=None
        self.editor=None
        self.uia_editor=None
        self.frame=None
        self.route=None

    def close(self):
        if self.probe:
            try:self.probe.close()
            except (OSError,subprocess.TimeoutExpired):pass

    def stopped(self):
        return self.desk.cancel.is_set() or self.win.pressed(0x77)

    def wait(self,seconds):
        try:self.desk.delay(seconds)
        except Halt:
            self.check_unexpected()
            raise

    def check_unexpected(self):
        if self.stopped():return
        w,d=self.win,self.desk
        front=w.foreground()
        if front and front!=d.hwnd:
            if w.pid(front)==d.proc:
                navigation.reject(f'未登记的前台窗口 HWND 0x{front:X} · 类名 {w.window_class(front)}')
            raise Blocked('E1004',f'其他进程取得前台 HWND 0x{front:X} · PID {w.pid(front)}')

    def snapshot(self):
        self.frame=self.desk.capture()

    def check(self,app,page,limit):
        self.app,self.page,self.limit=app,page,limit
        self.guard()

    def preflight(self,plan):
        if plan.pages and not self.route:
            self.route=navigation.Route(self.win,self.desk)
            self.guard()
        # Preflight only this segment. Future controls may not exist yet.
        seen=set()
        for step in plan.steps:
            target=step.get('target')
            if not target or target in seen:continue
            seen.add(target)
            c=plan.controls[target]
            self.guard()
            if c['type']=='button':self.point(c)
            elif c['type']=='text':self.inspect(c)
            elif c['locator']['method']=='focused_uia_edit':self.read_uia_edit(c)
            else:self.edit_handle(c)

    def guard(self):
        d,w=self.desk,self.win
        if time.monotonic()>=self.limit:raise Blocked('E3003','执行超时')
        try:d.guard()
        except Halt as exc:
            self.check_unexpected()
            if w.foreground()!=d.hwnd:raise Blocked('E1004',str(exc)) from None
            raise
        if (not navigation.matches(self.page,w.window_class(d.hwnd),w.window_title(d.hwnd))
                or executable(w,d.proc).casefold() not in [s.casefold() for s in self.app['processes']]):
            raise Blocked('E2001','程序身份、窗口类名或标题不符合所选配置')
        if self.route:self.route.check_bound(d.hwnd)
        if not self.marker(d.hwnd,self.page,d.guard,self.limit):
            raise Blocked('E2001','当前页面特征不符')
        if 'marker' in self.page:
            if time.monotonic()>=self.limit:raise Blocked('E3003','页面核验超时')
            d.guard()
            if self.route:self.route.check_bound(d.hwnd)
            if not navigation.matches(self.page,w.window_class(d.hwnd),w.window_title(d.hwnd)):
                raise Blocked('E2001','核对特征期间页面变化')
        rect=w.box_of(d.hwnd)
        if self.rect and self.rect!=rect:raise Blocked('E2003','运行中窗口位置或尺寸变化')
        self.rect=rect
        try:w.unobstructed(d.hwnd,rect)
        except Halt as exc:raise Blocked('E1003',str(exc)) from None

    def marker(self,hwnd,page,guard,limit):
        mark=page.get('marker')
        if not mark:return True
        if not self.probe:self.probe=Probe()
        try:data=self.probe.query(hwnd,mark['id'],guard,limit)
        except Unavailable:return False
        guard()
        return (data['kind']=='ControlType.'+mark['kind'].title() and
                ('equals' not in mark or data['label']==mark['equals']))

    def expect(self,via,dest):
        # Arm before dispatch. Its normal final hit/focus checks are still last.
        self.route.arm(self,via,dest)

    def transition(self,via,dest,limit):
        result=self.route.transition(self,via,dest,limit)
        self.uia_editor=None
        return result

    def inspect(self,c):
        if not self.probe:self.probe=Probe()
        data=self.probe.query(self.desk.hwnd,c['locator']['id'],self.desk.guard,self.limit)
        self.guard()
        if data['kind']!='ControlType.'+c['type'].title():
            raise Blocked('E2002','控件类型不符')
        return data

    def focus_info(self):
        return focus_info(self.win,self.desk.hwnd)

    def edit_handle(self,c):
        w,d=self.win,self.desk
        info=self.focus_info()
        h=info.focus
        if not (h and info.active==d.hwnd and w.ancestor(h,w.GA_ROOT)==d.hwnd
                and w.pid(h)==d.proc and w.window_class(h) in c['locator']['classes']
                and w.visible(h) and (self.editor is None or self.editor==h)):
            raise Blocked('E2002','焦点不在原编辑区，请选择空白文档正文')
        style=w.bind(w.U,'GetWindowLongW',W.LONG,W.HWND,C.c_int)(h,-16)
        # Only multiline controls. Exclude password, read-only and single-line search fields.
        if not style & 0x0004 or style & (0x0020|0x0800):
            raise Blocked('E2002','请将焦点放在可编辑的多行正文')
        self.editor=h
        return h

    def key_focus(self,scope):
        w=self.win
        info=self.focus_info()
        h=info.focus
        cls=w.window_class(h).lower()
        if not cls:raise Blocked('E1004','无法读取焦点控件类型')
        editing=bool(info.caret or 'edit' in cls or 'textbox' in cls or 'combobox' in cls)
        if scope=='editor':
            if not editing:raise Unavailable('E2002','当前焦点不在正文')
            return self.edit_handle({'locator':{'classes':['Edit','RichEditD2DPT','RichEdit50W']}})
        if editing:raise Unavailable('E2002','当前焦点位于编辑区')
        return h

    def eligible(self,method,c):
        self.guard()
        if method['action']=='HOTKEY':
            self.key_focus(method['focus'])
        else:
            self.point(c)

    def all_selected(self,c):
        w=self.win
        h=self.edit_handle(c)
        # WM_GETTEXTLENGTH and EM_GETSEL return lengths and offsets only.
        msg=w.bind(w.U,'SendMessageTimeoutW',C.c_ssize_t,W.HWND,W.UINT,W.WPARAM,
                   w.P,W.UINT,W.UINT,C.POINTER(C.c_size_t))
        length,result=C.c_size_t(),C.c_size_t()
        start,end=W.DWORD(),W.DWORD()
        if (not msg(h,0x000E,0,None,2,500,C.byref(length)) or
                not msg(h,0x00B0,C.addressof(start),C.byref(end),2,500,C.byref(result))):
            raise Blocked('E2002','无法核对正文选区')
        self.guard()
        self.edit_handle(c)
        return length.value>0 and start.value==0 and end.value==length.value

    def read_uia_edit(self,c):
        if not self.probe:self.probe=Probe()
        focus=self.focus_info().focus
        def guard():
            self.guard()
            if self.focus_info().focus!=focus:
                raise Blocked('E1004','核对期间原输入框失去焦点')
        locator,runtime,value=focused_edit(self.win,self.desk.hwnd,self.probe,guard,self.limit)
        key=(focus,runtime)
        if locator!=c['locator'] or (self.uia_editor is not None and self.uia_editor!=key):
            raise Blocked('E2002','焦点已离开已登记的输入框')
        self.uia_editor=key
        return value

    def guard_uia_focus(self):
        if self.focus_info().focus!=self.uia_editor[0]:
            raise Blocked('E1004','发送前原输入框失去焦点')

    def read(self,c,limit):
        if c['type']=='input':
            if c['locator']['method']=='focused_uia_edit':return self.read_uia_edit(c)
            w=self.win
            hwnd=self.edit_handle(c)
            msg=w.bind(w.U,'SendMessageTimeoutW',C.c_ssize_t,W.HWND,W.UINT,W.WPARAM,
                       w.P,W.UINT,W.UINT,C.POINTER(C.c_size_t))
            buf=C.create_unicode_buffer(164)
            n=C.c_size_t()
            if not msg(hwnd,0x000D,len(buf),C.byref(buf),2,500,C.byref(n)):
                raise Blocked('E2002','无法读取编辑区')
            self.guard()
            self.edit_handle(c)
            return buf.value
        data=self.inspect(c)
        # Numeric display labels may include a localized prefix.
        if c['locator'].get('format')!='integer':return data['label']
        label=data['label']
        return integer_readout(label) or label.strip()

    def point(self,c):
        loc=c['locator']
        x,y,w,h=self.rect
        if loc['method']=='uia':
            item=self.inspect(c)
            a,b=item['x']-x,item['y']-y
            width,height=item['w'],item['h']
            if not (width>=4 and height>=4 and 0<=a<=w-width and 0<=b<=h-height):
                raise Blocked('E2003','控件超出客户区')
            return a+width//2,b+height//2
        dpi=self.win.bind(self.win.U,'GetDpiForWindow',W.UINT,W.HWND)(self.desk.hwnd)
        return anchor_point(loc,self.rect,dpi)

    def hit(self,px,py):
        w=self.win
        if w.ancestor(w.at(W.POINT(px,py)),w.GA_ROOT)!=self.desk.hwnd:
            raise Blocked('E1003','落点已被遮挡')

    def dispatch(self,s,c,limit):
        d,w=self.desk,self.win
        op=s['action']
        if op=='HOTKEY':
            hotkeys.validate(s['sequence'])
            original=None
            for i,chord in enumerate(s['sequence']):
                if i:self.wait(.14)
                self.guard()
                focused=self.key_focus(s['focus'])
                if original is not None and focused!=original:
                    raise Blocked('E1004','快捷键序列中焦点发生变化')
                original=focused
                if w.pressed(hotkeys.KEYS[chord[-1]]):
                    raise Blocked('E3001','目标按键尚未松开')
                d.guard()
                self.sent=True
                hotkeys.send(w,chord)
        elif op=='INPUT':
            if self.read(c,limit)!='':raise Blocked('E2003','文档非空，停止输入')
            self.guard()
            if c['locator']['method']=='focused_uia_edit':self.guard_uia_focus()
            else:self.edit_handle(c)
            self.sent=True
            w.keys(s['value'])
        elif op=='SUBMIT_TEXT':
            if self.read_uia_edit(c)!=s['equals']:
                raise Blocked('E2003','提交前输入框内容已变化')
            if w.pressed(KEYS['ENTER']):
                raise Blocked('E3001','回车键尚未松开')
            self.guard()
            self.guard_uia_focus()
            self.sent=True
            w.keys()
        elif op=='PRESS':
            vk=KEYS[s['key']]
            self.guard()
            self.sent=True
            w.push([w.INPUT(1,w.INPUTDATA(k=w.KEY(vk,0,flag,0,0))) for flag in (0,2)])
        elif op in ('CLICK','HOVER'):
            x,y=self.point(c)
            px,py=self.rect[0]+x,self.rect[1]+y
            box=(x,y,x+1,y+1)
            frame=d.capture() if c['locator']['method']=='anchor' else None
            self.guard()
            self.hit(px,py)
            d.pointer=None
            if not w.move(px,py):raise Blocked('E3001','移动指针失败')
            d.pointer=(px,py)
            self.wait(.09)
            if op=='HOVER':return
            if frame:
                frame.check_patch(d.capture(),box,time.monotonic())
            if self.point(c)!=(x,y):raise Blocked('E2003','悬停后目标移动')
            self.guard()
            self.hit(px,py)
            self.sent=True
            w.click()
        else:
            raise Blocked('E4002','无效输入动作')
