"""The networks that get scheduled speed tests: `speedtest_routers` in the config file, edited
by `speedtests on/off`. A record is {"id": router MAC, "name": ..., "added": ...}. Only `id` is
used by the logger; the rest is for the reader. A bare id (typed by hand) works too.
"""
import json
import os

from pingdiary import config


def _read():
    config.load_config()  # never rewrite a file we can't understand
    return json.loads(config.CONFIG_PATH.read_text()) if config.CONFIG_PATH.exists() else {}


def _write(cfg):
    path = config.CONFIG_PATH.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2) + "\n")
    if path.exists():
        os.chmod(tmp, path.stat().st_mode)
    os.replace(tmp, path)  # the logger never reads a half-written file


def record(entry):
    return {"id": entry} if isinstance(entry, str) else entry


def records():
    return [record(e) for e in _read().get("speedtest_routers", [])]


def add(mac, name, added):
    """Add a network. False (and no change at all) if it is already listed."""
    cfg = _read()
    entries = cfg.get("speedtest_routers", [])
    if any(record(e)["id"].lower() == mac.lower() for e in entries):
        return False
    new = {"id": mac.lower(), **({"name": name} if name else {}), "added": added}
    cfg["speedtest_routers"] = entries + [new]
    _write(cfg)
    return True


def remove(key):
    """Remove by router id or by name. Returns the records removed."""
    cfg = _read()
    entries = cfg.get("speedtest_routers", [])
    hit = lambda e: key.lower() in (record(e)["id"].lower(), str(record(e).get("name", "")).lower())
    gone = [record(e) for e in entries if hit(e)]
    if gone:
        cfg["speedtest_routers"] = [e for e in entries if not hit(e)]
        _write(cfg)
    return gone
