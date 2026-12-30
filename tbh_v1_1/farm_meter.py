"""Measure only bounded rounds. All game interactions run on the engine worker."""
import time
from .counters import Counters
from .farm_data import Dataset, gains

INTERVAL = 300


class FarmMeter:
    def __init__(self, engine):
        self.eng = engine
        self.data = Dataset()
        self.reader = Counters()
        self.revision = 0
        self.last_clear = None
        self.reset()

    def reset(self):
        self.label = None
        self.started = None
        self.previous = None
        self.baseline = None
        self.snapshot = None
        self.next_sample = 0
        self.refreshed = False
        self.assigned = False
        self.last_event = 0
        self.visible = False
        self.last_seen = 0
        self.next_poll = 0
        self.message = ""
        self.revision += 1

    def read(self):
        try:
            reading = self.reader.sample(self.eng)
            if reading is None:
                self.eng.log("Không đọc chắc chắn STATUS / vàng. Bỏ trống số liệu tại mốc này.")
            return reading
        except Exception as exc:
            self.eng.log(f"Lỗi đọc STATUS: {exc}")
            return None
        finally:
            if not self.eng.stop_event.is_set():
                try:
                    self.reader.close(self.eng)
                except Exception as exc:
                    self.eng.log(f"Không đóng được STATUS: {exc}")

    def measure(self, now, event):
        self.refreshed = True
        reading = self.read()
        if reading is None:
            self.message = "Không đọc được STATUS"
            return None
        elapsed = 0
        rates = (None, None)
        if self.baseline:
            start, before = self.baseline
            elapsed = now - start
            if elapsed > 0:
                rates = tuple(None if v is None else v*60/elapsed for v in gains(before,reading))
        # Periodic samples never move the start of a round.
        if event != "300s" or self.baseline is None:
            self.baseline = now, reading
        self.snapshot = now, event, reading, rates
        self.message = "Đang đo"
        try:
            self.data.sample(self.profile,self.label if self.assigned else None,event,elapsed,reading,rates)
        except Exception as exc:
            self.eng.log(f"Không lưu được mốc đo: {exc}")
        return reading

    def begin(self, label, partial=False):
        self.reset()
        if not self.eng.cfg.get("measure_rounds", True):
            return
        self.assigned = bool(label)
        self.label = label or "Chưa gán map"
        self.profile = self.eng.cfg.get("farm_profile","Mặc định")
        self.last_event = time.monotonic()
        self.next_sample = self.last_event + INTERVAL
        first = self.measure(self.last_event, "Bắt đầu")
        if partial:
            self.message = "Chờ CLEAR đầu tiên để lấy mốc"
        else:
            self.started = self.last_event
            self.previous = first
            self.message = "Đang đo" if self.previous else "Chờ đọc lại STATUS"

    def poll(self, frame):
        self.refreshed = False
        now = time.monotonic()
        if not self.label or frame is None or now < self.next_poll:
            return False
        self.next_poll = now + .20
        eng = self.eng
        h,w = frame.shape[:2]
        bands = [frame] if h <= 320 else [frame[-310:],frame[:310]]
        seen = any(eng.find_tpl(band,"round_done",1,None,.82)[0] for band in bands)
        edge = seen and not self.visible
        if seen:
            self.last_seen = now
        self.visible = now - self.last_seen < 1.5
        clear = edge and now - self.last_event >= 8
        due = now >= self.next_sample
        if due:
            self.next_sample += (1 + int((now-self.next_sample)//INTERVAL))*INTERVAL
        if not clear:
            if due:
                self.measure(now, "300s")
            return False
        self.last_event = now
        after = self.measure(now, "CLEAR")
        self.baseline = (now,after) if after is not None else None
        if eng.stop_event.is_set():
            return False
        if self.started is not None:
            xp, gold = gains(self.previous, after)
            self.last_clear = self.label, now-self.started, xp, gold
        if self.assigned and self.started is not None:
            try:
                self.data.save(self.profile,self.label,now-self.started,self.previous,after)
                self.revision += 1
            except Exception as exc:
                eng.log(f"Không lưu được dữ liệu vòng: {exc}")
        self.started = now
        self.previous = after
        self.message = "Đang đo" if after else "Không đọc được STATUS"
        return True
