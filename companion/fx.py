"""Night Ink screen effects: manga cuts, impact bursts, concentration lines and the Excalibur beam.

Every effect is hard-edged ink drawn on a click-through, always-on-top, colour-keyed window (the same kind of window
the feeling pop-ups use), redrawn from scratch each frame. A window exists only while its effect plays, so the idle
cost is zero. Nothing here may ever break the app: `play()` swallows every error.

    from .fx import play
    play(app, 'cut', tag='BLADE ONLINE')        # diagonal slash across the whole screen
    play(app, 'burst', x=.., y=.., color=RED)   # impact burst (small window)
    play(app, 'focus')                          # concentration lines closing in on her
    play(app, 'excalibur')                      # charge + beam across the screen
    play(app, 'tally', count=n)                 # chest counted
    play(app, 'sparkle')                        # pleased

Turn everything off with the setting `fx_on: false`. Full-screen effects are skipped while a full-screen app
(a game, a video) is in front; the small ones are cheap enough to stay.
"""
import math
import random
import time

KEY = '#010203'
BONE, BLACK, RED, RED_DEEP, GOLD, AURA, WHITE = '#f2ede4', '#07070a', '#ff2a3c', '#b3121f', '#ffc94a', '#ffe9a8', '#ffffff'
DISPLAY_FONT = 'Impact'
MAX_WINDOWS = 5


def _ease(p):
    p = max(0.0, min(1.0, p))
    return 1 - (1 - p) ** 3


def _clamp(p):
    return max(0.0, min(1.0, p))


def _star(cx, cy, r, turn=0.0, pinch=0.26):
    """Four-point manga sparkle."""
    pts = []
    for i in range(8):
        a = turn + i * math.pi / 4
        k = r if i % 2 == 0 else r * pinch
        pts += [cx + math.cos(a) * k, cy + math.sin(a) * k]
    return pts


def _quad(cx, cy, size, turn):
    pts = []
    for i in range(4):
        a = turn + i * math.pi / 2
        k = size if i % 2 == 0 else size * 0.45
        pts += [cx + math.cos(a) * k, cy + math.sin(a) * k]
    return pts


def _text(c, x, y, text, size, fill, outline=BLACK, width=3, angle=0, italic=True):
    font = (DISPLAY_FONT, max(6, int(size)), 'italic') if italic else (DISPLAY_FONT, max(6, int(size)))
    for dx in (-width, 0, width):
        for dy in (-width, 0, width):
            if dx or dy:
                c.create_text(x + dx, y + dy, text=text, font=font, fill=outline, angle=angle)
    c.create_text(x, y, text=text, font=font, fill=fill, angle=angle)


class Effect:
    duration = 1.0
    fullscreen = False
    size = (480, 480)          # window size for local effects (centred on x, y)

    def draw(self, c, t, w, h):
        raise NotImplementedError


