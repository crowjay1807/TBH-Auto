# TBH Auto — Core Orchestrator Engine

import ctypes
import threading
import time
import cv2
import numpy as np
import win32gui

from .capture import capture_rect_1x, find_game_window
from .chest_claimer import ChestClaimer
from .config_store import resource_path
from .constants import (
    BASE_SLOT_PITCH,
    BASE_SLOT_SIZE,
    BOX_COOLDOWN,
    HERO_BAG_GRID_OFFSET,
    PANEL_CACHE_SECONDS,
    SCAN_INTERVAL,
    STASH_CHECK_COOLDOWN,
    TEMPLATE_SPECS,
    USER32,
)
from .cube_crafter import CubeCrafter
from .farm_meter import FarmMeter
from .input_ctrl import InputController
from .panel_manager import PanelManager
from .portal_navigator import PortalNavigator
from .stash_sorter import StashSorter
from .vision_slots import MaterialClassifier, classify_slot


class AutoEngineV11:
    """
    Central coordinator uniting capture, input, panel management, chest claiming,
    smart non-DLC stash sorting, continuous Cube synthesis, and sequential Portal map farming.
    """

    def __init__(self, cfg: dict, log_cb=None):
        self.cfg = cfg
        self.log_cb = log_cb
        self.stop_event = threading.Event()
        self.stop_event.set()
        self.worker_thread = None
        self.manual_thread = None

        self.hwnd = None
        self.own_gui_hwnd = None
        self.base_templates = {}
        self.scaled_cache = {}
        self.raw_window_scale = None
        self.raw_window_size = None
        self.chest_band_hint = None

        # Sub-modules
        self.input_ctrl = InputController(self.stop_event)
        self.mat_classifier = MaterialClassifier()
        self.panels = PanelManager(self)
        self.chests = ChestClaimer(self)
        self.stash = StashSorter(self)
        self.meter = FarmMeter(self)
        self.crafter = CubeCrafter(self)
        self.portal = PortalNavigator(self)

        # Runtime statistics & state
        self.is_busy_action = False
        self.busy_label = ""
        self.next_craft_at = 0.0
        self.boxes_blue_count = 0
        self.boxes_brown_count = 0
        self.chests_since_stash_check = 0
        self.stash_runs_count = 0
        self.craft_merges_equip = 0
        self.craft_merges_mat = 0

        self.current_map_idx = 0
        self.current_map_label = "Giữ nguyên màn hiện tại"
        self.map_started_at = 0.0
        self.map_no_blue_clears = 0
        self.map_last_clear_t = 0.0
        self.map_blue_seen_this_stage = False
        self.map_initial_nav_done = False

        self._load_templates()

    def log(self, msg: str):
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        if self.log_cb:
            try:
                self.log_cb(line)
            except Exception:
                pass

    def _load_templates(self):
        for k, rel in TEMPLATE_SPECS.items():
            p = resource_path(rel)
            if p.is_file():
                buf = np.fromfile(str(p), dtype=np.uint8)
                self.base_templates[k] = cv2.imdecode(buf, cv2.IMREAD_COLOR)
            else:
                self.base_templates[k] = None

        cb = self.base_templates.get("chest_blue")
        if cb is not None and cb.shape[0] >= 25 and cb.shape[1] >= 46:
            self.base_templates["chest_blue_icon"] = cb[2:24, 11:45].copy()
        cn = self.base_templates.get("chest_brown")
        if cn is not None and cn.shape[0] >= 25 and cn.shape[1] >= 46:
            self.base_templates["chest_brown_icon"] = cn[3:24, 12:45].copy()

    def tpl(self, key: str, scale: float = 1.0):
        base = self.base_templates.get(key)
        if base is None:
            return None
        s_key = round(float(scale), 3)
        if abs(s_key - 1.0) < 0.01:
            return base
        cache_key = (key, s_key)
        cached = self.scaled_cache.get(cache_key)
        if cached is not None:
            return cached
        bh, bw = base.shape[:2]
        nw = max(4, int(round(bw * s_key)))
        nh = max(4, int(round(bh * s_key)))
        interp = cv2.INTER_AREA if s_key < 1.0 else cv2.INTER_CUBIC
        resized = cv2.resize(base, (nw, nh), interpolation=interp)
        if len(self.scaled_cache) > 600:
            self.scaled_cache.clear()
        self.scaled_cache[cache_key] = resized
        return resized

    @staticmethod
    def _s(val: float, scale: float = 1.0) -> int:
        return int(round(val * scale))

    def _window_dpi_scale(self) -> float:
        if self.hwnd and USER32 is not None:
            try:
                dpi = ctypes.windll.user32.GetDpiForWindow(self.hwnd)
                if dpi and dpi > 0:
                    return round(float(dpi) / 96.0, 3)
            except Exception:
                pass
        return 1.0

    def get_raw_window_scale(self) -> float:
        if not self.hwnd:
            return 1.0
        try:
            wl, wt, wr, wb = win32gui.GetWindowRect(self.hwnd)
            ww, wh = wr - wl, wb - wt
        except Exception:
            return 1.0
        if ww <= 10 or wh <= 10:
            return 1.0
        if self.raw_window_scale is not None and self.raw_window_size == (ww, wh):
            return self.raw_window_scale

        self.raw_window_size = (ww, wh)
        dpi_sc = self._window_dpi_scale()
        ratio_w = round(ww / 970.0, 2)
        cands = []
        for c in (dpi_sc, ratio_w, 1.0, 2.0, 1.5, 1.25, 1.75, 0.75):
            if 0.6 <= c <= 3.0 and all(abs(c - ex) > 0.04 for ex in cands):
                cands.append(round(c, 3))

        for sc in cands[:4]:
            test_im = capture_rect_1x(self.hwnd, raw_scale=sc, sub_rect_1x=None)
            if test_im is None:
                continue
            th, tw = test_im.shape[:2]
            hdr_band = (0, int(th * 0.08), tw, int(th * 0.50))
            bar_band = (0, int(th * 0.60), tw, th)
            for k, reg in (
                ("anchor_hero", hdr_band),
                ("anchor_storage", hdr_band),
                ("anchor_cube", hdr_band),
                ("btn_ui_show_ctx", bar_band),
                ("btn_ui_hide_ctx", bar_band),
            ):
                ok, _, cf = self.find_tpl(test_im, k, 1.0, reg, 0.80)
                if ok and cf >= 0.80:
                    self.raw_window_scale = sc
                    return sc

        self.raw_window_scale = (
            ratio_w if (abs(dpi_sc - 1.0) < 0.03 and ratio_w in (1.25, 1.5, 1.75, 2.0)) else dpi_sc
        )
        return self.raw_window_scale

    def ensure_hwnd(self) -> bool:
        if not self.hwnd or not win32gui.IsWindow(self.hwnd) or not win32gui.IsWindowVisible(self.hwnd):
            self.hwnd = find_game_window()
            self.raw_window_scale = None
            self.raw_window_size = None
        return bool(self.hwnd)

    def capture(self, sub_rect_1x: tuple[int, int, int, int] | None = None):
        if self.stop_event.is_set() or not self.ensure_hwnd():
            return None
        try:
            raw_sc = self.get_raw_window_scale()
            return capture_rect_1x(self.hwnd, raw_scale=raw_sc, sub_rect_1x=sub_rect_1x)
        except Exception:
            self.hwnd = None
            self.raw_window_scale = None
            return None

    def get_1x_window_dims(self) -> tuple[int, int]:
        if not self.ensure_hwnd():
            return 970, 892
        wl, wt, wr, wb = win32gui.GetWindowRect(self.hwnd)
        sc = self.get_raw_window_scale()
        return max(16, int(round((wr - wl) / sc))), max(16, int(round((wb - wt) / sc)))

    def to_screen_1x(self, lx_1x: int, ly_1x: int) -> tuple[int, int]:
        return self.input_ctrl.to_screen_1x(self.hwnd, self.get_raw_window_scale(), lx_1x, ly_1x)

    def sleep(self, sec: float) -> bool:
        return self.input_ctrl.sleep(sec)

    def click(
        self,
        img,
        lx: int,
        ly: int,
        post_wait: float = 0.14,
        fast: bool = False,
        right_button: bool = False,
        park_away: bool = False,
    ) -> bool:
        return self.input_ctrl.click(
            self.hwnd,
            img,
            lx,
            ly,
            post_wait=post_wait,
            fast=fast,
            right_button=right_button,
            park_away=park_away,
        )

    def wheel_scroll(
        self,
        img,
        lx: int,
        ly: int,
        direction_down: bool,
        pulses: int = 12,
        post_wait: float = 0.18,
    ) -> bool:
        return self.input_ctrl.wheel_scroll(
            self.hwnd,
            img,
            lx,
            ly,
            direction_down=direction_down,
            pulses=pulses,
            post_wait=post_wait,
        )

    def find_tpl(self, img, key: str, scale: float = 1.0, region=None, threshold: float = 0.78, use_gray: bool = False):
        t = self.tpl(key, scale)
        if t is None or img is None:
            return False, None, 0.0
        h, w = img.shape[:2]
        if region is None:
            x1, y1, x2, y2 = 0, 0, w, h
        else:
            x1 = max(0, min(int(region[0]), w - 1))
            y1 = max(0, min(int(region[1]), h - 1))
            x2 = max(x1 + 1, min(int(region[2]), w))
            y2 = max(y1 + 1, min(int(region[3]), h))
        crop = img[y1:y2, x1:x2]
        th, tw = t.shape[:2]
        if crop.shape[0] < th or crop.shape[1] < tw:
            return False, None, 0.0

        res = cv2.matchTemplate(crop, t, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        conf = float(max_val)
        loc = max_loc

        if use_gray:
            g_crop = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            g_tpl = cv2.cvtColor(t, cv2.COLOR_BGR2GRAY)
            _, g_val, _, g_loc = cv2.minMaxLoc(cv2.matchTemplate(g_crop, g_tpl, cv2.TM_CCOEFF_NORMED))
            if float(g_val) > conf:
                conf = float(g_val)
                loc = g_loc

        center = (x1 + loc[0] + tw // 2, y1 + loc[1] + th // 2)
        return conf >= threshold, center, conf

    def find_tpl_box(self, img, key: str, scale: float = 1.0, region=None, threshold: float = 0.78, use_gray: bool = False):
        t = self.tpl(key, scale)
        if t is None or img is None:
            return False, None, 0.0
        th, tw = t.shape[:2]
        ok, center, conf = self.find_tpl(img, key, scale, region, threshold, use_gray=use_gray)
        if center is None:
            return False, None, conf
        tl = (center[0] - tw // 2, center[1] - th // 2)
        return ok, (center, tl, (tw, th)), conf

    def get_grid_slots(self, img, anchor_pt, base_offset: tuple[float, float], rows: int, cols: int, scale: float = 1.0):
        blank_tpl = self.tpl("blank", scale)
        h, w = img.shape[:2]
        slot_sz = max(10, self._s(BASE_SLOT_SIZE, scale))
        half = slot_sz // 2
        pitch = BASE_SLOT_PITCH * scale
        x0 = anchor_pt[0] + base_offset[0] * scale
        y0 = anchor_pt[1] + base_offset[1] * scale

        slots = []
        blanks, occs, uncs = 0, 0, 0
        for r in range(rows):
            for c in range(cols):
                cx = int(round(x0 + c * pitch))
                cy = int(round(y0 + r * pitch))
                x1, y1 = cx - half, cy - half
                x2, y2 = x1 + slot_sz, y1 + slot_sz
                if x1 < 0 or y1 < 0 or x2 > w or y2 > h:
                    uncs += 1
                    slots.append((r, c, (cx, cy), "uncertain", None))
                    continue
                patch = img[y1:y2, x1:x2]
                st = classify_slot(patch, blank_tpl)
                if st == "blank":
                    blanks += 1
                elif st == "occupied":
                    occs += 1
                else:
                    uncs += 1
                slots.append((r, c, (cx, cy), st, patch))
        return blanks, occs, uncs, slots

    def scan_grid(self, img, anchor_pt, base_offset: tuple[float, float], rows: int, cols: int, scale: float = 1.0):
        blanks, occs, uncs, _ = self.get_grid_slots(img, anchor_pt, base_offset, rows, cols, scale)
        return blanks, occs, uncs

    # ------------------------------------------------------------------
    # Lifecycle & User Trigger Commands
    # ------------------------------------------------------------------
    def is_running(self) -> bool:
        return not self.stop_event.is_set() and self.worker_thread is not None and self.worker_thread.is_alive()

    def is_manual_active(self) -> bool:
        return self.manual_thread is not None and self.manual_thread.is_alive()

    def get_craft_interval(self) -> int:
        try:
            return max(15, int(self.cfg.get("craft_interval_sec", 300)))
        except Exception:
            return 300

    def get_countdown_seconds(self) -> int:
        if not self.is_running():
            return self.get_craft_interval()
        return max(0, int(round(self.next_craft_at - time.time())))

    def start(self):
        if self.is_running() or self.is_manual_active():
            return
        self.raw_window_scale = None
        self.is_busy_action = False
        self.busy_label = ""
        self.chests_since_stash_check = 0
        self.map_initial_nav_done = False
        self.next_craft_at = time.time() + self.get_craft_interval()
        self.stop_event.clear()
        self.meter.last_clear = None
        self.meter.reset()
        self.log("Bắt đầu chạy Auto.")
        self.worker_thread = threading.Thread(target=self._loop, daemon=True)
        self.worker_thread.start()

    def stop(self):
        self.stop_event.set()
        self.is_busy_action = False
        self.busy_label = ""
        self.log("Đã dừng Auto.")

    def _run_one_shot(self, label: str, fn):
        if self.is_busy_action or self.is_manual_active():
            return
        if self.is_running() and label == "craft":
            self.next_craft_at = 0.0
            return

        was_stopped = not self.is_running()
        if was_stopped:
            self.raw_window_scale = None
            self.stop_event.clear()

        def _runner():
            try:
                fn()
            finally:
                if was_stopped:
                    self.stop_event.set()
                self.is_busy_action = False
                self.busy_label = ""

        self.manual_thread = threading.Thread(target=_runner, daemon=True)
        self.manual_thread.start()

    def trigger_craft_now(self):
        if self.is_running():
            self.next_craft_at = 0.0
            self.log("Đã kích hoạt Tổng hợp ngay!")
            return
        self._run_one_shot("craft", self.crafter.execute_craft_cycle)

    def trigger_stash_now(self):
        if self.is_running():
            self.chests_since_stash_check = 9999
            self.log("Đã xếp lịch Cất & Phân loại Kho ngay!")
            return

        def _job():
            self.is_busy_action = True
            self.busy_label = "Đang cất & lọc kho..."
            self.stash.stash_backpack(allow_craft=False)
            if self.cfg.get("auto_hide_game_ui", True):
                self.panels.hide_game_ui()

        self._run_one_shot("stash", _job)

    def trigger_clean_stash1_weapons(self):
        if self.is_running():
            self.log("Vui lòng tạm dừng Auto trước khi chạy Dọn vũ khí trong Stash 1.")
            return
        self._run_one_shot("clean_stash1", self.stash.clean_weapons_out_of_stash1)

    def trigger_switch_map_now(self, map_idx: int = 0):
        seq = self.cfg.get("map_sequence") or []
        if not seq:
            self.log("Danh sách map đang trống!")
            return
        self.current_map_idx = max(0, min(int(map_idx), len(seq) - 1))
        if self.is_running():
            self.map_initial_nav_done = False
            self.log(f"Đang chuyển ngay tới Map #{self.current_map_idx + 1}...")
            return

        def _job():
            self.is_busy_action = True
            route = seq[self.current_map_idx]
            self.busy_label = f"Chuyển map {route['level']}..."
            self.portal.navigate_to_map(route)
            if self.cfg.get("auto_hide_game_ui", True):
                self.panels.hide_game_ui()

        self._run_one_shot("nav", _job)

    def trigger_learn_materials_from_dlc_stash(self):
        if self.is_running():
            self.log("Vui lòng dừng Auto trước khi quét học thêm nguyên liệu.")
            return
        self._run_one_shot("learn_mat", self.stash.learn_materials_from_open_stash)

    # ------------------------------------------------------------------
    # Main High-Speed Worker Loop
    # ------------------------------------------------------------------
    def _loop(self):
        last_box_t = 0.0
        last_stash_t = 0.0
        last_panel_t = 0.0
        cached_panels = {
            "stash": (False, None),
            "hero": (False, None),
            "cube": (False, None),
            "portal": (False, None),
        }
        stash_blocked_until = 0.0
        self.next_craft_at = time.time() + self.get_craft_interval()

        while not self.stop_event.is_set():
            now = time.time()
            need_full_frame = (
                not self.map_initial_nav_done
                or (now - last_panel_t >= PANEL_CACHE_SECONDS)
                or (
                    cached_panels["hero"][0]
                    and self.cfg.get("auto_stash_enabled", True)
                    and (now - last_stash_t) >= STASH_CHECK_COOLDOWN
                )
            )

            img = None
            band_img = None
            band_y0 = 0
            if need_full_frame:
                img = self.capture()
                if img is None:
                    if not self.sleep(0.20):
                        break
                    continue
            else:
                w1x, h1x = self.get_1x_window_dims()
                bh = min(h1x, 295)
                if self.chest_band_hint == "top":
                    band_y0 = 0
                    band_img = self.capture(sub_rect_1x=(0, 0, w1x, bh))
                else:
                    band_y0 = max(0, h1x - bh)
                    band_img = self.capture(sub_rect_1x=(0, band_y0, w1x, h1x))
                if band_img is None:
                    if not self.sleep(0.20):
                        break
                    continue

            # 0. Initial Sequential Map Navigation
            if self.cfg.get("map_farming_enabled", False) and not self.map_initial_nav_done:
                seq = self.cfg.get("map_sequence") or []
                self.map_initial_nav_done = True
                if seq:
                    self.current_map_idx = max(0, min(self.current_map_idx, len(seq) - 1))
                    ok_nav = self.portal.navigate_to_map(seq[self.current_map_idx])
                    if not ok_nav and len(seq) > 1:
                        self.portal.advance_to_next_map("bỏ qua màn lỗi")
                    elif self.cfg.get("auto_hide_game_ui", True):
                        self.panels.hide_game_ui()
                    self.is_busy_action = False
                    self.busy_label = ""
                    last_panel_t = 0.0
                    continue
            elif not self.map_initial_nav_done:
                self.map_initial_nav_done = True
                self.meter.begin(self.cfg.get("manual_map"), partial=True)
                if self.meter.refreshed:
                    last_panel_t = 0.0
                    continue
                if self.cfg.get("auto_hide_game_ui", True):
                    self.panels.hide_game_ui(img)
                    last_panel_t = 0.0
                    continue

            if img is not None and (now - last_panel_t >= PANEL_CACHE_SECONDS):
                cached_panels = self.panels.detect_panels(img, 1.0)
                last_panel_t = now

            measured = self.meter.poll(img if img is not None else band_img)
            if self.meter.refreshed:
                img = self.capture()
                if img is None:
                    continue
                last_panel_t = 0.0

            # 1. Fast Box Claiming
            claimed_now = False
            claimed_type = ""
            eff_box_cd = 0.5 if now < stash_blocked_until else BOX_COOLDOWN
            if now - last_box_t >= eff_box_cd:
                if img is not None:
                    claimed_now, claimed_type = self.chests.claim_box(img)
                else:
                    claimed_now, claimed_type = self.chests.claim_box(band_img, y_offset_1x=band_y0)
                if claimed_now:
                    last_box_t = time.time()

            # 2. Sequential Map Farming progression
            if self.cfg.get("map_farming_enabled", False) and (self.cfg.get("map_sequence") or []):
                mode = str(self.cfg.get("map_advance_mode", "clear_or_blue"))
                if self.map_started_at <= 0:
                    self.map_started_at = now

                if mode == "timer":
                    limit_sec = max(15, int(self.cfg.get("map_timer_sec", 180) or 180))
                    if now - self.map_started_at >= limit_sec:
                        self.portal.advance_to_next_map(f"đủ {limit_sec}s")
                        self.is_busy_action = False
                        self.busy_label = ""
                        last_panel_t = 0.0
                        continue
                else:
                    if claimed_now and claimed_type == "blue":
                        if self.cfg.get("map_repeat_on_blue", False) and mode == "clear_or_blue":
                            self.log("Nhận Rương Xanh -> Lặp lại màn hiện tại theo cài đặt.")
                            self.map_no_blue_clears = 0
                            self.map_started_at = time.time()
                        else:
                            self.sleep(0.16)
                            if self.cfg.get("auto_stash_enabled", True):
                                self.stash.stash_backpack(allow_craft=True)
                            self.portal.advance_to_next_map("đã nhận Rương Xanh")
                            self.is_busy_action = False
                            self.busy_label = ""
                            last_panel_t = 0.0
                            continue

                    if now - self.map_last_clear_t >= 8.0 and now - self.map_started_at >= 6.0:
                        clear_frame = img if img is not None else band_img
                        clear_seen = measured if self.meter.label else (
                            self.portal.detect_stage_clear(img, 1.0)
                            if img is not None
                            else self.find_tpl(clear_frame, "round_done", 1.0, None, 0.78)[0]
                        )
                        if clear_seen:
                            self.map_last_clear_t = now
                            self.sleep(0.22)
                            late_img = self.capture()
                            if late_img is not None:
                                l_ok, l_type = self.chests.claim_box(late_img)
                                if l_ok and l_type == "blue":
                                    if not (self.cfg.get("map_repeat_on_blue", False) and mode == "clear_or_blue"):
                                        self.portal.advance_to_next_map("nhận Rương Xanh cuối màn")
                                        self.is_busy_action = False
                                        self.busy_label = ""
                                        last_panel_t = 0.0
                                        continue

                            if mode == "clear_once":
                                self.portal.advance_to_next_map("Clear màn")
                                self.is_busy_action = False
                                self.busy_label = ""
                                last_panel_t = 0.0
                                continue
                            else:
                                self.map_no_blue_clears += 1
                                max_clears = max(1, int(self.cfg.get("map_no_blue_clear_limit", 2) or 2))
                                self.log(f"Clear màn chưa rơi rương xanh ({self.map_no_blue_clears}/{max_clears}).")
                                if self.map_no_blue_clears >= max_clears:
                                    self.portal.advance_to_next_map(f"đủ {max_clears} lần Clear")
                                    self.is_busy_action = False
                                    self.busy_label = ""
                                    last_panel_t = 0.0
                                    continue

            # 3. Backpack Full Check
            if self.cfg.get("auto_stash_enabled", True) and now >= stash_blocked_until and (now - last_stash_t) >= STASH_CHECK_COOLDOWN:
                chest_trig = max(5, int(self.cfg.get("hidden_ui_stash_chest_threshold", 14) or 14))
                if cached_panels["hero"][0] and img is not None:
                    b_blanks, _, b_uncs = self.scan_grid(img, cached_panels["hero"][1], HERO_BAG_GRID_OFFSET, 3, 7, 1.0)
                    if b_blanks == 0 and b_uncs == 0:
                        last_stash_t = time.time()
                        self.is_busy_action = True
                        self.busy_label = "Túi đầy -> Cất kho..."
                        ok = self.stash.stash_backpack(img=img, allow_craft=True)
                        if self.cfg.get("auto_hide_game_ui", True):
                            self.panels.hide_game_ui()
                        self.is_busy_action = False
                        self.busy_label = ""
                        last_panel_t = 0.0
                        if not ok:
                            stash_blocked_until = time.time() + 15.0
                elif not cached_panels["hero"][0] and self.chests_since_stash_check >= chest_trig:
                    last_stash_t = time.time()
                    self.is_busy_action = True
                    self.busy_label = "Mở UI kiểm tra túi..."
                    ok = self.stash.stash_backpack(allow_craft=True)
                    if self.cfg.get("auto_hide_game_ui", True):
                        self.panels.hide_game_ui()
                    self.is_busy_action = False
                    self.busy_label = ""
                    last_panel_t = 0.0
                    if not ok:
                        stash_blocked_until = time.time() + 15.0

            # 4. Periodic Continuous Auto Synthesis
            if self.next_craft_at == 0 or (self.cfg.get("auto_craft_periodic", True) and time.time() >= self.next_craft_at):
                self.crafter.execute_craft_cycle()
                last_panel_t = 0.0

            if claimed_now:
                if not self.sleep(0.01):
                    break
            else:
                if not self.sleep(SCAN_INTERVAL):
                    break
