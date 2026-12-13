"""Smooth runtime sprite rendering through Windows GDI+ (no Pillow dependency)."""
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import uuid


class Startup(C.Structure):
    _fields_ = [('version', W.UINT), ('callback', C.c_void_p), ('no_thread', W.BOOL), ('no_codecs', W.BOOL)]


def render_sprites(source, size, directory, grid=3):
    api = C.WinDLL('gdiplus')
    ptr = C.c_void_p
    api.GdiplusStartup.argtypes = [C.POINTER(C.c_size_t), C.POINTER(Startup), ptr]
    api.GdiplusShutdown.argtypes = [C.c_size_t]
    api.GdipLoadImageFromFile.argtypes = [W.LPCWSTR, C.POINTER(ptr)]
    api.GdipGetImageWidth.argtypes = [ptr, C.POINTER(W.UINT)]
    api.GdipGetImageHeight.argtypes = [ptr, C.POINTER(W.UINT)]
    api.GdipCloneBitmapAreaI.argtypes = [C.c_int, C.c_int, C.c_int, C.c_int, C.c_int, ptr, C.POINTER(ptr)]
    api.GdipCreateBitmapFromScan0.argtypes = [C.c_int, C.c_int, C.c_int, C.c_int, ptr, C.POINTER(ptr)]
    api.GdipGetImageGraphicsContext.argtypes = [ptr, C.POINTER(ptr)]
    api.GdipSetInterpolationMode.argtypes = [ptr, C.c_int]
    api.GdipSetPixelOffsetMode.argtypes = [ptr, C.c_int]
    api.GdipGraphicsClear.argtypes = [ptr, W.DWORD]
    api.GdipDrawImageRectI.argtypes = [ptr, ptr, C.c_int, C.c_int, C.c_int, C.c_int]
    api.GdipSaveImageToFile.argtypes = [ptr, W.LPCWSTR, ptr, ptr]
    api.GdipDeleteGraphics.argtypes = [ptr]
    api.GdipDisposeImage.argtypes = [ptr]

    def check(status):
        if status:
            raise RuntimeError(f'Windows image renderer returned error {status}.')

    token = C.c_size_t()
    check(api.GdiplusStartup(C.byref(token), C.byref(Startup(version=1)), None))
    sheet = ptr()
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    encoder = (C.c_byte*16).from_buffer_copy(uuid.UUID('557cf406-1a04-11d3-9a73-0000f81ef32e').bytes_le)
    paths = []
    try:
        check(api.GdipLoadImageFromFile(str(Path(source).resolve()), C.byref(sheet)))
        width, height = W.UINT(), W.UINT()
        check(api.GdipGetImageWidth(sheet, C.byref(width)))
        check(api.GdipGetImageHeight(sheet, C.byref(height)))
        for index in range(grid*grid):
            row, col = divmod(index, grid)
            x, y = round(col*width.value/grid), round(row*height.value/grid)
            sw, sh = round((col+1)*width.value/grid)-x, round((row+1)*height.value/grid)-y
            sprite, output, graphics = ptr(), ptr(), ptr()
            try:
                check(api.GdipCloneBitmapAreaI(x,y,sw,sh,0x26200A,sheet,C.byref(sprite)))
                check(api.GdipCreateBitmapFromScan0(size[0],size[1],0,0x26200A,None,C.byref(output)))
                check(api.GdipGetImageGraphicsContext(output,C.byref(graphics)))
                check(api.GdipGraphicsClear(graphics,0))
                check(api.GdipSetInterpolationMode(graphics,7))
                check(api.GdipSetPixelOffsetMode(graphics,4))
                check(api.GdipDrawImageRectI(graphics,sprite,0,0,*size))
                path=directory/f'pose-{index}.png'
                check(api.GdipSaveImageToFile(output,str(path.resolve()),C.byref(encoder),None))
                paths.append(path)
            finally:
                if graphics: api.GdipDeleteGraphics(graphics)
                if output: api.GdipDisposeImage(output)
                if sprite: api.GdipDisposeImage(sprite)
    finally:
        if sheet: api.GdipDisposeImage(sheet)
        api.GdiplusShutdown(token)
    return paths