class Cut(Effect):
    """A blade crosses the whole screen corner to corner; an optional slanted tag stamps in afterwards."""
    fullscreen = True

    def __init__(self, color=BONE, tag=None, seed=None):
        self.color, self.tag = color, tag
        self.duration = 1.35 if tag else 0.8
        self.rng = random.Random(seed)
        self.lines = [(self.rng.uniform(-1, 1), self.rng.uniform(0.05, 0.8), self.rng.uniform(0.12, 0.45),
                       self.rng.choice((2, 2, 3, 5)), self.rng.random() < 0.5) for _ in range(34)]
        self.flecks = [(self.rng.uniform(0.04, 0.96), self.rng.choice((-1, 1)) * self.rng.uniform(260, 980),
                        self.rng.uniform(-260, 260), self.rng.uniform(4, 13), self.rng.uniform(0, 6.3),
                        self.rng.choice((self.color, self.color, BLACK, RED))) for _ in range(40)]

    def draw(self, c, t, w, h):
        ax, ay, bx, by = w * 0.94, -60.0, w * 0.06, h + 60.0
        length = math.hypot(bx - ax, by - ay)
        dx, dy = (bx - ax) / length, (by - ay) / length
        nx, ny = -dy, dx
        mx, my = (ax + bx) / 2, (ay + by) / 2
        if t < 0.10:                                   # the tip races across
            p = _ease(t / 0.10)
            ex, ey = ax + (bx - ax) * p, ay + (by - ay) * p
            c.create_line([ax + nx * 5, ay + ny * 5, ex + nx * 5, ey + ny * 5], fill=RED, width=3)
            c.create_line([ax, ay, ex, ey], fill=self.color, width=4)
            return
        if t < 0.80:
            q = _clamp((t - 0.10) / 0.70)
            half = 54 * (1 - q) ** 2.2 + (0 if q > 0.9 else 1.5)
            if t < 0.30:                               # impact frame: speed lines along the cut
                s = (t - 0.10) / 0.20
                for side, at, span, width, dark in self.lines:
                    off = side * (70 + abs(side) * 560) * (0.6 + 0.6 * s)
                    cx, cy = ax + (bx - ax) * at + nx * off, ay + (by - ay) * at + ny * off
                    half_len = length * span * 0.5 * (1 - s * 0.55)
                    c.create_line([cx - dx * half_len, cy - dy * half_len, cx + dx * half_len, cy + dy * half_len],
                                  fill=BLACK if dark else self.color, width=width)
            c.create_polygon([ax, ay, mx + nx * half * 1.7, my + ny * half * 1.7, bx, by, mx - nx * half * 1.7, my - ny * half * 1.7],
                             fill=RED if self.color != RED else RED_DEEP, outline='')
            c.create_polygon([ax, ay, mx + nx * half, my + ny * half, bx, by, mx - nx * half, my - ny * half],
                             fill=self.color, outline='')
            if t < 0.17:
                c.create_polygon([ax, ay, mx + nx * half * 0.45, my + ny * half * 0.45, bx, by, mx - nx * half * 0.45, my - ny * half * 0.45],
                                 fill=WHITE, outline='')
            ft = t - 0.10                              # ink flecks thrown off the edge
            for at, speed, drift, size, turn, color in self.flecks:
                life = 0.34 + size * 0.03
                if ft > life:
                    continue
                k = 1 - ft / life
                px = ax + (bx - ax) * at + nx * speed * ft * (1 - ft * 0.7) + dx * drift * ft
                py = ay + (by - ay) * at + ny * speed * ft * (1 - ft * 0.7) + dy * drift * ft + 700 * ft * ft
                c.create_polygon(_quad(px, py, size * k + 1, turn + ft * 9), fill=color, outline='')
        if self.tag and t > 0.22:
            self._tag(c, t - 0.22, w, h)

    def _tag(self, c, t, w, h):
        total = self.duration - 0.22
        pop = _ease(t / 0.16)
        k = 0.4 + 0.6 * pop + 0.22 * math.sin(_clamp(t / 0.16) * math.pi)
        out = _clamp((t - (total - 0.2)) / 0.2)
        shake = math.sin(t * 80) * 7 * max(0.0, 1 - t / 0.28)
        cx, cy = w / 2 + shake, h / 2
        size = max(28, min(84, w / 22)) * k
        half_w = (len(self.tag) * size * 0.31 + size * 0.9) * (1 - out)
        half_h = size * 0.82
        lean = half_h * 0.42
        if half_w < 4:
            return
        box = [cx - half_w + lean, cy - half_h, cx + half_w + lean, cy - half_h, cx + half_w - lean, cy + half_h, cx - half_w - lean, cy + half_h]
        c.create_polygon([v + (9 if i % 2 == 0 else 9) for i, v in enumerate(box)], fill=RED, outline='')
        c.create_polygon(box, fill=BLACK, outline=BONE, width=4)
        if out < 0.35:
            _text(c, cx, cy, self.tag, size, BONE, BLACK, 2)


