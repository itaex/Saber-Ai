"""Feeling pop-ups: when Saber feels something strongly she slams a big comic emblem into the middle of
the screen for a few seconds (a sword when she's playfully threatening, an anger vein when annoyed,
a cracked heart when hurt...). It replaces her old self-directed computer actions: no commands run.

The window is click-through and never takes focus, so it can't get in the way of what you're doing.
"""
from .user import USER_NAME, USER_AR, DISCORD_NAME
import json
import math
import random
import time
import tkinter as tk

KEY = '#010203'
PAPER, PAPER_HI, INK, RED, RED_DEEP, ON_INK, MUTED = '#0b0b0f', '#15151c', '#f2ede4', '#ff2a3c', '#b3121f', '#07070a', '#8b8792'
S = 0.55          # emblem size (1.0 = the old big centre-screen version)
W, H = 340, 330
MARGIN = 18      # gap from the top-right corner of the screen
DURATION = 3.6

# feeling: (emblem, sound word, burst colour, her mood/animation reaction)
FEELINGS = {
    'threatening': ('sword', 'EN GARDE!', RED, 'surprised'),
    'annoyed': ('vein', 'TCH.', PAPER_HI, 'confused'),
    'hurt': ('broken_heart', 'OUCH…', PAPER_HI, 'confused'),
    'fond': ('heart', 'HMPH ♥', PAPER_HI, 'pleased'),
    'proud': ('crown', 'BEHOLD.', PAPER_HI, 'pleased'),
    'hungry': ('bowl', 'GRUMBLE', PAPER_HI, 'confused'),
    'bored': ('dots', 'SIGH…', PAPER_HI, 'confused'),
    'curious': ('question', 'HM?', PAPER_HI, 'hello'),
    'surprised': ('bang', '!?', RED, 'surprised'),
    'sad': ('rain', '…', PAPER_HI, 'confused'),
    # used by reminders / timers / focus mode only (never offered to the model)
    'reminder': ('bell', 'RING RING!', RED, 'surprised'),
    'timer': ('bell', 'TIME!', RED, 'surprised'),
    'focus_done': ('crown', 'WELL DONE.', PAPER_HI, 'pleased'),
}
SYSTEM_ONLY = {'reminder', 'timer', 'focus_done'}
AR_WORDS = {'threatening': 'استعد!', 'annoyed': 'تش.', 'hurt': 'آخ…', 'fond': 'همف ♥', 'proud': 'انظر.', 'hungry': 'جوعانة',
            'bored': 'طفش…', 'curious': 'هاه؟', 'surprised': '!؟', 'sad': '…', 'reminder': 'ترن ترن!', 'timer': 'الوقت!',
            'focus_done': 'كفو.'}


# ---------- model side (used by proactive.py; no extra model call) ----------
RATES = {'rare': 'about one comment in six', 'normal': 'about one comment in three', 'often': 'about every other comment'}


def request_feeling(body, rate='normal', stats=None):
    """Ask the same spontaneous-comment request to optionally tag a feeling (her stats colour the mood)."""
    body['max_tokens'] = max(body.get('max_tokens', 60), 100)
    if stats:
        body['messages'][0]['content'] += ('\nYOUR CURRENT STATE (0-100, let it colour the comment and feeling, never mention numbers): '
                                           + ', '.join(f'{k} {int(v)}' for k, v in stats.items()) + '.')
    if rate == 'off':
        body['messages'][0]['content'] += '\nReturn ONLY JSON: {"comment":"short natural chat line","feeling":null}'
        return body
    body['messages'][0]['content'] += (
        f'\nFEELING POP-UP: you may attach ONE feeling sticker that pops up big in the middle of {USER_NAME}\'s screen for a moment. '
        'Use it only when the feeling is strong and clear (' + RATES.get(rate, RATES['normal']) + '); otherwise use null. '
        'Allowed feelings: ' + ', '.join(f for f in FEELINGS if f not in SYSTEM_ONLY) + '. "threatening" is theatrical and playful (a mock duel challenge), never a real threat. '
        'You never run commands or touch his computer on your own. '
        'Return ONLY JSON: {"comment":"short natural chat line","feeling":null}')
    return body


