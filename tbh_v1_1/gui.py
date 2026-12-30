import ctypes
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

import win32api
import win32con
import win32gui

from .config_store import load_config, save_config
from .constants import (
    APP_VERSION, DIFFICULTY_KEY_FROM_VN, DIFFICULTY_ORDER, DIFFICULTY_VN,
    HOTKEY_ID_TOGGLE, HOTKEY_VK_MAP, KERNEL32, MOD_NOREPEAT, MSG,
    RECOMMENDED_MAP_PRESET, SHCORE, USER32, WM_HOTKEY, WM_QUIT,
)
from .engine import AutoEngineV11
from .farm_view import FarmView
from .updates import Updates
from .level_import import import_label

ROUTING_MODES = {
    "force_non_dlc": "Không DLC — nguyên liệu vào Stash 1, trang bị vào Stash 2 trở đi",
    "has_dlc": "Có DLC — game tự chuyển nguyên liệu vào Material Stash",
}


class TBHAutoAppV11:
    BASE_FULL_W = 790
    BASE_FULL_H = 676
    BASE_MINI_W = 590
    BASE_MINI_H = 176

    def __init__(self, root: tk.Tk):
        self.root = root
        self.cfg = load_config()
        self.log_lines = []
        self.engine = AutoEngineV11(self.cfg, log_cb=self._enqueue_log)
        self._pending_logs = []
        self._log_lock = threading.Lock()

        self.is_closing = False
        self.is_mini_mode = False
        self.applied_scale = 1.0
        self.current_monitor_handle = None

        self.hk_thread_id = None
        self.hk_registered = False
        self.active_hk_name = str(self.cfg.get("hotkey", "F4")).upper()

        self.root.title(f"TBH Auto {APP_VERSION}")
        self.root.configure(bg="#14171c")
        self.root.resizable(True, True)

        self._init_fonts()
        self._init_vars()
        self._build_ui()

        if self.cfg.get("always_on_top", False):
            self.root.attributes("-topmost", True)

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._start_hotkey_thread()

        # Apply initial monitor DPI & resolution scale immediately after window realization
        self.root.update_idletasks()
        try:
            self.engine.own_gui_hwnd = win32gui.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        except Exception:
            pass
        self._check_and_apply_monitor_scale(force=True)
        self.root.after(220, self._ui_tick)

    def _init_fonts(self):
        self.f_title = tkfont.Font(family="Segoe UI", size=11, weight="bold")
        self.f_status = tkfont.Font(family="Segoe UI", size=11, weight="bold")
        self.f_section = tkfont.Font(family="Segoe UI", size=9, weight="bold")
        self.f_body = tkfont.Font(family="Segoe UI", size=9)
        self.f_bold = tkfont.Font(family="Segoe UI", size=9, weight="bold")
        self.f_small = tkfont.Font(family="Segoe UI", size=8)
        self.f_mono = tkfont.Font(family="Consolas", size=8)

    def _init_vars(self):
        c = self.cfg
        self.v_blue = tk.BooleanVar(value=bool(c.get("auto_claim_blue", True)))
        self.v_brown = tk.BooleanVar(value=bool(c.get("auto_claim_brown", True)))

        self.v_stash = tk.BooleanVar(value=bool(c.get("auto_stash_enabled", True)))
        mode = c.get("stash_routing_mode")
        self.v_routing = tk.StringVar(value=ROUTING_MODES.get(mode, ROUTING_MODES["force_non_dlc"]))
        self.v_eq_tabs = tk.StringVar(value=str(c.get("equip_stash_tabs", "2,3,4,5")))
        self.v_chest_trig = tk.StringVar(value=str(c.get("hidden_ui_stash_chest_threshold", 14)))

        self.v_craft_per = tk.BooleanVar(value=bool(c.get("auto_craft_periodic", True)))
        self.v_craft_sec = tk.StringVar(value=str(c.get("craft_interval_sec", 300)))
        self.v_craft_eq = tk.BooleanVar(value=bool(c.get("auto_craft_equip", True)))
        self.v_max_eq = tk.StringVar(value=str(c.get("max_equip_merges", 10)))
        self.v_craft_mat = tk.BooleanVar(value=bool(c.get("auto_craft_materials", False)))
        self.v_max_mat = tk.StringVar(value=str(c.get("max_material_merges", 10)))
        self.v_hide_game_ui = tk.BooleanVar(value=bool(c.get("auto_hide_game_ui", True)))

        self.v_map_en = tk.BooleanVar(value=bool(c.get("map_farming_enabled", False)))
        self.v_map_mode = tk.StringVar(value=str(c.get("map_advance_mode", "clear_or_blue")))
        self.v_map_clears = tk.StringVar(value=str(c.get("map_no_blue_clear_limit", 2)))
        self.v_map_timer = tk.StringVar(value=str(c.get("map_timer_sec", 180)))
        self.v_map_loop = tk.BooleanVar(value=bool(c.get("map_loop_sequence", True)))
        self.v_map_rep_blue = tk.BooleanVar(value=bool(c.get("map_repeat_on_blue", False)))

        self.v_pick_diff = tk.StringVar(value=DIFFICULTY_VN["normal"])
        self.v_pick_from = tk.StringVar(value="1-1")
        self.v_pick_to = tk.StringVar(value="1-5")

        self.v_hotkey = tk.StringVar(value=str(c.get("hotkey", "F4")).upper())
        self.v_scale_mode = tk.StringVar(value=str(c.get("ui_scale_mode", "auto")))
        self.v_min_on_start = tk.BooleanVar(value=bool(c.get("auto_minimize_on_start", False)))
        self.v_topmost = tk.BooleanVar(value=bool(c.get("always_on_top", False)))

        for var in (
            self.v_blue,
            self.v_brown,
            self.v_stash,
            self.v_routing,
            self.v_craft_per,
            self.v_craft_eq,
            self.v_craft_mat,
            self.v_hide_game_ui,
            self.v_map_en,
            self.v_map_mode,
            self.v_map_loop,
            self.v_map_rep_blue,
            self.v_min_on_start,
        ):
            var.trace_add("write", lambda *_: self._sync_cfg_from_vars())

    def _sync_cfg_from_vars(self):
        c = self.cfg
        c["auto_claim_blue"] = bool(self.v_blue.get())
        c["auto_claim_brown"] = bool(self.v_brown.get())
        c["auto_stash_enabled"] = bool(self.v_stash.get())
        c["stash_routing_mode"] = next(k for k, label in ROUTING_MODES.items() if label == self.v_routing.get())
        c["material_stash_tab"] = 1
        c["equip_stash_tabs"] = self.v_eq_tabs.get().strip() or "2,3,4,5"
        try:
            c["hidden_ui_stash_chest_threshold"] = max(3, int(self.v_chest_trig.get().strip() or "14"))
        except Exception:
            pass

        c["auto_craft_periodic"] = bool(self.v_craft_per.get())
        try:
            c["craft_interval_sec"] = max(15, int(self.v_craft_sec.get().strip() or "300"))
        except Exception:
            pass
        c["auto_craft_equip"] = bool(self.v_craft_eq.get())
        try:
            c["max_equip_merges"] = max(1, min(10, int(self.v_max_eq.get().strip() or "10")))
        except Exception:
            pass
        c["auto_craft_materials"] = bool(self.v_craft_mat.get())
        try:
            c["max_material_merges"] = max(1, min(10, int(self.v_max_mat.get().strip() or "10")))
        except Exception:
            pass
        c["auto_hide_game_ui"] = bool(self.v_hide_game_ui.get())

        c["map_farming_enabled"] = bool(self.v_map_en.get())
        c["map_advance_mode"] = self.v_map_mode.get()
        try:
            c["map_no_blue_clear_limit"] = max(1, int(self.v_map_clears.get().strip() or "2"))
        except Exception:
            pass
        try:
            c["map_timer_sec"] = max(15, int(self.v_map_timer.get().strip() or "180"))
        except Exception:
            pass
        c["map_loop_sequence"] = bool(self.v_map_loop.get())
        c["map_repeat_on_blue"] = bool(self.v_map_rep_blue.get())
        c["auto_minimize_on_start"] = bool(self.v_min_on_start.get())
        c["always_on_top"] = bool(self.v_topmost.get())
        save_config(c)

    def _build_ui(self):
        self.style = ttk.Style()
        try:
            self.style.theme_use("clam")
        except Exception:
            pass
        self._apply_ttk_theme(1.0)

        # Top Persistent Status & Action Bar (Visible in BOTH Full and Mini modes!)
        self.top_bar = tk.Frame(self.root, bg="#1d222b", padx=10, pady=7)
        self.top_bar.pack(fill="x", padx=6, pady=(6, 4))

        row1 = tk.Frame(self.top_bar, bg="#1d222b")
        row1.pack(fill="x")

        self.lbl_status = tk.Label(
            row1, text="AUTO ĐANG DỪNG", font=self.f_status, fg="#ff5c5c", bg="#1d222b"
        )
        self.lbl_status.pack(side="left")

        self.lbl_timer = tk.Label(
            row1, text="Tổng hợp: 300s", font=self.f_body, fg="#c9d1d9", bg="#1d222b"
        )
        self.lbl_timer.pack(side="left", padx=(10, 0))

        # Minimize to Taskbar + Mini-Bar toggle on top-right
        self.btn_minimize = tk.Button(
            row1,
            text="— Ẩn xuống",
            font=self.f_small,
            fg="#e6edf3",
            bg="#30363d",
            activebackground="#484f58",
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=8,
            pady=2,
            cursor="hand2",
            command=self.minimize_to_taskbar,
        )
        self.btn_minimize.pack(side="right", padx=(4, 0))

        self.btn_mini_mode = tk.Button(
            row1,
            text="Thu gọn ▲",
            font=self.f_small,
            fg="#e6edf3",
            bg="#30363d",
            activebackground="#484f58",
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=8,
            pady=2,
            cursor="hand2",
            command=self.toggle_mini_mode,
        )
        self.btn_mini_mode.pack(side="right")

        row2 = tk.Frame(self.top_bar, bg="#1d222b")
        row2.pack(fill="x", pady=(6, 0))

        self.btn_toggle = tk.Button(
            row2,
            text=f"▶ Chạy Auto ({self.active_hk_name})",
            font=self.f_bold,
            fg="#ffffff",
            bg="#238636",
            activebackground="#2ea043",
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=10,
            pady=4,
            cursor="hand2",
            command=self.toggle_auto,
        )
        self.btn_toggle.pack(side="left")

        self.btn_craft_now = tk.Button(
            row2,
            text="⚡ Tổng hợp ngay",
            font=self.f_bold,
            fg="#ffffff",
            bg="#0e7490",
            activebackground="#155e75",
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=10,
            pady=4,
            cursor="hand2",
            command=self.on_click_craft_now,
        )
        self.btn_craft_now.pack(side="left", padx=(6, 0))

        self.btn_stash_now = tk.Button(
            row2,
            text="📦 Cất & Lọc Kho",
            font=self.f_bold,
            fg="#ffffff",
            bg="#6e40c9",
            activebackground="#8957e5",
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=10,
            pady=4,
            cursor="hand2",
            command=self.on_click_stash_now,
        )
        self.btn_stash_now.pack(side="left", padx=(6, 0))

        self.lbl_quick_stats = tk.Label(
            row2,
            text="Map: Giữ nguyên | Rương: 0/0",
            font=self.f_small,
            fg="#8b949e",
            bg="#1d222b",
        )
        self.lbl_quick_stats.pack(side="right")

        # Full Mode Body (Notebook with 4 clean tabs)
        self.body_frame = tk.Frame(self.root, bg="#14171c")
        self.body_frame.pack(expand=True, fill="both", padx=6, pady=(0, 6))

        self.notebook = ttk.Notebook(self.body_frame)
        self.notebook.pack(expand=True, fill="both")

        self.tab_general = tk.Frame(self.notebook, bg="#181c24", padx=10, pady=8)
        self.tab_map = tk.Frame(self.notebook, bg="#181c24", padx=10, pady=8)
        self.tab_stash = tk.Frame(self.notebook, bg="#181c24", padx=10, pady=8)
        self.tab_ui_log = tk.Frame(self.notebook, bg="#181c24", padx=10, pady=8)

        self.notebook.add(self.tab_general, text=" ⚙ Tổng Hợp & UI ")
        self.notebook.add(self.tab_map, text=" 🗺 Treo Map Thứ Tự ")
        self.notebook.add(self.tab_stash, text=" 📦 Kho Nguyên Liệu ")
        self.notebook.add(self.tab_ui_log, text=" 🖥 Khung Auto & Nhật Ký ")

        self.farm_view = FarmView(self)
        self._build_tab_general()
        self._build_tab_map()
        self._build_tab_stash()
        self._build_tab_ui_log()

    def _mk_chk(self, parent, text, var):
        return tk.Checkbutton(
            parent,
            text=text,
            variable=var,
            font=self.f_body,
            fg="#e6edf3",
            bg=parent["bg"],
            selectcolor="#0d1117",
            activebackground=parent["bg"],
            activeforeground="#ffffff",
            anchor="w",
        )

    def _mk_card(self, parent, title: str):
        frm = tk.LabelFrame(
            parent,
            text=f" {title} ",
            font=self.f_section,
            fg="#58a6ff",
            bg="#181c24",
            bd=1,
            relief="groove",
            padx=8,
            pady=6,
        )
        frm.pack(fill="x", pady=(0, 8))
        return frm

    def _build_tab_general(self):
        c1 = self._mk_card(self.tab_general, "1. Tự động Nhận Rương & Ẩn/Mở UI trong Game")
        self._mk_chk(c1, "Tự động nhận Rương Xanh (ưu tiên click liên hoàn siêu tốc)", self.v_blue).pack(fill="x")
        self._mk_chk(c1, "Tự động nhận Rương Gỗ / Thường", self.v_brown).pack(fill="x")
        self._mk_chk(
            c1,
            "Tự động MỞ UI khi bắt đầu ghép đồ/cất kho và ẨN UI xuống [↓] sau khi hoàn tất",
            self.v_hide_game_ui,
        ).pack(fill="x", pady=(2, 0))

        c2 = self._mk_card(self.tab_general, "2. Tự động Tổng Hợp (CUBE — Trang bị & Nguyên liệu)")
        self._mk_chk(c2, "Bật tự động tổng hợp định kỳ theo bộ đếm ngược", self.v_craft_per).pack(fill="x")

        r_int = tk.Frame(c2, bg="#181c24")
        r_int.pack(fill="x", pady=3)
        tk.Label(r_int, text="Chu kỳ tự động tổng hợp (giây):", font=self.f_body, fg="#c9d1d9", bg="#181c24").pack(
            side="left"
        )
        e_sec = tk.Entry(
            r_int, textvariable=self.v_craft_sec, width=7, font=self.f_body, bg="#0d1117", fg="#ffffff", insertbackground="#ffffff"
        )
        e_sec.pack(side="left", padx=(8, 6))
        e_sec.bind("<FocusOut>", lambda _e: self._sync_cfg_from_vars())
        tk.Label(r_int, text="(Mặc định: 300s)", font=self.f_small, fg="#8b949e", bg="#181c24").pack(side="left")

        self._mk_chk(
            c2,
            "Tự động điền & ghép TRANG BỊ (🗡 Trang bị — tối đa 10 lần)",
            self.v_craft_eq,
        ).pack(fill="x", pady=2)

        self._mk_chk(
            c2,
            "Tự động điền & ghép NGUYÊN LIỆU (🥈 Nguyên liệu — tối đa 10 lần)",
            self.v_craft_mat,
        ).pack(fill="x", pady=2)

        c3 = self._mk_card(self.tab_general, "3. Thống kê phiên chạy hiện tại")
        self.lbl_full_stats = tk.Label(
            c3,
            text="Rương Xanh: 0 | Rương Thường: 0 | Lần cất kho: 0 | Ghép Trang bị: 0 | Ghép Nguyên liệu: 0",
            font=self.f_body,
            fg="#7ee787",
            bg="#181c24",
            anchor="w",
            justify="left",
        )
        self.lbl_full_stats.pack(fill="x")

    def _build_tab_map(self):
        c1 = self._mk_card(self.tab_map, "Treo Map Theo Thứ Tự (Mở qua Cổng Dịch Chuyển PORTAL)")
        self._mk_chk(c1, "Bật chức năng tự động chuyển & treo map theo danh sách bên dưới", self.v_map_en).pack(
            fill="x"
        )

        r_mode = tk.Frame(c1, bg="#181c24")
        r_mode.pack(fill="x", pady=(4, 2))
        tk.Label(r_mode, text="Điều kiện qua map kế:", font=self.f_body, fg="#c9d1d9", bg="#181c24").pack(side="left")

        modes = [
            ("Rương Xanh / Đủ lần Clear", "clear_or_blue"),
            ("Clear màn 1 lần là qua", "clear_once"),
            ("Theo thời gian (giây)", "timer"),
        ]
        for txt, val in modes:
            tk.Radiobutton(
                r_mode,
                text=txt,
                variable=self.v_map_mode,
                value=val,
                font=self.f_small,
                fg="#e6edf3",
                bg="#181c24",
                selectcolor="#0d1117",
                activebackground="#181c24",
                activeforeground="#ffffff",
            ).pack(side="left", padx=(6, 0))

        r_param = tk.Frame(c1, bg="#181c24")
        r_param.pack(fill="x", pady=2)
        tk.Label(r_param, text="Số Clear tối đa nếu k rơi rương xanh:", font=self.f_small, fg="#c9d1d9", bg="#181c24").pack(
            side="left"
        )
        e_cl = tk.Entry(r_param, textvariable=self.v_map_clears, width=4, font=self.f_small, bg="#0d1117", fg="#ffffff")
        e_cl.pack(side="left", padx=(4, 12))
        e_cl.bind("<FocusOut>", lambda _e: self._sync_cfg_from_vars())

        tk.Label(r_param, text="Thời gian mỗi map (giây):", font=self.f_small, fg="#c9d1d9", bg="#181c24").pack(
            side="left"
        )
        e_tm = tk.Entry(r_param, textvariable=self.v_map_timer, width=5, font=self.f_small, bg="#0d1117", fg="#ffffff")
        e_tm.pack(side="left", padx=(4, 10))
        e_tm.bind("<FocusOut>", lambda _e: self._sync_cfg_from_vars())

        r_opt2 = tk.Frame(c1, bg="#181c24")
        r_opt2.pack(fill="x")
        self._mk_chk(r_opt2, "Lặp lại vòng danh sách map", self.v_map_loop).pack(side="left")
        self._mk_chk(r_opt2, "Lặp lại map cũ nếu rơi Rương Xanh", self.v_map_rep_blue).pack(side="left", padx=(12, 0))

        # Builder bar to add 1 map or a whole stage range (e.g. 1-1 -> 1-10)
        c2 = self._mk_card(self.tab_map, "Thêm Map & Thứ Tự Tuyến Treo")
        add_bar = tk.Frame(c2, bg="#181c24")
        add_bar.pack(fill="x", pady=(0, 6))

        all_stages = [f"{ch}-{st}" for ch in range(1, 4) for st in range(1, 11)]
        tk.Label(add_bar, text="Độ khó:", font=self.f_small, fg="#c9d1d9", bg="#181c24").pack(side="left")
        cb_diff = ttk.Combobox(
            add_bar,
            textvariable=self.v_pick_diff,
            values=[DIFFICULTY_VN[d] for d in DIFFICULTY_ORDER],
            state="readonly",
            width=12,
            font=self.f_small,
        )
        cb_diff.pack(side="left", padx=(4, 8))

        tk.Label(add_bar, text="Từ màn:", font=self.f_small, fg="#c9d1d9", bg="#181c24").pack(side="left")
        cb_from = ttk.Combobox(add_bar, textvariable=self.v_pick_from, values=all_stages, state="readonly", width=5, font=self.f_small)
        cb_from.pack(side="left", padx=(4, 6))

        tk.Label(add_bar, text="Đến:", font=self.f_small, fg="#c9d1d9", bg="#181c24").pack(side="left")
        cb_to = ttk.Combobox(add_bar, textvariable=self.v_pick_to, values=all_stages, state="readonly", width=5, font=self.f_small)
        cb_to.pack(side="left", padx=(4, 8))

        tk.Button(
            add_bar,
            text="+ Thêm 1 màn",
            font=self.f_small,
            bg="#238636",
            fg="#ffffff",
            relief="flat",
            padx=7,
            pady=2,
            command=self._map_add_single,
        ).pack(side="left", padx=(0, 4))

        tk.Button(
            add_bar,
            text="+ Thêm dải",
            font=self.f_small,
            bg="#0e7490",
            fg="#ffffff",
            relief="flat",
            padx=7,
            pady=2,
            command=self._map_add_range,
        ).pack(side="left", padx=(0, 4))

        tk.Button(
            add_bar,
            text="Nạp tuyến gợi ý",
            font=self.f_small,
            bg="#30363d",
            fg="#e6edf3",
            relief="flat",
            padx=7,
            pady=2,
            command=self._map_load_preset,
        ).pack(side="left")

        ttk.Button(add_bar, text="Học màn", command=lambda:import_label(self)).pack(side="right")
        list_row = tk.Frame(c2, bg="#181c24")
        list_row.pack(fill="both", expand=True)

        self.map_listbox = tk.Listbox(
            list_row,
            height=7,
            font=self.f_body,
            bg="#0d1117",
            fg="#e6edf3",
            selectbackground="#1f6feb",
            exportselection=False,
        )
        self.map_listbox.pack(side="left", fill="both", expand=True)

        sb = tk.Scrollbar(list_row, orient="vertical", command=self.map_listbox.yview)
        sb.pack(side="left", fill="y")
        self.map_listbox.configure(yscrollcommand=sb.set)

        btns = tk.Frame(list_row, bg="#181c24")
        btns.pack(side="left", fill="y", padx=(8, 0))
        for txt, cmd, bgc in [
            ("Chuyển lên ↑", self._map_move_up, "#30363d"),
            ("Chuyển xuống ↓", self._map_move_down, "#30363d"),
            ("Xóa màn chọn", self._map_remove_sel, "#8b2635"),
            ("Xóa tất cả", self._map_clear_all, "#30363d"),
            ("▶ Tới màn chọn", self._map_go_selected_now, "#1f6feb"),
        ]:
            tk.Button(
                btns,
                text=txt,
                font=self.f_small,
                bg=bgc,
                fg="#ffffff",
                relief="flat",
                width=14,
                pady=2,
                command=cmd,
            ).pack(pady=(0, 3))

        self._refresh_map_listbox()

    def _build_tab_stash(self):
        c1 = self._mk_card(self.tab_stash, "Phân Loại Nguyên Liệu & Vũ Khí")
        self._mk_chk(c1, "Tự động cất đồ khi đầy Túi đồ (21/21 ô) hoặc đủ ngưỡng rương nhận", self.v_stash).pack(
            fill="x"
        )
        tk.Label(c1, text="DLC Material Stash", font=self.f_bold, bg="#181c24", fg="#7ee787").pack(anchor="w")
        route = ttk.Combobox(c1, textvariable=self.v_routing, state="readonly",
                             values=list(ROUTING_MODES.values()), font=self.f_body)
        route.pack(fill="x", pady=(2, 4))

        r_tabs = tk.Frame(c1, bg="#181c24")
        r_tabs.pack(fill="x", pady=3)
        tk.Label(r_tabs, text="Các Tab Kho chứa Vũ khí / Trang bị:", font=self.f_body, fg="#c9d1d9", bg="#181c24").pack(
            side="left"
        )
        e_et = tk.Entry(r_tabs, textvariable=self.v_eq_tabs, width=10, font=self.f_body, bg="#0d1117", fg="#ffffff")
        e_et.pack(side="left", padx=(6, 0))
        e_et.bind("<FocusOut>", lambda _e: self._sync_cfg_from_vars())

        r_trig = tk.Frame(c1, bg="#181c24")
        r_trig.pack(fill="x", pady=3)
        tk.Label(
            r_trig,
            text="Khi đang ẩn UI game, tự mở UI kiểm tra & cất túi sau mỗi:",
            font=self.f_body,
            fg="#c9d1d9",
            bg="#181c24",
        ).pack(side="left")
        e_ct = tk.Entry(r_trig, textvariable=self.v_chest_trig, width=5, font=self.f_body, bg="#0d1117", fg="#ffffff")
        e_ct.pack(side="left", padx=(6, 4))
        e_ct.bind("<FocusOut>", lambda _e: self._sync_cfg_from_vars())
        tk.Label(r_trig, text="rương đã nhặt", font=self.f_body, fg="#c9d1d9", bg="#181c24").pack(side="left")

        c2 = self._mk_card(self.tab_stash, "Kho Mẫu Nguyên Liệu Đã Thu Thập & Công Cụ Hỗ Trợ")
        self.lbl_mat_db = tk.Label(
            c2,
            text=f"Đã nạp {self.engine.mat_classifier.count()} mẫu nguyên liệu.",
            font=self.f_body,
            fg="#7ee787",
            bg="#181c24",
            anchor="w",
        )
        self.lbl_mat_db.pack(fill="x", pady=(0, 6))

        btn_row = tk.Frame(c2, bg="#181c24")
        btn_row.pack(fill="x")
        tk.Button(
            btn_row,
            text="🧹 Dọn Vũ khí đang lẫn trong Stash 1 sang Stash 2/3",
            font=self.f_bold,
            bg="#9e6a03",
            fg="#ffffff",
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
            command=self.on_click_clean_stash1,
        ).pack(side="left", padx=(0, 8))

        tk.Button(
            btn_row,
            text="📸 Học thêm mẫu NL từ Stash đang mở",
            font=self.f_small,
            bg="#30363d",
            fg="#e6edf3",
            relief="flat",
            padx=8,
            pady=4,
            cursor="hand2",
            command=self.on_click_learn_mat,
        ).pack(side="left")

    def _build_tab_ui_log(self):
        c1 = self._mk_card(self.tab_ui_log, "Tự Động Scale Đa Màn Hình, Phím Tắt & Ẩn Cửa Sổ Auto")

        r1 = tk.Frame(c1, bg="#181c24")
        r1.pack(fill="x", pady=2)
        tk.Label(r1, text="Tỷ lệ khung Auto (Scale):", font=self.f_body, fg="#c9d1d9", bg="#181c24").pack(side="left")
        scale_opts = ["auto", "80%", "90%", "100%", "115%", "125%", "150%", "175%", "200%"]
        cb_sc = ttk.Combobox(
            r1, textvariable=self.v_scale_mode, values=scale_opts, state="readonly", width=10, font=self.f_body
        )
        cb_sc.pack(side="left", padx=(6, 16))
        cb_sc.bind("<<ComboboxSelected>>", self._on_scale_mode_changed)

        tk.Label(r1, text="Phím tắt Bật/Dừng:", font=self.f_body, fg="#c9d1d9", bg="#181c24").pack(side="left")
        cb_hk = ttk.Combobox(
            r1,
            textvariable=self.v_hotkey,
            values=list(HOTKEY_VK_MAP.keys()),
            state="readonly",
            width=6,
            font=self.f_body,
        )
        cb_hk.pack(side="left", padx=(6, 0))
        cb_hk.bind("<<ComboboxSelected>>", self._on_hotkey_changed)

        r2 = tk.Frame(c1, bg="#181c24")
        r2.pack(fill="x", pady=(4, 2))
        self._mk_chk(r2, "Tự động Minimize cửa sổ Auto xuống Taskbar khi bấm Chạy", self.v_min_on_start).pack(
            fill="x"
        )
        chk_top = self._mk_chk(r2, "Giữ khung Auto luôn nổi trên cùng (Always on top)", self.v_topmost)
        chk_top.configure(command=self._on_topmost_changed)
        chk_top.pack(fill="x")

        update_button = ttk.Button(r1,text="Kiểm tra cập nhật")
        update_button.pack(side="right")
        self.updates = Updates(self,update_button)
        self.lbl_dpi_info = tk.Label(
            c1,
            text="Màn hình hiện tại: Đang nhận diện DPI...",
            font=self.f_small,
            fg="#8b949e",
            bg="#181c24",
            anchor="w",
        )
        self.lbl_dpi_info.pack(fill="x", pady=(2, 0))

        c2 = self._mk_card(self.tab_ui_log, "Nhật Ký Hoạt Động (Log trực tiếp)")
        log_wrap = tk.Frame(c2, bg="#181c24")
        log_wrap.pack(fill="both", expand=True)
        self.txt_log = tk.Text(
            log_wrap,
            height=9,
            font=self.f_mono,
            bg="#0d1117",
            fg="#c9d1d9",
            relief="flat",
            state="disabled",
            wrap="word",
        )
        self.txt_log.pack(side="left", fill="both", expand=True)
        lsb = tk.Scrollbar(log_wrap, orient="vertical", command=self.txt_log.yview)
        lsb.pack(side="left", fill="y")
        self.txt_log.configure(yscrollcommand=lsb.set)

    # ------------------------------------------------------------------
    # Map Listbox Actions
    # ------------------------------------------------------------------
    def _refresh_map_listbox(self):
        self.map_listbox.delete(0, "end")
        seq = self.cfg.get("map_sequence") or []
        for idx, item in enumerate(seq, 1):
            d_vn = DIFFICULTY_VN.get(item.get("difficulty", "normal"), item.get("difficulty", "normal"))
            lv = item.get("level", "1-1")
            missing = self.engine.tpl("level_"+lv.replace("-","_")) is None
            suffix = "   • cần học mẫu" if missing else ""
            self.map_listbox.insert("end", f"  #{idx:02d}  |  {d_vn:<12s}  |  Màn {lv}{suffix}")

    def _map_add_single(self):
        d_key = DIFFICULTY_KEY_FROM_VN.get(self.v_pick_diff.get(), "normal")
        lv = self.v_pick_from.get().strip() or "1-1"
        self.cfg.setdefault("map_sequence", []).append({"difficulty": d_key, "level": lv})
        save_config(self.cfg)
        self._refresh_map_listbox()

    def _map_add_range(self):
        d_key = DIFFICULTY_KEY_FROM_VN.get(self.v_pick_diff.get(), "normal")
        all_stages = [f"{ch}-{st}" for ch in range(1, 4) for st in range(1, 11)]
        s_from = self.v_pick_from.get().strip()
        s_to = self.v_pick_to.get().strip()
        if s_from not in all_stages or s_to not in all_stages:
            return
        i1, i2 = all_stages.index(s_from), all_stages.index(s_to)
        step = 1 if i2 >= i1 else -1
        seq = self.cfg.setdefault("map_sequence", [])
        for idx in range(i1, i2 + step, step):
            seq.append({"difficulty": d_key, "level": all_stages[idx]})
        save_config(self.cfg)
        self._refresh_map_listbox()

    def _map_load_preset(self):
        self.cfg["map_sequence"] = [dict(x) for x in RECOMMENDED_MAP_PRESET]
        save_config(self.cfg)
        self._refresh_map_listbox()

    def _map_move_up(self):
        sel = self.map_listbox.curselection()
        if not sel or sel[0] <= 0:
            return
        i = sel[0]
        seq = self.cfg.get("map_sequence", [])
        seq[i - 1], seq[i] = seq[i], seq[i - 1]
        save_config(self.cfg)
        self._refresh_map_listbox()
        self.map_listbox.selection_set(i - 1)

    def _map_move_down(self):
        sel = self.map_listbox.curselection()
        seq = self.cfg.get("map_sequence", [])
        if not sel or sel[0] >= len(seq) - 1:
            return
        i = sel[0]
        seq[i + 1], seq[i] = seq[i], seq[i + 1]
        save_config(self.cfg)
        self._refresh_map_listbox()
        self.map_listbox.selection_set(i + 1)

    def _map_remove_sel(self):
        sel = self.map_listbox.curselection()
        if not sel:
            return
        i = sel[0]
        seq = self.cfg.get("map_sequence", [])
        if 0 <= i < len(seq):
            seq.pop(i)
            save_config(self.cfg)
            self._refresh_map_listbox()

    def _map_clear_all(self):
        self.cfg["map_sequence"] = []
        save_config(self.cfg)
        self._refresh_map_listbox()

    def _map_go_selected_now(self):
        sel = self.map_listbox.curselection()
        idx = sel[0] if sel else 0
        self._sync_cfg_from_vars()
        self.engine.trigger_switch_map_now(idx)

    # ------------------------------------------------------------------
    # Dynamic Multi-Monitor DPI & Resolution Auto-Scaling + Minimize
    # ------------------------------------------------------------------
    def _apply_ttk_theme(self, sc: float):
        tab_pad_x = max(6, int(round(10 * sc)))
        tab_pad_y = max(3, int(round(5 * sc)))
        self.style.configure("TNotebook", background="#14171c", borderwidth=0)
        self.style.configure(
            "TNotebook.Tab",
            background="#21262d",
            foreground="#c9d1d9",
            padding=(tab_pad_x, tab_pad_y),
            font=self.f_bold,
        )
        self.style.map(
            "TNotebook.Tab",
            background=[("selected", "#1f6feb")],
            foreground=[("selected", "#ffffff")],
        )
        self.style.configure(
            "TCombobox",
            fieldbackground="#0d1117",
            background="#30363d",
            foreground="#ffffff",
            arrowsize=max(10, int(round(13 * sc))),
        )
        self.style.map("TCombobox", fieldbackground=[("readonly", "#0d1117")], foreground=[("readonly", "#ffffff")])

    def _query_window_monitor_metrics(self):
        hwnd = self.root.winfo_id()
        dpi = 96
        work_w, work_h = 1920, 1040
        work_l, work_t = 0, 0
        mon_handle = None
        try:
            rx = self.root.winfo_rootx() + max(20, self.root.winfo_width() // 2)
            ry = self.root.winfo_rooty() + 16
            mon_handle = win32api.MonitorFromPoint((int(rx), int(ry)), win32con.MONITOR_DEFAULTTONEAREST)
            minfo = win32api.GetMonitorInfo(mon_handle)
            wl, wt, wr, wb = minfo.get("Work") or minfo["Monitor"]
            work_l, work_t = wl, wt
            work_w, work_h = max(640, wr - wl), max(480, wb - wt)
            if SHCORE is not None:
                dx = ctypes.c_uint(96)
                dy = ctypes.c_uint(96)
                if SHCORE.GetDpiForMonitor(ctypes.c_void_p(int(mon_handle)), 0, ctypes.byref(dx), ctypes.byref(dy)) == 0:
                    dpi = int(dx.value)
            elif USER32 is not None:
                d = ctypes.windll.user32.GetDpiForWindow(hwnd)
                if d > 0:
                    dpi = int(d)
        except Exception:
            pass
        return mon_handle, dpi, (work_l, work_t, work_w, work_h)

    def _compute_target_scale(self, dpi: int, work_w: int, work_h: int) -> float:
        mode = str(self.v_scale_mode.get() or "auto").strip().lower()
        if mode != "auto" and mode.endswith("%"):
            try:
                return max(0.70, min(2.25, float(mode[:-1]) / 100.0))
            except Exception:
                pass

        dpi_scale = float(dpi) / 96.0
        # Also adapt cleanly to smaller secondary monitors (e.g. 1440x900 or 1366x768 at 96 DPI!)
        fit_h = (work_h - 48.0) / float(self.BASE_FULL_H)
        fit_w = (work_w - 48.0) / float(self.BASE_FULL_W)
        res_factor = min(1.0, fit_h, fit_w) if min(fit_h, fit_w) < 1.0 else min(1.25, max(1.0, work_h / 1200.0))
        if dpi_scale > 1.05:
            eff = dpi_scale * min(1.0, fit_h / dpi_scale if fit_h < dpi_scale else 1.0)
        else:
            eff = dpi_scale * res_factor
        return round(max(0.75, min(2.25, eff)), 2)

    def _check_and_apply_monitor_scale(self, force: bool = False):
        if win32gui.IsIconic(self.root.winfo_id()):
            return
        mon_handle, dpi, (wl, wt, ww, wh) = self._query_window_monitor_metrics()
        target_sc = self._compute_target_scale(dpi, ww, wh)
        mon_changed = mon_handle != self.current_monitor_handle

        if not force and abs(target_sc - self.applied_scale) < 0.03 and not mon_changed:
            return

        self.current_monitor_handle = mon_handle
        self.applied_scale = target_sc

        # Scale all named fonts smoothly (negative pixel size in Tk scales crisply independent of initial Tk DPI!)
        def px(pt_base: float) -> int:
            return -max(9, int(round(pt_base * 1.333 * target_sc)))

        self.f_title.configure(size=px(10.5))
        self.f_status.configure(size=px(10.5))
        self.f_section.configure(size=px(9.0))
        self.f_body.configure(size=px(8.8))
        self.f_bold.configure(size=px(8.8))
        self.f_small.configure(size=px(8.0))
        self.f_mono.configure(size=px(8.0))
        self._apply_ttk_theme(target_sc)

        self.lbl_dpi_info.configure(
            text=f"Màn hình hiện tại: {ww}x{wh} | DPI: {dpi} ({int(round(dpi/96*100))}%) | Scale khung Auto: {int(round(target_sc*100))}%"
        )
        self._apply_window_geometry(wl, wt, ww, wh)

    def _apply_window_geometry(self, wl: int, wt: int, ww: int, wh: int):
        sc = self.applied_scale
        if self.is_mini_mode:
            target_w = min(ww - 20, max(250, int(round(self.BASE_MINI_W * sc))))
            target_h = min(wh - 20, max(88, int(round(self.BASE_MINI_H * sc))))
            self.root.minsize(240, 84)
        else:
            target_w = min(ww - 24, max(500, int(round(self.BASE_FULL_W * sc))))
            target_h = min(wh - 32, max(440, int(round(self.BASE_FULL_H * sc))))
            self.root.minsize(min(target_w, 480), min(target_h, 420))

        cur_x = self.root.winfo_x()
        cur_y = self.root.winfo_y()
        # Clamp inside current monitor work area so window never clips off-screen on secondary display
        nx = max(wl, min(cur_x, wl + ww - target_w))
        ny = max(wt, min(cur_y, wt + wh - target_h))
        self.root.geometry(f"{target_w}x{target_h}+{nx}+{ny}")

    def _on_scale_mode_changed(self, _event=None):
        self.cfg["ui_scale_mode"] = self.v_scale_mode.get()
        save_config(self.cfg)
        self._check_and_apply_monitor_scale(force=True)

    def _on_topmost_changed(self):
        top = bool(self.v_topmost.get())
        self.root.attributes("-topmost", top)
        self._sync_cfg_from_vars()

    def minimize_to_taskbar(self):
        """Minimize window cleanly down to Windows Taskbar."""
        self.root.iconify()

    def toggle_mini_mode(self):
        self.is_mini_mode = not self.is_mini_mode
        if self.is_mini_mode:
            self.body_frame.pack_forget()
            self.lbl_quick_stats.pack_forget()
            self.btn_mini_mode.configure(text="Mở rộng ▼")
        else:
            self.lbl_quick_stats.pack(side="right")
            self.body_frame.pack(expand=True, fill="both", padx=6, pady=(0, 6))
            self.btn_mini_mode.configure(text="Thu gọn ▲")
        _, _, (wl, wt, ww, wh) = self._query_window_monitor_metrics()
        self._apply_window_geometry(wl, wt, ww, wh)

    # ------------------------------------------------------------------
    # Button Commands & Hotkey Thread
    # ------------------------------------------------------------------
    def toggle_auto(self):
        self._sync_cfg_from_vars()
        if self.engine.is_running() or self.engine.is_manual_active():
            self.engine.stop()
        else:
            self.engine.start()
            if self.cfg.get("auto_minimize_on_start", False):
                self.root.after(250, self.minimize_to_taskbar)
        self._refresh_status_labels()

    def on_click_craft_now(self):
        self._sync_cfg_from_vars()
        self.engine.trigger_craft_now()
        self._refresh_status_labels()

    def on_click_stash_now(self):
        self._sync_cfg_from_vars()
        self.engine.trigger_stash_now()
        self._refresh_status_labels()

    def on_click_clean_stash1(self):
        self._sync_cfg_from_vars()
        self.engine.trigger_clean_stash1_weapons()

    def on_click_learn_mat(self):
        self.engine.trigger_learn_materials_from_dlc_stash()
        self.root.after(1200, lambda: self.lbl_mat_db.configure(
            text=f"Đã nạp {self.engine.mat_classifier.count()} mẫu nguyên liệu."
        ))

    def _enqueue_log(self, line: str):
        with self._log_lock:
            self._pending_logs.append(line)

    def _flush_logs(self):
        with self._log_lock:
            if not self._pending_logs:
                return
            batch = list(self._pending_logs)
            self._pending_logs.clear()

        self.txt_log.configure(state="normal")
        for ln in batch:
            self.txt_log.insert("end", ln + "\n")
        # Keep buffer trim
        line_count = int(self.txt_log.index("end-1c").split(".")[0])
        if line_count > 250:
            self.txt_log.delete("1.0", f"{line_count - 200}.0")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def _refresh_status_labels(self):
        e = self.engine
        hk = self.active_hk_name
        if e.is_running():
            self.lbl_status.configure(text="AUTO ĐANG CHẠY", fg="#2ecc71")
            self.btn_toggle.configure(text=f"⏹ Dừng Auto ({hk})", bg="#da3633", activebackground="#b62324")
            if e.is_busy_action and e.busy_label:
                self.lbl_timer.configure(text=e.busy_label, fg="#f59e0b")
            elif self.cfg.get("auto_craft_periodic", True):
                self.lbl_timer.configure(text=f"Tổng hợp: {e.get_countdown_seconds()}s", fg="#c9d1d9")
            else:
                self.lbl_timer.configure(text="Ghép định kỳ: Tắt", fg="#8b949e")
        elif e.is_manual_active() or e.is_busy_action:
            self.lbl_status.configure(text="ĐANG THỰC HIỆN", fg="#f59e0b")
            self.btn_toggle.configure(text=f"⏹ Dừng ({hk})", bg="#da3633", activebackground="#b62324")
            self.lbl_timer.configure(text=e.busy_label or "Đang xử lý...", fg="#f59e0b")
        else:
            self.lbl_status.configure(text="AUTO ĐANG DỪNG", fg="#ff5c5c")
            self.btn_toggle.configure(text=f"▶ Chạy Auto ({hk})", bg="#238636", activebackground="#2ea043")
            self.lbl_timer.configure(text=f"Tổng hợp: {e.get_craft_interval()}s", fg="#8b949e")

        map_txt = e.current_map_label if self.cfg.get("map_farming_enabled", False) else "Giữ nguyên"
        self.lbl_quick_stats.configure(
            text=f"Map: {map_txt} | Rương: {e.boxes_blue_count}X/{e.boxes_brown_count}T"
        )
        self.lbl_full_stats.configure(
            text=(
                f"Rương Xanh: {e.boxes_blue_count}  |  Rương Thường: {e.boxes_brown_count}  |  "
                f"Lần cất kho: {e.stash_runs_count}  |  Ghép Trang bị: {e.craft_merges_equip}  |  "
                f"Ghép Nguyên liệu: {e.craft_merges_mat}"
            )
        )

    def _ui_tick(self):
        if self.is_closing:
            return
        self.farm_view.update()
        self._flush_logs()
        self._refresh_status_labels()
        self._check_and_apply_monitor_scale(force=False)
        self.root.after(240, self._ui_tick)

    def _on_hotkey_changed(self, _event=None):
        new_hk = str(self.v_hotkey.get() or "F4").upper()
        if new_hk not in HOTKEY_VK_MAP:
            return
        self.active_hk_name = new_hk
        self.cfg["hotkey"] = new_hk
        save_config(self.cfg)
        self._restart_hotkey_thread()
        self._refresh_status_labels()
        self.engine.log(f"Đã đổi phím tắt Bật/Dừng sang {new_hk}.")

    def _stop_hotkey_thread(self):
        if USER32 is not None and self.hk_thread_id:
            try:
                USER32.PostThreadMessageW(self.hk_thread_id, WM_QUIT, 0, 0)
            except Exception:
                pass
            self.hk_thread_id = None

    def _restart_hotkey_thread(self):
        self._stop_hotkey_thread()
        self.root.after(80, self._start_hotkey_thread)

    def _start_hotkey_thread(self):
        if USER32 is None:
            return
        hk_name = self.active_hk_name
        vk_code = HOTKEY_VK_MAP.get(hk_name, 0x73)

        def hk_loop():
            tid = KERNEL32.GetCurrentThreadId()
            self.hk_thread_id = tid
            ok = USER32.RegisterHotKey(None, HOTKEY_ID_TOGGLE, MOD_NOREPEAT, vk_code)
            if not ok:
                ok = USER32.RegisterHotKey(None, HOTKEY_ID_TOGGLE, 0, vk_code)
            last_toggle = 0.0

            if ok:
                self.hk_registered = True
                msg = MSG()
                try:
                    while not self.is_closing and self.hk_thread_id == tid and USER32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                        if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID_TOGGLE:
                            now = time.time()
                            if now - last_toggle >= 0.30:
                                last_toggle = now
                                self.root.after(0, self.toggle_auto)
                finally:
                    if self.hk_registered:
                        USER32.UnregisterHotKey(None, HOTKEY_ID_TOGGLE)
                        self.hk_registered = False
            else:
                self.engine.log(
                    f"Lưu ý: Phím {hk_name} đang được giữ bởi bản cũ (TBH_Auto v1.0) -> dùng chế độ quét phím trực tiếp (khuyên tắt bản cũ hoặc đổi phím F5/F6 khi test để tránh bấm 1 lần chạy cả 2 bản!)."
                )
                was_down = False
                while not self.is_closing and self.hk_thread_id == tid:
                    down = bool(win32api.GetAsyncKeyState(vk_code) & 0x8000)
                    if down and not was_down:
                        now = time.time()
                        if now - last_toggle >= 0.30:
                            last_toggle = now
                            self.root.after(0, self.toggle_auto)
                    was_down = down
                    time.sleep(0.04)

        threading.Thread(target=hk_loop, daemon=True).start()

    def on_close(self):
        self.is_closing = True
        self._sync_cfg_from_vars()
        self.engine.stop()
        self._stop_hotkey_thread()
        self.root.destroy()
