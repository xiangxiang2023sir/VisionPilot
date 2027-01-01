"""Local teaching dialog. No background key capture and no global hooks."""
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox

import hotkeys
import lessons
import profiles
from core import Halt, require
from windows_port import Probe, executable, anchor_config


def open_panel(app,win):
    index=app.combo.current()
    if app.busy:return
    if not 0<=index<len(app.windows):
        app.write('请先刷新并选择要示教的窗口')
        return
    target=app.windows[index]
    hwnd,pid,_=target
    try:
        require(win.pid(hwnd)==pid and win.visible(hwnd),'窗口已退出，请刷新')
        exe=executable(win,pid)
        cls=win.window_class(hwnd)
        title=win.window_title(hwnd)
        require(cls and title,'无法核对窗口身份')
    except (Halt,OSError) as exc:
        app.write(exc)
        return

    anchor=point=None
    if app.frame and app.selection and app.result_target==target:
        try:
            anchor=anchor_config(win,hwnd,app.frame,app.selection)
            point=app.frame.pos(app.selection)
        except (Halt,AttributeError):
            pass

    panel=tk.Toplevel(app.root)
    panel.title('VisionPilot   /   人工示教')
    panel.transient(app.root)
    panel.configure(bg='#ecf1f7')
    body=ttk.Frame(panel,padding=14)
    body.pack(fill='both',expand=True)
    def row():
        f=ttk.Frame(body)
        f.pack(fill='x',pady=3)
        return f
    def label(parent,text):
        ttk.Label(parent,text=text).pack(side='left',padx=(0,6))
    def button(parent,text,callback):
        b=ttk.Button(parent,text=text,command=callback)
        b.pack(side='left',padx=3)
        return b
    def choice(parent,values,width):
        c=ttk.Combobox(parent,state='readonly',values=values,width=width)
        c.current(0)
        c.pack(side='left',padx=(0,6))
        return c

    label(row(),f'{exe}   ·   {cls}   ·   PID {pid}')
    f=row()
    label(f,'功能名称')
    name=ttk.Entry(f,width=17)
    name.pack(side='left')
    label(f,'   标题后缀')
    suffix=ttk.Entry(f,width=20)
    suffix.insert(0,title.rsplit(' - ',1)[-1])
    suffix.pack(side='left',fill='x',expand=True)

    ttk.Separator(body).pack(fill='x',pady=6)
    label(row(),'① 录入快捷键    点下方录入框后按键，每组松开再按下一组')
    f=row()
    keys=[]
    down=set()
    shown=tk.StringVar(value='点击这里录入，最多 8 组')
    capture=ttk.Entry(f,textvariable=shown,state='readonly',width=31)
    capture.pack(side='left',fill='x',expand=True)
    def update_keys():
        shown.set(hotkeys.describe(keys) or '点击这里录入，最多 8 组')
        capture.xview_moveto(1)
    def pressed(e):
        if e.keycode in down:return 'break'
        down.add(e.keycode)
        try:
            # Windows Tk reports Alt as 0x20000. Mod1 can reflect Num Lock.
            masks={16:1,17:4,18:0x20000}
            chord=hotkeys.from_event(e.keycode,lambda k:bool(e.state & masks.get(k,0)) or win.pressed(k))
            if chord:
                hotkeys.validate(keys+[chord])
                keys.append(chord)
                update_keys()
                hint.set('请核对按键顺序。录入框不会向目标发送快捷键。')
        except ValueError as exc:
            hint.set(str(exc))
        return 'break'
    def undo():
        if keys:keys.pop()
        update_keys()
    capture.bind('<Button-1>',lambda e:capture.focus_set())
    capture.bind('<KeyPress>',pressed)
    capture.bind('<KeyRelease>',lambda e:down.discard(e.keycode))
    capture.bind('<FocusOut>',lambda e:down.clear())
    button(f,'撤回一组',undo)
    scope=choice(f,['非编辑区','多行正文'],10)

    label(row(),'② 可选的点击方式    选择窗口按钮，或勾选主界面的截图选点')
    f=row()
    buttons=choice(f,['不使用控件'],26)
    by_point=tk.BooleanVar(value=False)
    desc=f"坐标 ({anchor['x']}, {anchor['y']})" if anchor else '尚未截图选点'
    ttk.Checkbutton(f,text=desc,variable=by_point,state='normal' if anchor else 'disabled').pack(side='right')

    ttk.Separator(body).pack(fill='x',pady=6)
    label(row(),'③ 调整优先级    仅在发送前判断可用性，未配置的方式自动忽略')
    f=row()
    order=tk.Listbox(f,height=3,width=26,exportselection=False,selectmode='browse',
                     bg='white',fg='#18364d',relief='flat',selectbackground='#0f7067')
    order.pack(side='left',fill='x',expand=True)
    labels=('快捷键序列','Windows 按钮','截图坐标')
    for item in labels:order.insert('end',item)
    order.selection_set(0)
    def shift(delta):
        if not order.curselection():return
        i=order.curselection()[0]
        j=i+delta
        if 0<=j<3:
            item=order.get(i)
            order.delete(i)
            order.insert(j,item)
            order.selection_clear(0,'end')
            order.selection_set(j)
    button(f,'上移',lambda:shift(-1))
    button(f,'下移',lambda:shift(1))

    label(row(),'④ 结果核验    人工核对只回截一次，程序不会自动判定成功')
    f=row()
    verify=choice(f,['人工核对截图','正文已全选','控件文字相等','控件数字相等'],14)
    result=choice(f,['选择读数控件'],23)
    expected=ttk.Entry(f,width=12)
    expected.pack(side='left',fill='x',expand=True)
    def verification(*_):
        active=verify.current()>=2
        result.configure(state='readonly' if active else 'disabled')
        expected.configure(state='normal' if active else 'disabled')
    verify.bind('<<ComboboxSelected>>',verification)
    verification()
    hint=tk.StringVar(value='需要按钮或读数时点「读取控件」。标题后缀和核验值会保存在本机。')
    ttk.Label(body,textvariable=hint,wraplength=570).pack(anchor='w',pady=6)

    def identify():
        require(win.pid(hwnd)==pid and win.window_class(hwnd)==cls,'窗口已改变，请重新示教')

    def scan():
        pending=queue.Queue()
        scan_button.configure(state='disabled')
        hint.set('正在读取当前窗口的按钮和文字控件编号…')
        def work():
            probe=None
            try:
                identify()
                probe=Probe()
                data=probe.query(hwnd,'@catalog',identify,time.monotonic()+6)
                pending.put(lessons.catalog(data['items'],point))
            except Exception:
                pending.put(None)
            finally:
                if probe:probe.close()
        def poll():
            try:items=pending.get_nowait()
            except queue.Empty:
                panel.after(60,poll)
                return
            scan_button.configure(state='normal')
            if items is None:
                hint.set('未能读取控件，可使用快捷键或返回主界面截图选点。')
                return
            bs,ts,hit=items
            buttons['values']=['不使用控件']+bs
            buttons.current(1+bs.index(hit) if hit else 0)
            result['values']=['选择读数控件']+ts
            result.current(0)
            hint.set(f'发现 {len(bs)} 个按钮、{len(ts)} 个读数。'+
                     ('已匹配截图选点，请核对后再保存。' if hit else '请在列表选择。'))
        threading.Thread(target=work,daemon=True).start()
        panel.after(60,poll)

    scan_button=button(buttons.master,'读取控件',scan)
    def save(test):
        try:
            identify()
            ending=suffix.get().strip()
            require(ending and win.window_title(hwnd).casefold().endswith(ending.casefold()),
                    '标题后缀必须与目标窗口匹配')
            selected={}
            if keys:
                selected[labels[0]]=dict(action='HOTKEY',sequence=keys.copy(),
                                         focus=('non_edit','editor')[scope.current()])
            if buttons.current()>0:
                selected[labels[1]]=dict(method='uia',id=buttons.get())
            if by_point.get():
                require(anchor and anchor_config(win,hwnd,app.frame,app.selection)==anchor,
                        '窗口布局改变，请重新截图选点')
                selected[labels[2]]=anchor
            methods=[selected[k] for k in order.get(0,'end') if k in selected]
            require(methods,'请先录入快捷键或选择一种点击方式')
            if verify.current()>=2:
                require(result.current()>0 and expected.get(),'请选择读数控件并填写右侧预期值')
            doc=lessons.build(name.get().strip(),exe,cls,ending,methods,
                    ('manual','selection','plain','integer')[verify.current()],result.get(),expected.get())
            plan=profiles.Profile(**doc).compile('W1')
            action='保存并执行一次' if test else '仅保存，不执行'
            if not messagebox.askokcancel(action,f'{exe} · {plan.name}\n\n{plan.preview()}\n\n{action}？',
                                          parent=panel):return
            lessons.save(doc)
        except (ValueError,Halt,OSError) as exc:
            hint.set(str(exc))
            return
        panel.destroy()
        app.write('已保存「'+plan.name+'」，在「配置流程」中可执行或删除。')
        if test:app.start('profile',target,'',plan,None,None)

    bottom=row()
    button(bottom,'取消',panel.destroy)
    ttk.Button(bottom,text='保存并测试一次',command=lambda:save(True)).pack(side='right',padx=4)
    ttk.Button(bottom,text='仅保存',command=lambda:save(False),style='Primary.TButton').pack(side='right')
    panel.grab_set()
    name.focus_set()
