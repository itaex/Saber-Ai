from .user import USER_NAME, USER_AR, DISCORD_NAME
import ctypes
import base64
import json
import math
import os
import queue
import random
import re
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from .uithread import post as ui_post
from pathlib import Path
from .backend import DATA, ROOT, Engine, listen, load_json, save_json, settings_load, run_process

NAVY, DEEP, GOLD, BLUE, WHITE = '#0b0b0f', '#15151c', '#ff2a3c', '#8b8792', '#f2ede4'   # Night Ink theme (see theme.py)
CYAN, PINK = '#f2ede4', '#ff2a3c'
CLEAR = '#010203'


_CRUMBS = None


def crumb(*parts):
    """One line per notable step in data/breadcrumbs.log; the last line shows what she was doing if she dies."""
    global _CRUMBS
    try:
        if _CRUMBS is None:
            path = DATA / 'breadcrumbs.log'
            if path.is_file() and path.stat().st_size > 400_000:
                path.replace(path.with_suffix('.old.log'))
            _CRUMBS = open(path, 'a', encoding='utf-8')
            _CRUMBS.write(f'\n=== start {time.strftime("%Y-%m-%d %H:%M:%S")} ===\n')
        _CRUMBS.write(time.strftime('%H:%M:%S ') + threading.current_thread().name[:12] + ' ' + ' '.join(str(p)[:160] for p in parts) + '\n')
        _CRUMBS.flush()
    except Exception:
        pass


