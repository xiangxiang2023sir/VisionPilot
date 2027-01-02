"""Beginner desktop. UI state only. Inputs always go through the Pilot API."""
import math
import os
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from core import Halt
from dictionary import application, LIMIT, parse
import teach_ui

from workspace_ui import BG, PAPER, INK, MUTED, GREEN as BLUE, DARK, SOFT, RED, FONT, NAV, Workspace


def frame(parent, color=None, **pack):
    block = tk.Frame(parent, bg=color or parent['bg'])
    block.pack(**pack)
    return block


def label(parent, title, size=10, color=INK, bold=False, **pack):
    item = tk.Label(parent, text=title, fg=color, bg=parent['bg'], anchor='w',
                    font=(FONT, size, 'bold' if bold else 'normal'))
    item.pack(**pack)
    return item


def button(parent, title, callback, color=SOFT, **pack):
    fg = PAPER if color in (BLUE, RED) else BLUE
    item = tk.Button(parent, text=title, command=callback, bg=color, fg=fg, cursor='hand2',
                     activeforeground=fg, activebackground=DARK if color==BLUE else color, relief='flat', bd=0,
                     font=(FONT, 10, 'bold'), padx=13, pady=7, highlightthickness=1,
                     highlightbackground=color, highlightcolor=INK)
    item.pack(**pack)
    return item


def dialog(root, title):
    box = tk.Toplevel(root, bg=PAPER)
    box.title(title)
    box.transient(root)
    box.bind('<Escape>', lambda e: box.destroy())
    box.grab_set()
    return box


def present(root, box):
    box.maxsize(root.winfo_screenwidth()-45, root.winfo_screenheight()-100)
    box.update_idletasks()
    w, h = box.winfo_reqwidth(), box.winfo_reqheight()
    x = root.winfo_rootx()+(root.winfo_width()-w)//2
    y = root.winfo_rooty()+(root.winfo_height()-h)//2
    box.geometry(f'+{max(0,x)}+{max(0,y)}')
    root.wait_window(box)


def prompt(root, title, description, initial=''):
    box = dialog(root, title)
    answer = []
    def done():
        answer.append(field.get())
        box.destroy()
    label(box,title,13,INK,True,anchor='w',padx=22,pady=(20,6))
    label(box,description,10,MUTED,anchor='w',padx=22,pady=(0,12))
    area = frame(box, BG, fill='x',padx=22)
    field = tk.Entry(area,bg=BG,fg=INK,relief='flat',insertbackground=BLUE,
                     font=(FONT,11),width=38,selectbackground=BLUE)
    field.pack(fill='x',padx=10,pady=10)
    field.insert(0,initial)
    field.select_range(0,'end')
    field.focus_set()
    field.bind('<Return>',lambda e:done())
    bar = frame(box,fill='x',padx=22,pady=20)
    button(bar,'下一步',done,BLUE,side='right')
    button(bar,'取消',box.destroy,side='right',padx=8)
    present(root,box)
    return answer[0] if answer else None


def review(root, title, summary, content, accept, image=None):
    box = dialog(root, title)
    accepted = False

    def approve():
        nonlocal accepted
        accepted = True
        box.destroy()

    bar = frame(box, side='bottom', fill='x', padx=20, pady=16)
    button(bar, accept, approve, BLUE, side='right')
    if accept != '关闭':
        button(bar, '取消', box.destroy, side='right', padx=10)
    heading = label(box, summary, 11, INK, True, padx=20, pady=14, fill='x')
    heading.configure(wraplength=min(680, root.winfo_screenwidth()-110), justify='left')
    if image:
        w, h = image.rect[2:]
        scale = math.ceil(max(w/min(720, root.winfo_screenwidth()-90),
                              h/min(350, root.winfo_screenheight()*.36)))
        photo = tk.PhotoImage(data=image.png(), format='png').subsample(scale)
        tk.Label(box, image=photo, bg=PAPER).pack(padx=20)
    area = frame(box, fill='both', expand=True, padx=20)
    scroll = ttk.Scrollbar(area)
    scroll.pack(side='right', fill='y')
    detail = tk.Text(area, height=4 if image else 11, width=58, wrap='char', bg=BG,
                     fg=INK, font=(FONT, 10), relief='flat', padx=12, pady=10,
                     yscrollcommand=scroll.set)
    detail.pack(fill='both', expand=True)
    scroll.configure(command=detail.yview)
    detail.insert('1.0', content)
    detail.configure(state='disabled')
    present(root,box)
    return accepted


