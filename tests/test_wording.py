"""The report presents evidence, not proof, and says only what was measured."""
import json
import unittest

from tests.helpers import PAGE, run_page


def call(expr):
    return run_page(f"console.log(JSON.stringify({expr}))")


class Wording(unittest.TestCase):
    def test_router_answering_is_not_proof(self):
        text = call("outageFact([[0, 5, 'a', 5]])")
        for word in ("suggests", "VPN", "ping filtering", "router's own connection"):
            self.assertIn(word, text)
        self.assertNotIn("was beyond the local network", text)

    def test_no_claim_that_a_new_ip_means_a_drop(self):
        page = PAGE.read_text()
        for claim in ("sign the connection was dropped", "usually means your ISP dropped"):
            self.assertNotIn(claim, page)

    def test_ip_changes_are_counted_within_one_network_only(self):
        t = [{"ts": i, "net": n, "public_ip": ip} for i, (n, ip) in enumerate(
            [("home", "A"), ("cafe", "B"), ("home", "A"), ("cafe", "C"), (None, "Z"), ("home", "A")])]
        self.assertEqual(call(f"ipChanges({json.dumps(t)}, 0, 10)"), 1)  # the cafe's B -> C only

    def test_footer_names_the_tester_used_and_manual_runs(self):
        def note(*tests):
            return call(f"testerNote({json.dumps([dict(tester=a, slot_role=b) for a, b in tests])})")
        self.assertEqual(note(("networkQuality", "scheduled")),
                         "Speed tests by Apple networkQuality, run while the computer was idle.")
        self.assertEqual(note(("ookla", "manual")), "Speed tests by Ookla, run by hand.")
        self.assertEqual(note(("ookla", "scheduled"), ("networkQuality", "manual"), ("ookla", "scheduled")),
                         "Speed tests by Ookla and Apple networkQuality: 2 run while the computer was idle, 1 run by hand.")
        self.assertEqual(note(), "No speed tests in this period.")


class ShortDrops(unittest.TestCase):
    def test_no_claim_to_see_every_drop(self):
        root = PAGE.parents[2]
        readme = (root / "README.md").read_text()
        self.assertNotIn("you see every drop", readme)
        self.assertIn("can be missed", readme)
        self.assertIn("can be missed", PAGE.read_text())  # said in the ISP report too
