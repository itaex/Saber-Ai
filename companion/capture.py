"""PNG window-region capture using Windows GDI and Python's standard library."""
import ctypes as C
from ctypes import wintypes as W
import struct
import zlib


class BitmapHeader(C.Structure):
    _fields_ = [('size', W.DWORD), ('width', W.LONG), ('height', W.LONG), ('planes', W.WORD),
                ('bits', W.WORD), ('compression', W.DWORD), ('image_size', W.DWORD),
                ('xppm', W.LONG), ('yppm', W.LONG), ('colors', W.DWORD), ('important', W.DWORD)]


def png_chunk(kind, data):
    return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind+data) & 0xffffffff)


def capture(left, top, width, height, max_edge=1920, window=None):
    if width <= 0 or height <= 0 or width > 16000 or height > 16000:
        raise ValueError('Invalid window dimensions.')
    factor = min(1, max_edge / max(width, height))
    w, h = max(1, round(width*factor)), max(1, round(height*factor))
    u, g = C.windll.user32, C.windll.gdi32
    u.GetDC.argtypes, u.GetDC.restype = [W.HWND], W.HDC
    u.ReleaseDC.argtypes = [W.HWND, W.HDC]
    g.CreateCompatibleDC.argtypes, g.CreateCompatibleDC.restype = [W.HDC], W.HDC
    g.CreateDIBSection.argtypes = [W.HDC, C.POINTER(BitmapHeader), W.UINT, C.POINTER(C.c_void_p), W.HANDLE, W.DWORD]
    g.CreateDIBSection.restype = W.HBITMAP
    g.SelectObject.argtypes, g.SelectObject.restype = [W.HDC, W.HGDIOBJ], W.HGDIOBJ
    g.DeleteObject.argtypes = [W.HGDIOBJ]
    g.DeleteDC.argtypes = [W.HDC]
    g.SetStretchBltMode.argtypes = [W.HDC, C.c_int]
    g.StretchBlt.argtypes = [W.HDC, C.c_int, C.c_int, C.c_int, C.c_int, W.HDC, C.c_int, C.c_int, C.c_int, C.c_int, W.DWORD]
    dc = u.GetDC(None)
    memory = g.CreateCompatibleDC(dc)
    pixels = C.c_void_p()
    header = BitmapHeader(size=C.sizeof(BitmapHeader), width=w, height=-h, planes=1, bits=32)
    bitmap = g.CreateDIBSection(dc, C.byref(header), 0, C.byref(pixels), None, 0)
    previous = None
    source_dc=source_bitmap=source_previous=None
    try:
        if not bitmap or not pixels.value:
            raise RuntimeError('Windows could not allocate a screenshot.')
        previous = g.SelectObject(memory, bitmap)
        g.SetStretchBltMode(memory, 4)
        source,sx,sy=dc,left,top
        if window:
            u.GetWindowRect.argtypes=[W.HWND,C.POINTER(W.RECT)]
            u.PrintWindow.argtypes=[W.HWND,W.HDC,W.UINT]
            rect=W.RECT()
            if not u.GetWindowRect(window,C.byref(rect)):
                raise RuntimeError('Window disappeared during capture.')
            sw,sh=rect.right-rect.left,rect.bottom-rect.top
            if sw<=0 or sh<=0 or sw*sh>40000000:
                raise ValueError('Window dimensions are too large to capture.')
            source_dc=g.CreateCompatibleDC(dc)
            source_pixels=C.c_void_p()
            source_header=BitmapHeader(size=C.sizeof(BitmapHeader),width=sw,height=-sh,planes=1,bits=32)
            source_bitmap=g.CreateDIBSection(dc,C.byref(source_header),0,C.byref(source_pixels),None,0)
            if not source_bitmap:
                raise RuntimeError('Could not allocate the window capture.')
            source_previous=g.SelectObject(source_dc,source_bitmap)
            if not u.PrintWindow(window,source_dc,2):
                raise RuntimeError('This app does not support unobstructed window capture.')
            sample=C.string_at(source_pixels,sw*sh*4)[::max(4,(sw*sh//1000)*4)]
            if not sample or max(sample)-min(sample)<2:
                raise RuntimeError('Window capture was blank; use visible screen capture.')
            source,sx,sy=source_dc,left-rect.left,top-rect.top
        if not g.StretchBlt(memory, 0, 0, w, h, source, sx, sy, width, height, 0x00CC0020):
            raise RuntimeError('Windows could not capture the window region.')
        bgra = C.string_at(pixels, w*h*4)
        rgba = bytearray(len(bgra))
        rgba[0::4], rgba[1::4], rgba[2::4], rgba[3::4] = bgra[2::4], bgra[1::4], bgra[0::4], b'\xff'*(w*h)
        rows = b''.join(b'\x00'+rgba[y*w*4:(y+1)*w*4] for y in range(h))
        data = b'\x89PNG\r\n\x1a\n' + png_chunk(b'IHDR', struct.pack('!2I5B', w, h, 8, 6, 0, 0, 0))
        return data+png_chunk(b'IDAT', zlib.compress(rows))+png_chunk(b'IEND', b''), (w, h)
    finally:
        if source_previous:
            g.SelectObject(source_dc,source_previous)
        if source_bitmap:
            g.DeleteObject(source_bitmap)
        if source_dc:
            g.DeleteDC(source_dc)
        if previous:
            g.SelectObject(memory, previous)
        if bitmap:
            g.DeleteObject(bitmap)
        g.DeleteDC(memory)
        u.ReleaseDC(None, dc)


def capture_window(handle, region=None):
    """Call only from a cancellable helper: PrintWindow can block in other apps."""
    u=C.windll.user32
    u.GetWindowRect.argtypes=[W.HWND,C.POINTER(W.RECT)]
    u.IsIconic.argtypes=[W.HWND]
    if u.IsIconic(handle):
        raise RuntimeError('This window is minimized. Focus it before reading its pixels.')
    rect=W.RECT()
    if not u.GetWindowRect(handle,C.byref(rect)):
        raise RuntimeError('Window bounds are unavailable.')
    x,y,w,h=region or (rect.left,rect.top,rect.right-rect.left,rect.bottom-rect.top)
    if w<=0 or h<=0 or x<rect.left or y<rect.top or x+w>rect.right or y+h>rect.bottom:
        raise ValueError('The zoom region must be inside the observed window bounds.')
    method='window render (unobstructed)'
    try:
        png,size=capture(x,y,w,h,window=handle)
    except RuntimeError:
        png,size=capture(x,y,w,h)
        method='visible desktop pixels (overlapping windows may obscure content)'
    return png,{'origin':[x,y],'original_size':[w,h],'image_size':list(size),'capture_method':method,
               'window_bounds':[rect.left,rect.top,rect.right,rect.bottom]}
