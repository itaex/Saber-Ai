"""Give the taskbar a stable app identity and the correct pinned relaunch target."""
import ctypes,subprocess
from .backend import ROOT,HIDDEN

def taskbar_window(window):
    """Make the visible mini window a taskbar app even when its root is hidden."""
    u=ctypes.windll.user32
    window.update_idletasks()
    u.GetAncestor.argtypes=[ctypes.c_void_p,ctypes.c_uint];u.GetAncestor.restype=ctypes.c_void_p
    u.GetWindowLongPtrW.argtypes=[ctypes.c_void_p,ctypes.c_int];u.GetWindowLongPtrW.restype=ctypes.c_ssize_t
    u.SetWindowLongPtrW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_ssize_t];u.SetWindowLongPtrW.restype=ctypes.c_ssize_t
    handle=u.GetAncestor(window.winfo_id(),2)
    style=u.GetWindowLongPtrW(handle,-20)
    u.SetWindowLongPtrW(handle,-20,(style & ~0x80)|0x40000)
    register_window(window)

def register_window(window):
    icon=ROOT/'animations/saber-portrait.ico'
    if icon.is_file():window.iconbitmap(bitmap=str(icon),default=str(icon))
    if not (ROOT/'Saber.exe').is_file():return
    u=ctypes.windll.user32
    u.GetAncestor.argtypes=[ctypes.c_void_p,ctypes.c_uint];u.GetAncestor.restype=ctypes.c_void_p
    window.update_idletasks()
    handle=u.GetAncestor(window.winfo_id(),2)
    subprocess.Popen([str(ROOT/'Saber.exe'),'--register-window',str(handle)],creationflags=HIDDEN)
