"""Shared Tk theme and small widget helpers. Display only: no API, desktop or file access."""
import tkinter as tk
from tkinter import ttk

P = dict(
    bg='#eef2f6', surface='#ffffff', border='#d6dee7', line='#e8edf2', hover='#f3f6f9', button='#f6f8fa',
    text='#142a3b', sub='#4f6274', muted='#8393a3',
    brand='#0f766e', brand_hover='#0b5f58', brand_soft='#e2f2ef', brand_off='#b7cbc8',
    header='#10263a', header_2='#1a3a55', header_sub='#9fb8cc',
    ok='#157f3c', ok_soft='#e5f4ea', warn='#a85b06', warn_soft='#fff2d9',
    err='#c0362c', err_soft='#fdeceb', busy='#1f5fd1', busy_soft='#e5eefc',
    info='#3d5a73', info_soft='#ebf1f7',
    canvas='#13222f', canvas_2='#1b2f40', canvas_text='#c3d6e4', canvas_sub='#7f98ab',
    demo='#f6c453', demo_text='#3a2a00', mark='#ffb343', mark_2='#ff5748',
)
TONE = {name: (P[name], P[name + '_soft']) for name in ('ok', 'warn', 'err', 'busy', 'info')}
FAMILY = 'Microsoft YaHei UI'
FONT = (FAMILY, 10)
SMALL = (FAMILY, 9)
BOLD = (FAMILY, 10, 'bold')
TITLE = (FAMILY, 13, 'bold')
BRAND = ('Segoe UI Semibold', 15)


def factor(widget):
    """Pixels per 96 DPI unit. Fonts scale by themselves, paddings need this."""
    try:
        return max(1.0, float(widget.winfo_fpixels('1i')) / 96)
    except (TypeError, ValueError):
        return 1.0


class Theme:
    def __init__(self, root):
        self.factor = factor(root)

    def px(self, n):
        return int(round(n * self.factor))


