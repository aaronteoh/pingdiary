"""Run the logger in the background: a launchd agent that starts at login and restarts it
if it crashes. Its output goes to daemon.log in the data folder.

The code is copied to DATA_DIR/app: macOS blocks background jobs from reading ~/Desktop,
~/Documents and ~/Downloads without a permission prompt. Re-run `install` after changing code.
"""
import os
import plistlib
import shutil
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
    config.load_config()  # refuse to install with a broken config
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
    code, out = launchctl("bootstrap", DOMAIN, str(PLIST))
    print(f"Installed {PLIST}\nCode copied to {APP_DIR}\nLog: {LOG}" if code == 0 else f"launchctl failed: {out}")


def uninstall():
    launchctl("bootout", f"{DOMAIN}/{LABEL}")
    PLIST.unlink(missing_ok=True)
    print(f"Removed the agent. Data kept in {config.DATA_DIR}")


def is_installed():
    return launchctl("print", f"{DOMAIN}/{LABEL}")[0] == 0
