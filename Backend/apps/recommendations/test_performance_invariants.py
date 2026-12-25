"""Deterministic synthetic archive accounting and rejection invariants."""
from datetime import date, timedelta
from itertools import permutations
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from django.test import SimpleTestCase

from .performance.storage import read_days, write_backtest
from .performance.summary import summarize


SEEDS = range(5500, 5512)


def generated_rows(seed):
    rng = Random(seed)
    rows = []
    for i in range(24):
        day = (date(2025, 1, 1) + timedelta(days=i // 4)).isoformat()
        entry, movement = rng.randrange(100, 501), rng.randrange(-12, 13)
        qty, charges = rng.randrange(1, 101), rng.randrange(0, 9)
        side = "BUY" if i % 2 == 0 else "SELL"
        gross = movement * qty * (1 if side == "BUY" else -1)
        rows.append(dict(trade_id=f"fixture-{seed}-{i:02}", entry_time=f"{day}T09:{30+i%4:02}:00+05:30",
            exit_time=f"{day}T10:{30+i%4:02}:00+05:30", tradingsymbol="FIXTURE", underlying=None,
            expiry=None, strike=None, option_type=None, side=side, group_service=None, client_id="fixture-client",
            qty=qty, entry_price=entry, exit_qty=qty, exit_price=entry+movement, gross_pnl=gross,
            charges=charges, net_pnl=gross-charges, broker="fixture-broker", strategy="fixture",
            execution_source="test_fixture", holding_minutes=60, order_ids=[f"fixture-{seed}-{i:02}"]))
    return rows


def oracle(rows):
    """Integer-rupee reference from independently recomputed price and quantity."""
    gross = [(r["exit_price"]-r["entry_price"])*r["qty"]*(1 if r["side"]=="BUY" else -1) for r in rows]
    net = [p-r["charges"] for p,r in zip(gross,rows)]
    running=peak=drawdown=0
    for value in net: # generated input is ordered by exit timestamp
        running+=value
        peak=max(peak,running)
        drawdown=min(drawdown,running-peak)
    return dict(total_trades=len(rows),gross_pnl=sum(gross),charges=sum(r["charges"] for r in rows),
        net_pnl=sum(net),wins=sum(p>0 for p in net),losses=sum(p<0 for p in net),flats=sum(p==0 for p in net),
        entry_turnover=sum(r["entry_price"]*r["qty"] for r in rows),max_drawdown=drawdown)


def snapshot(base):
    return {p.relative_to(base):p.read_bytes() for p in base.rglob("*.json")}


class ReportInvariantTests(SimpleTestCase):
    def test_generated_accounting_and_replay_permutations(self):
        # 12 independent seeds x 5 permuted duplicate replays = 60 cases.
        for seed in SEEDS:
            rows=generated_rows(seed)
            expected=oracle(rows)
            duplicate_ids=[rows[0]["trade_id"],rows[-1]["trade_id"]]
            for permutation in range(5):
                with self.subTest(seed=seed,permutation=permutation):
                    replay=rows+[dict(rows[0]),dict(rows[-1])]
                    Random(seed*100+permutation).shuffle(replay)
                    result=summarize(replay,100000)
                    self.assertEqual({k:result[k] for k in expected},expected)
                    self.assertCountEqual(result["duplicate_trade_ids"],duplicate_ids)
                    self.assertEqual(result["equity_curve"][-1]["cumulative_pnl"],expected["net_pnl"])
                    self.assertEqual(sum(m["pnl"] for m in result["monthly"]),expected["net_pnl"])
                    for split in result["splits"].values():
                        self.assertEqual(sum(r["trades"] for r in split),expected["total_trades"])
                        self.assertEqual(sum(r["pnl"] for r in split),expected["net_pnl"])

    def test_seeded_archive_replay_conserves_daily_totals(self):
        # Six two-pass archives; identical logical results after shuffled replay.
        for seed in range(5500,5506):
            with self.subTest(seed=seed),TemporaryDirectory() as tmp:
                base=Path(tmp)
                rows=generated_rows(seed)
                expected=oracle(rows)
                first=write_backtest(base,"fixture",rows,starting_capital=100000)
                Random(seed).shuffle(rows)
                second=write_backtest(base,"fixture",rows,starting_capital=100000)
                self.assertEqual({k:v for k,v in first.items() if k!="generated_at"},
                                 {k:v for k,v in second.items() if k!="generated_at"})
                self.assertEqual({k:second[k] for k in expected},expected)
                docs=read_days(base,"fixture","backtest")
                self.assertEqual(len(docs),6)
                for key in ("total_trades","gross_pnl","charges","net_pnl","wins","losses","flats","entry_turnover"):
                    self.assertEqual(sum(doc["summary"][key] for doc in docs),expected[key])

    def test_ambiguous_order_identity_rejects_every_permutation(self):
        a,b=generated_rows(5500)[:2]
        b=dict(b,order_ids=a["order_ids"])
        for replay in permutations((a,b)):
            with self.subTest(order=[r["trade_id"] for r in replay]),self.assertRaisesRegex(ValueError,"Conflicting broker order identity"):
                summarize(replay)
        # Equal provider order IDs from separate clients/brokers are not collisions.
        for separate in (dict(b,client_id="other-client"),dict(b,broker="other-broker")):
            self.assertEqual(summarize([a,separate])["total_trades"],2)
        # A partial exit represented by multiple legs inside one closed trade
        # remains legal; only distinct rows claiming the same order are ambiguous.
        partial=dict(a,exit_legs=[{"qty":a["qty"]//2,"price":a["exit_price"],"time":a["exit_time"]},
            {"qty":a["qty"]-a["qty"]//2,"price":a["exit_price"],"time":a["exit_time"]}])
        self.assertGreater(partial["qty"],1)
        with TemporaryDirectory() as tmp:
            result=write_backtest(Path(tmp),"fixture",[partial,dict(partial)])
            self.assertEqual(result["total_trades"],1)

    def test_all_invalid_batch_permutations_leave_prior_archive_bytes_unchanged(self):
        rows=generated_rows(5501)
        # Invalid later row, cross-day shared order, and malformed raw duplicate.
        a,b,c=rows[0],rows[4],rows[8]
        with TemporaryDirectory() as tmp:
            base=Path(tmp)
            write_backtest(base,"fixture",[a,b,c])
            before=snapshot(base)
            late_invalid=dict(c,gross_pnl=c["gross_pnl"]+99999)
            cross_day=dict(c,order_ids=b["order_ids"])
            invalid_duplicate=dict(c,trade_id="malformed-duplicate",gross_pnl=c["gross_pnl"]+99999)
            for valid,invalid,expected_error in ((b,late_invalid,"Gross P&L mismatch"),
                    (b,cross_day,"Conflicting broker order identity"),
                    (c,invalid_duplicate,"Gross P&L mismatch")):
                for replay in permutations((valid,invalid)):
                    with self.subTest(error=expected_error,order=[r["trade_id"] for r in replay]):
                        with self.assertRaisesRegex(ValueError,expected_error):
                            write_backtest(base,"fixture",replay,expected_days=[a["entry_time"][:10]])
                        self.assertEqual(snapshot(base),before)
