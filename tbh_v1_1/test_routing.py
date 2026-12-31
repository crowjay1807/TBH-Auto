from unittest.mock import Mock
import numpy as np
from .constants import STASH_TAB_FIRST_OFFSET, STASH_TAB_PITCH_X
from tbh_v1_1.stash_sorter import StashSorter


def check(mode, dlc, blocked=False, cube=False, uncertain=False, single=False):
    e = Mock()
    e.cfg = {"stash_routing_mode":mode}
    e.stop_event.is_set.return_value = False
    e.mat_classifier.count.return_value = 160
    e.stash_runs_count = 0
    e.tpl.return_value = None
    e._s.side_effect = lambda value, scale: round(value * scale)
    img = np.zeros((240,420,3),np.uint8)
    anchor = (180,60)
    colors = ([(60,180,40)] if dlc else []) + [(0,140,230)] * (1 if single else 2)
    for i, color in enumerate(colors):
        x = round(anchor[0]+STASH_TAB_FIRST_OFFSET[0]+i*STASH_TAB_PITCH_X)
        y = round(anchor[1]+STASH_TAB_FIRST_OFFSET[1])
        img[y-14:y+14,x-14:x+14] = color
    p = {"hero":(True,(0,0)), "stash":(True,anchor), "cube":(cube,None)}
    e.panels.ensure_panel.return_value = e.panels.close_cube_if_open.return_value = (img,p)
    e.panels.detect_panels.return_value = p
    e.capture.return_value = img
    e.panels.sort_visible.side_effect = lambda frame,scale: frame
    e.scan_grid.return_value = (1,0,0)
    s = StashSorter(e)
    selected = []
    tabs, _, detected = s.inspect_stash_tabs(img,anchor)
    assert detected == dlc and len(tabs) == (1 if single else 2)
    assert s.inspect_stash_tabs(np.zeros_like(img),anchor)[2] is None
    s.select_stash_tab = lambda a,b,t,c: (img,selected.append(t) is None)
    s.sort_current_stash = lambda *_: img
    s.click_bag_to_stash = Mock(return_value=True)
    mat = [(0,0,(3,4),1,"m")]
    s._scan_bag_materials_and_equips = lambda *_: (uncertain,mat if blocked or not e.click.called else [],[1])
    ok = s.stash_backpack(img,allow_craft=False)
    if ok:
        assert e.panels.sort_visible.call_count == (1 if dlc else 2)
    if blocked or cube or uncertain or single:
        assert not ok and not s.click_bag_to_stash.called
        assert 2 not in selected
    elif dlc:
        assert ok and selected == [1] and not e.click.called and s.click_bag_to_stash.called
    else:
        assert ok and selected == [1,2] and e.click.call_args.kwargs["right_button"]
        assert s.click_bag_to_stash.called


if __name__ == "__main__":
    for mode in ("auto_dlc","has_dlc","force_non_dlc"):
        for dlc in (True,False):
            check(mode,dlc)
    for flag in ("blocked","cube","uncertain","single"):
        check("force_non_dlc",False,**{flag:True})
    check("force_non_dlc", True, cube=True)
    print("11 routing cases OK")
