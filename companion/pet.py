"""Desktop-pet mini mode: the user's chibi Saber walks on the taskbar, can be grabbed and thrown (gravity,
bounces, landing hop), reacts to what Saber is doing, and talks through a small cloud chat bubble.

Frames come from animations/pet/*.npz (cut out of the user's own animation previews): a 256-colour
palette of premultiplied BGRA plus palette indices per frame.
"""
from .user import USER_NAME, USER_AR, DISCORD_NAME
import ctypes
import json
import random
import time
import tkinter as tk
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / 'animations' / 'pet'
KEY = '#010203'                      # transparent colour of the pet/cloud windows
KEY_RGB = (1, 2, 3)
EDGE_RGB = (30, 26, 34)              # half-transparent edge pixels are blended onto this dark tone (matches her outline)
GRAVITY, BOUNCE, FRICTION = 2600.0, 0.35, 0.86
LOOPING = {'idle', 'walk', 'thinking', 'typing', 'reading', 'sleep', 'wave', 'confused'}
user32 = ctypes.windll.user32


def work_area(x, y):
    """Usable desktop (above the taskbar) of the monitor at (x, y)."""
    from ctypes import wintypes as W
    class MONITORINFO(ctypes.Structure):
        _fields_ = [('cbSize', W.DWORD), ('rcMonitor', W.RECT), ('rcWork', W.RECT), ('dwFlags', W.DWORD)]
    user32.MonitorFromPoint.restype = ctypes.c_void_p
    user32.MonitorFromPoint.argtypes = [W.POINT, W.DWORD]
    user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    info = MONITORINFO(); info.cbSize = ctypes.sizeof(MONITORINFO)
    monitor = user32.MonitorFromPoint(W.POINT(int(x), int(y)), 2)
    if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        r = info.rcWork
        return r.left, r.top, r.right, r.bottom
    return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


class Sprites:
    """Loads animations lazily and turns frames into Tk images (PPM over the transparent key colour)."""
    def __init__(self, scale=1.0):
        meta = json.loads((PACK / 'pet.json').read_text(encoding='utf-8'))
        self.base_w, self.base_h = meta['size']
        self.fps = meta.get('fps', 12)
        self.counts = meta['animations']
        self.cache = {}
        self.set_scale(scale)

    def set_scale(self, scale):
        """Her on-screen size (0.6x-1.6x). Frames are rebuilt at the new size on next use."""
        self.scale = max(0.6, min(1.6, float(scale or 1.0)))
        self.w, self.h = max(1, round(self.base_w * self.scale)), max(1, round(self.base_h * self.scale))
        self.cache = {}

    def frames(self, name, flip=False):
        key = (name, flip)
        if key not in self.cache:
            if len(self.cache) > 8:                      # keep memory small: drop the oldest animation
                self.cache.pop(next(iter(self.cache)))
            data = np.load(clip_file(name))
            palette, indices = data['palette'], data['frames']
            alpha = palette[:, 3:4].astype(np.float32) / 255.0
            rgb = palette[:, [2, 1, 0]].astype(np.float32)          # premultiplied BGRA -> premultiplied RGB
            edge = np.array(EDGE_RGB, np.float32)
            colours = np.where(alpha >= 0.5, rgb + edge * (1 - alpha), rgb + edge * (1 - alpha))
            colours = colours.clip(0, 255).astype(np.uint8)
            colours[(palette[:, 3] < 110)] = KEY_RGB                # mostly-transparent -> see-through
            images = []
            rows = (np.arange(self.h) * self.base_h / self.h).astype(int)
            cols = (np.arange(self.w) * self.base_w / self.w).astype(int)
            for frame in indices:
                if self.scale != 1.0:
                    frame = frame[rows][:, cols]
                if flip:
                    frame = frame[:, ::-1]
                pixels = colours[frame]
                header = f'P6 {self.w} {self.h} 255 '.encode()
                images.append(tk.PhotoImage(data=header + pixels.tobytes(), format='ppm'))
            self.cache[key] = images
        return self.cache[key]