def setup(root):
    """Install the ttk styles once per process and return a Theme for pixel sizes."""
    theme = Theme(root)
    px = theme.px
    root.configure(bg=P['bg'])
    root.option_add('*TCombobox*Listbox.font', FONT)
    root.option_add('*TCombobox*Listbox.background', P['surface'])
    root.option_add('*TCombobox*Listbox.foreground', P['text'])
    root.option_add('*TCombobox*Listbox.selectBackground', P['brand'])
    root.option_add('*TCombobox*Listbox.selectForeground', 'white')
    s = ttk.Style(root)
    s.theme_use('clam')
    s.configure('.', font=FONT, background=P['bg'], foreground=P['text'], bordercolor=P['border'],
                lightcolor=P['bg'], darkcolor=P['bg'], troughcolor=P['line'], focuscolor=P['brand'],
                selectbackground=P['brand'], selectforeground='white', insertcolor=P['text'])
    s.configure('TFrame', background=P['bg'])
    s.configure('Card.TFrame', background=P['surface'])
    s.configure('TLabel', background=P['bg'], foreground=P['text'])
    s.configure('Card.TLabel', background=P['surface'])
    s.configure('Muted.TLabel', background=P['surface'], foreground=P['muted'], font=SMALL)
    # clam draws the outline in bordercolor; light/dark match the fill so no bevel shows.
    button = dict(padding=(px(12), px(5)), background=P['button'], foreground=P['text'],
                  bordercolor='#c9d3de', lightcolor=P['button'], darkcolor=P['button'],
                  focusthickness=1, anchor='center')
    s.configure('TButton', **button)
    s.map('TButton', background=[('disabled', '#f3f5f8'), ('pressed', '#dfe7ee'), ('active', '#ebf0f5')],
          foreground=[('disabled', '#a6b2be')],
          bordercolor=[('disabled', '#dde3ea'), ('active', '#9fb1c2')],
          lightcolor=[('disabled', '#f3f5f8'), ('pressed', '#dfe7ee'), ('active', '#ebf0f5')],
          darkcolor=[('disabled', '#f3f5f8'), ('pressed', '#dfe7ee'), ('active', '#ebf0f5')])
    s.configure('Primary.TButton', background=P['brand'], foreground='white', bordercolor=P['brand'],
                lightcolor=P['brand'], darkcolor=P['brand'])
    s.map('Primary.TButton', background=[('disabled', P['brand_off']), ('pressed', '#08514b'),
                                         ('active', P['brand_hover'])],
          foreground=[('disabled', '#f2f6f6')],
          bordercolor=[('disabled', P['brand_off']), ('active', P['brand_hover'])],
          lightcolor=[('disabled', P['brand_off']), ('active', P['brand_hover'])],
          darkcolor=[('disabled', P['brand_off']), ('active', P['brand_hover'])])
    s.configure('Danger.TButton', foreground=P['err'])
    s.map('Danger.TButton', background=[('disabled', '#f3f5f8'), ('active', P['err_soft'])],
          foreground=[('disabled', '#c4a9a6')], bordercolor=[('active', '#e7b3ae')],
          lightcolor=[('disabled', '#f3f5f8'), ('active', P['err_soft'])],
          darkcolor=[('disabled', '#f3f5f8'), ('active', P['err_soft'])])
    s.configure('Ghost.TButton', padding=(px(8), px(2)), font=SMALL, foreground=P['sub'],
                background=P['surface'], bordercolor=P['surface'], lightcolor=P['surface'],
                darkcolor=P['surface'])
    s.map('Ghost.TButton', background=[('active', P['line'])], bordercolor=[('active', P['line'])],
          lightcolor=[('active', P['line'])], darkcolor=[('active', P['line'])])
    for name, bg, fg, active in (('Stop.TButton', P['header_2'], '#ffd2cc', '#23496a'),
                                 ('StopLive.TButton', '#d92d20', 'white', '#b42318')):
        s.configure(name, padding=(px(14), px(5)), background=bg, foreground=fg, bordercolor=bg,
                    lightcolor=bg, darkcolor=bg, font=BOLD, focuscolor=fg)
        s.map(name, background=[('pressed', active), ('active', active)],
              bordercolor=[('active', active)], lightcolor=[('active', active)],
              darkcolor=[('active', active)])
    field = dict(fieldbackground=P['surface'], bordercolor=P['border'], lightcolor=P['surface'],
                 darkcolor=P['surface'], padding=px(5))
    s.configure('TEntry', **field)
    s.map('TEntry', bordercolor=[('focus', P['brand'])], lightcolor=[('focus', P['brand'])],
          fieldbackground=[('disabled', '#f3f5f8'), ('readonly', '#f7f9fb')],
          foreground=[('disabled', '#a6b2be')])
    s.configure('TCombobox', arrowcolor=P['sub'], background=P['surface'], **field)
    s.map('TCombobox', fieldbackground=[('disabled', '#f3f5f8'), ('readonly', P['surface'])],
          foreground=[('disabled', '#a6b2be')], bordercolor=[('focus', P['brand'])],
          lightcolor=[('focus', P['brand'])], background=[('active', P['hover'])],
          selectbackground=[('readonly', P['surface'])], selectforeground=[('readonly', P['text'])])
    s.configure('TCheckbutton', background=P['surface'], foreground=P['text'],
                indicatorbackground=P['surface'], indicatorforeground=P['brand'])
    s.map('TCheckbutton', foreground=[('disabled', '#a6b2be')],
          indicatorbackground=[('disabled', '#f3f5f8'), ('selected', P['surface'])],
          background=[('active', P['surface'])])
    s.configure('TNotebook', background=P['bg'], borderwidth=0, tabmargins=(0, 0, 0, 0))
    s.configure('TNotebook.Tab', padding=(px(14), px(5)), background='#dde5ed', foreground=P['sub'],
                bordercolor=P['border'], lightcolor='#dde5ed', darkcolor='#dde5ed')
    s.map('TNotebook.Tab', background=[('selected', P['surface']), ('active', '#e7edf3')],
          foreground=[('selected', P['brand'])], lightcolor=[('selected', P['surface'])],
          expand=[('selected', (0, px(2), 0, 0))])
    s.configure('Treeview', background=P['surface'], fieldbackground=P['surface'], foreground=P['text'],
                rowheight=px(28), bordercolor=P['surface'], lightcolor=P['surface'], darkcolor=P['surface'])
    s.map('Treeview', background=[('selected', P['brand_soft'])], foreground=[('selected', P['brand'])])
    s.layout('Treeview', [('Treeview.treearea', {'sticky': 'nswe'})])
    s.configure('TPanedwindow', background=P['bg'])
    s.configure('Sash', sashthickness=px(9), gripcount=0, background=P['bg'])
    s.configure('Vertical.TScrollbar', troughcolor=P['surface'], background='#d3dbe4',
                bordercolor=P['surface'], lightcolor='#d3dbe4', darkcolor='#d3dbe4',
                arrowcolor=P['sub'], gripcount=0)
    s.map('Vertical.TScrollbar', background=[('active', '#b9c6d3')])
    s.configure('Busy.Horizontal.TProgressbar', troughcolor=P['header_2'], background='#5fd4c4',
                bordercolor=P['header'], lightcolor='#5fd4c4', darkcolor='#5fd4c4', thickness=px(5))
    return theme


def scroll_area(parent, bg, padx=0, pady=0):
    """A frame that scrolls vertically only when its content is taller than the space.

    Returns (outer, inner): place `outer`, fill `inner`. Keeps every control reachable at
    150% scaling or on short screens without shrinking the layout for everyone.
    """
    outer = tk.Frame(parent, bg=bg)
    view = tk.Canvas(outer, bg=bg, highlightthickness=0, bd=0, height=int(160 * factor(parent)))
    bar = ttk.Scrollbar(outer, orient='vertical', command=view.yview)
    inner = tk.Frame(view, bg=bg, padx=padx, pady=pady)
    item = view.create_window(0, 0, window=inner, anchor='nw')
    view.configure(yscrollcommand=bar.set)
    view.pack(side='left', fill='both', expand=True)

    def sync(_=None):
        view.configure(scrollregion=(0, 0, inner.winfo_reqwidth(), inner.winfo_reqheight()),
                       width=inner.winfo_reqwidth())
        tall = inner.winfo_reqheight() > view.winfo_height() > 1
        if tall and not bar.winfo_manager():
            bar.pack(side='right', fill='y', before=view)
        elif not tall and bar.winfo_manager():
            bar.pack_forget()
            view.yview_moveto(0)

    def wheel(event):
        if bar.winfo_manager():
            view.yview_scroll(-1 if event.delta > 0 else 1, 'units')

    inner.bind('<Configure>', sync)
    view.bind('<Configure>', lambda e: (view.itemconfigure(item, width=e.width), sync()))
    outer.bind('<Enter>', lambda e: view.bind_all('<MouseWheel>', wheel))
    outer.bind('<Leave>', lambda e: view.unbind_all('<MouseWheel>'))
    return outer, inner


