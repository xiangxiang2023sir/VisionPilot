"""No credentials, network service, Tk display, or native desktop required."""
import base64
import json
import socket
import ssl
import threading
import unittest
from unittest.mock import MagicMock,patch
from urllib.error import HTTPError, URLError

from core import Frame,Halt
from explore_port import Windows
from explore_ui import Task
from vision import Model,PAGE_TIMEOUT


class VisionConnectionTests(unittest.TestCase):
    def setUp(self):
        self.model=Model('https://example.invalid/v1/chat/completions','visual','never-log-token')
        self.cancel=threading.Event()
        self.logs=[]
        opener=patch('urllib.request.build_opener')
        self.client=opener.start().return_value.open
        self.addCleanup(opener.stop)

    def respond(self,payload):
        self.client.return_value.__enter__.return_value.read.return_value=json.dumps(
            {'choices':[{'message':{'content':json.dumps(payload)}}]}).encode()

    def test_probe_only_sends_generated_image(self):
        self.respond({'color':'绿色'})
        w=MagicMock()
        task=Task(w,None,self.model,0,0,False,False,True)
        with patch('vision.secrets.choice',side_effect=lambda values:values[1]):
            task.test_connection()
        self.assertFalse(w.mock_calls)
        self.client.assert_called_once()
        self.assertEqual(self.client.call_args.kwargs['timeout'],60)
        req=self.client.call_args.args[0]
        parts=json.loads(req.data)['messages'][1]['content']
        self.assertEqual(len(parts),2)
        png=base64.b64decode(parts[1]['image_url']['url'].split(',')[1])
        self.assertEqual(png,Frame('sample',(0,0,128,128),bytes([0,255,0])*128**2,0).png())
        self.assertNotIn(b'never-log-token',req.data)
        reports=str(list(task.events.queue))
        self.assertNotIn('never-log-token',reports)
        self.assertIn('测试通过',reports)
        self.assertIn('KB',reports)

    def test_plausible_but_wrong_image_answer(self):
        self.respond({'color':'紫色'})
        with self.assertRaisesRegex(Halt,'未正确识别色块'):
            self.model.probe(self.cancel,self.logs.append)

    def test_why_network_failed_without_sensitive_errors(self):
        for exc,expected in [(socket.gaierror('hidden'),'DNS'),(ssl.SSLCertVerificationError('hidden'),'证书'),
                             (ConnectionRefusedError('hidden'),'拒绝'),(ConnectionResetError('hidden'),'中断'),
                             (TimeoutError('hidden'),'超时'),('Tunnel connection failed: hidden','代理')]:
            with self.subTest(expected=expected):
                self.client.side_effect=URLError(exc)
                with self.assertRaisesRegex(Halt,expected) as failure:
                    self.model.probe(self.cancel,self.logs.append)
                self.assertNotIn('hidden',str(failure.exception))

    def test_http_errors_do_not_expose_details_or_retry(self):
        for code,hint in ((401,'密钥'),(403,'权限'),(404,'路径'),(413,'过大'),(429,'限流'),(503,'服务')):
            self.client.reset_mock()
            self.client.side_effect=HTTPError('hidden',code,'never-log-token',{},None)
            with self.assertRaisesRegex(Halt,str(code)+'.*'+hint) as failure:
                self.model.probe(self.cancel,self.logs.append)
            self.assertNotIn('never-log-token',str(failure.exception)+str(self.logs))
            self.client.assert_called_once()

    def test_stop_before_send(self):
        with self.assertRaisesRegex(Halt,'已停止'):
            self.model.probe(self.cancel,lambda line:self.cancel.set())
        self.client.assert_not_called()

    def test_deadline_and_late_result(self):
        release=threading.Event()
        def delayed(*args,**kwargs):
            release.wait(1)
            return {'color':'红'}
        try:
            with patch.object(self.model,'_request',side_effect=delayed),patch('vision.PAGE_TIMEOUT',.05):
                with self.assertRaisesRegex(Halt,'上限'):
                    self.model.probe(self.cancel,self.logs.append)
        finally:
            release.set()
        self.assertEqual(self.logs,[])

    def test_mouse_movement_after_upload_only_allowed_for_snapshot(self):
        api=MagicMock()
        api.describe_window.return_value=('example.exe','Main','首页')
        desk=MagicMock()
        desk.capture.return_value=Frame('one',(0,0,90,60),bytes(90*60*3),0)
        model=MagicMock()
        def reply(prompt,frame,cancel,notify):
            desk.guard.side_effect=Halt('鼠标移动')
            return dict(frame_id=frame.fid,page='首页',marker='',blocked=False,
                        items=[dict(name='电影',kind='nav',box=[0,0,30,20])])
        model.inspect.side_effect=reply
        port=Windows(api,(1,2,'首页'),model,lambda:None,lambda *a:False)
        with patch.object(port,'desk',return_value=desk),patch('explore_port.read_labels',return_value=({},{})):
            port.snapshot_only=True
            scene=port.see()
            self.assertIn('电影',scene.items)
            with self.assertRaisesRegex(Halt,'禁止点击'):
                port.act(scene,'电影')
            desk.guard.side_effect=None
            port.snapshot_only=False
            with self.assertRaisesRegex(Halt,'鼠标移动'):
                port.see()
        desk.perform.assert_not_called()
