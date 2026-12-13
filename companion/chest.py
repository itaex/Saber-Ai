"""Chest mode: Saber keeps count of the chests you open in Fortnite.

Holding your interact key (E) for the set time (default 1.5 s) = one chest, once per hold. Nothing touches the
game; she only checks whether the key is held.

While chest mode is on she shrinks to her desktop mini, stays put and stays quiet, and a small counter sits
next to her head:
    TOTAL CHESTS  2,510
    THIS GAME         3
    GAME #           12
    [NEW GAME]      <- game # +1, this game back to 0   (right-click the card = setup window)

Hotkeys (anywhere): Ctrl+Alt+C = on/off, Ctrl+Alt+Plus / Ctrl+Alt+Minus = fix the count.
Chat: "chest mode", "stop chest mode", "chests 2508".
Settings: chest_count, chest_game, chest_game_no, chest_mode, chest_hold, chest_key.
"""
import ctypes
import os
import re
import time
import tkinter as tk

from .theme import PAPER, PAPER_HI, PAPER_LO, INK, MUTED, RED, RED_DEEP, ON_INK, ON_RED, LABEL, SMALL, parallelogram, slashes, tk_button


# ---------------------------------------------------------------- the counter next to her head
class CounterBox:
    """A little comic card by her head: TOTAL CHESTS / THIS GAME / GAME # and a NEW GAME button.
    Left-click NEW GAME = next game (this-game count back to 0). Right-click the card = setup window."""
    KEY = '#fe00fd'
    W, H = 186, 122

    def __init__(self, chest):
        self.chest = chest
        root = chest.app.root
        win = self.win = tk.Toplevel(root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        win.attributes('-transparentcolor', self.KEY)
        win.configure(bg=self.KEY)
        c = self.canvas = tk.Canvas(win, width=self.W, height=self.H, bg=self.KEY, highlightthickness=0)
        c.pack()
        w, h = self.W - 7, self.H - 7
        c.create_rectangle(7, 7, self.W, self.H, fill=RED, outline='')                 # comic offset shadow
        c.create_rectangle(1, 1, w, h, fill=PAPER_HI, outline=INK, width=2)
        for x in range(w - 46, w - 4, 7):                                                # halftone corner
            for y in range(6, 24, 7):
                r = 1 + (x - (w - 46)) / 22
                c.create_oval(x - r, y - r, x + r, y + r, fill=PAPER_LO, outline='')
        self.values = {}
        rows = (('total', 'TOTAL CHESTS', INK, ON_INK, RED, 15), ('game', 'THIS GAME', RED, ON_RED, INK, 15),
                ('number', 'GAME #', INK, ON_INK, INK, 12))
        y = 8
        for key, label, tag_bg, tag_fg, num_fg, size in rows:
            parallelogram(c, 7, y + 4, 88 if key == 'total' else 70, 15, tag_bg, 5)
            c.create_text(12, y + 11.5, text=label, anchor='w', fill=tag_fg, font=('Bahnschrift SemiBold', 8))
            self.values[key] = c.create_text(w - 8, y + 12, text='0', anchor='e', fill=num_fg,
                                             font=('Segoe UI Black', size, 'italic'))
            y += 26
            if key != 'number':
                c.create_line(7, y + 1, w - 7, y + 1, fill=INK, width=1, dash=(2, 3))
        by = h - 26
        self.button = c.create_rectangle(7, by, w - 7, h - 6, fill=RED, outline=INK, width=2, tags='new')
        c.create_text((w) / 2, by + 10, text='NEW GAME  \u25B6', fill=ON_RED, font=('Bahnschrift SemiBold', 9), tags='new')
        c.tag_bind('new', '<Button-1>', lambda e: chest.new_game())
        c.tag_bind('new', '<Enter>', lambda e: (c.itemconfigure(self.button, fill=RED_DEEP), c.configure(cursor='hand2')))
        c.tag_bind('new', '<Leave>', lambda e: (c.itemconfigure(self.button, fill=RED), c.configure(cursor='')))
        c.bind('<Button-3>', lambda e: chest.open_window())
        self.spot = None
        win.after(30, self._no_activate)

    def _no_activate(self):
        """Clicking NEW GAME never pulls focus away from your game."""
        try:
            u = ctypes.windll.user32
            hwnd = u.GetParent(self.win.winfo_id()) or self.win.winfo_id()
            u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x08000000 | 0x80)   # no-activate, tool window
        except Exception:
            pass

    def refresh(self):
        s = self.chest.app.settings
        c = self.canvas
        c.itemconfigure(self.values['total'], text=f"{int(s.get('chest_count', 0)):,}")
        c.itemconfigure(self.values['game'], text=f"{int(s.get('chest_game', 0)):,}")
        c.itemconfigure(self.values['number'], text=f"{int(s.get('chest_game_no', 1)):,}")

    def show(self):
        self.refresh()
        self.spot = None
        self.place()
        self.win.deiconify()
        self.win.lift()

    def hide(self):
        self.win.withdraw()

    def place(self):
        win = self.win
        w, h = self.W, self.H
        mini = getattr(self.chest.app, 'mini', None)
        pet = getattr(mini, 'pet', None)
        if pet is not None and getattr(mini, 'visible', False):
            pw, ph = pet.sprites.w, pet.sprites.h
            x, y = int(pet.x + pw * 0.80), int(pet.y + ph * 0.04)
            if x + w > win.winfo_screenwidth() - 4:          # no room on her right: sit on her left
                x = int(pet.x + pw * 0.20 - w)
        else:
            x, y = win.winfo_screenwidth() - w - 40, 70
        x = max(4, min(win.winfo_screenwidth() - w - 4, x))
        y = max(4, y)
        if (x, y) != self.spot:
            self.spot = (x, y)
            win.geometry(f'+{x}+{y}')


