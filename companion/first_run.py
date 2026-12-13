"""First launch: ask what Saber should call you. Runs before the rest of Saber is imported."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ROOT / 'data' / 'python-settings.json'
BG, PANEL, TEXT, MUTED, GOLD = '#0b0b0f', '#15151c', '#f2ede4', '#8b8792', '#d4af37'


def _load():
    try:
        saved = json.loads(SETTINGS.read_text(encoding='utf-8'))
        return saved if isinstance(saved, dict) else {}
    except (OSError, ValueError):
        return {}


def needed():
    return not str(_load().get('user_name') or '').strip()


def ask():
    """Show the dialog. Returns True when a name was saved."""
    import tkinter as tk
    saved = {}
    root = tk.Tk()
    root.title('Meet Saber')
    root.configure(bg=BG)
    root.resizable(False, False)
    icon = ROOT / 'animations' / 'saber.ico'
    if icon.exists():
        try:
            root.iconbitmap(str(icon))
        except tk.TclError:
            pass
    width, height = 440, 300
    root.geometry(f'{width}x{height}+{(root.winfo_screenwidth()-width)//2}+{(root.winfo_screenheight()-height)//2}')

    tk.Label(root, text='SABER', bg=BG, fg=GOLD, font=('Segoe UI Semibold', 20)).pack(pady=(22, 0))
    tk.Label(root, text='Before we start — what should I call you?', bg=BG, fg=TEXT,
             font=('Segoe UI', 11)).pack(pady=(6, 14))

    def field(label):
        tk.Label(root, text=label, bg=BG, fg=MUTED, font=('Segoe UI', 9), anchor='w').pack(fill='x', padx=48)
        entry = tk.Entry(root, bg=PANEL, fg=TEXT, insertbackground=TEXT, relief='flat', font=('Segoe UI', 11))
        entry.pack(fill='x', padx=48, pady=(2, 10), ipady=5)
        return entry

    name = field('Your name')
    discord = field('Your Discord name (optional — so she knows which messages are yours)')
    name.focus_set()

    def save(_event=None):
        value = name.get().strip()
        if not value:
            name.configure(bg='#3a1518')
            return
        settings = _load()
        settings['user_name'] = value
        if discord.get().strip():
            settings['discord_name'] = discord.get().strip()
            settings['discord_names'] = [discord.get().strip(), value]
        else:
            settings['discord_names'] = [value]
        SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding='utf-8')
        saved['ok'] = True
        root.destroy()

    tk.Button(root, text='Start', command=save, bg=GOLD, fg=BG, activebackground=TEXT, relief='flat',
              font=('Segoe UI Semibold', 11), padx=24, pady=4, cursor='hand2').pack(pady=(4, 0))
    root.bind('<Return>', save)
    root.mainloop()
    return bool(saved)
