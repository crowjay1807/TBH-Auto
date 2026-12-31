# TBH Auto — Smart Stash Sorter (Materials -> Stash 1, Weapons/Equipment -> Stash 2, 3...)

import re
import time
import cv2
import numpy as np

from .config_store import app_dir
from .constants import (
    HERO_BAG_GRID_OFFSET,
    STASH_GRID_OFFSET,
    STASH_TAB_FIRST_OFFSET,
    STASH_TAB_PITCH_X,
)


class StashSorter:
    """
    Manages Stash tabs, sorts stashes, and performs multi-pass verified Material vs Equipment routing
    for Free/Non-DLC players so 100% of materials go into Stash 1 before weapons transfer to Stash 2/3.
    """

    def __init__(self, engine):
        self.eng = engine
        self.has_dlc = None

    def inspect_stash_tabs(self, img, stash_pt, scale: float = 1.0):
        sx, sy = stash_pt
        h, w = img.shape[:2]
        plus_tpl = self.eng.tpl("tab_stash_plus", scale)
        half_box = max(8, self.eng._s(16, scale))
        unlocked = []
        green_tabs = 0
        active_tab = None
        best_orange_r = -1.0

        for idx in range(7):
            tx = int(round(sx + (STASH_TAB_FIRST_OFFSET[0] + idx * STASH_TAB_PITCH_X) * scale))
            ty = int(round(sy + STASH_TAB_FIRST_OFFSET[1] * scale))
            x1, y1, x2, y2 = tx - half_box, ty - half_box, tx + half_box, ty + half_box
            if x1 < 0 or y1 < 0 or x2 > w or y2 > h:
                break
            box = img[y1:y2, x1:x2]
            if plus_tpl is not None and box.shape[0] >= plus_tpl.shape[0] and box.shape[1] >= plus_tpl.shape[1]:
                _, pv, _, _ = cv2.minMaxLoc(cv2.matchTemplate(box, plus_tpl, cv2.TM_CCOEFF_NORMED))
                if float(pv) >= 0.74:
                    break
            hsv = cv2.cvtColor(box, cv2.COLOR_BGR2HSV)
            total_px = max(1, box.shape[0] * box.shape[1])
            orange_r = float(
                np.count_nonzero(
                    (hsv[:, :, 0] >= 8) & (hsv[:, :, 0] <= 26) & (hsv[:, :, 1] >= 100) & (hsv[:, :, 2] >= 110)
                )
                / total_px
            )
            green_r = float(
                np.count_nonzero(
                    (hsv[:, :, 0] >= 60) & (hsv[:, :, 0] <= 105) & (hsv[:, :, 1] >= 40) & (hsv[:, :, 2] >= 60)
                )
                / total_px
            )
            if green_r >= 0.12:
                green_tabs += 1
                continue
            if orange_r < 0.12:
                break
            tnum = len(unlocked) + 1
            unlocked.append((tnum, (tx, ty)))
            if orange_r > best_orange_r:
                best_orange_r = orange_r
                active_tab = tnum
        # Only classify a complete row with at least one regular tab.
        dlc = bool(green_tabs) if unlocked and green_tabs <= 1 else None
        return unlocked, active_tab, dlc

    def select_stash_tab(self, img, stash_pt, target_tab: int, scale: float = 1.0):
        unlocked, active_tab, _ = self.inspect_stash_tabs(img, stash_pt, scale)
        tab_dict = dict(unlocked)
        if target_tab not in tab_dict:
            return img, False
        if active_tab == target_tab:
            return img, True
        tx, ty = tab_dict[target_tab]
        if self.eng.click(img, tx, ty, post_wait=0.16, fast=True, park_away=True):
            nimg = self.eng.capture()
            if nimg is not None:
                _, active, _ = self.inspect_stash_tabs(nimg, stash_pt, scale)
                return nimg, active == target_tab
        return img, False

    def sort_current_stash(self, img, stash_pt, scale: float = 1.0):
        sx, sy = stash_pt
        sort_reg = (
            sx + self.eng._s(70, scale),
            sy + self.eng._s(340, scale),
            sx + self.eng._s(170, scale),
            sy + self.eng._s(445, scale),
        )
        ok_s, s_pt, _ = self.eng.find_tpl(img, "stash_sort", scale, sort_reg, 0.75)
        if not ok_s or s_pt is None:
            self.eng.log("Không thấy nút sắp xếp kho.")
            return img
        if self.eng.click(img, s_pt[0], s_pt[1], post_wait=0.14, fast=True, park_away=True):
            nimg = self.eng.capture()
            if nimg is not None:
                return nimg
        return img

    def click_bag_to_stash(self, img, stash_pt, scale: float = 1.0) -> bool:
        sx, sy = stash_pt
        reg = (
            sx - self.eng._s(20, scale),
            sy + self.eng._s(330, scale),
            sx + self.eng._s(112, scale),
            sy + self.eng._s(445, scale),
        )
        ok, pt, _ = self.eng.find_tpl(img, "btn_bag_to_stash", scale, reg, 0.75)
        if not ok or pt is None:
            pt = (sx + self.eng._s(44, scale), sy + self.eng._s(397, scale))
        return self.eng.click(img, pt[0], pt[1], post_wait=0.18, fast=True, park_away=True)

    def _parse_equip_tabs(self, unlocked_nums: list[int], mat_tab: int) -> list[int]:
        raw = str(self.eng.cfg.get("equip_stash_tabs", "2,3,4,5"))
        parsed = []
        for tok in re.split(r"[,\s;]+", raw):
            if tok.isdigit():
                v = int(tok)
                if v in unlocked_nums and v != mat_tab and v not in parsed:
                    parsed.append(v)
        if not parsed:
            parsed = [t for t in unlocked_nums if t != mat_tab]
        return parsed

    def _scan_bag_materials_and_equips(self, img, hero_pt, scale: float = 1.0):
        _, occs, uncertain, bag_slots = self.eng.get_grid_slots(img, hero_pt, HERO_BAG_GRID_OFFSET, 3, 7, scale)
        mats = []
        equips = []
        for r, c, center_pt, st, patch in bag_slots:
            if st != "occupied" or patch is None:
                continue
            is_mat, conf, nm = self.eng.mat_classifier.match_slot(patch)
            if is_mat:
                mats.append((r, c, center_pt, conf, nm))
            else:
                equips.append((r, c, center_pt, conf, nm))
        return uncertain, mats, equips

    def stash_backpack(self, img=None, allow_craft: bool = True) -> bool:
        if img is None:
            img = self.eng.capture()
        if img is None or self.eng.stop_event.is_set():
            return False

        scale = 1.0
        img, p = self.eng.panels.ensure_panel(img, "stash", scale)
        if not p["stash"][0] or not p["hero"][0]:
            return False

        if not self.eng.panels.bag_sort_button(img,p["hero"][1],scale):
            self.eng.log("Chưa thấy tab Túi đồ. Bỏ qua cất kho.")
            return False
        self.eng.chests_since_stash_check = 0
        img, p = self.eng.panels.close_cube_if_open(img, scale)
        if p["cube"][0] or not p["stash"][0] or not p["hero"][0]:
            return False
        anchor = p["stash"][1]
        tabs, _, self.has_dlc = self.inspect_stash_tabs(img, anchor, scale)
        if self.has_dlc is None:
            self.eng.log("Không nhận diện được hàng tab kho. Đã dừng cất đồ.")
            return False
        if self.has_dlc:
            return self._transfer_bag(img, scale, allow_craft, list(dict(tabs)), dlc=True)
        equip_tabs = self._parse_equip_tabs(list(dict(tabs)), 1)
        if not self.eng.mat_classifier.count():
            self.eng.log("Thiếu mẫu nguyên liệu, dừng phân loại.")
            return False

        # Re-read the bag after each batch, including the last retry.
        for attempt in range(4):
            if self.eng.stop_event.is_set() or img is None:
                return False
            p = self.eng.panels.detect_panels(img, scale)
            if p["cube"][0] or not p["hero"][0] or not p["stash"][0]:
                return False
            uncertain, mats, equips = self._scan_bag_materials_and_equips(img, p["hero"][1], scale)
            if not mats:
                if uncertain:
                    self.eng.log("Còn ô túi chưa xác định, dừng chuyển trang bị.")
                    return False
                if not equips:
                    return True
                return self._transfer_bag(img, scale, allow_craft, equip_tabs, dlc=False)
            if attempt == 3:
                self.eng.log("Vẫn còn nguyên liệu trong túi, hãy kiểm tra Stash 1.")
                return False
            img, selected = self.select_stash_tab(img, anchor, 1, scale)
            if not selected:
                return False
            if attempt == 0:
                img = self.sort_current_stash(img, anchor, scale)
                self.eng.log(f"Chuyển {len(mats)} ô nguyên liệu vào Stash 1...")
            p = self.eng.panels.detect_panels(img, scale)
            if p["cube"][0] or not p["hero"][0] or not p["stash"][0]:
                return False
            _, mats, _ = self._scan_bag_materials_and_equips(img, p["hero"][1], scale)
            for _, _, (x, y), _, _ in reversed(mats):
                if self.eng.stop_event.is_set():
                    return False
                self.eng.click(img, x, y, post_wait=0.09, fast=True, right_button=True, park_away=True)
            self.eng.sleep(0.10)
            img = self.eng.panels.sort_visible(self.eng.capture(),scale)
        return False

    def _transfer_bag(self, img, scale, allow_craft, tabs, dlc):
        if not tabs:
            self.eng.log("Không tìm thấy tab kho phù hợp.")
            return False
        for tab in tabs:
            if self.eng.stop_event.is_set():
                return False
            p = self.eng.panels.detect_panels(img, scale)
            if not p["stash"][0] or not p["hero"][0]:
                return False
            anchor = p["stash"][1]
            img, selected = self.select_stash_tab(img, anchor, tab, scale)
            if not selected:
                continue
            img = self.sort_current_stash(img, anchor, scale)
            p = self.eng.panels.detect_panels(img, scale)
            if not p["stash"][0] or not p["hero"][0]:
                return False
            if p["cube"][0]:
                return False
            current, _, detected = self.inspect_stash_tabs(img, p["stash"][1], scale)
            if detected != dlc or tab not in dict(current):
                self.has_dlc = None
                self.eng.log("Tab kho thay đổi, hủy chuyển nhanh.")
                return False
            if not dlc:
                uncertain, mats, _ = self._scan_bag_materials_and_equips(img, p["hero"][1], scale)
                if uncertain or mats or p["cube"][0] or tab == 1:
                    return False
            blanks, _, _ = self.eng.scan_grid(img, anchor, STASH_GRID_OFFSET, 7, 7, scale)
            if not blanks:
                continue
            if not self.click_bag_to_stash(img, anchor, scale):
                return False
            self.eng.stash_runs_count += 1
            img = self.eng.panels.sort_visible(self.eng.capture(),scale)
            if img is None:
                return False
            p = self.eng.panels.detect_panels(img, scale)
            if not p["hero"][0]:
                return False
            _, occupied, uncertain = self.eng.scan_grid(img, p["hero"][1], HERO_BAG_GRID_OFFSET, 3, 7, scale)
            if not occupied and not uncertain:
                return True
        if allow_craft and self.eng.crafter.run_configured_synthesis() > 0:
            return self.stash_backpack(allow_craft=False)
        return False

    def clean_weapons_out_of_stash1(self):
        self.eng.is_busy_action = True
        self.eng.busy_label = "Dọn vũ khí Stash 1..."
        self.eng.log("Bắt đầu dọn vũ khí đang lẫn trong Stash 1 sang Stash 2/3...")
        img = self.eng.capture()
        if img is None:
            self.eng.log("Không tìm thấy cửa sổ game TaskBarHero.")
            return
        scale = 1.0
        img, p = self.eng.panels.ensure_panel(img, "stash", scale)
        if not p["stash"][0] or not p["hero"][0]:
            self.eng.log("Không mở được bảng STASH / HERO.")
            return
        img, p = self.eng.panels.close_cube_if_open(img, scale)

        if p["cube"][0] or not p["stash"][0]:
            return
        _, _, self.has_dlc = self.inspect_stash_tabs(img, p["stash"][1], scale)
        if self.has_dlc is not False:
            self.eng.log("Chỉ dọn kho 1 khi xác nhận không có Material Stash.")
            return
        if not self.stash_backpack(img=img, allow_craft=False) or self.has_dlc is not False:
            return
        mat_tab = 1
        total_cleaned = 0

        for _round in range(4):
            if self.eng.stop_event.is_set():
                break
            img = self.eng.capture()
            if img is None:
                break
            p = self.eng.panels.detect_panels(img, scale)
            if not p["stash"][0] or not p["hero"][0]:
                break
            img, ok_t = self.select_stash_tab(img, p["stash"][1], mat_tab, scale)
            if not ok_t:
                break
            p = self.eng.panels.detect_panels(img, scale)
            bag_blanks, _, _ = self.eng.scan_grid(img, p["hero"][1], HERO_BAG_GRID_OFFSET, 3, 7, scale)
            if bag_blanks <= 0:
                break

            _, _, _, st_slots = self.eng.get_grid_slots(img, p["stash"][1], STASH_GRID_OFFSET, 7, 7, scale)
            weapon_pts = []
            for _, _, pt_c, st, patch in st_slots:
                if st == "occupied" and patch is not None:
                    is_m, _, _ = self.eng.mat_classifier.match_slot(patch)
                    if not is_m:
                        weapon_pts.append(pt_c)

            if not weapon_pts:
                break

            batch = list(reversed(weapon_pts[:bag_blanks]))
            for wx, wy in batch:
                if self.eng.stop_event.is_set():
                    break
                self.eng.click(img, wx, wy, post_wait=0.09, fast=True, right_button=True, park_away=True)
                total_cleaned += 1

            self.eng.sleep(0.10)
            if not self.stash_backpack(allow_craft=False) or self.has_dlc is not False:
                return

        img = self.eng.capture()
        if img is not None:
            p = self.eng.panels.detect_panels(img, scale)
            if p["stash"][0]:
                img, ok_t = self.select_stash_tab(img, p["stash"][1], mat_tab, scale)
                if ok_t:
                    p = self.eng.panels.detect_panels(img, scale)
                    if p["stash"][0]:
                        self.sort_current_stash(img, p["stash"][1], scale)

        self.eng.log(f"Hoàn tất dọn Stash {mat_tab}: đã chuyển {total_cleaned} trang bị sang Stash vũ khí!")

    def learn_materials_from_open_stash(self):
        self.eng.is_busy_action = True
        self.eng.busy_label = "Đang học mẫu NL..."
        img = self.eng.capture()
        if img is None:
            self.eng.log("Không tìm thấy cửa sổ game TaskBarHero.")
            return
        scale = 1.0
        p = self.eng.panels.detect_panels(img, scale)
        if not p["stash"][0]:
            self.eng.log("Hãy mở bảng STASH đang chứa nguyên liệu cần học rồi bấm lại nút này.")
            return

        out_dir = app_dir() / "learned_materials"
        out_dir.mkdir(parents=True, exist_ok=True)
        _, _, _, slots = self.eng.get_grid_slots(img, p["stash"][1], STASH_GRID_OFFSET, 7, 7, scale)
        added = 0
        ts = int(time.time())
        for r, c, _, st, patch in slots:
            if st == "occupied" and patch is not None:
                is_m, _, _ = self.eng.mat_classifier.match_slot(patch)
                if not is_m:
                    slot38 = (
                        cv2.resize(patch, (38, 38), interpolation=cv2.INTER_AREA)
                        if patch.shape[:2] != (38, 38)
                        else patch
                    )
                    fname = out_dir / f"user_mat_{ts}_{r}_{c}.png"
                    cv2.imwrite(str(fname), slot38)
                    added += 1
        self.eng.mat_classifier.reload()
        self.eng.log(f"Đã học thêm {added} mẫu mới! Tổng kho mẫu nguyên liệu: {self.eng.mat_classifier.count()}.")
