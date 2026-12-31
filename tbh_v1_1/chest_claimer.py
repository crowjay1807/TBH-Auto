# TBH Auto — Fast White-Bubble Cluster Chest Detector & Chain Burst Clicker

import time
import cv2
import numpy as np
import win32api
import win32con

from .constants import (
    BLUE_BOX_THRESHOLD,
    BOX_BURST_CLICKS,
    BOX_MAX_CHAIN_BURSTS,
    BROWN_BOX_THRESHOLD,
)


class ChestClaimer:
    """
    Locates floating Blue and Brown reward chests in <1ms on empty frames via dense white-bubble
    cluster pre-filtering, and claims stacked chests using 8ms local-ROI chain burst clicking.
    """

    def __init__(self, engine):
        self.eng = engine

    def _has_chest_bubble_bg(self, img, pt: tuple[int, int], scale: float) -> bool:
        h, w = img.shape[:2]
        rx = max(14, self.eng._s(26, scale))
        ry_top = max(8, self.eng._s(14, scale))
        ry_bot = max(12, self.eng._s(24, scale))
        x1, y1 = max(0, pt[0] - rx), max(0, pt[1] - ry_top)
        x2, y2 = min(w, pt[0] + rx), min(h, pt[1] + ry_bot)
        patch = img[y1:y2, x1:x2]
        if patch.size == 0:
            return False
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        bright_light = np.count_nonzero((hsv[:, :, 2] >= 175) & (hsv[:, :, 1] <= 95))
        return float(bright_light) / max(1, patch.shape[0] * patch.shape[1]) >= 0.22

    def match_chests_in_region(self, img, sc: float = 1.0, reg=None) -> list:
        h, w = img.shape[:2]
        if reg is None:
            x1, y1, x2, y2 = 0, 0, w, h
        else:
            x1 = max(0, min(int(reg[0]), w - 1))
            y1 = max(0, min(int(reg[1]), h - 1))
            x2 = max(x1 + 1, min(int(reg[2]), w))
            y2 = max(y1 + 1, min(int(reg[3]), h))
        sub = img[y1:y2, x1:x2]
        if sub.size == 0:
            return []

        light = cv2.inRange(sub,(182,182,170),(255,255,255))
        if cv2.countNonZero(light) < 95:
            return []
        dense = cv2.compare(cv2.blur(light,(18,14)),115,cv2.CMP_GE)
        x,y,width,height = cv2.boundingRect(dense)
        if not width:
            return []
        tight_reg = (max(x1,x1+x-42), max(y1,y1+y-34),
                     min(x2,x1+x+width+41), min(y2,y1+y+height+33))

        cands = []
        if self.eng.cfg.get("auto_claim_blue", True):
            ok_b, pt_b, conf_b = self.eng.find_tpl(img, "chest_blue", sc, tight_reg, BLUE_BOX_THRESHOLD)
            if ok_b and pt_b is not None:
                cands.append((0, "blue", pt_b, conf_b, sc))
            else:
                ok_bi, pt_bi, conf_bi = self.eng.find_tpl(img, "chest_blue_icon", sc, tight_reg, 0.82)
                if ok_bi and pt_bi is not None and self._has_chest_bubble_bg(img, pt_bi, sc):
                    cands.append((0, "blue", (pt_bi[0], pt_bi[1] + self.eng._s(6, sc)), conf_bi, sc))

        if self.eng.cfg.get("auto_claim_brown", True):
            ok_n, pt_n, conf_n = self.eng.find_tpl(img, "chest_brown", sc, tight_reg, BROWN_BOX_THRESHOLD)
            if ok_n and pt_n is not None:
                cands.append((1, "brown", pt_n, conf_n, sc))
            else:
                ok_ni, pt_ni, conf_ni = self.eng.find_tpl(img, "chest_brown_icon", sc, tight_reg, 0.82)
                if ok_ni and pt_ni is not None and self._has_chest_bubble_bg(img, pt_ni, sc):
                    cands.append((1, "brown", (pt_ni[0], pt_ni[1] + self.eng._s(6, sc)), conf_ni, sc))
        return cands

    def burst_click_box_at(self, lx_1x: int, ly_1x: int, btype: str) -> bool:
        if self.eng.stop_event.is_set() or self.eng.hwnd is None:
            return False
        try:
            screen_x, screen_y = self.eng.to_screen_1x(lx_1x, ly_1x)
            if not self.eng.input_ctrl.is_safe_monitor_point(screen_x, screen_y):
                return False

            prev_pos = win32api.GetCursorPos()
            self.eng.input_ctrl.focus_window(self.eng.hwnd)

            w1x, h1x = self.eng.get_1x_window_dims()
            roi_pad_x, roi_pad_y = 85, 65
            cur_type = btype
            lx, ly = lx_1x, ly_1x

            deadline = time.perf_counter() + .170
            for chain in range(BOX_MAX_CHAIN_BURSTS):
                if chain and time.perf_counter() + .060 > deadline:
                    break
                if self.eng.stop_event.is_set():
                    break

                win32api.SetCursorPos((screen_x, screen_y))
                time.sleep(0.003)
                for _ in range(BOX_BURST_CLICKS):
                    if self.eng.stop_event.is_set():
                        break
                    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                    time.sleep(0.005)
                    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                    time.sleep(0.010)

                # Count only when the target disappears. Repeated clicks on the
                # same bubble must not advance the hidden bag threshold.
                if self.eng.stop_event.is_set():
                    break
                rx1, ry1 = max(0, lx - roi_pad_x), max(0, ly - roi_pad_y)
                rx2, ry2 = min(w1x, lx + roi_pad_x), min(h1x, ly + roi_pad_y)
                roi_im = self.eng.capture(sub_rect_1x=(rx1, ry1, rx2, ry2))
                if roi_im is None:
                    break
                re_cands = self.match_chests_in_region(roi_im, 1.0, None)
                if any(kind==cur_type and abs(rx1+pt[0]-lx)<=12 and abs(ry1+pt[1]-ly)<=12
                       for _,kind,pt,_,_ in re_cands):
                    break
                if cur_type=="blue":
                    self.eng.boxes_blue_count+=1
                else:
                    self.eng.boxes_brown_count+=1
                self.eng.chests_since_stash_check+=1
                if not re_cands or chain+1>=BOX_MAX_CHAIN_BURSTS or time.perf_counter()+.075>deadline:
                    break
                re_cands.sort(key=lambda x: (x[0], -x[3]))
                _, cur_type, (rcx, rcy), _, _ = re_cands[0]
                lx = (rx1 + rcx) - (4 if cur_type == "blue" else 0)
                ly = (ry1 + rcy) - 2
                screen_x, screen_y = self.eng.to_screen_1x(lx, ly)
                if not self.eng.input_ctrl.is_safe_monitor_point(screen_x, screen_y):
                    break

            if prev_pos is not None and self.eng.input_ctrl.is_safe_monitor_point(prev_pos[0], prev_pos[1]):
                time.sleep(0.003)
                win32api.SetCursorPos((int(prev_pos[0]), int(prev_pos[1])))
            return True
        except Exception:
            return False

    def claim_box(self, img, y_offset_1x: int = 0) -> tuple[bool, str]:
        if not self.eng.cfg.get("auto_claim_blue", True) and not self.eng.cfg.get("auto_claim_brown", True):
            return False, ""
        h, w = img.shape[:2]
        if y_offset_1x > 0 or h <= 340:
            cands = self.match_chests_in_region(img, 1.0, None)
            if not cands:
                return False, ""
            cands.sort(key=lambda x: (x[0], -x[3]))
            _, btype, (cx, cy), _, _ = cands[0]
            tx = cx - (4 if btype == "blue" else 0)
            ty = y_offset_1x + cy - 2
            ok = self.burst_click_box_at(tx, ty, btype)
            return ok, (btype if ok else "")

        band_h = min(h, 295)
        bottom_band = (0, max(0, h - band_h), w, h)
        top_band = (0, 0, w, band_h)
        search_regions = (
            [("top", top_band), ("bottom", bottom_band)]
            if self.eng.chest_band_hint == "top"
            else [("bottom", bottom_band), ("top", top_band)]
        )

        cands = []
        matched_band = None
        for bname, reg in search_regions:
            cands = self.match_chests_in_region(img, 1.0, reg)
            if cands:
                matched_band = bname
                break

        if not cands:
            return False, ""

        if matched_band in ("bottom", "top"):
            self.eng.chest_band_hint = matched_band

        cands.sort(key=lambda x: (x[0], -x[3]))
        _, btype, (cx, cy), _, _ = cands[0]
        tx = cx - (4 if btype == "blue" else 0)
        ty = cy - 2
        ok = self.burst_click_box_at(tx, ty, btype)
        return ok, (btype if ok else "")
