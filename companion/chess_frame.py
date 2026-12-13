"""Chess board frame: a neon box the user drags exactly over a chess.com board. Saber reads and plays only inside it.

The frame is drawn in a margin AROUND the board, so nothing Saber draws ever covers a square
(the board pixels and clicks pass straight through the transparent middle)."""
from .user import USER_NAME, USER_AR, DISCORD_NAME
import tkinter as tk

CLEAR = '#010203'
BLUE, CRIMSON, GOLD, INK = '#1f1f29', '#ff2a3c', '#15151c', '#f2ede4'
MONO = 'Bahnschrift'
TAB = 50      # control bar (buttons + status line) above the board
FOOT = 4      # thin border below the board, so the frame fits even at the bottom of the screen
M = 10        # side margins hold the border and resize grips, never over a square


class ChessFrame:
    def __init__(self, app):
        self.app = app
        x, y, size = self.region()
        win = self.window = tk.Toplevel(app.root)
        win.title('Saber Companion · Chess board')
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        win.attributes('-transparentcolor', CLEAR)
        win.configure(bg=CLEAR)
        win.geometry(f'{size + 2 * M}x{size + TAB + FOOT}+{x - M}+{y - TAB}')
        c = self.canvas = tk.Canvas(win, bg=CLEAR, highlightthickness=0)
        c.pack(fill='both', expand=True)
        c.bind('<Configure>', lambda e: self.draw())
        self.status = 'Put me roughly over the board and press FIT: I snap to it. Corners, +/\u2212 and the wheel resize too.'
        self.drag = None
        c.tag_bind('tab', '<Button-1>', self.start_move)
        c.tag_bind('tab', '<B1-Motion>', self.move)
        c.tag_bind('tab', '<ButtonRelease-1>', lambda e: self.save())
        for corner in ('nw', 'ne', 'sw', 'se'):
            c.tag_bind('grip_' + corner, '<Button-1>', lambda e, k=corner: self.start_resize(e, k))
            c.tag_bind('grip_' + corner, '<B1-Motion>', self.resize)
            c.tag_bind('grip_' + corner, '<ButtonRelease-1>', lambda e: self.save())
            c.tag_bind('grip_' + corner, '<Enter>', lambda e, k=corner: c.configure(cursor='size_nw_se' if k in ('nw', 'se') else 'size_ne_sw'))
            c.tag_bind('grip_' + corner, '<Leave>', lambda e: c.configure(cursor=''))
        c.tag_bind('fit', '<Button-1>', lambda e: self.auto_fit())
        c.tag_bind('bigger', '<Button-1>', lambda e: self.nudge(8))
        c.tag_bind('smaller', '<Button-1>', lambda e: self.nudge(-8))
        # canvas items cannot take wheel events, so listen on the canvas and only react over the top bar
        c.bind('<MouseWheel>', lambda e: self.nudge(4 if e.delta > 0 else -4) if e.y < TAB else None)
        win.bind('<Key-plus>', lambda e: self.nudge(2)); win.bind('<Key-equal>', lambda e: self.nudge(2))
        win.bind('<Key-minus>', lambda e: self.nudge(-2))
        c.tag_bind('close', '<Button-1>', lambda e: app.toggle_chess_frame(False))
        c.tag_bind('colour', '<Button-1>', lambda e: self.flip_colour())
        c.tag_bind('play', '<Button-1>', lambda e: self.toggle_play())
        for tag, cursor in (('tab', 'fleur'), ('close', 'hand2'), ('colour', 'hand2'), ('play', 'hand2'), ('bigger', 'hand2'), ('smaller', 'hand2'), ('fit', 'hand2')):
            c.tag_bind(tag, '<Enter>', lambda e, cur=cursor: c.configure(cursor=cur))
            c.tag_bind(tag, '<Leave>', lambda e: c.configure(cursor=''))

    def region(self):
        x, y, size = (self.app.settings.get('chess_region') or [500, 200, 560, 560])[:3]
        return int(x), int(y), int(size)

    def board_region(self):
        """[x, y, size] of the board in desktop pixels (the transparent middle)."""
        win = self.window
        size = win.winfo_width() - 2 * M
        return [win.winfo_rootx() + M, win.winfo_rooty() + TAB, size]

    def playing(self):
        player = getattr(self.app, 'chess_player', None)
        return bool(player and player.running())

    def draw(self):
        c = self.canvas
        c.delete('all')
        w, h = c.winfo_width(), c.winfo_height()
        if w < 40:
            return
        size = w - 2 * M
        top, bottom = TAB, TAB + size
        white = self.app.settings.get('chess_colour', 'white') == 'white'
        playing = self.playing()
        row = 26
        # row 1: title (drag handle) + buttons
        c.create_polygon(0, 0, 214, 0, 226, row, 0, row, fill=INK, outline=GOLD, tags='tab')
        c.create_text(10, row // 2, text='\u265E SABER // CHESS BOARD', anchor='w', fill=GOLD, font=('Bahnschrift SemiBold', 10), tags='tab')
        buttons = [('\u2715', 'close', 28, CRIMSON, INK),
                   ('\u25A0 STOP' if playing else '\u25B6 PLAY', 'play', 70, CRIMSON if playing else GOLD, CRIMSON if playing else INK),
                   ('I AM \u2659 WHITE' if white else 'I AM \u265F BLACK', 'colour', 92, BLUE, INK),
                   ('\u29C9 FIT', 'fit', 52, GOLD, INK),
                   ('+', 'bigger', 24, GOLD, INK), ('\u2212', 'smaller', 24, GOLD, INK)]
        x = w
        for label, tag, width, colour, fill in buttons:
            x -= width + 3
            c.create_rectangle(x, 0, x + width, row, fill=fill, outline=colour, tags=tag)
            c.create_text(x + width // 2, row // 2, text=label, fill=INK if fill != INK else colour, font=('Bahnschrift SemiBold', 9), tags=tag)
        # row 2: status line (also a drag handle)
        c.create_rectangle(0, row + 3, w - 1, TAB - 4, fill=INK, outline='#ff2a3c', tags='tab')
        c.create_text(8, (row + TAB) // 2, text=self.status[:110], anchor='w', fill=GOLD if playing else BLUE,
                      font=('Bahnschrift SemiBold', 9), tags='tab')
        # border in the margins, outside the board
        c.create_rectangle(M - 2, top - 2, w - M + 1, bottom + 1, outline='#ff2a3c')
        arm = 30
        for (px, py, dx, dy, col) in ((M - 2, top - 2, 1, 1, GOLD), (w - M + 1, top - 2, -1, 1, CRIMSON),
                                       (M - 2, bottom + 1, 1, -1, CRIMSON), (w - M + 1, bottom + 1, -1, -1, GOLD)):
            c.create_line(px, py + dy * arm, px, py, px + dx * arm, py, fill=col, width=2)
        for i in range(9):   # rank ticks in the left margin
            yy = top + round(i * size / 8)
            c.create_line(0, yy, M - 3, yy, fill=GOLD if i in (0, 8) else BLUE)
        # resize grips: tabs in the side margins at all four corners
        g = 34
        for tag, gx, gy, col in (('grip_nw', 0, top, GOLD), ('grip_ne', w - M + 3, top, GOLD),
                                 ('grip_sw', 0, bottom - g, CRIMSON), ('grip_se', w - M + 3, bottom - g, CRIMSON)):
            c.create_rectangle(gx, gy, gx + M - 3, gy + g, fill=col, outline='', tags=tag)

    def set_status(self, text):
        def apply():
            self.status = text
            try:
                self.draw()
            except tk.TclError:
                pass
        from .uithread import post
        post(apply)                 # set_status is called from the autoplay thread

    def flip_colour(self):
        if self.playing():
            self.set_status('Stop the game first to change colour.')
            return
        s = self.app.settings
        s['chess_colour'] = 'black' if s.get('chess_colour', 'white') == 'white' else 'white'
        self.save()
        self.draw()

    def toggle_play(self):
        player = getattr(self.app, 'chess_player', None)
        if player and player.running():
            player.stop()
            self.set_status('Stopped. Press PLAY to start a new game from move 1.')
            return
        self.auto_fit(quiet=True)
        self.save()
        from .chess_autoplay import ChessPlayer
        self.app.chess_player = ChessPlayer(self.app, self)
        self.app.chess_player.start()
        self.draw()

    def auto_fit(self, quiet=False):
        """Find the chess board's real edges around the frame and snap to them."""
        from .chess_autoplay import grab
        x, y, size = self.board_region()
        pad = size // 4
        ax, ay, area = x - pad, max(0, y - pad), size + 2 * pad
        pixels = grab(ax, ay, area)
        def px(i, j):
            k = (j * area + i) * 4
            return pixels[k + 2], pixels[k + 1], pixels[k]
        # the two square colours: the most common colours around the middle of the frame
        counts = {}
        mid = area // 2
        for j in range(mid - 40, mid + 40, 2):
            for i in range(mid - 40, mid + 40, 2):
                r, g, b = px(i, j)
                key = (r // 12, g // 12, b // 12)
                counts[key] = counts.get(key, 0) + 1
        shades = [k for k, _ in sorted(counts.items(), key=lambda kv: -kv[1])[:2]]
        if len(shades) < 2:
            self.set_status('FIT: I cannot see a board under the frame.');return False
        shades = [(a * 12 + 6, b * 12 + 6, c * 12 + 6) for a, b, c in shades]
        def board_like(p):
            return any(max(abs(p[n] - s_[n]) for n in range(3)) <= 26 for s_ in shades)
        def span(fractions):
            # longest run of board-like lines through the middle (small gaps allowed)
            centre, limit = len(fractions) // 2, 0.18
            lo = hi = centre
            gap = 0
            while lo > 0:
                gap = gap + 1 if fractions[lo - 1] < limit else 0
                if gap > 6: break
                lo -= 1
            lo += gap
            gap = 0
            while hi < len(fractions) - 1:
                gap = gap + 1 if fractions[hi + 1] < limit else 0
                if gap > 6: break
                hi += 1
            hi -= gap
            return lo, hi
        try:
            import numpy as np
            image = np.frombuffer(pixels, dtype=np.uint8).reshape(area, area, 4)[:, :, 2::-1].astype(np.int16)
            like = np.zeros((area, area), dtype=bool)
            for shade in shades:
                like |= np.abs(image - np.array(shade, dtype=np.int16)).max(axis=2) <= 26
            rows, cols = list(like.mean(axis=1)), list(like.mean(axis=0))
        except ImportError:
            step = 4
            rows = [sum(board_like(px(i, j)) for i in range(0, area, step)) / (area / step) for j in range(area)]
            cols = [sum(board_like(px(i, j)) for j in range(0, area, step)) / (area / step) for i in range(area)]
        top, bottom = span(rows)
        left, right = span(cols)
        new = round(((right - left + 1) + (bottom - top + 1)) / 2)
        if not (0.6 * size <= new <= 1.4 * size):
            self.set_status('FIT: I could not find the board edges. Put me roughly over the board and try again.');return False
        bx, by = ax + left, ay + top
        self.window.geometry(f'{new + 2 * M}x{new + TAB + FOOT}+{bx - M}+{by - TAB}')
        self.window.update_idletasks()
        self.save()
        if not quiet:
            self.set_status(f'Snapped to the board ({new}px). Pick your colour and press PLAY at move 1.')
        return True

    def start_move(self, e):
        self.drag = (e.x_root, e.y_root, self.window.winfo_x(), self.window.winfo_y())

    def move(self, e):
        sx, sy, x, y = self.drag
        self.window.geometry(f'+{x + e.x_root - sx}+{y + e.y_root - sy}')

    def start_resize(self, e, corner='se'):
        win = self.window
        self.drag = (e.x_root, e.y_root, win.winfo_width() - 2 * M, win.winfo_x(), win.winfo_y(), corner)

    def resize(self, e):
        # boards are square: the drag sets one size; the opposite corner stays put
        sx, sy, size0, x0, y0, corner = self.drag
        dx, dy = e.x_root - sx, e.y_root - sy
        if 'w' in corner:dx = -dx
        if 'n' in corner:dy = -dy
        size = max(160, size0 + (dx if abs(dx) >= abs(dy) else dy))
        x = x0 + (size0 - size if 'w' in corner else 0)
        y = y0 + (size0 - size if 'n' in corner else 0)
        self.window.geometry(f'{size + 2 * M}x{size + TAB + FOOT}+{x}+{y}')

    def nudge(self, step):
        """Grow or shrink around the centre (buttons, mouse wheel on the bar, + / - keys)."""
        win = self.window
        size = max(160, win.winfo_width() - 2 * M + step)
        x, y = win.winfo_x() - step // 2, win.winfo_y() - step // 2
        win.geometry(f'{size + 2 * M}x{size + TAB + FOOT}+{x}+{y}')
        if getattr(self, '_save_job', None):
            win.after_cancel(self._save_job)
        self._save_job = win.after(400, self.save)

    def save(self):
        try:
            self.window.update_idletasks()
            self.app.settings['chess_region'] = self.board_region()
            self.app.persist()
        except Exception:
            pass

    def close(self):
        player = getattr(self.app, 'chess_player', None)
        if player:
            player.stop()
        try:
            self.save()
            self.window.destroy()
        except tk.TclError:
            pass
