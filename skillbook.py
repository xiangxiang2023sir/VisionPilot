"""Local word catalog and one-shot previews, shared by Tk and in-process callers."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import uuid

import dictionary as fmt
import lessons
from core import Halt
from navigation import matches
import profiles as pf
from profiles import check


def builtin_plans():
    calc = pf.load(pf.ROOT/'Calculator')
    clear = dict(name='清零', page='P001', parameters={},
                 steps=[dict(step=10, action='CALL', target='F001')])
    calc = pf.Profile(calc.app, calc.pages, calc.controls, calc.functions, {'clear': clear})
    note = pf.load(pf.ROOT/'Notepad')
    return {'clear': (calc, 'clear'), 'write': (note, 'W001'), 'select': (note, 'W002')}


class SkillBook:
    def __init__(self, api):
        self.api = api
        self.path = None if api.demo else lessons.root().parent/'Library'/'index.json'
        self.state = dict(apps={}, imports={}, verified={}, labels={})
        self.pending = self.running = self.transfer = None
        if self.path and self.path.exists():
            check(not self.path.is_symlink(), '本地词典索引不能为链接')
            state = json.loads(self.path.read_text(encoding='utf8'), object_pairs_hook=pf.unique)
            pf.fields(state, 'apps imports verified labels')
            check(all(type(v) is dict for v in state.values()), '本地词典索引损坏')
            self.state = state

    def _save(self, **changes):
        state = dict(self.state, **changes)
        if self.path:
            self.path.parent.mkdir(exist_ok=True, parents=True)
            with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as stream:
                tmp = Path(stream.name)
            try:
                tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf8')
                tmp.replace(self.path)
            finally:
                tmp.unlink(missing_ok=True)
        self.state = state
        self.pending = self.transfer = self.api._draft = None

    def register(self, target, name):
        identity = self.api.describe_window(target)
        key = fmt.application(*identity)
        apps = dict(self.state['apps'])
        apps[key] = pf.text(name.strip())
        self._save(apps=apps)
        return key

    def _catalog(self):
        self.api._idle()
        entries = {}

        def add(key, app, name, origin, profile=None, wid='W1', word=None):
            parameters = profile.workflows[wid]['parameters'] if profile else {}
            fingerprint = fmt.digest(vars(profile) if profile else word)
            row = dict(id=key, software=app, name=self.state['labels'].get(key, name),
                       source=origin, parameters=dict(parameters), portable=word is not None,
                       verified=self.state['verified'].get(key) == fingerprint)
            row['omits_anchor'] = bool(word and profile and any(
                c['locator']['method'] == 'anchor' for c in profile.controls.values()))
            entries[key] = (row, profile, wid, word, fingerprint)

        plans = builtin_plans()
        for app, group in fmt.BUILTINS.items():
            if self.api.demo and app == 'qqlive.exe':
                continue
            for code, name in group.items():
                profile, wid = plans.get(code, (None, code))
                add('builtin/'+code, app, name, '内置', profile, wid, dict(builtin=code))

        for key, profile, _ in self.api._local_profiles():
            if set(profile.workflows) != {'W1'} or profile.app['app_id'] != 'lesson':
                continue
            page = profile.pages[profile.workflows['W1']['page']]
            app = fmt.application(profile.app['processes'][0], page['classes'][0], page['titles'][0])
            try:
                word = fmt.portable(profile)
            except (KeyError, IndexError, ValueError, TypeError):
                word = None
            add('lesson/'+key+'/W1', app, profile.workflows['W1']['name'], '学习', profile, word=word)

        for app, record in self.state['imports'].items():
            identity = record['identity']
            check(fmt.application(*identity) == app, '导入记录与软件不符')
            for word in record['words']:
                profile = fmt.bind(word, identity)
                add('import/'+fmt.digest([app, word]), app, word['name'], '导入', profile, word=word)
        if not self.api.demo:
            import points
            try:
                rows=points.Library().rows
            except (ValueError, OSError, RuntimeError, RecursionError, Halt):
                rows={}
                self.api._log('无法读取人工示教词典，请检查文件')
            for key,word in rows.items():
                add(key,word['app'],word['name'],'示教点',word=word)
                item=entries[key][0]
                item['portable']=False  # Separate points format with local visual references.
                if word['mode'] in points.SLIDERS or word['mode']=='text':
                    item['parameters']={'text':'string'}
                item['point_mode']=word['mode']
            from exploration import catalog
            for key,title,edge in catalog():
                add(key,edge['app'],title,'探索',word=edge)
                entries[key][0]['portable']=False
        return entries

    def list_skills(self, software=None):
        return [row for row, *_ in self._catalog().values()
                if software is None or row['software'] == software]

    def apps(self):
        apps = {row['software']: fmt.NAMES.get(row['software'], row['software'])
                for row in self.list_skills()}
        return apps | self.state['apps']

    def _entry(self, key):
        entries = self._catalog()
        check(key in entries, '功能已改变，请刷新')
        return entries[key]

    def preview(self, target, key, params=None):
        self.api._check_target(target)
        self.pending = self.transfer = self.api._draft = None
        row, profile, wid, word, fingerprint = self._entry(key)
        params = {} if params is None else params
        check(type(params) is dict and params.keys() == row['parameters'].keys(), '功能参数不匹配')
        identity = self.api.describe_window(target)
        exe, cls, title = identity
        check(fmt.application(*identity) == row['software'], '软件不匹配，请重新选择')
        if row['source']=='示教点':
            import points,point_win
            check(point_win.accepts(self.api.win,target,word),'请选择示教时的窗口或播放器')
            arg=params.get('text','')
            points.parameter(word['mode'],arg)
            result=dict(ticket=uuid.uuid4().hex,target=target,page=word['page'],steps=1,
                        preview=points.describe(word)+(' · 参数 '+arg if arg else '')+
                        '\n请先确认页面。仅执行一次，实际效果需人工核对。')
        elif row['source']=='探索':
            check(cls==word['source'],'请先回到学习时的窗口')
            result=dict(ticket=uuid.uuid4().hex,target=target,page=word['before'],steps=1,
                        preview=f"本机导航 · {word['before']} → {word['after']}\n点击「{word['button']}」一次，并独立核对页面标记。")
        elif profile:
            plan = profile.compile(wid, params.get('text', ''))
            check(exe.casefold() in [p.casefold() for p in plan.app['processes']]
                  and matches(plan.page, cls, title), '窗口不匹配，请切换到学习时的页面')
            result = self.api._preview(target, plan)
        else:
            result = dict(ticket=uuid.uuid4().hex, target=target, page=title, steps=1,
                          preview='使用本机已标定的播放键，检查播放状态。请先在高级工具中记住播放键。')
        result.update(name=row['name'], source=row['source'], software=row['software'])
        self.pending = (result['ticket'], key, target, identity, fingerprint)
        if row['source']=='示教点':
            self.pending+=(arg,)
        return result

    def execute(self, ticket, *, confirmed=False):
        self.api._idle()
        pending, self.pending = self.pending, None
        if not pending or pending[0] != ticket or confirmed is not True:
            self.api._draft = None
            raise pf.Invalid('请重新预览并确认功能')
        _, key, target, identity, fingerprint = pending[:5]
        row, profile, wid, edge, current = self._entry(key)
        check(fingerprint == current and self.api.describe_window(target) == identity,
              '功能或窗口已改变，请重新预览')
        if row['source']=='示教点':
            job=self.api._start('point',target,model=(edge,pending[5]))
        elif row['source']=='探索':
            job=self.api._start('explored',target,model=edge)
        elif profile:
            job = self.api.execute(ticket, confirmed=True)
        else:
            job = self.api.operate(wid, target, confirmed=True)
        self.running = (job, key, fingerprint)
        return job

    def finished(self, job, result):
        if not self.running or self.running[0] != job:
            return
        _, key, fingerprint = self.running
        self.running = None
        verified = dict(self.state['verified'])
        if result['status'] == 'SUCCESS' and result.get('verified', True) and result.get('executed', True):
            verified[key] = fingerprint
        elif result['status'] != 'ALREADY_DONE':
            verified.pop(key, None)
        if verified != self.state['verified']:
            self._save(verified=verified)

    def rename(self, key, name):
        self._entry(key)
        labels = dict(self.state['labels'])
        labels[key] = pf.text(name.strip())
        self._save(labels=labels)

    def remove(self, key, *, confirmed=False):
        row, _, _, word, _ = self._entry(key)
        check(confirmed is True and row['source'] != '内置', '仅可确认删除学习或导入的功能')
        imports = deepcopy(self.state['imports'])
        if row['source']=='示教点':
            from points import Library
            Library().save([],remove=key)
        elif row['source']=='探索':
            from exploration import Journal,path_for,digest
            app=row['software']
            journal=Journal(app,path_for(app))
            for page,record in journal.data['pages'].items():
                for name in list(record['items']):
                    if 'map/'+digest([app,page,name])==key:
                        record['items'][name]['status']='已移除'
            journal.save()
        elif row['source'] == '学习':
            self.api.list_actions()
            self.api.delete_lesson(key, confirmed=True)
        else:
            imports[row['software']]['words'].remove(word)
        self._save(imports=imports, **{k:{i:v for i,v in self.state[k].items() if i != key}
                                      for k in ('labels','verified')})

    def export(self, app, keys):
        entries = self._catalog()
        words = []
        for key in keys:
            check(key in entries, '功能不存在')
            row, _, _, word, _ = entries[key]
            check(row['software'] == app and row['portable'] and word, '只能分享同一软件的可移植功能')
            if 'builtin' not in word:
                word = dict(word, name=row['name'])
            words.append(word)
        return fmt.encode(app, words)

    def preview_import(self, data, target):
        self.api._check_target(target)
        self.pending = self.api._draft = self.transfer = None
        obj = fmt.parse(data)
        identity = self.api.describe_window(target)
        app = fmt.application(*identity)
        check(app == obj['software'].casefold(), '词典与所选软件不符')
        words, descriptions = [], []
        for word in obj['words']:
            if 'builtin' in word:
                self._entry('builtin/'+word['builtin'])
                descriptions.append('已有内置功能 · '+fmt.BUILTINS[app][word['builtin']])
            else:
                plan = fmt.bind(word, identity).compile('W1')
                descriptions.append(plan.name+'\n'+plan.preview())
                words.append(word)
        prior = self.state['imports'].get(app, {}).get('words', [])
        ticket = uuid.uuid4().hex
        self.transfer = (ticket, target, app, identity, words)
        return dict(ticket=ticket, software=app, count=len(words), replaces=len(prior) if words else 0,
                    preview='\n\n'.join(descriptions))

    def install(self, ticket, *, confirmed=False):
        self.api._idle()
        transfer, self.transfer = self.transfer, None
        check(confirmed is True and transfer and transfer[0] == ticket, '请重新预览并确认导入')
        _, target, app, identity, words = transfer
        check(self.api.describe_window(target) == identity, '窗口已改变，请重新导入')
        if not words:
            return
        imports = dict(self.state['imports'])
        old = imports.get(app, {}).get('words', [])
        reset = {'import/'+fmt.digest([app, w]) for w in old+words}
        imports[app] = dict(identity=list(identity), words=words)
        self._save(imports=imports, **{k:{i:v for i,v in self.state[k].items() if i not in reset}
                                      for k in ('labels','verified')})
