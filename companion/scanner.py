"""Scanner frame: a neon box the user drags over part of the screen so Saber focuses her work there."""
from .user import USER_NAME, USER_AR, DISCORD_NAME
import tkinter as tk

CLEAR = '#010203'
CYAN, PINK, YELLOW, INK = '#15151c', '#ff2a3c', '#15151c', '#f2ede4'
MONO = 'Bahnschrift'
TAB = 26


class ScannerFrame:
    def __init__(self, app):
        self.app = app
        region = app.settings.get('scan_region') or [400, 250, 640, 400]
        x, y, w, h = [int(v) for v in region]
        win = self.window = tk.Toplevel(app.root)
        win.title('Saber Companion · Scanner')
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        win.attributes('-transparentcolor', CLEAR)
        win.configure(bg=CLEAR)
        win.geometry(f'{w}x{h + TAB}+{x}+{y - TAB}')
        c = self.canvas = tk.Canvas(win, bg=CLEAR, highlightthickness=0)
        c.pack(fill='both', expand=True)
        c.bind('<Configure>', lambda e: self.draw())
        self.t = 0
        self.drag = None
        c.tag_bind('tab', '<Button-1>', self.start_move)
        c.tag_bind('tab', '<B1-Motion>', self.move)
        c.tag_bind('tab', '<ButtonRelease-1>', lambda e: self.save())
        c.tag_bind('grip', '<Button-1>', self.start_resize)
        c.tag_bind('grip', '<B1-Motion>', self.resize)
        c.tag_bind('grip', '<ButtonRelease-1>', lambda e: self.save())
        c.tag_bind('close', '<Button-1>', lambda e: app.toggle_scanner(False))
        for tag, cursor in (('tab', 'fleur'), ('grip', 'size_nw_se'), ('close', 'hand2')):
            c.tag_bind(tag, '<Enter>', lambda e, cur=cursor: c.configure(cursor=cur))
            c.tag_bind(tag, '<Leave>', lambda e: c.configure(cursor=''))
        self.animate()

    def draw(self):
        c = self.canvas
        c.delete('static')
        w, h = c.winfo_width(), c.winfo_height()
        if w < 10:
            return
        top = TAB
        # tab with title and close
        c.create_polygon(0, 0, 250, 0, 262, TAB - 2, 0, TAB - 2, fill=INK, outline=CYAN, tags=('static', 'tab'))
        c.create_text(10, TAB // 2, text='◢ SABER // SCAN ZONE', anchor='w', fill=CYAN, font=('Bahnschrift SemiBold', 10), tags=('static', 'tab'))
        c.create_rectangle(w - 28, 0, w, TAB - 2, fill=INK, outline=PINK, tags=('static', 'close'))
        c.create_text(w - 14, TAB // 2, text='✕', fill=PINK, font=('Bahnschrift SemiBold', 11), tags=('static', 'close'))
        # thin frame + bright corner brackets
        c.create_rectangle(1, top, w - 2, h - 2, outline='#ff2a3c', tags='static')
        size = 26
        for (x, y, dx, dy, color) in ((1, top, 1, 1, CYAN), (w - 2, top, -1, 1, PINK),
                                       (1, h - 2, 1, -1, PINK), (w - 2, h - 2, -1, -1, CYAN)):
            c.create_line(x, y + dy * size, x, y, x + dx * size, y, fill=color, width=3, tags='static')
        # side ticks
        for i in range(4):
            c.create_line(4, top + 40 + i * 9, 10, top + 40 + i * 9, fill=PINK, width=2, tags='static')
        c.create_text(w - 34, h - 10, text='FOCUS AREA', anchor='e', fill='#ff2a3c', font=('Bahnschrift SemiBold', 8), tags='static')
        # resize grip
        c.create_polygon(w - 18, h - 2, w - 2, h - 2, w - 2, h - 18, fill=PINK, outline='', tags=('static', 'grip'))

    def animate(self):
        try:
            c = self.canvas
            c.delete('scan')
            w, h = c.winfo_width(), c.winfo_height()
            if w > 10:
                self.t = (self.t + 4) % max(1, h - TAB)
                y = TAB + self.t
                c.create_line(3, y, w - 3, y, fill=CYAN, tags='scan')
                c.create_line(3, y - 3, w - 3, y - 3, fill='#8b8792', tags='scan')
                blink = (self.t // 20) % 2 == 0
                c.create_oval(w - 46, 8, w - 38, 16, fill=PINK if blink else INK, outline=PINK, tags='scan')
            self.window.after(40, self.animate)
        except tk.TclError:
            pass

    def start_move(self, e):
        self.drag = (e.x_root, e.y_root, self.window.winfo_x(), self.window.winfo_y())

    def move(self, e):
        sx, sy, x, y = self.drag
        self.window.geometry(f'+{x + e.x_root - sx}+{y + e.y_root - sy}')

    def start_resize(self, e):
        self.drag = (e.x_root, e.y_root, self.window.winfo_width(), self.window.winfo_height())

    def resize(self, e):
        sx, sy, w, h = self.drag
        self.window.geometry(f'{max(160, w + e.x_root - sx)}x{max(120, h + e.y_root - sy)}')

    def save(self):
        win = self.window
        self.app.settings['scan_region'] = [win.winfo_x(), win.winfo_y() + TAB, win.winfo_width(), win.winfo_height() - TAB]
        try:
            self.app.persist()
        except Exception:
            pass

    def close(self):
        try:
            self.save()
            self.window.destroy()
        except tk.TclError:
            pass
