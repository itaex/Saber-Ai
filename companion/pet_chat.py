"""Tiny chat bubble above the desktop pet: her latest line, one slim message box, a voice icon.

Comic speech bubble: paper, ink edge, red offset shadow, a red "SABER //" sticker on top.
New lines pop in and type out; while she thinks, red dots bounce; hovering inks the edge red.
Everything else (attach, mic, full chat) lives in the full window: double-click Saber or click her text.
"""
import time
import tkinter as tk

KEY = '#010203'
BUBBLE, EDGE, SHADOW = '#15151c', '#f2ede4', '#ff2a3c'   # comic paper theme
INK, SOFT, FIELD, ACCENT = '#f2ede4', '#8b8792', '#1b1b24', '#ff2a3c'
TEXT_FONT = ('Segoe UI Semibold', 10)
TAG_FONT = ('Segoe UI Black', 7, 'italic')
ON_RED = '#fff7f2'
TOP = 7          # room above the bubble for the name sticker
SMALL_FONT = ('Bahnschrift SemiBold', 8)
ICONS = 'Segoe MDL2 Assets'
SPEAKER, SPEAKER_OFF, SEND = '\uE767', '\uE74F', '\uE724'
MIC, OPEN, HIDE = '\uE720', '\uE740', '\uE921'          # microphone, full screen (open her full chat)
BOX = '\uE73F'                                         # back-to-window: switch to the mini box (mic, buttons)
MAX_CHARS = 80


