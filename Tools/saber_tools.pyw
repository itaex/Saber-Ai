"""Saber Tools, on their own: the Tools window from Saber, without Saber.

Tabs: DOWNLOAD (YouTube / TikTok up to 4K or MP3), MP4 -> MP3, MERGE MP3s, RECORD PC (desktop audio),
TIKTOK-READY (max upload quality) and ENHANCE (sharper, cleaner video).
Reminders and Focus need Saber herself, so they are not here.

Settings (output folder, last choices) live in tools-settings.json next to this file.
Libraries live in python_vendor/ (setup-tools.cmd installs them).
"""
import ctypes
import json
import os
import sys
import tkinter as tk
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'python_vendor'))
sys.path.insert(0, str(HERE))
SETTINGS = HERE / 'tools-settings.json'


class Settings(dict):
    """A dict that saves itself whenever a value changes."""
    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        try:
            temp = SETTINGS.with_suffix('.tmp')
            temp.write_text(json.dumps(self, indent=2, ensure_ascii=False), encoding='utf-8')
            os.replace(temp, SETTINGS)
        except Exception:
            pass


class Notice:
    """Tools sometimes posts a one-line notice to Saber's main window; here it goes to the Tools status line."""
    def __init__(self, app):
        self.app = app

    def set(self, text):
        window = getattr(self.app, 'tools_window', None)
        try:
            window.status.set(text)
        except Exception:
            pass


class App:
    def __init__(self):
        data = {}
        try:
            data = json.loads(SETTINGS.read_text(encoding='utf-8'))
        except Exception:
            pass
        self.settings = Settings(data)
        self.notice = Notice(self)
        self.tools_window = None
        # The Tools window has no title bar, so Windows gives it no taskbar button. This tiny off-screen window is
        # the taskbar button: minimise sends Tools here, clicking the button brings Tools back.
        root = self.root = tk.Tk()
        root.title('Saber Tools')
        root.geometry('1x1-32000-32000')
        root.attributes('-alpha', 0.0)
        for icon in (HERE / 'saber.ico', HERE.parent / 'animations' / 'saber.ico'):
            if icon.is_file():
                try:
                    root.iconbitmap(default=str(icon))
                except tk.TclError:
                    pass
                break
        root.protocol('WM_DELETE_WINDOW', self.quit)
        root.bind('<Map>', lambda e: self.restore() if e.widget is root else None)
        root.bind('<FocusIn>', lambda e: self.restore() if e.widget is root else None)

        from toolkit import uithread
        uithread.install(root)
        from toolkit.tools import ToolsWindow
        tools = self.tools_window = ToolsWindow(self)
        tools.minimise = self.minimise           # real minimise: to the taskbar
        tools.restore = self.restore
        self.watch()

    def minimise(self):
        tools = self.tools_window
        tools.minimised = True
        tools.window.withdraw()
        self.root.iconify()

    def restore(self):
        tools = self.tools_window
        if tools is None:
            return
        try:
            if not tools.window.winfo_exists():
                return
            if getattr(tools, 'minimised', False) or tools.window.state() == 'withdrawn':
                tools.minimised = False
                tools.window.deiconify()
            tools.window.lift()
            tools.window.focus_force()
        except tk.TclError:
            pass

    def watch(self):
        """Closing Tools (✕ or Esc) closes the program."""
        try:
            alive = self.tools_window.window.winfo_exists()
        except tk.TclError:
            alive = False
        if not alive:
            self.root.destroy()
            return
        self.root.after(400, self.watch)

    def quit(self):
        try:
            self.tools_window.close()
        except Exception:
            self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    mutex = kernel.CreateMutexW(None, False, 'Local\\SaberToolsSingleInstance')
    if mutex and ctypes.get_last_error() == 183:
        return                                   # already open
    try:
        App().run()
    except Exception:
        import traceback
        (HERE / 'tools-error.log').write_text(traceback.format_exc(), encoding='utf-8')
        raise


if __name__ == '__main__':
    main()
