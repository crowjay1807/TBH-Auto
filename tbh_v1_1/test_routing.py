from unittest.mock import Mock
from tbh_v1_1.stash_sorter import StashSorter


def check(mode, dlc, blocked=False, cube=False, uncertain=False, single=False):
    e = Mock()
    e.cfg = {"stash_routing_mode":mode}
    e.stop_event.is_set.return_value = False
    e.mat_classifier.count.return_value = 160
    e.stash_runs_count = 0
    img = object()
    p = {"hero":(True,(0,0)), "stash":(True,(0,0)), "cube":(cube,None)}
    e.panels.ensure_panel.return_value = e.panels.close_cube_if_open.return_value = (img,p)
    e.panels.detect_panels.return_value = p
    e.capture.return_value = img
    e.scan_grid.return_value = (1,0,0)
    s = StashSorter(e)
    selected = []
    tabs = [(i,(i * 35 + (35 if dlc else 0),1)) for i in range(1, 2 if single else 3)]
    s.inspect_stash_tabs = lambda *_: (tabs,1)
    s.select_stash_tab = lambda a,b,t,c: (img,selected.append(t) is None)
    s.sort_current_stash = lambda *_: img
    s.click_bag_to_stash = Mock(return_value=True)
    mat = [(0,0,(3,4),1,"m")]
    s._scan_bag_materials_and_equips = lambda *_: (uncertain,mat if blocked or not e.click.called else [],[1])
    ok = s.stash_backpack(img,allow_craft=False)
    if blocked or cube or uncertain or single:
        assert not ok and not s.click_bag_to_stash.called
        assert 2 not in selected
    elif mode == "has_dlc":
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
    print("10 routing cases OK")
