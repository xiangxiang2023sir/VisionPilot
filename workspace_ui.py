"""DPI-aware desktop workspace. The view only emits commands to Home."""
import math
import tkinter as tk

from ui_art import icon, landscape, plane

FONT = 'Microsoft YaHei UI'
BG, PAPER, INK, MUTED = '#f4f8f8', '#ffffff', '#162f38', '#587078'
GREEN, DARK, SOFT, BORDER = '#087e70', '#05695e', '#e5f6f1', '#dfe9e9'
RED = '#bf3946'
NAV = ('我的软件', '词典库', '设置')
APPS = {'calculator.exe':('calc','#e9efff','#536cd8'),
        'notepad.exe':('note','#e2f3ff','#287cbd'),
        'qqlive.exe':('test','#fff1d9','#bc690b')}


class Paint:
    def __init__(self, canvas, scale):
        self.c, self.s = canvas, scale

    def points(self, coords):
        return [v*self.s for pair in coords for v in pair]

    def line(self, color, width, *points, dash=None):
        self.c.create_line(*self.points(points), fill=color, width=width*self.s,
                           capstyle='round', joinstyle='round', dash=dash)

    def poly(self, color, *points):
        self.c.create_polygon(*self.points(points), fill=color, outline='')

    def dot(self, x,y,r, color, edge='', width=1):
        self.c.create_oval(*self.points(((x-r,y-r),(x+r,y+r))), fill=color or '',
                           outline=edge, width=width*self.s)

    def box(self, x,y,w,h,r, color, edge='', width=1):
        r = min(w/2,h/2,r)
        coords = []
        for i,(a,b) in enumerate(((x+w-r,y+r),(x+w-r,y+h-r),(x+r,y+h-r),(x+r,y+r))):
            for n in range(7):
                t = (i-1+n/6)*math.pi/2
                coords.append((a+r*math.cos(t),b+r*math.sin(t)))
        self.c.create_polygon(*self.points(coords), fill=color or '', outline=edge,
                              width=width*self.s, joinstyle='round')

    def text(self, x,y,value, size=14, color=INK, bold=False, anchor='w', limit=None):
        font = (FONT, -round(size*self.s), 'bold' if bold else 'normal')
        value = ' '.join(str(value).splitlines())
        if limit and len(value)*size > limit:
            # Measure with Tk so mixed Chinese and Latin names truncate at the right edge.
            def fits(s):
                return int(self.c.tk.call('font','measure',font,s)) <= limit*self.s
            if not fits(value):
                low, high = 0, len(value)
                while low+1 < high:
                    mid = (low+high)//2
                    if fits(value[:mid]+'…'):
                        low = mid
                    else:
                        high = mid
                value = value[:low]+'…'
        self.c.create_text(x*self.s,y*self.s,text=value,font=font,fill=color,anchor=anchor)


def metrics(width, height, dpi):
    # Fit a compact desktop even when Windows reports a high scaling factor.
    scale = min(max(1.,dpi), width/740, height/486)
    return scale, width/scale, height/scale


