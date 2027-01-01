"""Beginner desktop. UI state only. Inputs always go through the Pilot API."""
import math
import os
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from core import Halt
from dictionary import application, LIMIT, parse
import teach_ui

BG, PAPER, INK, MUTED = '#f3f6fb', '#ffffff', '#172c47', '#506681'
BLUE, SOFT, RED = '#2458ce', '#e7efff', '#b72236'
FONT = 'Microsoft YaHei UI'
ERRORS = (Halt, ValueError, OSError)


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
                     activeforeground=fg, activebackground=color, relief='flat', bd=0,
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


def review(root, title, summary, content, accept, image=None):
    box = dialog(root, title)
    accepted = False

    def approve():
        nonlocal accepted
        accepted = True
        box.destroy()

    bar = frame(box, side='bottom', fill='x', padx=20, pady=16)
    button(bar, accept, approve, BLUE, side='right')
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
    box.maxsize(root.winfo_screenwidth()-45, root.winfo_screenheight()-100)
    root.wait_window(box)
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
    box.maxsize(root.winfo_screenwidth()-50, root.winfo_screenheight()-100)
    root.wait_window(box)
    return result


class Home:
    def __init__(self, root, api, advanced):
        self.api, self.root, self.advanced = api, root, advanced
        self.current = self.skill = self.frame = self.selection = self.result_target = None
        self.stage = self.target = None
        self.in_tools = False
        self.model = [tk.StringVar(value='' if api.demo else os.getenv('VP_'+key, ''))
                      for key in ('URL', 'MODEL', 'KEY')]
        self.status = tk.StringVar(value='请选择软件和功能。测试前会请你确认。')
        root.title('VisionPilot    0.8.1'+('    离线演示' if api.demo else ''))
        width, height = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f'{min(width-60,1100)}x{min(height-110,720)}')
        root.minsize(min(width-60, 750), min(height-110, 490))
        root.configure(bg=BG)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.bind('<F8>', lambda e: self.stop())
        top = frame(root, PAPER, fill='x')
        label(top, 'VisionPilot', 15, BLUE, True, side='left', padx=22, pady=14)
        button(top, '停止   F8', self.stop, RED, side='right', padx=18)
        label(top, '离线演示 · 仅本次有效' if api.demo else '本机运行', 9, MUTED, side='right')
        self.nav = {}
        for name in ('我的软件', '词典库', '设置'):
            self.nav[name] = button(top, name, lambda n=name: self.safe(self.show, n), PAPER,
                                    side='left', padx=2)
        bottom = frame(root, PAPER, side='bottom', fill='x')
        self.notice = tk.Label(bottom, textvariable=self.status, bg=PAPER, fg=MUTED,
                               font=(FONT, 10), anchor='w', justify='left', padx=20, pady=10)
        self.notice.pack(fill='x')
        bottom.bind('<Configure>', lambda e: self.notice.configure(wraplength=max(300,e.width-50)))
        self.body = frame(root, fill='both', expand=True, padx=24, pady=18)
        self.safe(self.show, '我的软件')
        root.after(35, self.poll)

    @property
    def busy(self):
        return self.api.get_status()['busy']

    def write(self, message):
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
        self.page = page
        for child in self.body.winfo_children():
            child.destroy()
        for name, item in self.nav.items():
            item.configure(bg=SOFT if page == name else PAPER, fg=BLUE if page == name else MUTED)
        if page == '设置':
            self.settings()
            return
        apps = self.api.book.apps()
        if self.current not in apps:
            self.current = next(iter(apps), None)
        head = frame(self.body, fill='x', pady=(0, 16))
        label(head, page, 17, INK, True, side='left')
        if page == '我的软件':
            button(head, '＋ 添加软件', lambda: self.safe(self.add), side='right')
        else:
            button(head, '导入词典', lambda: self.safe(self.install), BLUE, side='right')
            button(head, '导出所选软件', lambda: self.safe(self.export), side='right', padx=8)
        panel = frame(self.body, PAPER, fill='both', expand=True)
        left = frame(panel, '#eaf0fa', side='left', fill='y')
        label(left, '软件', 10, MUTED, True, anchor='w', padx=14, pady=12)
        names = tk.Listbox(left, width=15, height=4, font=(FONT, 11), bg=left['bg'], fg=INK,
                           relief='flat', bd=0, selectbackground=BLUE, selectforeground=PAPER,
                           exportselection=False, highlightthickness=0, activestyle='none')
        names.pack(fill='both', expand=True, padx=8, pady=(0,10))
        for idx, (key, name) in enumerate(apps.items()):
            names.insert('end', '  '+name)
            if key == self.current:
                names.selection_set(idx)
                names.see(idx)
        right = frame(panel, fill='both', expand=True, padx=18, pady=16)
        bar = frame(right, fill='x', pady=(0,12))
        if page == '我的软件':
            button(bar, '＋ 学习新功能', lambda: self.safe(self.learn), side='right')
            actions = frame(right, fill='x', side='bottom', pady=(12,0))
            button(actions, '测试功能', lambda: self.safe(self.test), BLUE, side='right')
            button(actions, '更多…', lambda: self.safe(self.more), PAPER, side='right', padx=6)
            hint = label(actions, '', 9, MUTED, side='left')
        else:
            tip = label(right, '导入后需在本机测试。仅本机功能不会导出。', 9, MUTED,
                        side='bottom', fill='x', pady=(12,0))
            tip.configure(wraplength=460, justify='left')
        title = label(bar, '', 13, INK, True, side='left')
        style = ttk.Style()
        style.configure('Words.Treeview', font=(FONT, 10), rowheight=max(38, int(27*float(self.root.tk.call('tk','scaling')))),
                        background=PAPER, fieldbackground=PAPER, foreground=INK, borderwidth=0)
        style.map('Words.Treeview', background=[('selected', SOFT)], foreground=[('selected', BLUE)])
        scroll = ttk.Scrollbar(right)
        scroll.pack(side='right', fill='y')
        tree = ttk.Treeview(right, columns=('name','source','state'), show='headings',
                            selectmode='browse', style='Words.Treeview', height=4, yscrollcommand=scroll.set)
        tree.pack(fill='both', expand=True)
        scroll.configure(command=tree.yview)
        for col, name, width in (('name','功能名称',205),('source','来源',72),
                                 ('state','本机测试' if page=='我的软件' else '分享范围',105)):
            tree.heading(col, text=name, anchor='w')
            tree.column(col, width=width, minwidth=50, anchor='w')

        def select(event=None):
            if tree.selection():
                self.skill = tree.selection()[0]
                row = self.rows[self.skill]
                if page == '我的软件':
                    hint.configure(text='测试时填写文字' if row['parameters'] else '无需填写参数')

        def load(event=None):
            if not names.curselection() or self.busy:
                return
            self.current = list(apps)[names.curselection()[0]]
            self.rows = {r['id']:r for r in self.api.list_skills(self.current)}
            title.configure(text=apps[self.current][:12]+'  ·  '+str(len(self.rows))+' 项')
            tree.delete(*tree.get_children())
            for key, row in self.rows.items():
                state = '已验证' if row['verified'] else '待测试'
                if page == '词典库':
                    state = '可导出' if row['portable'] else '仅本机'
                    if row['omits_anchor']:
                        state = '不含坐标'
                tree.insert('', 'end', iid=key, values=(row['name'], row['source'], state))
            if self.skill not in self.rows:
                self.skill = next(iter(self.rows), None)
            if self.skill:
                tree.selection_set(self.skill)
                tree.see(self.skill)
                select()
            elif page == '我的软件':
                hint.configure(text='先学习一个功能')

        tree.bind('<<TreeviewSelect>>', select)
        names.bind('<<ListboxSelect>>', lambda e: self.safe(load))
        load()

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
        name = simpledialog.askstring('添加软件', '显示名称', initialvalue=self.api.book.apps().get(key, exe[:-4]))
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
            name = simpledialog.askstring('更改显示名称', '新名称', initialvalue=row['name'])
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
            value = simpledialog.askstring('测试功能', '输入本次使用的文字')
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
        task = simpledialog.askstring('AI 学习', '描述一个操作和预期结果，例如“清零后显示 0”')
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

    def settings(self):
        label(self.body, '设置', 17, INK, True, anchor='w', pady=(0,12))
        tools = frame(self.body, side='bottom', fill='x', pady=(14,0))
        button(tools, '高级工具', lambda: self.safe(self.tools), side='right')
        button(tools, '运行日志', lambda: self.safe(self.logs), side='right', padx=8)
        if not self.api.demo:
            button(tools, '本地自测', lambda: self.safe(self.tools, True), side='right')
        card = frame(self.body, PAPER, fill='both', expand=True)
        label(card, '视觉模型  ·  可选', 12, INK, True, anchor='w', padx=20, pady=(16,4))
        if self.api.demo:
            label(card, '演示模式使用模拟窗口，不连接模型，不操作电脑。', color=MUTED, anchor='w', padx=20)
            return
        label(card, '仅本次运行有效。手动学习和本地测试无需填写。', color=MUTED, anchor='w', padx=20)
        for i, name in enumerate(('完整接口地址', '模型名称', 'API Key')):
            line = frame(card, fill='x', padx=20, pady=7)
            field = label(line, name, side='left')
            field.configure(width=13)
            ttk.Entry(line, textvariable=self.model[i], show='*' if i==2 else '',
                      font=(FONT,11)).pack(fill='x', expand=True, ipady=4)
        label(card, '接口地址以 /chat/completions 结尾。', color=MUTED, anchor='w', padx=20)

    def logs(self):
        logs = '\n'.join(row['message'] for row in self.api.get_logs())
        review(self.root, '运行日志', '本次运行的记录', logs or '暂无日志', '关闭')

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