def card(parent, bg=None):
    return tk.Frame(parent, bg=bg or P['surface'], highlightthickness=1, bd=0,
                    highlightbackground=P['border'], highlightcolor=P['border'])


def text(parent, value='', *, bg=None, fg=None, font=None, wrap=0, **kw):
    """A plain label. Pass textvariable= instead of value for live text."""
    return tk.Label(parent, text=value, bg=bg or P['surface'], fg=fg or P['text'],
                    font=font or FONT, anchor='w', justify='left', wraplength=wrap, **kw)


def badge(parent, value, tone='info', bg=None):
    fg, soft = TONE[tone]
    return tk.Label(parent, text=value, bg=soft, fg=fg, font=(FAMILY, 9, 'bold'),
                    padx=6, pady=1)


def paint_badge(label, value, tone):
    fg, soft = TONE[tone]
    label.configure(text=value, fg=fg, bg=soft)


def tip(widget, value, when=None):
    """Hover help. `when` returns False while a task runs so no popup covers a target."""
    state = dict(win=None, job=None)

    def show():
        state['job'] = None
        if state['win'] is not None or (when and not when()):
            return
        words = value() if callable(value) else value
        if not words or not widget.winfo_viewable():
            return
        win = tk.Toplevel(widget)
        win.wm_overrideredirect(True)
        tk.Label(win, text=words, bg=P['header'], fg='white', font=SMALL, justify='left',
                 padx=8, pady=5, wraplength=int(300 * factor(widget))).pack()
        x = widget.winfo_rootx() + int(10 * factor(widget))
        y = widget.winfo_rooty() + widget.winfo_height() + int(4 * factor(widget))
        win.geometry(f'+{x}+{y}')
        state['win'] = win

    def hide(_=None):
        if state['job'] is not None:
            widget.after_cancel(state['job'])
            state['job'] = None
        if state['win'] is not None:
            state['win'].destroy()
            state['win'] = None

    def enter(_):
        hide()
        state['job'] = widget.after(450, show)

    widget.bind('<Enter>', enter, add='+')
    widget.bind('<Leave>', hide, add='+')
    widget.bind('<ButtonPress>', hide, add='+')
    widget.bind('<Destroy>', hide, add='+')


def place(win, parent, width=0, height=0):
    """Centre a dialog over its owner and keep the whole dialog, including buttons, on screen."""
    win.update_idletasks()
    f = factor(win)
    sw, sh = int(win.winfo_screenwidth()), int(win.winfo_screenheight())
    w = min(max(int(width * f), int(win.winfo_reqwidth())), sw - 16)
    h = min(max(int(height * f), int(win.winfo_reqheight())), sh - 80)
    top = parent.winfo_toplevel()
    x = int(top.winfo_rootx()) + (int(top.winfo_width()) - w) // 2
    y = int(top.winfo_rooty()) + (int(top.winfo_height()) - h) // 3
    x = max(8, min(x, sw - w - 8))
    y = max(8, min(y, sh - h - 64))
    win.geometry(f'{w}x{h}+{x}+{y}')


def dialog(parent, title, demo=False):
    win = tk.Toplevel(parent)
    win.title('VisionPilot   /   ' + title + ('   [离线演示]' if demo else ''))
    win.transient(parent)
    win.configure(bg=P['bg'])
    return win


def heading(parent, title, subtitle='', demo=False, bg=None):
    """Dialog header: title, optional demo badge and a muted subtitle."""
    bg = bg or P['bg']
    row = tk.Frame(parent, bg=bg)
    row.pack(fill='x')
    tk.Label(row, text=title, bg=bg, fg=P['text'], font=TITLE).pack(side='left')
    if demo:
        tk.Label(row, text='离线演示', bg=P['demo'], fg=P['demo_text'], font=(FAMILY, 9, 'bold'),
                 padx=6, pady=1).pack(side='left', padx=8)
    if subtitle:
        text(parent, subtitle, bg=bg, fg=P['sub'], font=SMALL).pack(fill='x', pady=(2, 0))
    return row


def set_text(box, value, tags=None):
    """Replace a read-only Text widget. `tags` is a list of (text, tag) pieces."""
    box.configure(state='normal')
    box.delete('1.0', 'end')
    if tags is None:
        box.insert('1.0', value)
    else:
        for piece, tag in tags:
            box.insert('end', piece, tag)
    box.configure(state='disabled')
