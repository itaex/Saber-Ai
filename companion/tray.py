"""Small native Windows tray icon. Uses system DLLs only."""
import ctypes as C
from ctypes import wintypes as W
import threading

WNDPROC = C.WINFUNCTYPE(C.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class WNDCLASS(C.Structure):
    _fields_ = [('style', W.UINT), ('proc', WNDPROC), ('cls_extra', C.c_int), ('wnd_extra', C.c_int),
                ('instance', W.HINSTANCE), ('icon', W.HICON), ('cursor', W.HANDLE), ('background', W.HBRUSH),
                ('menu', W.LPCWSTR), ('name', W.LPCWSTR)]


class Notify(C.Structure):
    _fields_ = [('size', W.DWORD), ('hwnd', W.HWND), ('id', W.UINT), ('flags', W.UINT),
                ('callback', W.UINT), ('icon', W.HICON), ('tip', W.WCHAR*128),
                ('state', W.DWORD), ('state_mask', W.DWORD), ('info', W.WCHAR*256),
                ('timeout', W.UINT), ('info_title', W.WCHAR*64), ('info_flags', W.DWORD),
                ('guid', C.c_byte*16), ('balloon_icon', W.HICON)]


class Tray:
    def __init__(self, events):
        self.events = events
        self.hwnd = None
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def stop(self):
        if self.hwnd:
            C.windll.user32.PostMessageW(self.hwnd, 0x10, 0, 0)

    def run(self):
        u, k, shell = C.windll.user32, C.windll.kernel32, C.windll.shell32
        k.GetModuleHandleW.restype = W.HMODULE
        u.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
        u.DefWindowProcW.restype = C.c_ssize_t
        u.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, C.c_int, C.c_int, C.c_int, C.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
        u.CreateWindowExW.restype = W.HWND
        u.LoadIconW.argtypes = [W.HINSTANCE, C.c_void_p]
        u.LoadIconW.restype = W.HICON
        u.CreatePopupMenu.restype = W.HMENU
        u.AppendMenuW.argtypes = [W.HMENU, W.UINT, C.c_size_t, W.LPCWSTR]
        u.TrackPopupMenu.argtypes = [W.HMENU, W.UINT, C.c_int, C.c_int, C.c_int, W.HWND, C.c_void_p]
        u.DestroyMenu.argtypes = [W.HMENU]
        u.SetForegroundWindow.argtypes = [W.HWND]
        u.DestroyWindow.argtypes = [W.HWND]
        u.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
        shell.Shell_NotifyIconW.argtypes = [W.DWORD, C.POINTER(Notify)]
        instance = k.GetModuleHandleW(None)

        @WNDPROC
        def procedure(hwnd, message, wparam, lparam):
            if message == 0x8001:
                if lparam == 0x202:
                    self.events.put(('show', None))
                elif lparam == 0x205:
                    point = W.POINT()
                    u.GetCursorPos(C.byref(point))
                    menu = u.CreatePopupMenu()
                    u.AppendMenuW(menu, 0, 1, 'Show Saber')
                    u.AppendMenuW(menu, 0, 2, 'Quit Saber')
                    u.SetForegroundWindow(hwnd)
                    selected = u.TrackPopupMenu(menu, 0x100, point.x, point.y, 0, hwnd, None)
                    u.DestroyMenu(menu)
                    if selected:
                        self.events.put(('show' if selected == 1 else 'quit', None))
                return 0
            if message == 0x10:
                shell.Shell_NotifyIconW(2, C.byref(self.notification))
                u.DestroyWindow(hwnd)
                return 0
            if message == 2:
                u.PostQuitMessage(0)
                return 0
            return u.DefWindowProcW(hwnd, message, wparam, lparam)

        self.callback = procedure
        name = 'SaberPythonTray'
        wc = WNDCLASS(proc=procedure, instance=instance, name=name)
        u.RegisterClassW(C.byref(wc))
        self.hwnd = u.CreateWindowExW(0, name, name, 0, 0, 0, 0, 0, None, None, instance, None)
        if not self.hwnd:
            self.events.put(('tray_error', 'The tray window could not be created.'))
            return
        self.notification = Notify(size=C.sizeof(Notify), hwnd=self.hwnd, id=1, flags=7,
                                   callback=0x8001, icon=u.LoadIconW(None, 32512), tip='Saber Companion · click to show')
        if not shell.Shell_NotifyIconW(0, C.byref(self.notification)):
            self.events.put(('tray_error', 'The tray icon could not be added.'))
        message = W.MSG()
        while u.GetMessageW(C.byref(message), None, 0, 0) > 0:
            u.TranslateMessage(C.byref(message))
            u.DispatchMessageW(C.byref(message))
