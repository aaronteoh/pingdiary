"""A DNS check each minute, and minutes through a VPN labelled and kept out of ISP evidence."""
import json
import sqlite3
from pathlib import Path
from unittest import mock

from pingdiary import connection, daemon, dashboard
from pingdiary.store import Store
from tests.helpers import HOME, T0, DbCase, run_page


class Recording(DbCase):
    def dns(self, n, ok):
        self.db.ping({"ts": T0 + 60 * n + 1, "kind": "wifi", "router_mac": HOME, "target": "dns",
                      "target_role": "dns", "sent": 1, "received": int(ok), "rtt_avg_ms": 5.0 if ok else None})

    def test_dns_failure_is_counted_but_is_not_an_outage_or_a_ping(self):
        for n in range(3):
            self.minute(n)
            self.dns(n, ok=n != 1)
        h = dashboard.build_history(self.path, now=T0 + 7200)["hours"]
        self.assertEqual((h["down"], h["dnsfail"], h["ping"], h["loss"]), ([0], [1], [10.0], [0]))

    def test_dns_answers(self):
        for out, want in [(";; status: NOERROR, id: 1\n;; Query time: 8 msec", (True, 8.0)),
                          (";; status: SERVFAIL, id: 1\n;; Query time: 8 msec", (False, None)),
                          (";; connection timed out; no servers could be reached", (False, None))]:
            self.assertEqual(daemon.dns_result(out), want)

    def test_vpn_is_read_from_the_route_the_pings_take(self):
        for iface, want in [("utun4", True), ("ipsec0", True), ("ppp0", True), ("en0", False)]:
            with mock.patch.object(connection, "run", return_value=(0, f"  interface: {iface}\n", "")):
                self.assertEqual(connection.on_vpn(), want, iface)

    def test_no_scheduled_test_through_a_vpn(self):
        s = {"kind": "wifi", "router_mac": HOME, "wifi": {}, "vpn": True}
        self.assertFalse(daemon.scheduled_ok({"speedtest_routers": [HOME]}, s))

    def test_an_older_database_gains_the_new_column(self):
        old = Path(str(self.path) + "old")
        db = sqlite3.connect(old)
        db.executescript("CREATE TABLE pings (ts REAL); CREATE TABLE speedtests (ts REAL)")
        db.close()
        s = Store(old)
        for table in ("pings", "speedtests"):
            self.assertIn("vpn", [r[1] for r in s.db.execute(f"PRAGMA table_info({table})")])
        s.close()


class Evidence(DbCase):
    def test_vpn_minutes_stay_out_of_the_isp_report(self):
        for n in range(10):
            self.minute(n, vpn=0)
        for n in range(10, 30):
            self.minute(n, down=True, vpn=1)
        data = json.dumps({"Hs": dashboard.build_history(self.path, now=T0 + 7200),
                           "R": dashboard.build_recent(self.path, now=T0 + 7200)})
        for history in ("d.Hs", "null"):
            got = run_page(f"""const d={data}; sources.mine={{R:d.R, Hs:{history}}}; state.step="hour"; state.range="All";
                const see = noVpn => {{ state.noVpn=noVpn; const v=view();
                  return [sum(v.col("measured")), sum(v.col("down")), sum(v.col("vpn")), v.outages.length, v.vpnLeftOut]; }};
                console.log(JSON.stringify([see(false), see(true)]))""")
            self.assertEqual(got, [[30, 20, 20, 1, 0], [10, 0, 0, 0, 20]], history)
