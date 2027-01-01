"""Preview a compiled workflow without touching the target desktop."""
import tkinter as tk
from tkinter import ttk, messagebox

from core import Halt


def open_panel(app):
    if app.busy:return
    index=app.combo.current()
    if not 0<=index<len(app.windows):
        app.write('先刷新并选择一个目标窗口，再打开配置流程')
        return
    target=app.windows[index]
    api=app.api
    offset=len(api.get_logs())
    available=api.list_actions()
    for row in api.get_logs()[offset:]:
        app.write(row['message'])
    if not available:
        app.write('没有有效的流程配置')
        return

    window=tk.Toplevel(app.root)
    window.title('VisionPilot   /   配置流程'+('   [离线演示]' if api.demo else ''))
    window.transient(app.root)
    window.configure(bg='#ecf1f7')
    window.resizable(True,True)
    body=ttk.Frame(window,padding=18)
    body.pack(fill='both',expand=True)
    ttk.Label(body,text='本地流程',font=('Microsoft YaHei UI',14,'bold')).pack(anchor='w')
    ttk.Label(body,text=f'目标   {target[2][:36]}   ·   PID {target[1]}   ·   0x{target[0]:X}').pack(anchor='w',pady=(3,12))
    choice=ttk.Combobox(body,values=[p['label'] for p in available],state='readonly',width=47)
    choice.pack(fill='x')
    default=next((i for i,row in enumerate(available)
                  if any(target[2].casefold().endswith(t.casefold()) for t in row['titles'])),0)
    choice.current(default)
    row=ttk.Frame(body)
    row.pack(fill='x',pady=10)
    ttk.Label(row,text='文本参数').pack(side='left')
    value=tk.StringVar(value='VisionPilot 本地测试')
    entry=ttk.Entry(row,textvariable=value)
    entry.pack(fill='x',expand=True,side='left',padx=(8,0))
    pane=ttk.Frame(body)
    pane.pack(fill='both',expand=True)
    preview=tk.Text(pane,width=53,height=13,wrap='word',font=('Microsoft YaHei UI',10),
                    bg='white',fg='#18364d',padx=10,pady=8,relief='flat',state='disabled')
    scroll=ttk.Scrollbar(pane,command=preview.yview)
    preview.configure(yscrollcommand=scroll.set)
    scroll.pack(side='right',fill='y')
    preview.pack(side='left',fill='both',expand=True)
    hint='仅操作模拟窗口，按 F8 停止。不会向真实桌面发送输入。' if api.demo else '确认后将切换到目标窗口。按住 F8 停止，已发出的操作无法撤回。'
    ttk.Label(body,text=hint,
              wraplength=490).pack(anchor='w',pady=10)
    actions=ttk.Frame(body)
    actions.pack(fill='x')
    ttk.Button(actions,text='取消',command=window.destroy).pack(side='left')

    current=None
    def refresh(*_):
        nonlocal current
        current=None
        row=available[choice.current()]
        forget.configure(state='normal' if row['local'] else 'disabled')
        entry.configure(state='normal' if row['needs_text'] else 'disabled')
        try:
            current=api.preview(target,row['id'],value.get() if row['needs_text'] else '')
            message=f"界面   {current['page']}\n\n"+current['preview']
            go.configure(state='normal')
        except (Halt,ValueError) as exc:
            message=str(exc)
            go.configure(state='disabled')
        preview.configure(state='normal')
        preview.delete('1.0','end')
        preview.insert('1.0',message)
        preview.configure(state='disabled')

    def run():
        if app.busy or not current:return
        if not messagebox.askokcancel('确认执行本地流程',
            f"{current['name']}\n目标窗口  {target[2][:48]}\n共 {current['steps']} 步，确认执行一次？",
            parent=window):return
        window.destroy()
        try:
            api.execute(current['ticket'],confirmed=True)
        except (Halt,ValueError,OSError) as exc:
            app.write(str(exc))
            return
        app.profile_started(target)

    def remove():
        row=available[choice.current()]
        if not row['local']:return
        label=row['label']
        if not messagebox.askyesno('删除示教',f'删除本机记录「{label}」？',parent=window):return
        try:api.delete_lesson(row['id'],confirmed=True)
        except (OSError,Halt,ValueError) as exc:
            messagebox.showerror('删除失败',str(exc),parent=window)
            return
        window.destroy()
        app.write('已删除 '+label)
    forget=ttk.Button(actions,text='删除示教',command=remove)
    forget.pack(side='left',padx=5)
    go=ttk.Button(actions,text='执行一次',command=run,style='Primary.TButton')
    go.pack(side='right')
    choice.bind('<<ComboboxSelected>>',refresh)
    value.trace_add('write',refresh)
    refresh()
    window.grab_set()
