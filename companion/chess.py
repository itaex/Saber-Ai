"""Neon chess against Saber. You play White; Saber plays Black with a small look-ahead engine."""
from .user import USER_NAME, USER_AR, DISCORD_NAME
import random
import threading
import time
import tkinter as tk

BG, PANEL, FIELD = '#0b0b0f', '#15151c', '#1b1b24'
CYAN, PINK, YELLOW, MUTED = '#f2ede4', '#ff2a3c', '#ff2a3c', '#8b8792'
LIGHT, DARK = '#3a3a48', '#22222b'
MONO = 'Bahnschrift'
GLYPH = {'K': '♚', 'Q': '♛', 'R': '♜', 'B': '♝', 'N': '♞', 'P': '♟'}
VALUE = {'P': 100, 'N': 310, 'B': 325, 'R': 500, 'Q': 900, 'K': 0}
START = ['rnbqkbnr', 'pppppppp', '........', '........', '........', '........', 'PPPPPPPP', 'RNBQKBNR']
LINES = {
    'start': ["Alright, chess. Don't cry when I take your queen.", "You're White. Go on, I'll be generous for about three moves.",
              "Chess? Fine. Loser buys snacks."],
    'she_captures': ["Mine now.", "Thanks for that.", "You weren't using that piece anyway.", "Oops. Not sorry."],
    'you_capture': ["Hey! I was attached to that one.", "Lucky.", "Okay, okay, that was decent.", "Hmph. Noted."],
    'check_you': ["Check. Your king looks nervous.", "Check! Run, little king."],
    'check_her': ["Check?! Rude.", "Alright, I see you."],
    'she_wins': ["Checkmate. Snacks are on you.", "And that's mate. Rematch, or are you hiding?"],
    'you_win': ["...Checkmate. Fine. You win this time.", "Ugh. Well played. Don't let it go to your head."],
    'draw': ["Stalemate. Boring, but I'll take it.", "A draw? We're both too stubborn."],
}


def new_board():
    return [list(row) for row in START]


def white(p):
    return p.isupper()


def moves_for(board, side_white):
    """Pseudo-legal moves (no castling / en passant)."""
    out = []
    for r in range(8):
        for c in range(8):
            p = board[r][c]
            if p == '.' or white(p) != side_white:
                continue
            kind = p.upper()
            def add(r2, c2):
                if not (0 <= r2 < 8 and 0 <= c2 < 8):
                    return False
                q = board[r2][c2]
                if q == '.':
                    out.append((r, c, r2, c2))
                    return True
                if white(q) != side_white:
                    out.append((r, c, r2, c2))
                return False
            if kind == 'P':
                step = -1 if side_white else 1
                start = 6 if side_white else 1
                if 0 <= r + step < 8 and board[r + step][c] == '.':
                    out.append((r, c, r + step, c))
                    if r == start and board[r + 2 * step][c] == '.':
                        out.append((r, c, r + 2 * step, c))
                for dc in (-1, 1):
                    r2, c2 = r + step, c + dc
                    if 0 <= r2 < 8 and 0 <= c2 < 8 and board[r2][c2] != '.' and white(board[r2][c2]) != side_white:
                        out.append((r, c, r2, c2))
            elif kind == 'N':
                for dr, dc in ((1, 2), (2, 1), (-1, 2), (-2, 1), (1, -2), (2, -1), (-1, -2), (-2, -1)):
                    add(r + dr, c + dc)
            elif kind == 'K':
                for dr in (-1, 0, 1):
                    for dc in (-1, 0, 1):
                        if dr or dc:
                            add(r + dr, c + dc)
            else:
                dirs = []
                if kind in 'RQ':
                    dirs += [(1, 0), (-1, 0), (0, 1), (0, -1)]
                if kind in 'BQ':
                    dirs += [(1, 1), (1, -1), (-1, 1), (-1, -1)]
                for dr, dc in dirs:
                    r2, c2 = r + dr, c + dc
                    while add(r2, c2):
                        r2, c2 = r2 + dr, c2 + dc
    return out


def apply(board, move):
    r, c, r2, c2 = move
    b = [row[:] for row in board]
    p = b[r][c]
    b[r2][c2] = p
    b[r][c] = '.'
    if p == 'P' and r2 == 0:
        b[r2][c2] = 'Q'
    if p == 'p' and r2 == 7:
        b[r2][c2] = 'q'
    return b