class Burst(Effect):
    """Impact frame: spikes, a shock ring, flecks, and an optional sound word."""
    duration = 0.55

    def __init__(self, color=BONE, word=None, scale=1.0, seed=None):
        self.color, self.word, self.scale = color, word, scale
        self.size = (int(520 * scale), int(520 * scale))
        self.rng = random.Random(seed)
        n = 20
        self.spikes = [(i * 2 * math.pi / n + self.rng.uniform(-0.09, 0.09), self.rng.uniform(0.7, 1.25), self.rng.uniform(0.03, 0.07)) for i in range(n)]
        self.flecks = [(self.rng.uniform(0, 6.3), self.rng.uniform(260, 620), self.rng.uniform(4, 10), self.rng.uniform(0, 6.3)) for _ in range(14)]

    def draw(self, c, t, w, h):
        s, cx, cy = self.scale, w / 2, h / 2
        p = _clamp(t / self.duration)
        e = _ease(p / 0.55)
        inner = s * (34 + 120 * e)
        for i, (a, stretch, spread) in enumerate(self.spikes):
            reach = s * (112 * stretch) * (1 - p) ** 0.8 + 6
            tipx, tipy = cx + math.cos(a) * inner, cy + math.sin(a) * inner
            ox, oy = inner + reach, spread * (1.3 - p)
            pts = [tipx, tipy, cx + math.cos(a - oy) * ox, cy + math.sin(a - oy) * ox, cx + math.cos(a + oy) * ox, cy + math.sin(a + oy) * ox]
            c.create_polygon(pts, fill=self.color if i % 2 == 0 else (BONE if self.color != BONE else BLACK), outline=BLACK, width=2)
        ring = s * 215 * e
        ring_w = max(1, int(9 * (1 - p)))
        if p < 0.85:
            c.create_oval(cx - ring, cy - ring, cx + ring, cy + ring, fill='', outline=BLACK, width=ring_w + 4)
            c.create_oval(cx - ring, cy - ring, cx + ring, cy + ring, fill='', outline=BONE, width=ring_w)
        for a, speed, size, turn in self.flecks:
            d = s * speed * t * (1 - t * 0.6)
            k = max(0.0, 1 - p * 1.15)
            if k > 0:
                c.create_polygon(_quad(cx + math.cos(a) * d, cy + math.sin(a) * d + 500 * t * t, size * k * s + 1, turn + t * 10), fill=BONE, outline='')
        if p < 0.18:
            c.create_polygon(_star(cx, cy, s * 70 * (1 - p / 0.18) + 8, t * 5), fill=WHITE, outline='')
        if self.word:
            k = 0.5 + 0.5 * _ease(p / 0.2) + 0.25 * math.sin(_clamp(p / 0.2) * math.pi)
            _text(c, cx + math.sin(t * 70) * 4 * (1 - p), cy - s * 12, self.word, 44 * s * k, self.color if self.color != BONE else RED, BLACK, 3, angle=8)


class FocusLines(Effect):
    """Manga concentration lines closing in from every edge of the screen on one point."""
    fullscreen = True
    duration = 0.8

    def __init__(self, x, y, color=RED):
        self.x, self.y, self.color = x, y, color

    def draw(self, c, t, w, h):
        rng = random.Random(int(t / 0.05))             # the lines "boil": redrawn differently every 3 frames
        far = math.hypot(w, h)
        grow = _ease(t / 0.12)
        leave = _clamp((t - 0.5) / 0.3) ** 2
        for i in range(54):
            a = i * 2 * math.pi / 54 + rng.uniform(-0.05, 0.05)
            gap = (190 + rng.uniform(0, 210)) + far * (1 - grow) + far * leave
            spread = rng.uniform(0.006, 0.026)
            pts = [self.x + math.cos(a) * gap, self.y + math.sin(a) * gap,
                   self.x + math.cos(a - spread) * far, self.y + math.sin(a - spread) * far,
                   self.x + math.cos(a + spread) * far, self.y + math.sin(a + spread) * far]
            c.create_polygon(pts, fill=self.color if i % 3 else BLACK, outline='')


