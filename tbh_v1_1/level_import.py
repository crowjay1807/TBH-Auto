"""Import a portal label from a local screenshot. No mouse input to the game."""
import re
import cv2
import numpy as np
import tkinter as tk
from tkinter import filedialog, messagebox
from .config_store import app_dir


def import_label(app):
    engine = app.engine
    if engine.is_running() or engine.is_manual_active():
        messagebox.showinfo("Học màn","Dừng Auto trước khi thêm mẫu.")
        return
    level = app.v_pick_from.get()
    if not re.fullmatch(r"[1-3]-(?:[1-9]|10)",level):
        return
    path = filedialog.askopenfilename(title="Ảnh cửa sổ game có PORTAL",filetypes=[("PNG","*.png")])
    if not path:
        return
    image = cv2.imdecode(np.fromfile(path,dtype=np.uint8),cv2.IMREAD_COLOR)
    if image is None or image.shape[1]<320:
        messagebox.showerror("Học màn","Ảnh không hợp lệ.")
        return
    if image.shape[1]>=900:
        scale = 970/image.shape[1]
        image = cv2.resize(image,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
    ok,pt,_ = engine.find_tpl(image,"anchor_map")
    if not ok:
        messagebox.showerror("Học màn","Dùng ảnh đầy đủ cửa sổ game đang mở PORTAL hoặc ảnh cắt PORTAL ở tỉ lệ 100%.")
        return
    x,y = pt
    panel = image[max(0,y+104):y+415,max(0,x-152):x+152]
    if min(panel.shape[:2]) < 40:
        return
    win = tk.Toplevel(app.root)
    win.title("Học màn "+level)
    win.transient(app.root)
    win.grab_set()
    tk.Label(win,text=f"Nhấp giữa nhãn [{level}] trên ảnh để lưu mẫu cục bộ.").pack(pady=8)
    preview = cv2.resize(panel,None,fx=2,fy=2,interpolation=cv2.INTER_NEAREST)
    photo = tk.PhotoImage(data=cv2.imencode(".png",preview)[1].tobytes())
    button = tk.Label(win,image=photo,cursor="crosshair",bd=0)
    button.photo = photo
    button.pack()

    def select(event):
        cx,cy = event.x//2,event.y//2
        half = 19 if level.endswith("-10") else 15
        if cx<half or cy<7 or cx+half>panel.shape[1] or cy+7>panel.shape[0]:
            return
        patch = panel[cy-7:cy+7,cx-half:cx+half].copy()
        if not messagebox.askyesno("Lưu mẫu",f"Dùng vùng này cho màn {level}?",parent=win):
            return
        key = "level_"+level.replace("-","_")
        folder = app_dir()/"learned_levels"
        folder.mkdir(exist_ok=True)
        cv2.imencode(".png",patch)[1].tofile(str(folder/(key+".png")))
        engine.base_templates[key] = patch
        engine.scaled_cache.clear()
        engine.log("Đã lưu mẫu màn "+level)
        app._refresh_map_listbox()
        win.destroy()
    button.bind("<Button-1>",select)
