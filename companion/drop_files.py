"""Windows Explorer file-drop support without extra Tk extensions.

The window procedure below is called by Windows from inside Tk's own event handling, so it must NOT call
anything in tkinter (that corrupts tkinter's thread state and kills the process with no error). It only
reads the dropped paths into a queue; a normal Tk timer hands them to the callback a moment later.
"""
import ctypes as C
import queue
from ctypes import wintypes as W

_ALIVE = []   # window procedures must outlive their windows; never let Python free one Windows may still call


class FileDrop:
    def __init__(self, window, callback):
        self.window = window
        self.callback = callback
        self.pending = queue.Queue()
        u, s = C.windll.user32, C.windll.shell32
        u.GetAncestor.argtypes, u.GetAncestor.restype = [W.HWND, W.UINT], W.HWND
        u.SetWindowLongPtrW.argtypes, u.SetWindowLongPtrW.restype = [W.HWND, C.c_int, C.c_void_p], C.c_void_p
        u.CallWindowProcW.argtypes, u.CallWindowProcW.restype = [C.c_void_p, W.HWND, W.UINT, W.WPARAM, W.LPARAM], C.c_ssize_t
        s.DragAcceptFiles.argtypes = [W.HWND, W.BOOL]
        s.DragQueryFileW.argtypes, s.DragQueryFileW.restype = [W.HANDLE, W.UINT, W.LPWSTR, W.UINT], W.UINT
        s.DragFinish.argtypes = [W.HANDLE]
        window.update_idletasks()
        self.handle = u.GetAncestor(window.winfo_id(), 2)
        proc = C.WINFUNCTYPE(C.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
        pending = self.pending

        def dispatch(hwnd, message, wp, lp):
            if message == 0x233:     # WM_DROPFILES: copy the paths out, nothing else
                paths = []
                try:
                    for i in range(min(s.DragQueryFileW(wp, 0xFFFFFFFF, None, 0), 8)):
                        size = s.DragQueryFileW(wp, i, None, 0)
                        buffer = C.create_unicode_buffer(size + 1)
                        s.DragQueryFileW(wp, i, buffer, size + 1)
                        paths.append(buffer.value)
                except Exception:
                    pass
                finally:
                    s.DragFinish(wp)
                pending.put(paths)
                return 0
            return u.CallWindowProcW(self.previous, hwnd, message, wp, lp)
        self.proc = proc(dispatch)
        self.previous = u.SetWindowLongPtrW(self.handle, -4, C.cast(self.proc, C.c_void_p))
        if not self.previous:
            raise C.WinError()
        _ALIVE.append(self)
        s.DragAcceptFiles(self.handle, True)
        self.poll()

    def poll(self):
        """Ordinary Tk timer: deliver dropped files to the callback safely."""
        try:
            while True:
                paths = self.pending.get_nowait()
                if paths:
                    self.callback(paths)
        except queue.Empty:
            pass
        except Exception as error:
            print('file drop callback failed:', error)
        try:
            if self.window.winfo_exists():
                self.window.after(150, self.poll)
        except Exception:
            pass

    def close(self):
        if self.previous:
            C.windll.shell32.DragAcceptFiles(self.handle, False)
            C.windll.user32.SetWindowLongPtrW(self.handle, -4, self.previous)
            self.previous = None
