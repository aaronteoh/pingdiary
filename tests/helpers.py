"""Shared test helpers: a throwaway database, and the charts page's own JavaScript run in Node."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from pingdiary.store import Store

PAGE = Path(__file__).resolve().parent.parent / "pingdiary" / "web" / "index.html"
T0 = 1_785_488_400  # an exact UTC hour
HOME, CAFE = "02:00:00:00:00:01", "02:00:00:00:00:02"


class DbCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.sqlite"
        self.db = Store(self.path)
        self.addCleanup(self.db.close)

    def minute(self, n, net=HOME, down=False, **extra):
        """One logged minute (router and two internet pings), n minutes after T0."""
        for target, role in [("192.0.2.1", "router"), ("1.1.1.1", "internet"), ("8.8.8.8", "internet")]:
            recv = 0 if down and role == "internet" else 3
            self.db.ping({"ts": T0 + 60 * n + 1, "kind": "wifi", "band": "5GHz", "router_mac": net,
                          "target": target, "target_role": role, "sent": 3, "received": recv,
                          "rtt_avg_ms": 10.0 if recv else None, **extra})


def run_page(script):
    """Run `script` after the page's helpers, data model and view code; returns what it prints as JSON."""
    if not shutil.which("node"):
        raise unittest.SkipTest("node is not installed")
    js = PAGE.read_text().split("<script>")[1].split("// ---------- header and filters")[0]
    stubs = ('const location={hash:""}; const getComputedStyle=()=>({getPropertyValue:()=>""});'
             'const document={documentElement:{}, getElementById:()=>null};')
    p = subprocess.run(["node", "-e", f"{stubs}\n{js}\n{script}"], capture_output=True, text=True)
    if p.returncode:
        raise AssertionError(p.stderr)
    return json.loads(p.stdout)
