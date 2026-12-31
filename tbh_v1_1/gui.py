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
    APP_VERSION,
    HOTKEY_ID_TOGGLE, HOTKEY_VK_MAP, KERNEL32, MOD_NOREPEAT, MSG,
    SHCORE, USER32, WM_HOTKEY, WM_QUIT,
)
from . import UPDATED_ON
from .companion import Companion
from .tray import Tray, ICON
from .engine import AutoEngineV11
from .updates import Updates

BG = "#0c121e"
CARD = "#172131"
SOFT = "#28374e"
MINT = "#55e1bf"
TEXT = "#eff5ff"
MUTED = "#afbed2"


def draw_symbol(c, index, color):
    """Small chest, storage and cube pictograms."""
    def stroke(*coords):
        c.create_line(*coords, fill=color, width=2, joinstyle="round")
    if index < 2:
        stroke(4,16,4,11,8,7,26,7,30,11,30,27,4,27,4,16,30,16)
        stroke(10,7,10,27)
        stroke(24,7,24,27)
        c.create_rectangle(14,14,20,20,fill=color,outline="")
    elif index == 2:
        for y in (6,19):
            c.create_rectangle(4,y,30,y+10,outline=color,width=2)
            stroke(13,y+4,21,y+4)
    else:
        stroke(5,10,17,3,29,10,29,24,17,31,5,24,5,10,17,17,29,10)
        stroke(17,17,17,31)


