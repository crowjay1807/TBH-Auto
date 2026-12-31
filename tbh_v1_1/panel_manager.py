# TBH Auto — Dynamic Column Panel Detection & In-Game UI Show/Hide Manager

import cv2
import numpy as np

from .constants import (
    CREST_REF_DELTAS,
    HERO_DOCK_OFFSETS,
    PANEL_CLOSE_X_OFFSET,
)


class PanelManager:
    """
    Detects STASH, HERO, CUBE, and PORTAL panels across any dynamic horizontal column (left, middle, right)
    using sub-millisecond local anchor caching + 12ms full-width header-band fallback, and controls hiding/opening UI.
    """

    def __init__(self, engine):
        self.eng = engine
        self.anchor_hints = {
            "stash": (164, 254),
            "hero": (484, 256),
            "cube": (806, 257),
            "portal": (806, 257),
        }

    def _find_panel_anchor(self, img, panel_name: str, primary_key: str, crest_key: str, scale: float, taken_pts: list):
        h, w = img.shape[:2]
        min_dist = self.eng._s(110, scale)

        hint = self.anchor_hints.get(panel_name)
        if hint is not None:
            hx, hy = hint
            local_reg = (
                max(0, hx - self.eng._s(70, scale)),
                max(0, hy - self.eng._s(48, scale)),
                min(w, hx + self.eng._s(70, scale)),
                min(h, hy + self.eng._s(48, scale)),
            )
            ok, pt, _ = self.eng.find_tpl(img, primary_key, scale, local_reg, 0.77)
            if ok and pt is not None:
                if all(abs(pt[0] - tx) > min_dist or abs(pt[1] - ty) > min_dist for tx, ty in taken_pts):
                    self.anchor_hints[panel_name] = pt
                    return True, pt

        band_reg = (0, 0 if h < 600 else int(h * 0.08), w, int(h * 0.50))
        ok, pt, _ = self.eng.find_tpl(img, primary_key, scale, band_reg, 0.78)
        if ok and pt is not None:
            if all(abs(pt[0] - tx) > min_dist or abs(pt[1] - ty) > min_dist for tx, ty in taken_pts):
                self.anchor_hints[panel_name] = pt
                return True, pt

        ok_c, pt_c, _ = self.eng.find_tpl(img, crest_key, scale, band_reg, 0.85)
        if ok_c and pt_c is not None:
            dx, dy = CREST_REF_DELTAS[crest_key]
            cand = (pt_c[0] + self.eng._s(dx, scale), pt_c[1] + self.eng._s(dy, scale))
            if all(abs(cand[0] - tx) > min_dist or abs(cand[1] - ty) > min_dist for tx, ty in taken_pts):
                self.anchor_hints[panel_name] = cand
                return True, cand
        return False, None

    def detect_panels(self, img, scale: float = 1.0) -> dict:
        # A captured frame is read-only and can be inspected many times.
        if getattr(self,"_frame",None) is img and getattr(self,"_scale",None)==scale:
            return self._panels.copy()
        self._panels = self._detect(img,scale)
        self._frame, self._scale = img,scale
        return self._panels.copy()

    def _detect(self,img,scale):
        h = img.shape[0]
        if h >= 600 and img[int(h*.08):int(h*.50)].max() < 8:
            return dict.fromkeys(("hero","cube","stash","portal"),(False,None))
        taken = []
        s_ok, s_pt = self._find_panel_anchor(img, "stash", "anchor_storage", "crest_stash", scale, taken)
        if s_ok and s_pt:
            taken.append(s_pt)
        h_ok, h_pt = self._find_panel_anchor(img, "hero", "anchor_hero", "crest_hero", scale, taken)
        if h_ok and h_pt:
            taken.append(h_pt)
        c_ok, c_pt = self._find_panel_anchor(img, "cube", "anchor_cube", "crest_cube", scale, taken)
        if c_ok and c_pt:
            taken.append(c_pt)
            p_ok, p_pt = False, None
        else:
            p_ok, p_pt = self._find_panel_anchor(img, "portal", "anchor_map", "crest_portal", scale, taken)
        return {
            "stash": (s_ok, s_pt),
            "hero": (h_ok, h_pt),
            "cube": (c_ok, c_pt),
            "portal": (p_ok, p_pt),
        }

    def find_taskbar_toggle_btn(self, img, scale: float, want_show: bool):
        h, w = img.shape[:2]
        bands = [(0, max(0, h - self.eng._s(260, scale)), w, h), (0, 0, w, min(h, self.eng._s(260, scale)))]
        if self.eng.chest_band_hint == "top":
            bands.reverse()
        target_key = "btn_ui_show" if want_show else "btn_ui_hide"
        other_key = "btn_ui_hide" if want_show else "btn_ui_show"
        target_ctx = "btn_ui_show_ctx" if want_show else "btn_ui_hide_ctx"
        other_ctx = "btn_ui_hide_ctx" if want_show else "btn_ui_show_ctx"

        for reg in bands:
            ok_t, pt_t, cf_t = self.eng.find_tpl(img, target_key, scale, reg, 0.74)
            _, _, cf_o = self.eng.find_tpl(img, other_key, scale, reg, 0.74)
            if ok_t and pt_t is not None and cf_t > cf_o:
                return pt_t
            ok_c, pt_c, cf_c = self.eng.find_tpl(img, target_ctx, scale, reg, 0.75)
            _, _, cf_oc = self.eng.find_tpl(img, other_ctx, scale, reg, 0.75)
            if ok_c and pt_c is not None and cf_c > cf_oc:
                return (pt_c[0], pt_c[1] + self.eng._s(11, scale))
        return None

    def hide_game_ui(self, img=None) -> bool:
        if img is None:
            img = self.eng.capture()
        if img is None or self.eng.stop_event.is_set():
            return False
        scale = 1.0
        p = self.detect_panels(img, scale)
        if not any(p[k][0] for k in ("stash", "hero", "cube", "portal")):
            return True

        click_pt = self.find_taskbar_toggle_btn(img, scale, want_show=False)
        if click_pt is not None:
            self.eng.click(img, click_pt[0], click_pt[1], post_wait=0.14, fast=True)
            return True

        for k in ("cube", "portal", "stash", "hero"):
            if p[k][0] and p[k][1] is not None:
                ax, ay = p[k][1]
                self.eng.click(
                    img,
                    ax + self.eng._s(PANEL_CLOSE_X_OFFSET[0], scale),
                    ay + self.eng._s(PANEL_CLOSE_X_OFFSET[1], scale),
                    post_wait=0.10,
                    fast=True,
                )
        return True

    def ensure_hero_bag_tab(self, img, hero_pt, scale: float = 1.0):
        hx, hy = hero_pt
        tx = hx - self.eng._s(108, scale)
        ty = hy + self.eng._s(344, scale)
        hw, hh = max(10, self.eng._s(26, scale)), max(5, self.eng._s(9, scale))
        h, w = img.shape[:2]
        x1, y1 = max(0, tx - hw), max(0, ty - hh)
        x2, y2 = min(w, tx + hw), min(h, ty + hh)
        box = img[y1:y2, x1:x2]
        if box.size > 0:
            hsv = cv2.cvtColor(box, cv2.COLOR_BGR2HSV)
            orange_px = np.count_nonzero(
                (hsv[:, :, 0] >= 8) & (hsv[:, :, 0] <= 26) & (hsv[:, :, 1] >= 115) & (hsv[:, :, 2] >= 130)
            )
            if float(orange_px) / max(1, box.shape[0] * box.shape[1]) >= 0.20:
                return img
        if self.eng.click(img, hx - self.eng._s(118, scale), ty, post_wait=0.14, fast=True, park_away=True):
            nimg = self.eng.capture()
            if nimg is not None:
                return nimg
        return img

    def ensure_hero_visible(self, img, scale: float = 1.0):
        p = self.detect_panels(img, scale)
        if p["hero"][0]:
            img = self.ensure_hero_bag_tab(img, p["hero"][1], scale)
            return img, self.detect_panels(img, scale)

        for _try in range(2):
            click_pt = self.find_taskbar_toggle_btn(img, scale, want_show=True)
            if click_pt is None:
                hide_pt = self.find_taskbar_toggle_btn(img, scale, want_show=False)
                if hide_pt is not None:
                    click_pt = (hide_pt[0] - self.eng._s(18, scale), hide_pt[1] - self.eng._s(8, scale))
            if click_pt is None:
                break
            if not self.eng.click(img, click_pt[0], click_pt[1], post_wait=0.16, fast=True):
                break
            nimg = self.eng.capture()
            if nimg is not None:
                img = nimg
                p = self.detect_panels(img, scale)
                if p["hero"][0]:
                    img = self.ensure_hero_bag_tab(img, p["hero"][1], scale)
                    return img, self.detect_panels(img, scale)
        return img, p

    def ensure_panel(self, img, target: str, scale: float = 1.0):
        img, p = self.ensure_hero_visible(img, scale)
        if p[target][0]:
            return img, p
        if not p["hero"][0]:
            return img, p

        tpl_map = {
            "stash": "dock_stash",
            "cube": "dock_cube",
            "portal": "dock_portal",
        }

        for _try in range(2):
            p = self.detect_panels(img, scale)
            if not p["hero"][0]:
                break
            hx, hy = p["hero"][1]
            reg = (
                hx - self.eng._s(165, scale),
                hy + self.eng._s(340, scale),
                hx + self.eng._s(165, scale),
                hy + self.eng._s(445, scale),
            )
            ok, pt, _ = self.eng.find_tpl(img, tpl_map[target], scale, reg, 0.74)
            if not ok or pt is None:
                dx, dy = HERO_DOCK_OFFSETS[target]
                pt = (hx + self.eng._s(dx, scale), hy + self.eng._s(dy, scale))
            if not self.eng.click(img, pt[0], pt[1], post_wait=0.16, fast=True, park_away=True):
                break
            nimg = self.eng.capture()
            if nimg is not None:
                img = nimg
                p = self.detect_panels(img, scale)
                if p[target][0]:
                    return img, p
            if not self.eng.sleep(0.06):
                break
        return img, p

    def close_cube_if_open(self, img, scale: float = 1.0):
        """Close CUBE so Right-Click in HERO Backpack routes to STASH ('Tự động (Kho)')."""
        p = self.detect_panels(img, scale)
        if p["cube"][0] and p["cube"][1] is not None:
            cx, cy = p["cube"][1]
            close_x = cx + self.eng._s(PANEL_CLOSE_X_OFFSET[0], scale)
            close_y = cy + self.eng._s(PANEL_CLOSE_X_OFFSET[1], scale)
            if self.eng.click(img, close_x, close_y, post_wait=0.15, fast=True, park_away=True):
                nimg = self.eng.capture()
                if nimg is not None:
                    return nimg, self.detect_panels(nimg, scale)
        return img, p
