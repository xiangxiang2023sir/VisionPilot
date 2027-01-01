"""Build, validate and persist a single locally taught workflow."""
from collections import Counter
import json
import os
from pathlib import Path
import re
import tempfile
import uuid

import profiles as pf


def root():
    base=os.environ.get('LOCALAPPDATA')
    if not base:raise pf.Invalid('未找到本机应用数据目录')
    return Path(base)/'VisionPilot'/'Lessons'


def catalog(items,point=None):
    """Do not select ambiguous or unrepresentable AutomationIds."""
    counts=Counter(i['id'] for i in items)
    groups={'ControlType.Button':[],'ControlType.Text':[]}
    hits=[]
    for item in items:
        kind=item['kind']
        key=item['id']
        if (kind not in groups or counts[key]!=1 or
                not re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,47}',key)):
            continue
        groups[kind].append(key)
        if point and kind=='ControlType.Button':
            x,y=point
            if item['x']<=x<item['x']+item['w'] and item['y']<=y<item['y']+item['h']:
                hits.append(key)
    return (sorted(groups['ControlType.Button']),sorted(groups['ControlType.Text']),
            hits[0] if len(hits)==1 else None)


def build(name,exe,cls,title,methods,verify='manual',result_id='',expected='',*,exact=False,before=None):
    pf.check(name.strip() and title.strip(),'请填写功能名称与窗口标题后缀')
    controls={}
    choices=[]
    for method in methods:
        if method.get('action')=='HOTKEY':
            choices.append(method)
        else:
            key='B'+str(len(choices)+1)
            controls[key]=dict(name=method.get('id','截图选点'),type='button',page_id='P1',locator=method)
            choices.append(dict(action='CLICK',target=key))
    steps=[dict(step=10,action='CALL',target='F1')]
    if before is not None:
        pf.check(verify in ('integer','plain'),'前置读数要求文字或整数核验')
        steps.insert(0,dict(step=5,action='CHECK_TEXT',target='V1',equals=before))
    if verify=='manual':
        steps.append(dict(step=20,action='SCREENSHOT'))
    elif verify=='selection':
        controls['V1']=dict(name='当前文档',type='input',page_id='P1',
            locator=dict(method='focused_editor',classes=['Edit','RichEditD2DPT','RichEdit50W']))
        steps.append(dict(step=20,action='READ_SELECTION',target='V1'))
    else:
        pf.check(verify in ('integer','plain'),'核验方式无效')
        controls['V1']=dict(name='目标读数',type='text',page_id='P1',
                            locator=dict(method='uia',id=result_id,format=verify))
        steps.append(dict(step=20,action='READ_TEXT',target='V1',equals=expected))
        if before is not None:
            steps[-1]['changed']=True
    page=dict(name=title,classes=[cls],titles=[title])
    if exact:
        page['exact']=True
    version='0.4' if before is not None else ('0.3' if exact else '0.2')
    doc=dict(app=dict(schema_version=version,
                      app_id='lesson',name=exe,processes=[exe]),
             pages=dict(P1=page),
             controls=controls,
             functions=dict(F1=dict(name=name,page='P1',steps=[dict(step=10,action='CHOOSE',methods=choices)])),
             workflows=dict(W1=dict(name=name,page='P1',parameters={},steps=steps)))
    pf.Profile(**doc)
    return doc


def build_route(name,exe,source,destination,via,method):
    """Compile one observed handoff using the ordinary profile interpreter."""
    pf.check(via in ('same','owned','new'),'不支持的学习切换方式')
    pages={key:dict(name=window.title,classes=[window.cls],titles=[window.title],exact=True)
           for key,window in (('P1',source),('P2',destination))}
    controls={}
    if method['action']=='CLICK':
        controls['B1']=dict(name=method['target'],page_id='P1',type='button',
                            locator=dict(method='uia',id=method['target']))
        method=dict(action='CLICK',target='B1')
    doc=dict(app=dict(schema_version='0.4',app_id='lesson',name=exe,processes=[exe]),
             pages=pages,controls=controls,
             functions=dict(F1=dict(name=name,page='P1',steps=[dict(step=10,**method)])),
             workflows=dict(W1=dict(name=name,page='P1',parameters={},steps=[
                 dict(step=10,action='CALL',target='F1'),
                 dict(step=20,action='TRANSITION',via=via,page='P2')])))
    pf.Profile(**doc)
    return doc


def build_submission(name,exe,cls,title,locator):
    """Store a parameterized input-and-submit skill without claiming a result."""
    doc=dict(app=dict(schema_version='0.4',app_id='lesson',name=exe,processes=[exe]),
             pages=dict(P1=dict(name=title,classes=[cls],titles=[title],exact=True)),
             controls=dict(Q1=dict(name='已登记的输入框',page_id='P1',type='input',locator=locator)),
             functions=dict(F1=dict(name=name,page='P1',steps=[
                 dict(step=10,action='INPUT',target='Q1',value='${text}')])),
             workflows=dict(W1=dict(name=name,page='P1',parameters={'text':'string'},steps=[
                 dict(step=10,action='CALL',target='F1'),
                 dict(step=20,action='READ_TEXT',target='Q1',equals='${text}'),
                 dict(step=30,action='SUBMIT_TEXT',target='Q1',equals='${text}')])))
    pf.Profile(**doc)
    return doc


def save(doc):
    pf.Profile(**doc)
    directory=root()
    directory.mkdir(parents=True,exist_ok=True)
    path=directory/(uuid.uuid4().hex+'.json')
    data=json.dumps(doc,ensure_ascii=False,indent=2).encode('utf-8')
    pf.check(len(data)<=65536,'示教文件过大')
    with tempfile.NamedTemporaryFile(dir=directory,delete=False) as f:
        tmp=Path(f.name)
    try:
        tmp.write_bytes(data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def load(path):
    try:
        pf.check(not path.is_symlink() and path.stat().st_size<=65536,'示教文件无效')
        doc=json.loads(path.read_text(encoding='utf8'),object_pairs_hook=pf.unique)
        pf.fields(doc,'app pages controls functions workflows')
        return pf.Profile(**doc)
    except (KeyError,TypeError,AttributeError,RecursionError,ValueError,OSError) as exc:
        raise pf.Invalid(f'示教文件 {path.name} 无效 · {exc}') from None


def remove(path):
    pf.check(path.parent==root() and re.fullmatch('[0-9a-f]{32}[.]json',path.name)
             and not path.is_symlink(),'不能删除此文件')
    path.unlink()