class Workspace(Paint):
    def __init__(self, home):
        self.home = home
        root = home.root
        super().__init__(tk.Canvas(root, bg=BG, highlightthickness=0, takefocus=True), 1.)
        self.c.pack(fill='both', expand=True)
        self.dpi = float(root.tk.call('tk','scaling'))*0.75
        self.hover = self.focus = self.pressed = None
        self.scheduled = False
        self.split = 0
        self.regions = {}
        self.offset = {'apps':0,'rows':0}
        self.reveal_app = True
        self.limits = {}
        self.fields = []
        self.query = tk.StringVar(master=root)
        self.query.trace_add('write', self.filter)
        home.status.trace_add('write', self.refresh)
        self.c.bind('<Configure>', self.refresh)
        self.c.bind('<Motion>', self.motion)
        self.c.bind('<Leave>', self.leave)
        self.c.bind('<ButtonPress-1>', self.press)
        self.c.bind('<ButtonRelease-1>', self.release)
        self.c.bind('<MouseWheel>', self.wheel)
        if self.c.tk.call('tk','windowingsystem') == 'x11':
            self.c.bind('<Button-4>', lambda e:self.scroll('apps' if e.x/self.s<self.split else 'rows',-1))
            self.c.bind('<Button-5>', lambda e:self.scroll('apps' if e.x/self.s<self.split else 'rows',1))
        for key in ('<Tab>','<Shift-Tab>','<Right>','<Left>','<Down>','<Up>','<Return>','<space>'):
            self.c.bind(key,self.keyboard)
        self.c.bind('<FocusOut>',self.blur)
        self.c.bind('<FocusIn>', self.refresh)
        self.c.focus_set()

    def filter(self,*_):
        self.offset['rows'] = 0
        self.refresh()

    def reset(self, page_changed, app_changed):
        self.hover = self.pressed = None
        self.c.configure(cursor='')
        if page_changed or app_changed:
            self.query.set('')
            self.focus = None
            self.offset['rows'] = 0
        if page_changed:
            self.offset = {'apps':0,'rows':0}
        if page_changed or app_changed:
            self.reveal_app = True
        self.refresh()

    def reveal(self,key):
        self.query.set('')
        if key in self.home.rows:
            self.offset['rows'] = list(self.home.rows).index(key)
        self.refresh()

    def refresh(self,*_):
        if not self.scheduled:
            self.scheduled = True
            self.c.after_idle(self.draw)

    def at(self,event):
        x,y = event.x/self.s, event.y/self.s
        for key,(a,b,w,h) in self.regions.items():
            if a <= x < a+w and b <= y < b+h:
                return key

    def motion(self,event):
        key = self.at(event)
        if key != self.hover:
            self.hover = key
            self.c.configure(cursor='hand2' if key else '')
            self.refresh()

    def leave(self,event):
        self.hover = None
        self.c.configure(cursor='')
        self.refresh()

    def press(self,event):
        self.c.focus_set()
        self.focus = None
        self.pressed = self.at(event)
        self.refresh()

    def release(self,event):
        key, self.pressed = self.pressed, None
        self.refresh()
        if key and self.at(event) == key:
            self.dispatch(key)

    def blur(self,event):
        self.focus = None
        self.refresh()

    def keyboard(self,event):
        keys = list(self.regions)
        if event.keysym in ('Return','space'):
            if self.focus in keys:
                self.dispatch(self.focus)
            return 'break'
        direction = -1 if event.keysym in ('Left','Up') or event.state & 1 else 1
        index = keys.index(self.focus)+direction if self.focus in keys else (0 if direction==1 else len(keys)-1)
        if 0 <= index < len(keys):
            self.focus = keys[index]
        elif self.fields:
            self.fields[0 if direction==1 else -1].focus_set()
        elif keys:
            self.focus = keys[index % len(keys)]
        self.refresh()
        return 'break'

    def dispatch(self,key):
        if key[0] == 'scroll':
            self.scroll(*key[1:])
        else:
            self.home.command(*key)

    def wheel(self,event):
        if self.home.page != '设置':
            self.scroll('apps' if event.x/self.s < self.split else 'rows', -1 if event.delta>0 else 1)

    def scroll(self,group,step):
        if group not in self.limits:
            return
        self.offset[group] = max(0,min(self.limits[group], self.offset[group]+step))
        self.hover = self.pressed = None
        self.refresh()

    def hit(self,key,x,y,w,h):
        self.regions[key] = x,y,w,h
        return self.hover == key or self.focus == key

    def button(self,key,x,y,w,title='',symbol=None,style='light',h=38):
        hot = self.hit(key,x,y,w,h)
        bg,fg,edge = {
            'primary':(DARK if hot else GREEN,PAPER,''),
            'light':(SOFT if hot else PAPER,GREEN if hot else INK,'#acd8cf' if hot else BORDER),
            'text':(SOFT if hot else None,GREEN if hot else MUTED,''),
            'danger':('#ffe8e9' if hot else '#fff7f7',RED,'#f3cdd0'),
            'soft':('#ccefe5' if hot else SOFT,DARK,'')
        }[style]
        if self.pressed == key:
            y += 1
        if bg:
            self.box(x,y,w,h,9,bg,edge)
        if symbol:
            icon(self,symbol,x+w/2-(len(title)*7+4 if title else 0),y+h/2,18,fg)
        if title:
            self.text(x+w/2+(12 if symbol else 0),y+h/2,title,14,fg,style=='primary','center')

    def entry(self, var, x,y,w, password=False):
        index = self.used
        self.used += 1
        if index == len(self.fields):
            entry = tk.Entry(self.c, relief='flat', bd=0, highlightthickness=0,
                             fg=INK, bg=PAPER, insertbackground=GREEN, selectbackground=GREEN)
            entry.bind('<FocusIn>',self.refresh)
            entry.bind('<FocusOut>',self.refresh)
            entry.bind('<Escape>',lambda e:self.c.focus_set())
            self.fields.append(entry)
        field = self.fields[index]
        if str(field['textvariable']) != str(var):
            field.configure(textvariable=var,show='*' if password else '')
        field.configure(font=(FONT,-round(14*self.s)))
        field.place(x=round(x*self.s),y=round((y-13)*self.s),
                    width=round(w*self.s),height=round(26*self.s))
        return field.focus_get() == field

    def draw(self):
        self.scheduled = False
        width,height = self.c.winfo_width(),self.c.winfo_height()
        if min(width,height)<100:
            return
        self.s,w,h = metrics(width,height,self.dpi)
        self.c.delete('all')
        self.used = 0
        self.regions.clear()
        self.limits.clear()
        m = 20 if w<940 else 32
        top = 68 if h<590 else 76
        gap = 14 if h<590 else 22
        self.header(w,top,m)
        body_y, bottom = top+gap,h-48-gap/2
        if self.home.page == '设置':
            self.settings(m,body_y,w-2*m,bottom-body_y)
        else:
            side = min(258,round(w*.225))
            self.split = m+side+gap
            self.sidebar(m,body_y,side,bottom-body_y)
            self.content(self.split,body_y,w-m-self.split,bottom-body_y,gap)
        self.footer(w,h,m)
        while len(self.fields)>self.used:
            self.fields.pop().destroy()
        if self.focus in self.regions:
            a,b,c,d = self.regions[self.focus]
            self.box(a-2,b-2,c+4,d+4,10,None,GREEN,2)

    def header(self,w,h,m):
        self.poly(PAPER,(0,0),(w,0),(w,h),(0,h))
        self.line(BORDER,1,(0,h),(w,h))
        y = h/2
        plane(self,m,y-15,36)
        self.text(m+45,y,'VisionPilot',21,INK,True)
        start = max(m+183, (w-330)/2)
        for i,(name,sym) in enumerate(zip(NAV,('grid','book','controls'))):
            x = start+i*112
            active = name == self.home.page
            hot = self.hit(('page',name),x,y-20,108,40)
            if hot and not active:
                self.box(x,y-20,108,40,9,BG)
            color = GREEN if active or hot else MUTED
            icon(self,sym,x+20,y,19,color)
            self.text(x+36,y,name,15,color,active)
            if active:
                self.box(x+10,h-4,26+15*len(name),4,2,GREEN)
        x = w-m-110
        hot = self.hit(('stop',),x,y-18,110,36)
        self.box(x,y-18,110,36,10,'#ffe6e8' if hot else '#fff7f7','#f1c7cd')
        icon(self,'stop',x+17,y,17,RED)
        self.text(x+32,y,'停止',14,RED,True)
        self.box(x+71,y-10,28,20,5,'#fce7eb')
        self.text(x+85,y,'F8',12,RED,True,'center')

    def footer(self,w,h,m):
        y = h-26
        busy = self.home.busy
        self.dot(m+5,y,4,'#d79821' if busy else '#16a17c')
        mode = '正在运行' if busy else ('离线演示' if self.home.api.demo else '本机运行')
        self.text(m+18,y,mode,13,MUTED)
        self.line('#cddcdc',1,(m+86,y-7),(m+86,y+7))
        message = self.home.status.get()
        hot = self.hit(('status',),m+97,y-15,w-2*m-214,30)
        color = RED if getattr(self.home,'warning',False) else MUTED
        self.text(m+102,y,message,13,GREEN if hot else color,limit=w-2*m-222)
        self.button(('logs',),w-m-105,y-16,105,'运行日志','log','text',32)

    def pager(self,group,x,y,count,capacity):
        self.limits[group] = max(0,count-capacity)
        i = self.offset[group] = min(self.offset[group],self.limits[group])
        if count>capacity:
            if i>0:
                self.button(('scroll',group,-capacity),x-68,y-15,30,symbol='prev',style='text',h=30)
            if i+capacity<count:
                self.button(('scroll',group,capacity),x-32,y-15,30,symbol='next',style='text',h=30)
        return i

    def sidebar(self,x,y,w,h):
        apps = self.home.apps
        self.box(x,y,w,h,16,PAPER,BORDER)
        self.text(x+20,y+31,'软件列表',16,INK,True)
        rh = 64 if w>=202 else 58
        capacity = max(1,int((h-130)/rh))
        if self.reveal_app and self.home.current in apps:
            self.reveal_app = False
            current = list(apps).index(self.home.current)
            start = self.offset['apps']
            self.offset['apps'] = min(current, max(start,current-capacity+1))
        i = self.pager('apps',x+w-12,y+31,len(apps),capacity)
        for j,key in enumerate(list(apps)[i:i+capacity]):
            cy = y+58+rh*(j+.5)
            hot = self.hit(('app',key),x+10,cy-rh/2+2,w-20,rh-4)
            selected = key == self.home.current
            if selected or hot:
                self.box(x+10,cy-rh/2+2,w-20,rh-4,11,SOFT if selected else BG)
            sym,bg,fg = APPS.get(key,('grid','#e9f4f0',GREEN))
            self.box(x+21,cy-17,34,34,10,PAPER if selected else bg)
            icon(self,sym,x+38,cy,23,fg)
            self.text(x+65,cy,apps[key],15,DARK if selected else INK,selected,limit=w-102)
            if selected:
                icon(self,'next',x+w-29,cy,16,GREEN)
        self.button(('add',),x+16,y+h-58,w-32,'添加软件','plus',h=40)

    def content(self,x,y,w,h,gap):
        app = self.home
        library = app.page == '词典库'
        rows = list(app.rows.values())
        banner = min(178,max(122,round(h*.31)))
        self.box(x,y,w,banner,16,'#ddf5ef')
        landscape(self,x+w,y,w,banner)
        pad = 20 if w<620 else 28
        a = x+pad
        name = app.apps.get(app.current, '请选择软件')
        count = sum(r['portable' if library else 'verified'] for r in rows)
        self.text(a,y+banner*.23,name,23 if banner<145 else 27,INK,True,limit=w*.44)
        summary = f'{len(rows)} 个功能   ·   {count} 个'+('可导出' if library else '已验证')
        self.text(a,y+banner*.46,summary,14,'#3d6865')
        cy = y+banner*.74
        if library:
            self.button(('import',),a,cy-18,116,'导入词典','download','primary',36)
            if count:
                self.button(('export',),a+125,cy-18,90,'导出','upload',h=36)
        else:
            self.button(('learn',),a,cy-19,142,'学习新功能','plus','primary')
            self.button(('explore',),a+150,cy-19,104,'学习软件')
        h -= banner+gap
        y += banner+gap
        self.box(x,y,w,h,16,PAPER,BORDER)
        self.text(a,y+33,'词典内容' if library else '功能列表',17,INK,True)
        if len(rows)>5:
            self.text(x+w-325,y+33,'搜索功能',13,MUTED)
            self.box(x+w-256,y+16,166,34,8,PAPER,BORDER)
            icon(self,'search',x+w-238,y+33,16,MUTED)
            if self.entry(self.query,x+w-220,y+33,120):
                self.box(x+w-256,y+16,166,34,8,None,GREEN)
            q = self.query.get().strip().casefold()
            rows = [r for r in rows if q in r['name'].casefold()]
        rh = 74 if h>302 else 64
        capacity = max(1,int((h-72)/rh))
        i = self.pager('rows',x+w-15,y+33,len(rows),capacity)
        self.line(BORDER,1,(a,y+64),(x+w-pad,y+64))
        if not rows:
            message = '没有匹配的功能' if app.rows else ('暂无功能，可导入本地词典' if library else '还没有功能，点击上方「学习新功能」开始')
            self.text(x+w/2,y+(h+64)/2,message,14,MUTED,anchor='center')
        for j,row in enumerate(rows[i:i+capacity]):
            cy = y+64+(j+.5)*rh
            if j:
                self.line('#edf2f2',1,(a,cy-rh/2),(x+w-pad,cy-rh/2))
            self.row(a,cy,w-2*pad,row,library)

    def row(self,x,y,w,row,library):
        key = row['id']
        sym = key.split('/')[-1] if row['source']=='内置' else 'bolt'
        self.box(x,y-19,38,38,11,'#edf6f5')
        icon(self,'test' if sym=='play' else sym,x+19,y,21,GREEN)
        edge = x+w
        state_x = edge-(103 if library else 232)
        self.text(x+52,y-10,row['name'],15,INK,True,limit=state_x-x-60)
        sub = row['source']+'  ·  '+('需填写文字' if row['parameters'] else '无需参数')
        self.text(x+52,y+12,sub,12,MUTED)
        yes = row['portable' if library else 'verified']
        status = ('可导出' if yes else '仅本机') if library else ('已验证' if yes else '待测试')
        if library and row['omits_anchor']:
            status = '不含坐标'
        self.box(state_x,y-13,88,26,13,SOFT if yes else '#f2f5f7')
        self.dot(state_x+15,y,3,'#16a17c' if yes else '#899aa3')
        self.text(state_x+51,y,status,13,DARK if yes else MUTED,anchor='center')
        if not library:
            self.button(('test',key),edge-119,y-17,77,'测试','test','soft',34)
            self.button(('more',key),edge-34,y-17,34,symbol='more',style='text',h=34)

    def settings(self,x,y,w,h):
        demo = self.home.api.demo
        self.box(x,y,w,h,16,PAPER,BORDER)
        self.text(x+30,y+39,'设置',23,INK,True)
        self.line(BORDER,1,(x+30,y+73),(x+w-30,y+73))
        self.text(x+30,y+106,'视觉模型',17,INK,True)
        if demo:
            self.text(x+30,y+143,'离线演示使用模拟窗口，不连接模型，也不操作真实电脑。',14,MUTED)
        else:
            self.text(x+30,y+135,'仅本次运行有效。手动学习和本地测试无需填写。',14,MUTED)
            row = min(60,(h-246)/3)
            for j,name in enumerate(('完整接口地址','模型名称','API Key')):
                cy = y+146+(j+.5)*row
                self.text(x+30,cy,name,14)
                width = min(552,w-210)
                focused = self.entry(self.home.model[j],x+178,cy,width-24,j==2)
                self.box(x+166,cy-row*.38,width,row*.76,7,None,GREEN if focused else BORDER)
            self.text(x+166,y+157+row*3,'接口地址以 /chat/completions 结尾。',12,MUTED)
        self.line(BORDER,1,(x+30,y+h-71),(x+w-30,y+h-71))
        self.button(('tools',),x+30,y+h-54,114,'高级工具')
        if not demo:
            self.button(('trial',),x+156,y+h-54,114,'本地自测')
