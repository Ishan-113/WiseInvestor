from copy import deepcopy
from decimal import Decimal
from unittest import TestCase

from apps.recommendations.v55.replay import build_replay


def trade(ticker, entered, exited, *, entry=100, stop=99.99, out=101):
    return dict(ticker=ticker, entry_time=entered, exit_time=exited,
                entry=entry, stop=stop, target=110, exit=out, reason="target")


class V55ReplayTests(TestCase):
    def test_cost_and_available_cash_follow_the_session_chronology(self):
        rows = [
            trade("LATER", "09:46", "09:48", out=99),
            trade("OVERLAPS", "09:33", "09:39"),
            trade("FIRST", "09:30", "09:45"),
        ]
        session = {"complete": True, "trades": rows}
        before = deepcopy(session)
        result = build_replay(session)
        self.assertEqual(session, before)
        self.assertFalse(result["is_sample"])
        self.assertEqual(result["no_cash_skips"], 1)
        self.assertEqual([row["ticker"] for row in result["trades"]], ["FIRST", "LATER"])
        self.assertEqual([row["shares"] for row in result["trades"]], [199, 201])
        self.assertEqual(result["trades"][0]["costs"], Decimal("39.80"))
        self.assertEqual(result["net_pnl"], Decimal("-82.00"))
        self.assertEqual(result["ending_balance"], Decimal("19918.00"))

    def test_uses_original_base_exit_if_small_size_cannot_take_a_partial(self):
        row = trade("SMALL", "09:30", "09:50", entry=150, stop=100, out=149)
        row.update(partial_qty=2, partial_time="09:36", partial_price=154.50)
        row["replay_exit"] = {"base": ["09:55", 160, "target"],
                              "partial": ["09:36", "09:50", 149, "breakeven", False]}
        result = build_replay({"complete": True, "trades": [row]})
        order = result["trades"][0]
        self.assertEqual((order["shares"], order["partial_qty"], order["exit_time"]), (1, 0, "09:55"))
        self.assertEqual(order["net"], Decimal("9.70"))

    def test_partial_proceeds_release_cash_once_and_keep_rest_exit(self):
        row = trade("PARTIAL", "09:30", "10:00", out=100)
        row["replay_exit"] = {"base": ["10:02", 105, "target"],
                              "partial": ["09:36", "10:00", 100, "breakeven", True]}
        result = build_replay({"complete": True, "trades": [
            row, trade("NEXT", "09:37", "09:50", out=100),
        ]})
        first, second = result["trades"]
        self.assertEqual((first["shares"], first["partial_qty"], first["exit_time"]), (199, 159, "10:00"))
        self.assertEqual(second["shares"], 164)
        self.assertEqual(result["net_pnl"], Decimal("404.40"))

    def test_missing_or_incomplete_session_uses_labeled_synthetic_sample(self):
        result = build_replay({"complete": False, "trades": [
            trade("UNFINISHED", "09:30", "09:45"),
        ]})
        self.assertTrue(result["is_sample"])
        self.assertIn("synthetic", result["label"].lower())
        self.assertTrue(result["trades"])
        self.assertTrue(all(t["ticker"].startswith("DEMO-") for t in result["trades"]))
        empty = build_replay({"complete": True, "trades": []})
        self.assertFalse(empty["is_sample"])
        self.assertEqual(empty["ending_balance"], Decimal("20000.00"))

    def test_legacy_partial_without_rule_data_is_not_recooked_as_an_actual_exit(self):
        row = trade("LEGACY", "09:30", "09:50")
        row["partial_qty"] = 4
        result = build_replay({"complete": True, "trades": [row]})
        self.assertEqual(result["invalid_skips"], 1)
        self.assertEqual(result["trades"], [])
