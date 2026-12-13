"""Saber plays a chess.com friend game inside the chess board frame.

How it sees the board: chess.com tints the two squares of the last move. Saber samples the colour of
every square in the frame, finds the tinted ones, and matches them to a legal move on her own copy
of the game (python-chess). How it moves: Stockfish if it is installed, otherwise a small built-in
search. It clicks the from-square, then the to-square. Games must be followed from move 1.
"""
from .user import USER_NAME, USER_AR, DISCORD_NAME
import ctypes
import ctypes.wintypes as W
import glob
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python_vendor'))
import chess  # noqa: E402  (python-chess, vendored)

user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
ANNOUNCE = f'♞ Heads up: Saber (an AI) is playing this game for {DISCORD_NAME}.'


# ---------- seeing the board ----------
class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', W.DWORD), ('biWidth', W.LONG), ('biHeight', W.LONG), ('biPlanes', W.WORD),
                ('biBitCount', W.WORD), ('biCompression', W.DWORD), ('biSizeImage', W.DWORD),
                ('biXPelsPerMeter', W.LONG), ('biYPelsPerMeter', W.LONG), ('biClrUsed', W.DWORD), ('biClrImportant', W.DWORD)]


def grab(x, y, size):
    """Raw BGRA pixels of the on-screen board area."""
    screen = user32.GetDC(0)
    memory = gdi32.CreateCompatibleDC(screen)
    bitmap = gdi32.CreateCompatibleBitmap(screen, size, size)
    old = gdi32.SelectObject(memory, bitmap)
    try:
        gdi32.BitBlt(memory, 0, 0, size, size, screen, x, y, 0x00CC0020)
        header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), size, -size, 1, 32, 0, 0, 0, 0, 0, 0)
        buffer = ctypes.create_string_buffer(size * size * 4)
        gdi32.GetDIBits(memory, bitmap, 0, size, buffer, ctypes.byref(header), 0)
        return buffer.raw
    finally:
        gdi32.SelectObject(memory, old)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(0, screen)


def square_colours(pixels, size):
    """Average colour of a small patch near the top-right corner of each square (pieces and coordinates avoid it)."""
    cell = size / 8
    colours = {}
    for row in range(8):
        for col in range(8):
            total = [0, 0, 0]
            count = 0
            cx, cy = int((col + 0.86) * cell), int((row + 0.12) * cell)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    px, py = min(size - 1, max(0, cx + dx)), min(size - 1, max(0, cy + dy))
                    i = (py * size + px) * 4
                    total[0] += pixels[i + 2]; total[1] += pixels[i + 1]; total[2] += pixels[i]
                    count += 1
            colours[(col, row)] = tuple(t / count for t in total)
    return colours


def tinted_cells(colours):
    """Cells whose colour stands out from the other squares of the same shade (last-move/check highlights)."""
    found = set()
    for parity in (0, 1):
        group = {k: v for k, v in colours.items() if (k[0] + k[1]) % 2 == parity}
        median = [sorted(v[c] for v in group.values())[len(group) // 2] for c in range(3)]
        for cell, colour in group.items():
            if max(abs(colour[c] - median[c]) for c in range(3)) > 28:
                found.add(cell)
    return found


# ---------- choosing a move ----------
def find_stockfish(settings):
    candidates = [settings.get('stockfish_path') or '']
    home = Path.home()
    for folder in (ROOT / 'tools', home / 'Downloads', home / 'Desktop'):
        candidates += glob.glob(str(folder / '**' / 'stockfish*.exe'), recursive=True)[:5]
    return next((c for c in candidates if c and os.path.isfile(c)), None)


class Stockfish:
    def __init__(self, path):
        self.process = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                        creationflags=0x08000000, cwd=os.path.dirname(path))
        self.send('uci'); self.wait('uciok')
        self.send('isready'); self.wait('readyok')

    def send(self, line):
        self.process.stdin.write(line + '\n'); self.process.stdin.flush()

    def wait(self, token):
        while True:
            line = self.process.stdout.readline()
            if not line:
                raise RuntimeError('Stockfish stopped.')
            if line.startswith(token):
                return line

    def best(self, board, millis):
        self.send('position fen ' + board.fen())
        self.send(f'go movetime {millis}')
        return chess.Move.from_uci(self.wait('bestmove').split()[1])

    def close(self):
        try:
            self.send('quit'); self.process.wait(2)
        except Exception:
            self.process.kill()


VALUES = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330, chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}