def choose(root, title, options, multiple=False, extra=None):
    if not options and not extra:
        raise Halt('没有可选择的项目')
    box = dialog(root, title)
    result = []

    def pick():
        result.extend(options[i][0] for i in items.curselection())
        if result:
            box.destroy()

    label(box, title, 12, INK, True, padx=18, pady=14, anchor='w')
    if not multiple and not extra and all(key in ('manual','sample','ai','rename','learn','delete')
                                         for key,_ in options):
        def select(key):
            result.append(key)
            box.destroy()
        for key, name in options:
            item = button(box, name, lambda k=key:select(k), fill='x', padx=20, pady=4)
            item.configure(anchor='w', width=36, pady=12, fg=RED if key=='delete' else DARK,
                           activebackground='#d3eee8',activeforeground=INK)
        button(box,'取消',box.destroy,PAPER,side='right',padx=20,pady=12)
        present(root,box)
        return result
    bar = frame(box, fill='x', side='bottom', padx=18, pady=14)
    button(bar, '确定', pick, BLUE, side='right')
    button(bar, '取消', box.destroy, side='right', padx=10)
    if extra:
        button(bar, '打开本机程序…', lambda: (box.destroy(), extra()), side='left')
    area = frame(box, fill='both', expand=True, padx=18)
    scroll = ttk.Scrollbar(area)
    scroll.pack(side='right', fill='y')
    items = tk.Listbox(area, width=60, height=min(12, max(4, len(options))),
                       font=(FONT, 11), bd=0, selectmode='multiple' if multiple else 'browse',
                       selectbackground=SOFT, selectforeground=BLUE, activestyle='none',
                       yscrollcommand=scroll.set, exportselection=False)
    items.pack(fill='both', expand=True)
    scroll.configure(command=items.yview)
    for _, name in options:
        items.insert('end', '  '+name)
    if not multiple:
        items.bind('<Double-1>', lambda e: pick())
    items.bind('<Return>', lambda e: pick())
    items.focus_set()
    present(root,box)
    return result