class Excalibur(Effect):
    """Light gathers, then a beam of it crosses the whole screen."""
    fullscreen = True
    duration = 2.5

    def __init__(self, x, y, direction=1, word='EXCALIBUR!', seed=None):
        self.x, self.y, self.dir, self.word = x, y, direction, word
        self.rng = random.Random(seed)
        self.motes = [(self.rng.uniform(0, 6.3), self.rng.uniform(170, 560), self.rng.uniform(0, 0.45), self.rng.uniform(5, 12)) for _ in range(54)]
        self.embers = [(self.rng.random(), self.rng.uniform(-1, 1), self.rng.uniform(90, 330), self.rng.uniform(5, 13), self.rng.uniform(0, 0.25)) for _ in range(70)]
        self.streaks = [(self.rng.uniform(-1, 1), self.rng.random(), self.rng.uniform(0.08, 0.3), self.rng.choice((2, 3, 4))) for _ in range(22)]

    def draw(self, c, t, w, h):
        x, y, d = self.x, self.y, self.dir
        far = (w - x + 80) if d > 0 else (x + 80)
        if t < 0.85:                                   # charge
            p = t / 0.85
            for a, r0, delay, size in self.motes:
                q = _clamp((p - delay) / (1 - delay))
                if q <= 0 or q >= 1:
                    continue
                r = r0 * (1 - q * q)
                a2 = a + q * 2.2
                px, py = x + math.cos(a2) * r, y + math.sin(a2) * r
                tx, ty = x + math.cos(a2 - 0.25) * (r + 46 * q), y + math.sin(a2 - 0.25) * (r + 46 * q)
                c.create_line([tx, ty, px, py], fill=GOLD, width=2)
                c.create_polygon(_quad(px, py, size * (0.5 + q), a2), fill=AURA if int(a * 10) % 2 else GOLD, outline='')
            for k, start in ((1.0, 0.0), (0.62, 0.3)):
                q = _clamp((p - start) / (1 - start))
                if 0 < q < 1:
                    r = 300 * k * (1 - _ease(q))
                    c.create_oval(x - r, y - r, x + r, y + r, fill='', outline=GOLD, width=max(1, int(2 + 5 * q)))
            core = 10 + 62 * p * p + math.sin(t * 60) * 4
            c.create_polygon(_star(x, y, core * 1.5, t * 3), fill=GOLD, outline=BLACK, width=2)
            c.create_polygon(_star(x, y, core, -t * 4), fill=WHITE, outline='')
            return
        if t < 0.93:                                   # impact frame
            c.create_polygon([0, y - 26, w, y - 26, w, y + 26, 0, y + 26], fill=WHITE, outline='')
            c.create_polygon(_star(x, y, 520, 0, 0.09), fill=WHITE, outline='')
            c.create_polygon(_star(x, y, 300, math.pi / 4, 0.12), fill=AURA, outline='')
            return
        if t < 2.0:                                    # the beam
            bt = t - 0.93
            reach = far * _clamp(bt / 0.11)
            swell = _ease(bt / 0.10) * (1 + 0.07 * math.sin(t * 62))
            close = 1 - _clamp((bt - 0.72) / 0.35) ** 2
            base = min(150.0, h * 0.16) * swell * close
            rng = random.Random(int(t / 0.034))
            for at, offset, length, width in self.streaks:   # speed lines racing alongside
                sy = y + at * base * 2.3
                phase = (offset + bt * 2.6) % 1.0
                sx = x + d * phase * far
                c.create_line([sx, sy, sx + d * far * length, sy], fill=BONE if at > 0 else GOLD, width=width)
            for layer, (color, k, jag) in enumerate(((BLACK, 1.06, 20), (GOLD, 1.0, 20), (AURA, 0.70, 11), (WHITE, 0.40, 5))):
                half = base * k
                if half < 1.5:
                    continue
                top, bottom = [], []
                steps = max(4, int(reach / 70))
                for i in range(steps + 1):
                    px = x + d * reach * i / steps
                    taper = _clamp(i / max(1, steps * 0.10)) ** 0.6
                    wobble = rng.uniform(-jag, jag) if 0 < i < steps else 0
                    top += [px, y - half * taper + wobble]
                    wobble = rng.uniform(-jag, jag) if 0 < i < steps else 0
                    bottom = [px, y + half * taper + wobble] + bottom
                c.create_polygon(top + bottom, fill=color, outline='')
            if base > 12:                               # halftone edge
                scroll = (bt * 1100) % 38
                for row in range(1, 4):
                    radius = (8.5 - row * 2.2) * close
                    off = base * 1.06 + 14 + row * 20
                    px = scroll + (19 if row % 2 else 0)
                    while px < reach:
                        qx = x + d * px
                        for sy in (y - off, y + off):
                            c.create_oval(qx - radius, sy - radius, qx + radius, sy + radius, fill=GOLD, outline='')
                        px += 38
            c.create_polygon(_star(x, y, base * 1.5 + 30, t * 6, 0.3), fill=WHITE, outline=GOLD, width=3)
            if self.word and bt > 0.04 and close > 0.2:
                k = 0.5 + 0.5 * _ease(bt / 0.14) + 0.3 * math.sin(_clamp(bt / 0.14) * math.pi)
                shake = math.sin(t * 75) * 8 * max(0.0, 1 - bt / 0.4)
                size = max(40, min(120, w / 15)) * k
                wy = y - min(150.0, h * 0.16) - size * 1.25
                if wy < size:
                    wy = y + min(150.0, h * 0.16) + size * 1.25
                _text(c, w / 2 + shake, wy, self.word, size, GOLD, BLACK, 4, angle=4)
        et = t - 1.72                                   # embers rise where the beam was
        if et > 0:
            for at, side, rise, size, delay in self.embers:
                q = _clamp((et - delay) / 0.62)
                if q <= 0 or q >= 1:
                    continue
                px = x + d * far * at
                py = y + side * 40 - rise * _ease(q)
                c.create_polygon(_star(px, py, size * (1 - q) + 1, q * 3), fill=AURA if side > 0 else GOLD, outline='')