class CloudChat:
    W, H = 222, 92
    MIN, MAX = (180, 78), (460, 250)

    def __init__(self, app):
        self.app = app
        size = app.settings.get('pet_chat_size') or (self.W, self.H)
        self.W = max(self.MIN[0], min(self.MAX[0], int(size[0])))
        self.H = max(self.MIN[1], min(self.MAX[1], int(size[1])))
        self.last = None
        self.shown = ''
        self.pop = 0.0
        self.hover = False
        self.visible = False
        win = self.window = tk.Toplevel(app.root)
        win.title('Saber Companion · Chat')
        win.overrideredirect(True)
        win.attributes('-topmost', app.settings.get('always_on_top', True))
        win.attributes('-transparentcolor', KEY)
        win.configure(bg=KEY)
        c = self.canvas = tk.Canvas(win, width=self.W, height=self.H, bg=KEY, highlightthickness=0)
        c.pack()
        # her line (click it to open the full chat)
        self.text = tk.Label(c, text='', bg=BUBBLE, fg=INK, font=TEXT_FONT, wraplength=184,
                             justify='left', anchor='w')
        self.text_item = c.create_window(15, TOP + 10, window=self.text, anchor='nw')
        # one slim box to type in, with a small send arrow
        pill = tk.Frame(c, bg=FIELD, highlightthickness=1, highlightbackground=EDGE)
        self.pill_item = c.create_window(13, 0, window=pill, anchor='w', height=22)
        self.entry = tk.Entry(pill, bg=FIELD, fg=INK, insertbackground=ACCENT, relief='flat', bd=0, font=TEXT_FONT)
        self.entry.pack(side='left', fill='both', expand=True, padx=(8, 0))
        # placeholder is an overlay, so the box itself stays truly empty (Saber checks it before commenting)
        self.hint = tk.Label(pill, text='message…', bg=FIELD, fg=SOFT, font=SMALL_FONT, cursor='xterm')
        self.hint.place(x=8, rely=0.5, anchor='w')
        self.hint.bind('<Button-1>', self.focus_entry)
        self.entry.bind('<Return>', lambda e: self.send())
        self.entry.bind('<Button-1>', self.focus_entry, add='+')
        self.entry.bind('<KeyRelease>', lambda e: self._hint())
        self.entry.bind('<FocusIn>', lambda e: (self.hint.place_forget(), pill.configure(highlightbackground=ACCENT)))
        self.entry.bind('<FocusOut>', lambda e: (self._hint(), pill.configure(highlightbackground=EDGE)))
        send = tk.Label(pill, text=SEND, bg=FIELD, fg=ACCENT, font=(ICONS, 8), cursor='hand2')
        send.pack(side='right', padx=(0, 7))
        send.bind('<Button-1>', lambda e: self.send())
        # tiny icons: mic · her voice on/off · open the full chat
        def icon(glyph, action, tip):
            label = tk.Label(c, text=glyph, bg=BUBBLE, fg=INK, font=(ICONS, 9), cursor='hand2')
            item = c.create_window(0, 0, window=label, width=18, height=20)
            label.bind('<Button-1>', lambda e: (action(), 'break')[1])
            label.bind('<Enter>', lambda e: (label.configure(bg='#3a1218'), self.tip(tip)))
            label.bind('<Leave>', lambda e: (label.configure(bg=BUBBLE), self.tip(None)))
            return label, item
        self.mic_button, self.mic_item = icon(MIC, self.toggle_mic, 'mic')
        self.mute_button, self.mute_item = icon(SPEAKER, self.toggle_mute, 'her voice on / off')
        self.open_button, self.open_item = icon(OPEN, app.show, 'open full chat')
        self.box_button, self.box_item = icon(BOX, lambda: app.switch_mini_style('classic'), 'mini box: mic, scan, comment')
        self.hide_button, self.hide_item = icon(HIDE, self.hide_bubble, 'hide · right-click her to bring it back')
        self.hide_button.configure(font=(ICONS, 7))
        # resize grip in the bottom-right corner (drag it); the size is remembered
        self.grip = tk.Label(c, text='\u25E2', bg=BUBBLE, fg=EDGE, font=('Segoe UI Symbol', 7), cursor='size_nw_se')
        self.grip_item = c.create_window(0, 0, window=self.grip, width=10, height=10)
        self.grip.bind('<Enter>', lambda e: self.grip.configure(fg=ACCENT))
        self.grip.bind('<Leave>', lambda e: self.grip.configure(fg=EDGE))
        self.grip.bind('<ButtonPress-1>', self.resize_start)
        self.grip.bind('<B1-Motion>', self.resize_move)
        self.grip.bind('<ButtonRelease-1>', lambda e: self.app.settings.__setitem__('pet_chat_size', [self.W, self.H]))
        for widget in (c, self.text):
            widget.bind('<Enter>', lambda e: self.set_hover(True), add='+')
            widget.bind('<Leave>', lambda e: self.set_hover(False), add='+')
        self.layout()
        self.refresh_mute()

    def focused(self):
        """Widget with keyboard focus, or None. Tk raises KeyError when focus sits in a dropdown's popup list."""
        try:
            return self.window.focus_get()
        except (KeyError, tk.TclError):
            return None

    def layout(self):
        """Place everything for the current size (her text area grows with the bubble)."""
        c, w, h = self.canvas, self.W, self.H
        c.configure(width=w, height=h)
        c.delete('shape')
        self.draw_bubble()
        c.tag_lower('shape')
        body = h - 10                      # bubble height without the tail
        row = body - 18                    # message box row near the bottom
        c.coords(self.text_item, 15, TOP + 10)
        c.itemconfigure(self.text_item, width=w - 40, height=max(20, row - TOP - 22))
        self.text.configure(wraplength=w - 44)
        c.coords(self.pill_item, 13, row)
        c.itemconfigure(self.pill_item, width=w - 103)
        c.coords(self.mic_item, w - 79, row)
        c.coords(self.mute_item, w - 60, row)
        c.coords(self.open_item, w - 41, row)
        c.coords(self.box_item, w - 22, row)
        c.coords(self.hide_item, w - 20, TOP + 10)
        c.coords(self.grip_item, w - 10, body - 8)

    def resize_start(self, event):
        self.resize_from = (event.x_root, event.y_root, self.W, self.H)

    def resize_move(self, event):
        x, y, w, h = self.resize_from
        self.W = max(self.MIN[0], min(self.MAX[0], w + event.x_root - x))
        self.H = max(self.MIN[1], min(self.MAX[1], h + event.y_root - y))
        self.layout()

    # ---------- look ----------
    def draw_bubble(self):
        """Comic bubble: ink edge, red offset shadow that jumps when a new line pops, name sticker, tail toward her."""
        c = self.canvas
        c.delete('shape')
        w, h, r = self.W, self.H - 10, 6
        jump = int(self.pop * 3)
        def rounded(x0, y0, x1, y1, fill, outline, width=1):
            c.create_polygon(x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
                             x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0,
                             smooth=True, splinesteps=12, fill=fill, outline=outline, width=width, tags='shape')
        edge = ACCENT if self.hover else EDGE
        rounded(5 + jump, TOP + 4 + jump, w - 1, h + 1, SHADOW, SHADOW)
        rounded(1, TOP, w - 5 - jump, h - 3 - jump, BUBBLE, edge, 2)
        tail = w // 2
        c.create_polygon(tail - 8, h - 4 - jump, tail - 1, h + 7, tail + 8, h - 4 - jump, fill=BUBBLE, outline=edge, width=2, tags='shape')
        c.create_line(tail - 7, h - 4 - jump, tail + 7, h - 4 - jump, fill=BUBBLE, width=3, tags='shape')
        # name sticker straddling the top edge
        c.create_polygon(12, 0, 66, 0, 61, 14, 7, 14, fill=SHADOW, outline=EDGE, width=1, tags='shape')
        c.create_text(36, 7, text='SABER //', fill=ON_RED, font=TAG_FONT, tags='shape')
        # little red speed slashes when she's just spoken
        if self.pop > 0:
            for i in range(3):
                x = w - 26 + i * 6
                c.create_line(x, 6, x + 5, 0, fill=SHADOW, width=2, tags='shape')
        c.tag_lower('shape')

    def set_hover(self, on):
        if on != self.hover:
            self.hover = on
            self.draw_bubble()

    def pop_in(self, step=0):
        """Shadow kicks out then settles back (about a quarter second)."""
        self.pop = max(0.0, 1.0 - step / 6)
        try:
            self.draw_bubble()
            if step < 6:
                self.window.after(35, lambda: self.pop_in(step + 1))
        except tk.TclError:
            pass

    def type_out(self, text, n=0):
        """Reveal her new line a few letters at a time."""
        if text != self.last:
            return
        n = min(len(text), n + 3)
        try:
            self.text.configure(text=text[:n], fg=INK)
            if n < len(text):
                self.window.after(16, lambda: self.type_out(text, n))
        except tk.TclError:
            pass

    def _hint(self):
        if self.entry.get() or self.focused() is self.entry:
            self.hint.place_forget()
        else:
            self.hint.place(x=8, rely=0.5, anchor='w')

    # ---------- actions ----------
    def focus_entry(self, _event=None):
        self.hint.place_forget()
        try:
            from .ui import take_keyboard
            take_keyboard(self.entry)
        except Exception:
            self.entry.focus_force()

    def toggle_mute(self):
        if getattr(self.app, 'voice', None):
            self.app.voice.stop()
        on = not self.app.settings.get('tts_on', False)
        voice = getattr(self.app, 'voice', None)
        if voice is not None and hasattr(voice, 'power'):
            voice.power(on)                      # off also closes the voice engine and frees its RAM
        else:
            self.app.settings['tts_on'] = on
        self._icons = None
        self.refresh_mute()

    def refresh_mute(self):
        on = self.app.settings.get('tts_on', False)
        listening = bool(getattr(self.app, 'listening', False))
        state = (on, listening)
        if state == getattr(self, '_icons', None):
            return
        self._icons = state
        self.mute_button.configure(text=SPEAKER if on else SPEAKER_OFF, fg=ACCENT if on else SOFT)
        self.mic_button.configure(fg=ACCENT if listening else INK)

    def hide_bubble(self):
        mini = getattr(self.app, 'mini', None)
        if mini is not None and hasattr(mini, 'toggle_cloud'):
            if mini.cloud_wanted:
                mini.toggle_cloud()
        else:
            self.hide()
        try:
            self.app.notice.set('Bubble hidden. Right-click Saber to bring it back.')
        except Exception:
            pass

    def toggle_mic(self):
        try:
            self.app.mic_button.invoke()        # same as the main window's mic button
        except Exception as error:
            print('mic from bubble failed:', error)

    def tip(self, text):
        """Tiny hint in place of the message placeholder while hovering an icon."""
        if text and not self.entry.get():
            self.hint.configure(text=text, fg=ACCENT)
            self.hint.place(x=8, rely=0.5, anchor='w')
        else:
            self.hint.configure(text='message…', fg=SOFT)
            self._hint()

    def send(self):
        app = self.app
        if app.busy or app.listening or not app.engine.ready:
            return 'break'
        text = self.entry.get().strip()
        if not text:
            return 'break'
        app.input.configure(state='normal')
        app.input.delete('1.0', 'end')
        app.input.insert('1.0', text)
        app.submit()
        if app.busy:
            self.entry.delete(0, 'end')
            self._hint()
        return 'break'

    # ---------- following her ----------
    def place(self, pet):
        """Centre the bubble above Saber's window as it really is on screen (not just her physics numbers)."""
        from .pet import work_area
        try:
            pet.window.update_idletasks()
            px, py = pet.window.winfo_rootx(), pet.window.winfo_rooty()
            pw = pet.window.winfo_width()
            if pw <= 1:
                raise ValueError
        except Exception:
            px, py, pw = int(pet.x), int(pet.y), pet.sprites.w
        left, top, right, bottom = work_area(px + pw / 2, py)
        x = max(left, min(right - self.W, int(px + pw / 2 - self.W / 2)))
        y = max(top, min(bottom - self.H, int(py - self.H + 22)))
        self.window.geometry(f'{self.W}x{self.H}{x:+d}{y:+d}')
        count = getattr(self, '_debug_count', 0)
        if count < 40 and count % 4 == 0:      # a few samples so we can see where things really are
            try:
                from .backend import DATA
                with open(DATA / 'pet-debug.log', 'a', encoding='utf-8') as log:
                    log.write(f'pet.x={pet.x:.0f} pet.y={pet.y:.0f} window={px},{py} w={pw} sprite_w={pet.sprites.w} '
                              f'area={left},{top},{right},{bottom} bubble={x},{y} actual={self.window.winfo_rootx()},{self.window.winfo_rooty()}\n')
            except Exception:
                pass
        self._debug_count = count + 1

    def update(self, pet):
        app = self.app
        working = app.busy or app.listening
        if app.listening:
            text = 'listening…'
        elif app.busy and app.history and not app.history[-1].get('content'):
            text = '…'
        elif app.failed and app.notice.get():
            text = app.notice.get()
        else:
            text = next((m['content'] for m in reversed(app.history)
                         if m.get('role') == 'assistant' and m.get('content')), 'hey.')
        text = ' '.join(text.split())
        limit = max(MAX_CHARS, int(MAX_CHARS * self.W * (self.H - 40) / (214 * 42)))   # bigger bubble, more of her line
        if len(text) > limit:
            text = text[:limit - 1].rstrip() + '\u2026'
        thinking = working and text in ('listening…', '…')
        if thinking:   # red dots hop while she thinks / listens
            beat = int(time.monotonic() * 5) % 4
            dots = ['●  ·  ·', '·  ●  ·', '·  ·  ●', '·  ●  ·'][beat]
            self.text.configure(text=(('listening  ' if app.listening else '') + dots), fg=ACCENT)
            self.last = text
        elif text != self.last:
            if self.last is not None and not working:
                pet.react('wave', 1.8)
            fresh = self.last is not None
            self.last = text
            if fresh:
                self.pop_in()
                self.type_out(text)
            else:
                self.text.configure(text=text, fg=INK)
        self.refresh_mute()
        if self.focused() is self.entry:     # keep the box still while he types
            pet.walk_to = None
            pet.next_idea = time.monotonic() + 6
        desired = bool(app.layer_topmost)
        if bool(self.window.attributes('-topmost')) != desired:
            self.window.attributes('-topmost', desired)
        self.place(pet)

    # ---------- the little chip shown above her head while the bubble is hidden ----------
    def build_chip(self):
        chip = self.chip = tk.Toplevel(self.app.root)
        chip.overrideredirect(True)
        chip.attributes('-topmost', True)
        chip.attributes('-transparentcolor', KEY)
        chip.configure(bg=KEY)
        c = tk.Canvas(chip, width=34, height=28, bg=KEY, highlightthickness=0, cursor='hand2')
        c.pack()
        c.create_rectangle(5, 5, 33, 23, fill=SHADOW, outline='')                       # red offset
        body = c.create_rectangle(2, 2, 30, 20, fill=BUBBLE, outline=EDGE, width=2)
        c.create_polygon(9, 19, 15, 19, 8, 27, fill=BUBBLE, outline=EDGE, width=2)
        c.create_line(10, 19, 14, 19, fill=BUBBLE, width=2)
        for x in (10, 16, 22):
            c.create_oval(x - 2, 9, x + 2, 13, fill=INK, outline='')
        def show_bubble(_e=None):
            mini = getattr(self.app, 'mini', None)
            if mini is not None and not mini.cloud_wanted:
                mini.toggle_cloud()
            return 'break'
        c.bind('<Button-1>', show_bubble)
        c.bind('<Enter>', lambda e: c.itemconfigure(body, fill='#3a1218'))
        c.bind('<Leave>', lambda e: c.itemconfigure(body, fill=BUBBLE))
        chip.withdraw()
        self.chip_shown = False

    def chip_update(self, pet, wanted):
        """Show the chip above her head only while the bubble is hidden."""
        if not hasattr(self, 'chip'):
            self.build_chip()
        try:
            if not wanted:
                if self.chip_shown:
                    self.chip.withdraw()
                    self.chip_shown = False
                return
            px, py = pet.window.winfo_rootx(), pet.window.winfo_rooty()
            pw = max(1, pet.window.winfo_width())
            self.chip.geometry(f'+{int(px + pw / 2 + 6)}+{int(py - 6)}')
            if not self.chip_shown:
                self.chip.deiconify()
                self.chip_shown = True
            if bool(self.chip.attributes('-topmost')) != bool(self.app.layer_topmost):
                self.chip.attributes('-topmost', bool(self.app.layer_topmost))
        except tk.TclError:
            pass

    def show(self):
        self.visible = True
        self.window.deiconify()

    def hide(self):
        self.visible = False
        self.window.withdraw()
