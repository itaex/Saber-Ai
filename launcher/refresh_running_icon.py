"""Refresh only Saber windows without interrupting their running conversation."""
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import json
import subprocess
import time

root=Path(__file__).resolve().parents[1]
u=C.windll.user32
u.LoadImageW.argtypes=[W.HINSTANCE,W.LPCWSTR,W.UINT,C.c_int,C.c_int,W.UINT]
u.LoadImageW.restype=W.HANDLE
u.SendMessageW.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM]
u.SendMessageW.restype=C.c_ssize_t
u.IsWindow.argtypes=[W.HWND]
u.GetWindowTextW.argtypes=[W.HWND,W.LPWSTR,C.c_int]
u.DestroyIcon.argtypes=[W.HICON]
callback=C.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
u.EnumWindows.argtypes=[callback,W.LPARAM]
windows=[]
@callback
def collect(hwnd,unused):
    name=C.create_unicode_buffer(256)
    u.GetWindowTextW(hwnd,name,256)
    if name.value=='Saber Companion' or name.value.startswith('Saber Companion · '):
        windows.append((hwnd,name.value))
    return True
u.EnumWindows(collect,0)
icons=[]
try:
    for size in (16,32):
        icon=u.LoadImageW(None,str(root/'animations/saber-portrait.ico'),1,size,size,0x10)
        if not icon:raise C.WinError()
        icons.append(icon)
    for hwnd,name in windows:
        for kind,icon in enumerate(icons):u.SendMessageW(hwnd,0x80,kind,icon)
        subprocess.run([str(root/'Saber.exe'),'--register-window',str(hwnd)],creationflags=0x08000000,timeout=10,check=True)
    (root/'data/icon-refresh.json').write_text(json.dumps({'updated':[name for _,name in windows]}),encoding='utf-8')
    # WM_SETICON uses these handles; retain them until the old windows close.
    while any(u.IsWindow(hwnd) for hwnd,_ in windows):time.sleep(5)
finally:
    for icon in icons:u.DestroyIcon(icon)