def _png(rgba):
    """Minimal PNG encoder (RGBA, no extra libraries) so Tk shows soft edges with real transparency."""
    import struct, zlib
    h, w = rgba.shape[:2]
    raw = b''.join(b'\x00' + rgba[y].tobytes() for y in range(h))
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 1)) + chunk(b'IEND', b''))


def _resize(img, w, h):
    """Bilinear resize of a float image (H, W, C)."""
    sh, sw = img.shape[:2]
    ys = np.clip((np.arange(h) + 0.5) * sh / h - 0.5, 0, sh - 1)
    xs = np.clip((np.arange(w) + 0.5) * sw / w - 0.5, 0, sw - 1)
    y0, x0 = ys.astype(int), xs.astype(int)
    y1, x1 = np.minimum(y0 + 1, sh - 1), np.minimum(x0 + 1, sw - 1)
    fy, fx = (ys - y0)[:, None, None], (xs - x0)[None, :, None]
    top = img[y0][:, x0] * (1 - fx) + img[y0][:, x1] * fx
    bottom = img[y1][:, x0] * (1 - fx) + img[y1][:, x1] * fx
    return top * (1 - fy) + bottom * fy


_ART = {}
HD = PACK / 'hd'      # full-colour, sharpened frames for the main window (no 256-colour palette)


def _hd_frames(name, height):
    """HD frames, never stretched above their real size (that is what made her look soft)."""
    import base64
    if len(_ART) > 6:
        _ART.pop(next(iter(_ART)))
    meta = json.loads((HD / 'hd.json').read_text(encoding='utf-8'))
    base_w, base_h = meta['size']
    height = min(int(height), base_h)
    width = max(1, round(base_w * height / base_h))
    try:
        from .ui import crumb
    except Exception:
        crumb = lambda *a: None
    crumb('hd frames', name, height)
    frames = np.cumsum(np.load(HD / f'{name}.d.npz')['delta'], axis=0, dtype=np.uint8)   # stored as differences
    images = []
    for frame in frames:
        if height != base_h:
            prem = frame.astype(np.float32)
            prem[..., :3] *= prem[..., 3:4] / 255.0
            small = _resize(prem, width, height)
            alpha = small[..., 3:4]
            rgb = np.where(alpha > 0, small[..., :3] * 255.0 / np.maximum(alpha, 1e-3), 0)
            frame = np.dstack([rgb, alpha]).clip(0, 255).astype(np.uint8)
        images.append(tk.PhotoImage(data=base64.b64encode(_png(frame)).decode('ascii')))
    crumb('hd frames ready', name, len(images))
    return images


def clip_file(name):
    """The clip's frames, or the idle clip when that animation file is missing (restored from a partial backup)."""
    path = PACK / f'{name}.npz'
    return path if path.is_file() else PACK / 'idle.npz'


def art_frames(name, height):
    """Frames for the main window's character area: smooth edges, real transparency, any height."""
    import base64
    key = (name, int(height))
    if key not in _ART and (HD / 'hd.json').is_file() and (HD / f'{name}.d.npz').is_file():
        try:
            _ART[key] = _hd_frames(name, height)
        except Exception as error:
            print('HD frames unavailable:', error)
    if key in _ART:
        _ART[key] = _ART.pop(key)       # most recently used goes last, so eviction never takes the frames on screen
    if key not in _ART:
        if len(_ART) > 6:
            _ART.pop(next(iter(_ART)))
        meta = json.loads((PACK / 'pet.json').read_text(encoding='utf-8'))
        base_w, base_h = meta['size']
        width = max(1, round(base_w * height / base_h))
        data = np.load(clip_file(name))
        palette = data['palette'].astype(np.float32)[:, [2, 1, 0, 3]]      # premultiplied RGBA
        images = []
        for frame in data['frames']:
            small = _resize(palette[frame], width, int(height))
            alpha = small[..., 3:4]
            rgb = np.where(alpha > 0, small[..., :3] * 255.0 / np.maximum(alpha, 1e-3), 0)
            rgba = np.dstack([rgb, alpha]).clip(0, 255).astype(np.uint8)
            images.append(tk.PhotoImage(data=base64.b64encode(_png(rgba)).decode('ascii')))
        _ART[key] = images
    return _ART[key]


