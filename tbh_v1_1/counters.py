"""Read STATUS and HERO counters from the game window only."""
import re
import cv2
import numpy as np

from .capture import capture_rect_1x
from .config_store import resource_path
from .farm_data import Reading


def shapes(row, small=False):
    gray = row.min(axis=2)
    boxes = cv2.connectedComponentsWithStats((gray > 145).astype("uint8"))[2][1:]
    for x,y,w,h,_ in sorted(boxes.tolist()):
        if h >= (6 if small else 12):
            yield gray[y:y+h,x:x+w]


def feature(g):
    return cv2.resize(g, (12,18), interpolation=cv2.INTER_LINEAR).astype(np.float32).ravel()/255


class Counters:
    def __init__(self):
        with np.load(resource_path("templates/v1_1/counters.npz")) as data:
            self.samples = [(key[0],key[1],feature(data[key])) for key in data.files]
        def template(name):
            path = resource_path("templates/v1_1/" + name + ".png")
            return cv2.imdecode(np.fromfile(path,dtype=np.uint8),cv2.IMREAD_COLOR)
        self.title = template("status_title")
        self.dock = template("status_dock")

    def text(self, row, kind):
        chars = []
        for glyph in shapes(row, kind == "s"):
            h,w = glyph.shape
            if w > 1.1*h:
                return ""
            v = feature(glyph)
            if kind == "e" and w/h < .56:
                chars.append("/" if v.reshape(18,12)[:5,8:].mean() > .44 and
                             v.reshape(18,12)[-5:,:4].mean() > .44 else "1")
                continue
            scores = {}
            for group, digit, ref in self.samples:
                if group != kind and not (kind=="e" and digit in "14" and group=="s"):
                    continue
                cost = float(np.mean((ref-v)**2))
                scores[digit] = min(scores.get(digit,1),cost)
            # A four has a crossbar in its lower half and a vertical stem below.
            if kind == "e":
                mask = v.reshape(18,12) > .5
                if mask[10:15].sum(axis=1).max() >= 11 and mask[-1].sum() <= 5 and mask[:4,:3].sum()<3:
                    scores["4"] = min(.035,scores.get("4",1))
            order = sorted(scores,key=scores.get)
            if scores[order[0]] > .105 or scores[order[1]]-scores[order[0]] < .002:
                return ""
            chars.append(order[0])
        return "".join(chars)

    def visible(self,img,hero):
        x,y = hero
        if x < 365 or y < 10:
            return False
        roi = img[y-6:y+27,x-385:x-255]
        return cv2.minMaxLoc(cv2.matchTemplate(roi,self.title,cv2.TM_CCOEFF_NORMED))[1] > .8

    def decode(self, raw, hero, scale):
        x,y = hero
        def crop(dx,dy,right,bottom,zoom=2):
            a,b,c,d = (round(t*scale) for t in (x+dx,y+dy,x+right,y+bottom))
            patch = raw[b:d,a:c]
            if abs(scale-zoom)<.01:
                return patch
            return cv2.resize(patch,None,fx=zoom/scale,fy=zoom/scale,interpolation=cv2.INTER_AREA if zoom<scale else cv2.INTER_CUBIC)
        level = self.text(crop(-252,72,-209,85),"e")
        xp = self.text(crop(-371,87,-209,101),"e")
        gold = self.text(crop(-130,-34,-59,-18,1),"s")
        if not (level.isdigit() and gold.isdigit() and re.fullmatch(r"[0-9]+/[0-9]+",xp)):
            return None
        value,cap = map(int,xp.split("/"))
        if not (0 < int(level) <= 999 and 0 <= value <= cap and cap > 0):
            return None
        return Reading(int(level),value,cap,int(gold))

    def close(self, eng):
        hide = self.opened_hero or eng.cfg.get("auto_hide_game_ui",True)
        for _ in range(3):
            img = eng.capture()
            if img is None:
                return
            ok, pt = eng.panels.detect_panels(img)["hero"]
            if not ok:
                return
            if hide:
                toggle = eng.panels.find_taskbar_toggle_btn(img,1,False)
                if toggle:
                    eng.click(img,*toggle,post_wait=.2,fast=False)
                    continue
            if self.visible(img,pt):
                eng.click(img,pt[0]-190,pt[1]+10,post_wait=.18,fast=False,park_away=True)
            else:
                return

    def sample(self, eng):
        self.opened_hero = False
        for _ in range(3):
            img = eng.capture()
            if img is None:
                return None
            ok,pt = eng.panels.detect_panels(img)["hero"]
            if ok:
                break
            show = eng.panels.find_taskbar_toggle_btn(img,1,True)
            if not show:
                eng.sleep(.08)
                continue
            self.opened_hero = True
            eng.click(img,*show,post_wait=.24,fast=False)
        else:
            return None
        for _ in range(2):
            if self.visible(img,pt):
                break
            x,y = pt
            roi = img[y+359:y+412,x-106:x-54]
            if roi.shape[0]<self.dock.shape[0] or roi.shape[1]<self.dock.shape[1]:
                return None
            if cv2.minMaxLoc(cv2.matchTemplate(roi,self.dock,cv2.TM_CCOEFF_NORMED))[1] < .70:
                return None
            eng.click(img,x-81,y+386,post_wait=.22,fast=False,park_away=True)
            img = eng.capture()
            if img is None:
                return None
            ok, pt = eng.panels.detect_panels(img)["hero"]
            if not ok:
                return None
        last = None
        for _ in range(4):
            if eng.stop_event.is_set() or not eng.ensure_hwnd():
                return None
            scale = eng.get_raw_window_scale()
            raw = capture_rect_1x(eng.hwnd,1)
            if raw is None:
                return None
            img = cv2.resize(raw,None,fx=1/scale,fy=1/scale,interpolation=cv2.INTER_AREA)
            ok,pt = eng.panels.detect_panels(img)["hero"]
            if ok and self.visible(img,pt):
                reading = self.decode(raw,pt,scale)
                if reading is not None and reading == last:
                    return reading
                last = reading
            eng.sleep(.06)
        return None
