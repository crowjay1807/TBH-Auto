# TBH Auto — Slot Occupancy & High-Precision Dual-Feature Material Classifier

import cv2
import numpy as np

from .config_store import app_dir, resource_path
from .constants import BLANK_SLOT_THRESHOLD, MATERIAL_MATCH_THRESHOLD


def classify_slot(slot_img, blank_tpl) -> str:
    """Classify a 38x38 inventory/stash/cube slot as 'blank', 'occupied', or 'uncertain'."""
    if slot_img is None or slot_img.size == 0:
        return "uncertain"

    sh, sw = slot_img.shape[:2]
    tpl_conf = None
    if blank_tpl is not None:
        th, tw = blank_tpl.shape[:2]
        if th <= sh and tw <= sw:
            res = cv2.matchTemplate(slot_img, blank_tpl, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, _ = cv2.minMaxLoc(res)
            tpl_conf = float(max_val)

    inner_sz = max(6, int(round(min(sw, sh) * 0.78)))
    ix1 = max(0, (sw - inner_sz) // 2)
    iy1 = max(0, (sh - inner_sz) // 2)
    inner = slot_img[iy1 : iy1 + inner_sz, ix1 : ix1 + inner_sz]
    if inner.size == 0:
        return "uncertain"

    hsv = cv2.cvtColor(inner, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(inner, cv2.COLOR_BGR2GRAY)
    sat = hsv[:, :, 1]
    val = hsv[:, :, 2]
    px = max(1, inner.shape[0] * inner.shape[1])

    mean_v = float(np.mean(val))
    mean_s = float(np.mean(sat))
    std_g = float(np.std(gray))
    colored_r = float(np.count_nonzero((sat > 45) & (val > 45)) / px)
    bright_r = float(np.count_nonzero(val > 105) / px)
    vbright_r = float(np.count_nonzero(val > 145) / px)
    edges = cv2.Canny(gray, 35, 110)
    edge_r = float(np.count_nonzero(edges) / px)

    blank_by_tpl = tpl_conf is not None and tpl_conf >= BLANK_SLOT_THRESHOLD
    vis_occ = colored_r >= 0.13 or bright_r >= 0.18 or vbright_r >= 0.08 or edge_r >= 0.15 or std_g >= 38.0
    vis_blank = (
        mean_v <= 95.0
        and mean_s <= 55.0
        and colored_r <= 0.09
        and bright_r <= 0.14
        and vbright_r <= 0.05
        and edge_r <= 0.12
        and std_g <= 35.0
    )

    if blank_by_tpl or (vis_blank and not vis_occ):
        return "blank"
    if vis_occ:
        return "occupied"
    return "uncertain"


class MaterialClassifier:
    """
    High-accuracy Material vs Equipment classifier combining:
    1. Complete 100% Material Stash sprite database (masked against stack numbers, red 'New' dot & socket corners).
    2. Dual-Feature Matrix Correlation: BGR zero-mean Pearson correlation + Sobel spatial-gradient correlation
       (making matching invariant to unowned encyclopedia dimming AND slot rarity background color differences).
    3. Structural Game Rules:
       - Red [X] class-restriction badge -> guaranteed Equipment (False).
       - White pixel-font stack count digits (>=2) without red [X] -> guaranteed Stackable Material (True).
    """

    def __init__(self):
        self.mask28 = np.ones((28, 28), dtype=np.uint8) * 255
        self.mask28[15:, 14:] = 0  # exclude bottom-right stack count / [X] badge
        self.mask28[:5, 22:] = 0   # exclude top-right red 'new item' dot
        self.mask28[21:, :12] = 0  # exclude bottom-left equipment socket dots

        self.bgr_matrix = None
        self.grad_matrix = None
        self.mat_names = []
        self.reload()

    def _extract_features(self, slot38, dx: int = 0, dy: int = 0):
        patch = slot38[5 + dy : 33 + dy, 5 + dx : 33 + dx]
        if patch.shape[:2] != (28, 28):
            return None, None

        # 1. Zero-mean unit-norm BGR vector
        bgr_pts = patch[self.mask28 > 0].astype(np.float32).reshape(-1)
        bgr_pts = bgr_pts - np.mean(bgr_pts)
        nb = float(np.linalg.norm(bgr_pts))
        v_bgr = (bgr_pts / nb) if nb > 1e-5 else None

        # 2. Spatial Sobel gradient vector (0 on flat rarity background -> isolates exact pixel-art silhouette!)
        gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY).astype(np.float32)
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        g_pts = np.concatenate([gx[self.mask28 > 0].reshape(-1), gy[self.mask28 > 0].reshape(-1)])
        g_pts = g_pts - np.mean(g_pts)
        ng = float(np.linalg.norm(g_pts))
        v_grad = (g_pts / ng) if ng > 1e-5 else None
        return v_bgr, v_grad

    @staticmethod
    def _has_red_x_equipment_badge(slot38) -> bool:
        """Detect the 11x11 bright-red [X] unusable-equipment badge in bottom-right corner."""
        br = slot38[23:35, 24:36]
        if br.size == 0:
            return False
        b, g, r = br[:, :, 0], br[:, :, 1], br[:, :, 2]
        red_px = int(np.count_nonzero((r >= 170) & (g <= 55) & (b <= 55)))
        white_x = int(np.count_nonzero((r >= 205) & (g >= 205) & (b >= 205)))
        return red_px >= 26 and white_x >= 7

    @staticmethod
    def _has_stack_count_digits(slot38) -> bool:
        """
        Equipment never stacks. Stackable materials with count >= 2 render crisp pure-white digits
        ([>=235, >=235, >=235]) tightly outlined by pure black ([<=18, <=18, <=18]) in bottom-right.
        """
        br = slot38[23:36, 18:36]
        if br.size == 0:
            return False
        b, g, r = br[:, :, 0], br[:, :, 1], br[:, :, 2]
        # Exclude red [X] badge first
        if int(np.count_nonzero((r >= 170) & (g <= 55) & (b <= 55))) >= 18:
            return False
        pure_white = (r >= 235) & (g >= 235) & (b >= 235)
        w_cnt = int(np.count_nonzero(pure_white))
        if w_cnt < 6 or w_cnt > 65:
            return False
        # Verify white pixels sit directly adjacent to pitch-black font outline pixels
        dil = cv2.dilate(pure_white.astype(np.uint8), np.ones((3, 3), np.uint8))
        outline = (dil > 0) & (~pure_white) & (r <= 20) & (g <= 20) & (b <= 20)
        return int(np.count_nonzero(outline)) >= max(10, int(w_cnt * 1.1))

    def reload(self):
        bgr_vecs = []
        grad_vecs = []
        names = []
        dirs = [resource_path("templates/materials")]
        ext_dir = app_dir() / "learned_materials"
        if ext_dir.is_dir():
            dirs.append(ext_dir)

        seen_files = set()
        for d in dirs:
            if not d.is_dir():
                continue
            for p in sorted(d.glob("*.png")):
                if p.name in seen_files and d != ext_dir:
                    continue
                seen_files.add(p.name)
                try:
                    buf = np.fromfile(str(p), dtype=np.uint8)
                    im = cv2.imdecode(buf, cv2.IMREAD_COLOR)
                    if im is None:
                        continue
                    if im.shape[:2] != (38, 38):
                        im = cv2.resize(im, (38, 38), interpolation=cv2.INTER_AREA)
                    vb, vg = self._extract_features(im, 0, 0)
                    if vb is not None and vg is not None:
                        bgr_vecs.append(vb)
                        grad_vecs.append(vg)
                        names.append(p.name)
                except Exception:
                    pass

        self.mat_names = names
        self.bgr_matrix = np.stack(bgr_vecs, axis=1) if bgr_vecs else None
        self.grad_matrix = np.stack(grad_vecs, axis=1) if grad_vecs else None

    def count(self) -> int:
        return len(self.mat_names)

    def match_slot(self, slot_img) -> tuple[bool, float, str]:
        if slot_img is None or slot_img.size == 0:
            return False, 0.0, ""
        slot38 = (
            cv2.resize(slot_img, (38, 38), interpolation=cv2.INTER_AREA)
            if slot_img.shape[:2] != (38, 38)
            else slot_img
        )

        # 1. Guaranteed Equipment exclusion: Red [X] unusable-equipment badge
        if self._has_red_x_equipment_badge(slot38):
            return False, 0.0, "equip_red_x"

        # 2. Dual-feature template matching across all Material Stash templates
        best_score = -1.0
        best_nm = ""
        if self.bgr_matrix is not None and self.grad_matrix is not None:
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    vb, vg = self._extract_features(slot38, dx, dy)
                    if vb is None or vg is None:
                        continue
                    sc_bgr = vb @ self.bgr_matrix
                    sc_grad = vg @ self.grad_matrix
                    # Dual score rewards both exact BGR matches and dimmed-template silhouette+color matches
                    comb = np.maximum(sc_bgr, 0.45 * sc_bgr + 0.55 * sc_grad)
                    idx = int(np.argmax(comb))
                    val = float(comb[idx])
                    if val > best_score:
                        best_score = val
                        best_nm = self.mat_names[idx]

        if best_score >= MATERIAL_MATCH_THRESHOLD:
            return True, best_score, best_nm

        # 3. Stack-digit fallback for any stacked material (>=2)
        if self._has_stack_count_digits(slot38):
            return True, max(best_score, 0.85), best_nm or "stacked_material"

        return False, max(0.0, best_score), best_nm