# ---------------------------------------------------------------- chest mode
class Chest:
    def __init__(self, app):
        self.app = app
        s = app.settings
        s.setdefault('chest_count', 0)
        s.setdefault('chest_game', 0)
        s.setdefault('chest_game_no', 1)
        self.on = False
        self.box = None
        self.window = None
        self.keys = {}
        self.hold_since = None
        self.hold_done = False
        self.restore_at = time.monotonic() + 4 if s.get('chest_mode') else None

    def arabic(self):
        return self.app.settings.get('app_language') == 'ar'

    def hold_key(self):
        key = str(self.app.settings.get('chest_key', 'E') or 'E')[:1].upper()
        return key if key.isalnum() else 'E'

    def hold_time(self):
        return float(self.app.settings.get('chest_hold', 1.5))

    # ---------- every UI tick (50 ms, from the planner) ----------
    def check(self):
        now = time.monotonic()
        if self.restore_at and now >= self.restore_at:
            self.restore_at = None
            self.start()
        self.hotkeys()
        if self.on or self.window_alive():
            self.check_hold(now)
        if self.on and self.box is not None:
            self.box.place()

    def hotkeys(self):
        try:
            state = ctypes.windll.user32.GetAsyncKeyState
            mods = state(0x11) & 0x8000 and state(0x12) & 0x8000
            pressed = {
                'toggle': bool(mods and state(0x43) & 0x8000),                                  # Ctrl+Alt+C
                'plus': bool(mods and (state(0xBB) & 0x8000 or state(0x6B) & 0x8000)),          # Ctrl+Alt+= / numpad +
                'minus': bool(mods and (state(0xBD) & 0x8000 or state(0x6D) & 0x8000)),         # Ctrl+Alt+- / numpad -
            }
        except Exception:
            return
        for key, down in pressed.items():
            if down and not self.keys.get(key):
                if key == 'toggle':
                    self.stop() if self.on else self.start()
                elif self.on or self.window_alive():
                    self.add(1 if key == 'plus' else -1)
            self.keys[key] = down

    def our_window_focused(self):
        try:
            u = ctypes.windll.user32
            pid = ctypes.c_ulong()
            u.GetWindowThreadProcessId(u.GetForegroundWindow(), ctypes.byref(pid))
            return pid.value == os.getpid()
        except Exception:
            return False

    def check_hold(self, now):
        """Holding the key for the set time = one chest. Let go and hold again for the next one."""
        try:
            down = bool(ctypes.windll.user32.GetAsyncKeyState(ord(self.hold_key())) & 0x8000)
        except Exception:
            return
        if not down:
            self.hold_since, self.hold_done = None, False
            return
        if self.hold_since is None:
            self.hold_since = now
            self.hold_done = self.our_window_focused()        # typing in Saber never counts
            return
        if not self.hold_done and now - self.hold_since >= self.hold_time():
            self.hold_done = True
            if self.on:
                self.add(1)
            elif self.window_alive():
                self.status(f'Held {self.hold_key()} for {self.hold_time():.1f}s: that would count (chest mode is off).')

    # ---------- counting ----------
    def add(self, delta):
        s = self.app.settings
        s['chest_count'] = max(0, int(s.get('chest_count', 0)) + delta)
        s['chest_game'] = max(0, int(s.get('chest_game', 0)) + delta)
        if delta > 0:                               # carve the tally next to her
            try:
                from .fx import play as play_fx, anchor
                total, game = s['chest_count'], s['chest_game']
                x, y = anchor(self.app)
                play_fx(self.app, 'tally', x, y - 150, count=total if total % 100 == 0 else game)
            except Exception:
                pass
        mood = getattr(self.app, 'mood', None)
        if delta > 0 and mood is not None:          # playing together counts as company
            try:
                mood.change(happy=1.5, bored=-2)
            except Exception:
                pass
        self.refresh()

    def new_game(self):
        s = self.app.settings
        s['chest_game'] = 0
        s['chest_game_no'] = int(s.get('chest_game_no', 1)) + 1
        self.refresh()

    def refresh(self):
        if self.box is not None:
            self.box.refresh()
        self.refresh_window()

    # ---------- on / off ----------
    def start(self):
        self.on = True
        app = self.app
        app.settings['chest_mode'] = True
        try:
            mini = app.mini
            if not getattr(mini, 'visible', False):
                app.enter_mini()
            if hasattr(mini, 'cloud'):
                mini.cloud.hide()
            pet = getattr(mini, 'pet', None)
            if pet is not None:
                pet.walk_to = None                       # stand still so the counter stays put
        except Exception as error:
            print('chest mode mini failed:', error)
        try:
            app.screen_comments.interrupt()
        except Exception:
            pass
        if self.box is None:
            self.box = CounterBox(self)
        self.box.show()
        self.refresh_window()

    def stop(self):
        self.on = False
        self.app.settings['chest_mode'] = False
        if self.box is not None:
            self.box.hide()
        mini = getattr(self.app, 'mini', None)
        try:
            if getattr(mini, 'visible', False) and getattr(mini, 'cloud_wanted', False):
                mini.cloud.show()
        except Exception:
            pass
        self.refresh_window()

    # ---------- chat ----------
    def handle_chat(self, text):
        t = text.strip().casefold()
        m = re.fullmatch(r'(?:(start|stop|end|turn on|turn off|enable|disable)\s+)?chests?\s*mode(?:\s+(on|off))?[.!]*', t)
        a = re.fullmatch(r'(?:(شغل|شغّل|طفي|طفّي|وقف|وقّف)\s*)?وضع\s*الصناديق', t)
        if m or a:
            off = (m and (m.group(1) in ('stop', 'end', 'turn off', 'disable') or m.group(2) == 'off')) or \
                  (a and a.group(1) and a.group(1)[0] in 'طو')
            self.stop() if off else self.start()
            if off:
                return 'Chest mode off.' if not self.arabic() else 'طفّيت وضع الصناديق.'
            return 'Chest mode on.' if not self.arabic() else 'شغّلت وضع الصناديق.'
        m = re.fullmatch(r'(?:set\s+)?chests?(?:\s+count)?\s*(?:to|at|=|:)?\s*([\d,]{1,9})', t) or \
            re.fullmatch(r'(?:الصناديق|صناديق)\s*([\d,]{1,9})', t)
        if m:
            n = int(m.group(1).replace(',', ''))
            self.app.settings['chest_count'] = n
            self.refresh()
            return f'Got it. Total set to {n:,}.' if not self.arabic() else f'تمام. المجموع صار {n}.'
        return None

    # ---------- the simple setup window ----------
    def window_alive(self):
        try:
            return self.window is not None and self.window.winfo_exists()
        except tk.TclError:
            return False

    def status(self, text):
        if self.window_alive():
            self.w_status.configure(text=text)

    def open_window(self):
        if self.window_alive():
            self.window.deiconify()
            self.window.lift()
            return
        s = self.app.settings
        win = self.window = tk.Toplevel(self.app.root)
        win.title('Saber · Chest counter')
        win.configure(bg=INK)
        win.resizable(False, False)
        win.attributes('-topmost', True)
        W = 400
        head = tk.Canvas(win, width=W, height=50, bg=INK, highlightthickness=0)
        head.pack(fill='x')
        parallelogram(head, 14, 12, 82, 26, RED, 9)
        head.create_text(59, 25, text='CHEST', fill=ON_RED, font=('Segoe UI Black', 12, 'italic'))
        head.create_text(112, 25, text='COUNTER', anchor='w', fill=ON_INK, font=('Bahnschrift SemiBold', 16))
        slashes(head, W - 80, 34, count=3, gap=10, length=24, color=RED, angle=-35)
        body = tk.Frame(win, bg=PAPER, padx=18, pady=14)
        body.pack(fill='both', padx=3, pady=(0, 3))

        def number_row(label):
            row = tk.Frame(body, bg=PAPER)
            row.pack(fill='x', pady=3)
            tk.Label(row, text=label, bg=PAPER, fg=INK, font=('Segoe UI Semibold', 11), width=11, anchor='w').pack(side='left')
            box = tk.Frame(row, bg=INK, padx=2, pady=2)
            box.pack(side='left')
            entry = tk.Entry(box, width=9, font=('Segoe UI Black', 13), bg=PAPER_HI, fg=INK, relief='flat', bd=4,
                             insertbackground=RED, justify='center')
            entry.pack()
            entry.bind('<Return>', lambda e: self.save_numbers())
            return entry
        self.w_total = number_row('Total chests')
        self.w_game = number_row('This game')
        self.w_number = number_row('Game #')
        row = tk.Frame(body, bg=PAPER)
        row.pack(fill='x', pady=(4, 0))
        b = tk_button(tk, row, 'SAVE NUMBERS', self.save_numbers)
        b.configure(font=('Bahnschrift SemiBold', 9), padx=8, pady=2)
        b.pack(side='left')
        b = tk_button(tk, row, 'NEW GAME', self.new_game)
        b.configure(font=('Bahnschrift SemiBold', 9), padx=8, pady=2)
        b.pack(side='left', padx=6)

        tk.Frame(body, bg=INK, height=2).pack(fill='x', pady=12)
        row = tk.Frame(body, bg=PAPER)
        row.pack(fill='x')
        tk.Label(row, text='Hold', bg=PAPER, fg=INK, font=('Segoe UI Semibold', 11)).pack(side='left')
        box = tk.Frame(row, bg=INK, padx=2, pady=2)
        box.pack(side='left', padx=6)
        self.w_key = tk.Entry(box, width=2, font=('Segoe UI Black', 12), bg=PAPER_HI, fg=INK, relief='flat', bd=3,
                              insertbackground=RED, justify='center')
        self.w_key.pack()
        self.w_key.insert(0, self.hold_key())
        self.w_key.bind('<KeyRelease>', lambda e: self.set_key())
        tk.Label(row, text='for', bg=PAPER, fg=INK, font=('Segoe UI Semibold', 11)).pack(side='left')
        self.w_hold = tk.Scale(row, from_=0.3, to=5.0, resolution=0.1, orient='horizontal', length=170, showvalue=True,
                               bg=PAPER, fg=INK, troughcolor=PAPER_LO, highlightthickness=0, bd=0,
                               activebackground=RED, sliderrelief='flat', font=SMALL,
                               command=lambda v: s.__setitem__('chest_hold', round(float(v), 1)))
        self.w_hold.set(self.hold_time())
        self.w_hold.pack(side='left', padx=6)
        tk.Label(row, text='sec', bg=PAPER, fg=INK, font=('Segoe UI Semibold', 11)).pack(side='left')
        tk.Label(body, text='= one chest. Let go and hold again for the next one.  (NEW GAME = game # +1, this game back to 0)',
                 bg=PAPER, fg=MUTED, font=SMALL).pack(anchor='w', pady=(2, 0))

        self.w_toggle = tk_button(tk, body, '', lambda: self.stop() if self.on else self.start(), accent=True)
        self.w_toggle.configure(font=('Segoe UI Black', 13, 'italic'), pady=8)
        self.w_toggle.pack(fill='x', pady=(14, 6))
        self.w_status = tk.Label(body, text='', bg=PAPER, fg=RED_DEEP, font=LABEL, wraplength=W - 40, justify='left')
        self.w_status.pack(anchor='w')
        tk.Label(body, text='Ctrl+Alt+C on/off  •  Ctrl+Alt+Plus / Minus fix the count\n'
                            'Play Fortnite in Windowed Fullscreen so the counter shows over the game.',
                 bg=PAPER, fg=MUTED, font=SMALL, justify='left').pack(anchor='w', pady=(6, 0))
        self.refresh_window()

    def refresh_window(self):
        if not self.window_alive():
            return
        s = self.app.settings
        try:
            focused = self.window.focus_get()
        except (KeyError, tk.TclError):
            focused = None
        for entry, key in ((self.w_total, 'chest_count'), (self.w_game, 'chest_game'), (self.w_number, 'chest_game_no')):
            if focused is not entry:
                entry.delete(0, 'end')
                entry.insert(0, str(int(s.get(key, 0))))
        self.w_toggle.configure(text='STOP CHEST MODE' if self.on else 'START CHEST MODE')

    def save_numbers(self):
        s = self.app.settings
        values = {}
        for entry, key in ((self.w_total, 'chest_count'), (self.w_game, 'chest_game'), (self.w_number, 'chest_game_no')):
            raw = entry.get().replace(',', '').strip()
            if not raw.isdigit():
                self.status('Numbers only, like 2508.')
                return
            values[key] = int(raw)
        s.update(values)
        self.window.focus_set()
        self.status(f"Saved. Total chests {s['chest_count']:,}, this game {s['chest_game']:,}, game #{s['chest_game_no']:,}.")
        self.refresh()

    def set_key(self):
        raw = self.w_key.get().strip()[-1:].upper()
        if raw.isalnum():
            self.app.settings['chest_key'] = raw
            self.w_key.delete(0, 'end')
            self.w_key.insert(0, raw)
