"""Offline checks. No game input or writes to the real dataset."""
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from .farm_data import Dataset, Reading, gains
from .farm_meter import FarmMeter


def check(path):
    a = Reading(38,80,100,200)
    b = Reading(39,30,120,250)
    c = Reading(39,80,120,270)
    assert gains(a,b)==(50,50)
    assert gains(b,c)==(50,20)
    assert gains(a,Reading(40,10,180,170))==(None,-30)
    assert gains(c,b)==(None,-20)
    assert gains(None,c)==(None,None)
    db = Dataset(path)
    engine = Mock()
    engine.stop_event.is_set.return_value=False
    engine.cfg={"farm_profile":"A","auto_hide_game_ui":False}
    label = "Ác mộng 2-9"
    with patch("tbh_v1_1.farm_meter.Dataset",return_value=db):
        meter = FarmMeter(engine)
    meter.reader.sample = Mock(side_effect=[a,a,b,c,None])
    frame = np.zeros((10,10,3),np.uint8)
    with patch("tbh_v1_1.farm_meter.time.monotonic") as clock:
        clock.return_value = 100
        meter.begin(label,partial=True)
        for second,seen,event in [(120,True,True),(129,True,False),(130,False,False),(132,False,False),
                                  (140,True,True),(145,False,False),(180,True,True),
                                  (190,False,False),(210,True,True)]:
            clock.return_value=second
            engine.find_tpl.return_value=(seen,None,0)
            assert meter.poll(frame)==event, second
    assert db.report("A")==[(label,3,2,2,30,50,35,100,70)]
    db.save("B",label,30,a,b)
    db.save("A","Địa ngục 2-9",60,b,c)
    assert len(Dataset(path).history("A"))==4
    assert len(db.report("B"))==1 and len(db.report("A"))==2
    assert db.latest("A",label)==(label,30,None,None)
    assert not db.history("C")
    meter.reader.close = Mock()
    meter.reader.sample = Mock(side_effect=[a,b,c,None,a])
    with patch("tbh_v1_1.farm_meter.time.monotonic") as clock:
        clock.return_value = 1000
        meter.begin("Test")
        engine.find_tpl.return_value=(False,None,0)
        clock.return_value = 1299
        assert not meter.poll(frame) and not meter.refreshed
        clock.return_value = 1300
        assert not meter.poll(frame) and meter.refreshed
        assert meter.snapshot[3]==(10,10) and meter.started==1000
        assert db.latest("A","Test") is None
        clock.return_value = 1600
        engine.find_tpl.return_value=(True,None,1)
        assert meter.poll(frame)
        assert meter.snapshot[3]==(10,7)
        assert db.latest("A","Test")==("Test",600,100,70)
        assert meter.reader.sample.call_count==3
        clock.return_value = 1900
        engine.find_tpl.return_value=(False,None,0)
        assert not meter.poll(frame) and meter.snapshot[0]==1600
        assert meter.reader.close.call_count==4
        clock.return_value = 1920
        engine.find_tpl.return_value=(True,None,1)
        assert meter.poll(frame)
        assert db.latest("A","Test")==("Test",320,None,-70)
        assert meter.reader.close.call_count==5


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp)/"rounds.db")
    print("Farm tests OK")
