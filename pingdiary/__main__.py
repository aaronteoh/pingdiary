"""pingdiary. Run from the repo folder:

  python3 -m pingdiary check           is everything set up, and what am I connected to?
  python3 -m pingdiary test            one speed test now (saved)
  python3 -m pingdiary run             run the logger in this window (Ctrl-C to stop)
  python3 -m pingdiary speedtests      networks that get speed tests (on [NAME] / off [NAME])
  python3 -m pingdiary report [DAYS]   summary of the last DAYS days (default 7)
  python3 -m pingdiary dashboard       open the charts page in your browser
  python3 -m pingdiary install         run the logger in the background, from login on
  python3 -m pingdiary uninstall       stop the background logger (data is kept)
"""
import json
import statistics
import sys
import time
from pathlib import Path

from pingdiary import __version__, config, connection, daemon, dashboard, launchagent, networks, speedtest
from pingdiary.store import DB_PATH, Store


def check():
    cfg = config.load_config()
    print(f"Version: {__version__}")
    print(f"Config:  {config.CONFIG_PATH}" + ("" if config.CONFIG_PATH.exists() else " (none, using defaults)"))

    snap = connection.snapshot()
    w = snap.get("wifi") or {}
    line = f"Now on:  {snap['kind']} ({snap['default_interface']})"
    if w:
        line += f", {w.get('band')} channel {w.get('channel')}, {w.get('rssi_dbm')} dBm"
    print(line + (f", router {snap['router_mac']}" if snap["router_mac"] else ""))

    licence = Path.home() / "Library/Preferences/com.ookla.speedtest-cli/speedtest-cli.json"
    ookla = speedtest.ookla_path()
    print("Tester:  " + (f"Ookla ({'licence accepted' if licence.exists() else 'run `speedtest` once to accept its licence'})"
                         if ookla else "Apple networkQuality (Ookla not installed)"))

    print("Speed:   " + speed_status(cfg, snap))
    print("Logger:  " + ("running in the background" if launchagent.is_installed() else "not installed"))
    print(f"Data:    {DB_PATH}" + ("" if DB_PATH.exists() else " (nothing yet)"))


def speed_status(cfg, snap):
    if daemon.scheduled_ok(cfg, snap):
        name = cfg["router_names"].get(snap["router_mac"])
        return f"tests on this network{f' ({name})' if name else ''} every {cfg['test_every_hours']} h when you're away ({connection.DATA_NOTE})"
    if not connection.speedtest_allowed(snap) or not snap["router_mac"]:
        return "no scheduled tests on this connection"
    return f"ping only on this network. To test it too ({connection.DATA_NOTE}), run `speedtests on`"


def speedtests(action="list", *words):
    text = " ".join(words).strip()
    snap = connection.snapshot(with_wifi_details=False)
    here = snap["router_mac"] if connection.speedtest_allowed(snap) else None
    if action == "on":
        if not here:
            sys.exit("Can't add this connection: offline, mobile data, or the router can't be read (a VPN?).")
        if not networks.add(here, text, time.strftime("%Y-%m-%d %H:%M")):
            print(f"Already on for this network ({here}). Nothing changed.")
        else:
            print(f"Speed tests on for {text or here} ({connection.DATA_NOTE}).\n"
                  "No restart needed. The next one runs when due, once you're away from the Mac.")
    elif action == "off":
        key = text or snap["router_mac"]
        gone = networks.remove(key) if key else []
        if not gone:
            print(f"{key or 'This connection'} is not in the list. Nothing changed.")
        for r in gone:
            print(f"Speed tests off for {r.get('name') or r['id']}. To put it back, connect to it and run "
                  f"`speedtests on {r.get('name', '')}`".rstrip() + ", or add this to "
                  f'"speedtest_routers" in {config.CONFIG_PATH}:\n  {json.dumps(r)}')
    elif action == "list" and not text:
        listed = networks.records()
        for r in listed:
            print(f"  {r.get('name') or '(no name)':<20} {r['id']}  {'added ' + r['added'] if r.get('added') else ''}"
                  + ("  <- you're on this one" if r["id"].lower() == here else ""))
        if not listed:
            print("No networks listed: pings only. Run `speedtests on` while connected to one.")
    else:
        sys.exit(__doc__)