def parse_feeling(text):
    """(comment, feeling or None); plain text falls back to a normal comment."""
    raw = (text or '').strip()
    if raw.startswith('```'):
        raw = raw.strip('`').split('\n', 1)[-1]
    start, end = raw.find('{'), raw.rfind('}')
    if start != -1 and end > start:
        try:
            value = json.loads(raw[start:end + 1])
            comment = value.get('comment', '')
            feeling = value.get('feeling')
            if isinstance(comment, str) and len(comment) <= 500:
                feeling = feeling.lower().strip() if isinstance(feeling, str) else None
                return comment, (feeling if feeling in FEELINGS and feeling not in SYSTEM_ONLY else None)
        except (ValueError, AttributeError):
            pass
        return None, None
    return raw, None


# ---------- drawing helpers ----------
def _rot(points, angle, cx=0, cy=0):
    a = math.radians(angle)
    ca, sa = math.cos(a), math.sin(a)
    out = []
    for i in range(0, len(points), 2):
        x, y = points[i] - cx, points[i + 1] - cy
        out += [cx + x * ca - y * sa, cy + x * sa + y * ca]
    return out


def _place(points, k, ox, oy):
    return [(v * k + (ox if i % 2 == 0 else oy)) for i, v in enumerate(points)]


def _heart(size=1.0, steps=48):
    pts = []
    for i in range(steps):
        t = 2 * math.pi * i / steps
        x = 16 * math.sin(t) ** 3
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts += [x * 7 * size, y * 7 * size + 10 * size]
    return pts


def _outlined_text(c, x, y, text, size, fill, outline=INK, width=3, angle=0):
    font = ('Segoe UI Black', size, 'italic')
    for dx in (-width, 0, width):
        for dy in (-width, 0, width):
            if dx or dy:
                c.create_text(x + dx, y + dy, text=text, font=font, fill=outline, angle=angle)
    c.create_text(x, y, text=text, font=font, fill=fill, angle=angle)


