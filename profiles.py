"""Versioned, data-only profiles. Resolve all references before any input."""
from dataclasses import dataclass
import json
from pathlib import Path
import re
import hotkeys

ROOT = Path(__file__).resolve().parent / 'Profiles'
KEYS = {'ESC':27, 'ENTER':13, 'ADD':107, 'SUBTRACT':109, **{str(i):48+i for i in range(10)}}
ACTIONS = {'PRESS':'key', 'INPUT':'value', 'CLICK':None, 'HOVER':None,
           'WAIT':'ms', 'WAIT_PAGE':None, 'CHECK_TEXT':'equals', 'READ_TEXT':'equals',
           'SUBMIT_TEXT':'equals',
           'SCREENSHOT':None}


class Invalid(ValueError):
    pass


def check(ok, message):
    if not ok:
        raise Invalid(message)


def fields(obj, required, optional=''):
    keys=set(required.split())
    check(type(obj) is dict and keys<=obj.keys()<=keys|set(optional.split()),
          f'字段不符，应包含 {required}')


def text(value, limit=64):
    check(type(value) is str and 0<len(value)<=limit and value.isprintable(), '无效文本')
    return value


def number(n, low, high):
    check(type(n) is int and low<=n<=high, f'应为 {low} 到 {high} 的整数')


def identifier(s):
    check(re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,47}',text(s)), '标识符无效')
    return s


def unique(pairs):
    d=dict(pairs)
    check(len(d)==len(pairs),'JSON 字段重复')
    return d


def read(directory, name):
    path=directory/(name+'.json')
    check(not path.is_symlink() and path.stat().st_size<=65536,'配置文件过大或是链接')
    return json.loads(path.read_text(encoding='utf-8-sig'),object_pairs_hook=unique)


@dataclass(frozen=True)
class Plan:
    app: dict
    page: dict
    controls: dict
    name: str
    steps: tuple
    goal: dict | None
    pages: dict | None = None

    def method_name(self,method):
        if method['action']=='HOTKEY':
            scope='正文' if method['focus']=='editor' else '非编辑区'
            return f"HOTKEY  {hotkeys.describe(method['sequence'])}  [{scope}]"
        c=self.controls[method['target']]
        loc=c['locator']
        where=loc.get('id',loc['method'])
        if where=='anchor':
            where=f"{loc['anchor']} ({loc['x']},{loc['y']})"
        return f"CLICK  {c['name']} [{where}]"

    def preview(self):
        lines=[]
        for s in self.steps:
            action=s['action']
            if action=='TRANSITION':
                via={'same':'当前窗口换页','owned':'新弹窗','new':'新独立窗口','return':'回到原窗口'}[s['via']]
                page=self.pages[s['page']]
                marker=page.get('marker',{})
                label=marker.get('id','')
                if 'equals' in marker:label+='='+marker['equals']
                lines.append(f"{s['step']}  {via} → {page['name']}  [{'/'.join(page['titles'])}] {label}".rstrip())
                continue
            if action=='CHOOSE':
                lines.append(f"{s['step']}  按顺序选一种方法，发出后不切换")
                for i,m in enumerate(s['methods'],1):
                    lines.append(f"    {i}. {self.method_name(m)}")
                continue
            if action=='HOTKEY':
                lines.append(f"{s['step']}  {self.method_name(s)}")
                continue
            target=''
            if 'target' in s:
                c=self.controls[s['target']]
                loc=c['locator']
                where=loc.get('id',loc['method'])
                if where=='anchor':
                    where=f"{loc['anchor']} ({loc['x']},{loc['y']})"
                target=f"{c['name']} [{where}]"
                if action in ('CHECK_TEXT','READ_TEXT') and loc.get('format')=='integer':
                    target+='（整数读数）'
                if s.get('changed'):
                    target+='（必须变化）'
            arg=next((s[k] for k in ('value','key','ms','equals') if k in s),'')
            lines.append(f"{s['step']}  {action}  {target}  {arg}".rstrip())
        return '\n'.join(lines)


