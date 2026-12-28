from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from common.exceptions import ValidationError
from .v55 import alerts, paper, sizing


def d(x):
    return Decimal(str(x))


class V55LiveRiskTests(SimpleTestCase):
    def test_cash_risk_sizes_each_account_and_honors_ceiling(self):
        self.assertEqual(sizing.sized_terms(d(20000), d(250), d(245), 100)["quantity"], 18)
        self.assertEqual(sizing.sized_terms(d(10000), d(250), d(245), 100)["quantity"], 9)
        self.assertEqual(sizing.sized_terms(d(20000), d(250), d(245), 10)["quantity"], 10)
        with self.assertRaises(ValidationError):
            sizing.sized_terms(d(90), d(250), d(245), 100)
        funds = SimpleNamespace(segments={
            "equity": {"enabled": True, "net": "21500", "available": {"cash": "20000", "collateral": "4500"}},
            "commodity": {"enabled": True, "net": "300000"},
        })
        self.assertEqual(sizing.equity_cash(funds), d(17000))

    def test_one_whole_share_requires_cost_buffer_and_risk(self):
        self.assertEqual(sizing.sized_terms(d("100.2"),d(100),d("99.9"),10)["quantity"],1)
        with self.assertRaises(ValidationError):
            sizing.sized_terms(d("100.19"),d(100),d("99.9"),10)

    def test_token_never_silently_resizes_reviewed_order(self):
        identity = dict(account=2, version=3, quantity_cap=20)
        with patch.object(sizing, "prepare", return_value=(identity, {"quantity": 10})) as prepared:
            q = sizing.quote(None, None, 2, None, False)
            prepared.return_value = identity, {"quantity": 12}
            self.assertEqual(sizing.confirm(q["ticket"], None, None, 2, None, False), 10)
            for new_identity, quantity in ((identity, 9), ({**identity, "account": 8}, 10)):
                prepared.return_value = new_identity, {"quantity": quantity}
                with self.assertRaises(ValidationError):
                    sizing.confirm(q["ticket"], None, None, 2, None, False)
            with self.assertRaises(ValidationError):
                sizing.confirm(q["ticket"] + "x", None, None, 2, None, False)
            with self.assertRaises(ValidationError):
                sizing.confirm("", None, None, 2, None, False)

    def test_alert_levels_and_only_completed_sma_candles(self):
        self.assertEqual(alerts.levels_hit(d(98), d(98), d(104)), ["Stop reached"])
        self.assertEqual(alerts.levels_hit(d(104), d(98), d(104)), ["Target reached"])
        self.assertEqual(alerts.levels_hit(d(102), d(98), d(104)), [])
        now = paper.dt.datetime(2026, 12, 23, 11, 31, tzinfo=paper.IST)
        start = now.replace(hour=9, minute=15)
        rows = [[(start + paper.dt.timedelta(minutes=15*i)).isoformat(),
                 100, 100, 89, 90 if i == 8 else 100, 123] for i in range(10)]
        def reader(*args, **kwargs):
            return {"candles": rows}
        result = alerts.sma_close(reader, "22", now, start)
        self.assertEqual(result[0], d(90))
        self.assertLess(result[0], result[1])
        self.assertIsNone(alerts.sma_close(reader, "22", now, now))
        rows.pop(6)
        self.assertIsNone(alerts.sma_close(reader, "22", now, start))
