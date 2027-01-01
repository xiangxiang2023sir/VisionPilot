"""VisionPilot Windows desktop controller."""
import os
import sys
import time
import json
from dataclasses import asdict
import pilot
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from core import Halt,require,keyword
import profile_ui
import teach_ui
import ui_format
import ui_kit
from ui_kit import P
from trial import open_trial

VERSION='0.5.1'
# Buttons that work in the offline demo. Everything else stays visible but disabled there.
DEMO_READY=('刷新窗口','获取截图','配置流程…','人工示教…','清空预览')
MODE_TEXT={'capture':'获取截图','profile':'本地流程','test':'本地自测','move':'移动到选点',
           'focus':'点击选点','type':'输入搜索词','enter':'回车','preview':'AI 单步预览',
           'auto':'AI 自动搜索','identify':'AI 识别播放键','remember':'记住播放键',
           'play':'播放','pause':'暂停'}
TIPS={'刷新窗口':'重新列出可见窗口（F5）。刷新会使旧的预览和截图失效。',
      '获取截图':'截取所选窗口的客户区，不会点击或输入。',
      '打开软件…':'用文件选择器启动已安装且信任的 .exe，稍后自动刷新窗口。',
      '配置流程…':'选择内置或示教流程，预览步骤后确认执行一次。',
      '人工示教…':'为所选窗口录入快捷键、控件或坐标，保存为本机流程。',
      '本地自测':'打开练习窗口，自动点击、输入“三体”并回车，检查是否真正收到。',
      '移动到选点':'只移动鼠标到选点，不点击。',
      '点击选点':'在选点处单击一次，随后回截复核。已发出的点击无法撤回。',
      '输入搜索词':'向当前焦点输入搜索词。请先确认焦点在目标搜索框。',
      '回车':'向当前焦点发送一次回车。',
      '清空预览':'清除截图和选点，不影响目标窗口。',
      '视觉设置':'填写 Chat Completions 兼容的视觉接口，仅本次运行有效。',
      'AI 单步预览':'把截图发给模型判断下一步，只显示建议，不执行。',
      'AI 自动搜索':'由模型逐步点击、输入并提交搜索。发送前会再次确认。',
      'AI 识别播放键':'只请求一次播放键候选位置，不点击、不保存。',
      '记住播放键':'核对新截图上的图标和时间后，在本机记住播放键位置。',
      '播放':'按记忆位置复核状态，确认暂停时才点击一次。',
      '暂停':'按记忆位置复核状态，确认播放时才点击一次。',
      '忘记播放键':'删除本机播放键记忆。'}
DEMO_TIP='离线演示不提供此功能。请用 Start.bat 在真实模式下使用。'


