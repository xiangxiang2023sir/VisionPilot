"""An isolated local input test, no model and no system search service."""
import tkinter as tk
from tkinter import ttk

def open_trial(parent):
    win=tk.Toplevel(parent)
    win.title('本地输入测试')
    win.geometry('500x275+80+75')
    win.configure(bg='#edf3fa')
    win.resizable(False,False)
    tk.Label(win,text='本地搜索练习',font=('Microsoft YaHei UI',17,'bold'),
             bg='#edf3fa',fg='#16324a').pack(pady=(24,5))
    tk.Label(win,text='请勿移动鼠标，按住 F8 可停止',bg='#edf3fa',fg='#465a73').pack()
    entry=ttk.Entry(win,font=('Microsoft YaHei UI',15))
    entry.pack(padx=38,fill='x',pady=20)
    label=tk.Label(win,text='等待输入…',bg='#edf3fa',fg='#086c62',font=('Microsoft YaHei UI',12))
    label.pack()
    observed={'result':None,'focus':False}
    def submit(event):
        observed['result']=entry.get()
        label.configure(text='已收到搜索词  '+entry.get())
    def focus(event):
        observed['focus']=True
    entry.bind('<Return>',submit)
    entry.bind('<Button-1>',focus)
    win.update_idletasks()
    win.lift()
    win.focus_force()
    return win,entry,observed
