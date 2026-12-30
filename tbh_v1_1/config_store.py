# TBH Auto — Configuration Persistence & Resource Paths

import json
import os
from pathlib import Path
import sys
from .constants import CONFIG_FILE_NAME


DEFAULT_CONFIG = {
    "hotkey": "F4",
    "auto_claim_blue": True,
    "auto_claim_brown": True,
    "auto_stash_enabled": True,
    "stash_routing_mode": "force_non_dlc",
    "farm_profile": "Mặc định",
    "manual_map": "",
    "measure_rounds": True,
    "material_stash_tab": 1,
    "equip_stash_tabs": "2,3,4,5",
    "hidden_ui_stash_chest_threshold": 14,
    "auto_craft_periodic": True,
    "craft_interval_sec": 300,
    "auto_craft_equip": True,
    "auto_craft_materials": False,
    "auto_hide_game_ui": True,
    "map_farming_enabled": False,
    "map_advance_mode": "clear_or_blue",
    "map_no_blue_clear_limit": 2,
    "map_timer_sec": 180,
    "map_loop_sequence": True,
    "map_repeat_on_blue": False,
    "map_sequence": [
        {"difficulty": "normal", "level": "1-1"},
        {"difficulty": "normal", "level": "1-2"},
    ],
    "ui_scale_mode": "auto",
    "auto_minimize_on_start": False,
    "always_on_top": False,
}


def app_dir() -> Path:
    """Directory containing the running .exe or root launcher script."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_path(rel_path: str) -> Path:
    """Resolve bundled PyInstaller _MEIPASS assets or local workspace assets."""
    if rel_path.startswith("templates/levels/"):
        custom = app_dir() / "learned_levels" / Path(rel_path).name
        if custom.is_file():
            return custom
    if hasattr(sys, "_MEIPASS"):
        p = Path(sys._MEIPASS) / rel_path
        if p.exists():
            return p
    return app_dir() / rel_path


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    cfg["map_sequence"] = [dict(x) for x in DEFAULT_CONFIG["map_sequence"]]
    p = user_config()
    if not p.is_file():
        p = app_dir() / CONFIG_FILE_NAME
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update(data)
                if data.get("stash_routing_mode") != "has_dlc":
                    cfg["stash_routing_mode"] = "force_non_dlc"
                cfg.pop("smart_material_routing", None)
        except Exception:
            pass
    return cfg


def user_config():
    return Path(os.environ.get("LOCALAPPDATA",Path.home())) / "TBH_Auto" / CONFIG_FILE_NAME


def save_config(cfg: dict):
    p = user_config()
    p.parent.mkdir(parents=True,exist_ok=True)
    try:
        p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
