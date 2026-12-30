# TBH Auto — Sequential Map Farming via PORTAL

import time
import cv2
import numpy as np

from .constants import (
    DIFFICULTY_ORDER,
    DIFFICULTY_VN,
    PORTAL_CHAPTER_OFFSETS,
    PORTAL_DIFF_FIRST_ROW_DY,
    PORTAL_DIFF_PILL_OFFSET,
    PORTAL_DIFF_ROW_STEP_Y,
)


class PortalNavigator:
    """
    Opens PORTAL via the blue dock crystal, selects Difficulty ('Bình thường', 'Ác mộng', 'Địa ngục', 'Khổ ải')
    and Chapter ('Chương 1..3'), scrolls & selects Stages ('1-1..3-10'), and advances through the map sequence.
    """

    def __init__(self, engine):
        self.eng = engine

    def detect_difficulty(self, img, portal_pt, scale: float = 1.0) -> str | None:
        px, py = portal_pt
        pill_reg = (
            px - self.eng._s(80, scale),
            py + self.eng._s(26, scale),
            px + self.eng._s(80, scale),
            py + self.eng._s(68, scale),
        )
        best_diff = None
        best_conf = 0.0
        for d in DIFFICULTY_ORDER:
            _, _, conf = self.eng.find_tpl(img, f"vn_anchor_{d}", scale, pill_reg, 0.78)
            if conf > best_conf:
                best_conf = conf
                best_diff = d
        if best_conf >= 0.82:
            return best_diff

        skull_reg = (
            px - self.eng._s(68, scale),
            py + self.eng._s(30, scale),
            px - self.eng._s(20, scale),
            py + self.eng._s(64, scale),
        )
        sk_scores = {d: self.eng.find_tpl(img, f"skull_{d}", scale, skull_reg, 0.65)[2] for d in DIFFICULTY_ORDER}

        cx1 = max(0, px - self.eng._s(18, scale))
        cx2 = min(img.shape[1], px + self.eng._s(35, scale))
        cy1 = max(0, py + self.eng._s(39, scale))
        cy2 = min(img.shape[0], py + self.eng._s(55, scale))
        patch = img[cy1:cy2, cx1:cx2]
        if patch.size > 0:
            mb = float(np.mean(patch[:, :, 0]))
            mg = float(np.mean(patch[:, :, 1]))
            mr = float(np.mean(patch[:, :, 2]))
            if mb - mr >= 18.0:
                return "nightmare"
            if mr >= 95.0 and mr - mg >= 52.0 and sk_scores.get("torment", 0) >= 0.55:
                return "torment"

        best_sk = max(sk_scores.items(), key=lambda kv: kv[1])
        if best_sk[1] >= 0.78:
            return best_sk[0]
        return best_diff if best_conf >= 0.72 else None

    def select_difficulty(self, img, portal_pt, target_diff: str, scale: float = 1.0):
        curr = self.detect_difficulty(img, portal_pt, scale)
        if curr == target_diff:
            return img, True

        px, py = portal_pt
        pill_x = px + self.eng._s(PORTAL_DIFF_PILL_OFFSET[0], scale)
        pill_y = py + self.eng._s(PORTAL_DIFF_PILL_OFFSET[1], scale)
        if not self.eng.click(img, pill_x, pill_y, post_wait=0.18, fast=True, park_away=True):
            return img, False

        dd_img = self.eng.capture()
        if dd_img is None:
            return img, False

        dd_reg = (
            px - self.eng._s(80, scale),
            py + self.eng._s(60, scale),
            px + self.eng._s(80, scale),
            py + self.eng._s(168, scale),
        )
        clicked = False
        for k in (f"vn_tab_{target_diff}",):
            ok_t, pt_t, _ = self.eng.find_tpl(dd_img, k, scale, dd_reg, 0.78)
            if ok_t and pt_t is not None:
                self.eng.click(dd_img, pt_t[0], pt_t[1], post_wait=0.22, fast=True, park_away=True)
                clicked = True
                break

        if not clicked:
            skull_col = (
                px - self.eng._s(75, scale),
                py + self.eng._s(60, scale),
                px - self.eng._s(30, scale),
                py + self.eng._s(168, scale),
            )
            ok_s, pt_s, _ = self.eng.find_tpl(dd_img, f"skull_{target_diff}", scale, skull_col, 0.80)
            if ok_s and pt_s is not None:
                self.eng.click(dd_img, pt_s[0] + self.eng._s(35, scale), pt_s[1], post_wait=0.22, fast=True, park_away=True)
                clicked = True

        if not clicked and target_diff in DIFFICULTY_ORDER:
            row_idx = DIFFICULTY_ORDER.index(target_diff)
            opt_y = pill_y + self.eng._s(PORTAL_DIFF_FIRST_ROW_DY + row_idx * PORTAL_DIFF_ROW_STEP_Y, scale)
            self.eng.click(dd_img, pill_x, opt_y, post_wait=0.22, fast=True, park_away=True)

        after = self.eng.capture()
        if after is None:
            return dd_img, False

        verified = self.detect_difficulty(after, portal_pt, scale)
        if verified != target_diff and self.eng.sleep(0.07):
            after_retry = self.eng.capture()
            if after_retry is not None:
                after = after_retry
                verified = self.detect_difficulty(after, portal_pt, scale)
        if verified == target_diff:
            return after, True

        self.eng.click(after, px - self.eng._s(135, scale), py + self.eng._s(47, scale), post_wait=0.12, fast=True)
        after2 = self.eng.capture()
        return (after2 if after2 is not None else after), False

    def _is_chapter_highlighted(self, img, cx: int, cy: int, scale: float) -> bool:
        hw, hh = max(12, self.eng._s(26, scale)), max(6, self.eng._s(10, scale))
        h, w = img.shape[:2]
        x1, y1 = max(0, cx - hw), max(0, cy - hh)
        x2, y2 = min(w, cx + hw), min(h, cy + hh)
        box = img[y1:y2, x1:x2]
        if box.size == 0:
            return False
        hsv = cv2.cvtColor(box, cv2.COLOR_BGR2HSV)
        orange_px = np.count_nonzero(
            (hsv[:, :, 0] >= 8) & (hsv[:, :, 0] <= 25) & (hsv[:, :, 1] >= 120) & (hsv[:, :, 2] >= 135)
        )
        return float(orange_px) / max(1, box.shape[0] * box.shape[1]) >= 0.24

    def select_chapter(self, img, portal_pt, chapter_key: str, scale: float = 1.0):
        if chapter_key not in PORTAL_CHAPTER_OFFSETS:
            return img, False
        px, py = portal_pt
        dx, dy = PORTAL_CHAPTER_OFFSETS[chapter_key]
        tx = px + self.eng._s(dx, scale)
        ty = py + self.eng._s(dy, scale)
        if self._is_chapter_highlighted(img, tx, ty, scale):
            return img, True
        if not self.eng.click(img, tx, ty, post_wait=0.18, fast=True, park_away=True):
            return img, False
        after = self.eng.capture()
        return (after if after is not None else img), True

    def try_click_visible_stage(self, img, portal_pt, level_str: str, scale: float = 1.0) -> tuple[bool, bool]:
        px, py = portal_pt
        map_reg = (
            px - self.eng._s(152, scale),
            py + self.eng._s(104, scale),
            px + self.eng._s(152, scale),
            py + self.eng._s(415, scale),
        )
        ch_num, st_num = level_str.split("-")
        tpl_key = f"level_{int(ch_num)}_{int(st_num)}"
        ok_lv, box_info, _ = self.eng.find_tpl_box(img, tpl_key, scale, map_reg, threshold=0.84, use_gray=True)
        if not ok_lv or box_info is None:
            return False, False

        (lcx, lcy), (lx1, ly1), (tw, th) = box_info
        txt_patch = img[max(0, ly1) : min(img.shape[0], ly1 + th), max(0, lx1) : min(img.shape[1], lx1 + tw)]
        if txt_patch.size > 0:
            hsv = cv2.cvtColor(txt_patch, cv2.COLOR_BGR2HSV)
            green_txt = np.count_nonzero(
                (hsv[:, :, 0] >= 42) & (hsv[:, :, 0] <= 85) & (hsv[:, :, 1] >= 100) & (hsv[:, :, 2] >= 120)
            )
            if float(green_txt) / max(1, txt_patch.shape[0] * txt_patch.shape[1]) >= 0.16:
                return True, True

        dot_reg = (
            max(map_reg[0], lx1 - self.eng._s(29, scale)),
            max(map_reg[1], lcy - self.eng._s(13, scale)),
            max(map_reg[0] + 4, lx1 + 2),
            min(map_reg[3], lcy + self.eng._s(13, scale)),
        )
        ok_g, _, _ = self.eng.find_tpl(img, "level_dot_green", scale, dot_reg, 0.64)
        if ok_g:
            return True, True

        ok_w, w_pt, _ = self.eng.find_tpl(img, "level_dot_white", scale, dot_reg, 0.60)
        if not ok_w or w_pt is None:
            w_pt = (lx1 - self.eng._s(14, scale), lcy)

        if not self.eng.click(img, w_pt[0], w_pt[1], post_wait=0.22, fast=True, park_away=True):
            return True, False

        for _ in range(2):
            after = self.eng.capture()
            if after is None:
                return True, False
            ok_g2, _, _ = self.eng.find_tpl(after, "level_dot_green", scale, dot_reg, 0.62)
            if ok_g2:
                return True, True
            ok_lv2, box2, _ = self.eng.find_tpl_box(after, tpl_key, scale, map_reg, threshold=0.82, use_gray=True)
            if ok_lv2 and box2 is not None:
                _, (ax1, ay1), (atw, ath) = box2
                ap = after[max(0, ay1) : min(after.shape[0], ay1 + ath), max(0, ax1) : min(after.shape[1], ax1 + atw)]
                if ap.size > 0:
                    hsv2 = cv2.cvtColor(ap, cv2.COLOR_BGR2HSV)
                    gt2 = np.count_nonzero(
                        (hsv2[:, :, 0] >= 42) & (hsv2[:, :, 0] <= 85) & (hsv2[:, :, 1] >= 100) & (hsv2[:, :, 2] >= 120)
                    )
                    if float(gt2) / max(1, ap.shape[0] * ap.shape[1]) >= 0.14:
                        return True, True
            if not self.eng.sleep(0.07):
                break
        return True, False

    def navigate_to_map(self, route: dict) -> bool:
        self.eng.meter.reset()
        diff = str(route.get("difficulty", "normal")).lower()
        level_str = str(route.get("level", "1-1")).strip()
        if self.eng.tpl("level_" + level_str.replace("-", "_")) is None:
            self.eng.log(f"Chưa có mẫu {level_str}. Dùng nút Học màn trong tab Treo Map.")
            return False
        ch_num = int(level_str.split("-")[0])
        chapter_key = f"chapter_{ch_num}"
        diff_vn = DIFFICULTY_VN.get(diff, diff)

        self.eng.is_busy_action = True
        self.eng.busy_label = f"Tới {diff_vn} {level_str}..."
        self.eng.log(f"Đang mở Cổng dịch chuyển -> {diff_vn} | Chương {ch_num} | Màn {level_str}")

        img = self.eng.capture()
        if img is None or self.eng.stop_event.is_set():
            return False
        scale = 1.0

        img, p = self.eng.panels.ensure_panel(img, "portal", scale)
        if not p["portal"][0] or p["portal"][1] is None:
            self.eng.log("Không mở được bảng PORTAL (Cổng dịch chuyển).")
            return False
        portal_pt = p["portal"][1]

        img, ok_diff = self.select_difficulty(img, portal_pt, diff, scale)
        if not ok_diff:
            self.eng.log(f"Không chọn được độ khó '{diff_vn}' (có thể chưa mở khóa) -> bỏ qua màn này.")
            return False

        p = self.eng.panels.detect_panels(img, scale)
        if p["portal"][0] and p["portal"][1] is not None:
            portal_pt = p["portal"][1]

        img, ok_ch = self.select_chapter(img, portal_pt, chapter_key, scale)
        if not ok_ch:
            self.eng.log(f"Không chọn được Chương {ch_num}.")
            return False

        _, sel_ok = self.try_click_visible_stage(img, portal_pt, level_str, scale)
        if not sel_ok:
            px, py = portal_pt
            scroll_x, scroll_y = px, py + self.eng._s(255, scale)
            first_down = ch_num == 2
            self.eng.wheel_scroll(img, scroll_x, scroll_y, direction_down=not first_down, pulses=18, post_wait=0.18)
            img = self.eng.capture()
            if img is not None:
                _, sel_ok = self.try_click_visible_stage(img, portal_pt, level_str, scale)

            if not sel_ok:
                for _ in range(5):
                    if self.eng.stop_event.is_set():
                        break
                    self.eng.wheel_scroll(img, scroll_x, scroll_y, direction_down=first_down, pulses=8, post_wait=0.18)
                    img = self.eng.capture()
                    if img is None:
                        break
                    _, sel_ok = self.try_click_visible_stage(img, portal_pt, level_str, scale)
                    if sel_ok:
                        break

        if sel_ok:
            self.eng.current_map_label = f"{diff_vn} {level_str}"
            if self.eng.is_running():
                self.eng.meter.begin(self.eng.current_map_label)
            self.eng.map_started_at = time.time()
            self.eng.map_no_blue_clears = 0
            self.eng.map_blue_seen_this_stage = False
            self.eng.map_last_clear_t = time.time()
            self.eng.log(f"Đã vào treo map: {self.eng.current_map_label}")
            return True

        self.eng.log(f"Không tìm thấy hoặc chưa mở khóa màn {diff_vn} {level_str}.")
        return False

    def detect_stage_clear(self, img, scale: float = 1.0) -> bool:
        h, w = img.shape[:2]
        band_h = max(240, self.eng._s(310, scale))
        regs = [(0, max(0, h - band_h), w, h), (0, 0, w, min(h, band_h))]
        if self.eng.chest_band_hint == "top":
            regs.reverse()
        for reg in regs:
            ok, _, _ = self.eng.find_tpl(img, "round_done", scale, reg, 0.78)
            if ok:
                return True
        return False

    def advance_to_next_map(self, reason: str):
        seq = self.eng.cfg.get("map_sequence") or []
        if not seq:
            return
        total = len(seq)
        loop_seq = bool(self.eng.cfg.get("map_loop_sequence", True))

        for _attempt in range(total):
            next_idx = self.eng.current_map_idx + 1
            if next_idx >= total:
                if not loop_seq:
                    self.eng.log("Đã hoàn thành màn cuối trong danh sách treo map -> tiếp tục giữ màn này.")
                    self.eng.map_started_at = time.time()
                    self.eng.map_no_blue_clears = 0
                    self.eng.map_blue_seen_this_stage = False
                    return
                next_idx = 0
            self.eng.current_map_idx = next_idx
            route = seq[self.eng.current_map_idx]
            self.eng.log(f"Chuyển map kế tiếp ({reason}) -> #{self.eng.current_map_idx + 1}/{total}")
            if self.navigate_to_map(route):
                if self.eng.cfg.get("auto_hide_game_ui", True):
                    self.eng.panels.hide_game_ui()
                return

        self.eng.map_started_at = time.time()
