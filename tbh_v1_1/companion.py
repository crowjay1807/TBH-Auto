"""Read-only companion pages for the compact dashboard."""
import math
import re
import queue
import threading
import tkinter as tk
from tkinter import ttk, simpledialog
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
            try:
                self.save_status=w.latest_save()
            except OSError:
                self.save_status="Không thể mở save. Thử lại khi game ghi xong."
            self.notes[1].configure(text=self.save_status)
        if i in self.ready or i==0:
            return
        if i==1:
            self.request(i,w.builds,self.build)
        if i==2:
            self.request(i,lambda:sorted(w.table("farm_stages"),key=w.stage_order),self.farming)
        if i==3:
            self.request(i,lambda:(w.materials(),w.sources()),self.drops)

    def build(self,result):
        heroes,runes=result
        page=self.pages[1]
        self.notes[1].configure(text=self.save_status)
        row=self.row(page)
        choice=self.field(row,"Tra cứu wiki",14,next(iter(heroes)),[*heroes,"Rune"],lambda:show())
        query=self.field(row,"Tìm",18,change=lambda:show())
        stats=self.label(page,"")
        stats.pack(fill="x",pady=(0,6))
        tree=self.tree(page,[("Loại",105),("Kỹ năng / Rune",300),("Cấp tối đa",95)])
        def show():
            rows=runes
            if choice.get() in heroes:
                hero,rows=heroes[choice.get()]
                stats.configure(text=f'{hero["ClassType"]}   •   HP {hero["MaxHp"]}   •   ATK {hero["AttackDamage"]}   •   {hero["MainWeaponGearType"]} / {hero["SubWeaponGearType"]}')
            else:
                stats.configure(text=f"{len(runes)} rune trong danh mục wiki")
            tree.delete(*tree.get_children())
            for r in rows:
                if w.plain(query.get()) in w.plain(r[1]):
                    tree.insert("","end",values=r)
        show()

    def farming(self,stages):
        page=self.pages[2]
        names={w.stage_name(r):r for r in stages}
        floor=stages[0]
        saved=self.app.cfg.get("farm_calibration",{})
        extra=dict(saved.get("extra",{}))
        chosen=saved.get("ceiling")
        if chosen not in names:
            chosen=w.stage_name(stages[1])
        row=self.row(page)
        low=self.field(row,"Thường 1-1",6,saved.get("floor",""))
        ceiling=self.field(row,"Màn cao nhất",15,chosen,list(names)[1:])
        high=self.field(row,"Thời gian",6,saved.get("high",""))
        self.action(row,"Tính",lambda:calculate())
        row=self.row(page)
        hero=self.field(row,"Cấp",4,saved.get("level",""))
        bonus=self.field(row,"EXP +%",5,saved.get("bonus","0"))
        goal=self.field(row,"Ưu tiên",7,"EXP",["EXP","Vàng"],lambda:refresh())
        mode=self.field(row,"",11,"Tất cả",["Tất cả",*w.MODES.values()],lambda:refresh())
        chapter=self.field(row,"Ch.",4,"Tất cả",["Tất cả","1","2","3"],lambda:refresh())
        def visible(r):
            return (mode.get() in ("Tất cả",w.MODES[r["difficulty"]]) and
                    chapter.get() in ("Tất cả",str(r["act"])))
        tree=self.tree(page,[("Màn",125),("Cấp",42),("HP",82),("Đợt",41),("Giây",60),("EXP/giờ",116),("Vàng/giờ",104)])
        note=self.label(page,"Chưa nhập thời gian • Xếp theo EXP/HP. Hàng xanh dùng thời gian đã đo.")
        note.pack(fill="x",pady=(4,0))
        def refresh():
            if low.get() and high.get():
                calculate()
                return
            tree.delete(*tree.get_children())
            tree.heading("4",text="EXP/HP" if goal.get()=="EXP" else "Vàng/HP")
            tree.heading("5",text="EXP/vòng")
            tree.heading("6",text="Vàng/vòng")
            gold=goal.get()=="Vàng"
            for r in sorted(stages,key=lambda r:r["goldPerHP" if gold else "expPerHP"],reverse=True):
                if visible(r):
                    tree.insert("","end",iid=w.stage_name(r),values=(w.stage_name(r),r["level"],f'{r["totalHP"]:,}',r["waves"],
                        f'{r["goldPerHP" if gold else "expPerHP"]:.4f}',f'{r["expectedEXP"]:,}',f'{r["expectedGold"]:,}' ))
            note.configure(text=f"Chưa nhập thời gian • Xếp theo {goal.get()}/HP. Không gồm boss cuối chương.")
        def calculate():
            tree.delete(*tree.get_children())
            try:
                level=int(hero.get() or 0)
                pct=float((bonus.get() or "0").replace(",","."))
                if not 0<=level<=100 or not math.isfinite(pct) or not 0<=pct<=100000:
                    raise ValueError
                top=names[ceiling.get()]
                times={floor["key"]:w.seconds(low.get()),top["key"]:w.seconds(high.get())}
                for key,value in extra.items():
                    if key in names and w.stage_order(names[key])<=w.stage_order(top):
                        times.setdefault(names[key]["key"],w.seconds(value))
                ranks,dps,wave=w.optimize(stages,times,top,level,pct,goal.get()=="Vàng")
            except ValueError:
                note.configure(text="Kiểm tra cấp, % EXP và thời gian hai màn khác nhau. Màn cao cần đủ thời gian.")
                return
            tree.heading("4",text="Giây")
            tree.heading("5",text="EXP/giờ")
            tree.heading("6",text="Vàng/giờ")
            self.app.cfg["farm_calibration"]=dict(ceiling=ceiling.get(),floor=low.get(),high=high.get(),
                                                 level=hero.get(),bonus=bonus.get(),extra=extra)
            for r,sec,xp,gold in ranks:
                if visible(r):
                    tree.insert("","end",iid=w.stage_name(r),values=(w.stage_name(r),r["level"],f'{r["totalHP"]:,}',r["waves"],
                                f"{sec:.1f}",f"{xp:,.0f}",f"{gold:,.0f}"),tags=("measured",) if r["key"] in times else ())
            note.configure(text=f"{len(tree.get_children())} màn  •  DPS ≈ {dps:,.1f}  •  {wave:.2f}s/đợt  •  Xanh = thời gian đã đo")
        def calibrate(event):
            label=tree.identify_row(event.y)
            if label not in names:
                return
            var=low if names[label]==floor else high if label==ceiling.get() else None
            value=simpledialog.askstring("Thời gian clear",label+" · Giây hoặc mm:ss. Để trống để bỏ mốc.",
                      parent=page,initialvalue=var.get() if var else extra.get(label,""))
            if value is None:
                return
            try:
                if value.strip():
                    w.seconds(value)
            except ValueError:
                note.configure(text="Thời gian không hợp lệ.")
                return
            if var:
                var.set(value.strip())
            elif value.strip():
                extra[label]=value.strip()
            else:
                extra.pop(label,None)
            refresh()
        tree.bind("<Double-1>",calibrate)
        self.notes[2].configure(text="Nhập hai thời gian (giây hoặc mm:ss). Nhấp đúp một màn để thêm mốc đo.")
        refresh()

    def drops(self,result):
        items,sources=result
        page=self.pages[3]
        row=self.row(page)
        query=self.field(row,"Tìm nguyên liệu",18,change=lambda:refresh())
        kind=self.field(row,"Loại",12,"Tất cả",["Tất cả",*w.KINDS.values()],lambda:refresh())
        grade=self.field(row,"Bậc",11,"Tất cả",["Tất cả",*dict.fromkeys(r["grade"] for r in items)],lambda:refresh())
        pane=tk.Frame(page,bg=CARD)
        pane.pack(fill="both",expand=True)
        left=tk.Frame(pane,bg=CARD)
        left.place(relwidth=.60,relheight=1)
        right=tk.Frame(pane,bg=CARD)
        right.place(relx=.61,relwidth=.39,relheight=1)
        tree=self.tree(left,[("Nguyên liệu",150),("Loại",76),("Bậc",85)],True)
        where=self.tree(right,[("Màn",111),("Nguồn",99)])
        index={str(i["id"]):i for i in items}
        def selection(*args):
            where.delete(*where.get_children())
            if not tree.selection():
                return
            item=index[tree.selection()[0]]
            matches=defaultdict(set)
            for label,source in sorted(sources[item["id"]],key=lambda p:(
                    next((i for i,m in enumerate(w.MODES.values()) if p[0].startswith(m)),4),
                    tuple(map(int,re.findall(r"\d+",p[0]))))):
                matches[label].add(source)
            for label,kinds in matches.items():
                if label=="Tổng hợp":
                    text="Bậc "+", ".join(sorted(k.split()[-1] for k in kinds))
                else:
                    text="Quái + boss" if kinds=={"Rương quái","Rương boss"} else ", ".join(sorted(kinds))
                where.insert("","end",values=(label,text))
            count=f"{len(matches)} nguồn" if matches else "Chưa có nguồn trong bảng wiki"
            self.notes[3].configure(text=f'{len(tree.get_children())}/{len(items)}  •  {w.vi(item["name"])}  •  {count}')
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
                list(pool.map(download,dict.fromkeys(i["icon"] for i in items)))
        threading.Thread(target=icons,daemon=True).start()
