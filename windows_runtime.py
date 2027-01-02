"""Native adapter. No Tk dependency. Workers publish events and never call UI code."""
import os
from pathlib import Path
import queue
import subprocess
import threading
import time
import uuid

from core import Search, Halt, require
import engine
import hotkeys
import lessons
import local_ocr
from navigation import Route
from pilot import Pilot
import playback
import profiles
import tencent_results
from vision import Model
from trial_logic import TrialSteps
from windows_port import WindowsPort, Probe, executable, anchor_config, integer_readout, focused_edit


class WindowsPilot(Pilot):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self._route_observation = None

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

    def preview_text_submission(self, target, name, text):
        """Preview a local, parameterized submission using an already focused edit."""
        self._check_target(target)
        self._draft = None
        exe,cls,title = self._describe(target)
        w = self.win
        hwnd = target[0]
        def guard():
            require(w.foreground()==hwnd and w.pid(hwnd)==target[1] and
                    w.window_title(hwnd)==title and w.window_class(hwnd)==cls,
                    '请将焦点放回目标窗口的输入框')
            w.unobstructed(hwnd,w.box_of(hwnd))
        probe = Probe()
        try:
            locator,_,value=focused_edit(w,hwnd,probe,guard,time.monotonic()+6)
        finally:
            probe.close()
        require(not value,'请清空目标输入框后重新预览')
        doc=lessons.build_submission(name,exe,cls,title,locator)
        return self._preview(target,profiles.Profile(**doc).compile('W1',text),doc)

    def inspect_tencent_result(self, target, title, season=None):
        exe,_,_=self.describe_window(target)
        require(exe.casefold()=='qqlive.exe','请选择腾讯视频桌面客户端')
        tencent_results.full_title(title,season)
        return self._start('tencent_result',target,title,(season,False))

    def play_tencent_result(self, target, title, season=None, *, confirmed=False):
        exe,_,_=self.describe_window(target)
        require(exe.casefold()=='qqlive.exe' and confirmed is True,'请确认在腾讯视频中打开指定结果')
        tencent_results.full_title(title,season)
        return self._start('tencent_result',target,title,(season,True))

    def _tencent_result(self, desk, title, options, log):
        season,play=options
        first=desk.capture()
        evidence=tencent_results.find_result(first,local_ocr.read(first),title,season)
        log(f"{evidence['title']} · {evidence['status']} · 视觉模型 API 0 次")
        if not play or evidence['status']!='PLAYABLE':
            return 'result',(first,evidence,'已检查结果卡片，未发送点击')
        fresh=desk.capture()
        first.check_geometry(fresh,time.monotonic())
        require(tencent_results.find_result(fresh,local_ocr.read(fresh),title,season)==evidence,
                '结果卡片在点击前发生变化')
        w=self.win
        initial=w.process_windows(desk.proc)
        # An already-open playback window is not evidence of a new playback.
        require(not any(w.player_layer(desk.hwnd,h) for h in initial),'起始窗口已包含播放器')
        desk.perform(fresh,'manual_click',evidence['box_px'],'',time.monotonic()+10)
        log('已单击一次，后续仅观察播放器')
        limit=time.monotonic()+10
        hwnd=0
        while time.monotonic()<limit:
            desk.check_intervention()
            front=w.foreground()
            require(not front or w.pid(front)==desk.proc,'其他进程取得前台，停止播放器核验')
            visible = w.process_windows(desk.proc)
            for root in (visible-initial)|{desk.hwnd}:
                if front and (front==root or w.player_layer(root,front)):
                    if root!=desk.hwnd:
                        require((w.get_window(root,w.GW_OWNER) or 0) in (0,desk.hwnd),
                                '新播放窗口所有者不符')
                    if front==root and any(w.player_layer(root,h) for h in visible):
                        hwnd=root
                        break
            if hwnd:
                break
            desk.cancel.wait(.10)
        require(hwnd,'未确认新播放器进入前台')
        target=(hwnd,desk.proc,w.window_title(hwnd))
        player=w.Desktop(target,desk.cancel)
        player.pointer=desk.pointer
        player.check_player()
        before=player.capture()
        a=tencent_results.player_readout(before,local_ocr.read(before),evidence['title'])
        player.delay(1.5)
        after=player.capture()
        before.check_geometry(after,time.monotonic())
        player.check_player()
        b=tencent_results.player_readout(after,local_ocr.read(after),evidence['title'])
        player.guard()
        require(0<b-a<=12,'未确认指定影片的播放进度递增')
        return 'playback_verified',(after,dict(evidence,player_target=target,elapsed=[a,b]),
                                     '已核对片名、季数和播放进度')

    def learn(self, target, task, *, frame, vision, confirmed=False):
        """Request a read-only candidate using the screenshot the caller reviewed."""
        return self._start_learning('learn',target,task,frame,vision,confirmed)

    def learn_route_trigger(self, target, task, *, frame, vision, confirmed=False):
        """Suggest one locally identifiable button for a demonstration."""
        return self._start_learning('route_trigger',target,task,frame,vision,confirmed)

    def _start_learning(self, mode, target, task, frame, vision, confirmed):
        self._check_image(target, frame)
        require(confirmed is True, '请先确认发送当前截图、任务和控件编号')
        task = profiles.text(task.strip() if isinstance(task,str) else task)
        require(vision and len(vision)==3, '请先配置视觉模型')
        return self._start(mode, target, task, Model(*vision), frame)

    def begin_route_observation(self, target, name, method):
        """Bind the starting state before one manually demonstrated input."""
        self._check_target(target)
        self._route_observation = self._draft = None
        name = profiles.text(name)
        profiles.check(type(method) is dict,'无效的切换触发动作')
        exe, cls, title = self._describe(target)
        w = self.win
        require(w.foreground()==target[0] and title==target[2],'请在原页面取得前台后开始观察')
        route = Route(w,w.Desktop(target,self.cancel))
        source = route.current
        require(source.title==title and source.cls==cls,'原窗口身份已变化')

        def guard():
            require(w.foreground()==source.hwnd,'观察开始时原窗口失去焦点')
            route.check_bound(source.hwnd)
            require(route.handles()==route.visible,'观察开始时应用窗口集合已变化')
            route.clear(source)

        guard()
        if method.get('action')=='CLICK':
            profiles.fields(method,'action target')
            button = profiles.identifier(method['target'])
            probe = Probe()
            try:
                item = probe.query(source.hwnd,button,guard,time.monotonic()+6)
                require(item.get('kind')=='ControlType.Button','触发控件不是可用按钮')
            finally:
                probe.close()
            trigger = dict(action='CLICK',target=button)
        else:
            profiles.fields(method,'action focus sequence')
            require(method['action']=='HOTKEY' and method['focus'] in ('editor','non_edit')
                    and type(method['sequence']) is list and len(method['sequence'])==1,
                    '切换触发只支持一个按钮或一组快捷键')
            hotkeys.validate(method['sequence'])
            trigger = dict(action='HOTKEY',focus=method['focus'],sequence=[method['sequence'][0][:]])
        guard()
        token = uuid.uuid4().hex
        self._route_observation = (token,self._number,time.monotonic()+90,target,name,exe,route,trigger)
        return token

    def finish_route_observation(self, token):
        """Observe the resulting foreground window and return a saveable preview."""
        self._idle()
        observation,self._route_observation = self._route_observation,None
        self._draft = None
        require(observation is not None and token==observation[0],'切换观察已失效，请重新开始')
        _, job, limit, target, name, exe, route, trigger = observation
        require(job==self._number and time.monotonic()<limit and target in self._windows,
                '观察期间已刷新目标、启动其他任务或超时')
        w,source = self.win,route.current
        hwnd = w.foreground()
        require(hwnd,'当前无前台窗口')
        destination = route.window(hwnd)
        visible = route.handles()
        if hwnd==source.hwnd:
            require(visible==route.visible and destination.cls==source.cls and
                    destination.rect==source.rect and destination.owner==source.owner and
                    destination.title.casefold()!=source.title.casefold(),
                    '同窗口换页需要保持布局且使用不同的完整标题')
            via = 'same'
        else:
            require(hwnd not in route.visible and visible==route.visible|{hwnd}
                    and route.window(source.hwnd)==source and destination.owner in (0,source.hwnd),
                    '新窗口须为同一进程唯一新增的独立窗口或原窗口的直接弹窗')
            via = 'owned' if destination.owner else 'new'
        route.clear(destination)
        require(w.foreground()==hwnd and route.window(hwnd)==destination and route.handles()==visible,
                '目标窗口再次变化，请重新观察')
        doc = lessons.build_route(name,exe,source,destination,via,trigger)
        return self._preview(target,profiles.Profile(**doc).compile('W1'),doc)

    def _request_model(self, desk, request, *args):
        # The network thread can only publish a reply. All Windows work stays
        # with the guarded job, including when a late response is discarded.
        reply=queue.Queue()
        def send():
            try:reply.put((True,request(*args)))
            except Exception as error:reply.put((False,error))
        limit=time.monotonic()+args[-1]
        desk.guard()
        threading.Thread(target=send,daemon=True).start()
        while True:
            desk.guard()
            require(time.monotonic()<limit,'视觉请求超时，停止后续动作')
            try:ok,value=reply.get(timeout=.05)
            except queue.Empty:continue
            desk.guard()
            require(time.monotonic()<limit,'视觉请求超时，停止后续动作')
            if not ok:raise value
            return value

    def _learn(self, desk, frame, task, model, *, route_trigger=False):
        hwnd = self.target[0]
        exe, cls, title = self._describe(self.target)
        require(title==self.target[2], '窗口标题已改变，请重新选择并截图')

        def guard():
            desk.guard()
            require(self.win.window_class(hwnd)==cls and self.win.window_title(hwnd)==title,
                    '窗口身份已改变，请重新截图')

        deadline = time.monotonic()+30
        probe = Probe()
        try:
            guard()
            data = probe.query(hwnd,'@catalog',guard,deadline)
            buttons, readouts, _ = lessons.catalog(data['items'])
            if route_trigger:
                require(buttons,'起始页没有可用的切换按钮')
            else:
                require(readouts, '单页学习需要可用的文字读数')
            frame.check_geometry(desk.capture(),time.monotonic())
            guard()
            if route_trigger:
                raw = self._request_model(desk,model.route_trigger,frame,task,buttons,20)
                require(type(raw) is dict and raw.keys()=={'frame_id','button_id'}
                        and raw['frame_id']==frame.fid and raw['button_id'] in buttons,
                        '模型未找到当前截图中可确认的切换按钮')
                button = raw['button_id']
                guard()
                item = probe.query(hwnd,button,guard,deadline)
                require(item.get('kind')=='ControlType.Button','触发控件已变化')
                x,y = item['x']-frame.rect[0],item['y']-frame.rect[1]
                box=(x,y,x+item['w'],y+item['h'])
                frame.check_patch(desk.capture(),box,time.monotonic())
                guard()
                proposal=dict(name=task,method=dict(action='CLICK',target=button))
                return frame, {'route':proposal}, '切换候选已生成，请核对并示范一次'
            raw = self._request_model(desk, model.learn, frame, task, buttons, readouts, 20)
            require(type(raw) is dict and raw.get('frame_id')==frame.fid, '学习结果的截图编号不匹配')
            required = {'frame_id','result_id','expected'}
            formats = {'format','type'}
            require(required <= raw.keys() <= required | formats | {'button_id','box_px'}
                    and not formats <= raw.keys(),
                    '模型未给出完整的按钮与核验条件')
            button, box, result = raw.get('button_id'), raw.get('box_px'), raw['result_id']
            verify = raw.get('format',raw.get('type'))
            require(button is not None or box is not None,'模型未找到可用按钮或坐标')
            require((button is None or button in buttons) and result in readouts,
                    '学习结果引用了未登记的控件')
            require(verify is None or verify in ('plain','integer'),'学习结果的读数格式无效')
            methods = []
            if button is not None:
                guard()
                button_item = probe.query(hwnd,button,guard,deadline)
                require(button_item.get('kind')=='ControlType.Button','按钮类型已改变，请重新截图')
                chord = hotkeys.from_accelerator(button_item.get('accelerator'))
                if chord:
                    methods.append(dict(action='HOTKEY',focus='non_edit',sequence=[chord]))
                methods.append(dict(method='uia',id=button))
                if box is not None:
                    x,y = frame.pos(box)
                    left,top = button_item['x'],button_item['y']
                    require(left<=x<left+button_item['w'] and top<=y<top+button_item['h'],
                            '候选坐标与 Windows 控件不一致')
            guard()
            result_item = probe.query(hwnd,result,guard,deadline)
            require(result_item.get('kind')=='ControlType.Text','读数类型已改变，请重新截图')
            fresh = desk.capture()
            frame.check_geometry(fresh,time.monotonic())
            if box is not None:
                frame.check_patch(fresh,box,time.monotonic())
                methods.append(anchor_config(self.win,hwnd,fresh,box))
            guard()
            expected = profiles.text(raw['expected'],80)
            if verify is None:
                verify = 'plain'
            numeric = expected.isascii() and expected.isdecimal()
            require(verify!='integer' or numeric,'数字读数必须是非负整数')
            label = result_item.get('label')
            require(isinstance(label,str),'无法读取执行前的控件值')
            value = integer_readout(label)
            if verify=='plain' and numeric:
                # A screenshot can omit the accessibility name's local prefix.
                if value is not None:
                    prefix = label.strip()[:-len(value)].strip().rstrip(':：').rstrip()
                    if prefix and all(ch.isalpha() or ch.isspace() for ch in prefix):
                        verify = 'integer'
            before = profiles.text(value if verify=='integer' else label,80)
            require(before!=expected,'当前读数已等于预期值，请恢复执行前的状态后重新学习')
            candidate = dict(name=task,suffix=title,methods=methods,
                             verify=verify,result_id=result,expected=expected,exact=True,before=before)
            doc = lessons.build(task,exe,cls,title,candidate['methods'],candidate['verify'],
                                result,expected,exact=True,before=before)
            plan = profiles.Profile(**doc).compile('W1')
            return frame, {'lesson':candidate,'preview':plan.preview()}, '学习候选已生成，请核对后保存'
        except profiles.Invalid as exc:
            raise Halt(str(exc)) from None
        finally:
            probe.close()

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
            if mode=='point':
                import point_win
                word,arg=model
                message=point_win.run(self.win,desk,word,arg)
                self.events.put(('click_pending',message))
                return
            if mode=='explored':
                from explore_port import replay
                self.events.put(('navigation_verified', replay(self,model)))
                return
            if mode=='tencent_result':
                event,result=self._tencent_result(desk,term,model,log)
                self.events.put((event,result))
                return
            if mode in ('learn','route_trigger'):
                result=self._learn(desk,frame,term,model,route_trigger=mode=='route_trigger')
            elif mode in ('play','pause'):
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
                    return self._request_model(desk, request_model, *args)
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
            sent=clicked or (mode in ('focus','play','pause','tencent_result','explored','point') and desk.manual_sent is True)
            self.events.put(('click_pending' if sent else 'fail',reason))
