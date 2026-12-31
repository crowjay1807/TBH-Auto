import unittest
from unittest.mock import Mock
from .calibration import benchmark, identify, MeasurementError, result_line
from .panel_manager import PanelManager
from .cube_crafter import CubeCrafter


class AutoTests(unittest.TestCase):
    def setUp(self):
        self.stages=[dict(label=f"{act}-{number}",key=i,act=act,stageNo=number,difficulty=diff)
                     for i,(diff,act,number) in enumerate([("NORMAL",1,1),("NIGHTMARE",3,4),
                                                        ("NIGHTMARE",3,5),("NIGHTMARE",3,6)])]

    def test_notice(self):
        text="Đã hoàn thành Màn 2-2. (170s)"
        self.assertEqual(result_line(text,"2-2"),170)
        self.assertIsNone(result_line(text,"1-1"))
        self.assertIsNone(result_line("Màn 2-2. (170s)","2-2"))
        self.assertEqual(result_line("Bại trận","3-5"),0)
        self.assertIsNone(result_line("Bại trận Màn 3-6","3-5"))

    def test_fallback(self):
        play=Mock(side_effect=[12,0,170])
        top,times=benchmark(self.stages,play,lambda:(1,3,6),Mock())
        self.assertEqual(top["label"],"3-4")
        self.assertEqual(times,{0:12,1:170})
        self.assertEqual([c.args[0]["label"] for c in play.call_args_list],["1-1","3-5","3-4"])

    def test_missing_result_is_not_defeat(self):
        play=Mock(side_effect=[10,None])
        with self.assertRaises(MeasurementError):
            benchmark(self.stages,play,lambda:(1,3,6),Mock())
        self.assertEqual(play.call_count,2)

    def test_portal(self):
        nodes=[dict(no=4,x=.4617,y=.6267),dict(no=5,x=.495,y=.5384),dict(no=6,x=.3883,y=.4826)]
        self.assertEqual(identify([(804,312)],3,{"3":nodes},806),{})
        actual=identify([(795,350),(804,312),(772,288)],3,{"3":nodes},806)
        self.assertEqual(actual[5],(804,312))
        self.assertEqual(max(actual),6)

    def test_sort_when_visible(self):
        engine=Mock()
        engine.stop_event.is_set.return_value=False
        p=PanelManager(engine)
        p.detect_panels=Mock(return_value={"hero":(True,(80,100)),"stash":(True,(400,100))})
        p.bag_sort_button=Mock(return_value=(20,410))
        engine.stash.sort_current_stash.return_value="fresh"
        p.sort_visible("frame")
        engine.stash.sort_current_stash.assert_called_once()
        engine.click.assert_called_once_with("fresh",20,410,post_wait=.15,fast=True,park_away=True)
        engine.click.reset_mock()
        p.bag_sort_button.return_value=None
        p.sort_visible("frame")
        engine.click.assert_not_called()
        p.ensure_hero_visible("frame")
        engine.click.assert_not_called()

    def test_sort_after_merge(self):
        engine=Mock()
        engine.cfg={"max_equip_merges":1}
        engine.stop_event.is_set.return_value=False
        engine.craft_merges_equip=0
        engine._s.side_effect=lambda x,s:x
        engine.scan_grid.return_value=(0,9,0)
        engine.find_tpl.return_value=(True,(1,2),1)
        engine.panels.detect_panels.return_value={"cube":(True,(1,1))}
        craft=CubeCrafter(engine)
        craft.clear_cube_to_empty=Mock(side_effect=lambda img,*a,**kw:img)
        craft.select_autofill_category=Mock(return_value="selected")
        craft.is_synth_button_disabled=Mock(return_value=False)
        craft.wait_for_synthesis_completion=Mock(return_value="done")
        _,count=craft.run_category_synthesis_loop("input",(1,1),"equip")
        self.assertEqual(count,1)
        engine.panels.sort_visible.assert_called_once_with("done",1.0)


if __name__=="__main__":
    unittest.main()
