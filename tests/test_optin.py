"""Scheduled speed tests use a lot of data, so they run only on networks listed by the user."""
import unittest
from unittest import mock

from pingdiary import connection, daemon
from tests.helpers import CAFE, HOME, DbCase

RESULT = {"tester": "ookla", "down_mbps": 1, "up_mbps": 1, "error": None}


def snap(mac=HOME, kind="wifi", **wifi):
    return {"kind": kind, "router_mac": mac, "default_interface": "en0", "wifi_device": "en0",
            "wifi": {"band": "5GHz", **wifi}}


class OptIn(DbCase):
    def run_test(self, routers, role="scheduled", now=None):
        cfg = {"speedtest_routers": routers, "speedtest_servers": []}
        with mock.patch.object(daemon, "snapshot", return_value=now or snap()), \
                mock.patch.object(daemon.speedtest, "measure", return_value=dict(RESULT)) as measure, \
                mock.patch.object(daemon, "log"):
            daemon.speed_test(cfg, self.db, role)
        return measure.called

    def test_nothing_listed_means_ping_only(self):
        self.assertFalse(self.run_test([]))
        self.assertFalse(daemon.scheduled_ok({"speedtest_routers": []}, snap()))

    def test_only_listed_networks(self):
        self.assertTrue(self.run_test([HOME]))
        self.assertFalse(self.run_test([CAFE]))

    def test_by_hand_runs_without_being_listed(self):
        self.assertTrue(self.run_test([], role="manual"))

    def test_never_on_a_hotspot_even_through_a_vpn(self):
        vpn_over_hotspot = snap(mac=None, kind="other", hotspot=True)
        self.assertFalse(connection.speedtest_allowed(vpn_over_hotspot))
        self.assertFalse(self.run_test([], role="manual", now=vpn_over_hotspot))


if __name__ == "__main__":
    unittest.main()