def evaluate(board):
    if board.is_checkmate():
        return -100000
    if board.is_game_over():
        return 0
    score = 0
    for square, piece in board.piece_map().items():
        value = VALUES[piece.piece_type]
        if piece.piece_type in (chess.KNIGHT, chess.BISHOP, chess.PAWN):
            file, rank = chess.square_file(square), chess.square_rank(square)
            value += 12 - 4 * (abs(3.5 - file) + abs(3.5 - rank)) // 2   # prefer the centre
            if piece.piece_type == chess.PAWN:
                value += 6 * (rank if piece.color == chess.WHITE else 7 - rank)
        score += value if piece.color == board.turn else -value
    return score


def builtin_best(board, seconds=2.5):
    """Small alpha-beta search (iterative deepening, captures first) for when Stockfish is missing."""
    deadline = time.monotonic() + seconds

    def ordered(b):
        return sorted(b.legal_moves, key=lambda m: (not b.is_capture(m), not m.promotion))

    def search(b, depth, alpha, beta):
        if time.monotonic() > deadline:
            raise TimeoutError
        if depth == 0 or b.is_game_over():
            return evaluate(b)
        for move in ordered(b):
            b.push(move)
            score = -search(b, depth - 1, -beta, -alpha)
            b.pop()
            if score >= beta:
                return beta
            alpha = max(alpha, score)
        return alpha

    best = next(iter(ordered(board)))
    for depth in range(1, 6):
        try:
            alpha, choice = -10 ** 9, None
            for move in ordered(board):
                board.push(move)
                score = -search(board, depth - 1, -10 ** 9, -alpha)
                board.pop()
                if score > alpha:
                    alpha, choice = score, move
            best = choice or best
        except TimeoutError:
            break   # the board is a throw-away copy, so half-searched moves left on it do not matter
    return best


