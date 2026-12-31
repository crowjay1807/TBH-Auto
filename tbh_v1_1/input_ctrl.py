# TBH Auto — Win32 Mouse, Focus & Scroll Input Controller

import ctypes
import time
import win32api
import win32con
import win32gui
import win32process

from .constants import KERNEL32


class InputController:
    """
    Handles zero-swallow foreground window activation, multi-monitor safe bounds checking,
    Unity 60Hz-compatible left/right clicking, and ScrollRect mouse-wheel scrolling.
    """

    def __init__(self, stop_event):
        self.stop_event = stop_event

    def sleep(self, sec: float) -> bool:
        return not self.stop_event.wait(max(0.0, sec))

    @staticmethod
    def is_safe_monitor_point(sx: int, sy: int) -> bool:
        try:
            mon = win32api.MonitorFromPoint((int(sx), int(sy)), win32con.MONITOR_DEFAULTTONEAREST)
            ml, mt, mr, mb = win32api.GetMonitorInfo(mon)["Monitor"]
            if not (ml <= sx < mr and mt <= sy < mb):
                return False
            near_x = sx <= ml + 4 or sx >= mr - 5
            near_y = sy <= mt + 4 or sy >= mb - 5
            if near_x and near_y:
                return False
            return True
        except Exception:
            return True

    @staticmethod
    def focus_window(hwnd):
        if not hwnd:
            return
        try:
            fg = win32gui.GetForegroundWindow()
            if fg == hwnd:
                return
            fg_tid, _ = win32process.GetWindowThreadProcessId(fg) if fg else (0, 0)
            cur_tid = KERNEL32.GetCurrentThreadId() if KERNEL32 is not None else 0
            attached = False
            if fg_tid and cur_tid and fg_tid != cur_tid:
                attached = bool(ctypes.windll.user32.AttachThreadInput(cur_tid, fg_tid, True))
            try:
                win32gui.BringWindowToTop(hwnd)
                win32gui.SetForegroundWindow(hwnd)
            finally:
                if attached:
                    ctypes.windll.user32.AttachThreadInput(cur_tid, fg_tid, False)
            time.sleep(0.006)
        except Exception:
            pass

    @staticmethod
    def to_screen_from_img(hwnd, img, lx: int, ly: int) -> tuple[int, int]:
        wl, wt, wr, wb = win32gui.GetWindowRect(hwnd)
        ww, wh = max(1, wr - wl), max(1, wb - wt)
        sh, sw = img.shape[:2]
        return wl + int(round(lx * (ww / sw))), wt + int(round(ly * (wh / sh)))

    @staticmethod
    def to_screen_1x(hwnd, raw_scale: float, lx_1x: int, ly_1x: int) -> tuple[int, int]:
        wl, wt, _, _ = win32gui.GetWindowRect(hwnd)
        return wl + int(round(lx_1x * raw_scale)), wt + int(round(ly_1x * raw_scale))

    def click(
        self,
        hwnd,
        img,
        lx: int,
        ly: int,
        post_wait: float = 0.14,
        fast: bool = False,
        right_button: bool = False,
        park_away: bool = False,
    ) -> bool:
        if self.stop_event.is_set() or hwnd is None or img is None:
            return False
        try:
            screen_x, screen_y = self.to_screen_from_img(hwnd, img, lx, ly)
            if not self.is_safe_monitor_point(screen_x, screen_y):
                return False

            started = time.perf_counter()
            prev_pos = win32api.GetCursorPos()
            self.focus_window(hwnd)

            if self.stop_event.is_set():
                return False

            win32api.SetCursorPos((screen_x, screen_y))
            win32api.mouse_event(win32con.MOUSEEVENTF_MOVE, 0, 0, 0, 0)
            time.sleep(0.018 if fast else 0.020)
            if self.stop_event.is_set():
                return False
            down_flag = win32con.MOUSEEVENTF_RIGHTDOWN if right_button else win32con.MOUSEEVENTF_LEFTDOWN
            up_flag = win32con.MOUSEEVENTF_RIGHTUP if right_button else win32con.MOUSEEVENTF_LEFTUP
            win32api.mouse_event(down_flag, 0, 0, 0, 0)
            time.sleep(0.024 if fast else 0.026)
            win32api.mouse_event(up_flag, 0, 0, 0, 0)
            time.sleep(0.005)

            if park_away:
                px, py = self.to_screen_from_img(hwnd, img, img.shape[1] // 2, max(20, int(img.shape[0] * 0.27)))
                if self.is_safe_monitor_point(px, py):
                    win32api.SetCursorPos((px, py))
            elif prev_pos is not None and self.is_safe_monitor_point(prev_pos[0], prev_pos[1]):
                win32api.SetCursorPos((int(prev_pos[0]), int(prev_pos[1])))

            # Leave time for the next capture and visual verification.
            budget = .112 if fast else .125
            settle = min(post_wait, max(.035, budget - (time.perf_counter()-started)))
            return self.sleep(settle)
        except Exception:
            return False

    def wheel_scroll(
        self,
        hwnd,
        img,
        lx: int,
        ly: int,
        direction_down: bool,
        pulses: int = 12,
        post_wait: float = 0.18,
    ) -> bool:
        if self.stop_event.is_set() or hwnd is None or img is None:
            return False
        try:
            sx, sy = self.to_screen_from_img(hwnd, img, lx, ly)
            if not self.is_safe_monitor_point(sx, sy):
                return False
            started = time.perf_counter()
            prev_pos = win32api.GetCursorPos()
            self.focus_window(hwnd)

            win32api.SetCursorPos((sx, sy))
            time.sleep(0.018)
            if self.stop_event.is_set():
                return False
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            time.sleep(0.024)
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            time.sleep(0.018)

            delta = -120 if direction_down else 120
            # Group consecutive wheel detents so Windows timer granularity
            # cannot add one scheduler tick per detent on high-DPI systems.
            remaining = max(1, pulses)
            while remaining and not self.stop_event.is_set():
                count = min(3,remaining)
                win32api.mouse_event(win32con.MOUSEEVENTF_WHEEL,0,0,delta*count,0)
                remaining -= count
                if remaining:
                    time.sleep(.005)

            if prev_pos is not None and self.is_safe_monitor_point(prev_pos[0], prev_pos[1]):
                time.sleep(0.003)
                win32api.SetCursorPos((int(prev_pos[0]), int(prev_pos[1])))
            # Leave time for the next capture and visual verification.
            budget = .158
            settle = min(post_wait, max(.035, budget - (time.perf_counter()-started)))
            return self.sleep(settle)
        except Exception:
            return False