class Pet:
    def __init__(self, app, on_click, on_double):
        self.app = app
        self.sprites = Sprites(app.settings.get('pet_scale', 1.0))
        self.on_click, self.on_double = on_click, on_double
        win = self.window = tk.Toplevel(app.root)
        win.title('Saber Companion · Pet')
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        win.attributes('-transparentcolor', KEY)
        win.configure(bg=KEY)
        self.label = tk.Label(win, bg=KEY, bd=0, highlightthickness=0, cursor='hand2')
        self.label.pack()
        for widget in (win, self.label):
            widget.bind('<ButtonPress-1>', self.press)
            widget.bind('<B1-Motion>', self.drag)
            widget.bind('<ButtonRelease-1>', self.release)
            widget.bind('<Double-Button-1>', self.double)
            widget.bind('<Control-MouseWheel>', self.resize)
        # right-click: hide / show her bubble. Bound once: a Toplevel binding also fires for its label,
        # so binding both toggled it twice (hidden, then straight back).
        self.label.bind('<Button-3>', self.right_click)
        self.last_right = 0.0
        position = app.settings.get('pet_position')
        left, top, right, bottom = work_area(*(position or (user32.GetSystemMetrics(0) - 300, 200)))
        self.x = float(position[0]) if position else right - self.sprites.w - 120
        self.y = float(bottom - self.sprites.h) if not position else float(position[1])
        self.vx = self.vy = 0.0
        self.held = False
        self.drag_from = None
        self.trail = []
        self.facing_left = False
        self.anim, self.frame, self.anim_until, self.next_frame = 'hop', 0, time.monotonic() + 1.2, 0.0
        self.walk_to = None
        self.next_idea = time.monotonic() + random.uniform(6, 12)
        self.last_touch = time.monotonic()
        self.sleeping = False
        self.override = None          # (name, until) set by Saber's own state (thinking, celebrate…)
        self.visible = False
        self.last_tick = time.monotonic()
        self.bars = None              # sound bars behind her (vibe mode), made the first time something plays
        self.vibe_line = -1e9
        self.vibe_reward = 0.0
        self.tick()

    def right_click(self, _event=None):
        now = time.monotonic()
        if now - self.last_right < 0.25:
            return 'break'
        self.last_right = now
        self.on_click()
        return 'break'

    # ---------- reactions from the app ----------
    def react(self, name, seconds=2.5):
        if name not in self.sprites.counts:
            return
        self.wake_up()
        self.override = (name, time.monotonic() + seconds)

    def wake_up(self):
        mood = getattr(self.app, 'mood', None)
        if mood is not None:
            mood.touch()
        if self.sleeping:
            self.sleeping = False
            self.play('wake', 2.0)
        self.last_touch = time.monotonic()

    def play(self, name, seconds=None):
        if self.anim != name:
            self.anim, self.frame = name, 0
        self.anim_until = time.monotonic() + seconds if seconds else 0

    # ---------- mouse ----------
    def press(self, event):
        self.held = True
        mood = getattr(self.app, 'mood', None)
        if mood is not None and mood.asleep:
            mood.touch('poke')           # woken by hand: she says something sleepy
            self.woke_by_press = True
        self.wake_up()
        self.drag_from = (event.x_root - self.x, event.y_root - self.y, event.x_root, event.y_root, time.monotonic())
        self.trail = [(time.monotonic(), event.x_root, event.y_root)]
        self.vx = self.vy = 0.0
        self.walk_to = None
        self.moved = False
        self.play('surprised')

    def drag(self, event):
        if not self.held:
            return
        dx, dy, sx, sy, _ = self.drag_from
        if abs(event.x_root - sx) + abs(event.y_root - sy) > 4:
            self.moved = True
        self.x, self.y = event.x_root - dx, event.y_root - dy
        now = time.monotonic()
        self.trail = [p for p in self.trail if now - p[0] < 0.12] + [(now, event.x_root, event.y_root)]
        speed = abs(self.trail[-1][1] - self.trail[0][1]) + abs(self.trail[-1][2] - self.trail[0][2])
        # held still for a while -> confused; shaken around -> surprised
        if speed > 40:
            self.play('surprised'); self.still_since = now
        elif now - getattr(self, 'still_since', now) > 1.2:
            self.play('confused')
        if abs(self.trail[-1][1] - self.trail[0][1]) > 6:
            self.facing_left = self.trail[-1][1] < self.trail[0][1]

    def resize(self, event):
        """Ctrl + mouse wheel over her: bigger / smaller (feet stay on the same spot)."""
        old_w, old_h = self.sprites.w, self.sprites.h
        self.sprites.set_scale(self.sprites.scale + (0.1 if event.delta > 0 else -0.1))
        self.x += (old_w - self.sprites.w) / 2
        self.y += old_h - self.sprites.h
        self.frame = 0
        self.app.settings['pet_scale'] = round(self.sprites.scale, 2)
        self.next_frame = 0.0

    def double(self, _event):
        """Double-clicks count as more pokes (the full chat opens from the ⤢ icon on her bubble)."""
        return

    def release(self, event):
        if not self.held:
            return
        self.held = False
        if getattr(self, 'ignore_release', False):
            self.ignore_release = False
            return
        mood = getattr(self.app, 'mood', None)
        woke = getattr(self, 'woke_by_press', False)
        self.woke_by_press = False
        if not getattr(self, 'moved', False):
            if not woke:
                kind, count = mood.poke('poke') if mood is not None else ('poke', 1)
                from .fx import play as play_fx, RED as FX_RED
                cx, cy = self.x + self.sprites.w / 2, self.y + self.sprites.h * 0.4
                if kind == 'poke':
                    play_fx(self.app, 'burst', cx, cy, scale=0.75)
                else:                                   # spammed: she snaps
                    play_fx(self.app, 'burst', cx, cy, color=FX_RED, word='!?' if count < 6 else 'TCH!')
                    if count >= 6:
                        play_fx(self.app, 'focus', cx, cy)
                self.play('wave' if kind == 'poke' else ('surprised' if count < 6 else 'confused'), 1.4)
            return
        if len(self.trail) >= 2:
            (t0, x0, y0), (t1, x1, y1) = self.trail[0], self.trail[-1]
            dt = max(t1 - t0, 0.016)
            self.vx = max(-2200, min(2200, (x1 - x0) / dt))
            self.vy = max(-2200, min(2200, (y1 - y0) / dt))
        self.app.settings['pet_position'] = [int(self.x), int(self.y)]
        if mood is not None and not woke and abs(self.vx) + abs(self.vy) < 900 and random.random() < 0.5:
            mood.poke('grab')

    # ---------- main loop: physics + behaviour + animation ----------
    def tick(self):
        try:
            now = time.monotonic()
            dt = min(0.05, now - self.last_tick)
            self.last_tick = now
            if self.visible:
                self.physics(dt, now)
                self.behave(now)
                self.animate(now)
                self.vibe_bars(now)
            self.window.after(16, self.tick)
        except tk.TclError:
            pass

    def physics(self, dt, now):
        w, h = self.sprites.w, self.sprites.h
        left, top, right, bottom = work_area(self.x + w / 2, self.y + h / 2)
        if self.held:
            return
        floor = bottom - h
        on_ground = self.y >= floor - 0.5 and abs(self.vy) < 1
        if not on_ground:
            self.vy += GRAVITY * dt
            self.x += self.vx * dt
            self.y += self.vy * dt
            if self.anim not in ('surprised', 'hop'):
                self.play('surprised')
        elif self.walk_to is not None:
            step = 75 * dt * (1 if self.walk_to > self.x else -1)
            if abs(self.walk_to - self.x) <= abs(step):
                self.x, self.walk_to = self.walk_to, None
                self.play('idle')
            else:
                self.x += step
                self.facing_left = step < 0
                self.play('walk')
        elif abs(self.vx) > 5:
            self.x += self.vx * dt
            self.vx *= FRICTION
        # walls and floor
        if self.x < left:
            self.x, self.vx = left, abs(self.vx) * BOUNCE
        elif self.x > right - w:
            self.x, self.vx = right - w, -abs(self.vx) * BOUNCE
        if self.y < top:
            self.y, self.vy = top, abs(self.vy) * BOUNCE
        if self.y > floor:
            impact = self.vy
            self.y = floor
            if impact > 900:
                self.vy = -impact * BOUNCE          # a little bounce after a hard throw
                self.play('hop', 0.9)
                from .fx import play as play_fx
                play_fx(self.app, 'burst', self.x + self.sprites.w / 2, self.y + self.sprites.h * 0.9, word='THUD', scale=0.9)
                mood = getattr(self.app, 'mood', None)
                if mood is not None and impact > 1300 and not self.held:
                    mood.poke('throw')
            else:
                if impact > 200 and self.anim != 'hop':
                    self.play('hop', 0.9)          # land with a hop
                elif self.anim == 'surprised':
                    self.play('idle')
                self.vy = 0.0
                self.app.settings['pet_position'] = [int(self.x), int(self.y)]

    def behave(self, now):
        if self.held:
            return
        if self.anim_until:
            if self.anim_until > now:
                return
            self.anim_until = 0
            self.play('idle')
        if self.override and self.override[1] > now:
            self.play(self.override[0])
            return
        self.override = None
        app = self.app
        if getattr(app, 'busy', False):
            last = next((m.get('content', '') for m in reversed(app.history) if m.get('role') == 'user'), '')
            self.play('typing' if last.lstrip().startswith('5') else 'thinking')
            self.busy_pose, self.last_touch = True, now
            return
        if getattr(app, 'listening', False):
            self.play('reading')
            self.busy_pose, self.last_touch = True, now
            return
        if getattr(self, 'busy_pose', False):
            self.busy_pose = False
            self.play('idle')
        if self.walk_to is not None or abs(self.vy) > 1 or self.anim in ('surprised', 'hop'):
            return
        mood = getattr(app, 'mood', None)
        state = mood.state if mood is not None else ('sleepy' if now - self.last_touch > 150 else 'calm')
        if state in ('sleepy', 'tired'):
            self.sleeping = True
            self.play('sleep')
            return
        if self.sleeping:                  # her mood woke up (you talked to her / she spoke)
            self.sleeping = False
            self.play('wake', 2.0)
            return
        if mood is not None and mood.is_reaction() and state != 'waking':
            name = mood.anim()
            if name in self.sprites.counts and self.anim != name:
                self.play(name, max(0.8, (mood.flash[1] if mood.flash else now + 1.5) - now))
                return
        vibe = getattr(app, 'vibe', None)
        if vibe is not None and vibe.active and self.walk_to is None:
            # music is playing: she stays by her sound bars, calm, instead of wandering off
            if mood is not None:
                mood.last_seen = now                      # music keeps her awake
                if now - self.vibe_reward > 6:
                    self.vibe_reward = now
                    mood.change(happy=0.8, bored=-3.0)
                if now - vibe.since > 25 and now - self.vibe_line > 1200:
                    self.vibe_line = now
                    mood.say('vibe')
            if now >= self.next_idea:
                self.next_idea = now + random.uniform(4.0, 8.0)
                self.play('idle')
            return
        if now >= self.next_idea:
            bored = state == 'bored'
            self.next_idea = now + (random.uniform(10, 20) if bored else random.uniform(7, 16))
            weights = [2, 6, 0, 2, 2, 1] if bored else [5, 4, 1, 1, 1, 0]   # bored: wanders less, fidgets more
            choice = random.choices(['walk', 'idle', 'wave', 'reading', 'thinking', 'confused'], weights)[0]
            if choice == 'walk' and getattr(getattr(app, 'chest', None), 'on', False):
                self.play('idle')                     # chest mode: she stays put so her counter doesn't wander
            elif choice == 'walk':
                left, top, right, bottom = work_area(self.x, self.y)
                self.walk_to = max(left, min(right - self.sprites.w, self.x + random.choice((-1, 1)) * random.uniform(120, 380)))
            elif choice != 'idle':
                self.play(choice, random.uniform(2.5, 5))
            else:
                self.play('idle')

    def animate(self, now):
        if now >= self.next_frame:
            self.next_frame = now + 1.0 / self.sprites.fps
            frames = self.sprites.frames(self.anim, self.facing_left)
            self.frame = (self.frame + 1) % len(frames)
            self.label.configure(image=frames[self.frame])
        self.window.geometry(f'+{int(self.x)}+{int(self.y)}')

    def vibe_bars(self, now):
        """Sound bars behind her while anything plays; hidden while she is held, asleep or walking."""
        vibe = getattr(self.app, 'vibe', None)
        calm = not self.held and not self.sleeping and self.walk_to is None and abs(self.vy) < 1
        if vibe is None or (not vibe.sound and self.bars is None):
            return
        try:
            if self.bars is None:
                from .vibe import Bars
                self.bars = Bars(self.app.root)
            if calm:
                self.bars.step(vibe, self.x, self.y, self.sprites.w, self.sprites.h, self.window, now)
            else:
                self.bars.hide()
        except Exception as error:
            print('sound bars unavailable:', error)
            self.bars = None
            vibe.sound = False

    def show(self):
        self.visible = True
        self.window.deiconify()
        self.play('hop', 1.0)

    def hide(self):
        self.visible = False
        self.window.withdraw()
        if self.bars is not None:
            self.bars.hide()