# ---------- the player ----------
class ChessPlayer:
    def __init__(self, app, frame):
        self.app, self.frame = app, frame
        self.cancel = threading.Event()
        self.thread = None

    def running(self):
        return bool(self.thread and self.thread.is_alive() and not self.cancel.is_set())

    def start(self):
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def stop(self):
        self.cancel.set()

    def say(self, text):
        self.frame.set_status(text)

    def toast(self, title, body):
        from .uithread import post
        post(lambda: self.app.toast(title, body, '#f5c542', '♞'))

    def cell_to_square(self, cell):
        col, row = cell
        return chess.square(col, 7 - row) if self.white else chess.square(7 - col, row)

    def square_centre(self, square):
        file, rank = chess.square_file(square), chess.square_rank(square)
        col, row = (file, 7 - rank) if self.white else (7 - file, rank)
        x, y, size = self.region
        cell = size / 8
        return int(x + (col + 0.5) * cell), int(y + (row + 0.5) * cell)

    def highlighted(self):
        """Tinted squares, read twice 150 ms apart so animations do not fool her."""
        x, y, size = self.region
        last = None
        for _ in range(6):
            cells = tinted_cells(square_colours(grab(x, y, size), size))
            squares = frozenset(self.cell_to_square(c) for c in cells)
            if squares == last:
                return squares
            last = squares
            if self.cancel.wait(0.15):
                break
        return last or frozenset()

    def matching(self, squares):
        """Legal moves whose from/to squares are both tinted (castling may tint the rook instead of g1/c1)."""
        found = []
        for move in self.board.legal_moves:
            pair = {move.from_square, move.to_square}
            if pair <= squares:
                found.append(move)
            elif self.board.is_castling(move):
                rook = chess.H1 if chess.square_file(move.to_square) == 6 else chess.A1
                if self.board.turn == chess.BLACK:
                    rook ^= 56
                if {move.from_square, rook} <= squares:
                    found.append(move)
        queens = [m for m in found if m.promotion in (None, chess.QUEEN)]
        return queens if len(queens) == 1 else found

    def click(self, square):
        from .backend import run_process
        x, y = self.square_centre(square)
        result = run_process('companion.desktop', {'action': 'click', 'args': {'handle': self.handle, 'x': x, 'y': y}}, self.cancel, 15)
        if result.get('error'):
            raise RuntimeError(result['error'])

    def window_under_board(self):
        x, y, size = self.region
        user32.WindowFromPoint.restype = ctypes.c_void_p
        user32.GetAncestor.restype = ctypes.c_void_p
        user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        hit = user32.WindowFromPoint(W.POINT(x + size // 2, y + size // 2))
        handle = user32.GetAncestor(hit, 2) if hit else None
        if not handle:
            raise RuntimeError('No window is under the chess frame.')
        title = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(ctypes.c_void_p(handle), title, 512)
        if title.value.startswith('Saber Companion'):
            raise RuntimeError('Saber’s own window is covering the board. Move it aside.')
        return int(handle), title.value

    def announce(self):
        """Tell the other player in the game chat that Saber is the one playing."""
        from .backend import run_process
        found = run_process('companion.desktop', {'action': 'inspect_window', 'args': {'handle': self.handle}}, self.cancel, 30)
        boxes = [c for c in found.get('controls', []) if c.get('is_editable') and not c.get('read_only') and not c.get('password')
                 and not any(w in (c.get('name', '') + c.get('automation_id', '')).casefold() for w in ('address', 'search', 'omnibox'))]
        try:   # record what she saw, for fixing this if chess.com changes
            import json
            from .backend import DATA
            with (DATA / 'python-actions.jsonl').open('a', encoding='utf-8') as file:
                file.write(json.dumps({'action': 'chess_chat_search', 'arguments': {}, 'result': {
                    'fields': [(c.get('name'), c.get('type')) for c in boxes][:15]}}, ensure_ascii=False) + '\n')
        except Exception:
            pass
        box = next((c for c in boxes if any(w in c.get('name', '').casefold() for w in ('message', 'chat', 'send'))), None)
        if not box:
            return False
        sent = run_process('companion.desktop', {'action': 'send_message', 'args': {
            'handle': self.handle, 'control_index': box['index'], 'text': ANNOUNCE, '_runtime_id': box['runtime_id']}}, self.cancel, 30)
        return not sent.get('error')

    def confirm_told(self):
        """Chat not found: let the user confirm he told his friend himself."""
        answer, ready = {}, threading.Event()
        def ask():
            from tkinter import messagebox
            answer['yes'] = messagebox.askyesno('Saber \u00b7 chess',
                'I could not find the chess.com game chat to say that I (an AI) am playing for you.\n\n'
                'Have you told your friend that Saber is playing this game?', parent=self.frame.window)
            ready.set()
        from .uithread import post
        post(ask)                   # Tk only on the UI thread
        while not ready.wait(0.3):
            if self.cancel.is_set():
                return False
        return answer.get('yes', False)

    def run(self):
        engine = None
        try:
            self.white = self.app.settings.get('chess_colour', 'white') == 'white'
            self.region = [int(v) for v in self.frame.board_region()]
            self.handle, title = self.window_under_board()
            if 'chess.com' not in title.casefold():
                self.say('The frame is not over a chess.com tab. Line it up with the board first.')
                return
            self.board = chess.Board()
            path = find_stockfish(self.app.settings)
            engine = Stockfish(path) if path else None
            self.say('Announcing myself in the game chat…')
            if not self.announce() and not self.confirm_told():
                self.say('Not playing: your friend has to know it is me. Tell them, then press PLAY again.')
                return
            self.toast('SABER IS PLAYING', ('Stockfish' if engine else 'My own search (install Stockfish for full strength)') +
                       f' · playing {"white" if self.white else "black"}. Press STOP on the frame to take over.')
            mine = chess.WHITE if self.white else chess.BLACK
            seen = self.highlighted()
            while not self.cancel.is_set() and not self.board.is_game_over():
                if self.board.turn == mine:
                    self.say('Thinking…')
                    move = engine.best(self.board, 900) if engine else builtin_best(self.board.copy())
                    san = self.board.san(move)
                    self.click(move.from_square)
                    if self.cancel.wait(0.25):
                        break
                    self.click(move.to_square)
                    if move.promotion:
                        if self.cancel.wait(0.5):
                            break
                        self.click(move.to_square)   # chess.com puts the queen first in the promotion picker
                    self.board.push(move)
                    expected = self.board.move_stack[-1]
                    for _ in range(20):           # wait until chess.com shows our move
                        if self.cancel.wait(0.2):
                            break
                        seen = self.highlighted()
                        if {expected.from_square, expected.to_square} <= seen or self.board.is_castling(expected):
                            break
                    else:
                        self.say(f'My move {san} did not show up on the board. Stopping so you can check.')
                        return
                    self.say(f'I played {san}. Waiting for your friend…')
                else:
                    if self.cancel.wait(0.4):
                        break
                    current = self.highlighted()
                    if current == seen:
                        continue
                    moves = self.matching(current)
                    if len(moves) == 1:
                        san = self.board.san(moves[0])
                        self.board.push(moves[0])
                        seen = current
                        self.say(f'They played {san}.')
                    elif len(moves) > 1:
                        continue   # still animating; read again
            if self.board.is_game_over():
                outcome = self.board.outcome()
                result = 'Checkmate, I won it for you!' if outcome.winner == mine else (
                    'Checkmate, I lost. Forgive me.' if outcome.winner is not None else 'The game ended in a draw.')
                self.say(result)
                self.toast('GAME OVER', result)
        except Exception as error:
            self.say('Stopped: ' + str(error)[:70])
        finally:
            self.cancel.set()
            if engine:
                engine.close()
            from .uithread import post
            post(self.frame.draw)
