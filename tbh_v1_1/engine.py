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
from .input_ctrl import InputController
from .panel_manager import PanelManager
from .stash_sorter import StashSorter
from .vision_slots import MaterialClassifier, classify_slot


class AutoEngineV11:
    """
    Central coordinator uniting capture, input, panel management, chest claiming,
    smart non-DLC stash sorting, continuous Cube synthesis, and chest collection.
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
        self._slot_states = {}
        self.raw_window_scale = None
        self.raw_window_size = None
        self.chest_band_hint = None

        # Sub-modules
        self.input_ctrl = InputController(self.stop_event)
        self.mat_classifier = MaterialClassifier()
        self.panels = PanelManager(self)
        self.chests = ChestClaimer(self)
        self.stash = StashSorter(self)
        self.crafter = CubeCrafter(self)

        # Runtime statistics & state
        self.is_busy_action = False
        self.busy_label = ""
        self.next_craft_at = 0.0
        self.boxes_blue_count = 0
        self.boxes_brown_count = 0
        self.chests_since_stash_check = 0
        self.stash_requested = False
        self.stash_runs_count = 0
        self.craft_merges_equip = 0
        self.craft_merges_mat = 0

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
        if abs(ww-970*ratio_w) <= 2 and abs(wh-892*ratio_w) <= 2 and ratio_w in (1.,1.25,1.5,1.75,2.,2.5,3.):
            self.raw_window_scale = ratio_w
            return ratio_w
        cands = []
        for c in (dpi_sc, ratio_w, 1.0, 2.0, 1.5, 1.25, 1.75, 0.75):
            if 0.6 <= c <= 3.0 and all(abs(c - ex) > 0.04 for ex in cands):
                cands.append(round(c, 3))

        # A non-standard window only needs one acquisition for all DPI probes.
        raw = capture_rect_1x(self.hwnd, raw_scale=1.0)
        for sc in cands[:4]:
            if raw is None or self.stop_event.is_set():
                break
            test_im = raw if sc == 1 else cv2.resize(
                raw, (round(ww/sc),round(wh/sc)),
                interpolation=cv2.INTER_AREA if sc>1 else cv2.INTER_CUBIC)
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

        # Search a small monochrome pyramid, then verify the candidate at full
        # resolution in BGR. Keep small slots and map labels pixel-exact.
        if crop.shape[0]*crop.shape[1] >= 42000 and min(th,tw) >= 12 and not use_gray:
            if crop.max() < 8:
                return False, None, 0.0
            step = 4 if min(th,tw)>=32 else 2
            def reduced(patch):
                return cv2.cvtColor(cv2.resize(patch,None,fx=1/step,fy=1/step,
                                               interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
            rough = cv2.matchTemplate(reduced(crop),reduced(t),cv2.TM_CCOEFF_NORMED)
            _,score,_,(rx,ry) = cv2.minMaxLoc(rough)
            if score < .38:
                return False, None, 0.0
            pad = step*2
            dx,dy = max(0,rx*step-pad),max(0,ry*step-pad)
            crop = crop[dy:ry*step+th+pad,dx:rx*step+tw+pad]
            x1,y1 = x1+dx,y1+dy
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
                key = (id(blank_tpl), patch.tobytes())
                st = self._slot_states.get(key)
                if st is None:
                    st = classify_slot(patch, blank_tpl)
                    if len(self._slot_states) >= 384:
                        self._slot_states.clear()
                    self._slot_states[key] = st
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
        self.stash_requested = False
        self.next_craft_at = time.time() + self.get_craft_interval()
        self.stop_event.clear()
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
            self.stash_requested = True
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

    def trigger_learn_materials_from_dlc_stash(self):
        if self.is_running():
            self.log("Vui lòng dừng Auto trước khi quét học thêm nguyên liệu.")
            return
        self._run_one_shot("learn_mat", self.stash.learn_materials_from_open_stash)

    # ------------------------------------------------------------------
    # Main High-Speed Worker Loop
    # ------------------------------------------------------------------
    def _loop(self):
        first_frame = True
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
                first_frame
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

            first_frame = False
            if img is not None and now - last_panel_t >= PANEL_CACHE_SECONDS:
                cached_panels = self.panels.detect_panels(img, 1.0)
                last_panel_t = now

            # 1. Fast Box Claiming
            claimed_now = False
            eff_box_cd = 0.5 if now < stash_blocked_until else BOX_COOLDOWN
            if now - last_box_t >= eff_box_cd:
                if img is not None:
                    claimed_now, _ = self.chests.claim_box(img)
                else:
                    claimed_now, _ = self.chests.claim_box(band_img, y_offset_1x=band_y0)
                if claimed_now:
                    last_box_t = time.time()

            # Never act on a pre-click frame or treat the team tab as 21 occupied slots.
            auto_stash = self.cfg.get("auto_stash_enabled", True)
            threshold = max(3, int(self.cfg.get("hidden_ui_stash_chest_threshold",14) or 14))
            due = auto_stash and now >= stash_blocked_until and now-last_stash_t >= STASH_CHECK_COOLDOWN
            craft = self.next_craft_at==0 or (self.cfg.get("auto_craft_periodic",True) and now>=self.next_craft_at)
            reason = ""
            if self.stash_requested:
                self.stash_requested = False
                reason = "Cất kho theo yêu cầu"
            elif due and self.chests_since_stash_check>=threshold:
                reason = f"Kiểm tra túi sau {self.chests_since_stash_check} rương"
            elif due and img is not None and cached_panels["hero"][0] and not claimed_now:
                hero=cached_panels["hero"][1]
                if self.panels.bag_sort_button(img,hero):
                    last_stash_t=now
                    if self.scan_grid(img,hero,HERO_BAG_GRID_OFFSET,3,7)==(0,21,0):
                        reason="Túi đầy"
            if reason or craft:
                current=self.capture()
                if current is None:
                    if not self.sleep(.15):
                        break
                    continue
                panels=self.panels.detect_panels(current)
                hero=panels["hero"][1]
                if reason=="Túi đầy" and (not hero or not self.panels.bag_sort_button(current,hero)
                                         or self.scan_grid(current,hero,HERO_BAG_GRID_OFFSET,3,7)!=(0,21,0)):
                    last_panel_t=0.0
                    continue
                if panels["portal"][0] or (hero and not self.panels.bag_sort_button(current,hero)):
                    if reason:
                        last_stash_t=now
                    if craft:
                        self.next_craft_at=now+5
                    if not self.sleep(.12):
                        break
                    continue
                if reason:
                    last_stash_t=now
                    self.chests_since_stash_check=0
                    self.is_busy_action=True
                    self.busy_label=reason
                    self.log(reason)
                    try:
                        ok=self.stash.stash_backpack(img=current,allow_craft=auto_stash)
                        if not ok:
                            stash_blocked_until=time.time()+15
                        if self.cfg.get("auto_hide_game_ui",True):
                            self.panels.hide_game_ui()
                    finally:
                        self.is_busy_action=False
                        self.busy_label=""
                elif craft:
                    self.log("Ghép ngay" if self.next_craft_at==0 else "Đến chu kỳ tổng hợp")
                    self.crafter.execute_craft_cycle()
                last_panel_t=0.0

            if claimed_now:
                if not self.sleep(0.01):
                    break
            else:
                if not self.sleep(SCAN_INTERVAL):
                    break