class Tally(Effect):
    """A chest counted: one carved slash and the running number; every fifth is crossed, every hundredth bursts."""
    duration = 0.85
    size = (300, 260)

    def __init__(self, count=1):
        self.count = int(count)
        self.milestone = self.count > 0 and self.count % 100 == 0
        if self.milestone:
            self.duration, self.size = 1.5, (640, 520)
            self.burst = Burst(GOLD, None, 1.15, seed=self.count)

    def draw(self, c, t, w, h):
        cx, cy = w / 2, h / 2
        if self.milestone:
            if t < self.burst.duration:
                self.burst.draw(c, t, w, h)
            k = 0.5 + 0.5 * _ease(t / 0.18) + 0.3 * math.sin(_clamp(t / 0.18) * math.pi)
            out = _clamp((t - 1.25) / 0.25)
            if out < 1:
                _text(c, cx + math.sin(t * 70) * 6 * max(0, 1 - t / 0.35), cy - 6, f'{self.count:,}', 86 * k * (1 - out), GOLD, BLACK, 4, angle=6)
                _text(c, cx, cy + 62, 'CHESTS', 34 * k * (1 - out), BONE, BLACK, 3, angle=6)
            return
        p = _ease(t / 0.09)
        out = _clamp((t - 0.6) / 0.25)
        x0, y0, x1, y1 = cx - 58, cy + 52, cx - 14, cy - 52
        ex, ey = x0 + (x1 - x0) * p, y0 + (y1 - y0) * p
        width = max(1, int(11 * (1 - out)))
        c.create_line([x0, y0, ex, ey], fill=BLACK, width=width + 6)
        c.create_line([x0, y0, ex, ey], fill=RED, width=width)
        if self.count % 5 == 0 and t > 0.1:
            q = _ease((t - 0.1) / 0.09)
            c.create_line([cx - 96, cy + 14, cx - 96 + 120 * q, cy + 14 - 30 * q], fill=BLACK, width=width + 6)
            c.create_line([cx - 96, cy + 14, cx - 96 + 120 * q, cy + 14 - 30 * q], fill=BONE, width=width)
        if t < 0.16:
            c.create_polygon(_star(x1, y1, 30 * (1 - t / 0.16) + 4, t * 9), fill=WHITE, outline='')
        k = 0.5 + 0.5 * _ease(t / 0.14) + 0.3 * math.sin(_clamp(t / 0.14) * math.pi)
        if out < 1:
            _text(c, cx + 44, cy - 6 - 16 * _ease(t / 0.3), f'{self.count:,}', 40 * k * (1 - out * 0.6), BONE, BLACK, 3, angle=8)


class Sparkle(Effect):
    duration = 1.0
    size = (460, 420)

    def __init__(self, color=GOLD, seed=None):
        rng = random.Random(seed)
        self.color = color
        self.stars = [(rng.uniform(-180, 180), rng.uniform(-170, 120), rng.uniform(16, 40), i * 0.075, rng.uniform(0, 1.5)) for i in range(9)]

    def draw(self, c, t, w, h):
        cx, cy = w / 2, h / 2
        for i, (ox, oy, size, delay, turn) in enumerate(self.stars):
            q = _clamp((t - delay) / 0.42)
            if q <= 0 or q >= 1:
                continue
            k = math.sin(q * math.pi) ** 0.7
            c.create_polygon(_star(cx + ox, cy + oy - 26 * q, size * k + 1, turn + q * 1.4), fill=self.color if i % 3 else BONE, outline=BLACK, width=2)


