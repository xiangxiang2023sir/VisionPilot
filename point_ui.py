"""Manual teaching. Tk stays on the owner thread. No vision endpoint or mouse hooks."""
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog,messagebox,simpledialog,ttk

from core import Halt,require
import points as pt
import point_win as native


def hotkey_stream(w,stop,keys):
    register=w.bind(w.U,'RegisterHotKey',W.BOOL,W.HWND,C.c_int,W.UINT,W.UINT)
    unregister=w.bind(w.U,'UnregisterHotKey',W.BOOL,W.HWND,C.c_int)
    peek=w.bind(w.U,'PeekMessageW',W.BOOL,C.c_void_p,W.HWND,W.UINT,W.UINT,W.UINT)
    msg=W.MSG()
    registered=[]
    try:
        for vk in keys:
            require(register(None,vk,0x4000,vk),'示教热键被占用，请换用另一组热键。')
            registered.append(vk)
        end=time.monotonic()+120
        while not stop.wait(.012) and not w.pressed(0x77):
            require(time.monotonic()<end,'等待示教超时，请重新开始')
            if peek(C.byref(msg),None,0x0312,0x0312,1):
                yield int(msg.wParam)
        raise Halt('已停止示教')
    finally:
        for vk in registered:
            unregister(None,vk)


def acquire(w,target,mode,keys,stop,locate):
    meta=frame=None
    points=[]
    local=False
    total={'drag':2,'slider':2,'slide_drag':3}.get(mode,1)
    stream=hotkey_stream(w,stop,(*keys,27))
    origin=None
    active=target
    try:
        for vk in stream:
            if vk==27:
                raise Halt('已结束示教，本次未保存。已保存的指令仍在词典中。')
            if vk==keys[2]:
                require(not points and locate,'请先在词典中选择需要定位的功能')
                return ('message',test_point(w,target,*locate,True,stop))
            if vk==keys[0]:
                require(not points,'参照点须在目标之前记录，每条指令只记一次')
                local=True
            # An independently titled popup can be opened by the user after arming.
            if not points and w.foreground()!=target[0]:
                front=w.foreground()
                require(front and w.pid(front)==target[1] and w.get_window(front,w.GW_OWNER)==target[0]
                        and not w.player_layer(target[0],front) and bool(w.window_title(front)),
                        '请单独选择新窗口后示教。参照点和按钮须在同一窗口。')
                active=(front,target[1],w.window_title(front))
            data,p,f=native.record(w,active,stop)
            require(meta is None or (data==meta and f.rect==origin),'多点示教期间窗口改变，未保存')
            meta,origin=data,f.rect
            points.append(p)
            if len(points)==1+int(local):
                frame=f  # OCR must use the first target, never the reference or drag end.
            if len(points)==total+int(local):
                require(not stop.is_set() and not w.pressed(0x77),'已取消')
                return ('recorded',dict(meta,points=points,mode=mode,local=local),frame,active)
            w.U.MessageBeep(0xffffffff)
    finally:
        stream.close()


def read_name(frame,r):
    try:
        return native.suggestion(frame,r['points'][int(r['local'])])
    except Halt as exc:
        return '',[],str(exc)+'。可手填名称。'
    except Exception:
        return '',[],'本机文字识别未完成，请手填名称。'


def test_point(w,target,r,value,locate,stop):
    require(w.foreground()==target[0],'请先让所选窗口处于前台')
    d=w.Desktop(target,stop)
    d.arm()
    return native.run(w,d,r,value,locate)


