"""The two small helpers Tools borrows from Saber's main window."""
import tkinter as tk

_CHECK_IMAGES = {}


def _seg(px, py, ax, ay, bx, by):
    import math
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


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