class Emblem:
    def __init__(self, app, feeling, line=''):
        if feeling not in FEELINGS:
            return
        self.app, self.feeling, self.line = app, feeling, ' '.join((line or '').split())
        self.kind, self.word, self.burst_color, _ = FEELINGS[feeling]
        if app.settings.get('app_language') == 'ar':
            self.word = AR_WORDS.get(feeling, self.word)
        self.started = time.monotonic()
        self.rng = random.Random(int(self.started * 1000))
        self.rays = [(self.rng.uniform(0, 360), self.rng.uniform(150, 200), self.rng.uniform(235, 280)) for _ in range(30)]
        from .ui import crumb
        crumb('emblem window', feeling)
        win = self.window = tk.Toplevel(app.root)
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        win.attributes('-transparentcolor', KEY)
        win.configure(bg=KEY)
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        win.geometry(f'{W}x{H}+{sw - W - MARGIN}+{MARGIN}')   # top-right corner
        self.canvas = tk.Canvas(win, width=W, height=H, bg=KEY, highlightthickness=0)
        self.canvas.pack()
        win.after(10, self._click_through)
        self.frame()

    def _click_through(self):
        """Clicks pass straight through and it never steals focus."""
        try:
            import ctypes
            u = ctypes.windll.user32
            hwnd = u.GetParent(self.window.winfo_id()) or self.window.winfo_id()
            style = u.GetWindowLongW(hwnd, -20)
            u.SetWindowLongW(hwnd, -20, style | 0x80000 | 0x20 | 0x08000000 | 0x80)   # layered, transparent, no-activate, tool window
        except Exception:
            pass

    # ---------- animation ----------
    def frame(self):
        try:
            t = time.monotonic() - self.started
            if t > DURATION:
                self.window.destroy()
                return
            # pop: overshoot then settle; shrink a bit while fading out
            if t < 0.32:
                p = t / 0.32
                k = 0.2 + 1.0 * (1 - (1 - p) ** 3) + 0.18 * math.sin(p * math.pi)
            else:
                k = 1.0
            fade = max(0.0, (t - (DURATION - 0.55)) / 0.55)
            if fade:
                self.window.attributes('-alpha', max(0.0, 1 - fade))
                k *= 1 - fade * 0.15
            shake = 0
            if self.feeling in ('threatening', 'annoyed', 'surprised') and t < 0.7:
                shake = math.sin(t * 70) * 6 * (1 - t / 0.7)
            self.draw(t, k, shake)
            self.window.after(33, self.frame)
        except tk.TclError:
            pass

    def draw(self, t, k, shake):
        k *= S
        c = self.canvas
        c.delete('all')
        cx, cy = W / 2 + shake, 128
        # speed rays
        spin = t * 6
        for angle, r0, r1 in self.rays:
            a = math.radians(angle + spin)
            c.create_line(cx + math.cos(a) * r0 * k, cy + math.sin(a) * r0 * k, cx + math.cos(a) * r1 * k,
                          cy + math.sin(a) * r1 * k, fill=INK, width=2)
        # starburst behind the emblem (ink shadow, then the burst)
        spikes, outer, inner = 18, 185, 140
        burst = []
        for i in range(spikes * 2):
            r = (outer if i % 2 == 0 else inner) * k * (1 + (0.06 if i % 4 == 0 else 0))
            a = math.radians(i * 180 / spikes - 90 + t * 4)
            burst += [cx + math.cos(a) * r, cy + math.sin(a) * r]
        c.create_polygon([v + 10 * S for v in burst], fill=INK, outline='')
        c.create_polygon(burst, fill=self.burst_color, outline=INK, width=3)
        if self.burst_color == RED:   # little halftone ring on red bursts
            for i in range(26):
                a = math.radians(i * 360 / 26 + t * 10)
                r = 112 * k
                c.create_oval(cx + math.cos(a) * r - 3, cy + math.sin(a) * r - 3, cx + math.cos(a) * r + 3,
                              cy + math.sin(a) * r + 3, fill=RED_DEEP, outline='')
        getattr(self, 'draw_' + self.kind)(c, cx, cy, k, t)
        # sound word
        _outlined_text(c, cx + 105 * k, cy - 150 * k, self.word, max(9, int(30 * k)),
                       RED if self.burst_color != RED else PAPER_HI, INK, 3, angle=8)
        # caption sticker with her line
        if self.line and t > 0.18:
            self.draw_caption(c, W / 2, cy + 150)

    def draw_caption(self, c, x, y):
        text = self.line if len(self.line) <= 90 else self.line[:89] + '…'
        item = c.create_text(x, y + 2, text=text, width=W - 60, fill=ON_INK, font=('Segoe UI Semibold', 10), justify='center')
        x0, y0, x1, y1 = c.bbox(item)
        x0, x1, y0, y1 = x0 - 18, x1 + 18, y0 - 12, y1 + 10
        c.create_polygon(x0 + 8 + 6, y0 + 6, x1 + 6, y0 + 6, x1 - 8 + 6, y1 + 6, x0 + 6, y1 + 6, fill=RED, outline='')
        c.create_polygon(x0 + 8, y0, x1, y0, x1 - 8, y1, x0, y1, fill=INK, outline='')
        c.tag_raise(item)
        tag = c.create_text(x0 + 14, y0 - 4, text=' SABER // ', anchor='sw', fill=ON_INK, font=('Segoe UI Black', 8, 'italic'))
        bx0, by0, bx1, by1 = c.bbox(tag)
        c.create_rectangle(bx0 - 2, by0, bx1 + 2, by1, fill=RED, outline=INK, width=2)
        c.tag_raise(tag)

    # ---------- emblems ----------
    def draw_sword(self, c, cx, cy, k, t):
        k *= 1.3
        cy += 10 * k
        angle = -38 + (math.sin(t * 3) * 2)
        # red slash streak behind the blade
        streak = _rot([-200, -10, 200, -26, 210, -12, -190, 14], angle + 70)
        c.create_polygon(_place(streak, k, cx, cy), fill=RED_DEEP, outline='', smooth=True)
        blade = [-15, -150, 0, -190, 15, -150, 13, 45, -13, 45]
        c.create_polygon(_place(_rot([v + 6 * S for v in blade], angle), k, cx, cy), fill=INK, outline='')
        c.create_polygon(_place(_rot(blade, angle), k, cx, cy), fill=PAPER_HI, outline=INK, width=3, joinstyle='miter')
        c.create_line(_place(_rot([0, -145, 0, 35], angle), k, cx, cy), fill=MUTED, width=max(1, int(3 * k)))
        # glint sweeping up the blade
        g = (t * 1.6) % 1.4
        if g < 1:
            y = 40 - g * 180
            c.create_line(_place(_rot([-9, y + 8, 9, y - 8], angle), k, cx, cy), fill='#ffffff', width=max(1, int(4 * k)))
        guard = [-64, 45, 64, 45, 70, 52, 64, 62, -64, 62, -70, 52]
        c.create_polygon(_place(_rot(guard, angle), k, cx, cy), fill=INK, outline=INK, width=2)
        c.create_polygon(_place(_rot([-50, 49, 50, 49, 50, 58, -50, 58], angle), k, cx, cy), fill=RED, outline='')
        grip = [-10, 62, 10, 62, 10, 122, -10, 122]
        c.create_polygon(_place(_rot(grip, angle), k, cx, cy), fill=RED_DEEP, outline=INK, width=3)
        for y in (74, 88, 102, 116):
            c.create_line(_place(_rot([-10, y, 10, y - 6], angle), k, cx, cy), fill=INK, width=2)
        px, py = _place(_rot([0, 136], angle), k, cx, cy)
        r = 15 * k
        c.create_oval(px - r, py - r, px + r, py + r, fill=INK, outline=INK)
        c.create_oval(px - r * .45, py - r * .45, px + r * .45, py + r * .45, fill=RED, outline='')

    def draw_vein(self, c, cx, cy, k, t):
        """Anime anger mark: four bent strokes, one per corner, each bending in toward the middle."""
        pulse = 1 + 0.12 * max(0, math.sin(t * 9))
        kk = k * pulse
        stroke = [26, -110, 30, -30, 110, -26]
        for shadow, color, width in ((True, INK, 40), (False, INK, 40), (False, RED, 26)):
            for q in range(4):
                pts = _place(_rot(stroke, q * 90), kk, cx + (8 if shadow else 0), cy + (8 if shadow else 0))
                c.create_line(pts, fill=color, width=max(1, int(width * kk)), smooth=True, capstyle='round', joinstyle='round')

    def draw_heart(self, c, cx, cy, k, t, broken=False):
        beat = 1 + (0.09 * max(0, math.sin(t * 8)) if not broken else 0)
        pts = _heart(beat)
        if not broken:
            c.create_polygon(_place([v + 8 * S for v in pts], k, cx, cy), fill=INK, outline='', smooth=True)
            c.create_polygon(_place(pts, k, cx, cy), fill=RED, outline=INK, width=3, smooth=True)
            c.create_oval(cx - 70 * k, cy - 55 * k, cx - 40 * k, cy - 30 * k, fill=PAPER_HI, outline='')
            for i, (dx, dy) in enumerate(((-150, -60), (150, -40), (120, 110))):
                s = 0.25 + 0.05 * math.sin(t * 6 + i)
                mini = _heart(s)
                c.create_polygon(_place(mini, k, cx + dx * k, cy + dy * k - (t * 12) % 30), fill=RED, outline=INK, width=2, smooth=True)
            return
        # cracked: split along a zigzag, halves drift apart and tilt
        pairs = list(zip(pts[0::2], pts[1::2]))
        n = len(pairs) // 2
        zig = [pairs[0], (14, 5), (-12, 35), (12, 65), (-8, 95), pairs[n]]     # top dip -> bottom tip
        apart = min(1.0, t / 0.6)
        for side in (-1, 1):
            if side > 0:
                outline = pairs[:n + 1] + list(reversed(zig))[1:-1]           # right edge down, crack back up
            else:
                outline = pairs[n:] + [pairs[0]] + zig[1:-1]                  # left edge up, crack down
            flat = [v for p in outline for v in p]
            flat = _rot(flat, side * 8 * apart)
            flat = [v + (side * 18 * apart if i % 2 == 0 else 6 * apart) for i, v in enumerate(flat)]
            c.create_polygon(_place([v + 8 * S for v in flat], k, cx, cy), fill=INK, outline='')
            c.create_polygon(_place(flat, k, cx, cy), fill=RED, outline=INK, width=3, joinstyle='miter')
        # a tear drop falling
        y = cy + (40 + (t * 90) % 120) * k
        x = cx - 120 * k
        c.create_polygon(x, y - 22 * k, x + 12 * k, y, x, y + 10 * k, x - 12 * k, y, fill=PAPER_HI, outline=INK, width=3, smooth=True)

    def draw_broken_heart(self, c, cx, cy, k, t):
        self.draw_heart(c, cx, cy, k, t, broken=True)

    def draw_crown(self, c, cx, cy, k, t):
        crown = [-110, 60, -120, -60, -60, 0, 0, -95, 60, 0, 120, -60, 110, 60]
        c.create_polygon(_place([v + 8 * S for v in crown], k, cx, cy), fill=INK, outline='')
        c.create_polygon(_place(crown, k, cx, cy), fill=PAPER_HI, outline=INK, width=3, joinstyle='miter')
        c.create_rectangle(cx - 112 * k, cy + 40 * k, cx + 112 * k, cy + 72 * k, fill=RED, outline=INK, width=3)
        for x, y, r in ((-120, -60, 11), (0, -95, 13), (120, -60, 11), (-55, 56, 8), (0, 56, 9), (55, 56, 8)):
            c.create_oval(cx + (x - r) * k, cy + (y - r) * k, cx + (x + r) * k, cy + (y + r) * k,
                          fill=RED if y < 0 else PAPER_HI, outline=INK, width=3)
        for i, (x, y) in enumerate(((-160, -110), (165, -95), (150, 95), (-150, 90))):
            s = (8 + 6 * abs(math.sin(t * 5 + i))) * k
            px, py = cx + x * k, cy + y * k
            c.create_polygon(px, py - s * 2, px + s * .5, py - s * .5, px + s * 2, py, px + s * .5, py + s * .5,
                             px, py + s * 2, px - s * .5, py + s * .5, px - s * 2, py, px - s * .5, py - s * .5, fill=INK, outline='')

    def draw_bowl(self, c, cx, cy, k, t):
        # steam
        for i in (-1, 0, 1):
            pts = []
            for j in range(8):
                y = -60 - j * 14
                pts += [i * 40 + math.sin(j * 1.2 + t * 5 + i) * 10, y]
            c.create_line(_place(pts, k, cx, cy), fill=INK, width=max(1, int(4 * k)), smooth=True, capstyle='round')
        # chopsticks
        c.create_line(cx + 30 * k, cy - 10 * k, cx + 160 * k, cy - 120 * k, fill=INK, width=max(1, int(9 * k)), capstyle='round')
        c.create_line(cx + 50 * k, cy - 5 * k, cx + 175 * k, cy - 100 * k, fill=RED_DEEP, width=max(1, int(7 * k)), capstyle='round')
        # rice mound
        rice = []
        for i in range(13):
            a = math.pi + i * math.pi / 12
            rice += [math.cos(a) * 112 + (6 if i % 2 else 0), math.sin(a) * 52 - 8 + (4 if i % 2 else 0)]
        c.create_polygon(_place(rice, k, cx, cy), fill=PAPER_HI, outline=INK, width=3, smooth=True)
        # bowl
        bowl = [-130, -10, 130, -10, 110, 60, 60, 95, -60, 95, -110, 60]
        c.create_polygon(_place([v + 8 * S for v in bowl], k, cx, cy), fill=INK, outline='', smooth=True)
        c.create_polygon(_place(bowl, k, cx, cy), fill=RED, outline=INK, width=3, smooth=True)
        c.create_line(cx - 115 * k, cy + 20 * k, cx + 115 * k, cy + 20 * k, fill=PAPER_HI, width=max(1, int(4 * k)))
        c.create_rectangle(cx - 40 * k, cy + 92 * k, cx + 40 * k, cy + 108 * k, fill=INK, outline=INK)

    def draw_dots(self, c, cx, cy, k, t):
        c.create_oval(cx - 140 * k + 8 * S, cy - 85 * k + 8 * S, cx + 140 * k + 8 * S, cy + 85 * k + 8 * S, fill=INK, outline='')
        c.create_oval(cx - 140 * k, cy - 85 * k, cx + 140 * k, cy + 85 * k, fill=PAPER_HI, outline=INK, width=3)
        c.create_polygon(cx - 70 * k, cy + 70 * k, cx - 110 * k, cy + 125 * k, cx - 30 * k, cy + 80 * k, fill=PAPER_HI, outline=INK, width=3)
        c.create_line(cx - 66 * k, cy + 72 * k, cx - 34 * k, cy + 78 * k, fill=PAPER_HI, width=max(1, int(7 * k)))
        shown = int(t * 2.2) % 4
        for i in range(3):
            if i < shown:
                x = cx + (i - 1) * 70 * k
                r = 17 * k
                c.create_oval(x - r, cy - r, x + r, cy + r, fill=INK, outline='')

    def _glyph(self, c, cx, cy, k, t, glyph, wobble):
        a = math.sin(t * 4) * wobble
        _outlined_text(c, cx + 8, cy + 8, glyph, int(170 * k) or 1, INK, INK, 1, angle=a)
        _outlined_text(c, cx, cy, glyph, int(170 * k) or 1, PAPER_HI if self.burst_color == RED else RED, INK, 5, angle=a)

    def draw_question(self, c, cx, cy, k, t):
        self._glyph(c, cx, cy, k, t, '?', 8)

    def draw_bang(self, c, cx, cy, k, t):
        self._glyph(c, cx, cy, k, t, '!', 4)
        for i in range(6):
            a = math.radians(-150 + i * 24)
            c.create_line(cx + math.cos(a) * 120 * k, cy - 40 * k + math.sin(a) * 120 * k, cx + math.cos(a) * 160 * k,
                          cy - 40 * k + math.sin(a) * 160 * k, fill=INK, width=max(1, int(6 * k)), capstyle='round')

    def draw_bell(self, c, cx, cy, k, t):
        """Swinging alarm bell with ring lines."""
        swing = math.sin(t * 13) * 20 * max(0.15, 1 - t / 3)
        pulse = (t * 3) % 1.0                                  # ring waves spreading out on both sides
        for i in range(3):
            r = (118 + (i + pulse) * 22) * k
            for start in (-28, 152):
                c.create_arc(cx - r, cy - 10 * k - r, cx + r, cy - 10 * k + r, start=start, extent=56, style='arc',
                             outline=INK if i < 2 else PAPER_HI, width=max(2, int(9 * k)))
        body = [-78, 45, -66, -10, -52, -58, -28, -88, 0, -96, 28, -88, 52, -58, 66, -10, 78, 45, 100, 62, 100, 70, -100, 70, -100, 62]
        pivot_y = -110
        clap = _rot([0, 92], swing * 1.6, 0, pivot_y)
        cxp, cyp = _place(clap, k, cx, cy)
        r = 15 * k
        c.create_oval(cxp - r, cyp - r, cxp + r, cyp + r, fill=INK, outline='')
        shape = _rot(body, swing, 0, pivot_y)
        c.create_polygon(_place([v + 8 * S for v in shape], k, cx, cy), fill=INK, outline='', smooth=True)
        c.create_polygon(_place(shape, k, cx, cy), fill=PAPER_HI, outline=INK, width=3, smooth=True)
        band = _rot([-84, 40, 84, 40, 92, 58, -92, 58], swing, 0, pivot_y)
        c.create_polygon(_place(band, k, cx, cy), fill=RED, outline=INK, width=3)
        shine = _rot([-40, -50, -50, -10], swing, 0, pivot_y)
        c.create_line(_place(shine, k, cx, cy), fill=ON_INK, width=max(1, int(7 * k)), capstyle='round')
        top = _place(_rot([0, -104], swing, 0, pivot_y), k, cx, cy)
        r = 13 * k
        c.create_oval(top[0] - r, top[1] - r, top[0] + r, top[1] + r, fill=RED, outline=INK, width=3)

    def draw_rain(self, c, cx, cy, k, t):
        for i in range(7):
            x = -90 + i * 30
            y = 40 + ((t * 160 + i * 37) % 120)
            c.create_line(cx + x * k, cy + y * k, cx + (x - 6) * k, cy + (y + 22) * k, fill=INK, width=max(1, int(5 * k)), capstyle='round')
        puffs = [(-80, -10, 60), (-20, -50, 70), (55, -25, 62), (100, 10, 45), (-115, 25, 40), (10, 15, 60)]
        for x, y, r in puffs:
            c.create_oval(cx + (x - r) * k + 8 * S, cy + (y - r) * k + 8 * S, cx + (x + r) * k + 8 * S, cy + (y + r) * k + 8 * S, fill=INK, outline='')
        for x, y, r in puffs:
            c.create_oval(cx + (x - r - 5) * k, cy + (y - r - 5) * k, cx + (x + r + 5) * k, cy + (y + r + 5) * k, fill=INK, outline='')
        for x, y, r in puffs:
            c.create_oval(cx + (x - r) * k, cy + (y - r) * k, cx + (x + r) * k, cy + (y + r) * k, fill=MUTED, outline='')


