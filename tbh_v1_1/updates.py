"""User-approved portable upgrades from this project's stable GitHub releases."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from tkinter import messagebox
from urllib.request import Request, urlopen
import webbrowser

from . import APP_VERSION

REPO = "crowjay1807/TBH-Auto"
SITE = "https://github.com/" + REPO
API = "https://api.github.com/repos/" + REPO + "/releases/latest"
NAME = "TBH_Auto.exe"
PENDING = "TBH_Auto.pending.exe"


def version(s):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", s):
        raise ValueError("Sai phiên bản")
    return tuple(map(int, s.split(".")))


def release(info):
    tag = info["tag_name"]
    if info["prerelease"] or info["draft"] or not tag.startswith("v"):
        return None
    # This legacy release predates the version reset to v1.1.0.
    if tag == "v1.2.0" or version(tag[1:]) <= version(APP_VERSION):
        return None
    url = f"{SITE}/releases/download/{tag}/{NAME}"
    for item in info["assets"]:
        if item["name"] == NAME and item["browser_download_url"] == url:
            digest = item.get("digest") or ""
            if re.fullmatch("sha256:[0-9a-f]{64}",digest) and 0 < item["size"] < 250_000_000:
                return tag, url, item["size"], digest[7:]
    raise ValueError("Bản phát hành thiếu EXE hoặc SHA-256 hợp lệ.")


def download(asset, folder):
    _, url, size, expected = asset
    pending = folder / PENDING
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        target = Path(tmp) / NAME
        sha = hashlib.sha256()
        with urlopen(url,timeout=30) as resp, target.open("xb") as out:
            if not resp.geturl().startswith("https://"):
                raise ValueError("Cần HTTPS")
            while chunk := resp.read(1024*512):
                if out.tell()+len(chunk)>size:
                    raise ValueError("Vượt dung lượng bản phát hành")
                out.write(chunk)
                sha.update(chunk)
        if target.stat().st_size != size or sha.hexdigest() != expected:
            raise ValueError("Sai kích thước hoặc SHA-256")
        os.replace(target,pending)
    return pending


def launch(exe, *args):
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    return subprocess.Popen([str(exe),*args],cwd=exe.parent,env=env)


def activate():
    # Only a staged, independently started one-file executable can swap its sibling.
    source = Path(sys.executable)
    if not getattr(sys, "frozen", False) or source.name != PENDING:
        return 1
    current = source.with_name(NAME)
    backup = current.with_suffix(".exe.bak")
    if not current.is_file() or current.is_symlink() or source.is_symlink():
        return 1
    for _ in range(120):
        try:
            os.replace(current,backup)
            break
        except PermissionError:
            time.sleep(.25)
    else:
        return 1
    try:
        with current.open("xb") as out, source.open("rb") as src:
            shutil.copyfileobj(src,out)
        if launch(current,"--self-test").wait(timeout=120) != 0:
            raise RuntimeError("Kiểm tra khởi động thất bại")
        launch(current)
    except Exception:
        os.replace(backup,current)
        launch(current)
        return 1
    return 0


class Updates:
    def __init__(self,app,button):
        self.app = app
        self.button = button
        self.asset = None
        button.configure(command=self.action)
        if getattr(sys,"frozen",False):
            app.root.after(4000,lambda:self.check(False))

    def worker(self,fn,done,manual=True):
        self.button.configure(state="disabled")
        def work():
            try:
                result = fn()
                error = None
            except Exception as exc:
                result,error = None,str(exc)
            def complete():
                self.button.configure(state="normal")
                if error:
                    if manual:
                        messagebox.showerror("Cập nhật",error)
                else:
                    done(result)
            if not self.app.is_closing:
                self.app.root.after(0,complete)
        threading.Thread(target=work,daemon=True).start()

    def check(self,manual):
        def fetch():
            with urlopen(Request(API,headers={"User-Agent":"TBH-Auto/"+APP_VERSION}),timeout=10) as r:
                return release(json.loads(r.read(2_000_000)))
        def show(asset):
            self.asset = asset
            if asset:
                self.button.configure(text=f"Cập nhật {asset[0]}")
                self.app.root.title(f"TBH Auto v{APP_VERSION} • Có {asset[0]} trong Cài đặt")
            elif manual:
                messagebox.showinfo("Cập nhật","Bạn đang dùng bản mới nhất.")
        self.worker(fetch,show,manual)

    def action(self):
        if not self.asset:
            self.check(True)
            return
        current = Path(sys.executable)
        if not getattr(sys,"frozen",False) or current.name != NAME:
            webbrowser.open(SITE+"/releases/latest")
            return
        def idle():
            if self.app.engine.is_running() or self.app.engine.is_manual_active():
                messagebox.showinfo("Cập nhật","Dừng Auto trước khi cài bản mới.")
                return False
            return True
        def restart(pending):
            if idle():
                launch(pending,"--activate")
                self.app.on_close()
        if idle() and messagebox.askyesno("TBH Auto",f"Tải {self.asset[0]} ({self.asset[2]/1e6:.1f} MB) và khởi động lại?"):
            self.worker(lambda:download(self.asset,current.parent),restart)
