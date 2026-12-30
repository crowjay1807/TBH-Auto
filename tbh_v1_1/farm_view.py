import csv
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from .constants import DIFFICULTY_VN, TEMPLATE_SPECS
from .config_store import save_config


def num(value):
    return "—" if value is None else f"{value:,.0f}"


class FarmView:
    def __init__(self, app):
        self.app = app
        self.eng = app.engine
        self.meter = self.eng.meter
        self.cfg = app.cfg
        self.profile = self.cfg.get("farm_profile","Mặc định")
        self.key = None
        self.rank = 7
        self.sort_name = "EXP/phút"
        self.rows = []
        self.last = None
        self.summary = tk.Label(app.top_bar, bg="#101820", fg="#86efce",
                                font=app.f_bold, pady=4, justify="center")
        self.summary.pack(fill="x",pady=(5,0))
        page = tk.Frame(app.notebook,bg="#181c24",padx=10,pady=8)
        app.notebook.add(page,text=" Dữ liệu ")
        bar = tk.Frame(page,bg="#181c24")
        bar.pack(fill="x")
        def label(parent,text):
            return tk.Label(parent,text=text,bg="#181c24",fg="#ced9e5",font=app.f_body,anchor="w")
        self.enabled = tk.BooleanVar(value=self.cfg.get("measure_rounds",True))
        app._mk_chk(bar,"Đo 300s + CLEAR",self.enabled).pack(side="left")
        label(bar,"  Tài khoản / bộ rune  ").pack(side="left")
        self.name = tk.StringVar(value=self.profile)
        ttk.Entry(bar,textvariable=self.name,width=21).pack(side="left")
        ttk.Button(bar,text="Áp dụng",command=self.apply).pack(side="right")
        opts = tk.Frame(page,bg="#181c24")
        opts.pack(fill="x",pady=6)
        label(opts,"Map khi không chuyển tự động   ").pack(side="left")
        levels = [k[6:].replace("_","-") for k in TEMPLATE_SPECS if k.startswith("level_") and k[6].isdigit()]
        labels = [f"{d} {lv}" for d in DIFFICULTY_VN.values() for lv in levels]
        self.label = tk.StringVar(value=self.cfg.get("manual_map") or "Chưa chọn")
        ttk.Combobox(opts,textvariable=self.label,values=["Chưa chọn"]+labels,
                     width=20,state="readonly").pack(side="left")
        ttk.Button(opts,text="Xuất CSV",command=self.export).pack(side="right")
        self.note = label(page,"")
        self.note.pack(fill="x",pady=4)
        box = tk.Frame(page)
        box.pack(fill="both",expand=True)
        cols = ("Map","Vòng","Đủ EXP/vàng","Giây","EXP/vòng","Vàng/vòng","EXP/phút","Vàng/phút")
        self.columns = cols
        self.table = ttk.Treeview(box,columns=cols,show="headings",height=7)
        for i,(col,width) in enumerate(zip(cols,[122,42,86,48,80,80,80,80])):
            self.table.column(col,width=width,anchor="w" if not i else "e",minwidth=34)
            self.table.heading(col,text=col,command=lambda i=i:self.sort(i))
        scroll = ttk.Scrollbar(box,orient="vertical",command=self.table.yview)
        scroll.pack(side="right",fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill="both",expand=True)
        label(page,"Bấm tiêu đề để xếp hạng. Giây và phần thưởng mỗi vòng là trung bình. Vàng tính theo số dư ròng.").pack(fill="x",pady=3)
        self.update()

    def apply(self):
        if self.eng.is_running() or self.eng.is_manual_active():
            messagebox.showinfo("Dữ liệu","Dừng Auto trước khi thay hồ sơ hoặc map đo.")
            return
        self.profile = self.name.get().strip() or "Mặc định"
        self.name.set(self.profile)
        self.cfg.update(farm_profile=self.profile,measure_rounds=self.enabled.get(),
                        manual_map="" if self.label.get()=="Chưa chọn" else self.label.get())
        save_config(self.cfg)
        self.meter.reset()
        self.update()

    def sort(self,index):
        self.sort_name = self.columns[index]
        self.rank = (0,1,2,4,5,6,7,8)[index]
        self.render()

    def render(self):
        rank = self.rank
        self.table.delete(*self.table.get_children())
        for r in sorted(self.rows,key=lambda r:(r[rank] is None,r[rank] if rank in (0,4) else -(r[rank] or 0))):
            self.table.insert("","end",values=(r[0],r[1],f"{r[2]}/{r[3]}",f"{r[4]:.1f}",*map(num,r[5:])))

    def export(self):
        path = filedialog.asksaveasfilename(defaultextension=".csv",initialfile="TBH_rounds.csv",
                                            filetypes=[("CSV","*.csv")])
        if not path:
            return
        try:
            with open(path,"w",newline="",encoding="utf-8-sig") as f:
                out = csv.writer(f)
                out.writerow("time map seconds exp gold level0 exp0 cap0 gold0 level1 exp1 cap1 gold1".split())
                out.writerows(self.meter.data.history(self.profile))
        except OSError as exc:
            messagebox.showerror("CSV",str(exc))

    def update(self):
        m = self.meter
        active = self.eng.is_running()
        label = m.label if active else None
        key = (self.profile,m.revision,label,active)
        if key != self.key:
            self.rows = m.data.report(self.profile)
            self.last = m.data.latest(self.profile,label) if m.assigned or not active else None
            self.key = key
            self.render()
        self.note.configure(text=f"Hồ sơ hiện tại • {self.profile}    |    {len(self.rows)} map    |    Xếp theo {self.sort_name}")
        if active and not label:
            msg = "Chưa đo • chọn map trong Dữ liệu hoặc bật Treo Map" if self.cfg.get("measure_rounds",True) else "Đã tắt đo vòng"
            self.summary.configure(text=msg)
            return
        elapsed = f"{time.monotonic()-m.started:.0f}s" if active and m.started else ""
        if active:
            snap = m.snapshot
            if not snap:
                self.summary.configure(text=f"{label}   ·   {m.message or 'Đang đọc STATUS…'}")
                return
            stamp, event, reading, rates = snap
            age = max(0,int(time.monotonic()-stamp))
            status = f"{event} · {age}s trước"
            if m.message == "Không đọc được STATUS":
                status = f"Lỗi đọc · mốc cũ {age}s"
            lines = [f"{label}  ·  {status}  ·  {num(reading.exp)} EXP  ·  {num(reading.gold)} vàng",
                     f"{num(rates[0])} EXP/phút   ·   {num(rates[1])} vàng/phút   ·   Vòng {elapsed or 'đang lấy mốc'}"]
            if m.last_clear:
                name,sec,xp,gold = m.last_clear
                lines.append(f"CLEAR {name}  ·  {sec:.1f}s  ·  {num(xp)} EXP  ·  {num(gold)} vàng")
            elif not m.assigned:
                lines.append("Chọn map trong Dữ liệu để lưu vào bảng xếp hạng")
            else:
                lines.append("Chờ vòng hoàn chỉnh đầu tiên")
            if m.last_clear and event == "Bắt đầu":
                _,duration,xp,gold = m.last_clear
                xp_rate = xp*60/duration if xp is not None else None
                gold_rate = gold*60/duration if gold is not None else None
                lines[1] = f"Vòng trước  ·  {num(xp_rate)} EXP/phút  ·  {num(gold_rate)} vàng/phút  ·  Vòng mới {elapsed}"
            self.summary.configure(text="\n".join(lines))
            return
        if not self.last:
            self.summary.configure(text=f"{label}   ·   {m.message} {elapsed}" if label else "Chưa có vòng đo  ·  Mở Dữ liệu để chọn map và hồ sơ")
            return
        name,sec,xp,gold = self.last
        row = next((r for r in self.rows if r[0]==name),None)
        if row is None:
            return
        if active and m.message != "Đang đo":
            elapsed = m.message
        self.summary.configure(text=(
            f"{name}   ·   Vòng cuối {sec:.1f}s   ·   {num(xp)} EXP   ·   {num(gold)} vàng\n"
            f"TB  {num(row[7])} EXP/phút   ·   {num(row[8])} vàng/phút   ·   {row[1]} vòng   {elapsed}"))
