"""Portable, declarative words. No desktop access, paths or execution here."""
from copy import deepcopy
import hashlib
import json
import re

import lessons
import profiles as pf
from profiles import check, fields, text

LIMIT = 256 * 1024
BUILTINS = {
    'calculator.exe': {'clear': '清零'},
    'notepad.exe': {'write': '写入空白文档', 'select': '全选正文'},
    'qqlive.exe': {'play': '播放', 'pause': '暂停'},
}
NAMES = {'calculator.exe': '计算器', 'notepad.exe': '记事本', 'qqlive.exe': '腾讯视频'}


def application(exe, cls, title):
    key = exe.casefold()
    if key == 'calculatorapp.exe' or (key == 'applicationframehost.exe' and
            cls == 'ApplicationFrameWindow' and title.casefold() in ('计算器', 'calculator')):
        return 'calculator.exe'
    return key


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def clean(value, limit=64):
    text(value, limit)
    check(value.strip() and not any(c in value for c in ('/', '\\', ':', '$', '@')),
          '请移除路径、地址或特殊字符后再分享')
    return value


def executable(value):
    check(re.fullmatch(r'[\w .()+-]+[.]exe', clean(value), re.I) and value == value.strip(),
          '软件标识应为不带路径的程序文件名')
    return value


def bind(word, identity):
    """Generate and validate a fresh local lesson, bound to one exact window."""
    exe, cls, title = identity
    fields(word, 'name methods verify', 'result_id expected before')
    clean(word['name'])
    methods = word['methods']
    check(type(methods) is list and 1 <= len(methods) <= 2, '方法数量无效')
    kinds = []
    for method in methods:
        check(type(method) is dict, '方法无效')
        if method.get('action') == 'HOTKEY':
            fields(method, 'action sequence focus')
            check(type(method['sequence']) is list and len(method['sequence']) == 1,
                  '共享功能只允许一组快捷键')
            kinds.append('key')
        else:
            fields(method, 'method id')
            check(method['method'] == 'uia', '仅可分享快捷键或控件')
            pf.identifier(method['id'])
            kinds.append('uia')
    check(kinds in (['key'], ['uia'], ['key', 'uia']), '请按快捷键、控件顺序提供不同方法')
    if word['verify'] in ('integer', 'plain'):
        fields(word, 'name methods verify result_id expected', 'before')
        pf.identifier(word['result_id'])
        clean(word['expected'], 80)
        if 'before' in word:
            clean(word['before'], 80)
            check(word['before'] != word['expected'], '前后读数不能相同')
    else:
        fields(word, 'name methods verify')
        check(word['verify'] in ('manual', 'selection'), '核验方式无效')
    doc = lessons.build(exe=exe, cls=cls, title=title, exact=True, **deepcopy(word))
    profile = pf.Profile(**doc)
    profile.compile('W1')
    return profile


def portable(profile):
    """Check the full original recipe before projecting away local coordinates."""
    flow = profile.workflows['W1']
    page = profile.pages['P1']
    choices = profile.functions['F1']['steps'][0]['methods']
    methods = [m if m['action'] == 'HOTKEY' else profile.controls[m['target']]['locator']
               for m in choices]
    last = flow['steps'][-1]
    word = dict(name=flow['name'], methods=methods,
                verify={'SCREENSHOT':'manual', 'READ_TEXT':'plain',
                        'READ_SELECTION':'selection'}[last['action']])
    if word['verify'] == 'plain':
        loc = profile.controls['V1']['locator']
        word.update(result_id=loc['id'], verify=loc['format'], expected=last['equals'])
        if flow['steps'][0]['action'] == 'CHECK_TEXT':
            word['before'] = flow['steps'][0]['equals']
    doc = lessons.build(exe=profile.app['processes'][0], cls=page['classes'][0],
                        title=page['titles'][0], exact=page.get('exact', False), **word)
    check(vars(profile) == doc, '仅支持标准单功能')
    word['methods'] = [m for m in methods if m.get('method') != 'anchor']
    bind(word, ('Example.exe', 'Example', 'Example'))
    return deepcopy(word)


def parse(data):
    check(type(data) is bytes and 0 < len(data) <= LIMIT, '词典应小于等于 256 KB')
    try:
        obj = json.loads(data.decode('utf-8-sig'), object_pairs_hook=pf.unique)
        fields(obj, 'version software words')
        check(obj['version'] == '1.0', '不支持的词典版本')
        exe = executable(obj['software'])
        words = obj['words']
        check(type(words) is list and 1 <= len(words) <= 64, '每本词典应有 1～64 个功能')
        seen = set()
        for word in words:
            if type(word) is dict and 'builtin' in word:
                fields(word, 'builtin')
                check(word['builtin'] in BUILTINS.get(exe.casefold(), {}), '内置功能与软件不符')
            else:
                bind(word, (exe, 'Example', 'Example'))
            key = digest(word)
            check(key not in seen, '词典包含重复功能')
            seen.add(key)
        return obj
    except (KeyError, TypeError, AttributeError, RecursionError, UnicodeError) as exc:
        raise pf.Invalid('词典内容无效') from exc


def encode(software, words):
    payload = dict(version='1.0', software=software, words=words)
    data = json.dumps(payload, ensure_ascii=False, indent=2).encode()
    parse(data)
    return data
