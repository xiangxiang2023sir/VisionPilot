"""Shared Windows learning window. Tk runs on the caller's thread only."""
import os
from pathlib import Path
import queue
import re
import threading
import time
import tkinter as tk
from tkinter import filedialog,messagebox,simpledialog,ttk
from urllib.parse import urlsplit

from core import Halt,require
import exploration as ex
from vision import Model


class Practice:
    """Small deterministic page tree. No desktop, network or disk writes."""
    last_point=None
    def see(self,name='首页'):
        pages={'首页':('精选',{'电影':'nav','设置':'nav','搜索':'field','购买':'risk','影片列表':'dynamic'}),
               '电影':('电影片库',{'首页':'back','分类':'nav'}),
               '分类':('全部类型',{'返回':'back'}),
               '设置':('设置中心',{'快捷键':'nav','关闭':'back'}),
               '快捷键':('按键列表',{'返回':'back'})}
        marker,entries=pages[name]
        child=name in ('设置','快捷键')
        items={n:dict(kind=k,box=[20,i*50+10,100,i*50+42]) for i,(n,k) in enumerate(entries.items())}
        labels={n:r['box'] for n,r in items.items()}
        labels[marker]=[120,20,205,40]
        return ex.Scene('practice.exe','Dialog' if child else 'Main',name,marker,items,labels,
                        2 if child else 1,1 if child else 0,handles=frozenset([1,2] if child else [1]))

    def follow(self,scene,name,manual):
        time.sleep(.22)
        return self.see(name),'owned' if name=='设置' else 'same'

    def offer(self,*args):
        return False

    def restore(self,child,parent):
        return self.see(parent.name),dict(name='关闭' if child.window!=parent.window else '返回')


def format_map(journal):
    lines=[journal.counts()]
    pages=journal.data['pages']
    for page in pages.values():
        lines.append('【'+page['page']+'】')
        for name,row in page['items'].items():
            target=pages.get(row.get('to'),{}).get('page','')
            arrow={'owned':'弹窗','same':'换页','new':'新窗口'}.get(row.get('via'),'')
            suffix=' → '+target+'（'+arrow+'）' if target else ''
            if 'back' in row:
                suffix+='   返回方式  '+row['back']['name']
            if 'shortcut' in row:
                suffix+='   快捷键候选  '+row['shortcut']
            lines.append(f"  {name}    {row['status']}"+suffix)
    return '\n'.join(lines)


class Task:
    """Permanent cancellation and cooperative pause at safe observation boundaries."""
    def __init__(self,win,target,model,limit,depth,refresh,assist,scan_only):
        self.w,self.target,self.model=win,target,model
        self.limit,self.depth,self.refresh,self.assist,self.scan_only=limit,depth,refresh,assist,scan_only
        self.stop=threading.Event()
        self.pause=threading.Event()
        self.events,self.answers=queue.Queue(),queue.Queue()
        self.hwnd=target[0] if target else None
        self.probing=False

    def notify(self,line):
        self.events.put(('network',line))

    def test_connection(self):
        try:
            summary=self.model.probe(self.stop,self.notify)
        except Halt as exc:
            summary=str(exc)
        except Exception:
            summary='接口测试失败，请核对配置'
        self.events.put(('done','已停止' if self.stop.is_set() else summary))

    def check(self):
        require(not self.stop.is_set() and not (self.w and self.w.pressed(0x77)),'已停止，未完成的动作请先人工核对')
        if self.pause.is_set():
            self.pause.clear()
            require(self.ask('已暂停。保持目标页面不变，点继续恢复学习。',getattr(self.port,'current',self.hwnd),True),'已停止')
            if self.w:
                self.port.pointer=None

    def ask(self,text,hwnd,paused=False):
        self.events.put(('ask',text,hwnd,paused))
        while not self.stop.is_set():
            try:
                result=self.answers.get(timeout=.08)
                if self.stop.wait(.5):
                    break
                return result
            except queue.Empty:
                continue
        raise Halt('已停止')

    def work(self):
        try:
            if self.w:
                from windows_runtime import WindowsPilot
                from explore_port import Windows
                api=WindowsPilot(self.w)
                api.cancel=self.stop
                rows=api.list_windows()
                require(any(r['target']==self.target for r in rows),'目标窗口已改变')
                self.port=Windows(api,self.target,self.model,self.check,self.ask)
                self.port.assist=self.assist
                self.port.snapshot_only=self.scan_only
                self.port.notify=self.notify
                self.port.log=lambda line:self.events.put(('log',line,'正在核对页面与功能'))
                app=self.port.app
                journal=ex.Journal(app,ex.path_for(app))
                # Allow the user to park the pointer before the desktop guard arms.
                if app=='qqlive.exe':
                    self.stop.wait(.3)
                    for _ in range(27):
                        self.check()
                        require(self.w.foreground()==self.hwnd and self.w.pid(self.hwnd)==self.target[1],
                                '腾讯视频未在前台，请恢复主窗口再试')
                        require(not any(self.w.pressed(k) for k in (1,2,4)),'准备期间检测到鼠标按键，已停止')
                        self.stop.wait(.1)
                else:
                    self.stop.wait(.65)
            else:
                self.port=Practice()
                journal=ex.Journal('practice.exe',None)
            self.journal=journal
            def emit(line,counts):
                self.observed=True
                self.events.put(('log',line,counts))
            self.check()
            explorer=ex.Explorer(self.port,journal,emit,self.check,self.limit,self.depth,self.refresh)
            explorer.run(self.scan_only)
            summary='首轮清单已生成' if self.scan_only else '本轮已完成'
        except Halt as exc:
            summary=str(exc)
        except Exception as exc:
            summary='已停止，读取失败（'+type(exc).__name__+'）。请检查学习记录或视觉接口。'
        if hasattr(self,'journal') and self.journal.data.get('pages') and hasattr(self,'observed'):
            try:
                self.events.put(('log',format_map(self.journal),self.journal.counts()))
            except (KeyError,ValueError,AttributeError,TypeError):
                pass
        self.events.put(('done',summary))


