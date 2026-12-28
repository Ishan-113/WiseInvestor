"""Causal feature reconstruction and fail-closed coverage tests."""
import datetime as dt
from unittest import TestCase

from .hybrid_v55.live_features import build_snapshot, _ema, _intraday_emas


DAY=dt.date(2026,12,28)


def inputs():
    dates=[DAY-dt.timedelta(days=i) for i in range(1,500) if (DAY-dt.timedelta(days=i)).weekday()<5]
    prior_closes={d:100 for d in dates}
    prior_closes[DAY]=100
    history={d:{k:[100,120,99,100,100] for k in range(75)} for d in dates if d>=DAY-dt.timedelta(days=365)}
    opening={0:[101,104,100,103,40000],1:[103,107,102,106,40000],2:[106,109,105,108,40000]}
    minutes={15:[108,110,107,109,500]}
    return opening,history,prior_closes,minutes


class LiveFeatureTests(TestCase):
    def test_frozen_formula_known_values(self):
        row=build_snapshot("FIXTURE",DAY,100,*inputs())
        self.assertEqual(row["h"],109)
        self.assertEqual(row["l"],100)
        self.assertEqual(row["c"],108)
        self.assertEqual(row["m"],104.5)
        self.assertEqual(row["hist"],[100]*19+[108])
        self.assertAlmostEqual(row["ema9"],101.6)
        self.assertEqual(row["pivot"],120)
        self.assertTrue(row["repeat"])
        self.assertTrue(row["strength"])
        self.assertTrue(row["ma"])
        self.assertFalse(row["base"])
        self.assertIsNone(row["major"][0])
        self.assertEqual(row["major"][1][0],120)
        self.assertEqual(row["major"][1][3],0)
        self.assertEqual(row["bars"],{15:[108,110,107,109,500]})

    def test_future_reference_and_history_do_not_change_current_row(self):
        a=inputs(); original=build_snapshot("FIXTURE",DAY,100,*a)
        tomorrow=DAY+dt.timedelta(days=1)
        a[1][DAY]={0:[300,310,300,305,100]}
        a[1][tomorrow]={0:[300,310,300,305,100]}
        a[2][tomorrow]=999
        self.assertEqual(build_snapshot("FIXTURE",DAY,100,*a),original)

    def test_partial_prior_session_never_becomes_a_forward_filled_decision(self):
        a=inputs(); del a[1][max(a[1])][14]
        with self.assertRaisesRegex(ValueError,"historical candles"):
            build_snapshot("FIXTURE",DAY,100,*a)

    def test_unknown_history_cannot_be_interpreted_as_a_reject(self):
        a=inputs(); del a[1][min(a[1])]
        with self.assertRaisesRegex(ValueError,"historical sessions"):
            build_snapshot("FIXTURE",DAY,100,*a)

    def test_verified_extra_historical_special_session_is_retained(self):
        a=inputs()
        special=next(DAY-dt.timedelta(days=i) for i in range(1,10) if (DAY-dt.timedelta(days=i)).weekday()==6)
        a[1][special]={k:[115,115,115,115,100] for k in range(75)}
        row=build_snapshot("FIXTURE",DAY,100,*a)
        self.assertNotEqual(row["ema9"],101.6)

    def test_invalid_previous_close_and_incomplete_opening_block(self):
        a=inputs(); a[2][DAY]=101
        with self.assertRaisesRegex(ValueError,"previous-close"):
            build_snapshot("FIXTURE",DAY,100,*a)
        a=inputs(); del a[0][2]
        with self.assertRaisesRegex(ValueError,"opening candles"):
            build_snapshot("FIXTURE",DAY,100,*a)

    def test_only_known_opening_rejection_may_return_none(self):
        opening,_,_,minutes=inputs()
        opening[2]=[106,109,100,102,40000]
        self.assertIsNone(build_snapshot("FIXTURE",DAY,100,opening,{}, {},minutes))

    def test_daily_ema_seed_and_exact_recurrence(self):
        self.assertEqual(_ema([100]*200+[120],200),100+20*2/201)
        with self.assertRaisesRegex(ValueError,"warmup"):
            _ema([100]*199,200)

    def test_intraday_emas_use_truncated_final_session_interval(self):
        days=inputs()[1]
        for b in days.values():
            b[74]=[130,130,130,130,1]
        ema4,ema1=_intraday_emas(days,DAY)
        # 4H = indices 47,74; 1H = 11,23,35,47,59,71,74.
        self.assertEqual(ema4,_ema([100,130]*len(days),200))
        self.assertEqual(ema1,_ema(([100]*6+[130])*len(days),200))
