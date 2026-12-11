"""Is the user away? Speed tests only run then.

Away = (no keyboard/mouse/trackpad input for N minutes OR screen locked)
       AND no app keeping the display awake (video calls, video playback)
       AND the Mac is not busy transferring (a download/upload left running)
       AND the processor is not overloaded (a test would then measure the Mac, not the line).
"""
import os
import re
import time

from pingdiary.connection import run


def idle_seconds():
    _, out, _ = run(["ioreg", "-c", "IOHIDSystem", "-d", "4"])
    m = re.search(r'"HIDIdleTime" = (\d+)', out)
    return int(m.group(1)) / 1e9 if m else None


def display_blockers():
    """Apps holding a display-sleep assertion, e.g. ['zoom.us: ...']."""
    _, out, _ = run(["pmset", "-g", "assertions"])
    hits = []
    for line in out.splitlines():
        m = re.search(r"pid \d+\(([^)]+)\):.*?(PreventUserIdleDisplaySleep|NoDisplaySleep\w*)\s+named:\s+\"([^\"]*)\"", line)
        if m:
            hits.append(f"{m.group(1)}: {m.group(3)}")
    return sorted(set(hits))


def screen_locked():
    """While the lock screen is up, macOS reports loginwindow as the frontmost app."""
    _, asn, _ = run(["lsappinfo", "front"])
    if not asn:
        return False
    _, out, _ = run(["lsappinfo", "info", "-only", "name", asn])
    return '"loginwindow"' in out


BUSY_MBPS = 5  # Mac moving more than this = a transfer is running; email/chat/sync stay below


def traffic_mbps(dev, seconds=10):
    """Average in+out traffic on `dev` over `seconds`, from the interface byte counters."""
    def total():
        _, out, _ = run(["netstat", "-ibn", "-I", dev])
        for line in out.splitlines():
            cols = line.split()
            if len(cols) >= 10 and cols[2].startswith("<Link#"):
                return int(cols[6]) + int(cols[9])  # Ibytes + Obytes
        return None
    a = total()
    time.sleep(seconds)
    b = total()
    return round((b - a) * 8 / seconds / 1e6, 2) if a is not None and b is not None else None


def away(idle_minutes, dev):
    """(is_away, details). Cheap checks first; the 10 s traffic sample only if still needed."""
    idle = idle_seconds()
    locked = screen_locked()
    blockers = display_blockers()
    load = os.getloadavg()[0]  # programs running or waiting for a core, over the last minute
    info = {"idle_s": round(idle) if idle is not None else None, "locked": locked,
            "display_blockers": blockers, "load": round(load, 1), "traffic_mbps": None}
    if not (locked or (idle is not None and idle >= idle_minutes * 60)) or blockers:
        return False, info
    if load > (os.cpu_count() or 1):  # more work than cores: programs queue, the test would too
        return False, info
    info["traffic_mbps"] = traffic_mbps(dev) if dev else None
    return (info["traffic_mbps"] or 0) <= BUSY_MBPS, info