def open_panel(root,api,preferred=None,launch_path=None):
    if api.demo:
        messagebox.showinfo('人工示教','请从真实电脑模式进入人工示教。模拟控制不会读取或操作桌面。',parent=root)
        return
    root.withdraw()
    box=tk.Toplevel(root)
    box.title('人工示教  ·  VisionPilot 1.0.1')
    box.configure(bg='#f3f8f6')
    u=max(1,float(root.tk.call('tk','scaling'))*.75)
    box.geometry(f"{min(round(735*u),root.winfo_screenwidth()-32)}x{min(round(580*u),root.winfo_screenheight()-85)}")
    panel=tk.Frame(box,bg='#f3f8f6',padx=18,pady=14)
    panel.pack(fill='both',expand=True)
    w=api.win
    targets=[]
    library=None
    events=queue.Queue()
    stop=None
    closing=False
    last_page=None
    hint=tk.StringVar(box,'先选腾讯视频首页，点「开始示教」，指向「电影」按 F6。回车保存并继续，Esc 结束。')
    desc=tk.StringVar(box)
    def row():
        line=tk.Frame(panel,bg=panel['bg'])
        line.pack(fill='x',pady=4)
        return line
    def label(line,text):
        tk.Label(line,text=text,bg=panel['bg'],fg='#395951').pack(side='left',padx=(0,6))
    def guarded(fn):
        def call(*_):
            if stop is not None:
                return
            try:
                fn()
            except (Halt,ValueError,OSError,KeyError,TypeError,RecursionError) as exc:
                hint.set(str(exc) if isinstance(exc,(Halt,ValueError)) else '未完成，请检查词典、窗口或文件权限。')
        return call
    def button(line,text,fn,main=False):
        if main:
            b=tk.Button(line,text=text,command=guarded(fn),bg='#127960',fg='white',relief='flat',
                        activebackground='#0a604e',activeforeground='white',padx=14,pady=5)
        else:
            b=ttk.Button(line,text=text,command=guarded(fn))
        b.pack(side='left',padx=(0,5))
    def combo(line,values,width):
        c=ttk.Combobox(line,state='readonly',values=values,width=width)
        c.current(0)
        c.pack(side='left',padx=(0,8))
        return c
    def target():
        i=windows.current()
        require(0<=i<len(targets),'请先刷新并选择窗口')
        return targets[i][0]
    def mode():
        return tuple(pt.MODES)[action.current()]
    def keyset():
        return (0x74,0x75,0x76) if keys.current()==0 else (0x71,0x72,0x73)
    def instructions(*_):
        a,b,c=[f'F{vk-111}' for vk in keyset()]
        op=mode()
        msg={'slider':f'{b} 依次指向 0% 端、100% 端',
             'slide_drag':f'{b} 依次指向 0% 端、100% 端、当前滑钮中心',
             'drag':f'{b} 依次指向起点、终点','key':f'{b} 标记稳定图标，保存时填写快捷键',
             'text':f'{b} 指向空白输入框边缘的固定图标或文字'}.get(op,f'指向按钮按 {b}，无需点击')
        desc.set(msg+f'   ·   回车保存并继续   ·   {c} 只定位\n'
                 f'普通按钮不用 {a}。同窗口菜单可先对「倍速」按 {a} 记参照点，再对「1.5 倍」按 {b}。')
    def reload(select=None):
        nonlocal library
        library=pt.Library()
        tree.delete(*tree.get_children())
        if windows.current()<0:
            return
        app=targets[windows.current()][1]
        for k,r in library.rows.items():
            if r['app']==app:
                tree.insert('', 'end',iid=k,values=(r['name'],r['page'],pt.MODES[r['mode']],
                        ' → '.join('%d,%d'%tuple(p['xy']) for p in r['points'])))
        if select and tree.exists(select):
            tree.selection_set(select)
            tree.see(select)
    def refresh():
        old=targets[windows.current()][0] if 0<=windows.current()<len(targets) else None
        names=[]
        targets.clear()
        for item in api.list_windows():
            t=item['target']
            try:
                app,cls,title=api.describe_window(t)
                from dictionary import application
                app=application(app,cls,title)
            except (Halt,OSError,ValueError):
                continue
            targets.append((t,app))
            names.append(app+'   '+item['label'])
        windows.configure(values=names)
        windows.set('请选择要示教的窗口')
        wanted=(preferred or 'qqlive.exe').casefold()
        choice=next((i for i,(t,_) in enumerate(targets) if t==old),None)
        if choice is None:
            choice=next((i for i,(_,a) in enumerate(targets) if a==wanted and '[播放窗口]' not in names[i]),None)
        if choice is not None:
            windows.current(choice)
        reload()
    def launch():
        path=launch_path or filedialog.askopenfilename(parent=box,filetypes=[('应用程序','*.exe')])
        if path and messagebox.askyesno('打开软件','确认运行已安装的程序？\n'+str(path),parent=box):
            api.open_app(str(path),confirmed=True)
            box.after(2300,guarded(refresh))
    def selected():
        require(tree.selection(),'请先选择一条示教指令')
        k=tree.selection()[0]
        return k,library.rows[k]
    def edit(r,frame=None,key=None,active=None):
        nonlocal last_page
        resume=False
        dia=tk.Toplevel(box)
        dia.title('记录功能' if not key else '编辑功能')
        dia.transient(box)
        dia.resizable(False,False)
        form=ttk.Frame(dia,padding=18)
        form.pack()
        ttk.Label(form,text=r['app']+'   ·   '+pt.MODES[r['mode']]+'   ·   '+
                  ' → '.join('(%d, %d)'%tuple(p['xy']) for p in r['points'])).pack(anchor='w')
        def field(title,value):
            line=ttk.Frame(form)
            line.pack(fill='x',pady=5)
            ttk.Label(line,text=title,width=11).pack(side='left')
            ent=ttk.Entry(line,width=32)
            ent.insert(0,value)
            ent.pack(side='left',fill='x',expand=True)
            return ent
        name=field('指令名',r.get('name',''))
        default_page={'main':'首页','player':'播放器','owned':'弹窗'}.get(r['role'],'主窗口')
        if active and last_page and last_page[:2]==(active,r['role']):
            default_page=last_page[2]
        page=field('所属页面',r.get('page',default_page))
        line=ttk.Frame(form)
        line.pack(fill='x',pady=5)
        ttk.Label(line,text='窗口缩放时',width=11).pack(side='left')
        anchor=combo(line,tuple(pt.ANCHORS.values()),18)
        anchor.current(tuple(pt.ANCHORS).index(r.get('anchor','auto')))
        extra=None
        if r['mode']=='wheel':
            extra=field('滚轮 ±格数',str(r.get('option',-3)))
        if r['mode']=='key':
            extra=field('如 CTRL+F',r.get('option',''))
        auto=frame is not None and use_ocr.get()
        status='正在本机识别按钮文字…也可手填。' if auto else '本地识别已关闭，请手填名称。'
        info=tk.StringVar(dia,status if not key else '按回车保存，Esc 取消。')
        ttk.Label(form,textvariable=info,wraplength=365*u).pack(anchor='w',pady=5)
        choices=ttk.Frame(form)
        choices.pack(anchor='w')
        if not key:
            ttk.Label(form,text='回车保存并继续，下一项仍用同一动作。Esc 放弃本项并结束。').pack(anchor='w')
        def save(again=False):
            nonlocal resume,last_page
            try:
                opt=None
                if extra:
                    opt=int(extra.get()) if r['mode']=='wheel' else extra.get().strip().upper()
                word=dict(r,name=name.get().strip(),page=page.get().strip(),option=opt,
                          anchor=tuple(pt.ANCHORS)[anchor.current()])
                replace_key=key
                if not key and pt.address(word) in library.rows:
                    if not messagebox.askyesno('重新示教','已有同名指令，确认替换原位置和动作？',parent=dia):
                        return
                    replace_key=pt.address(word)
                library.save([word],remove=replace_key)
            except (Halt,ValueError,OSError) as exc:
                info.set(str(exc))
                return
            if again:
                last_page=(active,r['role'],word['page'])
                resume=True
            dia.destroy()
            reload(pt.address(word))
            hint.set('已保存「'+word['name']+'」。定位只移动鼠标，实际效果请单独测试。')
        line=ttk.Frame(form)
        line.pack(fill='x',pady=(8,0))
        if not key:
            ttk.Button(line,text='保存并继续 ↵',command=lambda:save(True)).pack(side='right')
        ttk.Button(line,text='保存' if key else '保存并结束',command=save).pack(side='right',padx=6)
        ttk.Button(line,text='取消',command=dia.destroy).pack(side='right')
        dia.bind('<Return>',lambda e:save(not key))
        dia.bind('<Escape>',lambda e:dia.destroy())
        dia.bind('<F8>',lambda e:dia.destroy())
        dia.grab_set()
        name.focus_force()
        if auto:
            out=queue.Queue()
            edited=False
            def changed(*_):
                nonlocal edited
                edited=True
            field_value=tk.StringVar(dia,name.get())
            name.configure(textvariable=field_value)
            field_value.trace_add('write',changed)
            def choose(value):
                field_value.set(value)
                name.select_range(0,'end')
                name.focus_set()
                info.set('请核对名称后保存。')
            def poll_name():
                try:
                    value,others,msg=out.get_nowait()
                except queue.Empty:
                    dia.after(100,poll_name)
                    return
                if not edited and not name.get():
                    if value:
                        choose(value)
                    info.set(msg)
                else:
                    info.set('已保留手填内容。')
                for v in others:
                    ttk.Button(choices,text=v[:12],command=lambda v=v:choose(v)).pack(side='left',padx=2)
            threading.Thread(target=lambda:out.put(read_name(frame,r)),daemon=True).start()
            dia.after(100,poll_name)
        box.wait_window(dia)
        return resume
    def run(fn,t,teaching=False):
        nonlocal stop
        require(w.pid(t[0])==t[1] and w.window_title(t[0])==t[2],'窗口已改变，请刷新')
        stop=threading.Event()
        token=stop
        box.iconify()
        w.activate(t[0])
        def work():
            try:
                if token.is_set() or (not teaching and token.wait(.35)):
                    raise Halt('已停止')
                result=fn(token)
            except Exception as exc:
                result=('message',str(exc) if isinstance(exc,(Halt,ValueError)) else '已停止 · '+type(exc).__name__)
            events.put(result)
        threading.Thread(target=work,daemon=True).start()
    def start(active=None):
        nonlocal last_page
        t=target()
        if active is None:
            last_page=None
        elif active!=t:
            require(w.pid(t[0])==t[1] and w.get_window(active[0],w.GW_OWNER)==t[0]
                    and active[1]==t[1],'弹窗已变化，请重新选择窗口')

        keys_now,selected_mode=keyset(),mode()
        locate=None
        if tree.selection():
            item=selected()[1]
            locate=(item,'50%' if item['mode'] in pt.SLIDERS else '测试')
        run(lambda token:acquire(w,t,selected_mode,keys_now,token,locate),active or t,teaching=True)
    def test(locate):
        k,r=selected()
        t=target()
        val=''
        if r['mode'] in pt.SLIDERS or (r['mode']=='text' and not locate):
            val=simpledialog.askstring('参数','输入百分比 0–100' if r['mode'] in pt.SLIDERS else '输入测试文字',
                initialvalue='50' if r['mode'] in pt.SLIDERS else '',parent=box)
            if val is None:
                return
        elif r['mode']=='text':
            val='测试'
        pt.parameter(r['mode'],val)
        if not locate and not messagebox.askokcancel('仅执行一次',r['name']+' · '+t[2]+'\n'+
                pt.describe(r)+'\n'+val+'\n确认后 2 秒内请显示面板或控制栏，随后保持鼠标不动。F8 停止。',parent=box):
            return
        def task(token):
            # Leave time to expose a hover panel or control strip.
            if token.wait(1.65):
                raise Halt('已停止')
            require(pt.Library().rows.get(k)==r,'词典已改变，请重新选择')
            return ('message',test_point(w,t,r,val,locate,token))
        hint.set('请在 2 秒内显示面板或控制栏，随后不要移动鼠标。')
        run(task,t)
    def remove():
        k,r=selected()
        if messagebox.askyesno('删除','删除「'+r['name']+'」？',parent=box):
            library.save([],remove=k)
            reload()
    def export_file():
        target()
        app=targets[windows.current()][1]
        rows=[r for r in library.rows.values() if r['app']==app]
        require(rows,'没有可导出的人工示教指令')
        if not messagebox.askokcancel('导出',f'导出 {len(rows)} 条人工指令，含坐标、名称和按钮附近的低分辨率灰度特征。请检查隐私。',parent=box):
            return
        dest=filedialog.asksaveasfilename(parent=box,initialfile=app+'.points.json',defaultextension='.json')
        if dest:
            path=Path(dest)
            require(path.name.endswith('.points.json') and not path.is_symlink(),'文件名应以 .points.json 结尾')
            path.write_bytes(pt.encode(rows))
            hint.set('已导出当前软件的示教词典。')
    def import_file():
        target()
        path=filedialog.askopenfilename(parent=box,filetypes=[('人工示教词典','*.points.json')])
        if not path:
            return
        with Path(path).open('rb') as stream:
            data=pt.decode(stream.read(pt.LIMIT+1))
        app=targets[windows.current()][1]
        require(data and all(r['app']==app for r in data.values()),'词典为空或不属于所选软件')
        preview='\n'.join(r['name']+' · '+pt.describe(r) for r in list(data.values())[:8])
        if messagebox.askokcancel('确认导入',f'{app} · 共 {len(data)} 项，预览前 8 项。只导入可信词典，先定位再执行。\n'+preview,parent=box):
            library.save(list(data.values()))
            reload()
            hint.set('已导入，请核对缩放、页面和按钮位置。')
    def close():
        nonlocal closing
        if stop:
            closing=True
            stop.set()
        else:
            box.destroy()
    def poll():
        nonlocal stop
        if stop and w.pressed(0x77):
            stop.set()
        try:
            kind,*values=events.get_nowait()
        except queue.Empty:
            pass
        else:
            cancelled=stop.is_set()
            stop=None
            if closing:
                box.destroy()
                return
            box.deiconify()
            box.lift()
            if cancelled:
                hint.set('已停止，请核对是否已发生操作。')
            elif kind=='message':
                hint.set(values[0])
            else:
                record,frame,active=values
                if edit(record,frame,active=active) and not closing and not w.pressed(0x77):
                    guarded(lambda:start(active))()
        if box.winfo_exists():
            box.after(50,poll)
    line=row()
    tk.Label(line,text='人工示教',font=('Microsoft YaHei UI',17,'bold'),fg='#143f38',bg=panel['bg']).pack(side='left')
    tk.Label(line,text='全程本地  ·  无需密钥',fg='#16765f',bg=panel['bg']).pack(side='right')
    line=row()
    windows=ttk.Combobox(line,state='readonly',width=40)
    windows.pack(side='left',fill='x',expand=True,padx=(0,6))
    windows.bind('<<ComboboxSelected>>',guarded(reload))
    button(line,'刷新',refresh)
    button(line,'打开软件',launch)
    line=row()
    label(line,'动作')
    action=combo(line,tuple(pt.MODES.values()),17)
    label(line,'热键')
    keys=combo(line,['F5 / F6 / F7','F2 / F3 / F4'],14)
    for c in (action,keys):
        c.bind('<<ComboboxSelected>>',instructions)
    use_ocr=tk.BooleanVar(box,True)
    ttk.Checkbutton(line,text='本地识别名称',variable=use_ocr).pack(side='left')
    instructions()
    tk.Label(panel,textvariable=desc,anchor='w',justify='left',bg=panel['bg'],fg='#30594f',wraplength=620*u).pack(fill='x',pady=4)
    line=row()
    button(line,'开始示教',start,True)
    button(line,'只定位',lambda:test(True))
    button(line,'执行一次',lambda:test(False))
    label(line,'Esc 结束示教   ·   F8 停止')
    line=row()
    button(line,'编辑',lambda:edit(selected()[1],key=selected()[0]))
    button(line,'删除',remove)
    button(line,'导入',import_file)
    button(line,'导出',export_file)
    tk.Label(panel,textvariable=hint,anchor='w',justify='left',wraplength=640*u,bg=panel['bg'],
             fg='#10745b',font=('Microsoft YaHei UI',10)).pack(side='bottom',fill='x',pady=8)
    tree=ttk.Treeview(panel,columns=('name','page','type','xy'),show='headings',height=6)
    for col,title,width in zip(tree['columns'],('指令','所属页面','动作','客户区坐标'),(165,110,135,210)):
        tree.heading(col,text=title)
        tree.column(col,width=int(width*u),minwidth=54)
    bar=ttk.Scrollbar(panel,command=tree.yview)
    tree.configure(yscrollcommand=bar.set)
    bar.pack(side='right',fill='y')
    tree.pack(fill='both',expand=True)
    box.protocol('WM_DELETE_WINDOW',close)
    box.bind('<F7>',lambda e:guarded(lambda:test(True))() if keys.current()==0 else None)
    box.bind('<F4>',lambda e:guarded(lambda:test(True))() if keys.current()==1 else None)
    try:
        guarded(refresh)()
        poll()
        root.wait_window(box)
    finally:
        if stop:
            stop.set()
        root.deiconify()
