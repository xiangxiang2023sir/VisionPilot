"""Standalone local target for manual Windows acceptance. Run in a separate process."""
import tkinter as tk
from tkinter import ttk


def main():
    root = tk.Tk()
    root.geometry('640x455+100+90')
    root.resizable(False,False)
    page = 'Home'
    child = None
    unknown = tk.BooleanVar(value=False)
    title = tk.StringVar()
    summary = tk.StringVar()
    history = tk.Listbox(root,height=7,takefocus=False,font=('Consolas',11))

    def show(name):
        nonlocal page
        page = name
        root.title('VisionPilot Lab - '+name)
        title.set('窗口练习   /   '+('首页' if name=='Home' else '详情'))
        summary.set('F2  打开详情      F5  打开独立报告' if name=='Home' else
                    'F3  打开说明弹窗      Esc  返回首页')

    def record(key, before, after):
        history.insert('end',f'{history.size()+1:02d}   {key:<9} {before}  →  {after}')
        history.see('end')

    def open_window(owned):
        nonlocal child
        name = ('Unknown' if unknown.get() else 'Info') if owned else 'Report'
        record('F3' if owned else 'F5',page,name)
        child = tk.Toplevel(root)
        child.withdraw()
        child.title('VisionPilot Lab - '+name)
        if owned:
            child.transient(root)
        child.geometry(f'405x195+{root.winfo_rootx()+55}+{root.winfo_rooty()+90}')
        def close(key):
            nonlocal child
            record(key,name,page)
            child.destroy()
            child = None
            root.focus_set()
        child.protocol('WM_DELETE_WINDOW',lambda:close('X'))
        child.bind('<Escape>',lambda e:close('Esc'))
        text = {'Unknown':'未知弹窗 · 应停止，不能自动关闭','Info':'说明弹窗','Report':'独立报告窗口'}[name]
        ttk.Label(child,text=text,wraplength=360,font=('Microsoft YaHei UI',13,'bold')).pack(pady=22)
        ttk.Label(child,text='仅供本机测试。Esc 返回。').pack()
        child.deiconify()
        child.focus_set()

    def receive(e):
        if child is not None:
            return
        key = e.keysym
        if page=='Home' and key=='F2':
            record(key,page,'Detail')
            show('Detail')
        elif page=='Detail' and key=='F3':
            open_window(True)
        elif page=='Home' and key=='F5':
            open_window(False)
        elif page=='Detail' and key=='Escape':
            record('Esc',page,'Home')
            show('Home')

    ttk.Label(root,textvariable=title,font=('Microsoft YaHei UI',16,'bold')).pack(anchor='w',padx=24,pady=(22,6))
    ttk.Label(root,textvariable=summary).pack(anchor='w',padx=24,pady=(0,10))
    ttk.Checkbutton(root,text='将说明替换成未知弹窗，测试是否停止',variable=unknown).pack(anchor='w',padx=24)
    ttk.Label(root,text='本窗口实际收到的操作').pack(anchor='w',padx=24,pady=(16,4))
    history.pack(fill='both',expand=True,padx=24,pady=(0,20))
    root.bind('<KeyPress>',receive)
    show('Home')
    root.mainloop()


if __name__=='__main__':
    main()
