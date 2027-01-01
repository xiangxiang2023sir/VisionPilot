"""Local teaching dialog. No background key capture and no global hooks."""
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox

import sys
from core import Halt, require
import ui_format
import ui_kit
from ui_kit import P


def open_panel(app):
    api=app.api
    index=app.combo.current()
    if app.busy:return
    if not 0<=index<len(app.windows):
        app.notify('请先刷新并选择要示教的窗口')
        return
    target=app.windows[index]
    hwnd,pid,_=target
    try:
        exe,cls,title=api.describe_window(target)
    except (Halt,OSError) as exc:
        app.notify(str(exc))
        return

    anchor=point=None
    if app.frame and app.selection and app.result_target==target:
        try:
            anchor=api.anchor(target,app.frame,app.selection)
            point=app.frame.pos(app.selection)
        except (Halt,AttributeError):
            pass

    px=ui_kit.Theme(app.root).px
    S=P['surface']
    panel=ui_kit.dialog(app.root,'人工示教',api.demo)
    body=tk.Frame(panel,bg=P['bg'],padx=px(18),pady=px(14))
    body.pack(fill='both',expand=True)
    ui_kit.heading(body,'人工示教',f'{exe}   ·   {cls}   ·   PID {pid}   ·   0x{hwnd:X}',api.demo)

    # Buttons and the hint are packed first from the bottom so they stay visible on small screens.
    bottom=tk.Frame(body,bg=P['bg'])
    bottom.pack(side='bottom',fill='x',pady=(px(10),0))
    ttk.Button(bottom,text='取消',command=panel.destroy).pack(side='left')
    ttk.Button(bottom,text='仅保存',command=lambda:save(False),style='Primary.TButton').pack(side='right')
    ttk.Button(bottom,text='保存并测试一次',command=lambda:save(True)).pack(side='right',padx=px(8))
    hint=tk.StringVar(value='演示示教仅在本次运行中有效。' if api.demo else '需要按钮或读数时点「读取控件」。标题后缀和核验值会保存在本机。')
    note=ui_kit.text(body,textvariable=hint,bg=P['bg'],fg=P['sub'],font=ui_kit.SMALL,wrap=px(620))
    note.pack(side='bottom',fill='x',pady=(px(8),0))
    hint.trace_add('write',lambda *_:note.configure(fg=ui_kit.TONE.get(ui_format.tone(hint.get()),(P['sub'],))[0]))

    def section(title,note=''):
        box=ui_kit.card(body)
        box.pack(fill='x',pady=(px(8),0))
        head=tk.Frame(box,bg=S)
        head.pack(fill='x',padx=px(12),pady=(px(6),px(3)))
        ui_kit.text(head,title,font=ui_kit.BOLD).pack(side='left')
        if note:
            ui_kit.text(head,note,fg=P['muted'],font=ui_kit.SMALL).pack(side='left',padx=px(10))
        inner=tk.Frame(box,bg=S)
        inner.pack(fill='x',padx=px(12),pady=(0,px(8)))
        return inner
    def label(parent,text,gap=0):
        ui_kit.text(parent,text,fg=P['sub'],bg=parent['bg']).pack(side='left',padx=(gap,px(6)))
    def button(parent,text,callback):
        b=ttk.Button(parent,text=text,command=callback)
        b.pack(side='left',padx=px(3))
        return b
    def choice(parent,values,width):
        c=ttk.Combobox(parent,state='readonly',values=values,width=width)
        c.current(0)
        c.pack(side='left',padx=(0,px(6)))
        return c

    f=tk.Frame(body,bg=P['bg'])
    f.pack(fill='x',pady=(px(10),px(2)))
    label(f,'功能名称')
    name=ttk.Entry(f,width=18)
    name.pack(side='left')
    label(f,'标题后缀',px(18))
    suffix=ttk.Entry(f,width=20)
    suffix.insert(0,title.rsplit(' - ',1)[-1])
    suffix.pack(side='left',fill='x',expand=True)

    f=section('录入快捷键','点录入框后按键，每组松开再按下一组，最多 8 组')
    keys=[]
    down=set()
    shown=tk.StringVar(value='点击这里录入，最多 8 组')
    capture=ttk.Entry(f,textvariable=shown,state='readonly',width=31)
    capture.pack(side='left',fill='x',expand=True)
    def update_keys():
        shown.set(api.describe_keys(keys) or '点击这里录入，最多 8 组')
        capture.xview_moveto(1)
        summary()
    def pressed(e):
        if e.keycode in down:return 'break'
        down.add(e.keycode)
        try:
            sym=e.keysym if api.demo and sys.platform!='win32' else None
            chord=api.record_chord(keys,e.keycode,e.state,sym)
            if chord:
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

    f=section('点击方式（可选）','选择窗口按钮，或用主界面的截图选点')
    buttons=choice(f,['不使用控件'],26)
    by_point=tk.BooleanVar(value=False)
    desc=f"截图坐标 ({anchor['x']}, {anchor['y']})" if anchor else '尚未截图选点'
    ttk.Checkbutton(f,text=desc,variable=by_point,state='normal' if anchor else 'disabled').pack(side='right')

    f=section('调整优先级','配置了两种以上方式时出现，未配置的方式自动忽略')
    priority=f.master
    order=tk.Listbox(f,height=3,width=22,exportselection=False,selectmode='browse',activestyle='none',
                     bg=S,fg=P['text'],relief='flat',font=ui_kit.FONT,highlightthickness=1,
                     highlightbackground=P['border'],highlightcolor=P['brand'],
                     selectbackground=P['brand'],selectforeground='white')
    order.pack(side='left')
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
    moves=tk.Frame(f,bg=S)
    moves.pack(side='left',padx=px(6))
    for text,delta in (('上移',-1),('下移',1)):
        ttk.Button(moves,text=text,command=lambda d=delta:shift(d)).pack(fill='x',pady=px(1))
    configured=ui_kit.text(f,'',fg=P['sub'],font=ui_kit.SMALL,wrap=px(220))
    configured.pack(side='left',fill='x',expand=True,padx=px(10))

    f=section('结果核验','人工核对只回截一次，程序不会自动判定成功')
    last=f.master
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

    def summary(*_):
        have=[]
        if keys:have.append(f'快捷键 {len(keys)} 组')
        if buttons.current()>0:have.append('按钮 '+buttons.get())
        if by_point.get():have.append('截图坐标')
        configured.configure(text='已配置：'+'、'.join(have) if have else '尚未配置执行方式')
        # Ordering only matters once there is a fallback; keep the dialog short for beginners.
        if len(have)>=2 and not priority.winfo_manager():
            priority.pack(fill='x',pady=(px(8),0),before=last)
        elif len(have)<2 and priority.winfo_manager():
            priority.pack_forget()
    buttons.bind('<<ComboboxSelected>>',summary)
    by_point.trace_add('write',summary)
    summary()

    def scan():
        pending=queue.Queue()
        scan_button.configure(state='disabled')
        hint.set('正在读取当前窗口的按钮和文字控件编号…')
        def work():
            try:
                pending.put(api.list_controls(target,point))
            except Exception:
                pending.put(None)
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
            summary()
            hint.set(f'发现 {len(bs)} 个按钮、{len(ts)} 个读数。'+
                     ('已匹配截图选点，请核对后再保存。' if hit else '请在列表选择。'))
        threading.Thread(target=work,daemon=True).start()
        panel.after(60,poll)

    scan_button=button(buttons.master,'读取控件',scan)
    def save(test):
        try:
            ending=suffix.get().strip()
            selected={}
            if keys:
                selected[labels[0]]=dict(action='HOTKEY',sequence=keys.copy(),
                                         focus=('non_edit','editor')[scope.current()])
            if buttons.current()>0:
                selected[labels[1]]=dict(method='uia',id=buttons.get())
            if by_point.get():
                require(anchor and api.anchor(target,app.frame,app.selection)==anchor,
                        '窗口布局改变，请重新截图选点')
                selected[labels[2]]=anchor
            methods=[selected[k] for k in order.get(0,'end') if k in selected]
            require(methods,'请先录入快捷键或选择一种点击方式')
            if verify.current()>=2:
                require(result.current()>0 and expected.get(),'请选择读数控件并填写右侧预期值')
            plan=api.preview_lesson(target,name.get().strip(),ending,methods,
                    ('manual','selection','plain','integer')[verify.current()],result.get(),expected.get())
            action='保存并执行一次' if test else '仅保存，不执行'
            if not messagebox.askokcancel(action,f"{exe} · {plan['name']}\n\n{plan['preview']}\n\n{action}？",
                                          parent=panel):return
            if test:
                panel.grab_release()
                panel.withdraw()
            api.teach(plan['ticket'],confirmed=True,run=test)
        except (ValueError,Halt,OSError) as exc:
            if test:
                panel.deiconify()
                panel.grab_set()
            hint.set(str(exc))
            return
        panel.destroy()
        app.notify('已保存「'+plan['name']+'」，在「配置流程」中可执行或删除。')
        if test:app.profile_started(target)

    ui_kit.place(panel,app.root,720,0)
    panel.grab_set()
    name.focus_set()
