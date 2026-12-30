"""Fixture-only V55 Nifty acceptance checks."""
from copy import deepcopy
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Role, User
from apps.accounts.services import ensure_default_role
from apps.executions.models import TradeExecution
from apps.organizations.models import Organization, OrganizationMembership
from apps.orders.models import BrokerOrder
from .models import Recommendation, StrategyAssignment, StrategyDefinition, StrategyScan
from .v55_nifty import engine, market, portal, research
from .v55_nifty.models import NiftyPaperSession


OPEN = datetime(2026, 12, 30, 9, 15, tzinfo=engine.IST)
START = OPEN + timedelta(minutes=5)
ENTRY = OPEN + timedelta(minutes=20, seconds=10)
BARS = [
    [99.8, 100.9, 99.4, 100.6, 300],
    [100.6, 101.0, 100.1, 100.8, 350],
    [100.8, 101.1, 100.3, 100.95, 500],
    [100.95, 101.65, 100.6, 101.55, 600],
]


def chain():
    return [
        dict(segment="NFO-OPT", exchange="NFO", name="NIFTY", expiry=expiry,
             instrument_type=side, tradingsymbol=f"NIFTY{code}{strike}{side}",
             strike=strike, lot_size=65, tick_size=.05, instrument_token=token)
        for token, (expiry, code, strike, side) in enumerate(
            ((expiry, code, strike, side)
             for expiry, code in (("2027-01-05", "27105"), ("2027-01-27", "27JAN"))
             for strike in (24900, 24950, 25025) for side in ("CE", "PE")), start=1)
    ]


def basket():
    return engine.select(chain(), 24965, START, "weekly", "all")


def quote(contract, at, bid=101.5, ask=101.55):
    return {"instrument_token": contract["token"], "timestamp": at.isoformat(),
            "last_trade_time": at.isoformat(), "depth": {
                "buy": [{"price": bid, "quantity": 5000}],
                "sell": [{"price": ask, "quantity": 5000}],
            }}


def test_state():
    return dict(version=engine.VERSION, config=dict(engine.DEFAULTS), contracts=basket(), rows=[],
                selected_at=START.isoformat(), selected_spot=24965, underlying=24965)


