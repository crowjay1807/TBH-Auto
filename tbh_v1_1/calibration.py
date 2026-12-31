"""A user-initiated, cancellable calibration session, separate from normal Auto."""
import re
import time
import cv2
import numpy as np

from . import wiki
from .constants import DIFFICULTY_ORDER, PORTAL_CHAPTER_OFFSETS
from .game_ocr import WindowsOCR
from .portal_navigator import PortalNavigator


class MeasurementError(RuntimeError):
    pass


def result_line(text,target):
    clean=wiki.plain(text).replace("–","-").replace("—","-")
    code=re.search(r"\b([123])\s*-\s*(10|[1-9])\b",clean)
    if code and "-".join(code.groups())!=target:
        return None
    if re.search(r"\b(bai\s+tran|defeat(?:ed)?)\b",clean):
        return 0
    if not code or not re.search(r"hoan\s*thanh|completed",clean):
        return None
    seconds=re.search(r"\(\s*([1-9]\d{0,4})\s*s\s*\)",clean[code.end():])
    return int(seconds[1]) if seconds else None


def banner(frame,template,reader,target):
    """Read the clear strip at game scale, or check narrow dark defeat banners."""
    h,w=frame.shape[:2]
    for band in ([frame] if h<540 else [frame[-270:],frame[:270]]):
        if band.shape[0]<template.shape[0] or w<template.shape[1]:
            continue
        _,score,_,(x,y)=cv2.minMaxLoc(cv2.matchTemplate(band,template,cv2.TM_CCOEFF_NORMED))
        if score>=.76:
            crop=band[max(0,y-2):y+template.shape[0]+2,max(0,x-10):x+275]
            for line in reader.read(cv2.resize(crop,None,fx=4,fy=4)):
                value=result_line(line["text"],target)
                if value is not None:
                    return value
        dark=cv2.inRange(band,(0,0,0),(18,18,18))
        contours,_=cv2.findContours(dark,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            x,y,bw,bh=cv2.boundingRect(contour)
            if not (48<=bw<=450 and 13<=bh<=30 and cv2.contourArea(contour)>.8*bw*bh):
                continue
            crop=band[y:y+bh,x:x+bw]
            if cv2.countNonZero(cv2.inRange(crop,(0,0,90),(150,160,255)))<20:
                continue
            for line in reader.read(cv2.resize(crop,None,fx=4,fy=4)):
                if result_line(line["text"],target)==0:
                    return 0
    return None


def identify(markers,chapter,layout,center):
    """Match the relative positions of visible Portal nodes independently of scroll."""
    nodes=layout[str(chapter)]
    fits=[]
    for n in nodes:
        x=center+300*(n["x"]-.5)
        for mx,my in markers:
            if abs(mx-x)>9:
                continue
            shift=my-430*n["y"]
            points={}
            for row in nodes:
                tx=center+300*(row["x"]-.5)
                ty=shift+430*row["y"]
                hits=[pt for pt in markers if abs(pt[0]-tx)<=9 and abs(pt[1]-ty)<=7]
                if len(hits)==1:
                    points[row["no"]]=hits[0]
            if len(points)>=2 and len(set(points.values()))==len(points):
                fits.append(points)
    if not fits:
        return {}
    best=max(fits,key=len)
    if any(len(f)==len(best) and f!=best for f in fits):
        return {}
    return best


def benchmark(stages,play,discover,progress):
    floor=stages[0]
    low=play(floor)
    if not low:
        raise MeasurementError("Không vượt qua Thường 1-1.")
    progress(floor,low)
    highest=discover()
    for candidate in reversed(stages[1:]):
        if wiki.stage_order(candidate)[:3]>=highest:
            continue
        seconds=play(candidate)
        if seconds is None:
            raise MeasurementError("Không xác định kết quả màn.")
        progress(candidate,seconds)
        if seconds>0:
            return candidate,{floor["key"]:low,candidate["key"]:seconds}
    raise MeasurementError("Không còn màn farm phù hợp để đo mốc thứ hai.")


class Session:
    def __init__(self,engine,notify):
        self.eng=engine
        self.nav=PortalNavigator(engine)
        self.missing=set()
        self.notify=notify

    def capture(self):
        if self.eng.stop_event.is_set():
            raise MeasurementError("Đã hủy đo.")
        frame=self.eng.capture()
        if frame is None:
            raise MeasurementError("Không chụp được game. Kiểm tra cửa sổ Taskbar Hero.")
        return frame

    def anchor(self,img):
        found,point=self.eng.panels.detect_panels(img)["portal"]
        if not found or point is None:
            raise MeasurementError("Không xác nhận được PORTAL.")
        return point

    def open(self):
        img,panels=self.eng.panels.ensure_panel(self.capture(),"portal")
        if not panels["portal"][0] or img is None:
            raise MeasurementError("Không mở được PORTAL.")
        return img

    def markers(self,img,anchor):
        px,py=anchor
        x0,y0=px-149,py+104
        crop=img[y0:py+413,x0:px+149]
        points={}
        for color in ("green","white"):
            template=self.eng.tpl("level_dot_"+color)
            if template is None or min(crop.shape[:2])<max(template.shape[:2]):
                continue
            scores=cv2.matchTemplate(crop,template,cv2.TM_CCOEFF_NORMED)
            ys,xs=np.where((scores>.74)&(scores==cv2.dilate(scores,np.ones((7,7),np.uint8))))
            for x,y in zip(xs,ys):
                pt=(int(x0+x+template.shape[1]//2),int(y0+y+template.shape[0]//2))
                points[pt]=color
        return points

    def scan(self,diff,chapter,target=None):
        if target is None and diff in self.missing:
            return {}
        img=self.open()
        img,ok=self.nav.select_difficulty(img,self.anchor(img),diff)
        if not ok:
            if target is None:
                self.missing.add(diff)
                return {}
            raise MeasurementError("Không chọn được độ khó.")
        anchor=self.anchor(img)
        key=f"chapter_{chapter}"
        img,ok=self.nav.select_chapter(img,anchor,key)
        if not ok:
            raise MeasurementError("Không mở được chương.")
        seen={}
        for direction in (None,True,False):
            if direction is not None:
                x,y=self.anchor(img)
                self.eng.wheel_scroll(img,x,y+245,direction_down=direction,pulses=18,post_wait=.19)
                img=self.capture()
            anchor=self.anchor(img)
            if self.nav.detect_difficulty(img,anchor)!=diff:
                raise MeasurementError("Độ khó đã thay đổi. Hủy đo.")
            dx,dy=PORTAL_CHAPTER_OFFSETS[key]
            if not self.nav._is_chapter_highlighted(img,anchor[0]+dx,anchor[1]+dy,1):
                continue
            markers=self.markers(img,anchor)
            mapped=identify(markers,chapter,self.layout,anchor[0])
            if chapter==1:
                for number in (1,2):
                    x,y=anchor
                    found,pt,_=self.eng.find_tpl(img,f"level_1_{number}",1,(x-149,y+105,x+149,y+412),.85,True)
                    if found:
                        nearby=[p for p in markers if 20<=pt[0]-p[0]<=42 and abs(pt[1]-p[1])<=11]
                        if len(nearby)==1:
                            mapped[number]=nearby[0]
            seen.update(mapped)
            if target in mapped:
                point=mapped[target]
                if markers[point]!="green":
                    if not self.eng.click(img,*point,post_wait=.22,fast=True,park_away=True):
                        raise MeasurementError("Không chọn được màn.")
                    check=self.capture()
                    panels=self.eng.panels.detect_panels(check)
                    if panels["portal"][0]:
                        if not any(color=="green" and abs(x-point[0])<12 and abs(y-point[1])<12
                                   for (x,y),color in self.markers(check,self.anchor(check)).items()):
                            raise MeasurementError("Chưa xác nhận cờ tại màn đã chọn.")
                self.eng.panels.hide_game_ui()
                return seen
        if target is not None:
            raise MeasurementError(f"Không xác nhận được màn {chapter}-{target}. Không tự hạ mốc.")
        return seen

    def discover(self):
        self.notify("Đang kiểm tra độ khó và màn đã mở trong PORTAL…")
        for rank in reversed(range(len(DIFFICULTY_ORDER))):
            diff=DIFFICULTY_ORDER[rank]
            for chapter in (3,2,1):
                nodes=self.scan(diff,chapter)
                if nodes:
                    return rank,chapter,max(nodes)
        raise MeasurementError("Chưa nhận diện được màn cao nhất đã mở.")

    def play(self,stage):
        name=wiki.stage_name(stage)
        self.notify("Đang chọn "+name)
        self.scan(stage["difficulty"].lower(),stage["act"],stage["stageNo"])
        self.notify("Chờ thông báo hoàn thành hoặc bại trận • "+name)
        start=time.monotonic()
        previous=None
        armed=False
        while self.eng.sleep(.15):
            if time.monotonic()-start>1800:
                raise MeasurementError("Quá thời gian chờ. Không ghi nhận bại trận.")
            value=banner(self.capture(),self.eng.tpl("round_done"),self.ocr,stage["label"])
            if value is None and time.monotonic()-start>.45:
                armed=True
            elif armed and value is not None and value==previous:
                if not value:
                    self.notify("Bại trận • "+name+" • Thử màn trước.")
                return value
            previous=value
        raise MeasurementError("Đã hủy đo.")

    def run(self,stages,progress):
        if not self.eng.ensure_hwnd():
            raise MeasurementError("Không tìm thấy game. Mở Taskbar Hero trước khi đo.")
        self.layout=wiki.table("portal_map")
        self.ocr=WindowsOCR()
        try:
            return benchmark(stages,self.play,self.discover,progress)
        finally:
            self.ocr.close()
