"""An hour spent on two networks must not be credited to one of them."""
import json

from pingdiary import dashboard
from tests.helpers import CAFE, HOME, T0, DbCase, run_page


class MixedHour(DbCase):
    def setUp(self):
        super().setUp()
        for n in range(35):
            self.minute(n, HOME)
        for n in range(35, 60):
            self.minute(n, CAFE, down=True)

    def history(self):
        return dashboard.build_history(self.path, now=T0 + 7200)

    def test_one_record_per_network(self):
        h = self.history()["hours"]
        got = {net: (m, d) for net, m, d in zip(h["net"], h["measured"], h["down"])}
        self.assertEqual(got, {HOME: (35, 0), CAFE: (25, 25)})

    def test_page_shows_home_with_no_down_minutes(self):
        data = json.dumps({"Hs": self.history(),
                           "R": dashboard.build_recent(self.path, now=T0 + 7200)})
        for with_history in ("d.Hs", "null"):  # hours from history.js, and built by the page from minutes
            got = run_page(f"""const d={data};
                sources.mine={{R:d.R, Hs:{with_history}}}; state.step="hour"; state.range="All";
                const see = net => {{ state.net=net; const v=view();
                  return [sum(v.col("measured")), sum(v.col("down")), v.hours.length, sum(v.hours.map(h=>h.down))]; }};
                console.log(JSON.stringify([see("{HOME}"), see("{CAFE}"), see("all")]))""")
            self.assertEqual(got, [[35, 0, 1, 0], [25, 25, 1, 25], [60, 25, 1, 25]], with_history)


class Outages(DbCase):
    def test_an_outage_does_not_run_across_networks(self):
        for n, net in [(0, HOME), (1, HOME), (2, CAFE), (3, CAFE)]:
            self.minute(n, net, down=True)
        out = dashboard.build_history(self.path, now=T0 + 7200)["outages"]
        self.assertEqual([(o[1], o[2]) for o in out], [(2, HOME), (2, CAFE)])
