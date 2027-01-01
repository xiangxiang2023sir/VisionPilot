"""Native adapter. No Tk dependency. Workers publish events and never call UI code."""
import os
from pathlib import Path
import queue
import subprocess
import threading
import time

from core import Search, Halt, require
import engine
import lessons
from pilot import Pilot
import playback
from vision import Model
from trial_logic import TrialSteps
from windows_port import WindowsPort, Probe, executable, anchor_config


class WindowsPilot(Pilot):
    def __init__(self, win):
        super().__init__()
        self.win = win

    def _listing(self):
        return self.win.listing()

    def open_app(self, path, *, confirmed=False):
        self._idle()
        p = Path(path)
        require(confirmed is True and p.is_absolute() and p.suffix.lower()=='.exe' and p.is_file(),
                '请选择已安装且信任的应用程序')
        subprocess.Popen([str(p)], cwd=str(p.parent))

    def _describe(self, target):
        w = self.win
        hwnd, pid, _ = target
        require(w.pid(hwnd)==pid and w.visible(hwnd), '窗口已退出，请刷新')
        exe, cls, title = executable(w,pid), w.window_class(hwnd), w.window_title(hwnd)
        require(cls and title, '无法核对窗口身份')
        return exe, cls, title

    def describe_window(self, target):
        self._check_target(target)
        return self._describe(target)

    def anchor(self, target, frame, area):
        self._check_image(target, frame, area)
        return anchor_config(self.win, target[0], frame, area)

    def _record_pressed(self, vk):
        return self.win.pressed(vk)

    def list_controls(self, target, point=None):
        # Read-only, also callable from the frontend's scan worker.
        require(target in self._windows, '请刷新窗口')
        hwnd, pid, _ = target
        _, cls, _ = self._describe(target)
        def identify():
            require(self.win.pid(hwnd)==pid and self.win.window_class(hwnd)==cls, '窗口已改变，请重新示教')
        probe = Probe()
        try:
            data = probe.query(hwnd,'@catalog',identify,time.monotonic()+6)
            identify()
            return lessons.catalog(data['items'],point)
        finally:
            probe.close()

    def forget_player(self):
        self._idle()
        playback.profile_path().unlink(missing_ok=True)

    def _prepare_mode(self, mode, vision):
        if mode in ('play','pause'):
            playback.load()
        elif mode in ('preview','auto','identify'):
            require(vision and len(vision)==3, '请先配置视觉模型')
            return Model(*vision)

    def _activate(self, target):
        w = self.win
        require(w.pid(target[0])==target[1] and w.visible(target[0]), '目标已关闭，请重新选择')
        self.desk = w.Desktop(target, self.cancel)
        if w.minimized(target[0]):
            w.show(target[0],9)
        w.activate(target[0])

    def _monitor(self):
        if self.win.pressed(0x77):
            self.stop()
        if self.desk and self.desk.active and not self.cancel.is_set():
            try:
                self.desk.guard()
            except Halt as exc:
                if self.desk.active:
                    self._log(str(exc))
                    self.stop()

    def begin_trial(self):
        self._reserve('test')

    def stop_pressed(self):
        return self.win.pressed(0x77)

    def trial_steps(self, entry, observed, log):
        self._trial_steps = TrialSteps(entry,observed,log)
        return self._trial_steps

    def trial_bounds(self, widget_id):
        w = self.win
        hwnd = w.ancestor(widget_id,w.GA_ROOT)
        if hwnd:
            require(w.pid(hwnd)==os.getpid(), '练习窗口必须属于当前程序')
            return hwnd,w.box_of(hwnd)
        return None,None

    def activate_trial(self, hwnd):
        require(self.mode=='test' and self.busy and self.win.pid(hwnd)==os.getpid(),
                '练习窗口已失效')
        self.target = (hwnd,os.getpid(),'本地输入测试')
        self.desk = self.win.Desktop(self.target,self.cancel)
        self.win.activate(hwnd)
        return self.target

    def arm_trial(self):
        if self.win.foreground()==self.target[0]:
            self.desk.arm()
            return True
        return False

    def tick_trial(self, steps, now, deadline):
        require(self.mode=='test' and self.busy and steps is self._trial_steps, '练习任务无效')
        return steps.tick(self.desk,now,deadline)

    def end_trial(self, success, message):
        require(self.mode=='test', '未进入自测')
        self.busy = False
        self._trial_steps = None
        self._result = dict(status='SUCCESS' if success else 'FAILED', message=message)
        self._log(message)

    def work(self,mode,term,model,frame,area):
        desk=self.desk
        def log(line):self.events.put(('log',line))
        clicked=False
        port=None
        try:
            desk.start()
            end=time.monotonic()+90
            if mode=='profile':
                # The worker guards each input and every wait. Avoid racing the
                # UI's mouse-button polling with native input dispatch.
                desk.active=False
                port=WindowsPort(self.win,desk)
                outcome=engine.run(model,port,log)
                self.events.put(('profile',(outcome,port.frame)))
                return
            if mode in ('play','pause'):
                goal=playback.PLAY if mode=='play' else playback.PAUSE
                result=playback.run(desk,goal,playback.load(),log)
                clicked=desk.manual_sent
            elif mode=='remember':
                desk.check_player()
                anchor,icon=playback.landmark(frame,area)
                fresh=desk.capture()
                frame.check_geometry(fresh,time.monotonic())
                box,visible=playback.locate(fresh,anchor)
                require(visible==icon,'图标已改变，请重新截图确认')
                playback.clock(fresh,box)
                desk.guard()
                playback.save(anchor)
                result=(fresh,{},'已记住播放键 · 可用播放或暂停，无需模型')
            elif model:
                request_model=model.identify if mode=='identify' else model
                def decide(*args):
                    # A late HTTP response can never directly dispatch an action.
                    reply=queue.Queue()
                    def request():
                        try:reply.put((True,request_model(*args)))
                        except Exception as error:reply.put((False,error))
                    limit=time.monotonic()+args[-1]
                    threading.Thread(target=request,daemon=True).start()
                    while True:
                        desk.guard()
                        require(time.monotonic()<limit,'视觉请求超时，停止后续动作')
                        try:ok,value=reply.get(timeout=.05)
                        except queue.Empty:continue
                        if not ok:raise value
                        return value
                if mode=='identify':
                    desk.check_player()
                    frame.check_geometry(desk.capture(),time.monotonic())
                    box,icon=playback.suggestion(frame,decide(frame,20))
                    result=(frame,{'box_px':box},f'候选 {icon} · 请核对选点后点「记住播放键」')
                else:
                    result=Search(term,log).run(desk,decide,mode=='preview')
            else:
                if mode!='capture':
                    op='manual_click' if mode=='focus' else mode
                    report=desk.perform(frame,op,area,term,end)
                    clicked=op=='manual_click'
                    if clicked:
                        log((report or '手动选点')+' · 已发出一次点击，结果待核实')
                    desk.delay(.55)
                result=(desk.capture(),{'box_px':area} if mode!='capture' else {},
                        '截图已更新' if mode=='capture' else '已发出手动动作，请检查新截图')
            desk.guard()
            if clicked and desk.layer_focused:
                log(f'只读复查 · 原播放组件曾接收焦点 HWND 0x{desk.readback_layer:X}')
            event='click_preview' if clicked else 'result'
            if clicked and mode in ('play','pause'):
                event='playback_verified'
            if event=='click_preview' and desk.readback_layer:
                result=(result[0],{},result[2])  # The toggle may now mean the opposite action.
            self.events.put((event,result))
        except Exception as exc:
            reason=str(exc) if isinstance(exc,Halt) else '异常，已停止 · '+type(exc).__name__
            if mode=='profile':
                sent=bool(port and port.sent)
                state='PENDING' if sent else ('STOPPED' if self.cancel.is_set() else 'FAILED')
                result=engine.Result(state,0,'CHECK_PAGE','',sent,False,0,
                                     'E3002' if sent else 'E1002',reason)
                self.events.put(('profile',(result,None)))
                return
            sent=clicked or (mode in ('play','pause') and desk.manual_sent)
            self.events.put(('click_pending' if sent else 'fail',reason))