# ---------------------------------------------------------------- windows
class _Stage:
    """One effect in one click-through window."""
    live = []

    def __init__(self, app, effect, x, y):
        import tkinter as tk
        self.tk, self.effect = tk, effect
        win = self.window = tk.Toplevel(app.root)
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        win.attributes('-transparentcolor', KEY)
        win.configure(bg=KEY)
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        if effect.fullscreen:
            self.w, self.h, left, top = sw, sh, 0, 0
        else:
            self.w, self.h = effect.size
            left, top = int(x - self.w / 2), int(y - self.h / 2)
        win.geometry(f'{self.w}x{self.h}+{left}+{top}')
        self.canvas = tk.Canvas(win, width=self.w, height=self.h, bg=KEY, highlightthickness=0)
        self.canvas.pack()
        win.update_idletasks()
        self._click_through()
        win.after(10, self._click_through)
        self.started = time.monotonic()
        _Stage.live.append(self)
        self.frame()

    def _click_through(self):
        try:
            import ctypes
            u = ctypes.windll.user32
            hwnd = u.GetParent(self.window.winfo_id()) or self.window.winfo_id()
            style = u.GetWindowLongW(hwnd, -20)
            u.SetWindowLongW(hwnd, -20, style | 0x80000 | 0x20 | 0x08000000 | 0x80)   # layered, transparent, no-activate, tool window
        except Exception:
            pass

    def close(self):
        if self in _Stage.live:
            _Stage.live.remove(self)
        try:
            self.window.destroy()
        except Exception:
            pass

    def frame(self):
        try:
            t = time.monotonic() - self.started
            if t >= self.effect.duration:
                self.close()
                return
            self.canvas.delete('all')
            self.effect.draw(self.canvas, t, self.w, self.h)
            self.window.after(16, self.frame)
        except Exception:
            self.close()


def _fullscreen_app_in_front(sw, sh):
    """A borderless window covering the whole screen (game, video) that is not the desktop."""
    try:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        hwnd = u.GetForegroundWindow()
        if not hwnd:
            return False
        name = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(hwnd, name, 64)
        if name.value in ('Progman', 'WorkerW', 'Shell_TrayWnd', 'TkTopLevel', ''):
            return False
        rect = wintypes.RECT()
        u.GetWindowRect(hwnd, ctypes.byref(rect))
        covers = rect.left <= 0 and rect.top <= 0 and rect.right >= sw and rect.bottom >= sh
        return bool(covers and not (u.GetWindowLongW(hwnd, -16) & 0x00C00000))     # no title bar
    except Exception:
        return False


def anchor(app):
    """Where she is on screen: the desktop pet if it is out, else the main window, else the lower right."""
    root = app.root
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    try:
        pet = getattr(getattr(app, 'mini', None), 'pet', None)
        if pet is not None and getattr(pet, 'visible', False):
            return pet.x + pet.sprites.w / 2, pet.y + pet.sprites.h / 2
    except Exception:
        pass
    try:
        if root.state() == 'normal':
            return root.winfo_rootx() + root.winfo_width() * 0.28, root.winfo_rooty() + root.winfo_height() * 0.42
    except Exception:
        pass
    return sw - 220, sh - 260


def play(app, name, x=None, y=None, **options):
    """Start an effect. Never raises; returns True when it started."""
    try:
        if not app.settings.get('fx_on', True) or len(_Stage.live) >= MAX_WINDOWS:
            return False
        root = app.root
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        if x is None or y is None:
            x, y = anchor(app)
        x, y = max(0, min(sw, x)), max(0, min(sh, y))
        if name == 'cut':
            effect = Cut(options.get('color', BONE), options.get('tag'))
        elif name == 'burst':
            effect = Burst(options.get('color', BONE), options.get('word'), options.get('scale', 1.0))
        elif name == 'focus':
            effect = FocusLines(x, y, options.get('color', RED))
        elif name == 'excalibur':
            y = max(sh * 0.2, min(sh * 0.8, y))
            effect = Excalibur(x, y, -1 if x > sw / 2 else 1, options.get('word', 'EXCALIBUR!'))
        elif name == 'tally':
            effect = Tally(options.get('count', 1))
        elif name == 'sparkle':
            effect = Sparkle(options.get('color', GOLD))
        else:
            return False
        if effect.fullscreen:
            if any(stage.effect.fullscreen and type(stage.effect) is type(effect) for stage in _Stage.live):
                return False
            if _fullscreen_app_in_front(sw, sh):
                return False
        try:
            from .ui import crumb
            crumb('fx', name)
        except Exception:
            pass
        _Stage(app, effect, x, y)
        return True
    except Exception:
        return False
