"""Thread-local Windows DIBs. The returned image never aliases a reused bitmap."""
import ctypes as ct
from ctypes import wintypes as wt
from threading import local

import cv2
import numpy as np

_gdi = ct.WinDLL("gdi32", use_last_error=True)
_user = ct.WinDLL("user32", use_last_error=True)
_buffers = local()


def _api(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype = result
    fn.argtypes = args
    return fn


H, I, P = wt.HANDLE, ct.c_int, ct.c_void_p
_create = _api(_gdi,"CreateCompatibleDC",H,H)
_dib = _api(_gdi,"CreateDIBSection",H,H,P,wt.UINT,ct.POINTER(P),H,wt.DWORD)
_select = _api(_gdi,"SelectObject",H,H,H)
_delete = _api(_gdi,"DeleteObject",I,H)
_free = _api(_gdi,"DeleteDC",I,H)
_flush = _api(_gdi,"GdiFlush",I)
_blit = _api(_gdi,"BitBlt",I,H,I,I,I,I,H,I,I,wt.DWORD)
_print = _api(_user,"PrintWindow",I,H,H,wt.UINT)
_desktop = _api(_user,"GetDC",H,H)
_release = _api(_user,"ReleaseDC",I,H,H)


class Buffer:
    def __init__(self,w,h):
        self.size = w,h
        self.dc = _create(None)
        self.bitmap = self.previous = None
        if not self.dc:
            raise ct.WinError()
        # BITMAPINFOHEADER, negative height requests top-down BGRA.
        header = (ct.c_int32*10)(40,w,-h,1 | (32<<16))
        bits = P()
        self.bitmap = _dib(self.dc,header,0,ct.byref(bits),None,0)
        if not self.bitmap or not bits.value:
            raise ct.WinError()
        self.previous = _select(self.dc,self.bitmap)
        if not self.previous:
            raise ct.WinError()
        self.pixels = np.ctypeslib.as_array((ct.c_ubyte*(w*h*4)).from_address(bits.value)).reshape(h,w,4)

    def __del__(self):
        if self.dc:
            if self.previous:
                _select(self.dc,self.previous)
            if self.bitmap:
                _delete(self.bitmap)
            _free(self.dc)


def grab(hwnd, left, top, w, h, out_w, out_h):
    key = "window" if hwnd else ("band" if w>500 else "tile")
    buf = getattr(_buffers,key,None)
    if buf is None or buf.size != (w,h):
        buf = Buffer(w,h)
        setattr(_buffers,key,buf)
    if hwnd:
        ok = _print(hwnd,buf.dc,2) or _print(hwnd,buf.dc,0)
    else:
        src = _desktop(None)
        if not src:
            return None
        try:
            ok = _blit(buf.dc,0,0,w,h,src,left,top,0x00CC0020)
        finally:
            _release(None,src)
    if not ok or not _flush():
        return None
    frame = buf.pixels
    if (w,h) != (out_w,out_h):
        frame = cv2.resize(frame,(out_w,out_h),interpolation=cv2.INTER_AREA if w>out_w else cv2.INTER_CUBIC)
    return cv2.cvtColor(frame,cv2.COLOR_BGRA2BGR)
