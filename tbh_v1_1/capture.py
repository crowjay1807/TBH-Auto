# TBH Auto — DPI Setup, Window Discovery & Hybrid 1.0x-Normalized Capture

import ctypes
import os
import re
import cv2
import numpy as np
import win32api
import win32con
import win32gui
import win32process
import win32ui

from .constants import CAPTUREBLT

try:
    cv2.setNumThreads(2)
except Exception:
    pass


def enable_dpi_awareness():
    if os.name != "nt":
        return
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def find_game_window():
    matched = []
    own_pid = os.getpid()

    def enum_cb(hwnd, _):
        try:
            if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
                return True
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid == own_pid:
                return True
            title = str(win32gui.GetWindowText(hwnd) or "")
            norm = re.sub(r"[\s\-_:]+", "", title).lower()
            if "taskbarhero" in norm and "maa" not in norm and "tbhauto" not in norm:
                matched.append(hwnd)
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(enum_cb, None)
    except Exception:
        return None
    return matched[0] if matched else None


def capture_via_printwindow(hwnd, width: int, height: int):
    hwnd_dc = win32gui.GetWindowDC(hwnd)
    mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
    save_dc = mfc_dc.CreateCompatibleDC()
    bitmap = win32ui.CreateBitmap()
    try:
        bitmap.CreateCompatibleBitmap(mfc_dc, width, height)
        save_dc.SelectObject(bitmap)
        res = ctypes.windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), 2)
        if res != 1:
            res = ctypes.windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), 0)
        if res != 1:
            return None
        bmpinfo = bitmap.GetInfo()
        bmpstr = bitmap.GetBitmapBits(True)
        img = np.frombuffer(bmpstr, dtype=np.uint8)
        img.shape = (bmpinfo["bmHeight"], bmpinfo["bmWidth"], 4)
        return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    finally:
        try:
            win32gui.DeleteObject(bitmap.GetHandle())
        except Exception:
            pass
        try:
            save_dc.DeleteDC()
            mfc_dc.DeleteDC()
            win32gui.ReleaseDC(hwnd, hwnd_dc)
        except Exception:
            pass


def capture_via_desktop_bitblt(left: int, top: int, width: int, height: int):
    desk_dc = win32gui.GetDC(0)
    mfc_dc = win32ui.CreateDCFromHandle(desk_dc)
    save_dc = mfc_dc.CreateCompatibleDC()
    bitmap = win32ui.CreateBitmap()
    try:
        bitmap.CreateCompatibleBitmap(mfc_dc, width, height)
        save_dc.SelectObject(bitmap)
        save_dc.BitBlt((0, 0), (width, height), mfc_dc, (left, top), win32con.SRCCOPY | CAPTUREBLT)
        bmpinfo = bitmap.GetInfo()
        bmpstr = bitmap.GetBitmapBits(True)
        img = np.frombuffer(bmpstr, dtype=np.uint8)
        img.shape = (bmpinfo["bmHeight"], bmpinfo["bmWidth"], 4)
        return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    except Exception:
        return None
    finally:
        try:
            win32gui.DeleteObject(bitmap.GetHandle())
        except Exception:
            pass
        try:
            save_dc.DeleteDC()
            mfc_dc.DeleteDC()
            win32gui.ReleaseDC(0, desk_dc)
        except Exception:
            pass


