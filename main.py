"""VisionPilot Windows desktop controller."""
import os
import sys
import time
import math
import json
from dataclasses import asdict
import pilot
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from core import Halt,require,keyword
import profile_ui
import teach_ui
from trial import open_trial

class App:
    def __init__(self,root,api):
        self.api=api
        self.root=root
        if api.demo:root.bind('<F8>',lambda _:self.stop())
        root.title('VisionPilot   /   高级工具   0.8.2'+('    [离线演示]' if api.demo else ''))
        W,H=root.winfo_screenwidth(),root.winfo_screenheight()
        root.geometry(f'{min(W-65,1090)}x{min(H-125,755)}+22+25')
        root.minsize(640,455)
        root.configure(bg='#ecf1f7')
        style=ttk.Style()
        style.theme_use('clam')
        font=('Microsoft YaHei UI',10)
        style.configure('.',font=font,background='#ecf1f7',foreground='#18364d')
        style.configure('TButton',padding=(9,6),background='white')
        style.configure('Primary.TButton',background='#0f7067',foreground='white')
        style.map('Primary.TButton',background=[('active','#115a55')])
        style.configure('Stop.TButton',foreground='#a6312b')
        style.configure('TEntry',padding=5,fieldbackground='white')
        style.configure('TCombobox',padding=5)
        self.busy=False
        self.frame=self.selection=self.result_target=self.trial=None
        self.photo=None
        self.entries=[]
        self.term=tk.StringVar(value='三体')
        self.url=tk.StringVar(value='' if api.demo else os.getenv('VP_URL',''))
        self.name=tk.StringVar(value='' if api.demo else os.getenv('VP_MODEL',''))
        self.key=tk.StringVar(value='' if api.demo else os.getenv('VP_KEY',''))
        self.status=tk.StringVar(value='离线演示 · 不会操作真实桌面' if api.demo else '先运行本地自测，无需联网')
        top=tk.Frame(root,bg='#15334b',padx=14,pady=9)
        top.pack(fill='x')
        tk.Label(top,text='VisionPilot',font=('Segoe UI',15,'bold'),fg='white',bg='#15334b').pack(side='left')
        tk.Label(top,textvariable=self.status,font=font,bg='#15334b',fg='#d3f3e6').pack(side='left',padx=16)
        ttk.Button(top,text='停止  F8',style='Stop.TButton',command=self.stop).pack(side='right')
        row=self.row()
        self.button(row,'本地自测',self.test,True)
        self.button(row,'打开软件…',self.launch)
        self.button(row,'刷新窗口',self.refresh)
        self.combo=ttk.Combobox(row,state='readonly',width=23)
        self.combo.pack(side='left',fill='x',expand=True,padx=4)
        self.combo.bind('<<ComboboxSelected>>',lambda e:self.reset())
        self.button(row,'获取截图',lambda:self.begin('capture'))
        self.button(row,'配置流程…',lambda:profile_ui.open_panel(self),True)
        row=self.row()
        ttk.Label(row,text='搜索词').pack(side='left')
        text=ttk.Entry(row,textvariable=self.term,width=11)
        text.pack(side='left',padx=5,fill='x',expand=True)
        self.entries.append(text)
        self.button(row,'视觉设置',self.settings)
        self.button(row,'AI 单步预览',lambda:self.begin('preview'))
        self.button(row,'AI 自动搜索',lambda:self.begin('auto'),True)
        row=self.row()
        self.button(row,'人工示教…',lambda:teach_ui.open_panel(self),True)
        self.button(row,'移动到选点',lambda:self.begin('move'))
        self.button(row,'点击选点',lambda:self.begin('focus'))
        self.button(row,'输入搜索词',lambda:self.begin('type'))
        self.button(row,'回车',lambda:self.begin('enter'))
        self.button(row,'清空预览',self.reset)
        row=self.row()
        self.button(row,'AI 识别播放键',lambda:self.begin('identify'))
        self.button(row,'记住播放键',lambda:self.begin('remember'))
        self.button(row,'播放',lambda:self.begin('play'),True)
        self.button(row,'暂停',lambda:self.begin('pause'),True)
        self.button(row,'忘记播放键',self.forget)
        self.logbox=tk.Text(root,height=5,font=('Microsoft YaHei UI',9),bg='white',fg='#264457',
                            wrap='word',state='disabled',relief='flat',padx=9,pady=5)
        self.logbox.pack(side='bottom',fill='x',padx=12,pady=(0,10))
        self.canvas=tk.Canvas(root,bg='#172b3a',height=220,highlightthickness=0,cursor='crosshair')
        self.canvas.pack(fill='both',expand=True,padx=12,pady=9)
        self.canvas.bind('<Configure>',lambda e:self.draw())
        self.canvas.bind('<Button-1>',self.pick)
        self.refresh()
        self.write('离线演示 · 请选择模拟窗口，体验配置流程和人工示教。示教仅保存在内存。'
                   if api.demo else '选窗口后获取截图，单击预览图选点。手动操作会切换前台窗口。')
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.after(35,self.poll)

    def row(self):
        frame=ttk.Frame(self.root)
        frame.pack(fill='x',padx=10,pady=(7,0))
        return frame

    def button(self,row,label,func,primary=False):
        b=ttk.Button(row,text=label,command=func,style='Primary.TButton' if primary else 'TButton')
        b.pack(side='left',padx=2)
        if self.api.demo and label not in ('刷新窗口','获取截图','配置流程…','人工示教…','清空预览'):
            b.configure(state='disabled')
        else:
            self.entries.append(b)

    def close(self):
        self.api.stop()
        self.root.destroy()

    def stop(self):
        if self.busy:
            self.api.stop()
            self.status.set('已请求停止，丢弃后续指令')

    def reset(self):
        self.frame=self.selection=self.photo=self.result_target=None
        self.draw()

    def write(self,line):
        self.logbox.configure(state='normal')
        self.logbox.insert('end',time.strftime('%H:%M:%S')+'   '+str(line)+'\n')
        self.logbox.see('end')
        self.logbox.configure(state='disabled')

    def refresh(self):
        if self.busy:return
        self.reset()
        items=self.api.list_windows()
        self.windows=[item['target'] for item in items]
        labels=[item['label'] for item in items]
        self.combo.set('')
        self.combo['values']=labels
        matches=[i for i,t in enumerate(self.windows) if '腾讯视频' in t[2]]
        if len(matches)==1:
            self.combo.current(matches[0])
        elif len(matches)>1:
            self.write('检测到多个腾讯视频窗口，请按标记、句柄和客户区尺寸选择。')

    def launch(self):
        path=filedialog.askopenfilename(title='选择已安装且信任的程序',filetypes=[('应用程序','*.exe')])
        if not path:return
        try:
            self.api.open_app(path,confirmed=True)
            self.write('已请求启动，请等待软件打开后刷新并核对窗口。')
            self.root.after(2000,self.refresh)
        except (Halt,OSError):
            self.write('应用启动失败，请手动打开并刷新窗口。')

    def settings(self):
        dialogue=tk.Toplevel(self.root)
        dialogue.title('视觉模型 · Chat Completions 兼容接口')
        dialogue.transient(self.root)
        dialogue.grab_set()
        for title,var in [('完整地址，以 /chat/completions 结尾',self.url),
                          ('支持图片输入的模型 ID',self.name),('API Key（本机服务可留空）',self.key)]:
            ttk.Label(dialogue,text=title).pack(anchor='w',padx=18,pady=(11,3))
            ttk.Entry(dialogue,textvariable=var,width=55,show='*' if var is self.key else '').pack(fill='x',padx=18)
        ttk.Label(dialogue,text='仅本次运行有效。请核实服务地址，截图会发送到这里。').pack(pady=12,padx=15)
        ttk.Button(dialogue,text='完成',command=dialogue.destroy).pack(pady=(0,15))

    def draw(self):
        c=self.canvas
        c.delete('all')
        w,h=c.winfo_width(),c.winfo_height()
        if not self.frame:
            welcome=('离线演示 · 选择计算器或记事本\n点击「获取截图」或「配置流程」' if self.api.demo
                     else '点击「本地自测」检查鼠标和中文输入\n或选择一个窗口，点击「获取截图」')
            c.create_text(w//2,h//2,text=welcome,
                          justify='center',fill='#c6d9e6',font=('Microsoft YaHei UI',12))
            return
        if min(w,h)<5:return
        iw,ih=self.frame.rect[2:]
        self.step=max(1,math.ceil(max(iw/w,ih/h)))
        self.small=self.photo.subsample(self.step,self.step)
        self.left=(w-self.small.width())//2
        self.top=(h-self.small.height())//2
        c.create_image(self.left,self.top,image=self.small,anchor='nw')
        if self.selection:
            a,b,x,y=self.selection
            a,x=self.left+a/self.step,self.left+x/self.step
            b,y=self.top+b/self.step,self.top+y/self.step
            c.create_rectangle(a,b,x,y,outline='#ffb343',width=2)
            cx,cy=(a+x)/2,(b+y)/2
            c.create_oval(cx-7,cy-7,cx+7,cy+7,outline='#ff5748',width=3)

    def pick(self,e):
        if self.busy or not self.frame or not self.result_target:return
        x,y=(e.x-self.left)*self.step,(e.y-self.top)*self.step
        w,h=self.frame.rect[2:]
        if not (0<=x<w and 0<=y<h):return
        self.selection=(x,y,x+1,y+1)
        self.draw()
        self.write(f'选中窗口坐标 ({x}, {y})，尚未点击。')
        try:
            locator=self.api.anchor(self.result_target,self.frame,self.selection)
            self.write('locator · '+json.dumps(locator,separators=(',',':')))
        except (Halt,AttributeError):
            self.write('无法确认当前布局，未生成坐标参数')

    def test(self):
        if self.busy:return
        self.reset()
        self.prepare('test')
        self.api.begin_trial()
        try:
            self.trial,entry,self.observed=open_trial(self.root)
            self.steps=self.api.trial_steps(entry,self.observed,self.write)
            self.trial_deadline=time.monotonic()+4
            self.root.after(40,self.trial_tick)
        except (Halt,tk.TclError) as exc:
            self.finish('fail','无法打开练习窗口 · '+str(exc))

    def trial_tick(self):
        # Let Tk dispatch Map, Configure, Button, Focus and Key events between steps.
        try:
            now=time.monotonic()
            steps=self.steps
            require(not self.api.get_status()['stopping'] and not self.api.stop_pressed(),'用户停止')
            require(self.trial.winfo_exists(),'练习窗口已关闭')
            if now>=self.trial_deadline:
                detail=steps.stage
                if steps.stage=='焦点确认':
                    detail+=' · '+('收到点击但焦点未就绪' if steps.observed['focus'] else '输入框未收到点击')
                raise Halt(f'本地自测超时 · {detail}')
            if steps.stage=='布局':
                if self.trial.winfo_viewable() and self.trial.winfo_width()>1 and self.trial.winfo_height()>1:
                    hwnd,bounds=self.api.trial_bounds(self.trial.winfo_id())
                    if hwnd and steps.stable(bounds):
                        self.trial.lift()
                        self.target=self.api.activate_trial(hwnd)
                        steps.stage='激活'
                        self.trial_deadline=now+2
                        self.write(f'本地测试 · 客户区与输入框 {steps.geometry}')
            elif steps.stage=='激活':
                if self.api.arm_trial():
                    steps.stage='点击'
                    steps.ready_at=now+.3
                    self.trial_deadline=now+6
            else:
                result=self.api.tick_trial(steps,now,self.trial_deadline)
                if result is not None:
                    self.finish('result',(result,{},'本地测试结束'))
                    return
            self.root.after(40,self.trial_tick)
        except (Halt,tk.TclError) as exc:
            self.finish('fail',str(exc))
        except Exception as exc:
            self.finish('fail','自测异常 · '+type(exc).__name__)

    def forget(self):
        if self.busy:return
        try:
            self.api.forget_player()
            self.reset()
            self.write('本机播放键记忆已删除')
        except (OSError,Halt):
            self.write('无法删除本机播放键记忆，请检查本机应用数据目录')

    def begin(self,mode):
        if self.busy:return
        try:
            i=self.combo.current()
            require(0<=i<len(self.windows),'请打开并选择目标窗口')
            target=self.windows[i]
            term=keyword(self.term.get()) if mode in ('type','preview','auto') else ''
            model=None
            if mode=='identify':
                model=(self.url.get().strip(),self.name.get().strip(),self.key.get().strip())
                require(self.frame and target==self.result_target,'请先获取并检查播放窗口截图')
                if not messagebox.askokcancel('仅识别播放键',
                    f'将当前预览截图发送至 {model[0]}，仅建议按钮位置。\n请确认画面没有敏感信息。本次不会点击或保存记忆。'):
                    return
            elif mode in ('preview','auto'):
                model=(self.url.get().strip(),self.name.get().strip(),self.key.get().strip())
                require(self.frame and target==self.result_target,'请先获取并检查目标截图')
                desc='仅判断一步，不执行动作' if mode=='preview' else '将自动点击、输入和提交搜索，模型可能误点'
                if not messagebox.askokcancel('确认本次视觉任务',
                    f'{target[2][:90]}\n搜索词  {term}\n{desc}。\n\n当前及后续窗口客户区截图、搜索词和操作历史将发送至\n{model[0]}\n\n请确保窗口无敏感信息。运行中不要移动鼠标，按住 F8 停止。'):
                    return
            elif mode not in ('capture','play','pause'):
                require(self.frame and self.selection and self.result_target==target,'请先截图并在图中选点')
                if mode in ('type','enter'):
                    desc='输入“'+term+'”' if mode=='type' else '发送回车'
                    if not messagebox.askokcancel('确认手动输入',f'{target[2][:80]}\n确认已聚焦目标搜索框？将向当前焦点{desc}。\n选点仅用于画面复核，不会自动聚焦。'):
                        return
            self.start(mode,target,term,model,self.frame,self.selection)
        except (Halt,ValueError) as exc:
            self.write(str(exc))

    def prepare(self,mode):
        self.busy=True
        self.mode=mode
        self.status.set('演示执行中 · 本窗口按 F8 停止' if self.api.demo else '正在操作，请勿移动鼠标 · 按住 F8 停止')
        for widget in self.entries:widget.configure(state='disabled')
        self.combo.configure(state='disabled')

    def start(self,mode,target,term,model,frame,area):
        if mode=='capture':
            self.api.capture(target)
        else:
            self.api.operate(mode,target,term=term,vision=model,frame=frame,area=area,confirmed=True)
        self.target=target
        self.prepare(mode)

    def profile_started(self,target):
        self.target=target
        self.prepare('profile')

    def poll(self):
        for kind,data in self.api.poll():
            if kind=='log':self.write(data)
            else:self.finish(kind,data)
        self.root.after(35,self.poll)

    def finish(self,kind,data):
        self.busy=False
        for widget in self.entries:widget.configure(state='normal')
        self.combo.configure(state='readonly')
        cancelled=self.api.get_status()['stop_requested']
        if kind=='profile':
            outcome,frame=data
            self.reset()
            self.write(json.dumps(asdict(outcome),ensure_ascii=False))
            self.status.set(outcome.status+' · '+outcome.message)
            if outcome.status in ('READY','SUCCESS','ALREADY_DONE') or (
                    outcome.status=='PENDING' and outcome.action=='SCREENSHOT' and
                    frame is not None and not cancelled and outcome.error_code=='E3002'):
                if frame:
                    self.frame=frame
                    self.photo=tk.PhotoImage(data=frame.png(),format='png')
                    if outcome.status!='PENDING':
                        self.result_target=self.target
                    self.draw()
                self.root.lift()
            return
        if kind=='click_pending':
            self.status.set('已点击一次 · 结果待确认，勿重复点击')
            self.write('click_pending · 点击已发出，未能确认结果，请先核对状态，勿重复点击 · '+data)
            self.reset()
            return
        if kind=='playback_verified':
            self.write('playback_verified · 按钮和延时复读均通过')
            kind='result'
        if kind=='click_preview':
            frame,info,_=data
            self.write('click_preview · 已取得点击后的截图，实际结果待核实')
            kind,data='result',(frame,info,'已点击一次 · 请核对新截图，勿盲目重试')
        if self.mode=='test':
            if kind=='result':
                if not self.observed['focus'] or self.observed['result']!='三体':
                    kind,data='fail','未同时收到点击、中文和回车，请核对输入法及显示缩放'
                else:data=(data[0],{},'本地自测通过 · 点击、三体、回车')
            if self.trial and self.trial.winfo_exists():self.trial.destroy()
            self.trial=self.steps=None
            self.api.end_trial(kind=='result',data[2] if kind=='result' else data)
        if kind=='fail':
            self.status.set('已停止 · 请查看下方记录')
            self.write(data)
            self.reset()
        else:
            self.frame,p,msg=data
            self.photo=tk.PhotoImage(data=self.frame.png(),format='png')
            self.result_target=self.target
            self.selection=p.get('box_px') if p.get('action','focus') in ('focus','type','submit','enter','dismiss') else None
            self.status.set(msg)
            self.write(msg+' · '+str(self.frame.rect[2])+' × '+str(self.frame.rect[3]))
            if 'expected' in p:self.write('预期 · '+p['expected'])
            self.draw()
        if kind=='result' and self.mode!='auto':
            self.root.lift()
            self.root.focus_force()

if __name__=='__main__':
    if sys.argv[1:]==['--demo'] or os.getenv('VISIONPILOT_DEMO')=='1':
        from demo import DemoPilot
        api=DemoPilot()
    elif sys.argv[1:]:
        raise SystemExit('用法 python main.py [--demo]')
    elif sys.platform=='win32':
        api=pilot.windows()
    else:
        raise SystemExit('真实桌面需要 Windows 10/11。离线界面请运行 python main.py --demo')
    ui=tk.Tk()
    from home import Home
    Home(ui,api,App)
    ui.mainloop()
