"""Legacy fixtures for compatibility. The user entry point opens manual teaching only."""
import queue
import re
import threading
import time

from core import Halt,require
import exploration as ex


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
    # Compatibility with the old local launchers. No vision endpoint or exploration.
    from point_ui import open_panel
    return open_panel(root,api,preferred,launch_path)