def test():
    print(f"Note: {connection.DATA_NOTE}. Testing now...")
    daemon.speed_test(config.load_config(), Store(), "manual")


def report(days="7"):
    if not DB_PATH.exists():
        sys.exit("Nothing logged yet.")
    since = time.time() - float(days) * 86400
    db = Store().db

    # Grouped by connection: type, band, router.
    rows = db.execute("SELECT kind || coalesce(' ' || band, '') || coalesce(' ' || router_mac, ''), down_mbps, up_mbps, ping_ms FROM speedtests "
                      "WHERE ts >= ? AND error IS NULL AND ping_ms IS NOT NULL", (since,)).fetchall()
    # Someone else using the line shows up as a high ping before the test starts.
    # Tests with ping > 2x the usual AND > usual + 10 ms are counted as "busy" and left out.
    usual = statistics.median(r[3] for r in rows) if rows else 0
    busy_limit = max(2 * usual, usual + 10)
    print(f"Last {days} day(s). Usual ping {usual:.1f} ms; tests above {busy_limit:.0f} ms "
          "count as 'line busy' and are left out of the medians.\n")
    print("Speed tests (median)            tests  busy  down Mbps  up Mbps  ping ms")
    groups = {}
    for key, *vals in rows:
        groups.setdefault(key, []).append(vals)
    for key, vals in sorted(groups.items()):
        clean = [v for v in vals if v[2] <= busy_limit]
        med = [statistics.median(col) for col in zip(*clean)] if clean else [0, 0, 0]
        print(f"  {key[:30]:<30} {len(vals):>5} {len(vals) - len(clean):>5} "
              f"{med[0]:>10.0f} {med[1]:>8.0f} {med[2]:>8.1f}")

    # A minute is "internet down" when every internet ping that minute was lost.
    minutes = {}
    for ts, recv in db.execute("SELECT ts, received FROM pings WHERE ts >= ? AND target_role = 'internet'", (since,)):
        minutes.setdefault(int(ts // 60), []).append(recv > 0)
    down = sum(1 for got in minutes.values() if not any(got))
    print(f"\nMinutes logged: {len(minutes)}, internet down: {down}")
    vpn, dns = db.execute("SELECT count(DISTINCT CASE WHEN vpn THEN CAST(ts / 60 AS INTEGER) END), "
                          "count(CASE WHEN target_role = 'dns' AND received = 0 THEN 1 END) FROM pings WHERE ts >= ?",
                          (since,)).fetchone()
    print(f"Through a VPN: {vpn} min. Failed DNS lookups: {dns}.")

    events = db.execute("SELECT type, count(*) FROM events WHERE ts >= ? GROUP BY type", (since,)).fetchall()
    print("Events: " + (", ".join(f"{t} {n}" for t, n in events) or "none"))


def open_dashboard():
    if not DB_PATH.exists():
        sys.exit("Nothing logged yet.")
    Store().close()  # brings an older database up to date
    page = dashboard.export()
    print(f"Dashboard: {page}\n(The background logger refreshes its data every minute; bookmark it.)")
    connection.run(["open", str(page)])


COMMANDS = {"check": check, "test": test, "dashboard": open_dashboard, "run": daemon.run, "report": report, "speedtests": speedtests,
            "install": launchagent.install, "uninstall": launchagent.uninstall}
ARGS = {"report": (0, 1), "speedtests": (0, 99)}  # (min, max) extra arguments; others take none


def main():
    cmd, *args = sys.argv[1:] or ["help"]
    lo, hi = ARGS.get(cmd, (0, 0))
    if cmd not in COMMANDS or not lo <= len(args) <= hi:
        sys.exit(__doc__)
    try:
        COMMANDS[cmd](*args)
    except (config.ConfigError, RuntimeError) as e:
        sys.exit(f"Error: {e}")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
