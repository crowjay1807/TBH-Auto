# TBH Auto — Constants, Geometry Offsets & Presets

import ctypes
from ctypes import wintypes
import os

from . import APP_VERSION as VERSION

APP_VERSION = f"v{VERSION}"
CONFIG_FILE_NAME = "tbh_auto_v1_1_config.json"

SCAN_INTERVAL = 0.025
BOX_COOLDOWN = 0.015
BOX_BURST_CLICKS = 1
BOX_MAX_CHAIN_BURSTS = 3
PANEL_CACHE_SECONDS = 1.0
STASH_CHECK_COOLDOWN = 1.2

BLUE_BOX_THRESHOLD = 0.76
BROWN_BOX_THRESHOLD = 0.75
BLANK_SLOT_THRESHOLD = 0.83
MATERIAL_MATCH_THRESHOLD = 0.70

BASE_SLOT_SIZE = 38.0
BASE_SLOT_PITCH = 40.0
STASH_GRID_OFFSET = (-121.0, 104.0)
STASH_TAB_FIRST_OFFSET = (-127.0, 58.0)
STASH_TAB_PITCH_X = 35.0
HERO_BAG_GRID_OFFSET = (-119.0, 218.0)
CUBE_GRID_OFFSET = (-39.0, 137.0)

PANEL_CLOSE_X_OFFSET = (129.0, 0.0)

# Cube button offsets from CUBE header anchor (806, 257) at 1.0x
CUBE_RETURN_FALLBACK_OFFSET = (-72.0, 223.0)
CUBE_AUTOFILL_FALLBACK_OFFSET = (-64.0, 272.0)
CUBE_DD_ARROW_OFFSET = (3.0, 272.0)
CUBE_DD_OPT_EQUIP_OFFSET = (-51.0, 302.0)
CUBE_DD_OPT_MAT_OFFSET = (-51.0, 334.0)
CUBE_SYNTH_FALLBACK_OFFSET = (95.0, 274.0)

# Portal offsets from PORTAL header anchor (806, 257) at 1.0x
PORTAL_DIFF_PILL_OFFSET = (0.0, 47.0)
PORTAL_DIFF_FIRST_ROW_DY = 26.0
PORTAL_DIFF_ROW_STEP_Y = 22.0
PORTAL_CHAPTER_OFFSETS = {
    "chapter_1": (-118.0, 87.0),
    "chapter_2": (-55.0, 87.0),
    "chapter_3": (8.0, 87.0),
}

# Hero bottom dock offsets from HERO header anchor (484, 256) at 1.0x
HERO_DOCK_OFFSETS = {
    "stash": (-122.0, 387.0),
    "cube": (40.0, 387.0),
    "portal": (124.0, 387.0),
}

CREST_REF_DELTAS = {
    "crest_stash": (0.0, 21.0),
    "crest_hero": (0.0, 23.0),
    "crest_cube": (0.0, 25.0),
    "crest_portal": (0.0, 25.0),
}

DIFFICULTY_ORDER = ["normal", "nightmare", "hell", "torment"]
DIFFICULTY_VN = {
    "normal": "Bình thường",
    "nightmare": "Ác mộng",
    "hell": "Địa ngục",
    "torment": "Khổ ải",
}
DIFFICULTY_KEY_FROM_VN = {v: k for k, v in DIFFICULTY_VN.items()}

RECOMMENDED_MAP_PRESET = [
    {"difficulty": "normal", "level": "1-1"},
    {"difficulty": "normal", "level": "1-2"},
]

HOTKEY_VK_MAP = {f"F{i}": 0x70 + i - 1 for i in range(1, 13)}

CAPTUREBLT = 0x40000000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
HOTKEY_ID_TOGGLE = 0x4DF5
MOD_NOREPEAT = 0x4000

USER32 = ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None
KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None
SHCORE = None
if os.name == "nt":
    try:
        SHCORE = ctypes.WinDLL("shcore", use_last_error=True)
    except Exception:
        SHCORE = None


MSG = wintypes.MSG

