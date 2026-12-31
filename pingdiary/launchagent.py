"""Run the logger in the background: a launchd agent that starts at login and restarts it
if it crashes. Its output goes to daemon.log in the data folder.

The code is copied to DATA_DIR/app: macOS blocks background jobs from reading ~/Desktop,
~/Documents and ~/Downloads without a permission prompt. Re-run `install` after changing code.
"""
import os
import plistlib
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from pingdiary import config

LABEL = "local.pingdiary"
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
APP_DIR = config.DATA_DIR / "app"
LOG = config.DATA_DIR / "daemon.log"
DOMAIN = f"gui/{os.getuid()}"


def launchctl(*args):
    p = subprocess.run(["launchctl", *args], capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip()


def install():
    cfg = config.load_config()  # refuse to install with a broken config
    src = Path(__file__).resolve().parent
    if APP_DIR.exists():
        shutil.rmtree(APP_DIR)
    shutil.copytree(src, APP_DIR / "pingdiary", ignore=shutil.ignore_patterns("__pycache__"))
    plist = {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, "-m", "pingdiary", "run"],
        "WorkingDirectory": str(APP_DIR),
        "EnvironmentVariables": {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
                                 "PYTHONUNBUFFERED": "1"},
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 60,
        "StandardOutPath": str(LOG),
        "StandardErrorPath": str(LOG),
    }
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    launchctl("bootout", f"{DOMAIN}/{LABEL}")  # replace a running copy, if any
    for _ in range(20):  # bootout finishes in the background; bootstrap fails until it has
        if not is_installed():
            break
        time.sleep(0.5)
    PLIST.write_bytes(plistlib.dumps(plist))
    started = time.time()
    code, out = launchctl("bootstrap", DOMAIN, str(PLIST))
    if code != 0:
        sys.exit(f"launchctl failed: {out}")
    print(f"Installed {PLIST}\nCode copied to {APP_DIR}\nLog: {LOG}")
    print("Waiting for the first ping...", end=" ", flush=True)
    if first_ping_since(started):
        print("logging.")
        if not cfg["speedtest_routers"]:
            print("Ping only: no speed tests until you list a network. `python3 -m pingdiary check` shows how.")
    else:
        lines = LOG.read_text(errors="replace").splitlines()[-10:] if LOG.exists() else []
        sys.exit("nothing logged after 30 s. The end of the log:\n  " + "\n  ".join(lines))


def first_ping_since(t, wait=30):
    """Has the logger stored a ping since time t? Checks for up to `wait` seconds."""
    from pingdiary.store import DB_PATH
    for _ in range(wait):
        time.sleep(1)
        try:
            db = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
            n = db.execute("SELECT COUNT(*) FROM pings WHERE ts >= ?", (t,)).fetchone()[0]
            db.close()
            if n:
                return True
        except sqlite3.Error:
            pass  # no database yet: the logger creates it on start
    return False


def uninstall():
    launchctl("bootout", f"{DOMAIN}/{LABEL}")
    PLIST.unlink(missing_ok=True)
    print(f"Removed the agent. Data kept in {config.DATA_DIR}")


def is_installed():
    return launchctl("print", f"{DOMAIN}/{LABEL}")[0] == 0