def in_check(board, side_white):
    king = 'K' if side_white else 'k'
    spot = next(((r, c) for r in range(8) for c in range(8) if board[r][c] == king), None)
    if spot is None:
        return True
    return any((m[2], m[3]) == spot for m in moves_for(board, not side_white))


def legal(board, side_white):
    return [m for m in moves_for(board, side_white) if not in_check(apply(board, m), side_white)]


def evaluate(board):
    """Positive = good for Black (Saber)."""
    score = 0
    for r in range(8):
        for c in range(8):
            p = board[r][c]
            if p == '.':
                continue
            v = VALUE[p.upper()] + (8 if 2 <= r <= 5 and 2 <= c <= 5 else 0)
            if p.upper() == 'P':
                v += (r - 1) * 6 if not white(p) else (6 - r) * 6
            score += -v if white(p) else v
    return score


def search(board, depth, alpha, beta, black_to_move):
    moves = legal(board, not black_to_move)
    if not moves:
        if in_check(board, not black_to_move):
            return (-100000 if black_to_move else 100000), None
        return 0, None
    if depth == 0:
        return evaluate(board), None
    moves.sort(key=lambda m: board[m[2]][m[3]] != '.', reverse=True)
    best = None
    if black_to_move:
        value = -10 ** 9
        for m in moves:
            score, _ = search(apply(board, m), depth - 1, alpha, beta, False)
            score += random.randint(0, 6)
            if score > value:
                value, best = score, m
            alpha = max(alpha, value)
            if alpha >= beta:
                break
    else:
        value = 10 ** 9
        for m in moves:
            score, _ = search(apply(board, m), depth - 1, alpha, beta, True)
            if score < value:
                value, best = score, m
            beta = min(beta, value)
            if alpha >= beta:
                break
    return value, best


