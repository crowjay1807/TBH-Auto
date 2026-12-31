import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import wiki as w


class WikiTests(unittest.TestCase):
    def test_time(self):
        self.assertEqual(w.seconds("4:40"),280)
        self.assertEqual(w.seconds("13,5"),13.5)
        for bad in ("0","-2","1:60","nan","inf"):
            with self.assertRaises(ValueError):
                w.seconds(bad)

    def test_rank(self):
        rows=[dict(key=n,act=1,stageNo=n,difficulty="NORMAL",totalHP=hp,waves=waves,
                   expectedEXP=xp,level=1,expectedGold=gold)
              for n,hp,waves,xp,gold in [(1,100,1,10,60),(2,400,2,75,10),
                                         (3,1000,3,90,20),(4,1200,3,9999,30)]]
        ranks,dps,wave=w.optimize(rows,{1:2,3:13},rows[2],1,20,False)
        self.assertAlmostEqual(dps,100)
        self.assertAlmostEqual(wave,1)
        self.assertEqual([r[0]["key"] for r in ranks],[2,3,1])
        self.assertAlmostEqual(ranks[0][2],54000)
        self.assertEqual(w.optimize(rows,{1:2,2:6,3:13},rows[2],1,0,True)[0][0][0]["key"],1)
        self.assertEqual(w.level_factor(42,42),1)
        self.assertLess(w.level_factor(42,1),.1)

    def test_save(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path,"home",return_value=Path(tmp)):
            folder=Path(tmp)/"AppData/LocalLow/TesseractStudio/TaskbarHero"
            folder.mkdir(parents=True)
            self.assertIn("Không thấy",w.latest_save())
            a=folder/"SaveFile_Live.es3"
            b=folder/"SaveFile_Live_1.es3.bak"
            for file,stamp in ((a,1000),(b,2000)):
                file.write_bytes(b"test")
                os.utime(file,(stamp,stamp))
            self.assertIn(b.name,w.latest_save())
            os.utime(a,(3000,3000))
            self.assertIn(a.name,w.latest_save())
            self.assertEqual(a.read_bytes(),b"test")

    def test_drop_rates(self):
        stage=dict(diff="NORMAL",act=1,no=8,rate=400)
        entries=[dict(via="boss",pct=dict(base=1.0663,both=.8919),stages=[stage]),
                 dict(via="monster",pct=.5,stages=[dict(stage,rate=30)])]
        rates=w.drop_rates(entries,"base")
        key=("Thường 1-8","Rương boss")
        self.assertAlmostEqual(rates[key][2],.42652)
        self.assertAlmostEqual(rates["Thường 1-8","Rương quái"][2],.015)
        self.assertAlmostEqual(w.drop_rates(entries,"both")[key][2],.35676)
        self.assertNotIn(key,w.drop_rates(entries,"hunter"))
        self.assertFalse(w.drop_rates([dict(via="boss",pct=None,stages=[stage])],"base"))

    def test_materials(self):
        tables={"grades":[{"GRADE":"COMMON"},{"GRADE":"RARE"}],
                "t/materials":[{"MATERIALTYPE":"CRAFTING","ItemKey":i} for i in (10,11)],
                "items":[dict(id=10,grade="RARE",name=None),
                         dict(id=11,grade="COMMON",name={"vi-VN":"Hồng ngọc"})]}
        with patch.object(w,"table",side_effect=tables.get):
            items=w.materials()
            self.assertEqual([r["id"] for r in items],[11,10])
            self.assertEqual(w.plain(w.vi(items[0]["name"])),"hong ngoc")
            self.assertIn("#10",w.vi(items[1]["name"]))


if __name__=="__main__":
    unittest.main()
