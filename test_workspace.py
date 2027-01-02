"""Exercise the desktop's actual drawing and hit tests without display or native input."""
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from demo import DemoPilot
from test_pilot import drain


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        # Instantiate Home with fake Tk primitives only. Use the live demo catalog.
        spec = importlib.util.spec_from_file_location('test_home', Path(__file__).with_name('home.py'))
        self.ui = importlib.util.module_from_spec(spec)
        self.tk = MagicMock()
        self.tk.StringVar.side_effect = lambda *args,**kw:MagicMock()
        self.tk.Entry.side_effect = lambda *args,**kw:MagicMock()
        root = MagicMock()
        root.winfo_screenwidth.return_value = 1920
        root.winfo_screenheight.return_value = 1080
        root.tk.call.return_value = 2.
        with patch.dict(sys.modules, {'tkinter': self.tk}):
            sys.modules.pop('workspace_ui', None)
            spec.loader.exec_module(self.ui)
        self.api = DemoPilot()
        self.app = self.ui.Home(root,self.api,MagicMock())
        self.view = self.app.view
        self.canvas = self.view.c
        self.canvas.tk.call.return_value = 80
        self.draw()

    def draw(self, width=1100,height=700):
        self.canvas.winfo_width.return_value = width
        self.canvas.winfo_height.return_value = height
        self.view.draw()

    def center(self,*action):
        x,y,w,h = self.view.regions[action]
        return SimpleNamespace(x=(x+w/2)*self.view.s, y=(y+h/2)*self.view.s)

    def click(self,*action):
        event = self.center(*action)
        self.view.press(event)
        self.view.release(event)
        self.draw()

    def test_no_overlapping_or_offscreen_actions(self):
        for page in self.app.nav:
            self.app.show(page)
            for size in ((750,490),(1100,700),(1650,970),(2020,1300)):
                with self.subTest(page=page,size=size):
                    self.draw(*size)
                    regions = list(self.view.regions.items())
                    self.assertIn(('stop',),self.view.regions)
                    for i,(key,(x,y,w,h)) in enumerate(regions):
                        self.assertEqual(self.view.at(self.center(*key)),key)
                        self.assertGreaterEqual(min(x,y),0)
                        self.assertLessEqual((x+w)*self.view.s,size[0])
                        self.assertLessEqual((y+h)*self.view.s,size[1])
                        for other,(a,b,c,d) in regions[:i]:
                            self.assertTrue(a+c<=x or x+w<=a or b+d<=y or y+h<=b,(other,key))

    def test_scaled_row_click_and_confirmation(self):
        self.draw(1650,970)
        self.assertAlmostEqual(self.view.s,1.5)
        with patch.object(self.ui,'review',side_effect=[False,True]) as review:
            self.click('test','builtin/clear')
            self.assertEqual(self.api.get_status()['job'],0)
            self.click('test','builtin/clear')
            self.assertEqual(drain(self.api)[-1][1][0].status,'SUCCESS')
            self.assertEqual(self.api.number,'0')
            self.assertEqual(review.call_count,2)

    def test_drag_out_and_keyboard_activation(self):
        button = self.center('app','notepad.exe')
        self.view.press(button)
        self.view.release(self.center('app','calculator.exe'))
        self.assertEqual(self.app.current,'calculator.exe')
        self.view.focus = ('app','notepad.exe')
        self.view.keyboard(SimpleNamespace(keysym='Return'))
        self.draw()
        self.assertIn(('test','builtin/select'),self.view.regions)
        self.assertNotIn(('test','builtin/clear'),self.view.regions)

    def test_library_navigation_does_not_execute(self):
        self.click('page','词典库')
        self.assertFalse(any(k[0]=='test' for k in self.view.regions))
        self.assertIn(('export',),self.view.regions)
        self.assertIn(('import',),self.view.regions)
        self.click('page','设置')
        self.assertEqual(len(self.view.fields),0)
        self.assertIn(('tools',),self.view.regions)
        self.assertEqual(self.api.get_status()['job'],0)

    def test_stop_available_while_busy(self):
        self.api.busy = True
        self.click('page','设置')
        self.assertEqual(self.app.page,'我的软件')
        self.click('stop')
        self.assertTrue(self.api.cancel.is_set())

    def test_paginate_search_and_newest_item(self):
        first = next(iter(self.app.rows.values()))
        self.app.rows = {str(i):dict(first,id=str(i),name='功能'+str(i)) for i in range(30)}
        self.view.query.get.return_value = ''
        self.draw(750,490)
        self.assertIn(('test','0'),self.view.regions)
        self.view.scroll('rows',1)
        self.draw(750,490)
        self.assertNotIn(('test','0'),self.view.regions)
        self.view.reveal('29')
        self.draw(750,490)
        self.assertIn(('test','29'),self.view.regions)
        self.view.query.get.return_value = '功能15'
        self.view.filter()
        self.draw(750,490)
        self.assertEqual([k for k in self.view.regions if k[0]=='test'],[('test','15')])

    def test_manual_settings_have_no_cloud_inputs(self):
        self.api.demo = False
        self.app.model[-1].get.return_value = 'private-model-key'
        self.app.show('设置')
        self.draw(750,490)
        self.assertNotIn('API Key',str(self.canvas.create_text.call_args_list))
        self.assertIn('人工示教',str(self.canvas.create_text.call_args_list))
        self.assertNotIn('private-model-key', str(self.canvas.create_text.call_args_list))
