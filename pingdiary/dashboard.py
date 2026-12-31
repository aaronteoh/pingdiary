"""The dashboard: a page you open straight from disk - no web server, nothing sent anywhere.

Browsers won't let a page opened from disk read a database or a JSON file, but they will load
a .js file next to it (and load it again to refresh). So the logger writes, into
DATA_DIR/dashboard/ next to the page (index.html + vendor/, copied from pingdiary/web):

  recent.js   every minute: the last 7 days - one record per logged minute, speed tests and
              sleep periods. Always 7 days, so the cost never grows.
  history.js  every hour: all time - one record per logged hour, speed tests, sleep periods
              and outages. Old hours never change, so once an hour is enough.

The page groups these itself (15 minutes from minutes, days from hours) and fills the newest
hours from the minute records, so every view is at most a minute old.
"""
import json
import os
import shutil
import sqlite3
import statistics
import time
from pathlib import Path

from pingdiary import config
from pingdiary.store import DB_PATH

WEB_SRC = Path(__file__).resolve().parent / "web"
OUT_DIR = config.DATA_DIR / "dashboard"
RECENT_DAYS = 7
CONNS = ["Wi-Fi 5 GHz", "Wi-Fi 2.4 GHz", "Ethernet", "Wi-Fi 6 GHz", "iPhone hotspot", "iPhone USB",
         "Wi-Fi", "Other", "Offline"]
TEST_COLS = ["ts", "kind", "band", "channel", "width", "rssi_dbm", "noise_dbm", "tx_rate_mbps",
             "router_mac", "tester", "server_name", "isp", "public_ip", "down_mbps", "up_mbps",
             "ping_ms", "jitter_ms", "loaded_ping_down_ms", "loaded_ping_up_ms", "packet_loss",
             "bytes_total", "result_url", "error", "slot_role", "vpn"]


def connection_name(kind, band):
    if kind == "wifi":
        return {"5GHz": "Wi-Fi 5 GHz", "2GHz": "Wi-Fi 2.4 GHz", "6GHz": "Wi-Fi 6 GHz"}.get(band, "Wi-Fi")
    return {"ethernet": "Ethernet", "iphone_hotspot": "iPhone hotspot", "iphone_usb": "iPhone USB",
            "offline": "Offline"}.get(kind, "Other")


def minutes(db, since=0):
    """One record per logged minute: (t, down, loss %, internet ms, router ms, signal dBm, conn, net,
    through a VPN, DNS failed while the internet answered).
    "down" = every internet ping that minute was lost. Loss is that of the better internet target,
    so one provider (Cloudflare or Google) having trouble doesn't look like trouble on your line.
    Minutes not logged are absent. A minute without a router (e.g. Wi-Fi dropped) counts as the
    network before it."""
    rows = db.execute(
        "SELECT CAST(ts / 60 AS INTEGER) * 60 AS m, target_role, SUM(sent), SUM(received), AVG(rtt_avg_ms), "
        "MAX(rssi_dbm), MAX(kind), MAX(band), MAX(router_mac), MAX(vpn) FROM pings WHERE ts >= ? "
        "GROUP BY m, target ORDER BY m", (since,))
    out, cur, net = [], None, None
    for m, role, sent, recv, rtt, rssi, kind, band, mac, vpn in rows:
        if cur is None or cur["t"] != m:
            if cur and cur["targets"]:
                out.append(_record(cur))
            cur = {"t": m, "targets": [], "router": None, "rssi": None, "conn": None, "net": net, "vpn": 0, "dns": 0}
        net = cur["net"] = mac or cur["net"]  # the network = its router's hardware (MAC) address
        cur["vpn"] = max(cur["vpn"], vpn or 0)
        if role == "dns":
            cur["dns"] = int(not recv)
        elif role == "router":
            cur["router"] = rtt
        elif sent:
            cur["targets"].append((sent, recv or 0, rtt))
        cur["rssi"] = rssi if rssi is not None else cur["rssi"]
        cur["conn"] = connection_name(kind, band)
    if cur and cur["targets"]:
        out.append(_record(cur))
    return out


def _record(c):
    r1 = lambda x: None if x is None else round(x, 1)
    ts = c["targets"]
    rtts = [rtt for _, _, rtt in ts if rtt is not None]
    down = 0 if any(recv for _, recv, _ in ts) else 1
    return (c["t"], down, round(min(100 * (s - r) / s for s, r, _ in ts), 1),
            r1(statistics.fmean(rtts) if rtts else None), r1(c["router"]), c["rssi"], CONNS.index(c["conn"]), c["net"],
            c["vpn"], c["dns"] and 1 - down)


def _columns(records, names):
    return {n: [r[i] for r in records] for i, n in enumerate(names)}