class ChessWindow:
    SQ = 64

    def __init__(self, app):
        self.app = app
        w = self.window = tk.Toplevel(app.root)
        w.title('Saber Companion · Chess')
        w.configure(bg=BG)
        w.attributes('-topmost', bool(app.settings.get('always_on_top', True)))
        w.overrideredirect(True)
        w.geometry('820x640+240+80')
        bar = tk.Frame(w, bg='#f2ede4', height=32)
        bar.pack(fill='x')
        bar.pack_propagate(False)
        tk.Frame(w, bg=CYAN, height=1).pack(fill='x')
        tk.Label(bar, text='◢', bg='#f2ede4', fg=PINK, font=('Segoe UI Symbol', 11)).pack(side='left', padx=(12, 4))
        cap = tk.Label(bar, text='SABER://CHESS', bg='#f2ede4', fg=CYAN, font=('Bahnschrift SemiBold', 11))
        cap.pack(side='left')
        tk.Label(bar, text='  │  YOU = WHITE  │  SABER = BLACK', bg='#f2ede4', fg='#77737e', font=(MONO, 9)).pack(side='left')
        x = tk.Label(bar, text='✕', bg='#f2ede4', fg='#07070a', font=('Bahnschrift SemiBold', 12), width=4, cursor='hand2')
        x.pack(side='right', fill='y')
        x.bind('<Button-1>', lambda e: w.destroy())
        x.bind('<Enter>', lambda e: x.configure(bg=PINK, fg='#f2ede4'))
        x.bind('<Leave>', lambda e: x.configure(bg='#f2ede4', fg='#07070a'))
        drag = {}
        def start(e): drag.update(x=e.x_root - w.winfo_x(), y=e.y_root - w.winfo_y())
        def move(e): w.geometry(f"+{e.x_root - drag['x']}+{e.y_root - drag['y']}")
        for widget in (bar, cap):
            widget.bind('<Button-1>', start)
            widget.bind('<B1-Motion>', move)
        body = tk.Frame(w, bg=BG)
        body.pack(fill='both', expand=True, padx=18, pady=14)
        size = self.SQ * 8
        self.canvas = tk.Canvas(body, width=size + 28, height=size + 28, bg=BG, highlightthickness=0)
        self.canvas.pack(side='left')
        self.canvas.bind('<Button-1>', self.click)
        side = tk.Frame(body, bg=PANEL, highlightthickness=1, highlightbackground='#f2ede4', padx=14, pady=12)
        side.pack(side='left', fill='both', expand=True, padx=(16, 0))
        tk.Label(side, text='\u2694 C H E S S', bg=PANEL, fg=YELLOW, font=('Bahnschrift SemiBold', 18)).pack(anchor='w')
        tk.Frame(side, bg=PINK, height=2, width=120).pack(anchor='w', pady=(2, 10))
        self.turn = tk.StringVar()
        self.turn_label = tk.Label(side, textvariable=self.turn, bg=PANEL, fg=CYAN, font=('Bahnschrift SemiBold', 12))
        self.turn_label.pack(anchor='w')
        tk.Label(side, text='// MOVES', bg=PANEL, fg=PINK, font=('Bahnschrift SemiBold', 9)).pack(anchor='w', pady=(14, 2))
        self.log = tk.Text(side, height=6, width=30, bg=FIELD, fg='#f2ede4', font=(MONO, 9), relief='flat',
                           highlightthickness=1, highlightbackground='#f2ede4', state='disabled')
        self.log.pack(fill='x')
        tk.Label(side, text='// CHAT WITH SABER', bg=PANEL, fg=PINK, font=('Bahnschrift SemiBold', 9)).pack(anchor='w', pady=(12, 2))
        self.chat = tk.Text(side, height=9, width=30, bg=FIELD, fg='#f2ede4', font=('Segoe UI', 9), relief='flat', wrap='word',
                            highlightthickness=1, highlightbackground='#f2ede4', state='disabled', padx=6, pady=4)
        self.chat.pack(fill='both', expand=True)
        self.chat.tag_configure('saber', foreground=PINK, font=('Bahnschrift SemiBold', 9))
        self.chat.tag_configure('you', foreground=CYAN, font=('Bahnschrift SemiBold', 9))
        box = tk.Frame(side, bg=FIELD, highlightthickness=1, highlightbackground='#f2ede4')
        box.pack(fill='x', pady=(6, 0))
        tk.Frame(box, bg=CYAN, width=3).pack(side='left', fill='y')
        self.entry = tk.Entry(box, bg=FIELD, fg='#f2ede4', insertbackground=PINK, relief='flat', font=(MONO, 10))
        self.entry.pack(side='left', fill='x', expand=True, padx=6, ipady=5)
        self.entry.bind('<Return>', self.send_chat)
        self.entry.bind('<FocusIn>', lambda e: box.configure(highlightbackground=CYAN))
        self.entry.bind('<FocusOut>', lambda e: box.configure(highlightbackground='#f2ede4'))
        def grab(_e):
            try:
                from .ui import take_keyboard
                take_keyboard(self.entry)
            except Exception:
                pass
        self.entry.bind('<Button-1>', grab, add='+')
        tk.Button(box, text='\u27A4', command=self.send_chat, bg=YELLOW, fg=BG, activebackground=PINK, relief='flat', bd=0,
                  font=('Segoe UI Symbol', 11), width=3, cursor='hand2').pack(side='right', padx=3, pady=3)
        self.chat_seen = None
        self.refresh_chat()
        buttons = tk.Frame(side, bg=PANEL)
        buttons.pack(fill='x', pady=(10, 0))
        def button(text, cmd, color):
            return tk.Button(buttons, text=text, command=cmd, bg=PANEL, fg=color, activebackground=color, activeforeground=BG,
                             relief='flat', bd=0, highlightthickness=1, highlightbackground=color, font=('Bahnschrift SemiBold', 10),
                             padx=10, pady=5, cursor='hand2')
        button('▶ NEW GAME', self.reset, YELLOW).pack(side='left')
        button('↶ UNDO', self.undo, CYAN).pack(side='left', padx=8)
        button('⚑ RESIGN', self.resign, PINK).pack(side='right')
        online = tk.Frame(side, bg=PANEL)
        online.pack(fill='x', pady=(8, 0))
        tk.Button(online, text='\u265E PLAY FOR ME ON CHESS.COM', command=lambda: self.app.toggle_chess_frame(True), bg=PANEL, fg=YELLOW,
                  activebackground=YELLOW, activeforeground=BG, relief='flat', bd=0, highlightthickness=1, highlightbackground=YELLOW,
                  font=('Bahnschrift SemiBold', 10), padx=10, pady=5, cursor='hand2').pack(fill='x')
        self.blink = 0
        self.reset()
        self.pulse()

    # ---------- game flow ----------
    def reset(self):
        self.board = new_board()
        self.undo_stack = []
        self.selected = None
        self.targets = []
        self.last = None
        self.over = False
        self.thinking = False
        self.moves = 0
        self.log.configure(state='normal'); self.log.delete('1.0', 'end'); self.log.configure(state='disabled')
        self.turn.set('YOUR MOVE')
        self.say('start')
        self.draw()

    def undo(self):
        """Take back your last move and Saber's reply."""
        if self.thinking or not self.undo_stack:
            return
        board, last, log = self.undo_stack.pop()
        self.board, self.last = board, last
        self.selected, self.targets = None, []
        self.over = False
        self.log.configure(state='normal'); self.log.delete('1.0', 'end')
        if log:
            self.log.insert('1.0', log + '\n')
        self.log.configure(state='disabled')
        self.turn.set('YOUR MOVE')
        if random.random() < 0.5:
            try:
                self.app.chess_say(random.choice(["Taking it back? Fine, one more chance.", "Undo, huh? I saw that.", "Rewinding won't save you forever."]))
            except Exception:
                pass
        self.draw()

    def resign(self):
        if not self.over:
            self.over = True
            self.turn.set('YOU RESIGNED')
            self.app.chess_say("Resigning already? I'll take the win.")

    def say(self, kind):
        try:
            self.app.chess_say(random.choice(LINES[kind]))
        except Exception:
            pass

    def note(self, move, who):
        r, c, r2, c2 = move
        name = lambda rr, cc: 'abcdefgh'[cc] + str(8 - rr)
        self.log.configure(state='normal')
        self.log.insert('end', f"{'YOU  ' if who == 'w' else 'SABER'} {name(r, c)}→{name(r2, c2)}\n")
        self.log.see('end')
        self.log.configure(state='disabled')

    def click(self, e):
        if self.over or self.thinking:
            return
        c, r = (e.x - 14) // self.SQ, (e.y - 14) // self.SQ
        if not (0 <= r < 8 and 0 <= c < 8):
            return
        if self.selected and (r, c) in self.targets:
            self.undo_stack.append(([row[:] for row in self.board], self.last, self.log.get('1.0', 'end-1c')))
            move = (*self.selected, r, c)
            captured = self.board[r][c] != '.'
            self.board = apply(self.board, move)
            self.last = move
            self.selected, self.targets = None, []
            self.note(move, 'w')
            self.draw()
            if captured and random.random() < 0.6:
                self.say('you_capture')
            if self.finish_if_over(black_to_move=True):
                return
            if in_check(self.board, False):
                self.say('check_her')
            self.saber_move()
            return
        p = self.board[r][c]
        if p != '.' and white(p):
            self.selected = (r, c)
            self.targets = [(m[2], m[3]) for m in legal(self.board, True) if (m[0], m[1]) == (r, c)]
        else:
            self.selected, self.targets = None, []
        self.draw()

    def saber_move(self):
        self.thinking = True
        self.turn.set('SABER IS THINKING')
        board = [row[:] for row in self.board]
        def work():
            started = time.monotonic()
            _, move = search(board, 2, -10 ** 9, 10 ** 9, True)
            time.sleep(max(0, 0.6 - (time.monotonic() - started)))
            from .uithread import post
            post(lambda: self.window.winfo_exists() and self.finish_saber(move))
        threading.Thread(target=work, daemon=True).start()

    def finish_saber(self, move):
        try:
            self.thinking = False
            if move is None:
                self.finish_if_over(black_to_move=True)
                return
            captured = self.board[move[2]][move[3]] != '.'
            self.board = apply(self.board, move)
            self.last = move
            self.note(move, 'b')
            self.draw()
            if captured and random.random() < 0.7:
                self.say('she_captures')
            if self.finish_if_over(black_to_move=False):
                return
            if in_check(self.board, True):
                self.say('check_you')
            self.turn.set('YOUR MOVE')
        except tk.TclError:
            pass

    def finish_if_over(self, black_to_move):
        side_white = not black_to_move
        if legal(self.board, side_white):
            return False
        self.over = True
        if in_check(self.board, side_white):
            if side_white:
                self.turn.set('CHECKMATE — SABER WINS'); self.say('she_wins')
            else:
                self.turn.set('CHECKMATE — YOU WIN'); self.say('you_win')
        else:
            self.turn.set('STALEMATE'); self.say('draw')
        self.draw()
        return True

    # ---------- chat ----------
    def send_chat(self, _event=None):
        text = self.entry.get().strip()
        if not text:
            return 'break'
        app = self.app
        if app.busy or not app.engine.ready:
            return 'break'
        position = f'Board right now: you are Black (lowercase), {USER_NAME} is White (uppercase). ' + \
                   ' / '.join(''.join(row) for row in self.board)
        self.entry.delete(0, 'end')
        app.input.delete('1.0', 'end')
        app.input.insert('1.0', text)
        app.chess_context = position
        app.submit()
        return 'break'

    def refresh_chat(self):
        """Mirror the last few chat messages into the chess window."""
        try:
            recent = [m for m in self.app.history[-12:] if m.get('content')][-8:]
            key = tuple((m['role'], m['content']) for m in recent)
            if key != self.chat_seen:
                self.chat_seen = key
                self.chat.configure(state='normal')
                self.chat.delete('1.0', 'end')
                for m in recent:
                    you = m['role'] == 'user'
                    self.chat.insert('end', ('YOU // ' if you else 'SABER // '), 'you' if you else 'saber')
                    self.chat.insert('end', m['content'][:400] + '\n')
                self.chat.configure(state='disabled')
                self.chat.see('end')
            self.window.after(500, self.refresh_chat)
        except tk.TclError:
            pass

    # ---------- drawing ----------
    def draw(self):
        c, S, o = self.canvas, self.SQ, 14
        c.delete('all')
        c.create_rectangle(o - 6, o - 6, o + 8 * S + 6, o + 8 * S + 6, outline=CYAN)
        for (x, y, dx, dy, color) in ((o - 6, o - 6, 1, 1, PINK), (o + 8 * S + 6, o - 6, -1, 1, CYAN),
                                       (o - 6, o + 8 * S + 6, 1, -1, CYAN), (o + 8 * S + 6, o + 8 * S + 6, -1, -1, PINK)):
            c.create_line(x, y + dy * 22, x, y, x + dx * 22, y, fill=color, width=3)
        check_spot = None
        for side in (True, False):
            if in_check(self.board, side):
                king = 'K' if side else 'k'
                check_spot = next(((r, cc) for r in range(8) for cc in range(8) if self.board[r][cc] == king), None)
        for r in range(8):
            for col in range(8):
                x, y = o + col * S, o + r * S
                c.create_rectangle(x, y, x + S, y + S, fill=LIGHT if (r + col) % 2 == 0 else DARK, outline='#f2ede4')
                if self.last and (r, col) in ((self.last[0], self.last[1]), (self.last[2], self.last[3])):
                    c.create_rectangle(x + 2, y + 2, x + S - 2, y + S - 2, outline=PINK, width=2)
                if self.selected == (r, col):
                    c.create_rectangle(x + 2, y + 2, x + S - 2, y + S - 2, outline=YELLOW, width=3)
                if check_spot == (r, col):
                    c.create_rectangle(x + 1, y + 1, x + S - 1, y + S - 1, fill='#3a1218', outline=PINK, width=2)
                if (r, col) in self.targets:
                    if self.board[r][col] != '.':
                        c.create_rectangle(x + 4, y + 4, x + S - 4, y + S - 4, outline=CYAN, width=2, dash=(4, 3))
                    else:
                        c.create_oval(x + S / 2 - 6, y + S / 2 - 6, x + S / 2 + 6, y + S / 2 + 6, fill=CYAN, outline='')
                p = self.board[r][col]
                if p != '.':
                    glyph = GLYPH[p.upper()]
                    color = '#f2ede4' if white(p) else '#07070a'
                    glow = '#07070a' if white(p) else '#ff2a3c'
                    c.create_text(x + S / 2 + 2, y + S / 2 + 3, text=glyph, fill=glow, font=('Segoe UI Symbol', 34))
                    c.create_text(x + S / 2, y + S / 2, text=glyph, fill=color, font=('Segoe UI Symbol', 34))
        for i in range(8):
            c.create_text(o + i * S + S / 2, o + 8 * S + 10, text='abcdefgh'[i], fill=MUTED, font=(MONO, 8))
            c.create_text(o - 9, o + i * S + S / 2, text=str(8 - i), fill=MUTED, font=(MONO, 8))

    def pulse(self):
        try:
            self.blink += 1
            if self.thinking:
                dots = '.' * (self.blink % 4)
                self.turn.set('SABER IS THINKING' + dots)
                self.turn_label.configure(fg=PINK if self.blink % 2 else CYAN)
            else:
                self.turn_label.configure(fg=YELLOW if self.over else CYAN)
            self.window.after(300, self.pulse)
        except tk.TclError:
            pass
