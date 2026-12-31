import unittest
import json
import time
from unittest.mock import patch
from core import Frame, Halt,Search,parse,keyword
from vision import Model

FIELD=[8,7,91,21]
def shot(fid='F001',rect=(50,20,120,75),color=130):
    return Frame(fid,rect,bytes([color,105,29])*(rect[2]*rect[3]),time.monotonic())

def reply(action,**other):
    data=dict(action=action,frame_id='F001',query='',evidence='看到了搜索框',expected='进入下一步',
              box_px=FIELD,page={'focus':'home','dismiss':'panel','type':'editing',
              'enter':'editing','submit':'editing','done':'results','empty':'empty'}.get(action,'unknown'))
    if action in ('enter','submit','done','empty'):data['query']='三体'
    data.update(other)
    return data

class Fake:
    def __init__(self):
        self.actions=[]
        self.n=0
        self.stopped=False
    def guard(self):
        if self.stopped:raise Halt('stopped')
    def capture(self):
        self.n+=1
        return shot('F%03d'%self.n)
    def delay(self,t):self.guard()
    def perform(self,frame,op,box,term,deadline):
        self.guard()
        self.actions.append(op)

class Tests(unittest.TestCase):
    def run_steps(self,*steps,preview=False):
        self.desktop=Fake()
        it=iter(steps)
        def think(term,frame,last,history,timeout):
            action=next(it)
            if action=='cancel':
                self.desktop.stopped=True
                action='focus'
            result=reply(action) if isinstance(action,str) else action
            result['frame_id']=frame.fid
            return result
        return Search('三体',lambda x:None).run(self.desktop,think,preview)

    def test_success(self):
        result=self.run_steps('focus','type','enter','wait','done')
        self.assertEqual(result[1]['action'],'done')
        self.assertEqual(self.desktop.actions,['focus','type','enter'])
    def test_empty(self):
        self.assertIn('未找到',self.run_steps('focus','type','submit','empty')[2])
    def test_already_filled(self):
        self.run_steps('focus','enter','done')
        self.assertEqual(self.desktop.actions,['focus','enter'])
    def test_misdirected(self):
        self.run_steps('focus','dismiss','focus','type','enter','done')
        self.assertEqual(self.desktop.actions,['focus','dismiss','focus','type','enter'])
    def test_stop(self):
        with self.assertRaises(Halt):self.run_steps('cancel')
        self.assertFalse(self.desktop.actions)
    def test_preview(self):
        self.run_steps('focus',preview=True)
        self.assertFalse(self.desktop.actions)
    def test_retries(self):
        with self.assertRaises(Halt):self.run_steps(*['focus']*4)
        self.assertEqual(len(self.desktop.actions),3)
    def test_wait(self):
        with self.assertRaises(Halt):self.run_steps(*['wait']*5)
        self.assertFalse(self.desktop.actions)
    def test_twice(self):
        with self.assertRaises(Halt):self.run_steps('focus','type','enter','submit')
        self.assertEqual(len(self.desktop.actions),3)
    def test_protect_input(self):
        for steps in [('type',),('focus','type','type'),('focus',reply('type',query='猫')),
                      ('focus',reply('type',box_px=[1,45,20,60])),
                      ('focus','type',reply('enter',query='三体三体'))]:
            with self.subTest(steps=steps),self.assertRaises(Halt):self.run_steps(*steps)
    def test_false_success(self):
        for steps in [('done',),('focus','enter',reply('done',page='home')),
                      ('focus','enter',reply('done',query='其他'))]:
            with self.subTest(steps=steps),self.assertRaises(Halt):self.run_steps(*steps)
    def test_invalid(self):
        for updates in [dict(frame_id='F099'),dict(action='run'),dict(box_px=[-1,0,3,4]),
                        dict(box_px=[1,2,999,3]),dict(box_px=[True,0,2,3]),
                        dict(box_px=[0,0,119,74]), dict(evidence='')]:
            with self.subTest(updates=updates),self.assertRaises(Halt):
                parse({**reply('focus'),**updates},shot())
    def test_mapping(self):
        self.assertEqual(shot().pos(FIELD),(99,34))
    def test_stale(self):
        f=shot()
        f.check_patch(shot(),FIELD,f.stamp+1)
        for image,age in [(shot(),31),(shot(rect=(12,15,120,75)),1),(shot(color=30),2)]:
            with self.assertRaises(Halt):f.check_patch(image,FIELD,f.stamp+age)
    def test_term(self):
        for v in (' ','a\nb','! '*40):
            with self.assertRaises(Halt):keyword(v)
    def test_api_url(self):
        for u in ['http://example.org/chat/completions','file:///chat/completions',
                  'https://bad:password@example.org/chat/completions','https://example.org/v1']:
            with self.assertRaises(Halt):Model(u,'model','key')
    @patch('urllib.request.build_opener')
    def test_model(self,opener):
        model=Model('http://localhost:8080/v1/chat/completions','fake','secret')
        raw=json.dumps({'choices':[{'message':{'content':json.dumps(reply('focus'))}}]}).encode()
        client=opener.return_value.open
        client.return_value.__enter__.return_value.read.return_value=raw
        self.assertEqual(model('三体',shot(),shot('F000'),[],5)['action'],'focus')
        req=client.call_args.args[0]
        self.assertEqual(req.get_header('Authorization'),'Bearer secret')
        self.assertNotIn(b'secret',req.data)
        self.assertEqual(req.data.count(b'data:image/png;base64,'),2)
        client.return_value.__enter__.return_value.read.return_value=b'not a json response'
        with self.assertRaises(Halt):model('三体',shot(),None,[],5)
    def test_deadline(self):
        clock=[0]
        desk=Fake()
        def late(*args):
            clock[0]=91
            return reply('focus')
        with self.assertRaises(Halt):Search('三体',print,lambda:clock[0]).run(desk,late)
        self.assertFalse(desk.actions)

if __name__=='__main__':unittest.main(verbosity=2)