def beijing(workspace):
    require(bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,62}',workspace)),
            '仅填写北京业务空间 ID，不含网址。')
    return f'https://{workspace}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/chat/completions'


def open_learning(root,api,credentials=None,preferred=None,launch_path=None):
    root.withdraw()
    box=tk.Toplevel(root)
    box.title('学习软件  ·  VisionPilot 0.9.3')
    box.configure(bg='#eff7f3')
    ratio=max(1,float(root.tk.call('tk','scaling'))*.75)
    box.geometry(f"{min(round(760*ratio),root.winfo_screenwidth()-40)}x{min(round(685*ratio),root.winfo_screenheight()-90)}")
    body=ttk.Frame(box,padding=14)
    body.pack(fill='both',expand=True)
    task=None
    targets=[]
    waiting=None
    closing=False
    demo=api.demo
    w=None if demo else api.win
    values=credentials or [os.getenv('VP_'+key,'') for key in ('URL','MODEL','KEY')]
    status=tk.StringVar(box,'先选择主窗口，播放器和弹窗留到第二轮。')
    progress=tk.StringVar(box,'先识别首页，再探索可逆导航。F7 暂停，F8 停止。')
    cloud=tk.BooleanVar(box,False)
    assist=tk.BooleanVar(box,True)
    refresh=tk.BooleanVar(box,False)
    def row():
        r=ttk.Frame(body)
        r.pack(fill='x',pady=3)
        return r
    def btn(parent,text,fn):
        b=ttk.Button(parent,text=text,command=fn)
        b.pack(side='left',padx=(0,5))
        return b
    def log(line):
        output.configure(state='normal')
        output.insert('end',line+'\n')
        output.see('end')
        output.configure(state='disabled')
    def refresh_list():
        if task:
            return
        targets.clear()
        labels=[]
        if not demo:
            for item in api.list_windows():
                target=item['target']
                try:
                    exe,cls,title=api.describe_window(target)
                    if item['label'].startswith('[播放窗口]') or not title:
                        continue
                    labels.append(exe+'   '+item['label'])
                    targets.append(target)
                except (Halt,OSError,ValueError):
                    continue
        select.configure(values=labels)
        select.set('请选择软件的主窗口' if not demo else '离线演练 · 模拟软件')
        if preferred:
            matches=[i for i,l in enumerate(labels) if l.casefold().startswith(preferred.casefold()+' ')]
            if len(matches)==1:
                select.current(matches[0])
    def selected():
        i=select.current()
        require(0<=i<len(targets),'请先刷新并选择一个主窗口。')
        return targets[i]
    def launch():
        if demo or task:
            return
        path=launch_path or filedialog.askopenfilename(parent=box,filetypes=[('应用程序','*.exe')])
        if path and messagebox.askyesno('启动软件','请核对可信程序路径\n'+str(path),parent=box):
            try:
                api.open_app(str(path),confirmed=True)
                status.set('等待主界面加载。登录请手动完成，再刷新窗口。')
                box.after(2500,refresh_list)
            except (OSError,Halt):
                status.set('未能启动，请手动打开后刷新。')
    def history():
        if task:
            return
        try:
            app=api.describe_window(selected())[0].casefold()
            log(format_map(ex.Journal(app,ex.path_for(app))))
        except (Halt,ValueError,KeyError,OSError):
            status.set('请选中已学习的软件，并检查本机记录。')
    def new_log(title):
        output.configure(state='normal')
        output.delete('1.0','end')
        output.configure(state='disabled')
        progress.set(title)
        log('—— '+title+' ——')
    def get_model():
        endpoint,model_name,key=(e.get().strip() for e in fields)
        require(not (values[2] and key==values[2] and endpoint!=values[0]),
                '切换接口后，请填入新接口专用的视觉密钥。')
        return Model(endpoint,model_name,key)
    def test_connection():
        nonlocal task
        if task or demo:
            return
        try:
            model=get_model()
            notice=('向 '+urlsplit(model.url).netloc+' 发送一张程序生成的 128×128 纯色图，用来测试 '+model.name+
                    '。不截屏、不操作软件。会调用一次模型，可能计费。')
            if not messagebox.askokcancel('测试视觉接口',notice,parent=box):
                return
            new_log('测试视觉接口')
            status.set('正在测试，请稍候。按 F8 停止等待。')
            task=Task(w,None,model,0,0,False,False,True)
            task.probing=True
            threading.Thread(target=task.test_connection,daemon=True).start()
        except (Halt,ValueError) as exc:
            status.set(str(exc) if isinstance(exc,Halt) else '请核对视觉接口地址。')
    def start(scan_only,practice=False):
        nonlocal task
        if task:
            return
        try:
            mock=demo or practice
            target=None if mock else selected()
            model=None
            if cloud.get() and not mock:
                model=get_model()
            if not mock:
                scope='只读识别，不发送点击。' if scan_only else '允许在所选软件内依次单击可核对的导航入口，并尝试返回。请勿移动鼠标。'
                notice=('本轮将把所选窗口及其子页面的完整截图发到 '+urlsplit(model.url).netloc+
                        '，最多 64 次，可能计费。请先移开敏感资料。' if model else '仅在本机读取 Windows 控件和文字。')
                if scan_only and model:
                    notice='仅发送一次所选窗口截图到 '+urlsplit(model.url).netloc+'，可能计费。请移开敏感信息。'
                if api.describe_window(target)[0].casefold()=='qqlive.exe':
                    scope=('确认后有 3 秒，请把鼠标移到腾讯视频窗口外的桌面空白处，不要点击。随后保持鼠标不动。\n'+scope)
                if refresh.get():
                    scope+='\n重新检查会复测既有入口和待复核步骤，请先恢复首页。'
                if not messagebox.askokcancel('开始前请核对',target[2]+'\n'+scope+'\n'+notice,parent=box):
                    return
            task=Task(None if mock else w,target,model,int(limit.get()),int(depth.get()),
                      refresh.get(),assist.get(),scan_only)
            status.set('学习中。可按 F7 查看进度，按 F8 停止。')
            new_log('离线演练' if mock else ('首轮识别' if scan_only else '主窗口学习'))
            if not mock:
                box.iconify()
                w.activate(target[0])
            threading.Thread(target=task.work,daemon=True).start()
        except (Halt,OSError,ValueError) as exc:
            task=None
            status.set(str(exc) if isinstance(exc,Halt) else '请检查步数、深度和接口。')
            box.deiconify()
    def pause():
        if task and not task.probing and not waiting:
            task.pause.set()
    def stop():
        if task:
            task.stop.set()
            status.set('正在停止，将忽略未完成的识别结果。')
    def close():
        nonlocal closing
        if task:
            closing=True
            stop()
        else:
            box.destroy()
    def reply(yes):
        nonlocal waiting
        if not task or task.stop.is_set() or not waiting:
            return
        hwnd,paused=waiting
        waiting=None
        helpbar.pack_forget()
        if paused and not yes:
            stop()
            return
        if w and hwnd:
            box.iconify()
            w.activate(hwnd)
        status.set('请在 20 秒内示范一次点击。' if yes and not paused else '继续学习中')
        task.answers.put(yes)
    f7=False
    def poll():
        nonlocal task,waiting,f7
        if task:
            if task.w:
                if w.pressed(0x77):
                    stop()
                down=w.pressed(0x76)
                if down and not f7:
                    pause()
                f7=down
            while task and not task.events.empty():
                kind,*data=task.events.get_nowait()
                if kind=='log':
                    log(data[0])
                    progress.set(data[1])
                elif kind=='network':
                    log(data[0])
                    if not task.stop.is_set():
                        progress.set(data[0])
                        if task.scan_only and not task.probing and not waiting:
                            box.deiconify()
                            status.set('已获取截图，可以移动鼠标。正在处理这一帧，不会点击。')
                elif kind=='ask':
                    text,hwnd,paused=data
                    waiting=(hwnd,paused)
                    box.deiconify()
                    box.lift()
                    status.set(text)
                    log(text)
                    yes.configure(text='继续' if paused else '我来示范')
                    skip.configure(text='结束' if paused else '跳过')
                    helpbar.pack(fill='x',before=output)
                elif kind=='done':
                    if task.probing:
                        progress.set('接口测试结束 · 未读取桌面')
                    elif not hasattr(task,'observed'):
                        progress.set('本轮结束 · 未生成页面记录')
                    task=waiting=None
                    helpbar.pack_forget()
                    if closing:
                        box.destroy()
                        return
                    box.deiconify()
                    box.lift()
                    status.set(data[0])
                    log(data[0])
        box.after(65,poll)
    ttk.Label(body,text='学习软件',font=('Microsoft YaHei UI',16,'bold')).pack(anchor='w')
    top=row()
    btn(top,'打开软件',launch)
    btn(top,'刷新',refresh_list)
    if not demo:
        btn(top,'查看记录',history)
    select=ttk.Combobox(body,state='readonly')
    select.pack(fill='x',pady=4)
    def preset():
        if task:
            return
        space=simpledialog.askstring('百炼北京','输入百炼北京业务空间 ID，将填入视觉接口和模型名称。',parent=box)
        if space:
            try:
                url=beijing(space.strip())
            except Halt as error:
                status.set(str(error))
                return
            for e,val in zip(fields,(url,'qwen3-vl-plus','')):
                e.delete(0,'end')
                e.insert(0,val)
            status.set('请填入视觉密钥并勾选使用视觉模型。未复用语音或问答密钥。')
    visionbar=row()
    ttk.Checkbutton(visionbar,text='使用视觉模型识别页面（上传窗口截图）',variable=cloud).pack(side='left')
    btn(visionbar,'填入百炼北京接口',preset)
    if not demo:
        btn(visionbar,'测试接口',test_connection)
    fields=[]
    for i,(title,value) in enumerate(zip(('视觉接口','模型名称','视觉密钥'),values)):
        r=row()
        ttk.Label(r,text=title,width=10).pack(side='left')
        e=ttk.Entry(r,show='*' if i==2 else '')
        e.pack(side='left',fill='x',expand=True)
        e.insert(0,value)
        fields.append(e)
    ttk.Label(body,text='填写完整 /chat/completions 地址。留在本地时，只读 Windows 控件和文字。').pack(anchor='w')
    r=row()
    ttk.Checkbutton(r,text='允许请求示范',variable=assist).pack(side='left')
    ttk.Checkbutton(r,text='重新检查已有入口',variable=refresh).pack(side='left')
    def number(title,values,index):
        ttk.Label(r,text='   '+title).pack(side='left')
        e=ttk.Combobox(r,values=values,width=3,state='readonly')
        e.current(index)
        e.pack(side='left')
        return e
    limit=number('探索数',(3,5,10,20,30),2)
    depth=number('层数',(1,2,3,4,5),2)
    r=row()
    btn(r,'首轮识别',lambda:start(True))
    btn(r,'开始 / 续学',lambda:start(False))
    btn(r,'暂停',pause)
    btn(r,'停止',stop)
    btn(r,'离线演练',lambda:start(False,True))
    ttk.Label(body,textvariable=progress,foreground='#087662').pack(anchor='w',pady=4)
    ttk.Label(body,textvariable=status,wraplength=655).pack(anchor='w',pady=4)
    helpbar=ttk.Frame(body)
    yes=btn(helpbar,'继续',lambda:reply(True))
    skip=btn(helpbar,'跳过',lambda:reply(False))
    output=tk.Text(body,height=4,wrap='char',font=('Microsoft YaHei UI',10),relief='flat',padx=8,pady=6)
    output.pack(fill='both',expand=True)
    log('启用视觉模型时可先点「测试接口」。选择首页后点「首轮识别」，检查清单后再点「开始 / 续学」。')
    box.protocol('WM_DELETE_WINDOW',close)
    box.bind('<F8>',lambda _:stop())
    try:
        refresh_list()
        poll()
        root.wait_window(box)
    finally:
        if task:
            stop()
        root.deiconify()
