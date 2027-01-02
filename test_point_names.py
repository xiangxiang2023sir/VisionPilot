"""Regression cases for local name suggestions and continuous teaching."""
from types import SimpleNamespace
import os
import tempfile
import threading
import unittest
from unittest.mock import MagicMock,patch

from core import Frame,Halt
import point_ui as ui
import point_win as win
import points as pt
from test_points import HOME,word


class Names(unittest.TestCase):
    def test_cropped_near_edge_and_zoomed_at_150_percent(self):
        data=bytes(range(240))*300
        f=Frame('id',(1181,120,200,120),data,1)
        def read(img,timeout):
            self.assertEqual(img.rect,(0,0,300,168))
            self.assertEqual(img.rgb[:6],data[200*3*18:200*3*18+3]*2)
            self.assertEqual(img.rgb[:900],img.rgb[900:1800])
            return [[('电',(92,66,128,102)),('影',(130,66,166,102))],
                    [('综艺',(92,140,166,166))]]
        with patch('local_ocr.read',read):
            self.assertEqual(win.suggestion(f,{'xy':[30,60]})[0],'电影')

    def test_direct_label_beats_other_button(self):
        lines=[[('电影',(4,0,70,40)),('动漫',(120,0,192,40))]]
        self.assertEqual(win.nearby_names(lines,(40,22))[:2],('电影',['动漫']))
        self.assertEqual(win.nearby_names(lines,(95,22))[:2],('',['电影','动漫']))
        self.assertEqual(win.nearby_names(lines,(40,108))[:2],('',[]))
        self.assertEqual(win.nearby_names([[('▶',(0,0,40,40))]],(5,5))[:2],('',[]))

    def test_ocr_failure_is_visible(self):
        for exc,msg in [(Halt('Windows 未安装简体中文 OCR 识别语言'),'未安装'),(Halt('识别超时'),'超时'),
                        (RuntimeError('private'),'请手填')]:
            with patch.object(win,'suggestion',side_effect=exc):
                name,options,info=ui.read_name(None,word())
                self.assertEqual((name,options),('',[]))
                self.assertIn(msg,info)
                self.assertNotIn('private',info)

    def test_first_target_frame_not_reference_or_drag_end(self):
        frames=[Frame(str(i),(1,1,1,1),bytes(3),1) for i in range(3)]
        w=MagicMock()
        w.foreground.return_value=HOME[0]
        w.pressed.return_value=False
        def keys(*a):
            yield from (116,117,117)
        records=[({},dict(xy=[i,i]),f) for i,f in enumerate(frames)]
        with patch.object(ui,'hotkey_stream',keys),patch.object(win,'record',side_effect=records):
            _,r,f,_=ui.acquire(w,HOME,'drag',(116,117,118),threading.Event(),None)
        with patch.object(win,'suggestion') as suggest:
            ui.read_name(f,r)
            suggest.assert_called_once_with(frames[1],dict(xy=[1,1]))


class ContinuousPanel(unittest.TestCase):
    """Drive the actual panel callbacks with simulated Tk events and desktop."""
    def test_save_continue_manual_edit_and_finish(self):
        self.drive('保存并结束',2)

    def test_cancel_second_leaves_first_intact(self):
        self.drive('<Escape>',1)

    def drive(self,finish,count):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        def use(p):
            self.addCleanup(p.stop)
            return p.start()
        use(patch.dict(os.environ,LOCALAPPDATA=tmp.name))
        tk=use(patch.object(ui,'tk'))
        ttk=use(patch.object(ui,'ttk'))
        root,box=MagicMock(),MagicMock()
        root.winfo_screenwidth.return_value=1920
        root.winfo_screenheight.return_value=1080
        dialogs=[MagicMock(),MagicMock()]
        tk.Toplevel.side_effect=[box,*dialogs]
        tk.BooleanVar.return_value.get.return_value=True
        box.winfo_exists.return_value=True
        fields=[]
        def field(*a,**kw):
            e=MagicMock()
            e.insert.side_effect=lambda i,v:setattr(e,'value',v)
            e.configure.side_effect=lambda textvariable:setattr(e,'var',textvariable)
            e.get.side_effect=lambda:e.var.get() if 'var' in vars(e) else e.value
            fields.append(e)
            return e
        ttk.Entry.side_effect=field
        def var(parent,v=''):
            obj=MagicMock()
            obj.get.return_value=v
            def set_value(value):
                obj.get.return_value=value
                if obj.trace_add.called:
                    obj.trace_add.call_args.args[1]()
            obj.set.side_effect=set_value
            return obj
        tk.StringVar.side_effect=var
        def combo(*a,**kw):
            obj=MagicMock()
            obj.current.return_value=0
            return obj
        ttk.Combobox.side_effect=combo
        tree=ttk.Treeview.return_value
        tree.selection.return_value=()
        api=MagicMock(demo=False)
        api.list_windows.return_value=[dict(target=HOME,label='腾讯视频')]
        api.describe_window.return_value=('QQLive.exe','EVO_WidgetWin_0',HOME[2])
        w=api.win
        w.pid.return_value=HOME[1]
        w.foreground.return_value=HOME[0]
        w.window_title.return_value=HOME[2]
        w.pressed.return_value=False
        use(patch.object(ui,'threading',Event=threading.Event)).Thread.side_effect=lambda target,daemon:SimpleNamespace(start=target)
        def keys(*args):
            yield 117
        use(patch.object(ui,'hotkey_stream',keys))
        row=word()
        point=row.pop('points')[0]
        for k in ['page','name','anchor','option','mode','local']:
            del row[k]
        use(patch.object(win,'record',return_value=(row,point,SimpleNamespace(rect=(0,0,1235,1008)))))
        use(patch.object(win,'suggestion',return_value=('电影',[],'请核对')))
        def edit(dia):
            name,page=fields[-2:]
            if dia is dialogs[1]:
                self.assertEqual(page.get(),'左侧栏')
                name.var.set('动漫')
            dia.after.call_args.args[1]()
            self.assertEqual(name.get(),'电影' if dia is dialogs[0] else '动漫')
            bindings=dict(c.args for c in dia.bind.call_args_list)
            if dia is dialogs[0]:
                page.value='左侧栏'
                bindings['<Return>'](None)
            elif finish=='<Escape>':
                bindings[finish](None)
            else:
                next(c.kwargs['command'] for c in reversed(ttk.Button.call_args_list)
                     if c.kwargs.get('text')==finish)()
            dia.destroy.assert_called_once()
        box.wait_window.side_effect=edit
        def run(_):
            tk.Button.call_args.kwargs['command']()
            for _ in range(2):
                box.after.call_args.args[1]()
        root.wait_window.side_effect=run
        ui.open_panel(root,api)
        self.assertEqual(w.activate.call_count,2)
        self.assertEqual(box.wait_window.call_count,2)
        self.assertEqual({r['name'] for r in pt.Library().rows.values()},
                         {'电影','动漫'} if count==2 else {'电影'})
        w.push.assert_not_called()