def show(app, feeling, line=''):
    """Pop one up (only one at a time)."""
    old = getattr(app, '_emblem', None)
    try:
        if old is not None and old.window.winfo_exists():
            old.window.destroy()
    except (tk.TclError, AttributeError):
        pass
    try:                                   # the impact frame behind the emblem, plus a screen effect for the big ones
        from .fx import play as play_fx, GOLD as FX_GOLD
        if feeling in FEELINGS:
            sw = app.root.winfo_screenwidth()
            play_fx(app, 'burst', sw - W / 2 - MARGIN, MARGIN + H / 2, scale=0.8,
                    color=RED if FEELINGS[feeling][2] == RED else INK)
            if feeling == 'threatening':
                play_fx(app, 'cut', color=RED)
            elif feeling == 'annoyed':
                play_fx(app, 'focus')
            elif feeling in ('fond', 'proud'):
                play_fx(app, 'sparkle')
            elif feeling == 'focus_done':
                play_fx(app, 'excalibur', word='كفو!' if app.settings.get('app_language') == 'ar' else 'WELL DONE!')
    except Exception:
        pass
    try:
        app._emblem = Emblem(app, feeling, line)
        mood = getattr(app, 'mood', None)
        if mood is not None and feeling in FEELINGS:
            mood.history_len = len(app.history)
            mood.react(FEELINGS[feeling][3], 2.6)
    except tk.TclError as error:
        print('feeling pop-up failed:', error)