class Home:
    def __init__(self, root, api, advanced):
        self.api, self.root, self.advanced = api, root, advanced
        self.current = self.skill = self.frame = self.selection = self.result_target = None
        self.stage = self.target = None
        self.in_tools = False
        self.model = [tk.StringVar(value='' if api.demo else os.getenv('VP_'+key, ''))
                      for key in ('URL', 'MODEL', 'KEY')]
        self.status = tk.StringVar(value='使用模拟窗口，退出后清空演示记录。' if api.demo else '测试前会请你核对目标窗口和操作。')
        self.page = None
        self.nav = NAV
        self.apps, self.rows = {}, {}
        self.last_app = None
        root.title('VisionPilot    0.9.2'+('    离线演示' if api.demo else ''))
        width, height = root.winfo_screenwidth(), root.winfo_screenheight()
        scale = max(1.,float(root.tk.call('tk','scaling'))*.75)
        root.geometry(f'{min(width-60,round(scale*1100))}x{min(height-110,round(scale*700))}')
        root.minsize(min(width-60, 750), min(height-110, 490))
        root.configure(bg=BG)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.bind('<F8>', lambda e: self.stop())
        self.view = Workspace(self)
        self.safe(self.show, '我的软件')
        root.after(35, self.poll)

    @property
    def busy(self):
        return self.api.get_status()['busy']

    def write(self, message):
        self.warning = isinstance(message, Exception) or str(message).startswith(
            ('正在停止','已停止','未完成','结果待核对','请先填写'))
        self.status.set(str(message))

    def safe(self, fn, *args):
        if self.busy or self.in_tools:
            return
        try:
            fn(*args)
        except ERRORS as exc:
            self.write(exc)

    def stop(self):
        if self.busy:
            self.api.stop()
            self.write('正在停止，请先核对目标软件的实际状态。')

    def close(self):
        if self.busy:
            self.stop()
        elif not self.in_tools:
            self.root.destroy()

    def show(self, page='我的软件'):
        page_changed = page != self.page
        if page != '设置':
            self.apps = self.api.book.apps()
            if self.current not in self.apps:
                self.current = next(iter(self.apps), None)
            self.rows = {r['id']:r for r in self.api.list_skills(self.current)}
            if self.skill not in self.rows:
                self.skill = next(iter(self.rows), None)
        self.page = page
        self.view.reset(page_changed, self.current != self.last_app)
        self.last_app = self.current

    def command(self, action, key=None):
        if action == 'stop':
            self.stop()
            return
        if self.busy or self.in_tools:
            return
        if action == 'page':
            self.safe(self.show, key)
        elif action == 'app':
            self.current = key
            self.safe(self.show, self.page)
        elif action in ('test','more') and key in self.rows:
            self.skill = key
            self.safe(self.test if action == 'test' else self.more)
        elif action == 'status':
            review(self.root, '运行状态', '当前提示', self.status.get(), '关闭')
        else:
            actions = {'explore':self.explore, 'learn':self.learn, 'add':self.add, 'logs':self.logs,
                       'import':self.install, 'export':self.export, 'tools':self.tools,
                       'trial':lambda:self.tools(True)}
            if action in actions:
                self.safe(actions[action])

    def windows(self, app=None):
        options = []
        for item in self.api.list_windows():
            target = item['target']
            try:
                identity = self.api.describe_window(target)
            except ERRORS:
                continue
            if app is None or application(*identity) == app:
                options.append((target, item['label']))
        if app and len(options) == 1:
            return options[0][0]
        if app and not options:
            raise Halt('请先打开对应软件及目标页面，再试一次。可从「添加软件」打开本机程序。')
        result = choose(self.root, '选择正在运行的窗口', options,
                        extra=self.launch if not self.api.demo and not app else None)
        return result[0] if result else None

    def launch(self):
        path = filedialog.askopenfilename(title='选择信任的本机程序', filetypes=[('应用程序','*.exe')])
        if path and messagebox.askokcancel('打开本机程序', '确认启动以下程序？\n'+path):
            self.api.open_app(path, confirmed=True)
            self.write('打开后再点「添加软件」，选择对应窗口。')

    def add(self):
        target = self.windows()
        if not target:
            return
        exe, cls, title = self.api.describe_window(target)
        key = application(exe, cls, title)
        name = prompt(self.root, '添加软件', '显示名称', initial=self.api.book.apps().get(key, exe[:-4]))
        if name:
            self.current = self.api.book.register(target, name)
            self.show()
            self.write('已添加，可开始学习功能。')

    def more(self):
        if not self.skill:
            raise Halt('请选择一个功能')
        key = self.skill
        row = self.rows[key]
        options = [('rename','更改显示名称'), ('learn','重新学习为新功能')]
        if row['source'] != '内置':
            options.append(('delete','删除这个功能'))
        choice = choose(self.root, row['name'], options)
        if choice == ['rename']:
            name = prompt(self.root, '更改显示名称', '新名称', initial=row['name'])
            if name:
                self.api.book.rename(key, name)
        elif choice == ['delete'] and messagebox.askyesno('删除功能', '确认删除「'+row['name']+'」？'):
            self.api.book.remove(key, confirmed=True)
        elif choice == ['learn']:
            self.learn()
            return
        self.show()

    def test(self):
        if not self.skill:
            raise Halt('请先学习一个功能')
        row = self.rows[self.skill]
        target = self.windows(self.current)
        if not target:
            return
        params = {}
        if row['parameters']:
            value = prompt(self.root, '测试功能', '输入本次使用的文字')
            if not value:
                return
            params['text'] = value
        plan = self.api.preview_skill(target, self.skill, params)
        scope = f"{target[2]}  ·  {row['name']}  ·  {row['source']}"
        scope += f"\n{self.current}  ·  窗口 0x{target[0]:X}"
        if review(self.root, '确认单次测试', scope,
                  plan['preview']+'\n\n请核对实际按键和控件。按 F8 可停止。', '执行一次'):
            self.api.execute_skill(plan['ticket'], confirmed=True)
            self.stage = 'test'
            self.write('正在测试，请勿操作鼠标和键盘。')

    def learn(self):
        target = self.windows(self.current)
        if not target:
            return
        options = [('manual','手动教快捷键或选择控件 · 无需联网')]
        if not self.api.demo:
            options.insert(0, ('ai','让 AI 识别一个功能 · 先预览再发送'))
        elif self.current == 'calculator.exe':
            options.insert(0, ('sample','示例 · 学习计算器清零（模拟，无模型）'))
        choice = choose(self.root, '学习新功能', options)
        if not choice:
            return
        if choice == ['manual']:
            teach_ui.open_panel(self, target, self.saved)
            return
        self.target = target
        if choice == ['sample']:
            before = self.api.number
            if before == '0':
                raise Halt('示例要求读数非零。可以重启 Demo.bat，从初始值 3 开始。')
            self.candidate(dict(name='从 '+before+' 清零', suffix=target[2], exact=True,
                                methods=[dict(action='HOTKEY', sequence=[['ESC']], focus='non_edit')],
                                verify='integer', result_id='CalculatorResults', expected='0', before=before))
            return
        url, name, _ = self.credentials()
        if not url or not name:
            self.show('设置')
            self.write('请先填写视觉服务地址和模型名称，或改用手动学习。')
            return
        task = prompt(self.root, 'AI 学习', '描述一个操作和预期结果，例如“清零后显示 0”')
        if task and task.strip():
            self.api.capture(target)
            self.task = task.strip()
            self.stage = 'capture'
            self.write('正在获取目标窗口截图，尚未发送。')

    def candidate(self, lesson):
        plan = self.api.preview_lesson(self.target, **lesson)
        if review(self.root, '核对新功能', plan['name']+'  ·  '+plan['page'],
                  plan['preview'], '仅保存'):
            result = self.api.teach(plan['ticket'], confirmed=True, run=False)
            self.saved(result['id'])
        else:
            self.write('已取消，未保存或执行。')

    def saved(self, key):
        self.skill = key
        self.show()
        self.view.reveal(key)
        self.write('功能已保存。请在正确的起始页面测试。')

    def poll(self):
        try:
            if not self.in_tools:
                for kind, data in self.api.poll():
                    if kind != 'log':
                        self.finish(kind, data)
        except ERRORS as exc:
            self.write(exc)
        finally:
            if self.root.winfo_exists():
                self.root.after(35, self.poll)

    def finish(self, kind, data):
        stage, self.stage = self.stage, None
        result = self.api.get_status()['result']
        if kind == 'result' and stage == 'capture':
            image = data[0]
            vision = self.credentials()
            if review(self.root, '确认发送给视觉模型', self.target[2]+'  ·  '+self.task,
                      '将把上图、任务和控件编号发送至 '+vision[0]+
                      '\n请核对服务地址与隐私。只生成候选，不执行。', '发送并识别', image):
                self.api.learn(self.target, self.task, frame=image, vision=vision, confirmed=True)
                self.stage = 'learn'
                self.write('正在识别功能，等待模型返回。')
            else:
                self.write('已取消，未发送截图。')
        elif kind == 'result' and stage == 'learn':
            self.candidate(data[1]['lesson'])
        else:
            status = result['status']
            prefix = {'SUCCESS':'已验证', 'ALREADY_DONE':'已满足，无需重复操作',
                      'PENDING':'结果待核对，请勿重复执行', 'STOPPED':'已停止',
                      'FAILED':'未完成', 'READY':'已准备'}.get(status, '请检查结果')
            details = ''
            if self.api.demo and self.current == 'calculator.exe':
                details = '  ·  模拟读数 '+self.api.number
            self.write(prefix+' · '+result['message']+details)
            self.show()
            if kind == 'profile' and status == 'PENDING' and data[1] and not self.api.get_status()['stop_requested']:
                review(self.root, '请人工核对', '结果待确认，请勿重复点击', result['message'], '关闭', data[1])

    def install(self):
        path = filedialog.askopenfilename(title='导入本地词典', filetypes=[('VisionPilot 词典','*.vpd.json')])
        if not path:
            return
        with open(path, 'rb') as stream:
            data = stream.read(LIMIT+1)
        software = parse(data)['software'].casefold()
        target = self.windows(software)
        if not target:
            return
        plan = self.api.book.preview_import(data, target)
        summary = f"{software}  ·  绑定「{target[2]}」\n导入 {plan['count']} 项，替换已有导入 {plan['replaces']} 项。保留本机学习的功能。"
        if not plan['count']:
            review(self.root, '无需重复导入', '这些内置功能已随程序安装。', plan['preview'], '关闭')
            return
        if review(self.root, '核对来源及按键', summary, plan['preview'], '确认导入，不执行'):
            self.api.book.install(plan['ticket'], confirmed=True)
            self.current = software
            self.skill = None
            self.show()
            imported = next((k for k,r in self.rows.items() if r['source'] == '导入'), None)
            self.view.reveal(imported)
            self.write('已导入，请核对功能并逐项测试。')

    def export(self):
        options = [(r['id'], r['name']+'  ·  '+r['source']) for r in self.rows.values() if r['portable']]
        if not options:
            raise Halt('该软件暂无可移植的功能。')
        keys = choose(self.root, '选择分享的功能（可多选）', options, multiple=True)
        if not keys:
            return
        data = self.api.book.export(self.current, keys)
        summary = '请确认名称、按键、控件和读数中没有隐私信息。'
        if any(self.rows[key]['omits_anchor'] for key in keys):
            summary += ' 本机坐标将被移除，只保留快捷键或控件方法。'
        if not review(self.root, '导出前核对', summary,
                      data.decode(), '选择保存位置'):
            return
        path = filedialog.asksaveasfilename(title='保存词典', defaultextension='.vpd.json',
                   initialfile='VisionPilot.vpd.json', filetypes=[('VisionPilot 词典','*.vpd.json')])
        if path:
            if not path.lower().endswith('.vpd.json'):
                raise Halt('请使用 .vpd.json 后缀')
            Path(path).write_bytes(data)
            self.write(f'已导出 {len(keys)} 项功能。')

    def credentials(self):
        return tuple(v.get().strip() for v in self.model)

    def logs(self):
        logs = '\n'.join(row['message'] for row in self.api.get_logs())
        review(self.root, '运行日志', '本次运行的记录', logs or '暂无日志', '关闭')

    def explore(self):
        from explore_ui import open_learning
        self.in_tools=True
        try:
            open_learning(self.root,self.api,self.credentials(),self.current)
        finally:
            self.in_tools=False
            self.show()

    def tools(self, trial=False):
        self.in_tools = True
        self.root.withdraw()
        window = tk.Toplevel(self.root)
        try:
            app = self.advanced(window, self.api)
            fields = (app.url, app.name, app.key)
            for field, value in zip(fields, self.credentials()):
                field.set(value)

            def close():
                if app.busy or self.busy:
                    app.stop()
                    window.after(100, close)
                    return
                for field, var in zip(fields, self.model):
                    var.set(field.get())
                window.destroy()

            window.protocol('WM_DELETE_WINDOW', close)
            if trial:
                window.after(350, app.test)
            self.root.wait_window(window)
        finally:
            self.in_tools = False
            self.root.deiconify()
            self.show()