class App:
    def __init__(self,root,api):
        self.api=api
        self.root=root
        self.busy=self.stopping=False
        self.frame=self.selection=self.result_target=self.trial=None
        self.photo=self.small=self.small_key=self.chosen=self.mode=None
        self.zoom=self.step=1
        self.left=self.top=0
        self.entries=[]
        self.windows=[]
        self.lines=0
        self.kit=ui_kit.setup(root)
        px=self.kit.px
        if api.demo:root.bind('<F8>',lambda _:self.stop())
        root.bind('<F5>',lambda _:self.refresh())
        root.title('VisionPilot   /   Windows 视觉操作台   '+VERSION+('    [离线演示]' if api.demo else ''))
        W,H=root.winfo_screenwidth(),root.winfo_screenheight()
        width,height=min(W-65,px(1160)),min(H-125,px(780))
        root.geometry(f'{width}x{height}+{px(22)}+{px(20)}')
        root.minsize(min(width,px(820)),min(height,px(560)))
        self.term=tk.StringVar(value='三体')
        self.url=tk.StringVar(value='' if api.demo else os.getenv('VP_URL',''))
        self.name=tk.StringVar(value='' if api.demo else os.getenv('VP_MODEL',''))
        self.key=tk.StringVar(value='' if api.demo else os.getenv('VP_KEY',''))
        self.status=tk.StringVar(value='离线演示 · 不会操作真实桌面' if api.demo else '先运行本地自测，无需联网')
        self.where=tk.StringVar()
        self.model=tk.StringVar()
        self.info=tk.StringVar()
        self.pointer=tk.StringVar()
        self.jobs=tk.StringVar()
        self.last=tk.StringVar()
        self.build_header()
        if api.demo:self.build_demo_note()
        self.build_target()
        body=ttk.Frame(root)
        body.pack(fill='both',expand=True,padx=px(12),pady=(0,px(12)))
        self.build_sidebar(body)
        column=ttk.Frame(body)
        column.pack(side='left',fill='both',expand=True)
        self.build_log(column)
        self.build_preview(column)
        self.status.trace_add('write',lambda *_:self.paint_status())
        for var in (self.url,self.name,self.key):
            var.trace_add('write',lambda *_:self.paint_model())
        self.paint_model()
        self.paint_status()
        self.paint_running()
        self.refresh()
        self.write('离线演示 · 请选择模拟窗口，体验配置流程和人工示教。示教仅保存在内存。'
                   if api.demo else '选窗口后获取截图，单击预览图选点。手动操作会切换前台窗口。','info')
        root.protocol('WM_DELETE_WINDOW',self.close)
        root.after(35,self.poll)

    # ---------- layout ----------

    def build_header(self):
        px=self.kit.px
        bg=P['header']
        top=tk.Frame(self.root,bg=bg,padx=px(16),pady=px(7))
        top.pack(fill='x')
        tk.Label(top,text='VisionPilot',font=ui_kit.BRAND,fg='white',bg=bg).pack(side='left')
        tk.Label(top,text=VERSION,font=ui_kit.SMALL,fg=P['header_sub'],bg=bg).pack(
            side='left',padx=(px(6),px(12)),pady=(px(5),0))
        demo=self.api.demo
        tk.Label(top,text='离线演示' if demo else '真实模式',font=(ui_kit.FAMILY,9,'bold'),
                 bg=P['demo'] if demo else '#1d6b5b',fg=P['demo_text'] if demo else '#dcfff5',
                 padx=px(8),pady=px(1)).pack(side='left')
        self.stop_button=ttk.Button(top,text='停止  F8',style='Stop.TButton',command=self.stop)
        self.stop_button.pack(side='right')
        ui_kit.tip(self.stop_button,'本窗口按 F8 也可停止。' if demo else
                   '按住 F8 也可停止，部分笔记本需同时按 Fn。已发出的操作无法撤回。',lambda:not self.busy)
        self.spinner=ttk.Progressbar(top,mode='indeterminate',length=px(110),
                                     style='Busy.Horizontal.TProgressbar')
        self.dot=tk.Label(top,text='●',bg=bg,fg=P['header_sub'],font=(ui_kit.FAMILY,11))
        self.dot.pack(side='left',padx=(px(20),px(6)))
        tk.Label(top,textvariable=self.status,bg=bg,fg='#e3f1f8',font=ui_kit.FONT,
                 anchor='w').pack(side='left',fill='x',expand=True)

    def build_demo_note(self):
        px=self.kit.px
        note=tk.Frame(self.root,bg='#fff4d6')
        note.pack(fill='x')
        ui_kit.text(note,'离线演示：只操作模拟窗口，不会控制真实的鼠标键盘。示教只保存在内存，关闭后清空。',
                    bg='#fff4d6',fg='#6b4a00',font=ui_kit.SMALL).pack(fill='x',padx=px(16),pady=px(5))

    def build_target(self):
        px=self.kit.px
        box=ui_kit.card(self.root)
        box.pack(fill='x',padx=px(12),pady=(px(10),px(8)))
        row=tk.Frame(box,bg=P['surface'])
        row.pack(fill='x',padx=px(12),pady=(px(8),0))
        ui_kit.text(row,'目标窗口',font=ui_kit.BOLD).pack(side='left',padx=(0,px(10)))
        self.button(row,'获取截图',lambda:self.begin('capture'),'Primary').pack(side='right')
        self.button(row,'刷新窗口',self.refresh).pack(side='right',padx=px(6))
        self.button(row,'打开软件…',self.launch).pack(side='right')
        self.combo=ttk.Combobox(row,state='readonly',width=40)
        self.combo.pack(side='left',fill='x',expand=True,padx=(0,px(12)))
        self.combo.bind('<<ComboboxSelected>>',lambda e:self.choose())
        ui_kit.text(box,textvariable=self.where,fg=P['muted'],font=ui_kit.SMALL).pack(
            fill='x',padx=px(12),pady=(px(3),px(7)))

    def tab(self,book,title,demo_ready=True):
        px=self.kit.px
        outer,page=ui_kit.scroll_area(book,P['surface'],px(14),px(12))
        book.add(outer,text=title)
        if self.api.demo and not demo_ready:
            ui_kit.text(page,'离线演示不提供高级功能，按钮仅供查看。真实操作请用 Start.bat。',
                        bg=P['warn_soft'],fg=P['warn'],font=ui_kit.SMALL,wrap=px(236),
                        padx=px(8),pady=px(5)).pack(fill='x',pady=(0,px(4)))
        return page

    def section(self,page,title,note=''):
        px=self.kit.px
        ui_kit.text(page,title,font=ui_kit.BOLD).pack(fill='x',pady=(px(12),px(2)))
        if note:
            ui_kit.text(page,note,fg=P['sub'],font=ui_kit.SMALL,wrap=px(230)).pack(fill='x',pady=(0,px(6)))

    def action(self,page,label,func,title,note,style=''):
        """One everyday task: a plain title, one line of help and a large button."""
        px=self.kit.px
        ui_kit.text(page,title,font=(ui_kit.FAMILY,11,'bold')).pack(fill='x',pady=(px(14),px(2)))
        ui_kit.text(page,note,fg=P['sub'],font=ui_kit.SMALL,wrap=px(230)).pack(fill='x',pady=(0,px(7)))
        self.button(page,label,func,style).pack(fill='x',ipady=px(3))

    def buttons(self,page,items):
        px=self.kit.px
        box=tk.Frame(page,bg=P['surface'])
        box.pack(fill='x')
        box.columnconfigure((0,1),weight=1,uniform='buttons')
        for i,(label,func,style) in enumerate(items):
            wide=i==len(items)-1 and len(items)%2==1
            self.button(box,label,func,style).grid(row=i//2,column=i%2,columnspan=2 if wide else 1,
                sticky='ew',pady=px(3),padx=(0,px(3)) if i%2==0 and not wide else (px(3),0) if not wide else 0)
        return box

    def build_sidebar(self,body):
        px=self.kit.px
        book=ttk.Notebook(body)
        book.pack(side='left',fill='y',padx=(0,px(10)))
        self.book=book

        page=self.tab(book,'常用')
        self.action(page,'配置流程…',lambda:profile_ui.open_panel(self),'运行已有流程',
                    '选一个流程，先看清每一步，确认后只执行一次','Primary')
        self.action(page,'人工示教…',lambda:teach_ui.open_panel(self),'教它一个新操作',
                    '录入快捷键或选择按钮，保存后可重复使用')
        self.action(page,'本地自测',self.test,'第一次使用先自测',
                    '检查鼠标点击和中文输入是否正常，不联网')

        page=self.tab(book,'高级',False)
        self.section(page,'手动单步','先截图并在预览中单击选点，每步都会回截')
        ui_kit.text(page,'搜索词（也用于 AI 搜索）',fg=P['sub'],font=ui_kit.SMALL).pack(fill='x',pady=(0,px(3)))
        self.field(page)
        tk.Frame(page,bg=P['surface'],height=px(6)).pack()
        self.buttons(page,[('移动到选点',lambda:self.begin('move'),''),
                           ('点击选点',lambda:self.begin('focus'),''),
                           ('输入搜索词',lambda:self.begin('type'),''),
                           ('回车',lambda:self.begin('enter'),''),
                           ('清空预览',self.reset,'')])
        self.section(page,'AI 视觉','发送截图前会再次确认')
        ui_kit.text(page,textvariable=self.model,fg=P['muted'],font=ui_kit.SMALL,wrap=px(230)).pack(
            fill='x',pady=(0,px(4)))
        self.buttons(page,[('视觉设置',self.settings,''),
                           ('AI 单步预览',lambda:self.begin('preview'),''),
                           ('AI 自动搜索',lambda:self.begin('auto'),'')])
        self.section(page,'播放控制','腾讯视频播放窗口专用')
        self.buttons(page,[('AI 识别播放键',lambda:self.begin('identify'),''),
                           ('记住播放键',lambda:self.begin('remember'),''),
                           ('播放',lambda:self.begin('play'),''),
                           ('暂停',lambda:self.begin('pause'),''),
                           ('忘记播放键',self.forget,'Danger')])

    def field(self,page):
        entry=ttk.Entry(page,textvariable=self.term)
        entry.pack(fill='x')
        self.entries.append(entry)

    def build_preview(self,pane):
        px=self.kit.px
        box=ui_kit.card(pane)
        box.pack(fill='both',expand=True)
        head=tk.Frame(box,bg=P['surface'])
        head.pack(fill='x',padx=px(12),pady=(px(8),px(6)))
        ui_kit.text(head,'截图预览',font=ui_kit.BOLD).pack(side='left')
        self.view_badge=ui_kit.badge(head,'无截图')
        self.view_badge.pack(side='left',padx=px(8))
        ui_kit.text(head,textvariable=self.info,fg=P['sub'],font=ui_kit.SMALL).pack(side='left')
        ui_kit.text(head,textvariable=self.pointer,fg=P['muted'],font=ui_kit.SMALL).pack(side='right')
        self.banner=tk.Frame(box)
        self.banner_mark=tk.Frame(self.banner,width=px(4))
        self.banner_mark.pack(side='left',fill='y')
        self.banner_close=tk.Label(self.banner,text='✕',font=ui_kit.SMALL,fg=P['muted'],cursor='hand2')
        self.banner_close.pack(side='right',anchor='n',padx=px(8),pady=px(5))
        self.banner_close.bind('<Button-1>',lambda e:self.hide_banner())
        self.banner_body=tk.Frame(self.banner)
        self.banner_body.pack(side='left',fill='both',expand=True,padx=px(10),pady=px(5))
        self.banner_row=tk.Frame(self.banner_body)
        self.banner_row.pack(fill='x')
        self.banner_title=ui_kit.text(self.banner_row,font=ui_kit.BOLD)
        self.banner_title.pack(side='left',anchor='n')
        self.banner_text=ui_kit.text(self.banner_row)
        self.banner_text.pack(side='left',fill='x',expand=True,padx=(px(12),0),anchor='n')
        self.banner_detail=ui_kit.text(self.banner_body,font=ui_kit.SMALL)
        self.banner.bind('<Configure>',lambda e:self.wrap_banner(e.width))
        self.canvas=tk.Canvas(box,bg=P['canvas'],height=px(200),highlightthickness=0,cursor='arrow')
        self.canvas.pack(fill='both',expand=True,padx=px(1),pady=(0,px(1)))
        self.canvas.bind('<Configure>',lambda e:self.draw())
        self.canvas.bind('<Button-1>',self.pick)
        self.canvas.bind('<Motion>',self.hover)
        self.canvas.bind('<Leave>',lambda e:self.pointer.set(''))
        return box

    def build_log(self,pane):
        px=self.kit.px
        box=ui_kit.card(pane)
        box.pack(side='bottom',fill='x',pady=(px(10),0))
        head=tk.Frame(box,bg=P['surface'],cursor='hand2')
        head.pack(fill='x',padx=px(12),pady=px(6))
        self.log_arrow=ui_kit.text(head,'▸  运行记录',font=ui_kit.BOLD,cursor='hand2')
        self.log_arrow.pack(side='left')
        self.log_tools=tk.Frame(head,bg=P['surface'])
        ttk.Button(self.log_tools,text='复制',style='Ghost.TButton',command=self.copy_log).pack(side='left')
        ttk.Button(self.log_tools,text='清空',style='Ghost.TButton',command=self.clear_log).pack(side='left')
        ui_kit.text(self.log_tools,textvariable=self.jobs,fg=P['muted'],font=ui_kit.SMALL).pack(
            side='left',padx=px(10))
        self.log_last=ui_kit.text(head,textvariable=self.last,fg=P['muted'],font=ui_kit.SMALL,cursor='hand2')
        self.log_last.pack(side='left',fill='x',expand=True,padx=px(12))
        for w in (head,self.log_arrow,self.log_last):
            w.bind('<Button-1>',lambda e:self.toggle_log())
        self.log_frame=tk.Frame(box,bg=P['surface'])
        frame=self.log_frame
        self.logbox=tk.Text(frame,height=6,font=ui_kit.SMALL,bg=P['surface'],fg=P['text'],wrap='word',
                            state='disabled',relief='flat',padx=px(2),pady=px(2),highlightthickness=0,
                            spacing1=px(1),spacing3=px(1),cursor='arrow')
        scroll=ttk.Scrollbar(frame,command=self.logbox.yview)
        self.logbox.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y')
        self.logbox.pack(side='left',fill='both',expand=True)
        self.logbox.tag_configure('time',foreground=P['muted'])
        for name,(fg,_) in ui_kit.TONE.items():
            self.logbox.tag_configure(name,foreground=P['text'] if name=='info' else fg)
        return box

    def button(self,parent,label,func,style=''):
        b=ttk.Button(parent,text=label,command=func,style=style+'.TButton' if style else 'TButton')
        if self.api.demo and label not in DEMO_READY:
            b.configure(state='disabled')
            ui_kit.tip(b,DEMO_TIP)
        else:
            self.entries.append(b)
            if label in TIPS:
                ui_kit.tip(b,TIPS[label],lambda:not self.busy)
        return b

    # ---------- display state ----------

    def paint_status(self):
        tone='busy' if self.busy else ui_format.tone(self.status.get())
        self.dot.configure(fg={'ok':'#5fd68a','warn':'#ffc861','err':'#ff8a80',
                               'busy':'#7fb2ff'}.get(tone,P['header_sub']))

    def paint_model(self):
        self.model.set(ui_format.model_summary(self.url.get(),self.name.get(),self.key.get()))

    def paint_running(self):
        state=self.api.get_status()
        self.stop_button.configure(style='StopLive.TButton' if self.busy else 'Stop.TButton')
        if self.busy and not self.spinner.winfo_manager():
            self.spinner.pack(side='right',padx=(0,self.kit.px(14)),before=self.dot)
            self.spinner.start(20)
        elif not self.busy and self.spinner.winfo_manager():
            self.spinner.stop()
            self.spinner.pack_forget()
        self.jobs.set(f"任务 #{state['job']} · API v{state['api_version']}" if state['job'] else
                      f"API v{state['api_version']}")
        self.paint_status()
        self.paint_view()

    def paint_view(self):
        if self.busy:
            badge=('执行中','busy')
        elif not self.frame:
            badge=('无截图','info')
        elif not self.result_target:
            badge=('只读 · 待核实','warn')
        elif self.selection:
            badge=('已选点','ok')
        else:
            badge=('单击图像选点','info')
        ui_kit.paint_badge(self.view_badge,*badge)
        pickable=bool(self.frame and self.result_target and not self.busy)
        self.canvas.configure(cursor='crosshair' if pickable else 'arrow')
        if not self.frame:
            self.info.set('')
            return
        iw,ih=self.frame.rect[2:]
        parts=[f'{iw} × {ih}']
        if self.selection:
            a,b,x,y=self.selection
            parts.append(f'选点 ({(a+x)//2}, {(b+y)//2})')
        self.info.set('   ·   '.join(parts))

    def wrap_banner(self,width):
        px=self.kit.px
        self.banner_text.configure(wraplength=max(px(160),width-self.banner_title.winfo_reqwidth()-px(80)))
        self.banner_detail.configure(wraplength=max(px(200),width-px(60)))

    def show_banner(self,tone,title,message='',detail=''):
        fg,soft=ui_kit.TONE[tone]
        for w in (self.banner,self.banner_body,self.banner_row,self.banner_close):
            w.configure(bg=soft)
        self.banner_mark.configure(bg=fg)
        self.banner_title.configure(text=title,fg=fg,bg=soft)
        self.banner_text.configure(text=message,bg=soft)
        self.banner_detail.configure(text=detail,bg=soft,fg=P['sub'])
        self.banner_detail.pack_forget()
        if detail:self.banner_detail.pack(fill='x',pady=(self.kit.px(1),0))
        self.wrap_banner(self.banner.winfo_width())
        if not self.banner.winfo_manager():
            self.banner.pack(fill='x',padx=self.kit.px(12),pady=(0,self.kit.px(8)),before=self.canvas)

    def hide_banner(self):
        self.banner.pack_forget()

    def result_banner(self,origin,msg):
        size=f'截图 {self.frame.rect[2]} × {self.frame.rect[3]}'
        if origin=='click_preview':
            return ('warn','PENDING · 已点击一次',msg,
                    '点击已发出，回图不能证明目标已完成。请核对新截图，勿盲目重试。')
        if origin=='playback_verified':
            return 'ok','SUCCESS · 播放状态已复核',msg,'按钮图标和延时复读均支持目标状态。'
        title=MODE_TEXT.get(self.mode,'已完成')
        tone=ui_format.tone(msg)
        if self.mode=='capture':
            return 'ok',title+' · 已更新',size,'可在图中单击选点，或打开「配置流程…」。'
        return ('ok' if tone in ('info','busy') else tone),title,msg,size

    def notify(self,line):
        self.write(line)
        self.status.set(str(line))

    # ---------- actions ----------

    def close(self):
        self.api.stop()
        self.root.destroy()

    def stop(self):
        if self.busy:
            self.api.stop()
            self.stopping=True
            self.status.set('已请求停止，丢弃后续指令')

    def reset(self):
        self.frame=self.selection=self.photo=self.result_target=None
        self.draw()

    def write(self,line,tone=None):
        line=str(line)
        box=self.logbox
        box.configure(state='normal')
        box.insert('end',time.strftime('%H:%M:%S')+'   ','time')
        tone=tone or ui_format.tone(line)
        box.insert('end',line+'\n',tone)
        self.lines+=1
        self.last.set(f'{self.lines} 条 · 点击展开查看')
        if int(box.index('end-1c').split('.')[0])>3000:
            box.delete('1.0','1000.0')
        box.see('end')
        box.configure(state='disabled')

    def toggle_log(self):
        px=self.kit.px
        if self.log_frame.winfo_manager():
            self.log_frame.pack_forget()
            self.log_tools.pack_forget()
            self.log_last.pack(side='left',fill='x',expand=True,padx=px(12))
            self.log_arrow.configure(text='▸  运行记录')
        else:
            self.log_last.pack_forget()
            self.log_tools.pack(side='right')
            self.log_frame.pack(fill='both',expand=True,padx=(px(12),px(4)),pady=(0,px(8)))
            self.log_arrow.configure(text='▾  运行记录')
            self.logbox.see('end')

    def clear_log(self):
        self.logbox.configure(state='normal')
        self.logbox.delete('1.0','end')
        self.logbox.configure(state='disabled')
        self.lines=0
        self.last.set('')

    def copy_log(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.logbox.get('1.0','end-1c'))
        self.status.set('运行记录已复制到剪贴板')

    def choose(self):
        self.reset()
        self.show_target()

    def show_target(self):
        i=self.combo.current()
        if 0<=i<len(self.windows):
            hwnd,pid,title=self.chosen=self.windows[i]
            self.where.set(f'{title}      PID {pid}      句柄 0x{hwnd:X}')
        else:
            self.chosen=None
            self.where.set('未选择 · 在列表中选择目标窗口。同名窗口请核对句柄和客户区尺寸。' if self.windows
                           else '没有可选窗口 · 先打开目标软件，再点「刷新窗口」。')

    def refresh(self):
        if self.busy:return
        self.reset()
        items=self.api.list_windows()
        self.windows=[item['target'] for item in items]
        labels=[item['label'] for item in items]
        self.combo.set('')
        self.combo['values']=labels
        if self.chosen in self.windows:
            # The identical (HWND, PID, title) triple is the same window; keep the user's choice.
            self.combo.current(self.windows.index(self.chosen))
        else:
            matches=[i for i,t in enumerate(self.windows) if '腾讯视频' in t[2]]
            if len(matches)==1:
                self.combo.current(matches[0])
            elif len(matches)>1:
                self.write('检测到多个腾讯视频窗口，请按标记、句柄和客户区尺寸选择。')
        self.show_target()

    def launch(self):
        path=filedialog.askopenfilename(title='选择已安装且信任的程序',filetypes=[('应用程序','*.exe')])
        if not path:return
        try:
            self.api.open_app(path,confirmed=True)
            self.notify('已请求启动，请等待软件打开后刷新并核对窗口。')
            self.root.after(2000,self.refresh)
        except (Halt,OSError):
            self.notify('应用启动失败，请手动打开并刷新窗口。')

    def settings(self):
        px=self.kit.px
        dialogue=ui_kit.dialog(self.root,'视觉设置')
        body=tk.Frame(dialogue,bg=P['bg'],padx=px(20),pady=px(16))
        body.pack(fill='both',expand=True)
        ui_kit.heading(body,'视觉模型','Chat Completions 兼容接口。仅本次运行有效，不写入磁盘。')
        box=ui_kit.card(body)
        box.pack(fill='x',pady=px(12))
        for title,note,var in [('接口地址','完整地址，以 /chat/completions 结尾',self.url),
                               ('模型 ID','需支持图片输入',self.name),
                               ('API Key','本机服务可留空，不会写入日志或配置',self.key)]:
            row=tk.Frame(box,bg=P['surface'])
            row.pack(fill='x',padx=px(14),pady=(px(10),px(3)))
            ui_kit.text(row,title,font=ui_kit.BOLD).pack(side='left')
            ui_kit.text(row,note,fg=P['muted'],font=ui_kit.SMALL).pack(side='left',padx=px(10))
            ttk.Entry(box,textvariable=var,width=58,show='*' if var is self.key else '').pack(
                fill='x',padx=px(14))
        tk.Frame(box,bg=P['surface'],height=px(12)).pack()
        ui_kit.text(body,'截图会发送到上面的地址。请先核实服务方，每次发送前仍会再确认。',bg=P['bg'],
                    fg=P['warn'],font=ui_kit.SMALL).pack(fill='x')
        ttk.Button(body,text='完成',style='Primary.TButton',command=dialogue.destroy).pack(
            side='right',pady=(px(12),0))
        dialogue.bind('<Escape>',lambda e:dialogue.destroy())
        ui_kit.place(dialogue,self.root)
        dialogue.grab_set()

    def draw(self):
        c=self.canvas
        c.delete('all')
        w,h=c.winfo_width(),c.winfo_height()
        if min(w,h)<5:return
        px=self.kit.px
        if not self.frame:
            self.small=self.small_key=None
            self.draw_empty(w,h)
            self.paint_view()
            return
        iw,ih=self.frame.rect[2:]
        self.zoom,self.step=ui_format.fit(iw,ih,max(1,w-2*px(10)),max(1,h-2*px(10)))
        if not self.small_key or self.small_key[0] is not self.photo or self.small_key[1:]!=(self.zoom,self.step):
            image=self.photo
            if self.zoom>1:image=image.zoom(self.zoom)
            if self.step>1:image=image.subsample(self.step)
            self.small,self.small_key=image,(self.photo,self.zoom,self.step)
        sw,sh=self.small.width(),self.small.height()
        self.left=(w-sw)//2
        self.top=(h-sh)//2
        c.create_rectangle(self.left-2,self.top-2,self.left+sw+1,self.top+sh+1,outline=P['canvas_2'],width=2)
        c.create_image(self.left,self.top,image=self.small,anchor='nw')
        if not self.result_target and not self.busy:
            c.create_text(self.left+px(8),self.top+px(8),anchor='nw',text='只读 · 待核实截图，不能选点',
                          fill=P['mark'],font=ui_kit.BOLD)
        if self.selection:
            a,b,x,y=self.selection
            a,b=ui_format.to_canvas(a,b,self.left,self.top,self.zoom,self.step)
            x,y=ui_format.to_canvas(x,y,self.left,self.top,self.zoom,self.step)
            c.create_rectangle(a,b,x,y,outline=P['mark'],width=2)
            cx,cy=(a+x)/2,(b+y)/2
            r=px(9)
            for dx,dy in ((-1,0),(1,0),(0,-1),(0,1)):
                c.create_line(cx+dx*(r+px(2)),cy+dy*(r+px(2)),cx+dx*(r+px(9)),cy+dy*(r+px(9)),
                              fill=P['mark'],width=2)
            c.create_oval(cx-r,cy-r,cx+r,cy+r,outline=P['mark_2'],width=3)
            c.create_oval(cx-2,cy-2,cx+2,cy+2,fill=P['mark_2'],outline='')
            sx,sy=self.selection[0],self.selection[1]
            sx,sy=(sx+self.selection[2])//2,(sy+self.selection[3])//2
            label=c.create_text(cx+r+px(12),cy-r-px(6),anchor='w',text=f'({sx}, {sy})',
                                fill='white',font=ui_kit.SMALL)
            box=c.bbox(label)
            if box:
                c.create_rectangle(box[0]-px(5),box[1]-px(2),box[2]+px(5),box[3]+px(2),
                                   fill=P['canvas'],outline=P['mark'])
                c.tag_raise(label)
        self.paint_view()

    def draw_empty(self,w,h):
        c=self.canvas
        px=self.kit.px
        if self.api.demo:
            steps=('①  在上方选择「[模拟] 计算器」',
                   '②  点「获取截图」查看模拟画面，在图中单击选点',
                   '③  打开左侧「配置流程…」，预览并执行 W004')
        else:
            steps=('①  先在左侧「常用」中运行「本地自测」',
                   '②  在上方选择目标窗口，点「获取截图」',
                   '③  在截图上单击选点，或直接打开「配置流程…」')
        title=c.create_text(w//2,0,text='还没有截图',fill=P['canvas_text'],font=(ui_kit.FAMILY,13,'bold'),
                            anchor='n')
        body=c.create_text(w//2,0,text='\n'.join(steps),fill=P['canvas_sub'],font=ui_kit.FONT,
                           justify='left',anchor='n',width=max(px(200),w-px(40)))
        # Centre the whole block; drop the title when the preview is too short for both.
        (_,t1,_,t2),(_,b1,_,b2)=c.bbox(title),c.bbox(body)
        gap=px(14)
        total=(t2-t1)+gap+(b2-b1)
        if total>h-px(12):
            c.delete(title)
            c.move(body,0,max(px(6),(h-(b2-b1))//2))
        else:
            c.move(title,0,(h-total)//2)
            c.move(body,0,(h-total)//2+(t2-t1)+gap)

    def hover(self,e):
        if not self.frame:
            self.pointer.set('')
            return
        x,y=ui_format.to_image(e.x,e.y,self.left,self.top,self.zoom,self.step)
        w,h=self.frame.rect[2:]
        self.pointer.set(f'指针 ({x}, {y})' if 0<=x<w and 0<=y<h else '')

    def pick(self,e):
        if self.busy or not self.frame or not self.result_target:return
        x,y=ui_format.to_image(e.x,e.y,self.left,self.top,self.zoom,self.step)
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
            self.notify('本机播放键记忆已删除')
        except (OSError,Halt):
            self.notify('无法删除本机播放键记忆，请检查本机应用数据目录')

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
            self.status.set(str(exc))

    def prepare(self,mode):
        self.busy=True
        self.mode=mode
        self.stopping=False
        self.status.set('演示执行中 · 本窗口按 F8 停止' if self.api.demo else '正在操作，请勿移动鼠标 · 按住 F8 停止')
        for widget in self.entries:widget.configure(state='disabled')
        self.combo.configure(state='disabled')
        self.show_banner('busy','执行中 · '+MODE_TEXT.get(mode,mode),
                         '模拟执行，不会操作真实桌面。' if self.api.demo else '请勿移动鼠标或切换窗口。',
                         '本窗口按 F8 停止。' if self.api.demo else '按住 F8 停止。已发出的点击、按键或网络请求无法撤回。')
        self.paint_running()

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
        if self.busy and not self.stopping and self.api.get_status()['stop_requested']:
            self.stopping=True
            self.status.set('已请求停止，等待当前动作结束…')
        self.root.after(35,self.poll)

    def finish(self,kind,data):
        self.busy=False
        for widget in self.entries:widget.configure(state='normal')
        self.combo.configure(state='readonly')
        self.paint_running()
        cancelled=self.api.get_status()['stop_requested']
        origin=kind
        if kind=='profile':
            outcome,frame=data
            self.reset()
            self.write(json.dumps(asdict(outcome),ensure_ascii=False))
            self.status.set(outcome.status+' · '+outcome.message)
            self.show_banner(*ui_format.outcome(asdict(outcome)))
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
            self.show_banner('warn','PENDING · 已点击一次，结果待确认',data,
                             '请重新获取截图核对实际状态，不要重复点击。')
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
            self.show_banner('err',('STOPPED · ' if cancelled else 'FAILED · ')+MODE_TEXT.get(self.mode,'任务')+'未完成',
                             data,'未自动重试。若提示输入未完整送达，请先核对实际状态。')
            self.write(data)
            self.reset()
        else:
            self.frame,p,msg=data
            self.photo=tk.PhotoImage(data=self.frame.png(),format='png')
            self.result_target=self.target
            self.selection=p.get('box_px') if p.get('action','focus') in ('focus','type','submit','enter','dismiss') else None
            self.status.set(msg)
            self.show_banner(*self.result_banner(origin,msg))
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
    App(ui,api)
    ui.mainloop()