def load(directory):
    try:
        check(not directory.is_symlink(),'配置目录不能是链接')
        return Profile(*(read(directory,k) for k in ('app','pages','controls','functions','workflows')))
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
        raise Invalid(f'{directory.name} 配置无效 · {exc}') from None


class Profile:
    def __init__(self,app,pages,controls,functions,workflows):
        fields(app,'schema_version app_id name processes')
        check(app['schema_version'] in ('0.1','0.2','0.3','0.4'),'不支持的标准版本')
        identifier(app['app_id'])
        text(app['name'])
        for group in (pages,controls,functions,workflows):
            minimum=0 if group is controls and app['schema_version']!='0.1' else 1
            check(type(group) is dict and minimum<=len(group)<=128,'配置分组无效')
            for key in group:identifier(key)
        self.app,self.pages,self.controls,self.functions,self.workflows=app,pages,controls,functions,workflows
        def strings(items):
            check(type(items) is list and 1<=len(items)<=16,'匹配条件不能为空')
            for item in items:text(item)
        strings(app['processes'])
        for page in pages.values():
            fields(page,'name classes titles','exact marker' if app['schema_version'] in ('0.3','0.4') else '')
            check(type(page.get('exact',False)) is bool,'页面 exact 必须为布尔值')
            if 'marker' in page:
                marker=page['marker']
                fields(marker,'id kind','equals')
                identifier(marker['id'])
                check(marker['kind'] in ('button','text'),'页面特征只允许 UIA 按钮或文字')
                if 'equals' in marker:
                    check(marker['kind']=='text','仅文字特征支持相等判断')
                    text(marker['equals'],80)
            text(page['name'])
            strings(page['classes'])
            strings(page['titles'])
        for c in controls.values():
            fields(c,'name page_id type locator')
            text(c['name'])
            check(c['page_id'] in pages,'控件引用未知页面')
            loc=c['locator']
            kind=c['type']
            check(kind in ('button','text','input'),'不支持的控件类型')
            method=loc['method']
            if method=='uia':
                fields(loc,'method id','format' if kind=='text' else '')
                check(loc.get('format','plain') in ('plain','integer'),'不支持的文本格式')
                identifier(loc['id'])
                check(kind in ('text','button'),'定位方式与控件不匹配')
            elif method=='focused_editor':
                fields(loc,'method classes')
                strings(loc['classes'])
                check(kind=='input','编辑区类型错误')
            elif method=='focused_uia_edit':
                fields(loc,'method rect width height dpi','id native_class')
                check(app['schema_version']=='0.4' and kind=='input','UIA 输入框需要 0.4 配置')
                if 'id' in loc:
                    text(loc['id'],128)
                if 'native_class' in loc:
                    text(loc['native_class'],128)
                    check('id' not in loc,'原生单行输入框不使用 AutomationId')
                number(loc['width'],100,10000)
                number(loc['height'],60,10000)
                number(loc['dpi'],72,480)
                rect=loc['rect']
                check(type(rect) is list and len(rect)==4,'输入框位置无效')
                x,y,width,height=rect
                number(x,0,loc['width']-1)
                number(y,0,loc['height']-1)
                number(width,4,loc['width']-x)
                number(height,4,loc['height']-y)
            else:
                fields(loc,'method anchor x y dpi width height')
                check(kind=='button' and method=='anchor' and loc['anchor'] in
                      ('top_left','top_right','bottom_left','bottom_right'),'锚点类型错误')
                number(loc['width'],100,10000)
                number(loc['height'],60,10000)
                number(loc['dpi'],72,480)
                number(loc['x'],0,loc['width']-1)
                number(loc['y'],0,loc['height']-1)
        for f in functions.values():
            fields(f,'name page steps')
            text(f['name'])
            check(f['page'] in pages,'功能引用未知页面')
            self.steps(f['steps'],f['page'],False)
        for wid,w in workflows.items():
            fields(w,'name page steps parameters','goal')
            text(w['name'])
            check(w['page'] in pages,'流程引用未知页面')
            check(w['parameters'] in ({},{'text':'string'}),'只接受可选的 text 字符串参数')
            self.steps(w['steps'],w['page'],True)
            if 'goal' in w:
                check(not any(s['action']=='TRANSITION' for s in w['steps']),'跨页流程不能跳过中间页面')
                fields(w['goal'],'target equals')
                self.control(w['goal']['target'],w['page'],('input','text'))
            self.compile(wid,'demo' if w['parameters'] else '')

    def control(self,target,page,types):
        c=self.controls.get(identifier(target))
        check(c and c['page_id']==page and c['type'] in types,'目标不存在或控件类型、页面错误')

    def method(self,m,page):
        if m['action']=='HOTKEY':
            fields(m,'action sequence focus')
            check(m['focus'] in ('non_edit','editor'),'请选择快捷键焦点条件')
            try:hotkeys.validate(m['sequence'])
            except ValueError as exc:raise Invalid(str(exc)) from None
        else:
            fields(m,'action target')
            check(m['action']=='CLICK','备用操作只支持单击或快捷键')
            self.control(m['target'],page,('button',))

    def steps(self,steps,page,allow_call):
        check(type(steps) is list and 1<=len(steps)<=32,'步骤数无效')
        prev=0
        parents=[]
        for s in steps:
            action=s['action']
            number(s['step'],prev+1,9999)
            prev=s['step']
            if action=='TRANSITION':
                check(allow_call and self.app['schema_version'] in ('0.3','0.4'),
                      '换页只能出现在 0.3 及以上流程中')
                fields(s,'step action via page')
                dest=identifier(s['page'])
                via=s['via']
                check(dest in self.pages and dest!=page,'无效的目标页面')
                check(via in ('same','owned','new','return'),'未知的窗口切换方式')
                if via in ('owned','new'):
                    check(self.pages[dest].get('exact'),'新窗口必须按完整标题匹配')
                    check(len(parents)<3,'窗口嵌套超过三层')
                    parents.append(page)
                elif via=='return':
                    check(parents and parents.pop()==dest,'必须按打开顺序逐层返回原页面')
                else:
                    check(self.pages[dest].get('exact') or 'marker' in self.pages[dest],
                          '同窗口换页需完整标题或 UIA 特征')
                page=dest
                continue
            if allow_call and action=='CALL':
                fields(s,'step action target')
                f=self.functions.get(identifier(s['target']))
                check(f and f['page']==page,'功能不存在或页面不符')
                continue
            if action in ('HOTKEY','CHOOSE'):
                check(self.app['schema_version']!='0.1','快捷键和多方法需使用 0.2 及以上配置')
                if action=='HOTKEY':
                    self.method({k:v for k,v in s.items() if k!='step'},page)
                else:
                    fields(s,'step action methods')
                    methods=s['methods']
                    check(type(methods) is list and 1<=len(methods)<=3,'需要 1～3 种执行方法')
                    for m in methods:self.method(m,page)
                continue
            if action=='READ_SELECTION':
                check(self.app['schema_version']!='0.1','选区检查需使用 0.2 及以上配置')
                fields(s,'step action target')
                self.control(s['target'],page,('input',))
                check(self.controls[s['target']]['locator']['method']=='focused_editor',
                      '选区检查需要原生多行编辑区')
                continue
            check(action in ACTIONS,'不允许的动作')
            arg=ACTIONS[action]
            targets={'INPUT':('input',),'CLICK':('button',),'HOVER':('button',),
                     'CHECK_TEXT':('text','input'),'READ_TEXT':('text','input'),
                     'SUBMIT_TEXT':('input',)}
            guarded=allow_call and self.app['schema_version']=='0.4'
            if action=='CHECK_TEXT':
                check(guarded,'输入前置条件只能出现在 0.4 流程中')
            fields(s,'step action'+(' target' if action in targets else '')+
                   (' '+arg if arg else ''),'changed' if guarded and action=='READ_TEXT' else '')
            if 'changed' in s:
                check(s['changed'] is True,'changed 必须为 true')
            if action in targets:self.control(s['target'],page,targets[action])
            if action=='SUBMIT_TEXT':
                check(guarded and self.controls[s['target']]['locator']['method']=='focused_uia_edit',
                      '提交文字需要 0.4 流程及固定的 UIA 输入框')
            if arg=='key':check(s[arg] in KEYS,'不允许的键')
            if arg=='ms':number(s[arg],10,3000)
            if arg in ('value','equals'):text(s[arg],80)

    def compile(self,wid,value=''):
        w=self.workflows[wid]
        if w['parameters']:text(value,80)
        else:check(value=='','此流程无参数')
        def resolve(s):
            item=dict(s)
            for key in ('equals','value'):
                if key in item and '${' in item[key]:
                    check(item[key]=='${text}' and w['parameters'],'未知参数')
                    item[key]=value
            return item
        flat=[]
        for s in w['steps']:
            if s['action']=='CALL':
                for child in self.functions[s['target']]['steps']:
                    flat.append(dict(resolve(child),step=f"{s['step']}.{child['step']}"))
            else:
                flat.append(resolve(s))
        cost=sum(max(len(m.get('sequence',[None])) for m in s.get('methods',[s])) for s in flat)
        check(cost<=32,'展开后超过 32 步（每组快捷键占一步）')
        check(sum(s['action']=='INPUT' for s in flat)<=1,'一次最多输入一段文本')
        goal=resolve(w['goal']) if 'goal' in w else None
        if goal:
            text(goal['equals'],80)
            check(flat[-1]['action']=='READ_TEXT' and all(flat[-1][k]==v for k,v in goal.items()),
                  '最后一步必须核实目标')
        route=False
        depth=0
        for i,step in enumerate(flat):
            if step['action']=='SUBMIT_TEXT':
                check(i>0 and flat[i-1]['action']=='READ_TEXT'
                      and flat[i-1]['target']==step['target'] and flat[i-1]['equals']==step['equals'],
                      '提交前必须读回同一输入框中的完整文字')
            if step['action']=='CHECK_TEXT' or step.get('changed'):
                start=i if step['action']=='CHECK_TEXT' else i-2
                check(start>=0 and start+2<len(flat),'状态变化核验缺少前置条件或输入')
                before,action,after=flat[start:start+3]
                check(before['action']=='CHECK_TEXT' and after['action']=='READ_TEXT' and
                      after.get('changed') and before['target']==after['target'] and
                      before['equals']!=after['equals'], '状态变化核验需要同一读数的不同前后值')
                check(action['action'] in ('CLICK','PRESS','INPUT','HOTKEY','CHOOSE') and
                      all(len(m.get('sequence',[None]))==1 for m in action.get('methods',[action])),
                      '状态变化核验需要恰好一次输入')
                check(goal is None,'状态变化核验不能与目标跳过条件共用')
            if step['action']=='TRANSITION':
                route=True
                check(i>0 and flat[i-1]['action'] in ('CLICK','PRESS','HOTKEY','CHOOSE'),
                      '页面切换须紧跟点击或按键')
                trigger=flat[i-1]
                check(all(len(m.get('sequence',[None]))==1 for m in trigger.get('methods',[trigger])),
                      '用单组按键触发切换，不能在等待之前继续输入')
                depth+={'new':1,'owned':1,'same':0,'return':-1}[step['via']]
            if depth and step['action']=='SCREENSHOT':
                raise Invalid('不能将子窗口截图用于原窗口')
        return Plan(self.app,self.pages[w['page']],self.controls,w['name'],tuple(flat),goal,
                    self.pages if route else None)


if __name__=='__main__':
    import sys
    failed=False
    for folder in sorted(ROOT.iterdir()):
        if not folder.is_dir():continue
        try:
            profile=load(folder)
        except Invalid as exc:
            print('E4002',exc)
            failed=True
            continue
        for wid,workflow in profile.workflows.items():
            print(folder.name,wid,workflow['name'],'OK')
    sys.exit(int(failed))
