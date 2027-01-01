"""Bounded shortcuts. Capture is local to a focused Tk widget, never a global hook."""
from core import Halt

MODS={'CTRL':17,'ALT':18,'SHIFT':16}
KEYS={**{chr(n):n for n in (*range(48,58),*range(65,91))},
      **{f'F{i}':111+i for i in range(1,13) if i!=8},
      'SPACE':32,'ENTER':13,'ESC':27,'TAB':9,'BACKSPACE':8,
      'HOME':36,'END':35,'LEFT':37,'RIGHT':39,'UP':38,'DOWN':40,
      'PAGEUP':33,'PAGEDOWN':34,'ADD':107,'SUBTRACT':109,
      'MULTIPLY':106,'DIVIDE':111,'PLUS':187,'MINUS':189,
      'COMMA':188,'PERIOD':190,'SLASH':191}
EXTENDED={33,34,35,36,37,38,39,40,111}
NAMES={v:k for k,v in KEYS.items()}
MOD_VKS={16,17,18,160,161,162,163,164,165}


def validate(sequence):
    if type(sequence) is not list or not 1<=len(sequence)<=8:
        raise ValueError('每个快捷键序列需要 1～8 组按键')
    for chord in sequence:
        if (type(chord) is not list or not 1<=len(chord)<=4
                or not all(type(k) is str for k in chord)
                or chord[-1] not in KEYS or chord[:-1]!=[m for m in MODS if m in chord]):
            raise ValueError('请按 Ctrl、Alt、Shift、主键的顺序录入，F8 保留停止')
        if (('ALT' in chord and chord[-1] in ('TAB','ESC','F4','SPACE'))
                or ('CTRL' in chord and chord[-1]=='ESC')):
            raise ValueError('不支持此系统快捷键')


def from_event(vk,pressed):
    if vk in MOD_VKS:return None
    if vk not in NAMES or pressed(91) or pressed(92):
        raise ValueError('不支持此按键，F8 仅用于停止')
    chord=[name for name,code in MODS.items() if pressed(code)]+[NAMES[vk]]
    validate([chord])
    return chord


def describe(sequence):
    return ' → '.join('+'.join(c) for c in sequence)

def from_accelerator(value):
    """Accept only a single chord in the existing Windows key vocabulary."""
    if not isinstance(value,str) or not value:
        return None
    chord=[part.strip().upper() for part in value.split('+')]
    try:
        validate([chord])
    except ValueError:
        return None
    return chord


def send(win,chord):
    """Submit one chord atomically. After a short write only release held keys."""
    validate([chord])
    codes=[MODS[k] for k in chord[:-1]]+[KEYS[chord[-1]]]
    def write(events):
        inputs=(win.INPUT*len(events))(*[
            win.INPUT(1,win.INPUTDATA(k=win.KEY(vk,0,flag|int(vk in EXTENDED),0,0)))
            for vk,flag in events])
        import ctypes
        return win.send(len(inputs),inputs,ctypes.sizeof(win.INPUT))
    events=[(vk,0) for vk in codes]+[(vk,2) for vk in reversed(codes)]
    n=write(events)
    if n!=len(events):
        held=codes[:min(n,len(events)-n)]
        if held:
            write([(vk,2) for vk in reversed(held)])
        raise Halt('快捷键未完整送达，请检查按键状态，勿重试')
