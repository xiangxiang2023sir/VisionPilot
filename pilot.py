"""VisionPilot's in-process frontend contract. No GUI or platform imports.

Use one instance, one owner/event loop. Only stop() and read-only list_controls() may
also be called from another thread. A completed job remains busy until poll() consumes it.
"""
from collections import deque
from copy import deepcopy
from dataclasses import asdict
import queue
import threading
import uuid

from core import Halt, keyword, require
import hotkeys
import lessons
import profiles

API_VERSION = '1'


def windows():
    """Explicit live factory. Call before constructing the first native window."""
    import desktop
    from windows_runtime import WindowsPilot
    desktop.dpi()
    return WindowsPilot(desktop)


class Pilot:
    demo = False

    def __init__(self):
        self._book = None
        self._owner = threading.get_ident()
        self._actions = {}
        self._windows = set()
        self._draft = self._image = None
        self._logs = deque(maxlen=300)
        self.events = queue.Queue()
        self.cancel = threading.Event()
        self.desk = None
        self.busy = False
        self.mode = None
        self._number = 0
        self._result = None

    @property
    def book(self):
        self._check_owner()
        if self._book is None:
            from skillbook import SkillBook
            self._book = SkillBook(self)
        return self._book

    def list_skills(self, software=None):
        return self.book.list_skills(software)

    def preview_skill(self, target, skill_id, params=None):
        return self.book.preview(target, skill_id, params)

    def execute_skill(self, ticket, *, confirmed=False):
        return self.book.execute(ticket, confirmed=confirmed)

    def _check_owner(self):
        require(threading.get_ident() == self._owner, '请从控制器所属线程调用')

    def _idle(self):
        self._check_owner()
        require(not self.busy, '已有任务，请等待停止或完成')

    def _check_target(self, target):
        self._idle()
        require(isinstance(target, tuple) and target in self._windows, '请刷新并选择目标窗口')

    def _invalidate_book(self):
        if self._book is not None:
            self._book.pending = self._book.transfer = None

    def list_windows(self):
        self._idle()
        self._draft = self._image = None
        self._invalidate_book()
        items, labels = self._listing()
        self._windows = set(items)
        return [dict(target=t, label=label) for t, label in zip(items, labels, strict=True)]

    def _log(self, line):
        self._logs.append(dict(job=self._number, message=str(line)))

    def get_logs(self):
        return deepcopy(list(self._logs))

    def get_status(self):
        return dict(api_version=API_VERSION, demo=self.demo, job=self._number,
                    mode=self.mode, busy=self.busy, stop_requested=self.cancel.is_set(),
                    stopping=self.busy and self.cancel.is_set(),
                    result=deepcopy(self._result))

    def _local_profiles(self):
        for path in sorted(lessons.root().glob('*.json')):
            try:
                yield path.stem, lessons.load(path), path
            except profiles.Invalid as exc:
                self._log(exc)

    def list_actions(self):
        """Reload the catalog. Return descriptors only, never live Plan objects."""
        self._idle()
        self._actions.clear()
        self._invalidate_book()
        self._draft = None
        rows = []

        def add(key, profile, path=None):
            app = profile.app
            for wid, workflow in profile.workflows.items():
                action_id = key + '/' + wid
                page = profile.pages[workflow['page']]
                label = f"{app['name']}  /  {workflow['name']}  ·  {wid}"
                if path is not None:
                    label = '示教 · ' + label + ' · ' + key.split('/')[-1][:6]
                rows.append(dict(id=action_id, app_id=app['app_id'], app=app['name'],
                                 label=label, local=path is not None, titles=list(page['titles']),
                                 needs_text=bool(workflow['parameters'])))
                self._actions[action_id] = (profile, wid, path)

        try:
            for directory in sorted(profiles.ROOT.iterdir()):
                if not directory.is_dir():
                    continue
                try:
                    add('profile/' + directory.name, profiles.load(directory))
                except profiles.Invalid as exc:
                    self._log(exc)
        except OSError:
            self._log('无法打开 Profiles 目录，请检查是否完整解压')
        try:
            for key, profile, path in self._local_profiles():
                add('lesson/' + key, profile, path)
        except (OSError, profiles.Invalid) as exc:
            self._log(exc)
        return rows

    def list_apps(self):
        """Configured applications, not an inventory of installed executables."""
        groups = {}
        for action in self.list_actions():
            key = (action['app_id'], action['app'])
            row = groups.setdefault(key, dict(id=key[0], name=key[1], actions=[]))
            row['actions'].append(action['id'])
        return list(groups.values())

    def _preview(self, target, plan, doc=None):
        self._invalidate_book()
        ticket = uuid.uuid4().hex
        self._draft = (ticket, target, plan, doc)
        return dict(ticket=ticket, name=plan.name, target=target, page=plan.page['name'],
                    steps=len(plan.steps), preview=plan.preview())

    def preview(self, target, action_id, text=''):
        self._check_target(target)
        self._draft = None
        require(action_id in self._actions, '请刷新功能列表')
        profile, wid, _ = self._actions[action_id]
        return self._preview(target, profile.compile(wid, text))

    def _consume(self, ticket, teaching, confirmed):
        self._idle()
        draft, self._draft = self._draft, None
        require(confirmed is True, '操作未确认')
        require(draft and draft[0] == ticket and (draft[3] is not None) == teaching,
                '预览无效或已使用，请重新预览')
        return draft[1:]

    def execute(self, ticket, *, confirmed=False):
        target, plan, _ = self._consume(ticket, False, confirmed)
        return self._start('profile', target, model=plan)

    def record_chord(self, keys, vk, state, keysym=None):
        """Decode one focused input event. Optional keysym for non-Windows demos."""
        self._idle()
        if keysym is not None:
            require(self.demo, '真实模式请使用 Windows 虚拟键码')
            symbol = keysym.upper()
            if symbol.startswith(('CONTROL_', 'SHIFT_', 'ALT_', 'META_')):
                return None
            symbol = {'ESCAPE':'ESC', 'RETURN':'ENTER', 'KP_ADD':'ADD'}.get(symbol,symbol)
            vk = hotkeys.KEYS.get(symbol)
        masks = {16:1, 17:4, 18:8 if keysym is not None else 0x20000}
        chord = hotkeys.from_event(vk, lambda k:bool(state & masks.get(k,0)) or self._record_pressed(k))
        if chord:
            hotkeys.validate(keys + [chord])
        return chord

    def describe_keys(self, keys):
        return hotkeys.describe(keys)

    def preview_lesson(self, target, name, suffix, methods, verify='manual', result_id='', expected='',
                       *, exact=False,before=None):
        self._check_target(target)
        self._draft = None
        exe, cls, title = self.describe_window(target)
        require(type(exact) is bool, '标题匹配选项必须为布尔值')
        match = suffix if exact else suffix.strip()
        titles_match = title.casefold() == match.casefold() if exact else (
            match and title.casefold().endswith(match.casefold()))
        require(titles_match, '标题匹配条件必须与目标窗口一致')
        doc = lessons.build(name.strip(), exe, cls, match, deepcopy(methods),
                            verify, result_id, expected, exact=exact,before=before)
        return self._preview(target, profiles.Profile(**doc).compile('W1'), doc)

    def _save(self, doc):
        return lessons.save(doc).stem

    def teach(self, ticket, *, confirmed=False, run=False):
        target, plan, doc = self._consume(ticket, True, confirmed)
        require(type(run) is bool, '执行选项必须为布尔值')
        exe, cls, title = self.describe_window(target)
        match = plan.page['titles'][0].casefold()
        title_matches = title.casefold() == match if plan.page.get('exact') else title.casefold().endswith(match)
        require(exe in plan.app['processes'] and cls in plan.page['classes'] and
                title_matches, '窗口已改变，请重新示教')
        key = self._save(doc)
        self._log('已保存示教 ' + key[:6])
        return dict(id='lesson/' + key + '/W1',
                    job=self._start('profile', target, model=plan) if run else None)

    def _remove(self, path):
        lessons.remove(path)

    def delete_lesson(self, action_id, *, confirmed=False):
        self._idle()
        require(confirmed is True and action_id in self._actions, '删除未确认或功能无效')
        path = self._actions[action_id][2]
        require(path is not None, '不能删除内置流程')
        self._remove(path)
        self._draft = None
        self._actions.clear()

    def _check_image(self, target, frame, area=None):
        self._check_target(target)
        require(self._image and self._image[0] == target and self._image[1] is frame,
                '请重新获取并检查当前窗口截图')
        if area is not None:
            frame.pos(area)

    def capture(self, target):
        return self._start('capture', target)

    def operate(self, mode, target, *, frame=None, area=None, term='', vision=None, confirmed=False):
        self._check_target(target)
        require(mode in ('focus','move','type','enter','play','pause','remember',
                         'preview','auto','identify'), '不支持的操作')
        if mode in ('preview','auto','type'):
            term = keyword(term)
        if mode not in ('play','pause'):
            self._check_image(target, frame, area)
            if mode not in ('preview','auto','identify'):
                require(area is not None, '请先在截图上选点')
        require(confirmed is True or mode == 'move', '操作未确认')
        model = self._prepare_mode(mode, vision)
        return self._start(mode, target, term, model, frame, tuple(area) if area else None)

    def _reserve(self, mode):
        self._idle()
        self._invalidate_book()
        self._draft = self._image = self._result = self.desk = None
        self.mode = mode
        self.cancel = threading.Event()
        self._number += 1
        self.busy = True
        self._log('开始 ' + mode)

    def _start(self, mode, target, term='', model=None, frame=None, area=None):
        self._check_target(target)
        self._reserve(mode)
        self.target = target
        try:
            self._activate(target)
            threading.Thread(target=self.work, args=(mode, term, model, frame, area), daemon=True).start()
        except Exception as exc:
            self.busy = False
            self._result = dict(status='FAILED', message='任务启动失败')
            self._log('任务启动失败')
            raise Halt('任务启动失败，请重新检查窗口') from exc
        return self._number

    def stop(self):
        if self.busy:
            self.cancel.set()

    def poll(self):
        """Drain on the owner thread. Worker events are FIFO with one terminal event."""
        self._check_owner()
        if self.busy:
            self._monitor()
        messages = []
        while self.busy:
            try:
                kind, data = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == 'log':
                self._log(data)
            else:
                if kind == 'profile':
                    outcome, frame = data
                    self._result = asdict(outcome)
                    if frame and outcome.status in ('READY','SUCCESS','ALREADY_DONE'):
                        self._image = (self.target, frame)
                else:
                    if self.cancel.is_set() and kind not in ('click_pending','fail'):
                        if kind in ('click_preview','playback_verified','navigation_verified'):
                            kind, data = 'click_pending', '复查已停止'
                        else:
                            kind, data = 'fail', '已停止，未继续执行'
                    if kind in ('result','click_preview','playback_verified','navigation_verified'):
                        if not data[1].get('player_target') or data[1]['player_target']==self.target:
                            self._image = (self.target, data[0])
                    status = {'click_pending':'PENDING','click_preview':'PENDING',
                              'playback_verified':'SUCCESS','navigation_verified':'SUCCESS','result':'READY',
                              'fail':'STOPPED' if self.cancel.is_set() else 'FAILED'}[kind]
                    self._result = dict(status=status, message=data if isinstance(data,str) else data[2])
                self._log(self._result['status'] + ' · ' + self._result['message'])
                self.busy = False
                if self._book is not None:
                    try:
                        self._book.finished(self._number, self._result)
                    except OSError as exc:
                        self._log('本地验证状态未保存 · ' + str(exc))
            messages.append((kind, data))
        return messages
