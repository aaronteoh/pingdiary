"""User settings: ~/.config/pingdiary/config.json, OUTSIDE the repo, optional
(see config.example.json). Set PINGDIARY_HOME to use a different folder.
"""
import json
import os
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("PINGDIARY_HOME") or Path.home() / ".config" / "pingdiary")
CONFIG_PATH = CONFIG_DIR / "config.json"
# Measurements (SQLite) and the daemon's log. Outside the repo; override with PINGDIARY_DATA.
DATA_DIR = Path(os.environ.get("PINGDIARY_DATA") or Path.home() / "Library" / "Application Support" / "pingdiary")

# Timing settings: config.json may override any of these.
DEFAULTS = {
    "test_every_hours": 2.5,  # speed tests this often (once you're away); 2.5 doesn't divide
                              # 24, so the test times move through the day
    "idle_minutes": 5,      # no keyboard/mouse input for this long = away (or screen locked)
    "ping_targets": ["1.1.1.1", "8.8.8.8"],  # plus the router, pinged once a minute
}


class ConfigError(Exception):
    pass


def load_config():
    """Read and validate config.json. A missing file means all defaults."""
    cfg = {}
    if CONFIG_PATH.exists():
        try:
            cfg = json.loads(CONFIG_PATH.read_text())
        except json.JSONDecodeError as e:
            raise ConfigError(f"{CONFIG_PATH} is not valid JSON: {e}") from None
        if not isinstance(cfg, dict):
            raise ConfigError(f"{CONFIG_PATH} must contain a JSON object")

    servers = cfg.get("speedtest_servers", [])
    if not isinstance(servers, list) or not all(isinstance(s, int) and not isinstance(s, bool) for s in servers):
        raise ConfigError('"speedtest_servers" must be a list of Ookla server ids (numbers), in order of preference')

    routers = cfg.get("speedtest_routers", [])  # scheduled tests run only here; empty = ping only
    entries = [{"id": r} if isinstance(r, str) else r for r in routers] if isinstance(routers, list) else None
    if entries is None or not all(isinstance(e, dict) and isinstance(e.get("id"), str) for e in entries):
        raise ConfigError('"speedtest_routers" must be a list of networks: router MAC addresses, as `check` '
                          'shows them, or {"id": address, "name": ...}')

    out = {"speedtest_servers": servers, "speedtest_routers": [e["id"].lower() for e in entries],
           "router_names": {e["id"].lower(): str(e["name"]) for e in entries if e.get("name")}}
    for key, default in DEFAULTS.items():
        val = cfg.get(key, default)
        if isinstance(default, list):
            ok = isinstance(val, list) and all(isinstance(v, str) for v in val)
        else:
            ok = isinstance(val, (int, float)) and not isinstance(val, bool) and val > 0
        if not ok:
            raise ConfigError(f'"{key}" has an invalid value {val!r} (default {default!r})')
        out[key] = val
    return out

