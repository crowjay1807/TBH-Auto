"""Read-only companion pages for the compact dashboard."""
import math
import re
import queue
import threading
import tkinter as tk
from tkinter import ttk
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from . import wiki as w

BG, CARD, SOFT, TEXT, MUTED, MINT = "#0c121e","#172131","#28374e","#eff5ff","#afbed2","#55e1bf"


class Companion:
    names = ("General","Build","Farming Optimizer","Drop Finder")

    def __init__(self,app,action,rounded):
        self.app=app
        self.events=queue.Queue()
        self.current=0
        self.ready=set()
        self.pending=set()
        self.nav=tk.Frame(app.root,bg=BG)
        self.nav.pack(fill="x",padx=12,pady=(7,0))
        self.buttons=[action(self.nav,n,lambda i=i:self.open(i),"left",5 if i else 0)
                      for i,n in enumerate(self.names)]
        for j,b in enumerate(self.buttons):
            b.configure(bg=BG if j else SOFT,fg=MUTED if j else MINT)
        self.pages=[app.body_frame]
        self.notes={}
        for i in range(1,4):
            page=tk.Frame(app.root,bg=CARD,padx=10,pady=8)
            rounded(page)
            self.pages.append(page)
            self.notes[i]=self.label(page,"Đang tải dữ liệu wiki…",MINT)
            self.notes[i].pack(fill="x",pady=(0,6))
        self.action=action
        self.photos={}
        app.root.after(70,self.poll)

    def label(self,parent,text,color=MUTED):
        return tk.Label(parent,text=text,fg=color,bg=CARD,font=self.app.f_small,anchor="w",bd=0)

    def row(self,parent):
        r=tk.Frame(parent,bg=CARD)
        r.pack(fill="x",pady=(0,5))
        return r

    def field(self,row,label,width,value="",options=None,change=None):
        if label:
            self.label(row,label).pack(side="left",padx=(0,4))
        v=tk.StringVar(value=value)
        if options:
            box=ttk.Combobox(row,values=options,textvariable=v,width=width,state="readonly",
                             font=self.app.f_small)
        else:
            box=tk.Entry(row,width=width,textvariable=v,bg=BG,fg=TEXT,insertbackground=MINT,
                         font=self.app.f_body,relief="flat")
        box.pack(side="left",padx=(0,7),ipady=3 if not options else 0)
        if change:
            v.trace_add("write",lambda *_:change())
        return v

    def tree(self,parent,cols,icons=False):
        pane=tk.Frame(parent,bg=CARD)
        pane.pack(fill="both",expand=True)
        tree=ttk.Treeview(pane,columns=list(range(len(cols))),height=4,
                          show="tree headings" if icons else "headings",selectmode="browse")
        if icons:
            tree.column("#0",width=37,minwidth=32,stretch=False)
        for i,(label,size) in enumerate(cols):
            tree.heading(str(i),text=label,anchor="w")
            tree.column(str(i),width=round(size*self.app.applied_scale),minwidth=32,anchor="w")
        scrollbar=ttk.Scrollbar(pane,orient="vertical",command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right",fill="y")
        tree.pack(side="left",fill="both",expand=True)
        tree.tag_configure("measured",foreground=MINT)
        return tree

    def poll(self):
        if self.app.is_closing:
            return
        try:
            for _ in range(12):
                done,data=self.events.get_nowait()
                done(data)
        except queue.Empty:
            pass
        finally:
            self.app.root.after(70,self.poll)

    def request(self,i,loader,render):
        if i in self.pending:
            return
        self.pending.add(i)
        self.notes[i].configure(text="Đang tải dữ liệu wiki…")
        def finish(result):
            self.pending.discard(i)
            if result is None:
                self.notes[i].configure(text="Chưa tải được dữ liệu. Bấm lại tab để thử lại.")
                return
            try:
                render(result)
            except (ValueError,TypeError,KeyError,AttributeError,tk.TclError) as exc:
                for child in self.pages[i].winfo_children():
                    if child!=self.notes[i]:
                        child.destroy()
                self.app._enqueue_log(f"Wiki • {exc}")
                self.notes[i].configure(text="Dữ liệu không tương thích. Bấm lại tab để thử lại.")
                return
            self.ready.add(i)
        def work():
            try:
                data=loader()
            except Exception as exc:
                self.app._enqueue_log(f"Wiki • {exc}")
                data=None
            self.events.put((finish,data))
        threading.Thread(target=work,daemon=True).start()

    def open(self,i):
        self.current=i
        for j,b in enumerate(self.buttons):
            b.configure(bg=SOFT if i==j else BG,fg=MINT if i==j else MUTED)
        self.app._show_page()
        if i==1:
            self.build()
            return
        if i in self.ready or i==0:
            return
        if i==2:
            self.request(i,lambda:sorted(w.table("farm_stages"),key=w.stage_order),self.farming)
        if i==3:
            self.request(i,lambda:(w.materials(),w.sources()),self.drops)

    def load_icons(self,paths,display):
        def download(path):
            if self.app.is_closing:
                return
            try:
                data=w.icon(path)
                if data:
                    self.events.put((display,(path,data)))
            except (OSError,ValueError):
                pass
        def icons():
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(download,dict.fromkeys(paths)))
        threading.Thread(target=icons,daemon=True).start()

    def build(self):
        page=self.pages[1]
        try:
            status=w.latest_save()
        except OSError:
            status="Chưa mở được save. Game có thể đang ghi dữ liệu."
        self.notes[1].configure(text="Đội hình từ save")
        if not hasattr(self,"save_info"):
            self.save_info=self.label(page,"",TEXT)
            self.save_info.pack(fill="x",pady=6)
            self.label(page,"Chưa có bộ đọc ES3 tương thích. Chưa xác định nhân vật, kỹ năng và rune.").pack(fill="x")
            self.label(page,"Không sử dụng dữ liệu mẫu để tính hiệu suất tài khoản.").pack(fill="x")
        self.save_info.configure(text=status)

    def farming(self,stages):
        from .calibration import Session
        page=self.pages[2]
        engine=self.app.engine
        self.notes[2].configure(text="Tự đo Thường 1-1 và màn liền trước màn cao nhất đã mở. F4 để dừng.".replace("F4",self.app.active_hk_name))
        row=self.row(page)
        first=self.label(row,"Thường 1-1   —",TEXT)
        first.pack(side="left",padx=(0,20))
        last=self.label(row,"Mốc cao   —",TEXT)
        last.pack(side="left")
        note=self.label(page,"Chưa có thông số từ save. Chỉ hiển thị thời gian game, không dự đoán EXP hoặc vàng.")
        note.pack(side="bottom",fill="x",pady=4)
        table=self.tree(page,[("Màn",160),("Trạng thái",250),("Thời gian game",130)])

        def message(text):
            self.notes[2].configure(text=text)
            self.app._enqueue_log(text)

        def progress(pair):
            stage,seconds=pair
            name=w.stage_name(stage)
            if seconds:
                target=first if stage==stages[0] else last
                target.configure(text=f"{name}   {seconds}s")
            table.insert("","end",values=(name,"Hoàn thành" if seconds else "Bại trận",
                                         f"{seconds}s" if seconds else "—"))
            table.yview_moveto(1)

        def finish(text):
            message(text)
            button.configure(state="normal")

        def worker():
            engine.is_busy_action=True
            def notify(text):
                engine.busy_label="Đang đo thời gian"
                self.events.put((message,text))
            def record(stage,seconds):
                self.events.put((progress,(stage,seconds)))
            try:
                Session(engine,notify).run(stages,record)
                text="Đã đo hai màn. Chưa có dữ liệu tài khoản để xếp hạng chính xác."
            except Exception as exc:
                text="Đã hủy đo." if engine.stop_event.is_set() else f"Đo bị dừng • {exc}"
            self.events.put((finish,text))

        def start():
            if engine.is_running() or engine.is_manual_active() or engine.is_busy_action:
                message("Hãy dừng tác vụ đang chạy trước khi đo.")
                return
            table.delete(*table.get_children())
            first.configure(text="Thường 1-1   —")
            last.configure(text="Mốc cao   —")
            button.configure(state="disabled")
            message("Đang kiểm tra cửa sổ game…")
            engine._run_one_shot("calibrate",worker)

        button=self.action(row,"Tính",start)

    def drops(self,result):
        items,sources=result
        page=self.pages[3]
        row=self.row(page)
        query=self.field(row,"Tìm",14,change=lambda:refresh())
        kind=self.field(row,"Loại",12,"Tất cả",["Tất cả",*w.KINDS.values()],lambda:refresh())
        grade=self.field(row,"Bậc",11,"Tất cả",["Tất cả",*dict.fromkeys(r["grade"] for r in items)],lambda:refresh())
        variant=self.field(row,"",9,"Cơ bản",list(w.VARIANTS),lambda:selection())
        info=self.label(page,"")
        info.pack(side="bottom",fill="x",pady=(4,0))
        pane=tk.Frame(page,bg=CARD)
        pane.pack(fill="both",expand=True)
        left=tk.Frame(pane,bg=CARD)
        left.place(relwidth=.53,relheight=1)
        right=tk.Frame(pane,bg=CARD)
        right.place(relx=.54,relwidth=.46,relheight=1)
        tree=self.tree(left,[("Nguyên liệu",126),("Loại",68),("Bậc",90)],True)
        where=self.tree(right,[("Màn",115),("Nguồn",61),("Tỷ lệ ↓",91)])
        index={str(i["id"]):i for i in items}
        cache={}
        pending=set()
        details={}
        by_rate=True

        def describe(*_):
            if where.selection():
                info.configure(text=details.get(where.selection()[0],""))
        where.bind("<<TreeviewSelect>>",describe)

        def loaded(pair):
            iid,entries=pair
            pending.discard(iid)
            cache[iid]=entries
            if tree.selection()==(iid,):
                selection()

        def load(iid):
            try:
                result=w.source_table(iid)
            except (OSError,ValueError):
                result=None
            self.events.put((loaded,(iid,result)))

        def selection(*args):
            where.delete(*where.get_children())
            details.clear()
            info.configure(text="")
            if not tree.selection():
                return
            iid=tree.selection()[0]
            item=index[iid]
            if iid not in cache and iid not in pending:
                pending.add(iid)
                threading.Thread(target=load,args=(iid,),daemon=True).start()
            rates=w.drop_rates(cache.get(iid) or [],w.VARIANTS[variant.get()])
            def order(pair):
                label,source=pair
                rate=rates.get(pair,(0,0,-1))[2]
                return (-rate if by_rate else 0,
                        next((i for i,m in enumerate(w.MODES.values()) if label.startswith(m)),4),
                        tuple(map(int,re.findall(r"\d+",label))),source)
            pairs=sources[item["id"]]|set(rates)
            for pair in sorted(pairs,key=order):
                label,source=pair
                via={"Rương quái":"Quái","Rương boss":"Boss","Đá linh hồn":"Đá"}.get(source,source)
                text="…" if iid in pending else "—"
                explanation="Wiki chưa có tỷ lệ cho nguồn này."
                if pair in rates:
                    box,inside,total=rates[pair]
                    text=f"{total:.5f}".rstrip("0").rstrip(".")+"%" if total>=.00001 or not total else "<0.00001%"
                    explanation=f"{label} · {via}   |   Rơi rương {box:g}%  ×  Trong rương {inside:g}%  =  {text} mỗi lượt rơi"
                key=where.insert("","end",values=(label,via,text))
                details[key]=explanation
            count=f"{len(pairs)} nguồn" if pairs else "Chưa có nguồn trong bảng wiki"
            self.notes[3].configure(text=f'{len(tree.get_children())}/{len(items)}  •  {w.vi(item["name"])}  •  {count}')
            if iid in pending:
                info.configure(text="Đang lấy tỷ lệ từ wiki…")
            elif cache.get(iid) is None:
                info.configure(text="Không tải được tỷ lệ. Chọn lại nguyên liệu để thử lại.")
                cache.pop(iid,None)
            elif rates:
                where.selection_set(where.get_children()[0])
                describe()
            else:
                info.configure(text="Chưa có tỷ lệ rơi theo màn trên wiki.")
        def sort(rate):
            nonlocal by_rate
            by_rate=rate
            where.heading("0",text="Màn" if rate else "Màn ↑")
            where.heading("2",text="Tỷ lệ ↓" if rate else "Tỷ lệ")
            selection()
        where.heading("0",command=lambda:sort(False))
        where.heading("2",command=lambda:sort(True))
        def refresh():
            tree.delete(*tree.get_children())
            term=w.plain(query.get().strip())
            for iid,i in index.items():
                cat=w.KINDS[i["kind"]]
                if kind.get() not in ("Tất cả",cat) or grade.get() not in ("Tất cả",i["grade"]):
                    continue
                if term not in w.plain(f'{w.vi(i["name"])} {i["name"].get("en-US","")} {iid}'):
                    continue
                tree.insert("","end",iid=iid,values=(w.vi(i["name"]),cat,i["grade"]),
                            image=self.photos.get(i["icon"],""))
            rows=tree.get_children()
            if rows:
                tree.selection_set(rows[0])
                tree.see(rows[0])
            else:
                self.notes[3].configure(text="Không có nguyên liệu khớp bộ lọc.")
                where.delete(*where.get_children())
                info.configure(text="")
        tree.bind("<<TreeviewSelect>>",selection)
        refresh()
        def display(pair):
            path,data=pair
            try:
                img=tk.PhotoImage(data=data,format="png")
            except tk.TclError:
                return
            step=max(1,math.ceil(max(img.width(),img.height())/26))
            self.photos[path]=img.subsample(step)
            for iid,item in index.items():
                if item["icon"]==path and tree.exists(iid):
                    tree.item(iid,image=self.photos[path])
        self.load_icons([i["icon"] for i in items],display)
