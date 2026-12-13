"""Saber's comic / manga look, NIGHT INK: a manga page read in the dark (near-black page, bone-white ink, one red).

Names keep their roles: PAPER* = the page (now dark), INK = lines and text (now bone white), ON_INK = text on an INK fill
(now dark). Paper originals are in backup-before-night-ink/.

Shared by every window so the app looks like one printed page: inked panels with a red offset,
halftone dot shading, red brush slashes, bold italic titles and square inked buttons.
"""
import math

PAPER = '#0b0b0f'        # page background
PAPER_HI = '#15151c'     # cards, inputs, buttons
PAPER_LO = '#1f1f29'     # pressed / subtle fills
INK = '#f2ede4'          # lines and text
INK_SOFT = '#c9c4bc'
MUTED = '#8b8792'        # hints
RED = '#ff2a3c'          # the one accent
RED_DEEP = '#b3121f'
DOT = '#32323f'          # halftone dots
ON_INK = '#07070a'       # text on black
ON_RED = '#fff7f2'

TITLE = ('Segoe UI Black', 24, 'italic')
HEAD = ('Bahnschrift SemiBold', 13)
LABEL = ('Bahnschrift SemiBold', 9)
BODY = ('Segoe UI', 11)
BUBBLE = ('Segoe UI Semibold', 11)
SMALL = ('Segoe UI', 9)
MONO = ('Consolas', 10)


def _rgb(color):
    color = color.lstrip('#')
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def halftone(c, x0, y0, x1, y1, step=8, rmax=1.9, color=DOT, origin='se', tags='halftone', bg=PAPER, extra=()):
    """Comic dot shading that fades away from one corner (origin: 'se', 'sw', 'ne', 'nw' or 'all').

    Rendered once into a single image (not thousands of canvas ovals), so animation and window
    moves stay smooth. `bg` must match what's under it; `extra` adds more dot layers
    as (step, rmax, color, origin) tuples onto the same image.
    """
    import tkinter as tk
    w, h = int(max(1, x1 - x0)), int(max(1, y1 - y0))
    back = _rgb(bg)
    px = bytearray(bytes(back) * (w * h))
    for step_, rmax_, color_, origin_ in ((step, rmax, color, origin),) + tuple(extra):
        ink = _rgb(color_)
        ox = w if 'e' in origin_ else 0
        oy = h if 's' in origin_ else 0
        reach = math.hypot(w, h) * 0.75
        row, y = 0, step_ / 2
        while y < h:
            x = step_ / 2 + (step_ / 2 if row % 2 else 0)
            while x < w:
                r = rmax_ * 0.55 if origin_ == 'all' else rmax_ * max(0.0, 1 - math.hypot(x - ox, y - oy) / reach)
                if r > 0.35:
                    for py in range(int(y - r - 1), int(y + r + 2)):
                        if not 0 <= py < h:
                            continue
                        for qx in range(int(x - r - 1), int(x + r + 2)):
                            if not 0 <= qx < w:
                                continue
                            a = min(1.0, max(0.0, r + 0.5 - math.hypot(qx + 0.5 - x, py + 0.5 - y)))
                            if a > 0:
                                i = (py * w + qx) * 3
                                for k in range(3):
                                    px[i + k] = int(px[i + k] + (ink[k] - px[i + k]) * a)
                x += step_
            y += step_ * 0.866
            row += 1
    image = tk.PhotoImage(master=c, data=b'P6\n%d %d\n255\n' % (w, h) + bytes(px), format='PPM')
    keep = getattr(c, '_halftone_images', [])
    c._halftone_images = (keep + [image])[-12:]
    return c.create_image(x0, y0, image=image, anchor='nw', tags=tags)


def slash(c, x, y, length=46, thickness=9, color=RED, angle=-28, tags='slash'):
    """A tapered red brush stroke."""
    a = math.radians(angle)
    dx, dy = math.cos(a), math.sin(a)
    nx, ny = -dy, dx
    tip = 0.5
    points = [x, y,
              x + dx * length * 0.15 + nx * thickness / 2, y + dy * length * 0.15 + ny * thickness / 2,
              x + dx * length + nx * thickness * tip / 2, y + dy * length + ny * thickness * tip / 2,
              x + dx * length * 1.08, y + dy * length * 1.08,
              x + dx * length - nx * thickness * tip / 2, y + dy * length - ny * thickness * tip / 2,
              x + dx * length * 0.15 - nx * thickness / 2, y + dy * length * 0.15 - ny * thickness / 2]
    return c.create_polygon(points, fill=color, outline='', smooth=True, tags=tags)


def slashes(c, x, y, count=3, gap=11, length=40, color=RED, angle=-28, tags='slash'):
    for i in range(count):
        slash(c, x + i * gap, y + i * 2, length - i * 6, 8 - i * 1.5, color, angle, tags)


def inked_box(c, x0, y0, x1, y1, fill=PAPER_HI, shadow=None, width=2, offset=6, tags='box'):
    """Panel with an ink border; optional solid offset shadow (red by default in panels)."""
    if shadow:
        c.create_rectangle(x0 + offset, y0 + offset, x1 + offset, y1 + offset, fill=shadow, outline='', tags=tags)
    return c.create_rectangle(x0, y0, x1, y1, fill=fill, outline=INK, width=width, tags=tags)


def parallelogram(c, x, y, w, h, color=RED, lean=10, tags='mark'):
    return c.create_polygon(x + lean, y, x + w + lean, y, x + w, y + h, x, y + h, fill=color, outline='', tags=tags)


def tk_button(tk, parent, text, command, accent=False, **kwargs):
    """Square inked button: paper with black outline, or solid red for the main action."""
    return tk.Button(parent, text=text, command=command, bg=RED if accent else PAPER_HI,
                     fg=ON_RED if accent else INK, activebackground=INK, activeforeground=ON_INK,
                     disabledforeground='#55525c', relief='flat', bd=0, padx=12, pady=5,
                     highlightthickness=2, highlightbackground=RED_DEEP if accent else INK, highlightcolor=RED,
                     font=('Bahnschrift SemiBold', 10), cursor='hand2', **kwargs)