def drive(state, at, bid=101.5, ask=101.55):
    contract = state["contracts"][0]
    symbol = contract["symbol"]
    engine.apply(state, {"NFO:" + symbol: quote(contract, at, bid, ask)}, {symbol: BARS},
                 at, int((at - OPEN).total_seconds() // 60))


class NiftyRulesTests(SimpleTestCase):
    def test_capture_rows_retain_timestamped_depth_and_completed_candles(self):
        state = test_state()
        contract = state["contracts"][0]
        symbol = contract["symbol"]
        q = quote(contract, ENTRY)
        q["depth"]["buy"].append({"price": 101.45, "quantity": 2500})
        q["depth"]["sell"].append({"price": 101.60, "quantity": 2000})
        engine.apply(state, {"NFO:" + symbol: q}, {symbol: BARS}, ENTRY, 20,
                     boundary=OPEN + timedelta(minutes=20))
        row = state["rows"][0]
        self.assertEqual(row["decision_at"], ENTRY.isoformat())
        self.assertTrue(row["quote_fresh"] and row["trade_fresh"])
        self.assertEqual(row["bid_depth"][1], {"price": 101.45, "quantity": 2500})
        self.assertEqual(row["ask_depth"][1], {"price": 101.6, "quantity": 2000})
        self.assertEqual(row["spread_bps"], "4.92")
        self.assertEqual(row["completed_candle_count"], len(BARS))
        missing = test_state()
        missing_contract = missing["contracts"][0]
        engine.apply(missing, {"NFO:" + missing_contract["symbol"]: None},
                     {missing_contract["symbol"]: BARS}, ENTRY, 20)
        self.assertFalse(missing["rows"][0]["quote_fresh"])
        self.assertIn("Missing or stale", missing["rows"][0]["reason"])
        stale = test_state()
        stale_quote = quote(stale["contracts"][0], ENTRY - timedelta(seconds=16))
        engine.apply(stale, {"NFO:" + stale["contracts"][0]["symbol"]: stale_quote},
                     {stale["contracts"][0]["symbol"]: BARS}, ENTRY, 20)
        self.assertFalse(stale["rows"][0]["quote_fresh"])
        self.assertIn("stale", stale["rows"][0]["reason"])
        state["bars"] = {symbol: BARS}
        market.record_completed_candles(state, state["bars"], OPEN)
        market.record_completed_candles(state, state["bars"], OPEN)
        self.assertEqual(len(state["completed_candles"][symbol]), len(BARS))
        self.assertEqual(state["completed_candles"][symbol][0]["end_at"],
                         (OPEN + timedelta(minutes=5)).isoformat())

    def test_irregular_adjacent_strikes_and_expiry_modes(self):
        rows = engine.select(reversed(chain()), 24975, START, "weekly", "all")
        self.assertEqual([(r["side"], r["moneyness"], r["strike"]) for r in rows], [
            ("CE", "ITM", 24900), ("CE", "ATM", 24950), ("CE", "OTM", 25025),
            ("PE", "ITM", 25025), ("PE", "ATM", 24950), ("PE", "OTM", 24900),
        ])
        monthly = engine.select(chain(), 24965, START, "monthly", "ATM")
        self.assertEqual({r["expiry"] for r in monthly}, {"2027-01-27"})
        self.assertEqual(len(monthly), 2)
        self.assertEqual({r["lot"] for r in rows}, {65})
        self.assertEqual(len(engine.select(chain(), 24965, START, "weekly", "ITM")), 2)
        with self.assertRaisesMessage(ValueError, "No listed weekly"):
            engine.select(chain()[6:], 24965, START, "weekly", "all")
        with self.assertRaisesMessage(ValueError, "No listed weekly"):
            engine.select(chain(), 24965, START + timedelta(days=7), "weekly", "all")

    def test_incomplete_or_duplicated_chain_is_rejected(self):
        for raw in (chain()[1:], [*chain(), chain()[0]]):
            with self.assertRaisesMessage(ValueError, "Missing or duplicate CE ITM"):
                engine.select(raw, 24965, START, "weekly", "all")
        raw = chain()
        raw[0]["lot_size"] = 25
        with self.assertRaisesMessage(ValueError, "Inconsistent lot size"):
            engine.select(raw, 24965, START, "weekly", "all")
        with self.assertRaisesMessage(ValueError, "Missing adjacent"):
            engine.select(chain(), 24900, START, "weekly", "all")

    def test_no_future_candles_and_missing_completed_data(self):
        raw = [[(OPEN + timedelta(minutes=i * 5)).isoformat(), *bar] for i, bar in enumerate(BARS)]
        raw += [[(OPEN + timedelta(minutes=20)).isoformat(), 0, 0, 0, 0, 0]]
        self.assertEqual(engine.candles(raw, OPEN, ENTRY), BARS)
        with self.assertRaisesMessage(ValueError, "Missing completed"):
            engine.candles(raw[1:], OPEN, ENTRY)
        with self.assertRaisesMessage(ValueError, "Duplicate"):
            engine.candles(raw + [raw[1]], OPEN, ENTRY)

    def test_stale_future_and_expired_observations(self):
        for shift in (-16, 1):
            state = test_state()
            contract = state["contracts"][0]
            quotes = {"NFO:" + contract["symbol"]: quote(contract, ENTRY + timedelta(seconds=shift))}
            engine.apply(state, quotes, {contract["symbol"]: BARS}, ENTRY, 20)
            self.assertIn("stale", state["rows"][0]["reason"])
            self.assertFalse(state["trades"])
        state = test_state()
        drive(state, ENTRY + timedelta(days=7))
        self.assertIn("closed", state["rows"][0]["reason"])
        self.assertFalse(state["trades"])

    def test_no_entry_after_window_or_when_one_lot_exceeds_risk(self):
        state = test_state()
        drive(state, OPEN + timedelta(minutes=315))
        self.assertIn("Outside", state["rows"][0]["reason"])
        state["config"]["risk_bps"] = 1
        drive(state, ENTRY)
        self.assertIn("One lot exceeds", state["rows"][0]["reason"])
        self.assertFalse(state["trades"])

    def test_v2_entry_at_0935_last_entry_at_1425_and_reject_at_1430(self):
        # 09:35 valid entry (minute 20)
        s_open = test_state()
        drive(s_open, OPEN + timedelta(minutes=20, seconds=10))
        self.assertEqual(len(s_open["trades"]), 1)
        self.assertEqual(s_open["version"], "options-v2")
        # 14:25 last valid 5m entry boundary (minute 310)
        s_last = test_state()
        at_1425 = OPEN + timedelta(minutes=310, seconds=10)
        contract = s_last["contracts"][0]
        symbol = contract["symbol"]
        engine.apply(s_last, {"NFO:" + symbol: quote(contract, at_1425)}, {symbol: BARS},
                     at_1425, 310, boundary=OPEN + timedelta(minutes=310))
        self.assertEqual(len(s_last["trades"]), 1)
        # 14:30 rejected (minute 315)
        s_cut = test_state()
        at_1430 = OPEN + timedelta(minutes=315, seconds=5)
        contract_cut = s_cut["contracts"][0]
        symbol_cut = contract_cut["symbol"]
        engine.apply(s_cut, {"NFO:" + symbol_cut: quote(contract_cut, at_1430)}, {symbol_cut: BARS},
                     at_1430, 315, boundary=OPEN + timedelta(minutes=315))
        self.assertIn("Outside paper entry window 09:35–14:30 IST", s_cut["rows"][0]["reason"])
        self.assertFalse(s_cut["trades"])

    def test_v2_mandatory_time_squareoff_at_1430_and_unavailable_exit_bid(self):
        state = test_state()
        drive(state, ENTRY)
        self.assertEqual(len(state["trades"]), 1)
        contract = state["contracts"][0]
        symbol = contract["symbol"]
        at_1430 = OPEN + timedelta(minutes=315, seconds=5)
        # Missing bid at 14:30 -> stays unresolved, no invented fill
        engine.apply(state, {}, {symbol: BARS}, at_1430, 315)
        self.assertNotIn("exit_at", state["trades"][0])
        # Under-sized bid at 14:30 -> stays unresolved
        thin_q = quote(contract, at_1430 + timedelta(seconds=2), bid=102.0, ask=102.1)
        thin_q["depth"]["buy"][0]["quantity"] = 1
        engine.apply(state, {"NFO:" + symbol: thin_q}, {symbol: BARS}, at_1430 + timedelta(seconds=2), 315)
        self.assertNotIn("exit_at", state["trades"][0])
        self.assertIn("bid depth", state["rows"][0]["reason"])
        # Valid fresh, sufficiently sized bid at/after 14:30 -> closes with reason="time"
        ok_at = at_1430 + timedelta(seconds=10)
        engine.apply(state, {"NFO:" + symbol: quote(contract, ok_at, bid=102.0, ask=102.1)},
                     {symbol: BARS}, ok_at, 315)
        trade = state["trades"][0]
        self.assertEqual(trade["reason"], "time")
        self.assertEqual(trade["exit_at"], ok_at.isoformat())
        self.assertIn("net", trade)

    def test_v2_max_three_trades_basket_ordering_and_no_duplicates(self):
        state = test_state()
        # Give all 6 contracts identical valid setup and 1-lot fresh depth so
        # shared risk/cash allows 3 simultaneous entries and tests basket ordering.
        bars_map = {c["symbol"]: BARS for c in state["contracts"]}
        quotes = {}
        for c in state["contracts"]:
            q = quote(c, ENTRY)
            q["depth"]["buy"][0]["quantity"] = c["lot"]
            q["depth"]["sell"][0]["quantity"] = c["lot"]
            quotes["NFO:" + c["symbol"]] = q
        state["config"]["capital"] = 300000
        state["config"]["risk_bps"] = 200
        engine.apply(state, quotes, bars_map, ENTRY, 20, boundary=OPEN + timedelta(minutes=20))
        self.assertEqual(len(state["trades"]), 3)
        expected_order = [c["symbol"] for c in state["contracts"][:3]]
        self.assertEqual([t["symbol"] for t in state["trades"]], expected_order)
        self.assertIn("Three-entry session limit reached", state["rows"][3]["reason"])
        # Re-polling next candle does not duplicate any entered contract or exceed 3 trades
        later = ENTRY + timedelta(minutes=5)
        quotes2 = {"NFO:" + c["symbol"]: quote(c, later) for c in state["contracts"]}
        state["evaluated_symbols"] = []
        engine.apply(state, quotes2, bars_map, later, 25, boundary=OPEN + timedelta(minutes=25))
        self.assertEqual(len(state["trades"]), 3)
        self.assertEqual(len({t["symbol"] for t in state["trades"]}), 3)

    def test_v2_missed_candle_does_not_cancel_later_opportunities(self):
        state = test_state()
        contract = state["contracts"][0]
        symbol = contract["symbol"]
        # First confirmation candle: missing quote -> skipped, not permanently blocked
        engine.apply(state, {}, {symbol: BARS}, ENTRY, 20, boundary=OPEN + timedelta(minutes=20))
        self.assertFalse(state["trades"])
        self.assertNotIn(symbol, state.get("evaluated_symbols", []))
        # Later valid opportunity with fresh quote -> enters cleanly
        later = ENTRY + timedelta(minutes=5)
        engine.apply(state, {"NFO:" + symbol: quote(contract, later)}, {symbol: BARS},
                     later, 25, boundary=OPEN + timedelta(minutes=25))
        self.assertEqual(len(state["trades"]), 1)

    def test_v2_price_band_and_last_trade_age_checks(self):
        state = test_state()
        contract = state["contracts"][0]
        symbol = contract["symbol"]
        # Stale last_trade_time (>60s)
        stale_trade = quote(contract, ENTRY)
        stale_trade["last_trade_time"] = (ENTRY - timedelta(seconds=61)).isoformat()
        engine.apply(state, {"NFO:" + symbol: stale_trade}, {symbol: BARS}, ENTRY, 20)
        self.assertIn("stale", state["rows"][0]["reason"])
        self.assertFalse(state["trades"])
        # Ask fill outside 99.8%-100.6% of confirmation close (101.55)
        high_ask = quote(contract, ENTRY, bid=102.5, ask=102.6)
        engine.apply(state, {"NFO:" + symbol: high_ask}, {symbol: BARS}, ENTRY, 20)
        self.assertIn("confirmation band", state["rows"][0]["reason"])
        self.assertFalse(state["trades"])

    def test_v2_target_4r_and_stop_band_retained(self):
        state = test_state()
        drive(state, ENTRY)
        trade = state["trades"][0]
        entry = Decimal(trade["entry"])
        stop = Decimal(trade["stop"])
        risk = entry - stop
        self.assertEqual(Decimal(trade["target"]), entry + 4 * risk)
        self.assertTrue(Decimal(".003") <= risk / entry <= Decimal(".025"))

    def test_v1_compat_keeps_1130_entry_and_1515_time_exit(self):
        state = test_state()
        state["version"] = engine.V1_VERSION
        drive(state, OPEN + timedelta(minutes=135))
        self.assertIn("09:35–11:30 IST", state["rows"][0]["reason"])

    def test_research_variants_default_off_and_no_invented_fills(self):
        by_id = {v["id"]: v for v in research.RESEARCH_VARIANTS}
        self.assertTrue(by_id["v2_baseline_fixed_4r"]["enabled_by_default"])
        for vid in ("research_fixed_3r", "research_vol_adj_4r", "research_vol_adj_3r"):
            self.assertFalse(by_id[vid]["enabled_by_default"])
        # Missing bid/ask day yields zero modeled fills and None P&L/win_rate
        days = [
            {"day": "2026-12-23", "available": False},
            {"day": "2026-12-24", "available": True, "contracts": basket(),
             "bars_by_symbol": {c["symbol"]: BARS for c in basket()}, "quotes_by_minute": {}},
        ]
        out = research.chronological_holdout_compare(days)
        self.assertEqual(out["train_days"], 1)
        self.assertEqual(out["holdout_days"], 1)
        baseline = out["variants"][0]["holdout"]
        self.assertEqual(baseline["modeled_entries"], 0)
        self.assertIsNone(baseline["net_pnl"])
        self.assertIsNone(baseline["win_rate"])
        with self.assertRaisesMessage(ValueError, "Zero modeled entries cannot report net_pnl"):
            research.validate_historical_report({
                "evaluable_days": 4, "data_unavailable_days": 1,
                "structural_confirmations": 31, "rejected_by_stop_cap": 31,
                "modeled_entries": 0, "net_pnl": "1234.50",
            })
        with self.assertRaisesMessage(ValueError, "Exit counts cannot exceed"):
            research.validate_historical_report({
                "evaluable_days": 1, "data_unavailable_days": 0,
                "structural_confirmations": 2, "rejected_by_stop_cap": 0,
                "modeled_entries": 1, "target_exits": 1, "stop_exits": 1,
            })
        with self.assertRaisesMessage(ValueError, "must be numeric"):
            research.validate_historical_report({
                "evaluable_days": 1, "data_unavailable_days": 0,
                "structural_confirmations": 1, "rejected_by_stop_cap": 0,
                "modeled_entries": 1, "win_rate": "<script>alert(1)</script>",
            })
        with self.assertRaisesMessage(ValueError, "cannot be positive when evaluable_days is 0"):
            research.validate_historical_report({
                "evaluable_days": 0, "data_unavailable_days": 1,
                "structural_confirmations": 1, "rejected_by_stop_cap": 0,
                "modeled_entries": 0,
            })

    def test_ledger_restart_and_accounting(self):
        state = test_state()
        drive(state, ENTRY)
        self.assertEqual(len(state["trades"]), 1)
        recovered = deepcopy(state)
        drive(recovered, ENTRY + timedelta(seconds=25))
        self.assertEqual(len(recovered["trades"]), 1)
        trade = recovered["trades"][0]
        self.assertEqual(trade["units"], 65 * trade["lots"])
        drive(recovered, ENTRY + timedelta(minutes=1), bid=99.9, ask=100)
        self.assertEqual(trade["reason"], "stop")
        gross = (Decimal(trade["exit"]) - Decimal(trade["entry"])) * trade["units"]
        self.assertEqual(Decimal(trade["gross"]), engine.money(gross))
        self.assertEqual(Decimal(trade["net"]), engine.money(gross) - Decimal(trade["charges"]))
        snapshot = deepcopy(trade)
        drive(recovered, ENTRY + timedelta(minutes=2))
        self.assertEqual(recovered["trades"], [snapshot])

    def test_quote_must_follow_confirmation_and_later_exit(self):
        state = test_state()
        contract = state["contracts"][0]
        symbol = contract["symbol"]
        old = quote(contract, ENTRY - timedelta(seconds=12))
        engine.apply(state, {"NFO:" + symbol: old}, {symbol: BARS}, ENTRY, 20,
                     boundary=OPEN + timedelta(minutes=20))
        self.assertIn("predates", state["rows"][0]["reason"])
        self.assertFalse(state["trades"])
        same = quote(contract, ENTRY)
        engine.apply(state, {"NFO:" + symbol: same}, {symbol: BARS}, ENTRY, 20)
        same["depth"]["buy"][0]["price"] = 99
        engine.apply(state, {"NFO:" + symbol: same}, {symbol: BARS},
                     ENTRY + timedelta(seconds=5), 20)
        self.assertNotIn("exit_at", state["trades"][0])

    def test_stop_evidence_survives_a_missing_quote(self):
        state = test_state()
        drive(state, ENTRY)
        symbol = state["contracts"][0]["symbol"]
        at = OPEN + timedelta(minutes=30, seconds=4)
        bars = BARS + [[101.5, 104, 101, 103, 300], [103, 110, 98, 108, 400]]
        engine.apply(state, {}, {symbol: bars}, at, 30)
        self.assertIn("stop_seen_at", state["trades"][0])
        drive(state, at + timedelta(seconds=10), bid=108, ask=108.1)
        self.assertEqual(state["trades"][0]["reason"], "stop")

    def test_exit_quote_must_follow_worker_accepted_entry_time(self):
        state = test_state()
        drive(state, ENTRY)
        contract = state["contracts"][0]
        symbol = contract["symbol"]
        old = quote(contract, ENTRY)
        engine.apply(state, {"NFO:" + symbol: old}, {symbol: BARS},
                     ENTRY + timedelta(seconds=1), 20)
        self.assertNotIn("exit_at", state["trades"][0])
        self.assertIn("after the paper entry", state["rows"][0]["reason"])
    def test_candle_exit_waits_for_a_post_trigger_bid(self):
        state = test_state()
        drive(state, ENTRY)
        contract = state["contracts"][0]
        symbol = contract["symbol"]
        at = OPEN + timedelta(minutes=30, seconds=4)
        bars = BARS + [[101.5, 104, 101, 103, 300], [103, 110, 98, 108, 400]]
        pretrigger = quote(contract, at - timedelta(seconds=5), 108, 108.05)
        engine.apply(state, {"NFO:" + symbol: pretrigger}, {symbol: bars}, at, 30)
        self.assertIn("post-trigger bid", state["rows"][0]["reason"])
        self.assertNotIn("exit_at", state["trades"][0])
        drive(state, at + timedelta(seconds=1), 108, 108.05)
        self.assertEqual(state["trades"][0]["reason"], "stop")

    def test_stop_precedes_target_in_a_completed_post_entry_candle(self):
        state = test_state()
        drive(state, ENTRY)
        contract = state["contracts"][0]
        symbol = contract["symbol"]
        at = OPEN + timedelta(minutes=30, seconds=4)
        bars = BARS + [[101.5, 104, 101, 103, 300], [103, 110, 98, 108, 400]]
        engine.apply(state, {"NFO:" + symbol: quote(contract, at, 108, 108.05)},
                     {symbol: bars}, at, 30)
        self.assertEqual(state["trades"][0]["reason"], "stop")


@override_settings(DEBUG=True)
class NiftyPortalTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Nifty Alpha", slug="nifty-alpha", code="NIFTYALPHA")
        self.other = Organization.objects.create(name="Nifty Beta", slug="nifty-beta", code="NIFTYBETA")
        self.user = User.objects.create_user(email="nifty@alpha.test", password="FixtureOnly123!",
                                             is_verified=True)
        role = ensure_default_role(Role.RoleName.RESEARCH_ANALYST)
        OrganizationMembership.objects.create(user=self.user, organization=self.org,
                                              role=role, is_active=True)
        self.path = reverse("org_portal:nifty_paper", kwargs={"organization_slug": self.org.slug})
        self.client = Client(HTTP_HOST="localhost")
        self.client.force_login(self.user)

    def test_v55_styled_desk_keeps_backtest_pending_and_filters_rows(self):
        state = test_state()
        drive(state, ENTRY)
        NiftyPaperSession.objects.create(organization=self.org, analyst=self.user,
            day=ENTRY.date(), active=False, state=state)
        with patch.object(portal.paper, "now", return_value=ENTRY):
            response = self.client.get(self.path)
            self.assertEqual(response.context["page_title"], "V55 Nifty")
            self.assertEqual(response.context["active_nav"], "org_strategy_desk")
            for text in ("Historical backtest", "Evidence recorded",
                         "31", "09:35–14:25 IST", "14:30 IST",
                         "V55 Nifty Scanner Report",
                         "Paper session", "PAPER ONLY", "All strategies",
                         "Start Paper Scan", "Open PAPER positions", "Completed PAPER trades",
                         "Bid / quantity", "Ask / quantity", "Completed bars"):
                self.assertContains(response, text)
            self.assertNotContains(response, "v1 vs v2 comparison")
            self.assertNotContains(response, "Research alternatives (OFF by default)")
            filtered = self.client.get(self.path, {"side": "CE", "moneyness": "ITM"})
            self.assertContains(filtered, state["contracts"][0]["symbol"])
            self.assertEqual(len(filtered.context["rows"]), 1)
            self.assertNotContains(filtered, state["contracts"][-1]["symbol"])

    def test_import_historical_json_report_and_unresolved_status_after_1430(self):
        import json
        payload = {
            "label": "Verified 5-day Nifty audit",
            "source": "Kite historical audit",
            "evaluable_days": 4,
            "data_unavailable_days": 1,
            "structural_confirmations": 31,
            "rejected_by_stop_cap": 31,
            "modeled_entries": 0,
            "note": "Four evaluable days, one data-unavailable day, 31 confirmations, zero entries.",
        }
        with patch.object(portal.paper, "now", return_value=ENTRY):
            resp = self.client.post(self.path, {"action": "import_history", "report_json": json.dumps(payload)})
            self.assertEqual(resp.status_code, 302)
            page = self.client.get(self.path)
            self.assertContains(page, "Four evaluable days, one data-unavailable day")
            self.assertEqual(page.context["historical_report"]["modeled_entries"], 0)
            self.assertIsNone(page.context["historical_report"]["net_pnl"])
            self.assertIsNone(page.context["historical_report"]["win_rate"])
        # Open position past 14:30 shows unresolved in status
        state = test_state()
        drive(state, ENTRY)
        NiftyPaperSession.objects.update_or_create(
            organization=self.org, day=ENTRY.date(),
            defaults={"analyst": self.user, "active": True, "state": dict(state, status="Monitoring PAPER")},
        )
        with patch.object(portal.paper, "now", return_value=OPEN + timedelta(minutes=316)):
            page = self.client.get(self.path)
            self.assertIn("open positions unresolved", page.context["status"])
        # Cross-tenant historical import is forbidden
        other_path = reverse("org_portal:nifty_paper", kwargs={"organization_slug": self.other.slug})
        self.assertEqual(self.client.post(other_path, {"action": "import_history", "report_json": json.dumps(payload)}).status_code, 403)
        # Forwarded header blocks historical import
        self.assertEqual(self.client.post(self.path, {"action": "import_history", "report_json": json.dumps(payload)}, HTTP_X_FORWARDED_FOR="127.0.0.1").status_code, 403)
        # Oversized JSON payload (>200 KB) is rejected without updating report
        big = " " * 200001
        resp = self.client.post(self.path, {"action": "import_history", "report_json": big}, follow=True)
        self.assertContains(resp, "200 KB limit")

    def test_controls_export_isolation_and_no_order_or_publication(self):
        with patch.object(portal.paper, "now", return_value=START):
            self.assertContains(self.client.get(self.path), "Start Paper Scan")
            response = self.client.post(self.path, {"action": "start"})
            self.assertEqual(response.status_code, 302)
            self.assertEqual(self.client.post(self.path, {"action": "submit_order"}).status_code, 403)
            self.assertEqual(self.client.post(self.path, {"action": "publish"}).status_code, 403)
            self.assertEqual(self.client.get(self.path, HTTP_X_FORWARDED_FOR="127.0.0.1").status_code, 403)
            path = reverse("org_portal:nifty_paper", kwargs={"organization_slug": self.other.slug})
            self.assertEqual(self.client.get(path, {"export": "json"}).status_code, 403)
            self.assertEqual(self.client.post(path, {"action": "start"}).status_code, 403)
            c = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
            c.force_login(self.user)
            self.assertEqual(c.post(self.path, {"action": "stop"}).status_code, 403)
            self.assertEqual(self.client.get(self.path, {"export": "json"}).json()["mode"], "PAPER")
        for model in (BrokerOrder, TradeExecution, Recommendation, StrategyScan, StrategyDefinition, StrategyAssignment):
            self.assertEqual(model.objects.count(), 0, model.__name__)

    def test_poll_recovers_and_stop_discards_inflight_result(self):
        session = NiftyPaperSession.objects.create(organization=self.org, analyst=self.user,
            day=START.date(), state=test_state())

        def stopped(_org, state, _start):
            self.assertEqual(self.client.post(self.path, {"action": "stop"}).status_code, 302)
            state["underlying"] = 1
            return {}, ENTRY, OPEN + timedelta(minutes=20)

        with patch.object(portal.paper, "now", return_value=ENTRY), patch.object(
            portal.market, "observe", side_effect=stopped
        ):
            self.assertEqual(self.client.post(self.path, {"action": "observe"}).status_code, 204)
        session.refresh_from_db()
        self.assertFalse(session.active)
        self.assertEqual(session.state["underlying"], 24965)
        with patch.object(portal.paper, "now", return_value=ENTRY + timedelta(minutes=2)), patch.object(
            portal.market, "observe", return_value=({}, ENTRY + timedelta(minutes=2), OPEN + timedelta(minutes=20))
        ):
            self.assertEqual(self.client.post(self.path, {"action": "start"}).status_code, 302)
            self.assertEqual(self.client.post(self.path, {"action": "observe"}).status_code, 204)
        session.refresh_from_db()
        self.assertTrue(session.active)
        self.assertEqual(len(session.state["rows"]), 6)
        self.assertFalse(session.state["trades"])

    def test_provider_failure_logs_timestamped_missing_quote_rows(self):
        state = test_state()
        state["bars"] = {contract["symbol"]: BARS for contract in state["contracts"]}
        state["bar_boundary"] = (OPEN + timedelta(minutes=20)).isoformat()
        session = NiftyPaperSession.objects.create(
            organization=self.org, analyst=self.user, day=ENTRY.date(), active=True, state=state,
        )
        with patch.object(portal.paper, "now", return_value=ENTRY), patch.object(
            portal.market, "observe", side_effect=ValueError("Kite quote unavailable")
        ):
            portal.poll(session, OPEN, ENTRY)
        session.refresh_from_db()
        self.assertEqual(len(session.state["report"][-1]["rows"]), 6)
        row = session.state["rows"][0]
        self.assertEqual(row["decision_at"], ENTRY.isoformat())
        self.assertFalse(row["quote_fresh"])
        self.assertEqual(row["bid_depth"], [])
        self.assertEqual(row["completed_candle_count"], len(BARS))
        self.assertEqual(row["candle_boundary"], state["bar_boundary"])
        self.assertEqual(row["reason"], "Kite quote unavailable")
