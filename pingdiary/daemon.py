"""The logger loop. `python3 -m pingdiary run` (foreground) or `install` (background).

Every minute: ping the router and the internet targets (tells Wi-Fi/LAN trouble apart from
trouble further out) and look one name up (DNS), tagged with the current connection.

Speed tests only run while the user is away (see idle.py), so they never slow down what
you're doing and your own traffic doesn't skew them. When a test is due, the logger waits
until you're away, however long that takes; pings carry on meanwhile.

Every `test_every_hours`: one speed test, only on the networks listed in `speedtest_routers`
(by router MAC); with none listed the logger only pings. Never on an iPhone hotspot/USB
(mobile data). The logger never changes the connection.
Sleep shows up as a `sleep_gap` event, never as an outage.
"""
import signal
import socket
import subprocess
import sys
import time
import re

from pingdiary import config, dashboard, idle, speedtest
from pingdiary.connection import snapshot, speedtest_allowed
from pingdiary.store import Store

TICK = 5           # seconds between loop iterations
SLEEP_GAP = 120    # a tick this late means the Mac was asleep
AWAY_CHECK = 30    # seconds between "is the user away?" checks once a test is due
WAKE_SETTLE = 30   # seconds to wait after waking from sleep before the next ping
HISTORY_EVERY = 3600  # seconds between rewrites of the charts page's all-time data


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


DNS_NAME = "apple.com"  # any name that always exists


def dns_result(out):
    """(answered, milliseconds) from `dig` output."""
    ms = re.search(r"Query time: (\d+) msec", out)
    ok = "status: NOERROR" in out
    return ok, float(ms.group(1)) if ok and ms else None


def ping_all(snap, targets, db):
    """Ping the router and each target 3 times, and look one name up, all in parallel (~3 s).
    dig asks the Mac's DNS server directly, so a cached answer on the Mac can't hide a failure."""
    w = snap.get("wifi") or {}
    router = w.get("gateway") if snap["kind"] in ("wifi", "iphone_hotspot") else snap["default_gateway"]
    jobs = ([(router, "router")] if router else []) + [(t, "internet") for t in targets]
    procs = [(t, role, subprocess.Popen(["ping", "-c", "3", "-t", "5", "-q", t],
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True))
             for t, role in jobs]
    dig = subprocess.Popen(["dig", "+time=2", "+tries=1", DNS_NAME], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, text=True)
    link = {"kind": snap["kind"], "iface": snap["default_interface"], "band": w.get("band"),
            "channel": w.get("channel"), "rssi_dbm": w.get("rssi_dbm"), "router_mac": snap["router_mac"],
            "vpn": int(bool(snap.get("vpn")))}
    for target, role, p in procs:
        try:
            out = p.communicate(timeout=10)[0]
        except subprocess.TimeoutExpired:
            p.kill()
            out = ""
        sent = re.search(r"(\d+) packets transmitted, (\d+) packets received", out)
        rtt = re.search(r"= ([\d.]+)/([\d.]+)/([\d.]+)/", out)
        db.ping({"ts": time.time(), **link,
                 "target": target, "target_role": role,
                 "sent": int(sent.group(1)) if sent else 3, "received": int(sent.group(2)) if sent else 0,
                 "rtt_min_ms": float(rtt.group(1)) if rtt else None,
                 "rtt_avg_ms": float(rtt.group(2)) if rtt else None,
                 "rtt_max_ms": float(rtt.group(3)) if rtt else None})
    try:
        out = dig.communicate(timeout=10)[0]
    except subprocess.TimeoutExpired:
        dig.kill()
        out = ""
    answered, ms = dns_result(out)
    db.ping({"ts": time.time(), **link, "target": "dns", "target_role": "dns",
             "sent": 1, "received": int(answered), "rtt_avg_ms": ms})


def scheduled_ok(cfg, snap):
    """May a scheduled speed test run here? Only on a network the user listed: ping-only is the default."""
    return speedtest_allowed(snap) and not snap.get("vpn") and snap["router_mac"] in cfg["speedtest_routers"]


def speed_test(cfg, db, role):
    """One speed test on the current connection, stored with its link details. Scheduled tests
    run only on `speedtest_routers`; a manual one (`test`) runs anywhere but mobile data."""
    snap = snapshot()  # with Wi-Fi details (~5 s)
    if snap["kind"] == "wifi" and not (snap.get("wifi") or {}).get("band"):
        snap = snapshot()  # reading Wi-Fi details can fail once when the Mac is very busy: try again
    reason = ("mobile data or offline" if not speedtest_allowed(snap)
              else "on a VPN" if role == "scheduled" and snap.get("vpn")
              else "not in speedtest_routers" if role == "scheduled" and not scheduled_ok(cfg, snap) else None)
    if reason:
        db.event("speedtest_skipped", {"reason": reason, "role": role})
        log(f"speed test skipped ({reason})")
        return snap
    w = snap.get("wifi") or {}
    on_wifi = snap["default_interface"] == snap["wifi_device"]
    res = speedtest.measure(snap["default_interface"], cfg["speedtest_servers"])
    row = {"ts": time.time(), "kind": snap["kind"], "iface": snap["default_interface"],
           "slot_role": role, "router_mac": snap["router_mac"], "vpn": int(bool(snap.get("vpn")))}
    if on_wifi:
        row.update({k: w.get(k) for k in ("band", "channel", "width", "rssi_dbm", "noise_dbm", "tx_rate_mbps")})
    row.update({k: res.get(k) for k in speedtest.FIELDS})
    db.speedtest(row)
    log(f"speed test [{role}] {snap['kind']} {w.get('band') or ''}: {res['tester']} "
        f"{res['down_mbps']}/{res['up_mbps']} Mbps {res['error'] or ''}")
    return snap