class TBHAutoAppV11:
    BASE_FULL_W = 674
    BASE_FULL_H = 500
    BASE_MINI_W = 482

    def __init__(self, root: tk.Tk):
        self.root = root
        self.cfg = load_config()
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

        self.tray = None
        self.root.iconbitmap(str(ICON))
        self.logo = tk.PhotoImage(data=ICON.read_bytes()[22:], format="png")
        self.root.bind("<Unmap>", self._on_unmap, add="+")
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

    def _init_vars(self):
        c = self.cfg
        self.v_blue = tk.BooleanVar(value=bool(c.get("auto_claim_blue", True)))
        self.v_brown = tk.BooleanVar(value=bool(c.get("auto_claim_brown", True)))

        self.v_stash = tk.BooleanVar(value=bool(c.get("auto_stash_enabled", True)))
        self.v_eq_tabs = tk.StringVar(value=str(c.get("equip_stash_tabs", "2,3,4,5")))
        self.v_chest_trig = tk.StringVar(value=str(c.get("hidden_ui_stash_chest_threshold", 14)))

        self.v_craft_per = tk.BooleanVar(value=bool(c.get("auto_craft_periodic", True)))
        self.v_craft_sec = tk.StringVar(value=str(c.get("craft_interval_sec", 300)))
        self.v_craft_eq = tk.BooleanVar(value=bool(c.get("auto_craft_equip", True)))
        self.v_max_eq = tk.StringVar(value=str(c.get("max_equip_merges", 10)))
        self.v_craft_mat = tk.BooleanVar(value=bool(c.get("auto_craft_materials", False)))
        self.v_max_mat = tk.StringVar(value=str(c.get("max_material_merges", 10)))
        self.v_hide_game_ui = tk.BooleanVar(value=bool(c.get("auto_hide_game_ui", True)))

        self.v_hotkey = tk.StringVar(value=str(c.get("hotkey", "F4")).upper())
        self.v_scale_mode = tk.StringVar(value=str(c.get("ui_scale_mode", "auto")))
        self.v_min_on_start = tk.BooleanVar(value=bool(c.get("auto_minimize_on_start", False)))
        self.v_topmost = tk.BooleanVar(value=bool(c.get("always_on_top", False)))

        for var in (
            self.v_blue,
            self.v_brown,
            self.v_stash,
            self.v_craft_per,
            self.v_craft_eq,
            self.v_craft_mat,
            self.v_hide_game_ui,
            self.v_min_on_start,
        ):
            var.trace_add("write", lambda *_: self._sync_cfg_from_vars())

    def _sync_cfg_from_vars(self):
        c = self.cfg
        c["auto_claim_blue"] = bool(self.v_blue.get())
        c["auto_claim_brown"] = bool(self.v_brown.get())
        c["auto_stash_enabled"] = bool(self.v_stash.get())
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

        c["auto_minimize_on_start"] = bool(self.v_min_on_start.get())
        c["always_on_top"] = bool(self.v_topmost.get())
        save_config(c)

    def _build_ui(self):
        self.style = ttk.Style()
        self.style.theme_use("clam")
        self._apply_ttk_theme(1)
        self.root.configure(bg=BG)
        self.settings_open = False

        def rounded(widget, radius=10):
            # Clip the native child, so hover, pressed and disabled states match.
            def clip(event):
                w, h = event.width, event.height
                if min(w, h) < 3:
                    return
                d = min(w, h, round(2 * radius * self.applied_scale))
                region = win32gui.CreateRoundRectRgn(0, 0, w+1, h+1, d, d)
                try:
                    win32gui.SetWindowRgn(widget.winfo_id(), region, True)
                except win32gui.error:
                    win32gui.DeleteObject(region)
            widget.bind("<Configure>", clip, add="+")

        def line(parent, pad=0):
            row = tk.Frame(parent, bg=parent["bg"])
            row.pack(fill="x", pady=pad)
            return row

        def title(parent, text, color=TEXT, font=None):
            return tk.Label(parent, text=text, bg=parent["bg"], fg=color,
                            font=font or self.f_body, bd=0, padx=0, pady=0, anchor="w")

        def action(parent, text, command, side="right", gap=0):
            b = tk.Button(parent, text=text, command=command, bg=SOFT, fg=TEXT,
                          font=self.f_bold, activebackground="#354561", activeforeground="white",
                          cursor="hand2", relief="flat", bd=0, padx=10, pady=4, highlightthickness=0)
            rounded(b, 7)
            b.pack(side=side, padx=(gap,0))
            return b

        def switch(parent, text, var):
            row = line(parent, 2)
            caption = title(row, text)
            caption.pack(side="left")
            ctl = tk.Canvas(row, width=38, height=21, bg=CARD, bd=0, highlightthickness=0,
                            cursor="hand2", takefocus=True)
            ctl.pack(side="right")
            def paint(*_):
                ctl.delete("all")
                on = var.get()
                color = MINT if on else "#46526a"
                ctl.create_line(10,10,28,10,width=19,capstyle="round",fill=color)
                x = 28 if on else 10
                ctl.create_oval(x-7,3,x+7,17,fill=BG if on else TEXT,outline="")
                if ctl.focus_get() is ctl:
                    ctl.create_rectangle(0,0,37,20,outline="white")
            def flip(event):
                var.set(not var.get())
            caption.configure(cursor="hand2")
            caption.bind("<Button-1>",flip)
            ctl.bind("<Button-1>",flip)
            ctl.bind("<space>",flip)
            ctl.bind("<FocusIn>",paint)
            ctl.bind("<FocusOut>",paint)
            var.trace_add("write",paint)
            paint()

        def entry(parent, label, var, width):
            row = line(parent, 2)
            title(row,label,MUTED).pack(side="left")
            box = tk.Entry(row, textvariable=var, width=width, bg=BG, fg=TEXT, bd=0,
                           insertbackground=MINT, justify="center", font=self.f_bold,
                           highlightthickness=1, highlightbackground=SOFT, highlightcolor=MINT)
            rounded(box, 5)
            box.pack(side="right",ipady=2)
            box.bind("<FocusOut>",lambda e:self._sync_cfg_from_vars())
            box.bind("<Return>",lambda e:self.root.focus_set())

        def select(parent, label, var, options, callback=None):
            row = line(parent, 3)
            title(row,label,MUTED).pack(side="left")
            box = ttk.Combobox(row,textvariable=var,values=options,width=17,
                               state="readonly",font=self.f_body)
            box.pack(side="right")
            if callback:
                box.bind("<<ComboboxSelected>>",callback)

        def section(parent, label, tint):
            row = line(parent,(0,4))
            tk.Frame(row,width=4,bg=tint).pack(side="left",fill="y",padx=(0,10))
            title(row,label,TEXT,self.f_section).pack(side="left")
            return row

        def rule(parent):
            tk.Frame(parent,height=1,bg=SOFT).pack(fill="x",pady=8)

        self.head = tk.Frame(self.root,bg=BG,padx=12,pady=5)
        self.head.pack(fill="x")
        tk.Label(self.head,image=self.logo,bg=BG,bd=0).pack(side="left",padx=(0,10))
        title(self.head,"TBH Auto",TEXT,self.f_title).pack(side="left")
        action(self.head,"Ẩn vào khay",self.hide_to_tray,gap=7)
        self.btn_mini_mode = action(self.head,"Thu gọn",self.toggle_mini_mode,gap=7)
        self.settings_btn = action(self.head,"Cài đặt",self.toggle_settings)
        self.footer = tk.Frame(self.root,bg=BG,padx=12,pady=4)
        self.footer.pack(side="bottom",fill="x")
        title(self.footer,f"{APP_VERSION}   |   Cập nhật {UPDATED_ON}",MUTED,self.f_small).pack(side="right")
        self.last_note = title(self.footer,"Sẵn sàng",MUTED,self.f_small)
        self.last_note.pack(side="left",fill="x",expand=True,padx=(0,14))
        self.banner = tk.Frame(self.root,bg="#143339",padx=10,pady=6)
        rounded(self.banner)
        self.banner.pack(fill="x",padx=12)
        self.btn_toggle = action(self.banner,"",self.toggle_auto,gap=10)
        self.btn_toggle.configure(padx=12,pady=5,font=self.f_status)
        self.stash_now = action(self.banner,"Cất kho",self.on_click_stash_now,gap=7)
        self.craft_now = action(self.banner,"Ghép ngay",self.on_click_craft_now)
        self.lbl_status = title(self.banner,"",MINT,self.f_status)
        self.lbl_status.pack(anchor="w")
        self.lbl_timer = title(self.banner,"","#b3cbd0",self.f_small)
        self.lbl_timer.pack(anchor="w",pady=(3,0))

        self.body_frame = tk.Frame(self.root,bg=BG)
        self.companion = Companion(self,action,rounded)
        self.body_frame.pack(fill="both",expand=True,padx=12,pady=(8,0))
        stats = line(self.body_frame)
        self.metrics = []
        for i,(name,tint) in enumerate([("Rương xanh","#64caff"),("Rương thường","#ffc26c"),
                                        ("Lần cất kho","#b49aff"),("Lần tổng hợp",MINT)]):
            stats.columnconfigure(i,weight=1,uniform="stats")
            tile = tk.Frame(stats,bg=CARD,padx=10,pady=6)
            rounded(tile)
            tile.grid(row=0,column=i,sticky="nsew",padx=(0 if not i else 4,0 if i==3 else 4))
            icon = tk.Canvas(tile,width=34,height=34,bg=CARD,highlightthickness=0)
            icon.pack(side="right")
            draw_symbol(icon,i,tint)
            title(tile,name,MUTED,self.f_small).pack(anchor="w")
            number = title(tile,"0",tint,self.f_title)
            number.pack(anchor="w")
            self.metrics.append(number)

        panels = tk.Frame(self.body_frame,bg=BG)
        panels.pack(fill="both",expand=True,pady=(8,0))
        panels.columnconfigure((0,1),weight=1,uniform="half")
        panels.rowconfigure(0,weight=1)
        left = tk.Frame(panels,bg=CARD,padx=12,pady=10)
        right = tk.Frame(panels,bg=CARD,padx=12,pady=10)
        rounded(left)
        rounded(right)
        left.grid(row=0,column=0,sticky="nsew",padx=(0,4))
        right.grid(row=0,column=1,sticky="nsew",padx=(4,0))
        section(left,"Mở rương","#64caff")
        switch(left,"Tự mở rương xanh trước",self.v_blue)
        switch(left,"Mở rương gỗ và rương thường",self.v_brown)
        rule(left)
        section(left,"Tổng hợp",MINT)
        switch(left,"Tự động tổng hợp",self.v_craft_per)
        entry(left,"Chu kỳ (giây)",self.v_craft_sec,7)
        switch(left,"Ghép trang bị",self.v_craft_eq)
        switch(left,"Ghép nguyên liệu",self.v_craft_mat)
        self.merges = title(left,"",MUTED,self.f_small)
        self.merges.pack(anchor="w",pady=(9,0))

        section(right,"Kho vật phẩm","#b49aff")
        switch(right,"Tự cất khi đầy túi hoặc đủ rương",self.v_stash)
        info = line(right, 3)
        title(info,"Material Stash",MUTED).pack(side="left")
        self.dlc_status = title(info,"",MINT,self.f_small)
        self.dlc_status.pack(side="right")
        entry(right,"Tab kho trang bị",self.v_eq_tabs,13)
        entry(right,"Kiểm tra túi sau (rương)",self.v_chest_trig,7)
        switch(right,"Ẩn giao diện game sau khi xử lý",self.v_hide_game_ui)
        rule(right)
        section(right,"Mẫu nguyên liệu","#ffc26c")
        self.lbl_mat_db = title(right,f"Đã nạp {self.engine.mat_classifier.count()} mẫu nguyên liệu.",MUTED,self.f_small)
        self.lbl_mat_db.pack(anchor="w",pady=(0,9))
        buttons = line(right)
        action(buttons,"Học mẫu từ kho",self.on_click_learn_mat,"left")
        action(buttons,"Dọn vũ khí kho 1",self.on_click_clean_stash1,"left",7)

        self.settings = tk.Frame(self.root,bg=CARD,padx=24,pady=20)
        rounded(self.settings)
        section(self.settings,"Cài đặt ứng dụng",MINT)
        select(self.settings,"Phím chạy và dừng",self.v_hotkey,list(HOTKEY_VK_MAP),self._on_hotkey_changed)
        select(self.settings,"Tỷ lệ hiển thị",self.v_scale_mode,
               ["auto","80%","90%","100%","115%","125%","150%","175%","200%"],self._on_scale_mode_changed)
        switch(self.settings,"Ẩn vào khay hệ thống khi chạy",self.v_min_on_start)
        switch(self.settings,"Luôn hiện trên cùng",self.v_topmost)
        self.v_topmost.trace_add("write", lambda *_:self._on_topmost_changed())
        rule(self.settings)
        self.lbl_dpi_info = title(self.settings,"",MUTED,self.f_small)
        self.lbl_dpi_info.pack(anchor="w",pady=(0,14))
        self.updates = Updates(self,action(self.settings,"Kiểm tra cập nhật",None,"left"))
        self._refresh_status_labels()

    def toggle_settings(self):
        if self.is_mini_mode:
            self.settings_open = False
            self.toggle_mini_mode()
        self.settings_open = not self.settings_open
        self.settings_btn.configure(text="Quay lại" if self.settings_open else "Cài đặt")
        self._show_page()

    def _show_page(self):
        tabs=self.companion
        tabs.nav.pack_forget()
        for page in [*tabs.pages,self.settings]:
            page.pack_forget()
        if not self.is_mini_mode:
            if not self.settings_open:
                tabs.nav.pack(fill="x",padx=12,pady=(7,0))
            page = self.settings if self.settings_open else tabs.pages[tabs.current]
            page.pack(fill="both",expand=True,padx=12,pady=(8,0))

    def _apply_ttk_theme(self, sc):
        self.style.configure("Vertical.TScrollbar",background=SOFT,arrowcolor=TEXT,
                             troughcolor=BG,bordercolor=BG,lightcolor=SOFT,darkcolor=SOFT)
        self.style.configure("Treeview",bordercolor=CARD,lightcolor=CARD,darkcolor=CARD,background=CARD,fieldbackground=CARD,foreground=TEXT,
                             font=self.f_small,rowheight=max(30,round(25*sc)),borderwidth=0)
        self.style.configure("Treeview.Heading",bordercolor=CARD,lightcolor=SOFT,darkcolor=SOFT,background=SOFT,foreground=TEXT,font=self.f_bold)
        self.style.map("Treeview.Heading",background=[("active","#3a5065")])
        self.style.map("Treeview",background=[("selected","#28505c")],foreground=[("selected","white")])
        self.style.configure("TCombobox",background=SOFT,arrowcolor=TEXT,
                             bordercolor=SOFT,lightcolor=SOFT,darkcolor=SOFT,padding=4)
        self.style.map("TCombobox",fieldbackground=[("readonly",BG)],foreground=[("readonly",TEXT)],
                       selectbackground=[("readonly",BG)],selectforeground=[("readonly",TEXT)])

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

        self.f_title.configure(size=px(13.5))
        self.f_status.configure(size=px(10))
        self.f_section.configure(size=px(10.5))
        self.f_body.configure(size=px(9.5))
        self.f_bold.configure(size=px(9))
        self.f_small.configure(size=px(8.5))
        self._apply_ttk_theme(target_sc)

        self.lbl_dpi_info.configure(
            text=f"Màn hình hiện tại: {ww}x{wh} | DPI: {dpi} ({int(round(dpi/96*100))}%) | Scale khung Auto: {int(round(target_sc*100))}%"
        )
        self._apply_window_geometry(wl, wt, ww, wh)

    def _apply_window_geometry(self, wl: int, wt: int, ww: int, wh: int):
        sc = self.applied_scale
        # Fixed pixel padding and the logo do not scale like font metrics.
        # Measure the actual rows, including the footer, after changing DPI.
        self.root.update_idletasks()
        rows = (self.head, self.banner, self.footer)
        target_h = sum(row.winfo_reqheight() for row in rows)
        if self.is_mini_mode:
            target_w = max(432, round(self.BASE_MINI_W * sc), self.head.winfo_reqwidth()+10)
        else:
            target_w = max(600, round(self.BASE_FULL_W * sc), self.body_frame.winfo_reqwidth()+24)
            target_h += self.body_frame.winfo_reqheight()+15+self.companion.nav.winfo_reqheight()
        target_w = min(ww-24, target_w)
        target_h = min(wh-40, target_h)
        self.root.minsize(target_w, target_h)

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

    def _on_unmap(self, event):
        if event.widget is self.root and not self.is_closing:
            self.root.after_idle(self._check_minimized)

    def _check_minimized(self):
        if not self.is_closing and self.root.state() == "iconic":
            self.hide_to_tray()

    def hide_to_tray(self):
        if self.is_closing:
            return
        try:
            if self.tray is None:
                self.tray = Tray(self.root, self.on_close)
            self.tray.hide()
        except Exception as exc:
            self.root.deiconify()
            self._enqueue_log(f"Không thể ẩn vào khay hệ thống: {exc}")

    def toggle_mini_mode(self):
        self.is_mini_mode = not self.is_mini_mode
        self.settings_btn.configure(text="Cài đặt" if self.is_mini_mode or not self.settings_open else "Quay lại")
        self.btn_mini_mode.configure(text="Mở rộng" if self.is_mini_mode else "Thu gọn")
        self._show_page()
        self._refresh_status_labels()
        _, _, (wl, wt, ww, wh) = self._query_window_monitor_metrics()
        self._apply_window_geometry(wl, wt, ww, wh)

    def toggle_auto(self):
        self._sync_cfg_from_vars()
        if self.engine.is_running() or self.engine.is_manual_active():
            self.engine.stop()
        else:
            self.engine.start()
            if self.cfg.get("auto_minimize_on_start", False):
                self.root.after(250, self.hide_to_tray)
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
            self._pending_logs[:] = [line]

    def _flush_logs(self):
        with self._log_lock:
            if self._pending_logs:
                self.last_note.configure(text=self._pending_logs.pop().replace("\n"," "))

    def _refresh_status_labels(self):
        e = self.engine
        self.dlc_status.configure(text={None:"Tự nhận diện khi cất đồ", True:"Có DLC", False:"Không DLC"}[e.stash.has_dlc])
        active = e.is_running() or e.is_manual_active() or e.is_busy_action
        status = "Đang xử lý" if e.is_busy_action else ("Đang chạy" if active else "Đã dừng")
        self.lbl_status.configure(text="●  " + status,fg=MINT if active else TEXT)
        self.btn_toggle.configure(text=("■   Dừng" if active else "▶   Chạy Auto") + f"    {self.active_hk_name}",
                                  fg=BG,bg="#ff998c" if active else MINT,
                                  activebackground="#ffd3cb" if active else "#a1f6df",activeforeground=BG)
        if e.is_busy_action and e.busy_label:
            timer = e.busy_label
        elif self.cfg.get("auto_craft_periodic",True):
            timer = f"Tổng hợp sau {e.get_countdown_seconds()} giây" if active else f"Chu kỳ tổng hợp · {e.get_craft_interval()} giây"
        else:
            timer = "Đã tắt tổng hợp định kỳ"
        if self.is_mini_mode and not e.is_busy_action:
            if self.cfg.get("auto_craft_periodic", True):
                timer = f"Ghép sau {e.get_countdown_seconds()}s" if active else f"Chu kỳ {e.get_craft_interval()}s"
            else:
                timer = "Tắt ghép định kỳ"
        self.lbl_timer.configure(text=timer)
        for widget, value in zip(self.metrics,(e.boxes_blue_count,e.boxes_brown_count,e.stash_runs_count,
                                                e.craft_merges_equip+e.craft_merges_mat)):
            widget.configure(text=f"{value:,}")
        self.merges.configure(text=f"Đã ghép  {e.craft_merges_equip} trang bị   •   {e.craft_merges_mat} nguyên liệu")

    def _ui_tick(self):
        if self.is_closing:
            return
        if self.tray:
            self.tray.dispatch()
            if self.is_closing:
                return
        self._flush_logs()
        self._refresh_status_labels()
        self._check_and_apply_monitor_scale(force=False)
        self.root.after(150, self._ui_tick)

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
        if self.tray:
            self.tray.close()
        self.root.destroy()
