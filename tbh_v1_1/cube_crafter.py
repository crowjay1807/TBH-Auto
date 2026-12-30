# TBH Auto — Continuous CUBE Synthesis (Trang bị & Nguyên liệu)

import time
import cv2
import numpy as np

from .constants import (
    CUBE_AUTOFILL_FALLBACK_OFFSET,
    CUBE_DD_ARROW_OFFSET,
    CUBE_DD_OPT_EQUIP_OFFSET,
    CUBE_DD_OPT_MAT_OFFSET,
    CUBE_GRID_OFFSET,
    CUBE_RETURN_FALLBACK_OFFSET,
    CUBE_SYNTH_FALLBACK_OFFSET,
)


class CubeCrafter:
    """
    Handles CUBE synthesis without pre-checking whether the backpack is full, switching Auto-Fill
    between Equipment ('Trang bị') and Materials ('Nguyên liệu') only when needed, and synthesizing
    continuously until no mergeable items remain.
    """

    def __init__(self, engine):
        self.eng = engine

    def select_autofill_category(self, img, cube_pt, category: str, scale: float = 1.0):
        cx, cy = cube_pt
        icon_reg = (
            cx - self.eng._s(104, scale),
            cy + self.eng._s(254, scale),
            cx - self.eng._s(66, scale),
            cy + self.eng._s(290, scale),
        )
        _, _, cf_eq = self.eng.find_tpl(img, "cube_icon_equip", scale, icon_reg, 0.72)
        _, _, cf_mt = self.eng.find_tpl(img, "cube_icon_material", scale, icon_reg, 0.72)
        if category == "equip" and cf_eq >= 0.76 and cf_eq > cf_mt + 0.04:
            return img
        if category == "material" and cf_mt >= 0.76 and cf_mt > cf_eq + 0.04:
            return img

        dd_reg = (
            cx - self.eng._s(18, scale),
            cy + self.eng._s(245, scale),
            cx + self.eng._s(28, scale),
            cy + self.eng._s(300, scale),
        )
        ok_ar, ar_pt, _ = self.eng.find_tpl(img, "cube_dd_arrow", scale, dd_reg, 0.72)
        if not ok_ar or ar_pt is None:
            ar_pt = (
                cx + self.eng._s(CUBE_DD_ARROW_OFFSET[0], scale),
                cy + self.eng._s(CUBE_DD_ARROW_OFFSET[1], scale),
            )

        if not self.eng.click(img, ar_pt[0], ar_pt[1], post_wait=0.14, fast=True, park_away=True):
            return img

        menu_img = self.eng.capture()
        if menu_img is None:
            return img

        menu_reg = (
            cx - self.eng._s(140, scale),
            cy + self.eng._s(80, scale),
            cx + self.eng._s(40, scale),
            cy + self.eng._s(460, scale),
        )
        tpl_key = "cube_opt_material" if category == "material" else "cube_opt_equip"
        fb_off = CUBE_DD_OPT_MAT_OFFSET if category == "material" else CUBE_DD_OPT_EQUIP_OFFSET

        ok_opt, opt_pt, _ = self.eng.find_tpl(menu_img, tpl_key, scale, menu_reg, 0.72)
        if not ok_opt or opt_pt is None:
            opt_pt = (
                cx + self.eng._s(fb_off[0], scale),
                cy + self.eng._s(fb_off[1], scale),
            )

        self.eng.click(menu_img, opt_pt[0], opt_pt[1], post_wait=0.13, fast=True, park_away=True)
        after = self.eng.capture()
        return after if after is not None else menu_img

    def clear_cube_to_empty(self, img, cube_pt, scale: float = 1.0, max_tries: int = 3):
        cx, cy = cube_pt
        for attempt in range(max_tries):
            if img is None or self.eng.stop_event.is_set():
                return img
            _, occs, _ = self.eng.scan_grid(img, (cx, cy), CUBE_GRID_OFFSET, 3, 3, scale)
            if occs == 0:
                return img

            reg = (
                cx - self.eng._s(108, scale),
                cy + self.eng._s(188, scale),
                cx - self.eng._s(42, scale),
                cy + self.eng._s(258, scale),
            )
            ok, pt, _ = self.eng.find_tpl(img, "btn_cube_return", scale, reg, 0.72)
            if not ok or pt is None:
                pt = (
                    cx + self.eng._s(CUBE_RETURN_FALLBACK_OFFSET[0], scale),
                    cy + self.eng._s(CUBE_RETURN_FALLBACK_OFFSET[1], scale),
                )

            if not self.eng.click(img, pt[0], pt[1], post_wait=0.11, fast=True):
                return img
            nimg = self.eng.capture()
            if nimg is None:
                return img
            img = nimg

            _, occs_after, _ = self.eng.scan_grid(img, (cx, cy), CUBE_GRID_OFFSET, 3, 3, scale)
            if occs_after == 0:
                return img

            if attempt == 0:
                img, p2 = self.eng.panels.ensure_panel(img, "stash", scale)
                if p2["stash"][0]:
                    if self.eng.stash.click_bag_to_stash(img, p2["stash"][1], scale):
                        simg = self.eng.capture()
                        if simg is not None:
                            img = simg
        return img

    def wait_for_synthesis_completion(self, cube_pt, scale: float = 1.0, max_wait: float = 2.8):
        cx, cy = cube_pt
        deadline = time.time() + max_wait
        last_img = None
        while time.time() < deadline and not self.eng.stop_event.is_set():
            if not self.eng.sleep(0.07):
                break
            img = self.eng.capture()
            if img is None:
                continue
            last_img = img
            _, occs, _ = self.eng.scan_grid(img, (cx, cy), CUBE_GRID_OFFSET, 3, 3, scale)
            if occs < 9:
                self.eng.sleep(0.06)
                settled = self.eng.capture()
                return settled if settled is not None else img
        return last_img

    def is_synth_button_disabled(self, img, cube_pt, scale: float = 1.0) -> bool:
        cx, cy = cube_pt
        bx = cx + self.eng._s(CUBE_SYNTH_FALLBACK_OFFSET[0], scale)
        by = cy + self.eng._s(CUBE_SYNTH_FALLBACK_OFFSET[1], scale)
        hw, hh = max(6, self.eng._s(36, scale)), max(4, self.eng._s(10, scale))
        h, w = img.shape[:2]
        x1, y1 = max(0, bx - hw), max(0, by - hh)
        x2, y2 = min(w, bx + hw), min(h, by + hh)
        patch = img[y1:y2, x1:x2]
        if patch.size > 0:
            hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
            mean_sat = float(np.mean(hsv[:, :, 1]))
            mean_b = float(np.mean(patch[:, :, 0]))
            mean_r = float(np.mean(patch[:, :, 2]))
            if mean_sat >= 40.0 or abs(mean_b - mean_r) >= 15.0:
                return False

        syn_reg = (
            cx + self.eng._s(25, scale),
            cy + self.eng._s(235, scale),
            cx + self.eng._s(165, scale),
            cy + self.eng._s(310, scale),
        )
        _, _, conf_en = self.eng.find_tpl(img, "btn_cube_synth_enabled", scale, syn_reg, 0.72)
        _, _, conf_dis = self.eng.find_tpl(img, "btn_cube_synth_disabled", scale, syn_reg, 0.85)
        if conf_en >= 0.76 and conf_en > conf_dis:
            return False
        return True

    def run_category_synthesis_loop(self, img, cube_pt, category: str, scale: float = 1.0) -> tuple[object, int]:
        cat_vn = "Nguyên liệu" if category == "material" else "Trang bị"
        cx, cy = cube_pt

        img = self.clear_cube_to_empty(img, (cx, cy), scale, max_tries=2)
        if img is None or self.eng.stop_event.is_set():
            return img, 0

        img = self.select_autofill_category(img, (cx, cy), category, scale)
        merges = 0

        af_pt = (
            cx + self.eng._s(CUBE_AUTOFILL_FALLBACK_OFFSET[0], scale),
            cy + self.eng._s(CUBE_AUTOFILL_FALLBACK_OFFSET[1], scale),
        )
        syn_reg = (
            cx + self.eng._s(25, scale),
            cy + self.eng._s(235, scale),
            cx + self.eng._s(165, scale),
            cy + self.eng._s(310, scale),
        )
        syn_fb_pt = (
            cx + self.eng._s(CUBE_SYNTH_FALLBACK_OFFSET[0], scale),
            cy + self.eng._s(CUBE_SYNTH_FALLBACK_OFFSET[1], scale),
        )

        step_idx = 0
        limit_key = "max_material_merges" if category == "material" else "max_equip_merges"
        limit = max(1, min(10, int(self.eng.cfg.get(limit_key, 10))))
        while not self.eng.stop_event.is_set() and step_idx < limit:
            step_idx += 1
            self.eng.busy_label = f"Ghép {cat_vn} (lần {step_idx})"

            img = self.clear_cube_to_empty(img, (cx, cy), scale, max_tries=3)
            if img is None or self.eng.stop_event.is_set():
                break

            ready_to_synth = False
            occs = 0
            for _af_try in range(2):
                if not self.eng.click(img, af_pt[0], af_pt[1], post_wait=0.14, fast=True, park_away=True):
                    break
                for _ in range(2):
                    img = self.eng.capture()
                    if img is None or self.eng.stop_event.is_set():
                        break
                    _, occs, _ = self.eng.scan_grid(img, (cx, cy), CUBE_GRID_OFFSET, 3, 3, scale)
                    if occs >= 9 and not self.is_synth_button_disabled(img, (cx, cy), scale):
                        ready_to_synth = True
                        break
                    if not self.eng.sleep(0.08):
                        break
                if ready_to_synth or occs > 0:
                    break

            if not ready_to_synth:
                if occs > 0 and img is not None:
                    img = self.clear_cube_to_empty(img, (cx, cy), scale, max_tries=2)
                break

            ok_syn, found_syn_pt, _ = self.eng.find_tpl(img, "btn_cube_synth_enabled", scale, syn_reg, 0.74)
            syn_pt = found_syn_pt if (ok_syn and found_syn_pt is not None) else syn_fb_pt
            if not self.eng.click(img, syn_pt[0], syn_pt[1], post_wait=0.14, fast=True, park_away=True):
                break

            merges += 1
            if category == "material":
                self.eng.craft_merges_mat += 1
            else:
                self.eng.craft_merges_equip += 1

            img = self.wait_for_synthesis_completion((cx, cy), scale, max_wait=2.8)
            if img is None or self.eng.stop_event.is_set():
                break
            img = self.clear_cube_to_empty(img, (cx, cy), scale, max_tries=3)

        if merges > 0:
            self.eng.log(f"Đã tổng hợp hết {cat_vn}: tổng cộng {merges} lần.")
        return img, merges

    def run_configured_synthesis(self) -> int:
        do_equip = bool(self.eng.cfg.get("auto_craft_equip", True))
        do_mat = bool(self.eng.cfg.get("auto_craft_materials", False))
        if not do_equip and not do_mat:
            self.eng.next_craft_at = time.time() + self.eng.get_craft_interval()
            return 0

        self.eng.is_busy_action = True
        self.eng.busy_label = "Mở CUBE tổng hợp..."
        total_merges = 0
        try:
            img = self.eng.capture()
            if img is None or self.eng.stop_event.is_set():
                return 0
            scale = 1.0
            img, p = self.eng.panels.ensure_panel(img, "cube", scale)
            if not p["cube"][0]:
                self.eng.log("Không mở được bảng CUBE để tổng hợp.")
                return 0

            cx, cy = p["cube"][1]
            src_reg = (
                cx - self.eng._s(115, scale),
                cy + self.eng._s(280, scale),
                cx - self.eng._s(15, scale),
                cy + self.eng._s(350, scale),
            )
            _, _, conf_both = self.eng.find_tpl(img, "btn_cube_source_both", scale, src_reg, 0.74)
            _, pt_bag, conf_bag = self.eng.find_tpl(img, "btn_cube_source_bag_only", scale, src_reg, 0.74)
            if conf_bag > conf_both and conf_bag >= 0.76 and pt_bag is not None:
                if self.eng.click(img, pt_bag[0], pt_bag[1], post_wait=0.12, fast=True):
                    nimg = self.eng.capture()
                    if nimg is not None:
                        img = nimg

            if do_equip and not self.eng.stop_event.is_set():
                img, m_eq = self.run_category_synthesis_loop(img, (cx, cy), "equip", scale)
                total_merges += m_eq

            if do_mat and not self.eng.stop_event.is_set():
                img, m_mt = self.run_category_synthesis_loop(img, (cx, cy), "material", scale)
                total_merges += m_mt
                if do_equip and img is not None and not self.eng.stop_event.is_set():
                    self.select_autofill_category(img, (cx, cy), "equip", scale)

            return total_merges
        finally:
            self.eng.next_craft_at = time.time() + self.eng.get_craft_interval()

    def execute_craft_cycle(self):
        self.eng.is_busy_action = True
        try:
            self.run_configured_synthesis()
            if self.eng.cfg.get("auto_hide_game_ui", True) and not self.eng.stop_event.is_set():
                self.eng.busy_label = "Ẩn UI xuống..."
                self.eng.panels.hide_game_ui()
        finally:
            self.eng.is_busy_action = False
            self.eng.busy_label = ""
            self.eng.next_craft_at = time.time() + self.eng.get_craft_interval()