class Companion:
    def __init__(self, preview=False):
        self.root = tk.Tk()
        from .uithread import install as install_ui_queue
        install_ui_queue(self.root)      # background threads use uithread.post(), never Tk directly
        self.root.title('Saber Companion')
        if (ROOT/'animations/saber.ico').is_file():self.root.iconbitmap(str(ROOT/'animations/saber.ico'))
        self.root.configure(bg=CLEAR)
        self.root.overrideredirect(True)
        self.root.attributes('-transparentcolor', CLEAR)
        self.root.minsize(840, 760)
        self.settings = settings_load()
        self.audio_muted=True
        self.mic_session_active=False
        self.settings['wake_word']=False
        self.preview = preview
        self.wake_cancel = threading.Event()
        self.wake_thread = None
        self.wake_generation = 0
        self.wake_state = 'Off'
        self.wake_resume = 0
        self.root.attributes('-alpha', max(.3, min(1., self.settings['box_opacity'])))
        self.root.attributes('-topmost', bool(self.settings['always_on_top']))
        try:
            self.root.geometry(self.settings.get('geometry', '1000x820+100+40'))
        except tk.TclError:
            self.root.geometry('1000x820+100+40')
        self.events = queue.Queue()
        self.engine = Engine(self.settings, self.events)
        self.engine.overlay_avoidance=True
        self.history = load_json(DATA / 'python-history.json', [])
        self.history = [m for m in self.history if isinstance(m, dict) and m.get('role') in ('user', 'assistant') and isinstance(m.get('content'), str)]
        self.actions = []
        self.busy = self.listening = self.failed = self.closed = False
        self.mic_auto_send=False
        self.layer_topmost = bool(self.settings['always_on_top'])
        self.cancel = threading.Event()
        self.approval = None
        self.attached_image = None
        self.pose = 0
        self.pose_until = self.last_click = 0
        self.started = time.monotonic()
        self.clip = self.settings.get('clip', 'level-up.mp3')
        self.compact = False
        self.tray = self.settings_window = None
        self.photos, self.art_size = [], None
        self.pending_art_size, self.resize_since = None, 0
        self.build_ui()
        from .mood import Mood
        self.mood = Mood(self)   # status shown on her panel; drives the main chibi and the desktop pet
        from .planner import Planner
        self.planner = Planner(self)   # reminders, timers, Focus mode, Ctrl+Alt+S
        self.mini=None
        if self.settings.get('mini_style','pet')=='pet':
            try:   # desktop-pet mini mode (the user's animated chibi + cloud chat); falls back to the classic box
                from .pet import PetMini
                self.mini=PetMini(self)
            except Exception as error:
                self.mini=None
                print('pet mini unavailable:',error)
        if self.mini is None:
            from .mini import MiniCompanion
            self.mini=MiniCompanion(self)
        self.drop_handlers=[]
        from .drop_files import FileDrop
        for surface in (self.root,self.mini.window):   # art_window is a hidden placeholder now; hooking it is unsafe
            try:self.drop_handlers.append(FileDrop(surface,self.drop_pictures))
            except OSError as error:self.notice.set('Drag-and-drop unavailable: '+str(error))
        from .proactive import ScreenComments
        self.screen_comments=ScreenComments(self)
        from .voice_tts import Voice
        self.voice=Voice(self)
        self.input.insert('1.0',self.settings.get('draft',''))
        self.render_history()
        self.create_tray()
        self.root.protocol('WM_DELETE_WINDOW', self.hide)
        self.root.after(60, self.tick)
        self.start_watchdog()
        self.root.after(10000, self.autosave)
        self.root.after(150, self.enable_taskbar)
        self.root.after(1000, self.maintain_topmost)
        if preview:
            self.status.set('Interface preview · model is not running')
        else:
            self.adopt_folder_models()   # models put in the model folder are set up before she starts
            self.engine.start()
            if self.settings.get('mini_mode',True):
                self.root.after(200,self.enter_mini)

    def enable_taskbar(self):
        """Keep the frameless window discoverable and restorable from the taskbar."""
        from ctypes import wintypes as W
        u = ctypes.windll.user32
        u.GetParent.argtypes, u.GetParent.restype = [W.HWND], W.HWND
        u.GetWindowLongPtrW.argtypes, u.GetWindowLongPtrW.restype = [W.HWND, ctypes.c_int], ctypes.c_ssize_t
        u.SetWindowLongPtrW.argtypes, u.SetWindowLongPtrW.restype = [W.HWND, ctypes.c_int, ctypes.c_ssize_t], ctypes.c_ssize_t
        hwnd = u.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        style = u.GetWindowLongPtrW(hwnd, -20)
        u.SetWindowLongPtrW(hwnd, -20, (style & ~0x80) | 0x40000)
        from .shell_identity import register_window
        register_window(self.root)

    def button(self, parent, text, command, accent=False, **kwargs):
        """Comic text button: ink on paper, red on hover; accent = solid red."""
        from .theme import PAPER, RED, RED_DEEP, INK, ON_RED, ON_INK
        bg = RED if accent else parent.cget('bg') if str(parent.cget('bg')).startswith('#') else PAPER
        b = tk.Button(parent, text=text, command=command, bg=bg, fg=ON_RED if accent else INK,
                      activebackground=INK if accent else bg, activeforeground=ON_INK if accent else RED,
                      disabledforeground='#55525c', font=('Bahnschrift SemiBold', 10) if accent else ('Segoe UI', 11),
                      relief='flat', bd=0, padx=10, pady=3, highlightthickness=2 if accent else 0,
                      highlightbackground=RED_DEEP, highlightcolor=RED, cursor='hand2', **kwargs)
        if not accent:
            b.bind('<Enter>', lambda e: str(b.cget('state')) != 'disabled' and b.configure(fg=RED), add='+')
            b.bind('<Leave>', lambda e: b.configure(fg=INK), add='+')
        return b

    def build_ui(self):
        """Comic-page layout: black header bar, Saber's panel + controls on the left, tools, chat and composer on the right."""
        from .theme import (PAPER, PAPER_HI, PAPER_LO, INK, MUTED, RED, RED_DEEP, ON_INK, ON_RED, TITLE, HEAD,
                            halftone, slashes, slash, parallelogram)
        self.root.configure(bg=INK)
        self.root.minsize(960, 700)
        # The old design kept the character in a separate overlay window; one page holds everything now.
        self.art_window = tk.Toplevel(self.root)
        self.art_window.title('Saber Companion · Character')
        self.art_window.overrideredirect(True)
        self.art_window.withdraw()
        self.art_space = tk.Frame(self.root, height=1, bg=PAPER)
        page = tk.Frame(self.root, bg=PAPER)
        page.pack(fill='both', expand=True, padx=2, pady=2)
        self.page = page

        # ---------- header bar ----------
        head = self.header_canvas = tk.Canvas(page, height=58, bg=INK, highlightthickness=0)
        head.pack(fill='x')
        glyphs = icon_font(self.root) if 'icon_font' in globals() else None
        def draw_header(event=None):
            c = head
            c.delete('all')
            w = c.winfo_width()
            slashes(c, -6, 30, 3, 9, 30, RED, -35, tags='deco')
            # shield
            sx, sy = 70, 29
            c.create_polygon(sx - 15, sy - 18, sx + 15, sy - 18, sx + 15, sy + 2, sx, sy + 19, sx - 15, sy + 2,
                             fill=INK, outline=ON_INK, width=2)
            c.create_line(sx, sy - 12, sx, sy + 11, fill=ON_INK, width=2)
            c.create_line(sx - 7, sy - 4, sx + 7, sy - 4, fill=ON_INK, width=2)
            c.create_text(98, 29, text='SABER', anchor='w', fill=ON_INK, font=('Segoe UI Black', 25, 'italic'), tags='drag')
            c.create_text(222, 29, text='/', anchor='w', fill=RED, font=('Segoe UI Black', 22, 'italic'))
            c.create_text(246, 30, text='CONTRACT / 01', anchor='w', fill=ON_INK, font=('Bahnschrift SemiBold', 13))
            slashes(c, w * 0.52, 22, 3, 14, 70, '#c9c4bc', -18, tags='deco')
            # window buttons
            buttons = [('MINI', '', '—', self.enter_mini), ('HIDE', '', '□', self.hide),
                       ('RESTART', '', '↻', self.restart), ('CLOSE', '', '✕', self.close)]
            x = w - 18 - 76 * len(buttons)
            c.create_line(x - 8, 10, x - 8, 48, fill=ON_INK, width=2)
            for label, glyph, fallback, command in buttons:
                tag = 'win_' + label
                c.create_rectangle(x, 4, x + 72, 54, fill=INK, outline='', tags=(tag, tag + '_bg'))
                c.create_text(x + 36, 22, text=glyph if glyphs else fallback, fill=ON_INK,
                              font=(glyphs, 15) if glyphs else ('Segoe UI Symbol', 14), tags=(tag, tag + '_fg'))
                c.create_text(x + 36, 44, text=label, fill=ON_INK, font=('Bahnschrift SemiBold', 9), tags=(tag, tag + '_fg'))
                c.tag_bind(tag, '<Button-1>', lambda e, cmd=command: cmd())
                if label == 'MINI':
                    c.tag_bind(tag, '<Button-3>', lambda e: self.mini_menu(e))
                c.tag_bind(tag, '<Enter>', lambda e, t=tag, h=(RED if label == 'CLOSE' else '#c9c4bc'): (
                    c.itemconfigure(t + '_bg', fill=h), c.configure(cursor='hand2')))
                c.tag_bind(tag, '<Leave>', lambda e, t=tag: (c.itemconfigure(t + '_bg', fill=INK), c.configure(cursor='')))
                x += 76
            c.tag_lower('deco')
        head.bind('<Configure>', draw_header)
        head.bind('<ButtonPress-1>', self.drag_start)
        head.bind('<B1-Motion>', self.drag_move)

        body = tk.Frame(page, bg=PAPER)
        body.pack(fill='both', expand=True)

        # ---------- left column: Saber's panel + controls ----------
        left = self.art = tk.Canvas(body, width=300, bg=PAPER, highlightthickness=0)
        left.pack(side='left', fill='y')
        tk.Frame(body, bg=INK, width=2).pack(side='left', fill='y', pady=0)
        self.art_item = left.create_image(150, 220, tags='hero_char')
        self.bubble = left.create_oval(0, 0, 1, 1, fill=PAPER_HI, outline=INK, width=2, state='hidden')
        self.dots = [left.create_oval(0, 0, 1, 1, fill=RED, outline='', state='hidden') for _ in range(3)]
        self.reaction_sparks = [left.create_text(0, 0, text=('!', '✦', '!', '✦')[i], fill=RED, font=('Segoe UI Black', 14),
                                                 state='hidden') for i in range(4)]
        def draw_left(event=None):
            c = left
            c.delete('frame')
            w, h = c.winfo_width(), c.winfo_height()
            if w < 50 or h < 300:
                return
            grid_h = 2 * 98 + 12
            px0, py0, px1 = 22, 18, w - 26
            py1 = max(py0 + 200, h - grid_h - 92)
            self.art_panel = (px0, py0, px1, py1)
            c.create_rectangle(px0 + 7, py0 + 7, px1 + 7, py1 + 7, fill=RED, outline='', tags='frame')
            c.create_rectangle(px0, py0, px1, py1, fill=PAPER_HI, outline=INK, width=3, tags='frame')
            halftone(c, px0 + 3, py0 + 3, px1 - 2, py1 - 2, 7, 1.7, '#2a2a36', 'all', tags='frame', bg=PAPER_HI,
                     extra=((7, 2.4, '#3d3d4c', 'se'),))
            slashes(c, px0 + 2, py1 - 120, 3, 8, 34, RED, -60, tags='frame')
            # caption under the panel
            cy = py1 + 40
            c.create_text(px0 + 8, cy - 9, text='ROYAL', anchor='w', fill=INK, font=('Segoe UI Black', 12, 'italic'), tags='frame')
            c.create_text(px0 + 8, cy + 10, text='COMPANION', anchor='w', fill=INK, font=('Segoe UI Black', 12, 'italic'), tags='frame')
            c.create_line(px0 + 150, cy + 18, px0 + 164, cy - 18, fill=RED, width=4, tags='frame')
            halftone(c, px0 + 176, cy - 18, px1 + 6, cy + 18, 6, 1.6, '#77737e', 'se', tags='frame', bg=PAPER)
            c.create_line(px0, cy + 28, px1 + 6, cy + 28, fill=INK, width=2, tags='frame')
            c.tag_lower('frame')
            try:
                self.draw_hud(w, h)
            except Exception as error:
                print('hud draw failed:', error)
        def draw_left_later(event=None):
            if getattr(self, '_left_job', None):
                try:
                    left.after_cancel(self._left_job)
                except tk.TclError:
                    pass
            self._left_job = left.after(40, draw_left)
        left.bind('<Configure>', draw_left_later)
        left.tag_bind('hero_char', '<ButtonPress-1>', self.drag_start)
        left.tag_bind('hero_char', '<B1-Motion>', self.drag_move)
        left.tag_bind('hero_char', '<ButtonRelease-1>', self.art_release)

        # ---------- right column ----------
        right = tk.Frame(body, bg=PAPER)
        right.pack(side='left', fill='both', expand=True)
        self.toolbar = tk.Canvas(right, height=96, bg=PAPER, highlightthickness=0)
        self.toolbar.pack(fill='x', padx=(14, 18), pady=(14, 0))
        self.toolbar.bind('<Configure>', lambda e: self.draw_hud(left.winfo_width(), left.winfo_height()))
        tk.Frame(right, bg=INK, height=2).pack(fill='x', padx=(14, 18), pady=(10, 0))
        panel = tk.Frame(right, bg=PAPER, padx=0, pady=0)
        panel.pack(fill='both', expand=True, padx=(24, 22), pady=(8, 10))
        self.chat_border = panel
        title = tk.Canvas(panel, height=52, bg=PAPER, highlightthickness=0)
        title.pack(fill='x')
        def draw_title(event=None):
            title.delete('all')
            parallelogram(title, 2, 10, 38, 34, RED, 12)
            title.create_text(60, 27, text='Saber', anchor='w', fill=INK, font=('Segoe UI Black', 24))
            title.create_text(166, 29, text='/', anchor='w', fill=RED, font=('Segoe UI Semibold', 20))
            title.create_text(186, 29, text='Your companion', anchor='w', fill=INK, font=('Segoe UI', 14))
        title.bind('<Configure>', draw_title)
        title.bind('<ButtonPress-1>', self.drag_start)
        title.bind('<B1-Motion>', self.drag_move)
        tk.Frame(panel, bg=INK, height=1).pack(fill='x', pady=(4, 0))
        self.status = tk.StringVar(value='Summoning Saber · loading your local model…')
        status_row = tk.Frame(panel, bg=PAPER)
        status_row.pack(fill='x', pady=(8, 8))
        tk.Label(status_row, text='▶', fg=RED, bg=PAPER, font=('Segoe UI Symbol', 12)).pack(side='left', padx=(2, 10))
        self.status_label = tk.Label(status_row, textvariable=self.status, fg=INK, bg=PAPER, font=('Segoe UI Semibold', 13),
                                     anchor='w', wraplength=520)
        self.status_label.pack(side='left', fill='x')
        self.ornament = tk.Canvas(panel, height=4, bg=PAPER, highlightthickness=0)
        self.ornament.pack(fill='x')
        tk.Frame(panel, bg=INK, height=1).pack(fill='x')
        self.presence = tk.StringVar()
        tk.Label(panel, textvariable=self.presence, bg=PAPER, fg=INK, font=('Consolas', 10), anchor='w').pack(fill='x', pady=(6, 0))

        # footer hint + resize grip
        footer = tk.Frame(panel, bg=PAPER)
        footer.pack(side='bottom', fill='x', pady=(6, 0))
        tk.Label(footer, text='/', bg=PAPER, fg=RED, font=('Segoe UI Black', 12, 'italic')).pack(side='left')
        tk.Label(footer, text='Enter to send  ·  Shift+Enter for a new line  ·  5 + task to control your computer',
                 bg=PAPER, fg=INK, font=('Segoe UI', 9)).pack(side='left', padx=6)
        grip = tk.Label(footer, text='◢', fg=RED, bg=PAPER, cursor='size_nw_se', font=('Segoe UI Symbol', 11))
        grip.pack(side='right')
        grip.bind('<ButtonPress-1>', self.resize_start)
        grip.bind('<B1-Motion>', self.resize_move)

        # composer card: inked box with input + Send, task menu, and a row of text actions
        card = tk.Frame(panel, bg=PAPER, highlightthickness=2, highlightbackground=INK)
        card.pack(side='bottom', fill='x', pady=(10, 0))
        input_box = tk.Frame(card, bg=PAPER_HI, highlightthickness=2, highlightbackground=INK)
        input_box.pack(fill='x', padx=12, pady=(12, 0))
        self.send_button = tk.Button(input_box, text='Send ↑', command=self.submit, state='disabled',
                                     bg=RED, fg=ON_RED, activebackground=INK, activeforeground=ON_INK, disabledforeground='#ffb3b8',
                                     font=('Segoe UI Semibold', 13), relief='flat', bd=0, width=7, cursor='hand2')
        self.send_button.pack(side='right', padx=8, pady=8, ipady=4)
        self.input = tk.Text(input_box, height=2, bg=PAPER_HI, fg=INK, insertbackground=RED, font=('Segoe UI', 12), relief='flat',
                             highlightthickness=0, padx=12, pady=10, wrap='word', undo=True, selectbackground=RED,
                             selectforeground=ON_RED)
        self.input.pack(side='left', fill='both', expand=True)
        task_row = tk.Frame(card, bg=PAPER)
        task_row.pack(fill='x', padx=14, pady=(6, 2))
        template_menu = tk.Menu(task_row, tearoff=False, bg=PAPER_HI, fg=INK, activebackground=RED, activeforeground=ON_RED,
                                font=('Segoe UI', 10))
        tk.Menubutton(task_row, text='Start a task ▾', menu=template_menu, bg=PAPER, fg=INK, activebackground=PAPER_LO,
                      font=('Segoe UI', 11), relief='flat', cursor='hand2').pack(side='left')
        templates = [
            ('♪ PLAY SONG', '5 play |'),
            ('✉ DISCORD SEND', '5 send "|" in discord'),
            ('↩ DISCORD REPLY', '5 reply to them on discord as saber|'),
            ('▣ OPEN APP', '5 open |'),
            ('✕ CLOSE APP', '5 close |'),
            ('♞ CHESS', None),
        ]
        def use(template):
            if template is None:
                self.open_chess()
                return
            before, _, after = template.partition('|')
            self.input.delete('1.0', 'end')
            self.input.insert('1.0', before + after)
            self.input.mark_set('insert', f'1.0+{len(before)}c')
            take_keyboard(self.input)
            self.input.see('insert')
        for label, template in templates:
            template_menu.add_command(label=label, command=lambda t=template: use(t))
        tk.Frame(card, bg=INK, height=1).pack(fill='x', padx=12)
        row = tk.Frame(card, bg=PAPER)
        row.pack(fill='x', padx=10, pady=(4, 8))
        self.mic_button = self.button(row, 'Microphone', self.microphone)
        self.stop_button = self.button(row, 'Stop', self.stop, state='disabled')
        self.mic_button.pack(side='left')
        tk.Frame(row, bg=INK, width=1, height=18).pack(side='left', padx=6)
        self.stop_button.pack(side='left')
        tk.Frame(row, bg=INK, width=1, height=18).pack(side='left', padx=6)
        self.button(row, 'Attach picture', self.attach_picture).pack(side='left')
        deck_host = tk.Frame(panel, bg=PAPER)
        self.build_command_deck(deck_host)
        def toggle_shortcuts():
            if deck_host.winfo_manager():
                deck_host.pack_forget()
                shortcuts.configure(text='Quick actions ▾')
            else:
                deck_host.pack(side='bottom', fill='x', before=card, pady=(6, 0))
                shortcuts.configure(text='Quick actions ▴')
        shortcuts = self.button(row, 'Quick actions ▾', toggle_shortcuts)
        shortcuts.pack(side='right')
        tk.Frame(row, bg=INK, width=1, height=18).pack(side='right', padx=6)
        self.button(row, 'Settings', self.open_settings).pack(side='right')
        utilities = tk.Frame(panel, bg=PAPER)
        self.wake_button = self.button(utilities, 'Wake: off', self.toggle_wake)
        self.input.bind('<FocusIn>', lambda e: input_box.configure(highlightbackground=RED))
        self.input.bind('<FocusOut>', lambda e: input_box.configure(highlightbackground=INK))
        self.input.bind('<Return>', self.enter)
        self.input.bind('<Button-1>', lambda e: take_keyboard(self.input), add='+')
        self.notice = tk.StringVar()
        tk.Label(panel, textvariable=self.notice, fg=RED_DEEP, bg=PAPER, font=('Segoe UI Semibold', 9), justify='left', anchor='w',
                 wraplength=520).pack(side='bottom', fill='x')
        self.review_frame = tk.Frame(panel, bg=PAPER_HI, padx=10, pady=8, highlightthickness=2, highlightbackground=RED)
        self.review_title = tk.Label(self.review_frame, fg=RED, bg=PAPER_HI, font=('Bahnschrift SemiBold', 11))
        self.review_title.pack(anchor='w')
        self.review_text = tk.Text(self.review_frame, height=4, bg=PAPER, fg=INK, font=('Consolas', 9), wrap='word', relief='flat')
        self.review_text.pack(fill='x', pady=5)
        buttons = tk.Frame(self.review_frame, bg=PAPER_HI)
        buttons.pack(fill='x')
        self.button(buttons, 'Allow once', lambda: self.approve(True), True).pack(side='left')
        self.button(buttons, 'Decline', lambda: self.approve(False)).pack(side='left', padx=8)
        self.chat = tk.Text(panel, bg=PAPER, fg=INK, font=('Segoe UI', 11), wrap='word', relief='flat', padx=4, pady=10, height=6,
                            state='disabled', cursor='arrow', selectbackground=RED, selectforeground=ON_RED, highlightthickness=0)
        self.chat.pack(fill='both', expand=True)
        self.chat.tag_configure('master', foreground=INK, font=('Consolas', 9, 'bold'), spacing1=12, spacing3=4)
        self.chat.tag_configure('saber', foreground=RED, font=('Consolas', 9, 'bold'), spacing1=12, spacing3=4)
        self.chat.tag_configure('body', spacing3=9, lmargin1=14, lmargin2=14)
        self.chat.tag_configure('welcome', foreground=RED, font=('Segoe UI Black', 18), spacing3=10)
        self.chat.tag_configure('bubble_right', justify='right')
        self.chat.tag_configure('bubble_left', justify='left')
        self.bubble_labels = []
        self.chat.bind('<Configure>', lambda e: self.rewrap_bubbles())
        self.root.after(500, self.update_hud)
        self.glitches = []
        self.scanner = None
        if self.settings.get('scan_frame_on'):
            self.settings['scan_frame_on'] = False
            self.root.after(1500, lambda: self.toggle_scanner(True))

    # ---------- Chest mode (Fortnite chest counter, chest.py) ----------
    def chest_mode(self):
        if getattr(self, 'chest', None) is None:
            from .chest import Chest
            self.chest = Chest(self)
        return self.chest

    def toggle_chests(self):
        """CHESTS tile: click = chest mode on/off. The very first click opens the counter to set it up."""
        chest = self.chest_mode()
        if not chest.on and 'chest_count_set' not in self.settings:
            self.settings['chest_count_set'] = True
            chest.open_window()
            chest.status('Type your total, check the hold time, then press START CHEST MODE. '
                         '(From now on the CHESTS button turns chest mode on/off; right-click it for this window.)')
            return
        chest.stop() if chest.on else chest.start()

    def open_chests(self):
        self.chest_mode().open_window()

    # ---------- HUD control icons around Saber ----------
    def draw_hud(self, w, h):
        """Square inked tiles: tools along the top of the chat, mic/voice/settings under Saber's panel."""
        from .theme import PAPER_HI, INK, RED
        if not hasattr(self, 'hud_items'):
            self.hud_items = {}
            self.hud_hover = None
        self.hud_items.clear()
        glyphs = icon_font(self.root) if 'icon_font' in globals() else None
        tiles = [
            ('comment', '', '✉', 'COMMENT', self.comment_now, 'top1'),
            ('newchat', '', '+', 'NEW CHAT', self.new_chat, 'top1'),
            ('activity', '', '≡', 'ACTIVITY', self.open_activity, 'top1'),
            ('chess', '', '♞', 'CHESS', self.open_chess, 'top1'),
            ('chests', '\uE7B8', '\u25A4', 'CHESTS', self.toggle_chests, 'top1'),
            ('picture', '', '▣', 'PICTURE', self.attach_picture, 'top2'),
            ('imagine', '', '✦', 'IMAGINE', self.open_image_studio, 'top2'),
            ('freeram', '', '◇', 'FREE RAM', self.free_memory, 'top2'),
            ('scan', '', '◎', 'SCAN', lambda: self.toggle_scanner(), 'top2'),
            ('tools', '', '⚒', 'TOOLS', self.open_tools, 'top2'),
            ('mic', '', '●', 'MIC', lambda: self.mic_button.invoke(), 'left'),
            ('mute', '', '♪', 'MUTE', self.mute_audio, 'left'),
            ('stop', '', '■', 'STOP', lambda: self.stop_button.invoke(), 'left'),
            ('wake', '', '⏻', 'WAKE', lambda: self.wake_button.invoke(), 'left'),
            ('comments', '', '❖', 'COMMENTS', self.toggle_comments, 'left'),
            ('settings', '', '⚙', 'SETTINGS', self.open_settings, 'left'),
        ]
        bar = getattr(self, 'toolbar', None)
        for canvas in (self.art, bar):
            if canvas is not None:
                canvas.delete('hud')

        def tile(c, key, glyph, fallback, label, command, x0, y0, x1, y1, icon_size=17):
            tag = 'hud_' + key
            poly = c.create_rectangle(x0, y0, x1, y1, fill=PAPER_HI, outline=INK, width=2, tags=('hud', tag))
            cx = (x0 + x1) / 2
            icon = c.create_text(cx, y0 + (y1 - y0) * 0.38, text=glyph if glyphs else fallback, fill=INK,
                                 font=(glyphs, icon_size) if glyphs else ('Segoe UI Symbol', icon_size - 2), tags=('hud', tag))
            text = c.create_text(cx, y1 - 13, text=label, fill=INK, font=('Bahnschrift SemiBold', 9), tags=('hud', tag))
            self.hud_items[key] = (poly, icon, text, None, glyph if glyphs else fallback, c)
            c.tag_bind(tag, '<Button-1>', lambda e, cmd=command, k=key: (self.flash_tile(k), cmd(), 'break')[2])
            c.tag_bind(tag, '<Enter>', lambda e, k=key, cv=c: (setattr(self, 'hud_hover', k), cv.configure(cursor='hand2'), self.update_hud(False)))
            c.tag_bind(tag, '<Leave>', lambda e, cv=c: (setattr(self, 'hud_hover', None), cv.configure(cursor=''), self.update_hud(False)))
            if key == 'chests':   # right-click: the Chest Counter window (count, start number, hold time...)
                c.tag_bind(tag, '<Button-3>', lambda e: (self.open_chests(), 'break')[1])

        # left grid: 3 x 2 under her panel
        panel = getattr(self, 'art_panel', None)
        if panel:
            px0, py0, px1, py1 = panel
            gx0, gx1 = px0 - 2, px1 + 6
            gy0 = py1 + 82
            cols, gap = 3, 10
            size_w = (gx1 - gx0 - gap * (cols - 1)) / cols
            size_h = 92
            for index, item in enumerate([t for t in tiles if t[5] == 'left']):
                r, col = divmod(index, cols)
                x0 = gx0 + col * (size_w + gap)
                y0 = gy0 + r * (size_h + gap)
                tile(self.art, *item[:5], x0, y0, x0 + size_w, y0 + size_h, 20)

        # top tool row: two inked groups
        if bar is not None:
            bw = bar.winfo_width()
            if bw > 200:
                groups = [[t for t in tiles if t[5] == 'top1'], [t for t in tiles if t[5] == 'top2']]
                gap = 12
                total = sum(len(g) for g in groups)
                cell = (bw - 4 - gap) / total
                x = 2
                for group in groups:
                    gx0 = x
                    gw = cell * len(group)
                    bar.create_rectangle(gx0, 2, gx0 + gw, 92, fill=PAPER_HI, outline=INK, width=2, tags='hud')
                    for index, item in enumerate(group):
                        x0 = gx0 + index * cell
                        tile(bar, *item[:5], x0 + (0 if index == 0 else 0), 2, x0 + cell, 92, 18)
                        if index:
                            bar.create_line(x0, 2, x0, 92, fill=INK, width=2, tags='hud')
                    x = gx0 + gw + gap
        self.update_hud(False)

    def update_hud(self, repeat=True):
        from .theme import PAPER_HI, INK, RED, ON_RED, ON_INK, MUTED
        try:
            items = getattr(self, 'hud_items', {})
            hover = getattr(self, 'hud_hover', None)
            pulse = int(time.monotonic() * 3) % 2 == 0
            for key, entry in items.items():
                poly, icon, text, _corner, glyph, c = entry
                fill, fg = PAPER_HI, INK
                label = None
                if key == 'stop':
                    active = str(self.stop_button.cget('state')) == 'normal'
                    fg = RED if active else '#55525c'
                    if active and pulse and (self.busy or self.listening):
                        fill, fg = RED, ON_RED
                elif key == 'mic':
                    if getattr(self, 'listening', False):
                        fill, fg, label = RED, ON_RED, 'LISTENING'
                elif key == 'mute':
                    muted = getattr(self, 'audio_muted', False)
                    c.itemconfigure(icon, text='' if muted and len(glyph) == 1 and glyph >= '' else glyph)
                    label = 'MUTED' if muted else 'SOUND'
                elif key == 'chests':
                    on = bool(getattr(getattr(self, 'chest', None), 'on', False))
                    label = 'CHEST ON' if on else 'CHESTS'
                    if on:
                        fill, fg = RED, ON_RED
                elif key == 'scan':
                    on = bool(self.settings.get('scan_frame_on'))
                    label = 'SCAN ON' if on else 'SCAN'
                    if on:
                        fill, fg = RED, ON_RED
                elif key == 'comments':
                    on = bool(self.settings.get('spontaneous_comments', True))
                    label = 'TALK ON' if on else 'TALK OFF'
                    if on:
                        fill, fg = RED, ON_RED
                elif key == 'wake':
                    on = 'off' not in str(self.wake_button.cget('text')).lower()
                    label = 'WAKE ON' if on else 'WAKE OFF'
                    if on:
                        fill, fg = RED, ON_RED
                if hover == key:
                    fill, fg = INK, ON_INK
                c.itemconfigure(poly, fill=fill)
                c.itemconfigure(icon, fill=fg)
                c.itemconfigure(text, fill=fg)
                if label:
                    c.itemconfigure(text, text=label)
            status = getattr(self, 'status_label', None)
            if status is not None:
                status.configure(fg=(RED if pulse else INK) if (self.busy or self.listening) else INK)
        except (tk.TclError, AttributeError, ValueError):
            pass
        if repeat:
            self.root.after(250, self.update_hud)

    def build_command_deck(self, parent):
        """Two rows of one-tap commands under the input. Solid chips run at once; outlined chips
        fill the box so you only type the name/number (the cursor waits where it goes)."""
        deck = tk.Frame(parent, bg=NAVY)
        deck.pack(side='left', fill='x', expand=True)
        groups = [
            ('PC', GOLD, [
                ('\u25E2 VOL', '5 put my volume to |%', False),
                ('\u2212 10', '5 lower the volume by 10', True),
                ('+ 10', '5 turn the volume up by 10', True),
                ('\u2205 MUTE', '5 mute my pc', True),
                ('\u23EF PAUSE', '5 toggle media playback', True),
                ('\u23ED NEXT', '5 next media track', True),
            ]),
            ('VC', CYAN, [
                ('\u260E CALL', '5 call | on discord', False),
                ('\u25CF MIC', '5 mute my mic on discord', True),
                ('\u25D0 DEAFEN', '5 deafen on discord', True),
                ('\u25A0 END STREAM', '5 stop my stream on discord', True),
                ('\u23CF KICK', '5 disconnect | on discord', False),
                ('\u2716 LEAVE', '5 leave the call on discord', True),
            ]),
        ]
        def run(command, instant):
            if instant:
                if self.busy or self.listening or not self.engine.ready:
                    self.notice.set('Busy right now. Try again in a moment.');return
                self.input.delete('1.0', 'end')
                self.input.insert('1.0', command)
                self.submit()
                return
            before, _, after = command.partition('|')
            self.input.delete('1.0', 'end')
            self.input.insert('1.0', before + after)
            self.input.mark_set('insert', f'1.0+{len(before)}c')
            take_keyboard(self.input)
        for name, colour, items in groups:
            line = tk.Frame(deck, bg=NAVY)
            line.pack(fill='x', pady=(0, 3))
            tag = tk.Canvas(line, width=34, height=20, bg=NAVY, highlightthickness=0)
            tag.pack(side='left', padx=(0, 4))
            tag.create_polygon(0, 0, 26, 0, 33, 10, 26, 19, 0, 19, fill=colour, outline='')
            tag.create_text(13, 10, text=name, fill=NAVY, font=('Bahnschrift SemiBold', 9))
            for label, command, instant in items:
                chip = tk.Label(line, text=label, font=('Bahnschrift SemiBold', 9), padx=6, pady=1, cursor='hand2',
                                bg=('#1f1f29' if instant else NAVY), fg=colour, highlightthickness=1,
                                highlightbackground=(colour if instant else '#f2ede4'))
                chip.pack(side='left', padx=(0, 4))
                hint = command.replace('|', '\u2026') + ('   (runs now)' if instant else '   (fill in, then ENTER)')
                chip.bind('<Button-1>', lambda e, c=command, i=instant: run(c, i))
                chip.bind('<Enter>', lambda e, w=chip, c=colour, h=hint: (w.configure(bg=c, fg=NAVY), self.notice.set(h)))
                chip.bind('<Leave>', lambda e, w=chip, c=colour, i=instant: (w.configure(bg=('#1f1f29' if i else NAVY), fg=c), self.notice.set('')))
        return deck

    def open_tools(self):
        """Tools box: MP4 -> MP3 converter and MP3 merger."""
        from .tools import open_tools
        open_tools(self)

    def toggle_chess_frame(self, on=None):
        """Show/hide the chess board frame Saber plays chess.com games inside."""
        current = getattr(self, 'chess_frame', None)
        try:
            alive = bool(current and current.window.winfo_exists())
        except tk.TclError:
            alive = False
        on = (not alive) if on is None else on
        if on and not alive:
            from .chess_frame import ChessFrame
            self.chess_frame = ChessFrame(self)
            self.toast('CHESS BOARD FRAME', 'Line the frame up exactly with the chess.com board, pick your colour, then press PLAY at move 1.', GOLD, '\u265E')
        elif not on and alive:
            current.close()
            self.chess_frame = None

    def toggle_scanner(self, on=None):
        """Show/hide the scanner frame; while on, commands focus inside it."""
        current = getattr(self, 'scanner', None)
        on = (current is None) if on is None else on
        if on and current is None:
            from .scanner import ScannerFrame
            self.scanner = ScannerFrame(self)
            self.settings['scan_frame_on'] = True
            self.toast('SCAN ZONE ONLINE', 'Drag the frame over what I should work on. Commands start there.', PINK, '\u25CE')
        elif not on and current is not None:
            current.close()
            self.scanner = None
            self.settings['scan_frame_on'] = False
        try:
            self.persist()
        except Exception:
            pass
        self.update_hud(False)

    def open_chess(self):
        window = getattr(self, 'chess_window', None)
        try:
            if window and window.window.winfo_exists():
                window.window.lift()
                return
        except tk.TclError:
            pass
        from .chess import ChessWindow
        self.chess_window = ChessWindow(self)

    def chess_say(self, text):
        """Saber's chess banter goes into her chat like any other message."""
        last = next((m['content'] for m in reversed(self.history) if m.get('role') == 'assistant'), None)
        if last == text:
            return
        self.history.append({'role': 'assistant', 'content': text, 'time': time.strftime('%H:%M')})
        self.failed = False
        self.notice.set('')
        self.render_history()
        self.play_motion('bounce')

    def intent_toast(self, title, body, on_go, on_cancel=None, seconds=6):
        """Comic pop-up with a draining red bar and CANCEL; runs on_go when time is up."""
        from .theme import PAPER_HI, PAPER_LO, INK, RED, ON_RED, ON_INK
        try:
            win = tk.Toplevel(self.root)
            win.overrideredirect(True)
            win.attributes('-topmost', True)
            win.configure(bg=RED)
            frame = tk.Frame(win, bg=INK)
            frame.pack(fill='both', expand=True, padx=(0, 5), pady=(0, 5))
            inner = tk.Frame(frame, bg=PAPER_HI, padx=14, pady=10)
            inner.pack(fill='both', expand=True, padx=2, pady=2)
            top = tk.Frame(inner, bg=PAPER_HI)
            top.pack(fill='x')
            tk.Label(top, text=' ! ', bg=RED, fg=ON_RED, font=('Segoe UI Black', 11, 'italic')).pack(side='left', padx=(0, 8))
            tk.Label(top, text=title, bg=PAPER_HI, fg=INK, font=('Segoe UI Black', 11, 'italic')).pack(side='left')
            count = tk.Label(top, text=str(seconds), bg=PAPER_HI, fg=RED, font=('Segoe UI Black', 15))
            count.pack(side='right')
            tk.Label(inner, text=body, bg=PAPER_HI, fg=INK, font=('Segoe UI', 10), wraplength=300,
                     justify='left').pack(anchor='w', pady=(6, 8))
            bar = tk.Canvas(inner, height=8, bg=PAPER_LO, highlightthickness=1, highlightbackground=INK)
            bar.pack(fill='x')
            fill = bar.create_rectangle(0, 0, 0, 9, fill=RED, outline='')
            done = {'stop': False}
            def cancel():
                done['stop'] = True
                try:
                    win.destroy()
                except tk.TclError:
                    pass
                if on_cancel:
                    on_cancel()
                self.notice.set('Cancelled her message.')
            tk.Button(inner, text='✕ CANCEL', command=cancel, bg=INK, fg=ON_INK, activebackground=RED,
                      activeforeground=ON_RED, relief='flat', bd=0, highlightthickness=0,
                      font=('Bahnschrift SemiBold', 10), padx=14, pady=4, cursor='hand2').pack(anchor='e', pady=(8, 0))
            win.update_idletasks()
            width, height = max(340, win.winfo_reqwidth()), win.winfo_reqheight()
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            win.geometry(f'{width}x{height}+{sw - width - 18}+{sh - 70 - height}')
            started = time.monotonic()
            def tick():
                if done['stop']:
                    return
                try:
                    left = seconds - (time.monotonic() - started)
                    if left <= 0:
                        done['stop'] = True
                        win.destroy()
                        on_go()
                        return
                    count.configure(text=str(int(left) + 1), fg=RED if int(left * 4) % 2 else INK)
                    bar.coords(fill, 0, 0, bar.winfo_width() * (left / seconds), 9)
                    win.after(60, tick)
                except tk.TclError:
                    pass
            tick()
        except tk.TclError:
            on_go()

    def toast(self, title, body, color=None, icon='◆'):
        """Comic pop-up in the bottom-right corner: paper card, ink border, red offset; slides in, fades out."""
        from .theme import PAPER_HI, INK, RED, ON_RED, MUTED
        try:
            stack = [t for t in getattr(self, 'toasts', []) if t.winfo_exists()]
            win = tk.Toplevel(self.root)
            win.overrideredirect(True)
            win.attributes('-topmost', True)
            win.configure(bg=RED)
            frame = tk.Frame(win, bg=INK)
            frame.pack(fill='both', expand=True, padx=(0, 5), pady=(0, 5))
            inner = tk.Frame(frame, bg=PAPER_HI, padx=12, pady=9)
            inner.pack(fill='both', expand=True, padx=2, pady=2)
            tk.Label(inner, text=icon, bg=RED, fg=ON_RED, width=2, font=('Segoe UI Symbol', 14)).pack(side='left', fill='y', padx=(0, 10))
            text = tk.Frame(inner, bg=PAPER_HI)
            text.pack(side='left', fill='both', expand=True)
            tk.Label(text, text=title, bg=PAPER_HI, fg=INK, font=('Segoe UI Black', 10, 'italic'), anchor='w').pack(anchor='w')
            tk.Label(text, text=body, bg=PAPER_HI, fg=INK, font=('Segoe UI', 10), anchor='w', justify='left',
                     wraplength=270).pack(anchor='w')
            tk.Label(text, text='SABER // ' + time.strftime('%H:%M'), bg=PAPER_HI, fg=MUTED, font=('Bahnschrift SemiBold', 8)).pack(anchor='w', pady=(3, 0))
            win.update_idletasks()
            width, height = max(330, win.winfo_reqwidth()), win.winfo_reqheight()
            screen_w = self.root.winfo_screenwidth()
            screen_h = self.root.winfo_screenheight()
            y = screen_h - 70 - height - sum(t.winfo_height() + 10 for t in stack)
            x_end = screen_w - width - 18
            win.geometry(f'{width}x{height}+{screen_w}+{y}')
            self.toasts = stack + [win]
            def close(*_):
                try:
                    win.destroy()
                except tk.TclError:
                    pass
            for widget in (win, frame, inner, text) + tuple(text.winfo_children()) + tuple(inner.winfo_children()):
                widget.bind('<Button-1>', close)
            def slide(step=0):
                try:
                    f = min(1.0, step / 9)
                    x = int(screen_w - (screen_w - x_end) * (1 - (1 - f) ** 3))
                    win.geometry(f'+{x + (5 if step == 10 else 0)}+{y}')
                    if step < 11:
                        win.after(22, lambda: slide(step + 1))
                except tk.TclError:
                    pass
            def fade(alpha=1.0):
                try:
                    if alpha <= 0.05:
                        return close()
                    win.attributes('-alpha', alpha)
                    win.after(40, lambda: fade(alpha - 0.08))
                except tk.TclError:
                    pass
            slide()
            win.after(4200, fade)
        except tk.TclError:
            pass

    def is_repeat(self, text):
        """True if a comment is the same as, or very close to, one of her last few messages."""
        import difflib
        norm=lambda t:' '.join(re.sub(r'[^\w\s]','',t.lower()).split())
        new=norm(text)
        if not new:return True
        recent=[m['content'] for m in self.history[-10:] if m.get('role')=='assistant']+list(getattr(self.screen_comments,'recent',[]))
        if any(difflib.SequenceMatcher(None,new,norm(old)).ratio()>0.72 for old in recent if old):
            return True
        # Same topic in different words: shares key words (names, games, modes) with a recent comment.
        stop={'about','again','being','could','doing','going','gonna','just','like','maybe','really','right','still','that','their','there','these','thing','think','this','those','what','when','where','which','while','with','would','your','youre','yours','you','have','that','then','than','from','into','some','them','they','were','will','because','actually','pretty','something','anything'}
        keys=lambda t:{w for w in norm(t).split() if len(w)>3 and w not in stop}
        def names(t):
            # Proper names / quoted or *emphasised* terms: what she tends to fixate on.
            found=set(m.lower() for m in re.findall(r'["\u201c*]([^"\u201d*]{3,30})["\u201d*]',t))
            openers={'you','your','youre',"you're",'the','so','oh','ooh','well','tch','still','that','this','what','why','how','okay','yeah','hmm','hah','ugh','just','and','but','come','look','now','then','wow','nice','great','fine','sure','seriously','honestly','maybe','guess',USER_NAME.casefold(),'saber','hey','are','is','did','do','does','its',"it's",'not','no','yes','try','let','lets',"let's",'for','with','here','there','who','when','where','i','im',"i'm",'my','me','we','our'}
            for w in re.findall(r"[A-Za-z][A-Za-z0-9']+",t):
                w=re.sub(r"['\u2019]s$","",w)
                if w[0].isupper() and len(w)>2 and w.lower() not in openers and w.lower() not in stop:
                    found.add(w.lower())
            return {norm(f) for f in found if norm(f)}
        mine=keys(text)
        my_names=names(text)
        for old in recent[-4:]:
            if my_names & names(old):
                return True
            other=keys(old)
            if mine and other and len(mine&other)>=2 and len(mine&other)/min(len(mine),len(other))>=0.34:
                return True
        return False

    def toggle_comments(self):
        """Turn Saber's spontaneous comments on/off (same as the Settings checkbox)."""
        on = not bool(self.settings.get('spontaneous_comments', True))
        self.settings['spontaneous_comments'] = on
        if not on:
            try:
                self.screen_comments.interrupt()
            except Exception:
                pass
        self.persist()
        self.notice.set('Spontaneous comments on.' if on else 'Spontaneous comments off.')
        self.update_hud(False)

    def animate_typing(self, var, step=0):
        """Neon dots bounce in Saber's bubble until her first words arrive."""
        if getattr(self, 'stream_var', None) is not var or getattr(self, 'stream_started', False):
            return
        frames = ('\u25CF \u00B7 \u00B7', '\u00B7 \u25CF \u00B7', '\u00B7 \u00B7 \u25CF', '\u00B7 \u25CF \u00B7')
        try:
            var.set(frames[step % len(frames)])
            self.root.after(220, lambda: self.animate_typing(var, step + 1))
        except tk.TclError:
            pass

    def flash_tile(self, key):
        """Quick red pop on a tile when clicked."""
        from .theme import RED, ON_RED
        entry = getattr(self, 'hud_items', {}).get(key)
        if not entry:
            return
        poly, icon, text, _corner, _glyph, c = entry
        try:
            c.itemconfigure(poly, fill=RED)
            c.itemconfigure(icon, fill=ON_RED)
            c.itemconfigure(text, fill=ON_RED)
            self.root.after(120, lambda: self.update_hud(False))
        except tk.TclError:
            pass

    def add_bubble(self, role, text, stamp=None, flash=False):
        """Comic speech bubble: Saber's on paper with a red name tag and a tail, yours in solid black."""
        from .theme import PAPER, PAPER_HI, INK, RED, ON_INK, ON_RED, MUTED
        user = role == 'user'
        holder = tk.Frame(self.chat, bg=PAPER)
        fill = INK if user else PAPER_HI
        bubble = tk.Frame(holder, bg=fill, highlightthickness=2, highlightbackground=INK, padx=14, pady=8, cursor='arrow')
        bubble.pack(side='top', anchor='e' if user else 'w')
        head = tk.Frame(bubble, bg=fill)
        if not user:
            head.pack(fill='x', pady=(0, 4))
            tk.Label(head, text=' SABER // ', bg=RED, fg=ON_RED, font=('Segoe UI Black', 9, 'italic')).pack(side='left')
            tk.Label(head, text=stamp or ('SYS' if text.startswith(f"I'm here, {USER_NAME}.") else time.strftime('%H:%M')), bg=fill,
                     fg=MUTED, font=('Consolas', 9, 'bold')).pack(side='right', padx=(14, 0))
        var = tk.StringVar(value=text)
        saber_font, user_font = chat_fonts(self.root)
        body = tk.Label(bubble, textvariable=var, bg=fill, fg=ON_INK if user else INK, font=user_font if user else saber_font,
                        justify='left', anchor='w', wraplength=self.bubble_width())
        body.pack(anchor='e' if user else 'w')
        # tail: a small inked triangle under the bubble
        tail = tk.Canvas(holder, width=26, height=12, bg=PAPER, highlightthickness=0)
        tail.pack(side='top', anchor='e' if user else 'w', padx=(0, 18) if user else (22, 0))
        if user:
            tail.create_polygon(2, 0, 22, 0, 24, 11, fill=INK, outline=INK)
        else:
            tail.create_polygon(4, 0, 24, 0, 1, 11, fill=PAPER_HI, outline=INK, width=2)
            tail.create_line(5, 0, 22, 0, fill=PAPER_HI, width=3)
        def scroll(event):
            self.chat.yview_scroll(int(-event.delta / 120), 'units')
            return 'break'
        def copy(_event, v=var):
            self.root.clipboard_clear()
            self.root.clipboard_append(v.get())
            self.notice.set('Message copied.')
        for widget in (holder, bubble, head, body, tail):
            widget.bind('<MouseWheel>', scroll)
            widget.bind('<Button-3>', copy)
        self.chat.configure(state='normal')
        start = self.chat.index('end-1c')
        self.chat.window_create('end', window=holder, padx=4, pady=4)
        self.chat.insert('end', '\n')
        self.chat.tag_add('bubble_right' if user else 'bubble_left', start, 'end-1c')
        self.bubble_labels.append(body)
        if flash:
            flash_border(bubble, INK, start=RED)
        return var

    def bubble_width(self):
        try:
            width = self.chat.winfo_width()
        except tk.TclError:
            width = 0
        return max(220, int((width if width > 50 else 600) * 0.68))

    def rewrap_bubbles(self):
        width = self.bubble_width()
        for label in list(getattr(self, 'bubble_labels', [])):
            try:
                label.configure(wraplength=width)
            except tk.TclError:
                self.bubble_labels.remove(label)

    def render_history(self):
        crumb('render_history', len(self.history))
        self.chat.configure(state='normal')
        for child in self.chat.winfo_children():
            child.destroy()
        self.chat.delete('1.0', 'end')
        self.bubble_labels = []
        self.stream_var = None
        if not self.history:
            self.add_bubble('saber', f"I'm here, {USER_NAME}.\nA quiet moment, or something to take care of? Write below, or speak to me. Use Mini to keep me beside you.")
        shown=[m for m in self.history[-100:] if m['content']]
        for n,message in enumerate(shown):
            self.add_bubble('user' if message['role']=='user' else 'saber', message['content'], message.get('time') or '--:--',
                            flash=(n==len(shown)-1))
        self.chat.configure(state='disabled')
        self.scroll_bottom()

    def scroll_bottom(self, only_if_near=False):
        """Show the newest message. Bubbles are embedded widgets that get their size a moment later,
        so scroll again once Tk has laid them out. While a reply streams in, stay put if you scrolled up to read."""
        try:
            if only_if_near and self.chat.yview()[1] < 0.97:
                return
            self.chat.update_idletasks()
            self.chat.yview_moveto(1.0)
            self.root.after(60, lambda: self.chat.yview_moveto(1.0))
        except tk.TclError:
            pass

    def drag_start(self, event):
        self.drag_origin = (event.x_root, event.y_root, self.root.winfo_x(), self.root.winfo_y())
        self.dragged = False

    def drag_move(self, event):
        sx, sy, x, y = self.drag_origin
        dx, dy = event.x_root-sx, event.y_root-sy
        if abs(dx)+abs(dy)>4:
            self.dragged = True
            self.root.geometry(f'{x+dx:+d}{y+dy:+d}')

    def art_release(self, _):
        if getattr(self, 'hud_hover', None):
            return  # a HUD button was clicked, not Saber
        if not self.dragged and getattr(self, 'mood', None) is not None and self.mood.asleep:
            self.mood.touch('poke')      # poke her awake: wake-up animation + a sleepy line
            return
        if not self.dragged:
            if getattr(self, 'mood', None) is not None:
                self.mood.poke('poke')              # every click counts; spam it and she gets annoyed
            self.play_motion('shake' if len(getattr(self.mood, 'pokes', [])) >= 3 else 'bounce')
            if time.monotonic()-self.last_click>1.8:
                self.last_click = time.monotonic()
                self.pose, self.pose_until = 5, time.monotonic()+1.7
                if self.settings['voice_clips']:
                    self.play_clip()

    def roam_glitches(self):
        """Old neon glitch slices; the comic page stays still."""
        return

    def play_motion(self, kind, duration=None):
        """Short reactions that move the existing artwork: hop, shake, bounce."""
        self.motion_kind=kind
        self.motion_start=time.monotonic()
        self.motion_end=self.motion_start+(duration or {'hop':0.7,'shake':0.5,'bounce':0.45}.get(kind,0.6))

    def motion_offset(self):
        now=time.monotonic()
        dx=dy=0.0
        if now<getattr(self,'motion_end',0):
            p=(now-self.motion_start)/max(0.01,self.motion_end-self.motion_start)
            kind=self.motion_kind
            if kind=='hop':          # two little happy hops
                dy=-abs(math.sin(p*math.pi*2))*14*(1-p*0.5)
            elif kind=='shake':      # quick no-no shake
                dx=math.sin(p*math.pi*8)*6*(1-p)
            elif kind=='bounce':
                dy=-abs(math.sin(p*math.pi))*9
        # lean toward the chat while you type
        try:
            typing=self.root.focus_get() is self.input and bool(self.input.get('1.0','end-1c').strip())
        except (tk.TclError, KeyError):
            typing=False
        target=1.0 if typing else 0.0
        self.lean=getattr(self,'lean',0.0)+(target-getattr(self,'lean',0.0))*0.15
        dy+=self.lean*6
        dx+=math.sin(now*3)*1.5*self.lean
        return dx,dy

    def sync_art_window(self, _event=None):
        """The character lives inside the main page now; nothing to keep in sync."""
        return

    def resize_start(self, event):
        self.resize_origin = (event.x_root, event.y_root, self.root.winfo_width(), self.root.winfo_height())

    def resize_move(self, event):
        x,y,w,h = self.resize_origin
        self.root.geometry(f'{max(840,w+event.x_root-x)}x{max(760,h+event.y_root-y)}')
        self.sync_art_window()

    def toggle_compact(self):
        """Without a tray icon, hiding just minimises the page."""
        self.compact = not self.compact
        try:
            self.root.iconify()
        except tk.TclError:
            pass

    def enter(self, event):
        if event.state & 1:
            return None
        self.submit()
        return 'break'

    def submit(self):
        # reminders / timers are handled right here (no model needed, works even while the model loads)
        peek = self.input.get('1.0','end').strip()
        if peek and not self.attached_image and not self.busy and not self.listening and getattr(self,'planner',None):
            try:
                reply = self.planner.handle_chat(peek)
            except Exception as error:
                reply = None
                print('reminder parse failed:', error)
            if reply:
                self.screen_comments.user_spoke()
                self.input.delete('1.0','end')
                stamp=time.strftime('%H:%M')
                self.history.append({'role':'user','content':peek,'time':stamp})
                self.history.append({'role':'assistant','content':reply,'time':stamp})
                self.render_history()
                try:self.voice.say(reply)
                except Exception:pass
                self.persist()
                return
        if self.busy or self.listening or not self.engine.ready:
            return
        self.screen_comments.interrupt()
        text = self.input.get('1.0','end').strip()
        if not text and self.attached_image:
            text = 'Describe this picture.'
        if not text:
            return
        if len(text)>8000:
            self.notice.set('Please split this into shorter messages (8000 characters maximum).')
            return
        self.screen_comments.user_spoke()
        self.input.delete('1.0','end')
        self.history.append({'role':'user','content':text,'time':time.strftime('%H:%M')})
        self.chat.configure(state='normal')
        self.add_bubble('user', text, self.history[-1]['time'])
        self.stream_var = self.add_bubble('saber', '\u25CF', flash=True)
        self.stream_started = False
        self.animate_typing(self.stream_var)
        self.chat.configure(state='disabled')
        self.scroll_bottom()
        self.busy, self.failed = True, False
        self.task_layer(self.settings['always_on_top'])
        self.pause_wake()
        self.reply_clip_played = False
        self.cancel = threading.Event()
        self.notice.set('')
        self.pose = 3
        settings=self.settings
        context=getattr(self,'chess_context',None)
        self.chess_context=None
        chess=getattr(self,'chess_window',None)
        try:
            if context and chess and chess.window.winfo_exists():
                settings=dict(self.settings,_chess_context=context)
        except tk.TclError:
            pass
        self.engine.chat(self.history,settings,self.cancel,self.attached_image)
        self.attached_image = None
        self.history.append({'role':'assistant','content':''})
        self.controls_update()

    def task_layer(self, topmost):
        # Keep the companion visible; move it aside only for an obstructed pointer target.
        self.layer_topmost=bool(topmost)
        self.root.attributes('-topmost',bool(topmost))
        self.art_window.attributes('-topmost',bool(topmost))
        if hasattr(self,'mini'):
            self.mini.window.attributes('-topmost',bool(topmost))
        if self.settings_window and self.settings_window.winfo_exists():
            self.settings_window.attributes('-topmost',bool(topmost))

    def avoid_pointer(self,x,y):
        from .mini import keep_visible
        windows=[self.mini.window] if self.mini.visible else [self.root]
        if self.settings_window and self.settings_window.winfo_exists():windows.append(self.settings_window)
        for window in windows:
            if window.state() in ('withdrawn','iconic'):continue
            left,top=window.winfo_x(),window.winfo_y()
            width,height=window.winfo_width(),window.winfo_height()
            if not (left<=x<left+width and top<=y<top+height):continue
            # Try both sides of the click, then above/below it, constrained to the monitor.
            for px,py in ((x-width-24,top),(x+24,top),(left,y-height-24),(left,y+24)):
                window.geometry(f'{px:+d}{py:+d}');keep_visible(window);window.update_idletasks()
                if not (window.winfo_x()<=x<window.winfo_x()+width and window.winfo_y()<=y<window.winfo_y()+height):break
        if self.mini.visible:
            self.settings['mini_position']=[self.mini.window.winfo_x(),self.mini.window.winfo_y()]
            pet=getattr(self.mini,'pet',None)
            if pet:   # the pet's physics owns her position: move her body to where the window was pushed
                pet.x,pet.y=float(self.mini.window.winfo_x()),float(self.mini.window.winfo_y())
        else:self.animate()

    def refresh_topmost(self):
        """Restore overlay ordering without activating or moving either window."""
        if self.closed or not self.settings['always_on_top'] or not self.layer_topmost:
            return
        # Settings is already topmost. Leave its entire dialog/popup stack
        # alone, even if Windows briefly changes foreground during selection.
        if self.settings_window and self.settings_window.winfo_exists() and self.settings_window.state() not in ('withdrawn','iconic'):
            return
        studio=getattr(self,'image_studio',None)
        if studio and studio.window.winfo_exists() and studio.window.state() not in ('withdrawn','iconic'):
            return
        from ctypes import wintypes as W
        u=ctypes.windll.user32
        u.GetAncestor.argtypes,u.GetAncestor.restype=[W.HWND,W.UINT],W.HWND
        u.SetWindowPos.argtypes=[W.HWND,W.HWND,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,W.UINT]
        u.GetForegroundWindow.restype=W.HWND
        u.GetWindowThreadProcessId.argtypes=[W.HWND,ctypes.POINTER(W.DWORD)]
        # Tk popdowns and menus have their own windows and grabs. Raising the
        # owner underneath them disrupts selection and can cover the popup.
        pid=W.DWORD()
        u.GetWindowThreadProcessId(u.GetForegroundWindow(),ctypes.byref(pid))
        if pid.value==os.getpid() or self.root.tk.call('grab','current'):
            return
        if u.GetAsyncKeyState(0x01)&0x8000:
            return
        # Never fight a full-screen app (Spotify full screen, games, videos): re-raising over it every
        # second makes it flicker, closes its menus and can kick games out of full screen.
        front=u.GetForegroundWindow()
        if front:
            rect=W.RECT();u.GetWindowRect(front,ctypes.byref(rect))
            u.MonitorFromWindow.argtypes,u.MonitorFromWindow.restype=[W.HWND,W.DWORD],ctypes.c_void_p
            u.GetMonitorInfoW.argtypes=[ctypes.c_void_p,ctypes.c_void_p]
            monitor=u.MonitorFromWindow(front,2)
            class MONITORINFO(ctypes.Structure):
                _fields_=[('cbSize',W.DWORD),('rcMonitor',W.RECT),('rcWork',W.RECT),('dwFlags',W.DWORD)]
            info=MONITORINFO();info.cbSize=ctypes.sizeof(MONITORINFO)
            if monitor and u.GetMonitorInfoW(monitor,ctypes.byref(info)):
                m=info.rcMonitor
                if rect.left<=m.left and rect.top<=m.top and rect.right>=m.right and rect.bottom>=m.bottom:
                    return
        u.GetWindowLongW.argtypes,u.GetWindowLongW.restype=[W.HWND,ctypes.c_int],ctypes.c_long
        windows=[self.root,self.art_window]
        if hasattr(self,'mini') and self.mini.visible:
            windows.append(self.mini.window)
        elif self.root.state() in ('withdrawn','iconic'):
            return
        if self.settings_window and self.settings_window.winfo_exists():
            windows.append(self.settings_window)
        for window in windows:
            if window.state() not in ('withdrawn','iconic'):
                hwnd=u.GetAncestor(window.winfo_id(),2)
                if u.GetWindowLongW(hwnd,-20)&0x8:
                    continue   # already topmost: touching the z-order again closes other apps' menus/popups
                # NOMOVE | NOSIZE | NOACTIVATE | NOOWNERZORDER
                u.SetWindowPos(hwnd,W.HWND(-1),0,0,0,0,0x0013|0x0200)

    def maintain_topmost(self):
        if self.closed:
            return
        try:
            self.refresh_topmost()
        finally:
            if not self.closed:
                self.root.after(1000,self.maintain_topmost)

    def controls_update(self):
        self.send_button.configure(state='normal' if self.engine.ready and not self.busy and not self.listening else 'disabled')
        self.mic_button.configure(state='disabled' if self.busy or self.listening else 'normal')
        self.stop_button.configure(state='normal' if self.busy or self.listening else 'disabled')
        self.input.configure(state='disabled' if self.busy or self.listening else 'normal')

    def approve(self, allowed):
        if self.approval is not None:
            self.approval.put(allowed)
            self.approval = None
        self.review_frame.pack_forget()

    def stop(self):
        # Stop cancels what she is doing right now; self-directed mode stays as set in Settings.
        self.screen_comments.interrupt()
        self.mic_auto_send=False
        self.settings['wake_word'] = False
        self.pause_wake()
        self.wake_state = 'Off'
        self.cancel.set()
        try:self.voice.stop()
        except Exception:pass
        player=getattr(self,'chess_player',None)
        if player:player.stop()
        self.approve(False)
        if self.busy:
            self.status.set('Stopping…')
            def unstick():
                if self.status.get()=='Stopping…':
                    self.busy=False
                    self.status.set('Stopped.')
                    self.controls_update()
            self.root.after(8000, unstick)
        else:
            self.status.set('Stopped.')

    def mute_audio(self):
        self.audio_muted=True
        self.settings['wake_word']=False
        self.pause_wake()
        self.mic_auto_send=False
        if self.mic_session_active:self.cancel.set()
        self.wake_state='Muted'
        self.notice.set('Audio muted. Click the mic to record one phrase.')

    def comment_now(self):
        if self.busy or self.listening or not self.engine.ready:
            self.notice.set('Finish the current task or recording first.');return
        if not self.settings['screen_access']:
            self.notice.set('Enable screen reading in Settings first.');return
        if self.screen_comments.thread and self.screen_comments.thread.is_alive():
            self.notice.set('A comment is already being prepared.');return
        self.notice.set('Looking at your screen…')
        self.screen_comments.tick(force=True)

    def microphone(self, auto_send=False):
        if self.mic_session_active:
            self.mute_audio();return
        if self.busy or self.listening:
            return
        self.audio_muted=False
        self.mic_session_active=True
        try:self.voice.stop()
        except Exception:pass
        self.screen_comments.interrupt()
        self.pause_wake()
        ctypes.windll.winmm.mciSendStringW('close saber_voice',None,0,None)
        self.listening = True
        self.mic_auto_send=auto_send
        self.failed=False
        self.cancel = threading.Event()
        self.pose = 2
        self.status.set('Preparing microphone…')
        self.notice.set('Your spoken phrase will be sent to Saber.' if auto_send else 'Review your words below before sending.')
        self.controls_update()
        def work():
            try:
                self.events.put(('transcript',listen(self.cancel,lambda: self.events.put(('listening_ready',None)),self.settings.copy())))
            except Exception as error:
                self.events.put(('mic_error',str(error)))
        threading.Thread(target=work,daemon=True).start()

    def pause_wake(self):
        self.wake_cancel.set()
        self.wake_generation += 1
        self.wake_state='Paused' if self.settings['wake_word'] else 'Off'

    def toggle_wake(self):
        self.settings['wake_word']=not self.settings['wake_word']
        self.audio_muted=not self.settings['wake_word']
        self.pause_wake()
        self.persist()

    def maintain_wake(self):
        if self.preview or self.closed:
            return
        if self.audio_muted or not self.settings['wake_word'] or self.busy or self.listening or not self.engine.ready:
            if self.wake_thread and self.wake_thread.is_alive() and not self.wake_cancel.is_set():
                self.pause_wake()
            return
        if self.wake_thread and self.wake_thread.is_alive():
            return
        mode=ctypes.create_unicode_buffer(64)
        ctypes.windll.winmm.mciSendStringW('status saber_voice mode',mode,64,None)
        if mode.value=='playing':
            self.wake_resume=time.monotonic()+1.5
            return
        if time.monotonic()<self.wake_resume:
            return
        self.wake_cancel=threading.Event()
        cancel=self.wake_cancel
        self.wake_generation+=1
        generation=self.wake_generation
        self.wake_state='Preparing microphone'
        payload={k:self.settings.get(k) for k in ('speech_model','speech_language','microphone_device','audio_source')}
        def work():
            try:
                run_process('companion.wake',payload,cancel,timeout=86400,
                    on_event=lambda event:self.events.put(('wake_event',(generation,event))))
            except Exception as error:
                if not cancel.is_set():
                    self.events.put(('wake_event',(generation,{'error':str(error)})))
        self.wake_thread=threading.Thread(target=work,daemon=True)
        self.wake_thread.start()

    def play_clip(self, clip=None):
        self.pause_wake()
        self.wake_resume=time.monotonic()+2
        path = str((ROOT/'voice'/(clip or self.clip)).resolve())
        winmm = ctypes.windll.winmm
        winmm.mciSendStringW('close saber_voice',None,0,None)
        error = winmm.mciSendStringW(f'open "{path}" type mpegvideo alias saber_voice',None,0,None)
        if error:
            self.notice.set('This voice clip could not be played.')
            return
        winmm.mciSendStringW(f'setaudio saber_voice volume to {int(self.settings["volume"]*1000)}',None,0,None)
        winmm.mciSendStringW('play saber_voice',None,0,None)

    def start_watchdog(self):
        """If the window stops responding for 6 s, write every thread's stack to data/python-hang.log (finds freezes)."""
        import faulthandler
        self.heartbeat=time.monotonic()
        def watch():
            dumped=False
            beat=0
            last=time.monotonic()
            while not self.closed:
                time.sleep(1)
                now=time.monotonic()
                if now-last>5:              # this thread was frozen too: the PC slept, the window did not hang
                    self.heartbeat=now
                last=now
                stuck=time.monotonic()-self.heartbeat
                beat+=1
                if beat%2==0:
                    try:
                        # plain attributes only: Tk must never be called from this thread
                        crumb('alive', f'ui_age={stuck:.1f}s', 'mood='+str(getattr(getattr(self,'mood',None),'state','?')),
                              'studio='+('yes' if getattr(self,'image_studio',None) else 'no'),
                              'busy='+str(self.busy))
                    except Exception as error:
                        crumb('alive', 'state read failed', error)
                if stuck>6 and not dumped:
                    try:
                        with open(DATA/'python-hang.log','a',encoding='utf-8') as log:
                            log.write(f'\n=== window not responding for {stuck:.0f} s at {time.strftime("%Y-%m-%d %H:%M:%S")} ===\n')
                            log.flush()
                            faulthandler.dump_traceback(file=log,all_threads=True)
                    except Exception:
                        pass
                    dumped=True
                elif stuck<2:
                    dumped=False
        threading.Thread(target=watch,daemon=True,name='freeze-watchdog').start()

    def tick(self):
        self.heartbeat=time.monotonic()
        if self.closed:
            return
        while True:
            try:
                kind,value = self.events.get_nowait()
                if kind!='delta':crumb('event',kind)
            except queue.Empty:
                break
            if kind=='ready':
                self.status.set('At your service.')
                self.controls_update()
                if getattr(getattr(self,'engine',None),'task_fallback',None):
                    self.notice.set('The commands model could not load (its file or vision file is missing), so the chat model handles commands for now. Fix it in Settings → Model & vision.')
                if not getattr(self,'_greeted',False):
                    self._greeted=True
                    self.toast('SABER // BLADE ONLINE','Link to Avalon secured. Ready when you are.',GOLD,'\u2694')
                    from .fx import play as play_fx
                    play_fx(self,'cut',tag='BLADE ONLINE')      # the boot cut across the screen
                    try:
                        from .mini import glitch_in
                        if self.root.state()=='normal':glitch_in(self.root)
                    except Exception:
                        pass
            elif kind=='boot_error':
                self.failed=True
                self.status.set('Model needs attention')
                self.notice.set(value[:350]+' Open Settings to retry.')
            elif kind=='status':
                self.status.set(value)
                self.pose = 3
            elif kind=='listening_ready':
                self.status.set('Listening · speak one phrase (up to 12 seconds)')
            elif kind=='delta' and not self.cancel.is_set():
                if not self.reply_clip_played:
                    self.reply_clip_played = True
                    clips = list((ROOT/'voice').glob('*.mp3'))
                    if clips and self.settings['reply_voice_clips']:
                        self.play_clip(random.choice(clips).name)
                self.history[-1]['content'] += value
                if getattr(self,'stream_var',None) is not None:
                    current='' if not getattr(self,'stream_started',False) else self.stream_var.get()
                    self.stream_started=True
                    self.stream_var.set(current+value)
                else:
                    self.chat.configure(state='normal')
                    self.chat.insert('end',value,'body')
                    self.chat.configure(state='disabled')
                self.scroll_bottom(only_if_near=True)
                self.pose = 4
                self.status.set('Replying…')
            elif kind=='review':
                name,args,self.approval = value
                if self.cancel.is_set():
                    self.approve(False)
                    continue
                self.review_title.configure(text='Permit '+name.replace('_',' ')+'?')
                self.review_text.configure(state='normal')
                self.review_text.delete('1.0','end')
                self.review_text.insert('1.0',json.dumps(args,ensure_ascii=False,indent=2))
                self.review_text.configure(state='disabled')
                self.review_frame.pack(side='bottom',fill='x',before=self.chat,pady=5)
                self.status.set('Awaiting your command')
                self.pose = 2
                self.show()
            elif kind=='action':
                self.actions.append(value)
                self.actions = self.actions[-100:]
            elif kind in ('screen_comment','screen_comment_now','emblem'):
                token,text=value[:2]
                feeling=value[2] if kind=='emblem' else None
                if kind=='emblem':kind='screen_comment'
                if token.is_set() or token is not self.screen_comments.cancel or self.busy or self.listening or (kind=='screen_comment' and not self.settings.get('spontaneous_comments',True)):continue
                if kind=='screen_comment_now':self.notice.set('')
                if not text or text.upper().startswith('SKIP'):
                    if kind=='screen_comment_now':self.notice.set('Nothing worth commenting on right now.')
                    continue
                from .backend import clean_reply
                text=brief(clean_reply(text),1)
                if self.is_repeat(text) and kind=='screen_comment':
                    self.screen_comments.recent=(self.screen_comments.recent+[text])[-6:]
                    if hasattr(self.screen_comments,'missed'):self.screen_comments.missed('too close to a recent line')
                    continue
                if kind=='screen_comment' and (self.input.get('1.0','end').strip() or self.mini.entry.get().strip()):continue
                self.history.append({'role':'assistant','content':text,'time':time.strftime('%H:%M')})
                self.failed=False
                self.notice.set('')
                self.screen_comments.recent=(self.screen_comments.recent+[text])[-6:]
                if kind=='screen_comment':
                    self.screen_comments.unanswered+=1
                if self.settings.get('tts_speak_comments'):
                    self.voice.say(text)   # only when 'Speak replies' is on too
                self.render_history()
                self.pose,self.pose_until=5,time.monotonic()+3
                if feeling:
                    crumb('emblem', feeling)
                    from .emblem import show as show_emblem
                    show_emblem(self,feeling,text)
                    crumb('emblem shown')
            elif kind=='initiative':
                from .initiative import start
                start(self,*value)
            elif kind=='comment_error':
                self.notice.set(value[:300])
            elif kind=='avoid_pointer':
                x,y,ack=value
                try:self.avoid_pointer(x,y)
                finally:ack.put(True)
            elif kind=='error':
                self.failed = True
                self.notice.set(value[:450])
                self.status.set('Stopped' if self.cancel.is_set() else 'Attention needed')
                self.pose,self.pose_until = 7,time.monotonic()+4
                self.play_motion('shake')
                if not self.cancel.is_set():
                    self.toast('TASK FAILED',value[:90],PINK,'\u2716')
                    if hasattr(self.mini,'react'):self.mini.react('confused',3)
            elif kind=='done':
                self.busy = False
                if not self.failed and not self.cancel.is_set():
                    self.play_motion('hop')
                    last_user=next((m['content'] for m in reversed(self.history) if m.get('role')=='user'),'')
                    if last_user.strip().startswith('5'):
                        reply=next((m['content'] for m in reversed(self.history) if m.get('role')=='assistant' and m.get('content')),'Done.')
                        self.toast('TASK COMPLETE',reply[:90],GOLD,'\u2714')
                        if hasattr(self.mini,'react'):self.mini.react('celebrate',2.6)
                if self.history and self.history[-1].get('role')=='assistant':
                    self.history[-1].setdefault('time',time.strftime('%H:%M'))
                    last_said=next((m['content'] for m in reversed(self.history) if m.get('role')=='user'),'')
                    if not last_said.strip().startswith('5'):
                        short=brief(self.history[-1].get('content',''),2)
                        if short!=self.history[-1].get('content',''):
                            self.history[-1]['content']=short
                            if getattr(self,'stream_var',None) is not None:
                                self.stream_var.set(short)   # trim the bubble in place; no full redraw
                            else:
                                self.render_history()
                    if not self.failed and not self.cancel.is_set():
                        self.voice.say(self.history[-1].get('content',''))
                reaction=getattr(self,'initiative_comment',None)
                self.initiative_comment=None
                if reaction and not self.failed and not self.cancel.is_set():
                    self.history.append({'role':'assistant','content':reaction,'time':time.strftime('%H:%M')})
                    self.render_history()
                self.task_layer(self.settings['always_on_top'])
                self.approve(False)
                if not self.failed:
                    self.pose,self.pose_until = 6,time.monotonic()+2.5
                    self.status.set('At your service.')
                self.controls_update()
                self.persist()
            elif kind in ('transcript','mic_error'):
                auto_send=self.mic_auto_send
                was_muted=self.audio_muted or self.cancel.is_set()
                self.audio_muted=True
                self.mic_session_active=False
                self.mic_auto_send=False
                self.listening = False
                self.controls_update()
                if was_muted:
                    self.status.set('Audio muted');self.notice.set('');continue
                if kind=='transcript':
                    self.input.delete('1.0','end')
                    self.input.insert('1.0',value)
                    self.status.set('Review your words, then send.')
                    self.notice.set('')
                    if auto_send and not self.cancel.is_set():
                        self.submit()
                else:
                    self.failed=True
                    self.notice.set(value[:400])
                    self.status.set('Microphone needs attention')
                if not self.busy:self.pose = 0
            elif kind=='show':
                self.show()
            elif kind=='quit':
                self.close()
                return
            elif kind=='tray_error':
                self.tray = None
                self.notice.set(value)
            elif kind=='memory_freed':
                self.listening = False
                self.controls_update()
                self.status.set('Memory released · next reply reloads the model.')
            elif kind=='memory_error':
                self.listening = False
                self.controls_update()
                self.notice.set(value)
            elif kind=='wake_event':
                generation,event=value
                if generation!=self.wake_generation or not self.settings['wake_word']:
                    continue
                if event.get('wake_ready'):
                    self.wake_state='Say Saber'
                elif event.get('wake_detected'):
                    self.wake_state='Listening for your command'
                    self.pose,self.pose_until=2,time.monotonic()+10
                elif event.get('command') and not self.busy and not self.listening:
                    self.input.delete('1.0','end')
                    self.input.insert('1.0',event['command'])
                    self.submit()
                elif event.get('error'):
                    self.settings['wake_word']=False
                    self.wake_state='Mic error'
                    self.notice.set(event['error'][:250])
        if (self.busy or self.listening or self.settings['wake_word'] or self.settings.get('self_directed',True)) and all(ctypes.windll.user32.GetAsyncKeyState(k)&0x8000 for k in (0x11,0x12,0x1b)):
            self.stop()
        self.maintain_wake()
        self.screen_comments.tick()
        screen='Screen: live (2s)' if self.settings['live_screen'] and self.settings['screen_access'] else 'Screen: on request'
        if self.engine.screen.error:
            screen='Screen: unavailable'
        self.presence.set(f'Mic: {self.wake_state}   ·   {screen}   ·   '+('Review actions' if self.settings['review_actions'] else 'Automatic actions'))
        self.wake_button.configure(text='Wake: on' if self.settings['wake_word'] else 'Wake: off')
        self.mic_button.configure(text='Mute mic' if self.mic_session_active else 'Mic: muted',state='normal' if self.mic_session_active or not self.busy else 'disabled')
        self.stop_button.configure(state='normal' if self.busy or self.listening or self.settings['wake_word'] else 'disabled')
        try:
            self.mood.update()
        except Exception as error:
            print('mood update failed:', error)
        try:
            self.planner.tick()
        except Exception as error:
            print('planner tick failed:', error)
        self.animate()
        try:
            self.mini.update()
        except Exception as error:   # a mini-window glitch must never stop Saber's main loop
            print('mini update failed:',error)
        self.root.after(50,self.tick)

    def animate(self):
        """Saber's animation inside her panel on the left (idle, thinking, typing, reading, wave)."""
        from .theme import RED
        if self.root.state() in ('withdrawn', 'iconic'):
            return
        panel = getattr(self, 'art_panel', None)
        if not panel:
            return
        px0, py0, px1, py1 = panel
        pw, ph = px1 - px0, py1 - py0
        size = (max(1, pw - 20), max(1, min(ph - 24, int((pw - 20) * 1.55))))   # pet frames are ~0.64 wide per height
        if size != self.art_size:
            if size != self.pending_art_size:
                self.pending_art_size, self.resize_since = size, time.monotonic()
            if not self.photos or time.monotonic() - self.resize_since > .2:
                from .artwork import render_sprites
                edge = size[1]
                paths = render_sprites(ROOT / 'animations/saber-mini.png', (edge, edge), DATA / 'render-cache/main-chibi', grid=1)
                self.photos = [tk.PhotoImage(file=str(paths[0]))] * 9
                self.art_size = size
        elapsed = time.monotonic() - self.started
        pose = self.pose if self.busy or self.listening or time.monotonic() < self.pose_until else 0
        image = self.hero_frame(size[1], elapsed)
        self.art.itemconfigure(self.art_item, image=image or self.photos[pose])
        motion = self.settings.get('animated_background', True)
        reaction = max(0, min(1, self.pose_until - time.monotonic())) if motion else 0
        mx, my = self.motion_offset() if motion else (0, 0)
        cx = (px0 + px1) / 2
        self.art.coords(self.art_item, cx + mx, (py0 + py1) / 2 + 6 - abs(math.sin(reaction * 7)) * 3 + my)
        self.art.tag_raise(self.art_item)
        self.update_mood_badge(px0, py0, px1, py1)
        for i, spark in enumerate(self.reaction_sparks):
            self.art.coords(spark, px0 + 34 + i * (pw - 68) / 3, py0 + 40 - (1 - reaction) * 20 - (i % 2) * 12)
            self.art.itemconfigure(spark, state='normal' if reaction > 0 and not self.busy else 'hidden')
            self.art.tag_raise(spark)
        active = self.busy and self.approval is None
        bx, by = px1 - 46, py0 + 30
        self.art.coords(self.bubble, bx - 30, by - 14, bx + 30, by + 14)
        self.art.itemconfigure(self.bubble, state='normal' if active else 'hidden')
        self.art.tag_raise(self.bubble)
        for i, dot in enumerate(self.dots):
            x = bx + (i - 1) * 14
            y = by - 3 * max(0, math.sin(elapsed * 7 - i * .9))
            self.art.coords(dot, x - 3, y - 3, x + 3, y + 3)
            self.art.itemconfigure(dot, state='normal' if active else 'hidden')
            self.art.tag_raise(dot)

    def update_mood_badge(self, px0, py0, px1, py1):
        """Status sticker + four stat bars in the top-left of her panel, T-SETTINGS clock bottom-right."""
        from .theme import INK, ON_INK, RED, PAPER_HI
        mood = getattr(self, 'mood', None)
        if mood is None:
            return
        c = self.art
        bars = (('happy', '♥', '#ff2a3c'), ('energy', '⚡', '#ffc94a'), ('bored', '~', '#45c4d0'), ('anger', '✖', '#f2ede4'))
        if not hasattr(self, 'mood_items'):
            card = c.create_rectangle(0, 0, 1, 1, fill=PAPER_HI, outline=INK, width=2, tags='mstats')
            poly = c.create_polygon(0, 0, 1, 0, 1, 1, fill=INK, outline='', tags='mstats')
            text = c.create_text(0, 0, anchor='w', fill=ON_INK, font=('Segoe UI Black', 9, 'italic'), tags='mstats')
            dot = c.create_oval(0, 0, 1, 1, fill=RED, outline='', tags='mstats')
            rows = []
            for key, glyph, color in bars:
                rows.append((key, c.create_text(0, 0, text=glyph, fill=color if key != 'anger' else RED,
                                                font=('Segoe UI Symbol', 8, 'bold'), tags='mstats'),
                             c.create_rectangle(0, 0, 1, 1, fill=PAPER_HI, outline=INK, width=1, tags='mstats'),
                             c.create_rectangle(0, 0, 1, 1, fill=color, outline='', tags='mstats')))
            # T-SETTINGS clock
            clock = [c.create_oval(0, 0, 1, 1, fill=RED, outline='', tags='tclock'),
                     c.create_oval(0, 0, 1, 1, fill=PAPER_HI, outline=INK, width=2, tags='tclock'),
                     c.create_line(0, 0, 1, 1, fill=INK, width=2, capstyle='round', tags='tclock'),
                     c.create_line(0, 0, 1, 1, fill=RED, width=2, capstyle='round', tags='tclock'),
                     c.create_text(0, 0, text='T', fill=INK, font=('Segoe UI Black', 7, 'italic'), tags='tclock')]
            c.tag_bind('tclock', '<Button-1>', lambda e: (self.open_timing(), 'break')[1])
            c.tag_bind('tclock', '<Enter>', lambda e: (c.itemconfigure(clock[1], fill='#3a1218'), c.configure(cursor='hand2'),
                                                        self.notice.set('T-SETTINGS: how fast she gets bored, sleepy, and how her stats move.')))
            c.tag_bind('tclock', '<Leave>', lambda e: (c.itemconfigure(clock[1], fill=PAPER_HI), c.configure(cursor=''), self.notice.set('')))
            def stats_hint(_e):
                s = mood.stats
                self.notice.set(f"Happy {s['happy']:.0f} · Energy {s['energy']:.0f} · Bored {s['bored']:.0f} · Anger {s['anger']:.0f}"
                                '  — talk to her to lift her mood.')
            c.tag_bind('mstats', '<Enter>', stats_hint)
            c.tag_bind('mstats', '<Leave>', lambda e: self.notice.set(''))
            # "?" bubble beside the status: explains every status and stat
            helpers = [c.create_oval(0, 0, 1, 1, fill=RED, outline='', tags='mhelp'),
                       c.create_oval(0, 0, 1, 1, fill=PAPER_HI, outline=INK, width=2, tags='mhelp'),
                       c.create_text(0, 0, text='?', fill=INK, font=('Segoe UI Black', 9), tags='mhelp')]
            c.tag_bind('mhelp', '<Button-1>', lambda e: (self.open_status_help(), 'break')[1])
            c.tag_bind('mhelp', '<Enter>', lambda e: (c.itemconfigure(helpers[1], fill='#3a1218'), c.configure(cursor='hand2'),
                                                       self.notice.set('What do her statuses and stats mean?')))
            c.tag_bind('mhelp', '<Leave>', lambda e: (c.itemconfigure(helpers[1], fill=PAPER_HI), c.configure(cursor=''), self.notice.set('')))
            self.mood_items = (card, poly, text, dot, rows, clock, helpers)
            self.mood_shown = None
        card, poly, text, dot, rows, clock, helpers = self.mood_items
        label = mood.label() + ('  z Z' if mood.state in ('sleepy', 'tired') else '')
        if label != self.mood_shown:
            self.mood_shown = label
            c.itemconfigure(text, text=label)
        x, y = px0 + 12, py0 + 12
        c.coords(text, x + 18, y + 10)
        box = c.bbox(text)
        right = (box[2] if box else x + 80) + 9
        c.coords(poly, x + 4, y, right + 5, y, right, y + 20, x, y + 20)
        active = mood.state in ('focused', 'thinking', 'listening')
        on = not active or int(time.monotonic() * 4) % 2 == 0
        c.itemconfigure(dot, state='normal' if on else 'hidden', fill=RED if mood.state not in ('sleepy', 'tired') else '#77737e')
        c.coords(dot, x + 7, y + 6, x + 14, y + 13)
        hx, hy, hr = right + 16, y + 10, 8
        c.coords(helpers[0], hx - hr + 2, hy - hr + 2, hx + hr + 2, hy + hr + 2)
        c.coords(helpers[1], hx - hr, hy - hr, hx + hr, hy + hr)
        c.coords(helpers[2], hx, hy)
        # stat card
        width = 92
        c.coords(card, x, y + 24, x + width + 22, y + 24 + len(rows) * 11 + 6)
        for i, (key, glyph, back, fill) in enumerate(rows):
            ry = y + 30 + i * 11
            c.coords(glyph, x + 9, ry + 3)
            c.coords(back, x + 17, ry, x + 17 + width, ry + 6)
            value = mood.stats.get(key, 0) / 100
            c.coords(fill, x + 18, ry + 1, x + 18 + max(0, (width - 2) * value), ry + 6)
            if key == 'anger':
                c.itemconfigure(fill, fill=RED if value > 0.6 else INK)
        # clock, bottom-right inside the panel
        cx, cy, r = px1 - 22, py1 - 22, 13
        tick = time.localtime()
        c.coords(clock[0], cx - r + 3, cy - r + 3, cx + r + 3, cy + r + 3)
        c.coords(clock[1], cx - r, cy - r, cx + r, cy + r)
        a = math.radians((tick.tm_hour % 12) * 30 + tick.tm_min / 2 - 90)
        c.coords(clock[2], cx, cy, cx + math.cos(a) * 6, cy + math.sin(a) * 6)
        a = math.radians(tick.tm_min * 6 + tick.tm_sec / 10 - 90)
        c.coords(clock[3], cx, cy, cx + math.cos(a) * 9, cy + math.sin(a) * 9)
        c.coords(clock[4], cx - r - 4, cy - r - 2)
        for item in (card, poly, text, dot, *[i for row in rows for i in row[1:]], *clock, *helpers):
            c.tag_raise(item)

    def open_status_help(self):
        """Every status she can show and what her four stats mean (comic pop-up)."""
        from .theme import PAPER_HI, INK, RED, ON_INK, MUTED
        from .mood import LABELS
        old = getattr(self, 'status_help', None)
        try:
            if old is not None and old.winfo_exists():
                old.destroy()
                return
        except tk.TclError:
            pass
        arabic = self.settings.get('app_language') == 'ar'
        name = lambda key: LABELS[key][1 if arabic else 0]
        groups = [
            ('WORKING', [('focused', 'Running a 5 command on your PC.'), ('thinking', 'Writing her reply to you.'),
                         ('listening', 'Your mic is on; she is listening.')]),
            ('QUICK REACTIONS', [('pleased', 'You thanked her, praised her, or a task went well.'),
                                 ('surprised', 'Something caught her off guard (or she got picked up).'),
                                 ('confused', 'A task failed, or you poked / threw her too much.'),
                                 ('hello', 'She just said something on her own.'),
                                 ('poked', 'You clicked her. Once is fine.'),
                                 ('annoyed', 'You keep clicking her. Around 8 quick clicks and she draws her sword.'),
                                 ('waking', 'Just woke up. Give her a second.')]),
            ('FOCUS MODE', [('focus', 'A Focus session is running (Tools → FOCUS). She works with you and stays quiet.')]),
            ('MOODS', [('calm', 'Normal. You talked to her recently.'), ('happy', 'Happy is high and you are around: cheerful fidgets.'),
                       ('bored', 'Ignored for a while (T-SETTINGS: "Gets bored after").'),
                       ('grumpy', 'Anger is high. Go easy on the poking.'),
                       ('drowsy', 'Energy is low; she keeps nodding off.')]),
            ('SLEEP', [('sleepy', 'Asleep: ignored too long or out of energy. Wakes on her own after "Sleeps for" (T-SETTINGS), or click / talk to her.'),
                       ('tired', 'Asleep after midnight; she tires faster at night.')]),
        ]
        stats = [('♥ HAPPY', '#ff2a3c', 'Falls while she is ignored. Talking, thanks and gentle pokes raise it.'),
                 ('⚡ ENERGY', '#ffc94a', 'Drains while she is awake (faster at night). Refills while she sleeps or the app is closed.'),
                 ('~ BORED', '#45c4d0', 'Climbs while she is ignored. Talking to her drops it fast.'),
                 ('✖ ANGER', INK, 'Spikes when she is poked a lot, thrown, woken up or a task fails. Fades on its own and with kind words.')]
        win = self.status_help = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        win.configure(bg=RED)
        outer = tk.Frame(win, bg=INK)
        outer.pack(fill='both', expand=True, padx=(0, 6), pady=(0, 6))
        body = tk.Frame(outer, bg=PAPER_HI, padx=16, pady=10)
        body.pack(fill='both', expand=True, padx=2, pady=2)
        head = tk.Frame(body, bg=INK)
        head.pack(fill='x', pady=(0, 8))
        tk.Label(head, text=' ? STATUS GUIDE ', bg=INK, fg=ON_INK, font=('Segoe UI Black', 12, 'italic')).pack(side='left', pady=4)
        close = tk.Label(head, text=' ✕ ', bg=INK, fg=ON_INK, font=('Segoe UI Symbol', 11, 'bold'), cursor='hand2')
        close.pack(side='right')
        close.bind('<Button-1>', lambda e: win.destroy())
        drag = {}
        head.bind('<ButtonPress-1>', lambda e: drag.update(x=e.x_root - win.winfo_x(), y=e.y_root - win.winfo_y()))
        head.bind('<B1-Motion>', lambda e: win.geometry(f"+{e.x_root - drag['x']}+{e.y_root - drag['y']}"))
        columns = tk.Frame(body, bg=PAPER_HI)
        columns.pack(fill='both')
        left, right = tk.Frame(columns, bg=PAPER_HI), tk.Frame(columns, bg=PAPER_HI)
        left.pack(side='left', fill='y', anchor='n')
        tk.Frame(columns, bg=INK, width=2).pack(side='left', fill='y', padx=12)
        right.pack(side='left', fill='y', anchor='n')
        current = getattr(getattr(self, 'mood', None), 'state', None)
        for index, (title, items) in enumerate(groups):
            column = left if index < 2 else right
            tk.Label(column, text='/ ' + title, bg=PAPER_HI, fg=RED, font=('Bahnschrift SemiBold', 10)).pack(anchor='w', pady=(6, 2))
            for key, text in items:
                row = tk.Frame(column, bg=PAPER_HI)
                row.pack(fill='x', pady=1)
                now = key == current
                tk.Label(row, text=(' ● ' if now else ' ') + name(key) + ' ', bg=RED if now else INK, fg=ON_INK,
                         font=('Segoe UI Black', 8, 'italic'), width=13, anchor='w').pack(side='left', anchor='n')
                tk.Label(row, text=text + ('   ← now' if now else ''), bg=PAPER_HI, fg=INK, font=('Segoe UI', 9), wraplength=230,
                         justify='left', anchor='w').pack(side='left', padx=(8, 0), anchor='w')
        tk.Frame(body, bg=INK, height=2).pack(fill='x', pady=(10, 4))
        tk.Label(body, text='/ STATS  (0-100, saved between runs; hover the bars for exact numbers)', bg=PAPER_HI, fg=RED,
                 font=('Bahnschrift SemiBold', 10)).pack(anchor='w')
        mood = getattr(self, 'mood', None)
        for label, color, text in stats:
            row = tk.Frame(body, bg=PAPER_HI)
            row.pack(fill='x', pady=2)
            tk.Label(row, text=label, bg=PAPER_HI, fg=color if color != INK else RED, font=('Segoe UI Black', 9), width=10, anchor='w').pack(side='left')
            bar = tk.Canvas(row, width=70, height=8, bg=PAPER_HI, highlightthickness=1, highlightbackground=INK)
            bar.pack(side='left', padx=(0, 8))
            key = label.split()[-1].lower()
            value = mood.stats.get(key, 0) if mood is not None else 0
            bar.create_rectangle(0, 0, 70 * value / 100, 9, fill=color, outline='')
            tk.Label(row, text=text, bg=PAPER_HI, fg=INK, font=('Segoe UI', 9), wraplength=430, justify='left', anchor='w').pack(side='left')
        tk.Label(body, text='Timings live in T-SETTINGS (the clock in the bottom-right of her panel).', bg=PAPER_HI, fg=MUTED,
                 font=('Segoe UI', 9)).pack(anchor='w', pady=(8, 0))
        win.bind('<Escape>', lambda e: win.destroy())
        win.update_idletasks()
        x = self.art.winfo_rootx() + (self.art_panel[0] if getattr(self, 'art_panel', None) else 20)
        y = self.art.winfo_rooty() + (self.art_panel[1] if getattr(self, 'art_panel', None) else 20) + 40
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        win.geometry(f'+{max(0, min(sw - win.winfo_reqwidth(), x))}+{max(0, min(sh - win.winfo_reqheight() - 40, y))}')
        fade_in(win)

    def open_timing(self):
        """T-SETTINGS: her timings and how fast her stats move (comic pop-up next to the clock)."""
        from .mood import timing, TIMING_DEFAULTS
        from .theme import PAPER, PAPER_HI, INK, RED, ON_INK, ON_RED, MUTED
        old = getattr(self, 'timing_window', None)
        try:
            if old is not None and old.winfo_exists():
                old.lift()
                return
        except tk.TclError:
            pass
        t = timing(self.settings)
        win = self.timing_window = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        win.configure(bg=RED)
        frame = tk.Frame(win, bg=INK)
        frame.pack(fill='both', expand=True, padx=(0, 6), pady=(0, 6))
        PAPER = PAPER_HI
        body = tk.Frame(frame, bg=PAPER, padx=16, pady=10)
        body.pack(fill='both', expand=True, padx=2, pady=2)
        head = tk.Frame(body, bg=INK)
        head.pack(fill='x', pady=(0, 10))
        tk.Label(head, text=' ◷ T-SETTINGS ', bg=INK, fg=ON_INK, font=('Segoe UI Black', 12, 'italic')).pack(side='left', pady=4)
        tk.Label(head, text='/ TIMING', bg=INK, fg=RED, font=('Bahnschrift SemiBold', 10)).pack(side='left')
        close = tk.Label(head, text=' ✕ ', bg=INK, fg=ON_INK, font=('Segoe UI Symbol', 11, 'bold'), cursor='hand2')
        close.pack(side='right')
        drag = {}
        head.bind('<ButtonPress-1>', lambda e: drag.update(x=e.x_root - win.winfo_x(), y=e.y_root - win.winfo_y()))
        head.bind('<B1-Motion>', lambda e: win.geometry(f"+{e.x_root - drag['x']}+{e.y_root - drag['y']}"))

        def minutes(seconds):
            return f'{seconds / 60:.1f} min' if seconds >= 60 else f'{int(seconds)} s'
        values, labels = {}, {}
        def slider(key, title, low, high, step, fmt):
            row = tk.Frame(body, bg=PAPER)
            row.pack(fill='x', pady=(4, 0))
            tk.Label(row, text=title, bg=PAPER, fg=INK, font=('Bahnschrift SemiBold', 10)).pack(side='left')
            shown = tk.Label(row, text='', bg=PAPER, fg=RED, font=('Segoe UI Black', 10, 'italic'))
            shown.pack(side='right')
            var = tk.DoubleVar(value=t[key])
            def changed(_=None):
                shown.configure(text=fmt(var.get()))
                try:
                    apply()
                except NameError:
                    pass
            scale = tk.Scale(body, variable=var, from_=low, to=high, resolution=step, orient='horizontal', showvalue=False,
                             command=changed, bg=PAPER, length=300)
            scale.pack(fill='x')
            values[key] = var
            labels[key] = (shown, fmt)
            shown.configure(text=fmt(var.get()))
        slider('bored_after', 'Gets bored after', 30, 900, 15, minutes)
        slider('sleep_after', 'Falls asleep after', 60, 3600, 30, minutes)
        slider('sleep_for', 'Sleeps for', 0, 7200, 60, lambda v: 'until you wake her' if v < 60 else minutes(v))
        slider('stat_speed', 'Stat speed (how fast moods drift)', 0.25, 3, 0.25, lambda v: f'×{v:g}')
        night = tk.BooleanVar(value=t['night_sleepy'])
        tk.Checkbutton(body, text='Sleepier after midnight (00:00–06:00)', variable=night, command=lambda: apply(), bg=PAPER).pack(anchor='w', pady=(8, 0))
        tk.Label(body, text='She wakes up on her own after "Sleeps for" (twice as long at night), fully rested.\n'
                 'Drag it all the way left and she sleeps until you click her or talk to her.',
                 bg=PAPER, fg=MUTED, font=('Segoe UI', 9), justify='left').pack(anchor='w', pady=(2, 0))
        tk.Label(body, text='Feeling pop-ups', bg=PAPER, fg=INK, font=('Bahnschrift SemiBold', 10)).pack(anchor='w', pady=(8, 2))
        rate = tk.StringVar(value=t['feeling_rate'])
        rates = tk.Frame(body, bg=PAPER)
        rates.pack(anchor='w')
        for value, label in (('off', 'Off'), ('rare', 'Rare'), ('normal', 'Normal'), ('often', 'Often')):
            tk.Radiobutton(rates, text=label, value=value, variable=rate, command=lambda: apply(), bg=PAPER).pack(side='left', padx=(0, 8))

        def apply():
            self.settings['mood_timing'] = {'bored_after': int(values['bored_after'].get()),
                                            'sleep_after': int(max(values['sleep_after'].get(), values['bored_after'].get() + 30)),
                                            'stat_speed': float(values['stat_speed'].get()), 'night_sleepy': night.get(),
                                            'self_wake': values['sleep_for'].get() >= 60, 'sleep_for': int(values['sleep_for'].get()),
                                            'feeling_rate': rate.get()}
        buttons = tk.Frame(body, bg=PAPER)
        buttons.pack(fill='x', pady=(12, 2))
        def reset_timing():
            for key in ('bored_after', 'sleep_after', 'sleep_for', 'stat_speed'):
                values[key].set(TIMING_DEFAULTS[key])
            night.set(True); rate.set('normal')
            apply()
            for key, (shown, fmt) in labels.items():
                shown.configure(text=fmt(values[key].get()))
        def reset_stats():
            self.mood.reset_stats()
            self.notice.set('Her stats are back to normal.')
        def done():
            apply()
            try:
                self.persist()
            except Exception:
                pass
            win.destroy()
        self.button(buttons, 'Defaults', reset_timing).pack(side='left')
        self.button(buttons, 'Reset her stats', reset_stats).pack(side='left', padx=8)
        self.button(buttons, 'Done', done, True).pack(side='right')
        close.bind('<Button-1>', lambda e: done())
        win.bind('<Escape>', lambda e: done())
        def style(widget):
            for child in widget.winfo_children():
                kind = child.winfo_class()
                if kind in ('Checkbutton', 'Radiobutton'):
                    off, on = check_images(child)
                    child.configure(image=off, selectimage=on, compound='left', indicatoron=False, selectcolor=PAPER,
                                    activebackground=PAPER, relief='flat', offrelief='flat', overrelief='flat', bd=0,
                                    highlightthickness=0, padx=3, pady=3, fg=INK, font=('Segoe UI', 10), cursor='hand2')
                elif kind == 'Scale':
                    child.configure(troughcolor=INK, activebackground=RED, sliderrelief='solid', bd=2, highlightthickness=0,
                                    sliderlength=24, width=11, cursor='hand2')
                style(child)
        style(body)
        win.update_idletasks()
        x = self.art.winfo_rootx() + (self.art_panel[2] if getattr(self, 'art_panel', None) else 260) + 10
        y = self.art.winfo_rooty() + (self.art_panel[3] if getattr(self, 'art_panel', None) else 400) - win.winfo_reqheight()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        win.geometry(f'+{max(0, min(sw - win.winfo_reqwidth(), x))}+{max(0, min(sh - win.winfo_reqheight() - 40, y))}')
        fade_in(win)

    def hero_frame(self, height, elapsed):
        """Animated chibi for the main window (the user's own animations); None falls back to the still art."""
        if getattr(self,'_hero_frames_broken',False):
            return None
        try:
            from .pet import art_frames, PACK
            if not (PACK/'pet.json').is_file():
                self._hero_frames_broken=True;return None
            last=next((m.get('content','') for m in reversed(self.history) if m.get('role')=='user'),'')
            if self.busy:
                name='typing' if last.lstrip().startswith('5') else 'thinking'
            elif self.listening:
                name='reading'
            elif time.monotonic()<self.pose_until:
                name='wave'
            elif getattr(self,'mood',None) is not None:
                name=self.mood.anim()
            else:
                name='idle'
            frames=art_frames(name,max(80,int(height)//10*10))   # round the size so resizing doesn't re-render every pixel
            return frames[int(elapsed*12)%len(frames)]
        except Exception as error:
            self._hero_frames_broken=True
            print('hero animation unavailable:',error)
            return None

    def clip_chat_window(self):
        """Old overlay design cut a hole for the character window; clear any region left behind once."""
        if getattr(self, '_chat_region', None) == 'clear':
            return
        try:
            from ctypes import wintypes as W
            u = ctypes.windll.user32
            u.GetAncestor.argtypes, u.GetAncestor.restype = [W.HWND, W.UINT], W.HWND
            u.SetWindowRgn.argtypes = [W.HWND, W.HANDLE, W.BOOL]
            u.SetWindowRgn(u.GetAncestor(self.root.winfo_id(), 2), None, True)
        except Exception:
            pass
        self._chat_region = 'clear'

    def create_tray(self):
        try:
            from .tray import Tray
            self.tray = Tray(self.events)
        except Exception as error:
            self.notice.set('Tray unavailable: '+str(error))

    def hide(self):
        self.mini.hide()
        if self.tray:
            self.art_window.withdraw()
            self.root.withdraw()
        else:
            self.toggle_compact()

    def show(self):
        self.mini.hide()
        self.settings['mini_mode']=False
        self.root.deiconify()
        from .mini import keep_visible
        keep_visible(self.root)
        self.root.lift()
        self.refresh_topmost()

    def mini_menu(self, event):
        """Right-click on MINI: pick which mini to open."""
        from .theme import INK, ON_INK, RED
        menu = tk.Menu(self.root, tearoff=False, bg=INK, fg=ON_INK, activebackground=RED, activeforeground=ON_INK)
        menu.add_command(label='Mini box (mic, scan, comment)', command=lambda: self.switch_mini_style('classic'))
        menu.add_command(label='Desktop pet (walks on your taskbar)', command=lambda: self.switch_mini_style('pet'))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def switch_mini_style(self, style):
        """Swap the mini mode between the classic box and the desktop pet at once (no restart).
        The other one is kept, hidden, so switching back is instant too."""
        old=self.mini
        old_style='pet' if hasattr(old,'pet') else 'classic'
        if style==old_style:
            self.enter_mini()
            return
        kept=self.__dict__.setdefault('_mini_kept',{})
        kept[old_style]=old
        new=kept.get(style)
        if new is None:
            try:
                if style=='pet':
                    from .pet import PetMini
                    new=PetMini(self)
                else:
                    from .mini import MiniCompanion
                    new=MiniCompanion(self)
            except Exception as error:
                self.notice.set('Could not switch: '+str(error)[:160])
                return
            try:
                from .drop_files import FileDrop
                self.drop_handlers.append(FileDrop(new.window,self.drop_pictures))
            except Exception:
                pass
        try:old.hide()
        except Exception:pass
        self.mini=new
        self.settings['mini_style']=style
        self.enter_mini()

    def enter_mini(self):
        self.settings['mini_mode']=True
        self.root.withdraw()
        self.art_window.withdraw()
        self.mini.show()
        self.refresh_topmost()

    def open_activity(self):
        window = tk.Toplevel(self.root)
        window.title('Saber Companion · Activity')
        window.geometry('650x480')
        window.attributes('-topmost',self.settings['always_on_top'])
        text = tk.Text(window,bg=DEEP,fg=WHITE,wrap='word',font=('Consolas',10))
        text.pack(fill='both',expand=True)
        text.insert('1.0','\n\n'.join(json.dumps(x,ensure_ascii=False,indent=2) for x in self.actions) or 'No actions this session.')
        text.configure(state='disabled')

    def open_settings(self):
        if self.settings_window and self.settings_window.winfo_exists():
            self.settings_window.lift()
            return
        window = self.settings_window = tk.Toplevel(self.root)
        window.title('Saber Companion · Settings')
        window.geometry('940x760+220+90')
        window.minsize(760,560)
        window.configure(bg=SET_BG)
        window.attributes('-topmost',True)
        if (ROOT/'animations/saber.ico').is_file():
            try:window.iconbitmap(str(ROOT/'animations/saber.ico'))
            except tk.TclError:pass
        pages_box=settings_shell(window)
        fade_in(window)
        tabs=pages_box['inner']
        image_settings=tk.Frame(tabs,bg=SET_CARD,padx=22,pady=18)
        general,memory,apps,audio,brain = (tk.Frame(tabs,bg=SET_CARD,padx=22,pady=18) for _ in range(5))
        initiative_settings=tk.Frame(tabs,bg=SET_CARD,padx=22,pady=18)
        voice_settings=tk.Frame(tabs,bg=SET_CARD,padx=22,pady=18)
        for frame,key in ((general,'presence'),(memory,'memory'),(apps,'apps'),(audio,'microphone'),(brain,'model'),
                          (image_settings,'image'),(initiative_settings,'self'),(voice_settings,'voice')):
            pages_box['register'](key,frame)
        from .voice_tts import settings_panel as voice_panel
        try:save_voice=voice_panel(voice_settings,self)
        except Exception as error:
            save_voice=None
            tk.Label(voice_settings,text='Voice settings failed to load: '+str(error)[:200],bg=NAVY,fg=PINK,wraplength=520).pack(anchor='w')
        from .initiative import settings_panel as initiative_panel
        save_initiative=initiative_panel(initiative_settings,self)
        from .image_studio import settings_panel
        settings_panel(image_settings,self)
        from .models import model_choices,add_downloaded_model,llama_choices,RUNTIMES,DEFAULT_CUDA_DIR
        runtime_names={label:key for key,label in RUNTIMES.items()}
        current_runtime=self.settings.get('runtime') if self.settings.get('runtime') in RUNTIMES else 'llama-vulkan'
        chosen_runtime=tk.StringVar(value=RUNTIMES[current_runtime])
        tk.Label(brain,text='Runtime',bg=NAVY,fg=GOLD).pack(anchor='w',pady=(8,2))
        runtime_picker=ttk.Combobox(brain,textvariable=chosen_runtime,values=list(runtime_names),state='readonly',width=25)
        runtime_picker.pack(anchor='w')
        cuda_dir=tk.StringVar(value=self.settings.get('llama_cuda_dir') or DEFAULT_CUDA_DIR)
        cuda_row=tk.Frame(brain,bg=NAVY);cuda_row.pack(anchor='w',pady=(4,0))
        tk.Label(cuda_row,text='CUDA llama.cpp folder:',bg=NAVY,fg=BLUE).pack(side='left')
        tk.Entry(cuda_row,textvariable=cuda_dir,width=40).pack(side='left',padx=4)
        def pick_cuda():
            folder=filedialog.askdirectory(parent=window,title='Folder containing llama-server.exe (CUDA build)')
            if folder:cuda_dir.set(folder)
        self.button(cuda_row,'…',pick_cuda).pack(side='left')
        api_row=tk.Frame(brain,bg=NAVY)
        api_base=tk.StringVar(value=self.settings.get('api_base_url') or 'https://api.openai.com/v1')
        api_key=tk.StringVar(value=self.settings.get('api_key',''))
        for label,var,secret in (('API base URL:',api_base,False),('API key:',api_key,True)):
            line=tk.Frame(api_row,bg=NAVY);line.pack(anchor='w',pady=2)
            tk.Label(line,text=label,bg=NAVY,fg=BLUE,width=14,anchor='w').pack(side='left')
            tk.Entry(line,textvariable=var,width=46,show='\u2022' if secret else '').pack(side='left')
        tk.Label(api_row,text='Any OpenAI-compatible service (OpenAI, OpenRouter, Groq, your own server).\nPress LOAD MODELS to list every model your key can use. Cloud mode sends your chats\nand screenshots to that provider. Saved keys are encrypted for your Windows account.',
                 bg=NAVY,fg=BLUE,justify='left').pack(anchor='w',pady=(4,0))
        def model_keys(runtime):
            if runtime=='api':return ('api_chat_model','api_task_model')
            return ('ollama_model','task_model') if runtime=='ollama' else ('llama_chat_model','llama_task_model')
        def choices_for(runtime):
            if runtime=='api':return [m for m in dict.fromkeys((self.settings.get('api_chat_model',''),self.settings.get('api_task_model',''))) if m]
            return list(model_choices()) if runtime=='ollama' else list(llama_choices())
        def saved_pair(runtime):
            chat_key,task_key=model_keys(runtime);values=choices_for(runtime)
            chat=self.settings.get(chat_key) or (values[0] if values else '')
            return chat,self.settings.get(task_key) or chat
        chat0,task0=saved_pair(current_runtime)
        chosen_model=tk.StringVar(value=chat0)
        chosen_task=tk.StringVar(value=task0)
        tk.Label(brain,text='Chat model (normal conversation)',bg=NAVY,fg=GOLD).pack(anchor='w',pady=(8,2))
        model_picker=ttk.Combobox(brain,textvariable=chosen_model,values=choices_for(current_runtime),width=53)
        model_picker.pack(anchor='w')
        tk.Label(brain,text='Commands model (messages starting with 5) — needs vision for screen reading',bg=NAVY,fg=GOLD).pack(anchor='w',pady=(8,2))
        task_picker=ttk.Combobox(brain,textvariable=chosen_task,values=choices_for(current_runtime),width=53)
        task_picker.pack(anchor='w')
        api_status=tk.StringVar(value='')
        api_models=[]
        def load_api_models(_=None):
            # Ask the provider which models this key can use (GET <base>/models) and fill both pickers.
            base,key=api_base.get().strip().rstrip('/'),api_key.get().strip()
            if not base or not key:
                api_status.set('Enter the API base URL and key, then press LOAD MODELS.');return
            api_status.set('Loading models from your provider\u2026')
            def work():
                import json as _json,urllib.request,urllib.error
                try:
                    headers={'Authorization':'Bearer '+key,'User-Agent':'Saber'}
                    if 'anthropic.com' in base:headers.update({'x-api-key':key,'anthropic-version':'2023-06-01'})
                    # Fix bare provider addresses (a missing /v1 or Google's /v1beta/openai) by trying the usual paths.
                    fixes={'generativelanguage.googleapis.com':'/v1beta/openai','api.groq.com':'/openai/v1','openrouter.ai':'/api/v1'}
                    tries=[base]+[base+suffix for host,suffix in fixes.items() if host in base and not base.endswith(suffix)]+([base+'/v1'] if not re.search(r'/v\d',base) else [])
                    data=None
                    for candidate in tries:
                        try:
                            with urllib.request.urlopen(urllib.request.Request(candidate+'/models',headers=headers),timeout=20) as response:
                                data=_json.loads(response.read().decode('utf-8'))
                            if candidate!=base:ui_post(lambda c=candidate:api_base.set(c))
                            break
                        except urllib.error.HTTPError as error:
                            if error.code!=404 or candidate==tries[-1]:raise
                    items=data.get('data',data.get('models',[])) if isinstance(data,dict) else data
                    names=[]
                    for item in items or []:
                        name=item.get('id') or item.get('name') if isinstance(item,dict) else str(item)
                        if name:names.append(str(name).removeprefix('models/'))
                    skip=re.compile(r'embed|tts|whisper|dall-e|moderation|transcribe|davinci|babbage',re.I)
                    names=sorted({n for n in names if not skip.search(n)},key=str.casefold)
                    def done():
                        api_models[:]=names
                        if runtime_names[chosen_runtime.get()]!='api':return
                        model_picker.configure(values=names);task_picker.configure(values=names)
                        # replace leftovers from another provider (e.g. deepseek names with a Google key)
                        if names and chosen_model.get().strip() not in names:chosen_model.set(next((n for n in names if re.search(r'flash',n,re.I)),names[0]))
                        if names and chosen_task.get().strip() not in names:chosen_task.set(chosen_model.get())
                        api_status.set(f'{len(names)} models loaded. Pick a chat model and a commands model (vision-capable for screen reading).' if names else 'The provider returned no models for this key.')
                except Exception as error:
                    message=str(error)
                    if '401' in message or '403' in message:message='The provider rejected this API key ('+message+').'
                    def done():api_status.set('Could not load models: '+message[:160])
                ui_post(lambda:window.winfo_exists() and done())
            threading.Thread(target=work,daemon=True).start()
        load_row=tk.Frame(api_row,bg=NAVY);load_row.pack(anchor='w',pady=(6,0))
        self.button(load_row,'LOAD MODELS',load_api_models).pack(side='left')
        tk.Label(load_row,textvariable=api_status,bg=NAVY,fg=GOLD,justify='left',wraplength=420).pack(side='left',padx=8)
        for entry in api_row.winfo_children():
            for child in entry.winfo_children():
                if isinstance(child,tk.Entry):child.bind('<FocusOut>',lambda _e:(runtime_names[chosen_runtime.get()]=='api' and not api_models and load_api_models()))
        def runtime_changed(_=None):
            runtime=runtime_names[chosen_runtime.get()]
            values=(api_models or choices_for(runtime)) if runtime=='api' else choices_for(runtime)
            model_picker.configure(values=values);task_picker.configure(values=values)
            chat,task=saved_pair(runtime);chosen_model.set(chat);chosen_task.set(task)
            show_api(runtime)
            if runtime=='api' and not api_models and api_key.get().strip():load_api_models()
        runtime_picker.bind('<<ComboboxSelected>>',runtime_changed)
        if current_runtime=='api' and api_key.get().strip():window.after(300,load_api_models)
        def model_state():
            return (runtime_names[chosen_runtime.get()],chosen_model.get().strip(),chosen_task.get().strip(),cuda_dir.get().strip(),
                    api_base.get().strip(),api_key.get().strip())
        def saved_state():
            chat,task=saved_pair(current_runtime)
            return (current_runtime,chat,task,(self.settings.get('llama_cuda_dir') or DEFAULT_CUDA_DIR),
                    (self.settings.get('api_base_url') or 'https://api.openai.com/v1'),self.settings.get('api_key',''))
        def show_api(runtime):
            if runtime=='api':api_row.pack(anchor='w',pady=(6,0),after=cuda_row)
            else:api_row.pack_forget()
        show_api(current_runtime)
        def add_model():
            path=filedialog.askopenfilename(parent=window,title='Choose downloaded chat model',filetypes=[('GGUF model','*.gguf')])
            if not path:return
            projector=None
            if messagebox.askyesno('Vision projector','Do you have a matching vision projector to add?\nChoose No for a text-only model.',parent=window):
                projector=filedialog.askopenfilename(parent=window,title='Choose matching vision projector',filetypes=[('GGUF projector','*.gguf')])
                if not projector:return
            try:name=add_downloaded_model(path,projector)
            except (OSError,ValueError) as error:
                messagebox.showerror('Model import',str(error),parent=window);return
            runtime_changed();chosen_model.set(name)
            self.notice.set('Model added. Save settings and restart to import it.')
        self.button(brain,'Add downloaded model…',add_model).pack(anchor='w',pady=8)
        tk.Label(brain,text='Easiest: drag a .gguf model (and its mmproj vision file) onto Saber, or put it in her model folder.\nShe sets it up and switches to it. Compatible GGUF chat models only; image models use their own tab.',bg=NAVY,fg=BLUE,justify='left',wraplength=520).pack(anchor='w')
        tk.Label(brain,text='Live view shows your whole visible desktop across all monitors.\nIt refreshes every 2 seconds, scaled to 1280 pixels maximum.\nDetailed reading still uses focused window captures.\nCovered or protected content may not be visible.\n\nSaving a model or runtime change reloads the models right away.',bg=NAVY,fg=BLUE,justify='left',wraplength=530).pack(anchor='w',pady=20)
        self.button(brain,'Preview what Saber sees',self.preview_screen,True).pack(anchor='w')
        variables = {}
        variable=variables['spontaneous_comments']=tk.BooleanVar(value=self.settings.get('spontaneous_comments',True))
        tk.Checkbutton(brain,text='Occasional spontaneous screen comments',variable=variable,bg=NAVY,fg=WHITE,selectcolor=DEEP,activebackground=NAVY).pack(anchor='w',pady=8)
        tk.Label(brain,text='Comments start 20 seconds after each reply. If you do not answer,\nshe waits longer each time (up to 10 minutes) instead of spamming.\nThey briefly wait while you type, record, or run a task.\nStart with 5 for commands. Everything else is chat.',bg=NAVY,fg=BLUE,justify='left',wraplength=530).pack(anchor='w')
        tone=tk.StringVar(value=self.settings.get('persona_tone','bold'))
        tk.Label(brain,text='Character tone: clean or bold (swearing / non-graphic adult humor)',bg=NAVY,fg=GOLD,wraplength=500).pack(anchor='w',pady=(12,4))
        ttk.Combobox(brain,textvariable=tone,values=['clean','bold'],state='readonly').pack(anchor='w')
        app_language=tk.StringVar(value='\u0627\u0644\u0639\u0631\u0628\u064a\u0629 (Arabic)' if self.settings.get('app_language')=='ar' else 'English')
        tk.Label(general,text='Language / \u0627\u0644\u0644\u063a\u0629',bg=NAVY,fg=GOLD).pack(anchor='w',pady=(4,2))
        ttk.Combobox(general,textvariable=app_language,values=['English','\u0627\u0644\u0639\u0631\u0628\u064a\u0629 (Arabic)'],state='readonly',width=24).pack(anchor='w')
        tk.Label(general,text='Changes every window and Saber\u2019s replies. Restart Saber to apply.\n\u064a\u063a\u064a\u0651\u0631 \u0643\u0644 \u0627\u0644\u0646\u0648\u0627\u0641\u0630 \u0648\u0631\u062f\u0648\u062f \u0633\u064a\u0628\u0631. \u0623\u0639\u062f \u062a\u0634\u063a\u064a\u0644 \u0633\u064a\u0628\u0631 \u0644\u0644\u062a\u0637\u0628\u064a\u0642.',bg=NAVY,fg=BLUE,justify='left').pack(anchor='w',pady=(2,8))
        mini_style=tk.StringVar(value='Classic box' if self.settings.get('mini_style','pet')=='classic' else 'Desktop pet (cloud chat)')
        tk.Label(general,text='Mini mode style',bg=NAVY,fg=GOLD).pack(anchor='w',pady=(8,2))
        ttk.Combobox(general,textvariable=mini_style,values=['Desktop pet (cloud chat)','Classic box'],state='readonly',width=24).pack(anchor='w')
        tk.Label(general,text='Desktop pet: she walks on your taskbar, you can grab and throw her, and she chats in a cloud. Click her to show/hide the cloud, double-click to open the full window.',
                 bg=NAVY,fg=BLUE,justify='left',wraplength=520).pack(anchor='w',pady=(2,6))
        for key,text in [('always_on_top','Always on top'),('voice_clips','Play selected voice clip when clicked'),('reply_voice_clips','Play a random voice line with each reply'),('computer_control','Enable computer actions'),('review_actions','Ask before actions (off = automatic)'),('screen_access','Allow screen reading'),('live_screen','Live screen context (refresh every 2 seconds)'),('animated_background','Animated magical background'),('wake_word','Listen for Saber and execute spoken requests')]:
            variable = variables[key] = tk.BooleanVar(value=self.settings[key])
            checkbox = tk.Checkbutton(general,text=text,variable=variable,bg=NAVY,fg=WHITE,selectcolor=DEEP,activebackground=NAVY,activeforeground=WHITE)
            checkbox.pack(anchor='w',pady=4)
        tk.Label(general,text='Automatic mode executes supported actions without approval.\nCtrl + Alt + Esc stops work and switches wake listening off.',bg=NAVY,fg=BLUE,justify='left',font=('Segoe UI',9)).pack(anchor='w',pady=8)
        tk.Label(audio,text='Say “Saber, open Notepad” or say “Saber”, pause, then speak.\nWake commands are sent automatically. Manual microphone input is reviewed.\nListening pauses during replies and voice clips.',fg=BLUE,bg=NAVY,justify='left',wraplength=550).pack(anchor='w',pady=10)
        language=tk.StringVar(value=self.settings['speech_language'] or 'auto')
        tk.Label(audio,text='Recognition language (en, ar, or auto)',bg=NAVY,fg=WHITE).pack(anchor='w')
        ttk.Combobox(audio,textvariable=language,values=['en','ar','auto'],width=30).pack(anchor='w',pady=8)
        device=tk.StringVar(value='Windows default')
        source=tk.StringVar(value=self.settings.get('audio_source','microphone'))
        tk.Label(audio,text='Audio source',bg=NAVY,fg=GOLD).pack(anchor='w')
        ttk.Combobox(audio,textvariable=source,values=['microphone','desktop','both'],state='readonly').pack(anchor='w')
        self.button(audio,'Mute all audio input',self.mute_audio).pack(anchor='w',pady=8)
        tk.Label(audio,text='Desktop requires a Stereo Mix / loopback input listed below.\nBoth mixes your microphone (device below) with desktop audio.\nMicrophone mode never falls back to a desktop mixer.\nA physical mic can still hear speakers; headphones prevent that.',bg=NAVY,fg=BLUE,justify='left',wraplength=520).pack(anchor='w')
        devices={'Windows default':None}
        try:
            import sounddevice as sd
            for index,info in enumerate(sd.query_devices()):
                if info['max_input_channels']>0:
                    label=f'{index}: {info["name"]}'
                    devices[label]=index
                    if index==self.settings['microphone_device']:
                        device.set(label)
        except Exception as error:
            tk.Label(audio,text=str(error)[:180],fg=GOLD,bg=NAVY).pack()
        tk.Label(audio,text='Microphone input',bg=NAVY,fg=WHITE).pack(anchor='w')
        ttk.Combobox(audio,textvariable=device,values=list(devices),state='readonly',width=55).pack(anchor='w',pady=8)
        tk.Label(audio,text='Local Whisper small · CPU · voice activity filtering\nAudio stays on this computer and is not saved.',fg=BLUE,bg=NAVY,justify='left').pack(anchor='w',pady=12)
        clip = tk.StringVar(value=self.clip)
        ttk.Combobox(general,textvariable=clip,values=sorted(p.name for p in (ROOT/'voice').glob('*.mp3')),state='readonly',width=35).pack(anchor='w')
        volume = tk.DoubleVar(value=self.settings['volume'])
        tk.Scale(general,variable=volume,from_=0,to=1,resolution=.05,orient='horizontal',label='Voice clip volume',bg=NAVY,fg=WHITE,highlightthickness=0).pack(fill='x')
        def preview_clip():
            self.clip = clip.get()
            self.settings['volume'] = volume.get()
            self.play_clip()
        self.button(general,'Preview clip',preview_clip).pack(anchor='w')
        opacity = tk.DoubleVar(value=self.settings['box_opacity'])
        def opacity_changed(value):
            self.settings['box_opacity']=float(value)
            self.root.attributes('-alpha',float(value))
        tk.Scale(general,variable=opacity,from_=.3,to=1,resolution=.05,orient='horizontal',label='Chat box opacity',command=opacity_changed,bg=NAVY,fg=WHITE,highlightthickness=0).pack(fill='x')
        gpu = tk.IntVar(value=self.settings['gpu_layers'])
        if self.settings.get('runtime')=='ollama':
            tk.Label(general,text='GPU acceleration is managed automatically.',bg=NAVY,fg=BLUE).pack(anchor='w',pady=12)
        else:
            tk.Scale(general,variable=gpu,from_=0,to=99,orient='horizontal',label='GPU layers (0 = CPU; restart to apply)',bg=NAVY,fg=WHITE,highlightthickness=0).pack(fill='x',pady=12)
        self.button(general,'Retry model startup',self.retry_model).pack(anchor='w')
        tk.Label(memory,text='Facts and preferences Saber should remember:',fg=GOLD,bg=NAVY).pack(anchor='w')
        memories = tk.Text(memory,height=15,bg=DEEP,fg=WHITE,insertbackground=GOLD,wrap='word')
        memories.pack(fill='both',expand=True,pady=12)
        memories.insert('1.0',self.settings['memories'])
        self.button(memory,'Edit full character prompt',lambda: os.startfile(ROOT/'persona.txt')).pack(anchor='w')
        app_list = tk.Listbox(apps,bg=DEEP,fg=WHITE,height=10)
        app_list.pack(fill='x',pady=(0,12))
        def refresh_apps():
            app_list.delete(0,'end')
            for alias,path in self.settings['apps'].items():
                app_list.insert('end',f'{alias} → {path}')
        refresh_apps()
        alias,path = tk.StringVar(),tk.StringVar()
        for label,variable in [('App alias (example: opera)',alias),('Path to its .exe',path)]:
            tk.Label(apps,text=label,bg=NAVY,fg=WHITE).pack(anchor='w')
            tk.Entry(apps,textvariable=variable,bg=DEEP,fg=WHITE,insertbackground=GOLD).pack(fill='x',pady=5)
        self.button(apps,'Browse',lambda: path.set(filedialog.askopenfilename(filetypes=[('Application','*.exe')]))).pack(anchor='w')
        def add_app():
            executable = Path(path.get())
            if not alias.get().strip() or not executable.is_file() or executable.suffix.lower()!='.exe':
                messagebox.showerror('App alias','Choose an existing .exe and a short alias.',parent=window)
                return
            self.settings['apps'][alias.get().strip().lower()] = str(executable)
            refresh_apps()
        self.button(apps,'Save app alias',add_app,True).pack(anchor='w',pady=8)
        def save():
            try:
                if callable(save_initiative):save_initiative()
            except Exception:
                pass
            try:
                if callable(save_voice):save_voice()
            except Exception:
                pass
            if model_state()!=saved_state() and self.busy:
                self.notice.set('Finish or stop the current task before changing the model.')
                return
            self.pause_wake()
            self.settings.update({key:variable.get() for key,variable in variables.items()})
            self.screen_comments.interrupt()
            self.settings.update(memories=memories.get('1.0','end').strip(),volume=volume.get(),gpu_layers=gpu.get(),clip=clip.get())
            self.settings.update(speech_language=None if language.get()=='auto' else language.get(),microphone_device=devices.get(device.get()))
            self.settings.update(audio_source=source.get(),persona_tone=tone.get())
            new_language='ar' if app_language.get().startswith('\u0627\u0644\u0639') else 'en'
            language_changed=new_language!=self.settings.get('app_language','en')
            self.settings['app_language']=new_language
            new_style='classic' if mini_style.get()=='Classic box' else 'pet'
            if new_style!=self.settings.get('mini_style','pet'):
                self.settings['mini_style']=new_style
                language_changed=True   # same 'restart to apply' notice
            self.mute_audio()
            model_changed=model_state()!=saved_state()
            runtime,chat,task,folder,base,key=model_state()
            chat_key,task_key=model_keys(runtime)
            self.settings.update({'runtime':runtime,'llama_cuda_dir':folder,chat_key:chat,task_key:task,'api_base_url':base,'api_key':key})
            self.clip = clip.get()
            self.task_layer(self.settings['always_on_top'])
            self.persist()
            if model_changed:
                self.reload_models()
            else:
                self.notice.set('Saved. Controls apply to the next task.')
            if language_changed:
                self.notice.set('\u0623\u0639\u062f \u062a\u0634\u063a\u064a\u0644 \u0633\u064a\u0628\u0631 \u0644\u062a\u0637\u0628\u064a\u0642 \u0627\u0644\u0644\u063a\u0629 / Restart Saber to apply the language.')
            window.destroy()
        footer=pages_box['footer']
        tk.Button(footer,text='\u25B6  SAVE CONFIG',command=save,bg=NEON_YELLOW,fg=SET_BG,activebackground=NEON_PINK,activeforeground=SET_BG,
                  font=('Bahnschrift SemiBold',11),relief='flat',bd=0,padx=20,pady=7,cursor='hand2').pack(side='right',padx=(8,18),pady=10)
        tk.Button(footer,text='ABORT',command=window.destroy,bg=SET_SIDE,fg=NEON_PINK,activebackground=NEON_PINK,activeforeground=SET_BG,
                  font=(MONO,10,'bold'),relief='flat',bd=0,highlightthickness=1,highlightbackground=NEON_PINK,padx=14,pady=6,cursor='hand2').pack(side='right',pady=10)
        for frame in pages_box['pages'].values():polish_settings(frame)
        pages_box['show']('presence')

    def reload_models(self):
        """Switch runtime/models live: stop the current model server(s) and start the new ones."""
        old=self.engine
        old.close()
        self.engine = Engine(self.settings,self.events)
        self.engine.overlay_avoidance=True
        self.status.set('Switching models…')
        self.notice.set('Loading the new models — Saber will be ready in a moment.')
        self.root.after(1500,self.engine.start)  # give the old server time to free its port

    def retry_model(self):
        if self.engine.ready or (self.engine.server and self.engine.server.poll() is None):
            self.notice.set('The model is already running or loading.')
            return
        self.engine = Engine(self.settings,self.events)
        self.engine.overlay_avoidance=True
        self.status.set('Summoning Saber…')
        self.engine.start()

    def preview_screen(self):
        frame=self.engine.screen.latest()
        if not frame:
            self.notice.set('No fresh screen frame. Enable live screen reading and select an app.')
            return
        preview=tk.Toplevel(self.root)
        preview.title('Saber Companion · Screen preview')
        preview.configure(bg=NAVY)
        photo=tk.PhotoImage(data=frame[1]['image_url']['url'].split(',',1)[1])
        factor=max(1,math.ceil(photo.width()/950),math.ceil(photo.height()/650))
        photo=photo.subsample(factor,factor)
        label=tk.Label(preview,image=photo,bg=NAVY)
        label.image=photo
        label.pack(padx=10,pady=10)
        tk.Label(preview,text='Full desktop snapshot. Close and reopen to refresh.',fg=BLUE,bg=NAVY).pack(padx=10,pady=10)

    def new_chat(self):
        if self.busy or self.listening:
            self.notice.set('Stop the current task before starting a new chat.')
            return
        self.history.clear()
        self.attached_image = None
        self.render_history()
        self.persist()
        self.notice.set('Conversation cleared. Saved preferences are unchanged.')

    def open_image_studio(self):
        from .image_studio import ImageStudio
        if getattr(self,'image_studio',None) and self.image_studio.window.winfo_exists():
            if getattr(self.image_studio,'folded',None):self.image_studio.collapse()
            self.image_studio.window.lift();return
        self.image_studio=ImageStudio(self)

    def drop_pictures(self,paths):
        from .dropins import kind
        kinds=[(p,kind(p)) for p in paths]
        chat=[p for p,k in kinds if k=='chat']
        vision=[p for p,k in kinds if k=='projector']
        if chat or vision:   # a chat model and/or its vision file: make it her brain
            self.adopt_model(chat[0] if chat else None,vision[0] if vision else None)
            return
        voices=[p for p,k in kinds if k=='voice']
        if voices:
            self.adopt_voice(voices[0])
            return
        models=[p for p,k in kinds if k=='image']
        if models:   # an image model dropped on Saber: open IMAGINE and add it
            self.open_image_studio()
            self.root.after(300,lambda:self.image_studio.auto_add(models[0]))
            return
        if len(paths)!=1:
            self.notice.set('Drop one PNG or JPEG picture at a time.');return
        self.attach_picture(paths[0])

    # ---------- drop-in setup: models and voices ----------
    def use_model(self,name,vision):
        """Make a registered model her brain for chat and commands, on a runtime that can run it."""
        from .models import runtime_folder
        s=self.settings
        if s.get('runtime') in ('llama-cuda','llama-vulkan') and (runtime_folder(s)/'llama-server.exe').is_file():
            s['llama_chat_model']=s['llama_task_model']=name
        else:
            s['runtime']='ollama'
            s['ollama_model']=s['task_model']=name
        if vision:
            s['screen_access']=True
        save_json(DATA/'python-settings.json',s)

    def ollama_missing(self):
        import shutil
        if self.settings.get('runtime')!='ollama':
            return False
        return not (shutil.which('ollama') or (Path(os.environ.get('LOCALAPPDATA',''))/'Programs/Ollama/ollama.exe').is_file())

    def adopt_model(self,model=None,projector=None):
        from .dropins import adopt
        if self.busy or self.listening:
            self.notice.set('Let her finish first, then drop the model again.')
            return
        try:
            name,vision=adopt(model,projector,current=self.settings.get('llama_chat_model' if self.settings.get('runtime','').startswith('llama') else 'ollama_model'))
        except (OSError,ValueError) as error:
            self.notice.set('Model: '+str(error))
            return
        self.use_model(name,vision)
        label=Path(model).name if model else 'Vision file'
        if self.ollama_missing():
            self.notice.set(label+' added. Install Ollama (ollama.com/download), then restart Saber to use it.')
            return
        self.reload_models()
        self.notice.set(label+' added'+(' with vision' if vision else '')+'. Saber is taking it in now; the first time takes a minute or two.')

    def adopt_folder_models(self):
        from .dropins import adopt,new_models_in_folder
        try:
            found=new_models_in_folder()
            for path in found:
                name,vision=adopt(path)
            if found:   # the newest one becomes her brain
                newest=max(found,key=lambda p:p.stat().st_mtime)
                name,vision=adopt(newest)
                self.use_model(name,vision)
                self.notice.set(newest.name+' found in the model folder. Saber is taking it in now.')
        except Exception as error:
            self.notice.set('Model folder: '+str(error))

    def adopt_voice(self,path):
        """Dropped audio: her speaking voice (cloned, with permission) or a voice line she plays."""
        import shutil
        from .theme import PAPER, INK, RED, ON_RED
        source=Path(path)
        box=tk.Toplevel(self.root)
        box.title('Saber · New voice')
        box.configure(bg=PAPER)
        box.resizable(False,False)
        box.attributes('-topmost',True)
        tk.Label(box,text=source.name,bg=PAPER,fg=INK,font=('Segoe UI Semibold',11),wraplength=380).pack(padx=20,pady=(16,4))
        tk.Label(box,text='What should Saber do with this sound?',bg=PAPER,fg=INK,font=('Segoe UI',10)).pack(padx=20)
        consent=tk.BooleanVar(value=False)
        tk.Checkbutton(box,text='I have permission to use this person\'s voice',variable=consent,bg=PAPER,fg=INK,
                       activebackground=PAPER,selectcolor=PAPER).pack(padx=20,pady=(12,0),anchor='w')
        def as_voice():
            if not consent.get():
                self.notice.set('Tick the permission box to use this as her voice.')
                return
            target=DATA/'voices'/source.name
            target.parent.mkdir(parents=True,exist_ok=True)
            if source.resolve()!=target.resolve():
                shutil.copy2(source,target)
            from .voice_tts import ENV_PY
            self.settings.update(tts_voice_file=str(target),tts_engine='clone',tts_consent=True,tts_on=True)
            save_json(DATA/'python-settings.json',self.settings)
            box.destroy()
            if ENV_PY.is_file():
                self.notice.set('New voice set. She speaks with it from her next reply.')
            elif messagebox.askyesno('Voice engine','Saber needs her voice engine to speak with a cloned voice.\n'
                                     'Install it now? (one time, about 3 GB)',parent=self.root):
                os.startfile(ROOT/'setup-voice-clone.cmd')
                self.notice.set('Installing the voice engine in the window that opened. Restart Saber when it finishes.')
            else:
                self.notice.set('Voice saved. Run setup-voice-clone.cmd once to hear it.')
        def as_line():
            if source.suffix.lower()!='.mp3':
                self.notice.set('Voice lines need to be MP3 files.')
                box.destroy()
                return
            target=ROOT/'voice'/source.name
            if source.resolve()!=target.resolve():
                shutil.copy2(source,target)
            box.destroy()
            self.notice.set(source.name+' added to her voice lines.')
            self.play_clip(source.name)
        row=tk.Frame(box,bg=PAPER)
        row.pack(padx=20,pady=16)
        tk.Button(row,text='Make it her voice',command=as_voice,bg=RED,fg=ON_RED,relief='flat',padx=12,pady=4).pack(side='left',padx=4)
        tk.Button(row,text='Add as a voice line',command=as_line,bg=INK,fg=PAPER,relief='flat',padx=12,pady=4).pack(side='left',padx=4)
        tk.Button(row,text='Cancel',command=box.destroy,relief='flat',padx=12,pady=4).pack(side='left',padx=4)

    def attach_picture(self,path=None):
        if self.busy or self.listening:
            return
        if path is None:path=filedialog.askopenfilename(parent=self.mini.window if self.mini.visible else self.root,filetypes=[('Pictures','*.png *.jpg *.jpeg')])
        if not path:
            return
        try:
            file=Path(path)
            if file.stat().st_size>15*1024*1024:
                raise ValueError('Choose a picture smaller than 15 MB.')
            data=file.read_bytes()
            if data.startswith(b'\x89PNG\r\n\x1a\n'):
                mime='image/png'
            elif data.startswith(b'\xff\xd8\xff'):
                mime='image/jpeg'
            else:
                raise ValueError('Choose a PNG or JPEG picture.')
            self.attached_image='data:'+mime+';base64,'+base64.b64encode(data).decode()
            self.notice.set('Attached '+file.name+' · type a question, then Send.')
            if self.mini.visible:
                self.mini.entry.focus_set()
        except (OSError,ValueError) as error:
            self.notice.set(str(error))

    def free_memory(self):
        if self.busy or self.listening or not self.engine.ready:
            self.notice.set('Finish or stop the current task before freeing memory.')
            return
        self.screen_comments.interrupt()
        try:self.voice.shutdown(keep_bridge=True)   # also frees the voice model's VRAM
        except Exception:pass
        self.settings['wake_word']=False
        self.pause_wake()
        self.listening = True
        self.controls_update()
        self.status.set('Releasing model memory…')
        def work():
            try:
                self.engine.free_memory()
                self.events.put(('memory_freed',None))
            except Exception as error:
                self.events.put(('memory_error',str(error)))
        threading.Thread(target=work,daemon=True).start()

    def persist(self):
        try:
            self.settings['geometry'] = self.root.geometry()
            self.settings['draft'] = self.input.get('1.0','end').rstrip('\n')
            save_json(DATA/'python-settings.json',self.settings)
            save_json(DATA/'python-history.json',self.history)
            save_json(DATA/'python-status.json',dict(ready=self.engine.ready,busy=self.busy,
                      status=self.status.get(),notice=self.notice.get(),spontaneous_state=self.screen_comments.state))
        except OSError as error:
            self.notice.set('Could not save: '+str(error))

    def autosave(self):
        if not self.closed:
            self.persist()
            self.root.after(10000,self.autosave)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.screen_comments.interrupt()
        try:self.voice.shutdown()
        except Exception:pass
        self.pause_wake()
        self.cancel.set()
        self.approve(False)
        self.persist()
        ctypes.windll.winmm.mciSendStringW('close saber_voice',None,0,None)
        if self.tray:
            self.tray.stop()
        self.engine.close()
        for handler in getattr(self,'drop_handlers',[]):handler.close()
        self.root.destroy()

    def restart(self):
        """Close Saber and open her again (applies language, code and model changes)."""
        import sys, subprocess
        script = (Path(sys.argv[0]).resolve() if sys.argv and sys.argv[0].endswith('.py') else ROOT/'saber.py')
        python = Path(sys.executable)
        windowed = python.with_name('pythonw.exe')
        python = windowed if windowed.is_file() else python
        # a small helper waits until this Saber has fully exited (single-instance lock), then starts a new one
        waiter = ('import ctypes,subprocess,sys;k=ctypes.windll.kernel32;'
                  f'h=k.OpenProcess(0x00100000,False,{os.getpid()});'
                  'k.WaitForSingleObject(h,30000) if h else None;'
                  f'subprocess.Popen([r"{python}",r"{script}","--skip-startup"],cwd=r"{ROOT}",creationflags=0x00000008)')
        try:
            subprocess.Popen([str(python), '-c', waiter], cwd=str(ROOT), creationflags=0x00000008 | 0x08000000)
        except OSError as error:
            self.notice.set('Restart failed: ' + str(error)[:120]);return
        self.toast('RESTARTING', 'Saber will be back in a few seconds.', GOLD, '\u21BB')
        self.root.after(600, self.close)

    def run(self):
        self.root.mainloop()


# ---------- Settings window look (comic paper) ----------
SET_BG, SET_SIDE, SET_CARD, SET_FIELD = '#0b0b0f', '#1f1f29', '#15151c', '#1b1b24'
SET_BORDER, SET_HOVER, SET_MUTED = '#f2ede4', '#0b0b0f', '#a8a3ac'
NEON_CYAN, NEON_PINK, NEON_YELLOW = '#f2ede4', '#ff2a3c', '#f2ede4'
MONO = 'Bahnschrift'
SETTINGS_PAGES = [
    ('presence', '\uE77B', '\u25C9', 'Presence & controls', 'how saber looks, sounds and behaves on your desktop'),
    ('memory', '\uE8F1', '\u2630', 'Memory', 'things saber should always remember about you'),
    ('apps', '\uE71D', '\u25A6', 'Apps', 'apps saber can open by name'),
    ('microphone', '\uE720', '\u25CF', 'Microphone', 'voice input, language and wake word'),
    ('model', '\uE7F4', '\u25C8', 'Model & vision', 'runtime, chat model, commands model, screen reading'),
    ('image', '\uE91B', '\u25A3', 'Image generation', 'local image engine and model profiles'),
    ('self', '\uE945', '\u2726', 'Feelings', 'emblems saber pops up on her own'),
    ('voice', '\uE767', '\u266B', 'Voice', 'saber speaking out loud and voice cloning'),
]


def icon_font(root):
    from tkinter import font
    families = set(font.families(root))
    for name in ('Segoe Fluent Icons', 'Segoe MDL2 Assets'):
        if name in families:
            return name
    return None


def spaced(text):
    return ' '.join(text.upper())


def neon_corners(frame, color=NEON_CYAN, size=14, bg=SET_BG):
    """Bracket-style neon corners pinned to a frame's four corners."""
    for relx, rely, anchor, lines in ((0, 0, 'nw', ((0, 1, size, 1), (1, 0, 1, size))),
                                      (1, 0, 'ne', ((0, 1, size, 1), (size - 2, 0, size - 2, size))),
                                      (0, 1, 'sw', ((0, size - 2, size, size - 2), (1, 0, 1, size))),
                                      (1, 1, 'se', ((0, size - 2, size, size - 2), (size - 2, 0, size - 2, size)))):
        mark = tk.Canvas(frame, width=size, height=size, bg=bg, highlightthickness=0, bd=0)
        for line in lines:
            mark.create_line(*line, fill=color, width=2)
        mark.place(relx=relx, rely=rely, anchor=anchor)


def settings_shell(window):
    """Cyberpunk shell: sidebar nav, grid header, scrollable neon panel, chibi, fixed footer."""
    style = ttk.Style(window)
    try:
        style.theme_use('clam')
    except tk.TclError:
        pass
    style.configure('TCombobox', fieldbackground=SET_FIELD, background=SET_HOVER, foreground=NEON_CYAN,
                    arrowcolor=NEON_PINK, bordercolor=SET_BORDER, lightcolor=SET_BORDER, darkcolor=SET_BORDER, padding=5)
    style.map('TCombobox', fieldbackground=[('readonly', SET_FIELD)], foreground=[('readonly', NEON_CYAN)],
              selectbackground=[('readonly', SET_FIELD)], selectforeground=[('readonly', NEON_YELLOW)],
              bordercolor=[('focus', NEON_CYAN)])
    window.option_add('*TCombobox*Listbox.background', SET_FIELD)
    window.option_add('*TCombobox*Listbox.foreground', '#f2ede4')
    window.option_add('*TCombobox*Listbox.selectBackground', NEON_PINK)
    window.option_add('*TCombobox*Listbox.selectForeground', '#15151c')
    window.option_add('*TCombobox*Listbox.font', (MONO, 10))
    style.configure('Saber.Vertical.TScrollbar', background=SET_BORDER, troughcolor=SET_CARD, bordercolor=SET_CARD,
                    arrowcolor=NEON_CYAN, lightcolor=SET_BORDER, darkcolor=SET_BORDER)

    # custom neon title bar (replaces the Windows one)
    window.overrideredirect(True)
    titlebar = tk.Frame(window, bg='#f2ede4', height=34)
    titlebar.pack(side='top', fill='x')
    titlebar.pack_propagate(False)
    tk.Frame(window, bg=NEON_PINK, height=3).pack(side='top', fill='x')
    tk.Label(titlebar, text='/', bg='#f2ede4', fg=NEON_PINK, font=('Segoe UI Black', 14, 'italic')).pack(side='left', padx=(12, 6))
    caption = tk.Label(titlebar, text='SABER', bg='#f2ede4', fg='#07070a', font=('Segoe UI Black', 13, 'italic'))
    caption.pack(side='left')
    tk.Label(titlebar, text='  /  SETTINGS  /  CONTRACT 01', bg='#f2ede4', fg='#77737e', font=('Bahnschrift SemiBold', 9)).pack(side='left')
    def title_button(text, command, hover):
        button = tk.Label(titlebar, text=text, bg='#f2ede4', fg='#07070a', font=(MONO, 11, 'bold'), width=4, cursor='hand2')
        button.pack(side='right', fill='y')
        button.bind('<Button-1>', lambda e: command())
        button.bind('<Enter>', lambda e: button.configure(bg=hover, fg='#07070a'))
        button.bind('<Leave>', lambda e: button.configure(bg='#f2ede4', fg='#07070a'))
    collapsed = {'height': None}
    def collapse():
        if collapsed['height']:
            window.geometry(f"{window.winfo_width()}x{collapsed['height']}")
            collapsed['height'] = None
        else:
            collapsed['height'] = window.winfo_height()
            window.geometry(f'{window.winfo_width()}x35')
    title_button('\u2715', window.destroy, NEON_PINK)
    title_button('\u2014', collapse, '#c9c4bc')
    drag = {}
    def start_drag(event):
        drag.update(x=event.x_root - window.winfo_x(), y=event.y_root - window.winfo_y())
    def do_drag(event):
        if 'x' not in drag:
            return   # the press started outside the title bar
        window.geometry(f"+{event.x_root - drag['x']}+{event.y_root - drag['y']}")
    for widget in (titlebar, caption):
        widget.bind('<Button-1>', start_drag)
        widget.bind('<B1-Motion>', do_drag)
    window.after(150, window.focus_force)
    window.bind('<Escape>', lambda e: window.destroy())

    # footer / status bar
    footer = tk.Frame(window, bg=SET_SIDE, height=58)
    footer.pack(side='bottom', fill='x')
    tk.Frame(window, bg=NEON_CYAN, height=2).pack(side='bottom', fill='x')

    # sidebar
    side = tk.Frame(window, bg=SET_SIDE, width=236)
    side.pack(side='left', fill='y')
    side.pack_propagate(False)
    tk.Frame(window, bg=NEON_CYAN, width=2).pack(side='left', fill='y')
    brand = tk.Frame(side, bg=SET_SIDE)
    brand.pack(fill='x', padx=20, pady=(22, 6))
    tk.Label(brand, text='SABER', bg=SET_SIDE, fg=NEON_CYAN, font=('Segoe UI Black', 22, 'italic')).pack(anchor='w')
    tk.Label(brand, text='/ ROYAL COMPANION', bg=SET_SIDE, fg=NEON_PINK, font=('Bahnschrift SemiBold', 9)).pack(anchor='w')
    stripe = tk.Canvas(side, height=10, bg=SET_SIDE, highlightthickness=0)
    stripe.pack(fill='x', padx=20, pady=(8, 14))
    stripe.bind('<Configure>', lambda e: (stripe.delete('all'), stripe.create_line(0, 5, e.width * .55, 5, fill=NEON_CYAN, width=3),
                                          [stripe.create_line(e.width * .6 + i * 9, 9, e.width * .6 + i * 9 + 6, 1, fill=NEON_PINK, width=3) for i in range(3)]))

    main = tk.Frame(window, bg=SET_BG)
    main.pack(side='left', fill='both', expand=True)

    # header with a faint grid
    header = tk.Canvas(main, bg=SET_BG, height=92, highlightthickness=0)
    header.pack(fill='x')
    glyph_font = icon_font(window)

    def draw_header(event=None):
        header.delete('grid')
        width = header.winfo_width()
        from .theme import halftone
        halftone(header, width * 0.45, 0, width, 92, 7, 2.2, '#2a2a36', 'ne', tags='grid', bg=SET_BG)
        header.create_line(28, 84, 300, 84, fill=NEON_CYAN, width=3, tags='grid')
        header.create_line(306, 84, 330, 84, fill=NEON_PINK, width=3, tags='grid')
        header.tag_lower('grid')
    header.bind('<Configure>', draw_header)
    title_icon = header.create_text(30, 40, anchor='w', fill=NEON_PINK,
                                    font=(glyph_font, 20) if glyph_font else ('Segoe UI Symbol', 18))
    title = header.create_text(66, 38, anchor='w', fill=NEON_CYAN, font=('Segoe UI Black', 19, 'italic'))
    subtitle = header.create_text(66, 64, anchor='w', fill=SET_MUTED, font=(MONO, 9))

    # neon panel
    card_wrap = tk.Frame(main, bg=SET_BG)
    card_wrap.pack(fill='both', expand=True, padx=26, pady=(10, 20))
    shadow = tk.Frame(card_wrap, bg=NEON_PINK)
    shadow.pack(fill='both', expand=True, padx=(4, 0), pady=(4, 0))
    card = tk.Frame(shadow, bg=SET_CARD, highlightthickness=2, highlightbackground=SET_BORDER)
    card.pack(fill='both', expand=True, padx=(0, 6), pady=(0, 6))
    canvas = tk.Canvas(card, bg=SET_CARD, highlightthickness=0, bd=0)
    bar = ttk.Scrollbar(card, orient='vertical', command=canvas.yview, style='Saber.Vertical.TScrollbar')
    canvas.configure(yscrollcommand=bar.set)
    bar.pack(side='right', fill='y')
    canvas.pack(side='left', fill='both', expand=True)
    inner = tk.Frame(canvas, bg=SET_CARD)
    item = canvas.create_window((0, 0), window=inner, anchor='nw')
    inner.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>', lambda e: canvas.itemconfigure(item, width=e.width))

    def wheel(event):
        if canvas.winfo_exists() and inner.winfo_height() > canvas.winfo_height():
            canvas.yview_scroll(int(-event.delta / 120), 'units')
    canvas.bind('<Enter>', lambda e: window.bind_all('<MouseWheel>', wheel))
    canvas.bind('<Leave>', lambda e: window.unbind_all('<MouseWheel>'))
    window.bind('<Destroy>', lambda e: window.unbind_all('<MouseWheel>') if e.widget is window else None)

    # animated chibi in the top-right corner (the app's own saber-mini.png artwork)
    try:
        ChibiStage(main, window)
    except Exception:
        pass  # decoration must never break the settings window

    pages, buttons, state = {}, {}, {'current': None}
    info = {key: (glyph, fallback, label, desc) for key, glyph, fallback, label, desc in SETTINGS_PAGES}

    def paint(key, active, hover=False):
        row, mark, labels = buttons[key]
        color = SET_CARD if active else (SET_HOVER if hover else SET_SIDE)
        for widget in (row, *labels):
            widget.configure(bg=color)
        mark.configure(bg=NEON_PINK if active else (NEON_CYAN if hover else color), width=5)
        labels[0].configure(fg=NEON_PINK if active else (NEON_CYAN if hover else SET_MUTED))
        labels[1].configure(fg=NEON_PINK if active else NEON_CYAN, font=('Bahnschrift SemiBold', 10) if active else ('Bahnschrift', 10))

    def show(key):
        if state['current']:
            pages[state['current']].pack_forget()
            paint(state['current'], False)
        state['current'] = key
        pages[key].pack(fill='both', expand=True)
        glyph, fallback, label, desc = info[key]
        header.itemconfigure(title_icon, text=glyph if glyph_font else fallback)
        header.itemconfigure(title, text=label.upper())
        header.itemconfigure(subtitle, text='> ' + desc)
        paint(key, True)
        canvas.yview_moveto(0)
        sweep_line(0)
        status.configure(text=f'/ {key.upper()}  \u00B7  READY')

    def sweep_line(i):
        try:
            header.delete('sweep')
            end = 28 + 272 * min(1.0, i / 10)
            header.create_line(28, 84, end, 84, fill=NEON_PINK, width=3, tags='sweep')
            if i < 10:
                header.after(22, lambda: sweep_line(i + 1))
            else:
                header.after(120, lambda: header.delete('sweep'))
        except tk.TclError:
            pass

    for number, (key, glyph, fallback, label, desc) in enumerate(SETTINGS_PAGES, 1):
        row = tk.Frame(side, bg=SET_SIDE, cursor='hand2')
        row.pack(fill='x', padx=10, pady=1)
        mark = tk.Frame(row, bg=SET_SIDE, width=3)
        mark.pack(side='left', fill='y')
        icon = tk.Label(row, text=glyph if glyph_font else fallback, bg=SET_SIDE, fg=SET_MUTED, width=3,
                        font=(glyph_font, 13) if glyph_font else ('Segoe UI Symbol', 12))
        icon.pack(side='left', padx=(10, 4), pady=9)
        text = tk.Label(row, text=f'{number:02d}  {label}', bg=SET_SIDE, fg='#f2ede4', font=(MONO, 10), anchor='w')
        text.pack(side='left', fill='x', expand=True)
        buttons[key] = (row, mark, (icon, text))
        for widget in (row, icon, text):
            widget.bind('<Button-1>', lambda e, k=key: show(k))
            widget.bind('<Enter>', lambda e, k=key: state['current'] != k and paint(k, False, True))
            widget.bind('<Leave>', lambda e, k=key: state['current'] != k and paint(k, False))

    tk.Label(side, text='[ CTRL+ALT+ESC ] KILL TASK', bg=SET_SIDE, fg=NEON_PINK,
             font=(MONO, 8)).pack(side='bottom', anchor='w', padx=20, pady=16)
    status = tk.Label(footer, text='', bg=SET_SIDE, fg=NEON_CYAN, font=(MONO, 9))
    status.pack(side='left', padx=18)
    grip = tk.Label(footer, text='\u25E2', bg=SET_SIDE, fg=NEON_PINK, font=('Segoe UI Symbol', 10), cursor='size_nw_se')
    grip.place(relx=1, rely=1, anchor='se')
    def resize(event):
        width = max(760, event.x_root - window.winfo_x())
        height = max(560, event.y_root - window.winfo_y())
        window.geometry(f'{width}x{height}')
    grip.bind('<B1-Motion>', resize)

    def register(key, frame):
        pages[key] = frame

    return {'inner': inner, 'footer': footer, 'register': register, 'show': show, 'pages': pages}


_CHECK_IMAGES = {}


def check_images(widget, size=20):
    """Big inked check boxes: white square when off, red square with a white tick when on."""
    import math
    key = str(widget.winfo_toplevel())
    if key in _CHECK_IMAGES:
        return _CHECK_IMAGES[key]
    def box(on):
        px = []
        for y in range(size):
            for x in range(size):
                if x < 2 or y < 2 or x >= size - 2 or y >= size - 2:
                    c = (0x16, 0x14, 0x12)
                elif on:
                    c = (0xd3, 0x33, 0x2b)
                    # tick: two thick strokes (5,10)->(8,14)->(15,6)
                    d = min(_seg(x + .5, y + .5, 5, 10, 8.5, 13.5), _seg(x + .5, y + .5, 8.5, 13.5, 15, 6))
                    a = max(0.0, min(1.0, 2.0 - d))
                    c = tuple(int(v + (255 - v) * a) for v in c)
                else:
                    c = (0xff, 0xfd, 0xf8)
                px.append(bytes(c))
        return tk.PhotoImage(master=widget, data=b'P6\n%d %d\n255\n' % (size, size) + b''.join(px), format='PPM')
    _CHECK_IMAGES[key] = (box(False), box(True))
    return _CHECK_IMAGES[key]


def _seg(px, py, ax, ay, bx, by):
    import math
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def polish_settings(widget):
    """Restyle the existing settings widgets in the neon theme."""
    old_backgrounds = {NAVY, DEEP, '#0b0b0f', '#0b0b0f', '#0b0b0f', SET_CARD}
    for child in widget.winfo_children():
        kind = child.winfo_class()
        try:
            if kind in ('Frame', 'Label', 'Checkbutton', 'Radiobutton', 'Scale') and str(child.cget('bg')) in old_backgrounds:
                child.configure(bg=SET_CARD)
            if kind == 'Label':
                fg = str(child.cget('fg')).lower()
                if fg in (GOLD, '#ff2a3c'):
                    child.configure(font=('Bahnschrift SemiBold', 11), fg=NEON_CYAN)
                    if child.winfo_manager() == 'pack' and child.pack_info().get('pady') in (0, '0'):
                        child.pack_configure(pady=(14, 4))
                elif fg in (BLUE, '#8b8792'):
                    child.configure(font=('Segoe UI', 10), fg=SET_MUTED)
                else:
                    child.configure(font=('Segoe UI', 10))
            elif kind in ('Checkbutton', 'Radiobutton'):
                off, on = check_images(child)
                child.configure(font=('Segoe UI', 11), fg='#f2ede4', image=off, selectimage=on, compound='left',
                                indicatoron=False, selectcolor=SET_CARD, bg=SET_CARD, activebackground=SET_CARD,
                                activeforeground=NEON_PINK, relief='flat', offrelief='flat', overrelief='flat',
                                highlightthickness=0, bd=0, padx=4, pady=4, cursor='hand2')
            elif kind == 'Scale':
                child.configure(troughcolor='#f2ede4', fg='#f2ede4', font=('Bahnschrift SemiBold', 10),
                                bg=SET_CARD, activebackground=NEON_PINK, sliderrelief='solid', bd=2,
                                highlightthickness=0, sliderlength=26, width=12, cursor='hand2')
            elif kind in ('Entry', 'Text', 'Listbox'):
                child.configure(bg=SET_FIELD, fg='#f2ede4', relief='flat', bd=0, highlightthickness=1,
                                highlightbackground=SET_BORDER, highlightcolor=NEON_CYAN, font=(MONO, 10))
                if kind != 'Listbox':
                    child.configure(insertbackground=NEON_PINK)
                else:
                    child.configure(selectbackground=NEON_PINK, selectforeground=SET_BG)
            elif kind == 'Button':
                accent = str(child.cget('fg')).lower() in (GOLD, '#ff2a3c')
                child.configure(bg=SET_FIELD, fg=NEON_YELLOW if accent else NEON_CYAN,
                                activebackground=NEON_PINK, activeforeground=SET_BG, relief='flat', bd=0,
                                highlightthickness=1, highlightbackground=NEON_PINK if accent else SET_BORDER,
                                font=(MONO, 9, 'bold'), padx=12, pady=5, cursor='hand2')
        except tk.TclError:
            pass
        polish_settings(child)


class ChibiStage:
    """Floats the app's chibi artwork in the settings corner: breathing bob, sway,
    hover lift with glow, click hop, neon sparkles and a hologram scan line."""
    WIDTH, HEIGHT, SIZE = 170, 160, 128

    def __init__(self, parent, window):
        self.window = window
        self.image = self._load()
        if self.image is None:
            return
        self.canvas = tk.Canvas(parent, width=self.WIDTH, height=self.HEIGHT, bg=SET_BG, highlightthickness=0, bd=0, cursor='hand2')
        self.canvas.place(relx=1, x=-14, y=0, anchor='ne')
        tk.Misc.lift(self.canvas)  # Canvas.lift() raises canvas items, not the widget
        c = self.canvas
        from .theme import halftone
        halftone(c, 0, 0, self.WIDTH, self.HEIGHT, 7, 2.0, '#2a2a36', 'ne', tags='dots', bg=SET_BG)
        cx = self.WIDTH // 2
        self.base_y = self.HEIGHT - 16
        self.ring = c.create_oval(cx - 46, self.base_y - 7, cx + 46, self.base_y + 7, outline=NEON_CYAN, width=2)
        self.ring2 = c.create_oval(cx - 32, self.base_y - 4, cx + 32, self.base_y + 4, outline=NEON_PINK, width=1)
        self.glow = c.create_oval(cx - 40, self.base_y - 5, cx + 40, self.base_y + 5, fill='#1f1f29', outline='')
        c.tag_lower(self.glow, self.ring)
        self.sprite = c.create_image(cx, self.base_y, image=self.image, anchor='s')
        self.scan = c.create_line(cx - 60, 0, cx + 60, 0, fill=SET_BG, width=1, state='hidden')
        self.sparks = []
        self.t, self.hover, self.hop = 0.0, False, 0.0
        c.bind('<Enter>', lambda e: setattr(self, 'hover', True))
        c.bind('<Leave>', lambda e: setattr(self, 'hover', False))
        c.bind('<Button-1>', self._clicked)
        self._tick()

    def _load(self):
        source = ROOT / 'animations/saber-mini.png'
        cached = DATA / 'render-cache/settings-chibi/pose-0.png'
        try:
            if source.is_file() and (not cached.is_file() or cached.stat().st_mtime < source.stat().st_mtime):
                from .artwork import render_sprites
                render_sprites(source, (self.SIZE, self.SIZE), cached.parent, grid=1)
        except Exception:
            pass
        for path in (cached, source):
            if path.is_file():
                try:
                    image = tk.PhotoImage(file=str(path))
                    factor = max(1, round(max(image.width(), image.height()) / self.SIZE))
                    return image.subsample(factor, factor) if factor > 1 else image
                except tk.TclError:
                    continue
        return None

    def _clicked(self, _event):
        self.hop = 1.0
        for _ in range(10):
            self._spark(burst=True)

    def _spark(self, burst=False):
        import random
        cx = self.WIDTH // 2
        x = cx + random.uniform(-55, 55)
        y = self.base_y - random.uniform(10, 110) if not burst else self.base_y - random.uniform(40, 90)
        color = random.choice((NEON_PINK, NEON_PINK, NEON_CYAN))
        size = random.choice((1, 1, 2))
        item = self.canvas.create_rectangle(x, y, x + size, y + size, fill=color, outline='')
        speed = random.uniform(0.4, 1.0) * (2.2 if burst else 1)
        drift = random.uniform(-0.6, 0.6) * (2 if burst else 1)
        self.sparks.append([item, 28 if not burst else 20, speed, drift])

    def _tick(self):
        try:
            self._step()
        except tk.TclError:
            return
        self.window.after(40, self._tick)

    def _step(self):
        import math, random
        if not self.canvas.winfo_exists():
            raise tk.TclError('closed')
        c = self.canvas
        self.t += 0.05
        cx = self.WIDTH // 2
        lift = 6 if self.hover else 0
        hop = math.sin(self.hop * math.pi) * 22 if self.hop > 0 else 0
        self.hop = max(0.0, self.hop - 0.06)
        bob = math.sin(self.t * 1.6) * 3.2          # breathing float
        sway = math.sin(self.t * 0.7) * 2.0          # gentle side sway
        c.coords(self.sprite, cx + sway, self.base_y - 4 - bob - lift - hop)
        pulse = (math.sin(self.t * 2.4) + 1) / 2
        spread = 46 + pulse * 4 + (6 if self.hover else 0)
        c.coords(self.ring, cx - spread, self.base_y - 7, cx + spread, self.base_y + 7)
        c.coords(self.glow, cx - spread + 6, self.base_y - 5, cx + spread - 6, self.base_y + 5)
        c.itemconfigure(self.glow, fill='#262631' if self.hover else '#1f1f29')
        c.itemconfigure(self.ring2, outline=NEON_PINK)
        scan_y = (self.t * 40) % (self.HEIGHT + 40) - 20   # hologram scan line
        c.coords(self.scan, cx - 60, scan_y, cx + 60, scan_y)
        pass  # no hologram scan line in the paper theme
        if random.random() < (0.35 if self.hover else 0.12):
            self._spark()
        for spark in self.sparks[:]:
            item, life, speed, drift = spark
            c.move(item, drift, -speed)
            spark[1] -= 1
            if spark[1] <= 0:
                c.delete(item)
                self.sparks.remove(spark)
        if random.random() < 0.004:                   # rare glitch flicker
            c.move(self.sprite, random.choice((-3, 3)), 0)


_CHAT_FONTS = None


def chat_fonts(root):
    """Comic lettering: Saber in a heavier sans, you in the regular cut. First installed font wins."""
    global _CHAT_FONTS
    if _CHAT_FONTS is None:
        from tkinter import font
        families = set(font.families(root))
        pick = lambda names, fallback: next((n for n in names if n in families), fallback)
        saber = pick(('Segoe UI Semibold', 'Segoe UI'), 'Segoe UI')
        user = pick(('Segoe UI', 'Arial'), 'Segoe UI')
        _CHAT_FONTS = ((saber, 12), (user, 11))
    return _CHAT_FONTS


def fade_in(window, duration=0.22, steps=11):
    """Fade a window in from transparent (Windows supports per-window alpha)."""
    try:
        window.attributes('-alpha', 0.0)
    except tk.TclError:
        return
    def step(i=1):
        try:
            window.attributes('-alpha', min(1.0, i / steps))
            if i < steps:
                window.after(int(duration * 1000 / steps), lambda: step(i + 1))
        except tk.TclError:
            pass
    window.after(15, step)


def flash_border(widget, color, start='#ff2a3c', steps=8, delay=35, width=2):
    """Comic pop: border starts red and settles into ink."""
    def mix(f):
        a = [int(start[i:i + 2], 16) for i in (1, 3, 5)]
        b = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
        return '#%02x%02x%02x' % tuple(int(x + (y - x) * f) for x, y in zip(a, b))
    def step(i=0):
        try:
            widget.configure(highlightbackground=mix(i / steps), highlightthickness=3 if i < steps else width)
            if i < steps:
                widget.after(delay, lambda: step(i + 1))
        except tk.TclError:
            pass
    step()


def brief(text, sentences=2):
    """Keep chat replies short: first paragraph, at most `sentences` sentences."""
    text=(text or '').strip()
    first=re.split(r'\n\s*\n',text,maxsplit=1)[0].strip()
    parts=re.split(r'(?<=[.!?\u061F])\s+',first)
    short=' '.join(parts[:sentences]).strip()
    return short or text


def take_keyboard(widget):
    """Windows won't hand keyboard focus to a borderless window when another app (e.g. Chrome)
    is in front. Attach to the foreground thread briefly so our window may take focus."""
    try:
        import ctypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        user32.GetAncestor.restype = ctypes.c_void_p
        user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        user32.BringWindowToTop.argtypes = [ctypes.c_void_p]
        hwnd = user32.GetAncestor(widget.winfo_id(), 2)
        front = user32.GetForegroundWindow()
        if front and front != hwnd:
            theirs = user32.GetWindowThreadProcessId(front, None)
            mine = kernel32.GetCurrentThreadId()
            user32.AttachThreadInput(theirs, mine, True)
            try:
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
            finally:
                user32.AttachThreadInput(theirs, mine, False)
    except Exception:
        pass
    try:
        widget.focus_force()
    except tk.TclError:
        pass
