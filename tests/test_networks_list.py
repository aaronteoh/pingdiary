"""`speedtests on/off`, names for networks, and picking up a changed config without a restart."""
import json
import os
import tempfile
from pathlib import Path
from unittest import mock

from pingdiary import config, daemon, dashboard, networks
from tests.helpers import CAFE, HOME, T0, DbCase


class ListCase(DbCase):
    def setUp(self):
        super().setUp()
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.cfg = Path(d.name) / "sub" / "config.json"
        p = mock.patch.object(config, "CONFIG_PATH", self.cfg)
        p.start()
        self.addCleanup(p.stop)

    def raw(self):
        return json.loads(self.cfg.read_text())["speedtest_routers"]

    def test_on_adds_once_and_never_changes_an_existing_record(self):
        self.assertTrue(networks.add(HOME, "home", "2027-01-01 00:45"))
        self.assertFalse(networks.add(HOME.upper(), "other", "2028-01-01 00:00"))
        self.assertEqual(self.raw(), [{"id": HOME, "name": "home", "added": "2027-01-01 00:45"}])

    def test_other_settings_and_hand_typed_entries_are_kept(self):
        self.cfg.parent.mkdir()
        self.cfg.write_text(json.dumps({"test_every_hours": 6, "speedtest_routers": [HOME, {"id": CAFE}]}))
        self.assertFalse(networks.add(HOME, "home", "now"))
        cfg = config.load_config()
        self.assertEqual((cfg["speedtest_routers"], cfg["router_names"], cfg["test_every_hours"]), ([HOME, CAFE], {}, 6))
        self.assertEqual(self.raw(), [HOME, {"id": CAFE}])

    def test_off_by_id_or_name_returns_what_it_removed(self):
        networks.add(HOME, "home", "a")
        networks.add(CAFE, "", "b")
        self.assertEqual(networks.remove("home"), [{"id": HOME, "name": "home", "added": "a"}])
        self.assertEqual(networks.remove(CAFE), [{"id": CAFE, "added": "b"}])
        self.assertEqual((networks.remove(CAFE), self.raw()), ([], []))

    def test_reload_takes_a_change_and_keeps_the_last_good_settings(self):
        networks.add(HOME, "", "a")
        watch = daemon.ConfigWatch()
        self.assertEqual(watch.cfg["speedtest_routers"], [HOME])
        with mock.patch.object(daemon, "log") as log:
            networks.add(CAFE, "", "b")
            self.assertEqual(watch.get()["speedtest_routers"], [HOME, CAFE])
            self.cfg.write_text("{ broken")
            self.assertEqual(watch.get()["speedtest_routers"], [HOME, CAFE])
            self.assertIn("not valid JSON", log.call_args[0][0])

    def test_names_reach_the_page_only_when_passed_in(self):
        self.minute(0)
        self.assertEqual(dashboard.build_recent(self.path, T0 + 60)["names"], {})
        self.assertEqual(dashboard.build_recent(self.path, T0 + 60, {HOME: "home"})["names"], {HOME: "home"})
        networks.add(HOME, "den", "a")
        out = Path(str(self.path) + "out")
        dashboard.export(self.path, out)
        self.assertIn('"den"', (out / "recent.js").read_text())