# Chat layout is separate from pet physics and animation.
from .pet_chat import CloudChat


class PetMini:
    """Drop-in replacement for MiniCompanion (same attributes the main window uses)."""
    def __init__(self, app):
        self.app = app
        self.cloud = CloudChat(app)
        self.pet = Pet(app, on_click=self.toggle_cloud, on_double=self.open_full)
        if getattr(app, 'vibe', None) is None:
            try:   # sound bars behind her while anything plays; she tells music from talking
                from .vibe import Vibe
                app.vibe = Vibe(app)
            except Exception as error:
                app.vibe = None
                print('vibe mode unavailable:', error)
        self.window = self.pet.window
        self.entry = self.cloud.entry
        self.visible = False
        self.cloud_wanted = bool(app.settings.get('pet_bubble', True))   # remembered between runs
        self.pet.window.withdraw()
        self.cloud.window.withdraw()

    def toggle_cloud(self):
        if self.cloud_wanted and not getattr(self.cloud, 'visible', True):
            self.cloud_wanted = False            # hidden by chest mode: this right-click should open it
        self.cloud_wanted = not self.cloud_wanted
        self.app.settings['pet_bubble'] = self.cloud_wanted
        (self.cloud.show if self.cloud_wanted else self.cloud.hide)()
        if self.cloud_wanted and self.visible:
            try:
                self.cloud.update(self.pet)          # place it by her right away, not where it was last time
            except Exception as error:
                print('bubble place failed:', error)

    def open_full(self):
        self.app.show()

    def react(self, name, seconds=2.5):
        self.pet.react(name, seconds)

    def cloud_error(self, error):
        """Log a bubble failure once (data/pet-debug.log) so it can be fixed properly."""
        text = repr(error)
        if text == getattr(self, '_cloud_error', None):
            return
        self._cloud_error = text
        try:
            import traceback
            from .backend import DATA
            with open(DATA / 'pet-debug.log', 'a', encoding='utf-8') as log:
                log.write(time.strftime('%Y-%m-%d %H:%M:%S ') + 'bubble update failed:\n' + traceback.format_exc() + '\n')
        except Exception:
            pass

    def chest_quiet(self):
        return bool(getattr(getattr(self.app, 'chest', None), 'on', False))

    def show(self):
        self.visible = True
        self.pet.show()
        if self.cloud_wanted and not self.chest_quiet():
            self.cloud.show()

    def hide(self):
        self.visible = False
        self.pet.hide()
        self.cloud.hide()
        self.cloud.chip_update(self.pet, False)

    def update(self):
        if self.visible:
            if self.cloud_wanted and getattr(self.cloud, 'visible', True):
                # follow her whenever the bubble is open (chest mode only hides it at the start;
                # if you right-click it open during chest mode it must still sit by her head)
                try:
                    self.cloud.update(self.pet)
                except Exception as error:
                    # whatever broke in the text/icons, the bubble must still sit by her head
                    self.cloud_error(error)
                    try:
                        self.cloud.place(self.pet)
                    except Exception:
                        pass
            self.cloud.chip_update(self.pet, False)   # no "..." chip: right-click Saber brings the bubble back