def capture_rect_1x(
    hwnd,
    raw_scale: float = 1.0,
    sub_rect_1x: tuple[int, int, int, int] | None = None,
):
    """
    Hybrid 1.0x-normalized capture:
    - When sub_rect_1x is specified (high-frequency chest band & 8ms burst-click ROI): uses Work-area-clamped
      Desktop BitBlt (excludes Windows taskbar, 6x-40x faster than full PrintWindow!).
    - When sub_rect_1x is None (full UI panels STASH/HERO/CUBE/PORTAL): uses PrintWindow so transparent
      overlay areas stay [0,0,0] black and overlapping windows never cover game slots.
    """
    if win32gui.IsIconic(hwnd):
        return None
    wl, wt, wr, wb = win32gui.GetWindowRect(hwnd)
    ww, wh = wr - wl, wb - wt
    if ww <= 10 or wh <= 10:
        return None

    sc = max(0.5, float(raw_scale))
    out_full_w = max(16, int(round(ww / sc)))
    out_full_h = max(16, int(round(wh / sc)))

    if sub_rect_1x is not None:
        rx1 = max(0, min(int(sub_rect_1x[0]), out_full_w - 2))
        ry1 = max(0, min(int(sub_rect_1x[1]), out_full_h - 2))
        rx2 = max(rx1 + 2, min(int(sub_rect_1x[2]), out_full_w))
        ry2 = max(ry1 + 2, min(int(sub_rect_1x[3]), out_full_h))
        src_l = wl + int(round(rx1 * sc))
        src_t = wt + int(round(ry1 * sc))
        src_r = min(wr, wl + int(round(rx2 * sc)))
        src_b = min(wb, wt + int(round(ry2 * sc)))
        out_w, out_h = rx2 - rx1, ry2 - ry1
        try:
            mon = win32api.MonitorFromWindow(hwnd, win32con.MONITOR_DEFAULTTONEAREST)
            minfo = win32api.GetMonitorInfo(mon)
            ml, mt, mr, mb = minfo.get("Work") or minfo["Monitor"]
            cl, ct = max(src_l, ml), max(src_t, mt)
            cr, cb = min(src_r, mr), min(src_b, mb)
            cw, ch = cr - cl, cb - ct
            if cw > 8 and ch > 8:
                desk_dc = win32gui.GetDC(0)
                mfc_dc = win32ui.CreateDCFromHandle(desk_dc)
                save_dc = mfc_dc.CreateCompatibleDC()
                bitmap = win32ui.CreateBitmap()
                try:
                    bitmap.CreateCompatibleBitmap(mfc_dc, cw, ch)
                    save_dc.SelectObject(bitmap)
                    save_dc.BitBlt((0, 0), (cw, ch), mfc_dc, (cl, ct), win32con.SRCCOPY)
                    bmpstr = bitmap.GetBitmapBits(True)
                    raw_arr = np.frombuffer(bmpstr, dtype=np.uint8).reshape((ch, cw, 4))[:, :, :3]
                    if int(np.max(raw_arr)) >= 8:
                        tw = max(4, int(round(cw / sc)))
                        th = max(4, int(round(ch / sc)))
                        if abs(sc - 1.0) > 0.03 and (tw != cw or th != ch):
                            interp = cv2.INTER_AREA if sc > 1.0 else cv2.INTER_CUBIC
                            arr = cv2.resize(raw_arr, (tw, th), interpolation=interp)
                        else:
                            arr = raw_arr.copy()
                        if tw == out_w and th == out_h:
                            return arr
                        full = np.zeros((out_h, out_w, 3), dtype=np.uint8)
                        ox = max(0, int(round((cl - src_l) / sc)))
                        oy = max(0, int(round((ct - src_t) / sc)))
                        eh = min(th, out_h - oy)
                        ew = min(tw, out_w - ox)
                        if eh > 0 and ew > 0:
                            full[oy : oy + eh, ox : ox + ew] = arr[:eh, :ew]
                        return full
                finally:
                    try:
                        win32gui.DeleteObject(bitmap.GetHandle())
                    except Exception:
                        pass
                    try:
                        save_dc.DeleteDC()
                        mfc_dc.DeleteDC()
                        win32gui.ReleaseDC(0, desk_dc)
                    except Exception:
                        pass
        except Exception:
            pass

    raw = capture_via_printwindow(hwnd, ww, wh)
    if raw is None or int(np.max(raw)) < 8:
        raw = capture_via_desktop_bitblt(wl, wt, ww, wh)
    if raw is None:
        return None

    if abs(sc - 1.0) > 0.03:
        interp = cv2.INTER_AREA if sc > 1.0 else cv2.INTER_CUBIC
        norm = cv2.resize(raw, (out_full_w, out_full_h), interpolation=interp)
    else:
        norm = raw

    if sub_rect_1x is not None:
        return norm[ry1:ry2, rx1:rx2].copy()
    return norm


def capture_hwnd(hwnd):
    return capture_rect_1x(hwnd, raw_scale=1.0, sub_rect_1x=None)
