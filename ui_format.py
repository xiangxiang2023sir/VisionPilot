"""Pure display helpers for the Tk frontend. No GUI, platform, engine or file access.

Everything here only turns API data into text, colours and geometry. Nothing decides
whether an action may run; the controller and the confirmation dialogs still do that.
"""
import math
import re
from urllib.parse import urlsplit

STATUS_TEXT = {
    'SUCCESS': '成功', 'ALREADY_DONE': '已是目标状态', 'READY': '已就绪',
    'PENDING': '待核实', 'FAILED': '失败', 'STOPPED': '已停止',
}
STATUS_TONE = {
    'SUCCESS': 'ok', 'ALREADY_DONE': 'ok', 'READY': 'ok',
    'PENDING': 'warn', 'FAILED': 'err', 'STOPPED': 'err',
}

# Checked in this order. A pending notice must never look like a plain failure or success.
_PENDING = ('PENDING', '待确认', '待核实', '勿重复', '勿盲目')
_ERROR = ('FAILED', 'STOPPED', '失败', '已停止', '异常', '超时', '无法', '错误', '拒绝',
          '已退出', '已关闭', '遮挡')
_BUSY = ('正在', '执行中')
_WARN = ('请先', '请重新', '请刷新', '请打开', '请选择', '请检查', '请核对', '请确认',
         '已请求停止', '不支持', '未确认', '无效', '已改变', '已变', '过期', '不能')
_OK = ('SUCCESS', 'ALREADY_DONE', 'READY', '通过', '已核实', '已保存', '已删除',
       '截图已更新', '模拟截图', '已记住')


def tone(text):
    """Colour family for a status or log line: ok, warn, err, busy or info."""
    text = str(text)
    for name, words in (('warn', _PENDING), ('err', _ERROR), ('busy', _BUSY),
                        ('warn', _WARN), ('ok', _OK)):
        if any(word in text for word in words):
            return name
    return 'info'


def outcome(result):
    """Summarise an engine.Result dict as (tone, title, message, detail)."""
    status = str(result.get('status', ''))
    title = status + ' · ' + STATUS_TEXT.get(status, '已结束') if status else '已结束'
    parts = ['已执行' if result.get('executed') else '未执行',
             '已核实' if result.get('verified') else '未核实']
    step, action = result.get('step'), result.get('action')
    if step not in (None, '', 0) or action:
        parts.append(f'第 {step} 步 {action or ""}'.rstrip())
    if result.get('error_code'):
        parts.append(str(result['error_code']))
    if result.get('duration_ms') is not None:
        parts.append(f"{result['duration_ms']} ms")
    detail = ' · '.join(parts)
    if status == 'PENDING':
        detail += '\n操作可能已改变应用状态。请先人工核对实际结果，不要直接重跑或补点。'
    return STATUS_TONE.get(status, 'info'), title, str(result.get('message', '')), detail


def fit(iw, ih, w, h, limit=4_000_000):
    """Return (zoom, step) so the image shown is iw*zoom/step wide and fits w x h.

    Frames slightly larger than the view shrink to 3/4 or 2/3 when the enlarged copy Tk
    needs stays under `limit` pixels, otherwise by whole steps like the original preview.
    Small frames may be enlarged up to 3x so a point can be picked precisely.
    """
    if min(iw, ih, w, h) <= 0:
        return 1, 1
    if iw > w or ih > h:
        for zoom, step in ((3, 4), (2, 3)):
            if iw * zoom <= w * step and ih * zoom <= h * step and iw * ih * zoom * zoom <= limit:
                return zoom, step
        return 1, max(1, math.ceil(max(iw / w, ih / h)))
    for zoom, step in ((3, 1), (5, 2), (2, 1), (3, 2), (4, 3)):
        if iw * zoom <= w * step and ih * zoom <= h * step and iw * ih * zoom * zoom <= limit:
            return zoom, step
    return 1, 1


def to_image(x, y, left, top, zoom, step):
    """Canvas position to integer frame pixels. Matches (x-left)*step when zoom is 1."""
    return (x - left) * step // zoom, (y - top) * step // zoom


def to_canvas(x, y, left, top, zoom, step):
    return left + x * zoom / step, top + y * zoom / step


def action_name(row):
    """Strip the application prefix from a list_actions label for grouped lists."""
    label, app = row['label'], row['app']
    for prefix in ('示教 · ' + app + '  /  ', app + '  /  '):
        if label.startswith(prefix):
            return label[len(prefix):]
    return label


def action_groups(rows):
    """Group list_actions rows by source and application, keeping the API order."""
    groups = {}
    for index, row in enumerate(rows):
        name = ('本机示教 · ' if row['local'] else '') + row['app']
        groups.setdefault(name, []).append(index)
    return list(groups.items())


_STEP = re.compile(r'^(\d+(?:\.\d+)?)\s+(\S+)(.*)$')


def preview_lines(text):
    """Split a plan preview into ('step', number, action, rest), ('method', text) or ('text', text)."""
    rows = []
    for line in str(text).splitlines():
        match = _STEP.match(line)
        if match:
            rows.append(('step',) + match.groups())
        elif line.startswith('    '):
            rows.append(('method', line.strip()))
        else:
            rows.append(('text', line))
    return rows


def model_summary(url, name, key):
    """Readable vision endpoint summary. Never returns any part of the key."""
    url, name = url.strip(), name.strip()
    if not url or not name:
        return '未配置 · 仅真实模式可用' if not (url or name) else '配置不完整'
    host = urlsplit(url).netloc or url[:40]
    return f"{host} · {name} · {'已填密钥' if key.strip() else '无密钥'}"


def short(text, size):
    text = str(text)
    return text if len(text) <= size else text[:max(1, size - 1)] + '…'
