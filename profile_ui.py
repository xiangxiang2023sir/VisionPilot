"""Preview a compiled workflow without touching the target desktop."""
import tkinter as tk
from tkinter import ttk, messagebox

from core import Halt
import ui_format
import ui_kit
from ui_kit import P


def steps_text(preview):
    """Preview text as (piece, tag) pairs for the read-only step list."""
    pieces=[]
    for kind,*parts in ui_format.preview_lines(preview):
        if kind=='step':
            number,action,rest=parts
            pieces+=[(number+'\t','number'),(action,'action'),(rest+'\n','rest')]
        elif kind=='method':
            pieces.append((parts[0]+'\n','method'))
        else:
            pieces.append((parts[0]+'\n','text'))
    return pieces


def open_panel(app):
    if app.busy:return
    index=app.combo.current()
    if not 0<=index<len(app.windows):
        app.notify('先刷新并选择一个目标窗口，再打开配置流程')
        return
    target=app.windows[index]
    api=app.api
    offset=len(api.get_logs())
    available=api.list_actions()
    for row in api.get_logs()[offset:]:
        app.write(row['message'])
    if not available:
        app.notify('没有有效的流程配置')
        return

    px=ui_kit.Theme(app.root).px
    hwnd,pid,title=target
    window=ui_kit.dialog(app.root,'配置流程',api.demo)
    window.resizable(True,True)
    body=tk.Frame(window,bg=P['bg'],padx=px(18),pady=px(14))
    body.pack(fill='both',expand=True)
    ui_kit.heading(body,'本地流程',f'目标   {ui_format.short(title,48)}   ·   PID {pid}   ·   0x{hwnd:X}',api.demo)

    actions=tk.Frame(body,bg=P['bg'])
    actions.pack(side='bottom',fill='x',pady=(px(10),0))
    hint='仅操作模拟窗口，按 F8 停止。不会向真实桌面发送输入。' if api.demo else '确认后将切换到目标窗口。按住 F8 停止，已发出的操作无法撤回。'
    ui_kit.text(body,hint,bg=P['bg'],fg=P['sub'],font=ui_kit.SMALL).pack(side='bottom',fill='x',pady=(px(10),0))

    pane=tk.Frame(body,bg=P['bg'])
    pane.pack(fill='both',expand=True,pady=(px(12),0))
    left=ui_kit.card(pane)
    left.pack(side='left',fill='y',padx=(0,px(12)))
    ui_kit.text(left,'选择流程',font=ui_kit.BOLD).pack(fill='x',padx=px(12),pady=(px(10),px(4)))
    listing=tk.Frame(left,bg=P['surface'])
    listing.pack(fill='both',expand=True,padx=(px(6),px(2)),pady=(0,px(8)))
    tree=ttk.Treeview(listing,show='tree',selectmode='browse',height=11)
    tree.column('#0',width=px(320),stretch=True)
    bar=ttk.Scrollbar(listing,command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    bar.pack(side='right',fill='y')
    tree.pack(side='left',fill='both',expand=True)
    tree.tag_configure('group',foreground=P['sub'],font=ui_kit.BOLD)
    tree.tag_configure('local',foreground=P['brand'])
    for number,(group,rows) in enumerate(ui_format.action_groups(available)):
        parent=tree.insert('','end',iid=f'group{number}',text=group,open=True,tags=('group',))
        for i in rows:
            tree.insert(parent,'end',iid=str(i),text=ui_format.action_name(available[i]),
                        tags=('local' if available[i]['local'] else 'builtin',))

    right=ui_kit.card(pane)
    right.pack(side='left',fill='both',expand=True)
    name=tk.StringVar()
    meta=tk.StringVar()
    ui_kit.text(right,textvariable=name,font=(ui_kit.FAMILY,12,'bold')).pack(fill='x',padx=px(14),pady=(px(12),0))
    ui_kit.text(right,textvariable=meta,fg=P['sub'],font=ui_kit.SMALL).pack(fill='x',padx=px(14),pady=(px(2),px(8)))
    row=tk.Frame(right,bg=P['surface'])
    ui_kit.text(row,'文本参数').pack(side='left')
    value=tk.StringVar(value='VisionPilot 本地测试')
    entry=ttk.Entry(row,textvariable=value)
    entry.pack(fill='x',expand=True,side='left',padx=(px(8),0))
    steps_title=ui_kit.text(right,'执行步骤',font=ui_kit.BOLD)
    steps_title.pack(fill='x',padx=px(14),pady=(px(8),px(4)))
    param=row
    steps=tk.Frame(right,bg=P['surface'])
    steps.pack(fill='both',expand=True,padx=(px(14),px(4)),pady=(0,px(10)))
    preview=tk.Text(steps,width=50,height=11,wrap='word',font=ui_kit.FONT,bg='#f7f9fb',fg=P['text'],
                    padx=px(10),pady=px(8),relief='flat',highlightthickness=0,state='disabled',
                    spacing1=px(3),spacing3=px(3),tabs=(px(46),),cursor='arrow')
    scroll=ttk.Scrollbar(steps,command=preview.yview)
    preview.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right',fill='y')
    preview.pack(side='left',fill='both',expand=True)
    preview.tag_configure('number',foreground=P['brand'],font=ui_kit.BOLD)
    preview.tag_configure('action',font=ui_kit.BOLD)
    preview.tag_configure('rest',foreground=P['sub'])
    preview.tag_configure('method',foreground=P['sub'],lmargin1=px(46),lmargin2=px(46))
    preview.tag_configure('error',foreground=P['err'])

    ttk.Button(actions,text='取消',command=window.destroy).pack(side='left')

    current=None
    def selected():
        chosen=tree.selection()
        if chosen and str(chosen[0]).isdigit():
            return available[int(chosen[0])]
        return None

    def refresh(*_):
        nonlocal current
        current=None
        row=selected()
        if row is None:
            forget.configure(state='disabled')
            entry.configure(state='disabled')
            go.configure(state='disabled')
            name.set('请选择左侧的一个流程')
            meta.set('')
            ui_kit.set_text(preview,'')
            return
        forget.configure(state='normal' if row['local'] else 'disabled')
        entry.configure(state='normal' if row['needs_text'] else 'disabled')
        # Only flows that type text show the parameter box.
        if row['needs_text']:
            param.pack(fill='x',padx=px(14),pady=(0,px(4)),before=steps_title)
        else:
            param.pack_forget()
        name.set(ui_format.action_name(row))
        source='本机示教' if row['local'] else '内置配置'
        try:
            current=api.preview(target,row['id'],value.get() if row['needs_text'] else '')
            meta.set(f"{row['app']}   ·   界面 {current['page']}   ·   共 {current['steps']} 步   ·   {source}")
            ui_kit.set_text(preview,'',steps_text(current['preview']))
            go.configure(state='normal')
        except (Halt,ValueError) as exc:
            meta.set(f"{row['app']}   ·   {source}   ·   无法预览")
            ui_kit.set_text(preview,'',[(str(exc),'error')])
            go.configure(state='disabled')

    def run():
        if app.busy or not current:return
        if not messagebox.askokcancel('确认执行本地流程',
            f"{current['name']}\n目标窗口  {target[2][:48]}\n共 {current['steps']} 步，确认执行一次？",
            parent=window):return
        window.destroy()
        try:
            api.execute(current['ticket'],confirmed=True)
        except (Halt,ValueError,OSError) as exc:
            app.notify(str(exc))
            return
        app.profile_started(target)

    def remove():
        row=selected()
        if row is None or not row['local']:return
        label=row['label']
        if not messagebox.askyesno('删除示教',f'删除本机记录「{label}」？',parent=window):return
        try:api.delete_lesson(row['id'],confirmed=True)
        except (OSError,Halt,ValueError) as exc:
            messagebox.showerror('删除失败',str(exc),parent=window)
            return
        window.destroy()
        app.notify('已删除 '+label)
    forget=ttk.Button(actions,text='删除示教',command=remove,style='Danger.TButton')
    forget.pack(side='left',padx=px(8))
    go=ttk.Button(actions,text='执行一次',command=run,style='Primary.TButton')
    go.pack(side='right')
    default=next((i for i,row in enumerate(available)
                  if any(title.casefold().endswith(t.casefold()) for t in row['titles'])),0)
    tree.selection_set(str(default))
    tree.focus(str(default))
    tree.see(str(default))
    tree.bind('<<TreeviewSelect>>',refresh)
    value.trace_add('write',refresh)
    refresh()
    window.bind('<Escape>',lambda e:window.destroy())
    ui_kit.place(window,app.root,800,500)
    window.grab_set()
    tree.focus_set()