class ConfigWatch:
    """The settings, re-read when the file changes, so `speedtests on/off` needs no restart.
    A change that can't be read is logged once and the last good settings stay."""

    def __init__(self):
        self.text, self.cfg = self._text(), config.load_config()

    def _text(self):
        try:
            return config.CONFIG_PATH.read_text()
        except OSError:
            return ""

    def get(self):
        text = self._text()
        if text != self.text:
            self.text = text
            try:
                self.cfg = config.load_config()
                log("settings changed: now using them")
            except config.ConfigError as e:
                log(f"settings not changed: {e}")
        return self.cfg


class LinkCache:
    """Connection info for the per-minute pings without running system_profiler (~5 s) every
    minute: the full read is reused while the interface and router stay the same, and
    refreshed every REFRESH seconds (a manual switch between two SSIDs on one router is
    picked up within that time)."""
    REFRESH = 300

    def __init__(self):
        self.key, self.snap, self.at = None, None, 0

    def get(self):
        quick = snapshot(with_wifi_details=False)
        key = (quick["kind"], quick["default_interface"], (quick.get("wifi") or {}).get("gateway_mac"), quick["vpn"])
        if key != self.key or time.time() - self.at > self.REFRESH:
            self.key, self.snap, self.at = key, snapshot(), time.time()
        return self.snap

    def invalidate(self):
        self.key = None


def run():
    try:
        settings = ConfigWatch()
        cfg = settings.cfg
    except config.ConfigError as e:
        sys.exit(f"Config error: {e}")
    db = Store()
    socket.setdefaulttimeout(30)

    def stop(signum, _frame):
        db.event("stop", {"signal": signum})
        log("stopped")
        sys.exit(0)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    db.event("start", cfg)
    log(f"started (speed test every {cfg['test_every_hours']} h when away); data in {config.DATA_DIR}")
    links = LinkCache()
    last_test = db.db.execute("SELECT MAX(ts) FROM speedtests").fetchone()[0] or 0
    # the schedule carries on across restarts; a minute after start if a test is overdue (or none yet)
    test_due = max(time.time() + 60, last_test + cfg["test_every_hours"] * 3600)
    if cfg["speedtest_routers"]:
        log(f"next speed test due {time.strftime('%H:%M', time.localtime(test_due))} (once away, on a listed network)")
    else:
        log("ping only: no network listed in speedtest_routers")
    next_away_check = 0
    next_ping = time.time()
    next_history = 0
    export_dashboard = False
    last_tick = time.time()

    while True:
        now = time.time()
        if now - last_tick > SLEEP_GAP:
            db.event("sleep_gap", {"from": last_tick, "to": now, "minutes": round((now - last_tick) / 60, 1)})
            log(f"woke after {round((now - last_tick) / 60, 1)} min")
            next_ping = now + WAKE_SETTLE  # Wi-Fi is still reconnecting: don't log that as an outage
        last_tick = now
        try:
            cfg = settings.get()
            if now >= next_ping:
                ping_all(links.get(), cfg["ping_targets"], db)
                next_ping = (time.time() // 60 + 1) * 60  # the start of the next clock minute: one ping per minute, no drift
                export_dashboard = True
            if cfg["speedtest_routers"] and now >= test_due and now >= next_away_check:
                next_away_check = now + AWAY_CHECK
                link = links.get()
                is_away, info = (idle.away(cfg["idle_minutes"], link["default_interface"])
                                 if scheduled_ok(cfg, link) else (False, None))
                if is_away:
                    log(f"away ({info}): testing")
                    speed_test(cfg, db, "scheduled")
                    test_due = time.time() + cfg["test_every_hours"] * 3600
                    export_dashboard = True
            if export_dashboard:  # after each ping and test: the open charts page is never > 1 min old
                export_dashboard = False
                history = time.time() >= next_history
                next_history = time.time() + HISTORY_EVERY if history else next_history
                dashboard.export(history=history)
        except Exception as e:  # keep logging whatever happens; record the problem
            db.event("error", {"error": repr(e)})
            log(f"error: {e!r}")
        last_tick = time.time()  # a long step (a speed test) is not sleep
        time.sleep(TICK)