def hours(mins, tz):
    """Group minute records into local clock hours, one record per network (and VPN or not), so an hour split between
    home and a cafe never credits one with the other's outage. Measured and down minutes (total),
    loss (average), ping and router (median), ping p95, signal (median), connection (most common)."""
    groups = {}
    for r in mins:
        groups.setdefault(((r[0] + tz) // 3600 * 3600 - tz, r[7], r[8]), []).append(r)
    out = []
    for key in sorted(groups, key=lambda k: (k[0], groups[k][0][0])):  # by hour, then first seen
        t, g = key[0], groups[key]
        ping = sorted(r[3] for r in g if r[3] is not None)
        router = [r[4] for r in g if r[4] is not None]
        rssi = [r[5] for r in g if r[5] is not None]
        out.append((t, len(g), sum(r[1] for r in g), round(statistics.fmean(r[2] for r in g), 2),
                    round(statistics.median(ping), 1) if ping else None,
                    ping[min(len(ping) - 1, int(0.95 * len(ping)))] if ping else None,
                    round(statistics.median(router), 1) if router else None,
                    round(statistics.median(rssi)) if rssi else None,
                    statistics.mode(r[6] for r in g), key[1], sum(r[8] for r in g), sum(r[9] for r in g)))
    return out


def outages(mins):
    """Runs of consecutive "down" minutes: [[start, minutes, network, minutes the router answered, VPN], ...].
    The router answering while the internet didn't suggests trouble beyond the local link."""
    out, run = [], None
    for r in mins:
        if not r[1]:
            run = None
            continue
        # one missing minute doesn't split a run; a change of network or VPN does
        if not (run and run[2] == r[7] and run[4] == r[8] and r[0] - (run[0] + 60 * run[1]) <= 60):
            run = [r[0], 0, r[7], 0, r[8]]
            out.append(run)
        run[1] += 1
        run[3] += r[4] is not None
    return out


def _open(db_path):
    return sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)


def _tests(db, since):
    tests = [dict(zip(TEST_COLS, r)) for r in
             db.execute(f"SELECT {', '.join(TEST_COLS)} FROM speedtests WHERE ts >= ? ORDER BY ts", (since,))]
    for t in tests:
        t["ts"] = round(t["ts"])
        t["conn"] = connection_name(t["kind"], t["band"])
        t["net"] = t.pop("router_mac")
    return tests


def _sleeps(db, since):
    """[[from, to], ...] for each time the Mac slept (seen by the logger as a gap on waking)."""
    out = []
    for (detail,) in db.execute("SELECT detail FROM events WHERE type = 'sleep_gap' AND ts >= ? ORDER BY ts", (since,)):
        d = json.loads(detail)
        out.append([round(d["from"]), round(d["to"])])
    return out


def build_recent(db_path=DB_PATH, now=None, names=None):
    now = int(now or time.time())
    since = now - RECENT_DAYS * 86400
    db = _open(db_path)
    try:
        first = db.execute("SELECT MIN(ts) FROM pings").fetchone()[0]
        return {"generated": now, "first": int(first or now), "since": since, "conns": CONNS, "names": names or {},
                "minutes": _columns(minutes(db, since), ["t", "down", "loss", "ping", "router", "rssi", "conn", "net", "vpn", "dnsfail"]),
                "tests": _tests(db, since), "sleeps": _sleeps(db, since)}
    finally:
        db.close()


def build_history(db_path=DB_PATH, now=None):
    now = int(now or time.time())
    db = _open(db_path)
    try:
        mins = minutes(db)
        hrs = hours(mins, time.localtime(now).tm_gmtoff)
        while hrs and hrs[-1][0] + 3600 > now:  # this hour isn't over: the page builds it from minutes
            hrs.pop()
        return {"generated": now, "conns": CONNS,
                "hours": _columns(hrs, ["t", "measured", "down", "loss", "ping", "p95", "router", "rssi", "conn", "net", "vpn", "dnsfail"]),
                "outages": outages(mins), "tests": _tests(db, 0), "sleeps": _sleeps(db, 0)}
    finally:
        db.close()


def _write(path, var, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(f"window.{var}={json.dumps(data, separators=(',', ':'))};\n")
    os.replace(tmp, path)  # the page never sees a half-written file


def export(db_path=DB_PATH, out_dir=OUT_DIR, history=True):
    """Write the page and fresh data into out_dir (history.js too, unless history=False and it
    already exists). Returns the page's path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if history or not (out_dir / "index.html").exists():  # the page itself: refreshed hourly is plenty
        shutil.copytree(WEB_SRC, out_dir, dirs_exist_ok=True)
    try:
        names = config.load_config()["router_names"]
    except config.ConfigError:
        names = {}
    _write(out_dir / "recent.js", "PINGDIARY_RECENT", build_recent(db_path, names=names))
    if history or not (out_dir / "history.js").exists():
        _write(out_dir / "history.js", "PINGDIARY_HISTORY", build_history(db_path))
    return out_dir / "index.html"