if USER32 is not None:
    USER32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    USER32.RegisterHotKey.restype = wintypes.BOOL
    USER32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    USER32.UnregisterHotKey.restype = wintypes.BOOL
    USER32.GetMessageW.argtypes = [ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    USER32.GetMessageW.restype = ctypes.c_int
    USER32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    USER32.PostThreadMessageW.restype = wintypes.BOOL

if KERNEL32 is not None:
    KERNEL32.GetCurrentThreadId.argtypes = []
    KERNEL32.GetCurrentThreadId.restype = wintypes.DWORD

TEMPLATE_SPECS = {
    "chest_blue": "templates/general/chest_blue.png",
    "chest_brown": "templates/general/chest_brown.png",
    "anchor_storage": "templates/general/anchor_storage.png",
    "anchor_hero": "templates/general/anchor_hero.png",
    "anchor_map": "templates/general/anchor_map.png",
    "tab_backpack_sort": "templates/craft/tab_backpack_sort.png",
    "stash_sort": "templates/general/stash_sort.png",
    "blank": "templates/general/blank.png",
    "level_dot_white": "templates/general/level_dot_white.png",
    "level_dot_green": "templates/general/level_dot_green.png",
    "round_done": "templates/v1_1/round_done.png",
    "anchor_cube": "templates/craft/anchor_cube.png",
    "crest_stash": "templates/craft/crest_stash.png",
    "crest_hero": "templates/craft/crest_hero.png",
    "crest_cube": "templates/craft/crest_cube.png",
    "btn_bag_to_stash": "templates/craft/btn_bag_to_stash.png",
    "btn_cube_autofill": "templates/craft/btn_cube_autofill.png",
    "btn_cube_return": "templates/craft/btn_cube_return.png",
    "btn_cube_synth_disabled": "templates/craft/btn_cube_synth_disabled.png",
    "btn_cube_synth_enabled": "templates/craft/btn_cube_synth_enabled.png",
    "btn_cube_source_bag_only": "templates/craft/btn_cube_source_bag_only.png",
    "btn_cube_source_both": "templates/craft/btn_cube_source_both.png",
    "tab_stash_plus": "templates/craft/tab_stash_plus.png",
    "dock_stash": "templates/craft/dock_stash.png",
    "dock_cube": "templates/craft/dock_cube.png",
    "btn_panel_close": "templates/v1_1/btn_panel_close.png",
    "btn_ui_hide": "templates/v1_1/btn_ui_hide.png",
    "btn_ui_hide_ctx": "templates/v1_1/btn_ui_hide_ctx.png",
    "btn_ui_show": "templates/v1_1/btn_ui_show.png",
    "btn_ui_show_ctx": "templates/v1_1/btn_ui_show_ctx.png",
    "crest_portal": "templates/v1_1/crest_portal.png",
    "dock_portal": "templates/v1_1/dock_portal.png",
    "cube_dd_arrow": "templates/v1_1/cube_dd_arrow.png",
    "cube_opt_equip": "templates/v1_1/cube_opt_equip.png",
    "cube_opt_material": "templates/v1_1/cube_opt_material.png",
    "cube_icon_equip": "templates/v1_1/cube_icon_equip.png",
    "cube_icon_material": "templates/v1_1/cube_icon_material.png",
    "vn_anchor_normal": "templates/v1_1/vn_anchor_normal.png",
    "vn_anchor_nightmare": "templates/v1_1/vn_anchor_nightmare.png",
    "vn_tab_normal": "templates/v1_1/vn_tab_normal.png",
    "vn_tab_nightmare": "templates/v1_1/vn_tab_nightmare.png",
    "skull_normal": "templates/v1_1/skull_normal.png",
    "skull_nightmare": "templates/v1_1/skull_nightmare.png",
    "skull_hell": "templates/v1_1/skull_hell.png",
    "skull_torment": "templates/v1_1/skull_torment.png",
}

for _ch in range(1, 4):
    for _st in range(1, 11):
        TEMPLATE_SPECS[f"level_{_ch}_{_st}"] = f"templates/levels/level_{_ch}_{_st}.png"
