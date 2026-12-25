"""Regression coverage for the shared weighted confluence component used by V55 Hybrid."""
from django.test import SimpleTestCase
from .weighted_risky import engine

DAY="2026-12-24"

def fixture(symbol="TEST"):
    bars={i:[109.9,110.1,109.8,110,1000] for i in range(15,361)}
    for i in range(15,20):bars[i]=[109.5,109.8,108.5,109,1000]
    for i in range(20,25):bars[i]=[109,110,108.9,109.9,1200]
    bars[40]=[110,119,109.7,118,1500]
    return dict(s=symbol,d=DAY,h=110,l=100,m=105,c=109,gain=.065,vol=550000,
        body=.8,wick=.1,strength=True,base=1,repeat=True,ma=True,
        major=[[118,118,3,3],[118,118,3,3]],pivot=116,
        hist=[100.]*20,ema9=100.,bars=bars)


class WeightedEngineTests(SimpleTestCase):
    def test_bar_validation_preserves_strict_numeric_and_ohlc_gates(self):
        valid = [100., 101., 99., 100.5, 0]
        self.assertTrue(engine.valid_bar(valid))
        self.assertTrue(engine.valid_bar(tuple(valid)))
        # Preserve the existing tolerance at the low/high comparison edges.
        self.assertTrue(engine.valid_bar([100., 100.-0.00000001, 100.+0.00000001, 100., 0]))
        for bar in (None, {}, [], valid[:-1], valid + [0],
                    [True, 101, 99, 100, 0], ['100', 101, 99, 100, 0],
                    [100, 101, 99, 100, True], [100, 101, 99, 100, -1],
                    [100, 101, 0, 100, 1], [100, float('inf'), 99, 100, 1],
                    [100, 101, 99, float('nan'), 1],
                    [100, 99, 99, 100, 1], [100, 101, 100.1, 100, 1]):
            with self.subTest(bar=bar):
                self.assertFalse(engine.valid_bar(bar))

    def test_score_and_entry_on_completed_candle(self):
        groups,diag=engine.prepare([fixture()],DAY,DAY)
        self.assertEqual(diag[0]["status"],"qualified")
        self.assertGreaterEqual(diag[0]["score"],60)
        self.assertEqual(groups[DAY][0]["i"],25)
        self.assertEqual(groups[DAY][0]["qualified"],"confluence")
        self.assertAlmostEqual(sum(diag[0]["components"].values()),diag[0]["score"])
        altered=fixture();altered["bars"][40]=[110,110,108,108,1500]
        other,d2=engine.prepare([altered],DAY,DAY)
        self.assertEqual(d2[0]["score"],diag[0]["score"])
        self.assertEqual(other[DAY][0]["i"],25)
        self.assertNotEqual(other[DAY][0]["exit"],groups[DAY][0]["exit"])

    def test_missing_and_base_rejected_without_override(self):
        row=fixture();del row["strength"]
        groups,diag=engine.prepare([row],DAY,DAY)
        self.assertFalse(groups)
        self.assertEqual(diag[0]["status"],"rejected")
        row=fixture();row["strength"]=False
        self.assertFalse(engine.prepare([row],DAY,DAY)[0])
        row=fixture();row["bars"][16]=[109,110,104,109,100]
        self.assertFalse(engine.prepare([row],DAY,DAY)[0])
        row=fixture();row.update(major=[None,None],pivot=116,gain=.051,base=0,repeat=False,ma=False,body=.3,wick=.5,vol=110000)
        groups,diag=engine.prepare([row],DAY,DAY)
        self.assertFalse(groups)
        self.assertEqual(diag[0]["reason"],"Weighted score below 60")

    def test_broker_fee_and_cash_cap(self):
        self.assertAlmostEqual(engine.fees(100,200,[(200,100)]),21.25624)
        groups,_=engine.prepare([fixture(s) for s in ("A","B","C","D")],DAY,DAY)
        result,ledger,_=engine.replay(groups,1_000_000)
        self.assertLessEqual(len(ledger),3)
        self.assertLessEqual(sum(t["entry"]*t["shares"] for t in ledger),100000+.0001)
        for t in ledger:
            self.assertIsInstance(t["shares"],int)
            self.assertLessEqual(t["shares"]*(t["entry"]-t["stop"])+engine.fees(t["entry"],t["shares"],[(t["shares"],t["stop"])]),5000+.0001)
        _,small,_=engine.replay(groups,20000,max_quantity=1)
        self.assertTrue(small)
        self.assertTrue(all(t["shares"]==1 for t in small))
