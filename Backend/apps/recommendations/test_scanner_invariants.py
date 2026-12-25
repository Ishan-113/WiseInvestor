"""Deterministic bounded synthetic scanner checks; no broker or private data."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import random
from unittest.mock import patch

from django.test import SimpleTestCase

from .options_radar import engine as radar
from .test_options_radar import snapshot
from .v55 import paper
from .v55.engine import signal


SEED = 20261225
START = datetime(2026, 12, 24, 9, 15, tzinfo=paper.IST)
CLOCK = START + timedelta(minutes=15, seconds=10)


class ScannerInvariants(SimpleTestCase):
    def test_quote_freshness_against_integer_microsecond_oracle(self):
        rng = random.Random(SEED)
        # Explicit boundary values plus a fixed uniform sample on each side.
        ages = [-1, 0, 1, 89_999_999, 90_000_000, 90_000_001]
        ages.extend(rng.randrange(-30_000_000, 120_000_001) for _ in range(120))
        for age in ages:
            stamp = CLOCK-timedelta(microseconds=age)
            for wire in (stamp.isoformat(), stamp.astimezone(timezone.utc).isoformat(), stamp.replace(tzinfo=None).isoformat()):
                with self.subTest(age=age, wire=wire):
                    # Expected result comes directly from generated offset, not a reparse.
                    self.assertEqual(paper.current_quote({'timestamp':wire}, CLOCK), 0<=age<=90_000_000)

    def test_opening_quote_physical_values_are_validated(self):
        good = {'timestamp':CLOCK.isoformat(),'ohlc':{'close':100,'high':103},'volume':200000}
        self.assertIsNone(paper.opening_quote_issue(good, CLOCK))
        # Zero volume is a valid observation, but impossible negative volume or prior close are data gaps.
        zero = dict(good, volume=0)
        self.assertIsNone(paper.opening_quote_issue(zero, CLOCK))
        for bad in (dict(good,volume=-1),dict(good,ohlc={'close':0,'high':103}),dict(good,ohlc={'close':-1,'high':103}),dict(good,ohlc={'close':100,'high':-1})):
            with self.subTest(bad=bad):
                self.assertEqual(paper.opening_quote_issue(bad, CLOCK),'Malformed quote price or volume')
        with patch.object(paper,'now',return_value=CLOCK):
            bad=dict(good,volume=-1)
            valid,gaps,diag=paper.collect_opening_quotes(lambda *a,**kw:{'NSE:F':bad},['F'],START,lambda *a,**kw:None)
        self.assertEqual(valid,{})
        self.assertEqual(set(gaps),{'F'})
        self.assertEqual(diag['remaining_count'],1)

    def test_candle_maps_order_independent_and_exclude_future_and_prior_rows(self):
        rng=random.Random(SEED+1)
        for _ in range(60):
            step=rng.choice((1,5))
            limit=step*rng.randrange(1,20)
            expected={}
            rows=[]
            for k in range(0,limit,step):
                base=rng.randrange(100,1000)
                vals=[base,base+2,base-1,base+1,rng.randrange(1,500000)]
                stamp=START+timedelta(minutes=k)
                expected[k//step]=vals
                rows += [[stamp.isoformat(),*vals],[stamp.astimezone(timezone.utc).isoformat(),*vals]]
            # Right-boundary timestamp is uncompleted; previous-day row is not today's candle.
            extra=[100,101,99,100,10]
            rows.extend([[(START+timedelta(minutes=limit)).isoformat(),*extra],[(START-timedelta(days=1)).isoformat(),*extra]])
            rng.shuffle(rows)
            actual=paper.candles(lambda *a,**kw:{'candles':rows},1,START,limit,step)
            self.assertEqual(dict(actual),{START.date():expected})

    def test_breakout_is_prefix_causal_and_midpoint_clearance_is_hard_gate(self):
        rng=random.Random(SEED+2)
        for _ in range(80):
            h=rng.randrange(125,1000)
            m=h-5
            k=rng.randrange(16,25)
            # First breakout is constructed at one known minute, independent of future bars.
            prefix={i:[h-2,h,h-3,h-1] for i in range(15,k)}
            entry=[h-1,h+2,h-2,h+1]
            target=(h+.01)*1.02
            event=dict(s='F',h=h,m=m,t=target,bars={**prefix,k:entry})
            result=signal(event)
            self.assertEqual((result['i'],result['e']), (k,h+.01))
            self.assertAlmostEqual(result['room'], .02)
            extension={i:[h+1,h+100,h-9,h+10] for i in range(k+1,40)}
            changed=signal(dict(event,bars={**event['bars'],**extension}))
            self.assertEqual((changed['i'],changed['e'],changed['stop'],changed['t']), (result['i'],result['e'],result['stop'],result['t']))
            blocked=dict(event,bars={**event['bars'],k-1:[h-2,h,m,h-1]})
            self.assertIsNone(signal(blocked))
            self.assertIsNone(signal(dict(event,t=(h+.01)*1.009)))
            # No future bar can replace a missing minute before the first breakout.
            gap=dict(event['bars']); del gap[k-1]
            self.assertIsNone(signal(dict(event,bars={**gap,**extension})))

    def test_options_permutation_and_chain_timestamp_invariants(self):
        rng=random.Random(SEED+3)
        eligible=0
        for i in range(60):
            s=snapshot()
            # Keep known-good pricing and IV, vary OI using exact small integers, preserving coverage.
            for row in s['chain']:
                for typ in ('CE','PE'):
                    row[typ]['oi']+=rng.randrange(1,100)
                    row[typ]['oi_change']=rng.randrange(-100,101)
            original=radar.analyze(s, datetime.fromisoformat(s['observed_at']))
            eligible+=int(original.get('eligible',False))
            reordered=deepcopy(s);rng.shuffle(reordered['chain'])
            self.assertEqual(radar.analyze(reordered,datetime.fromisoformat(s['observed_at'])),original)
            # A future/old quote anywhere in the chain cannot influence OI, even when not ATM.
            mutated=deepcopy(s); clock=datetime.fromisoformat(s['observed_at'])
            row=mutated['chain'][rng.randrange(len(mutated['chain']))]
            row[rng.choice(('CE','PE'))]['observed_at']=(clock+timedelta(seconds=1 if i%2 else -91)).isoformat()
            result=radar.analyze(mutated,clock)
            self.assertFalse(result['eligible']);self.assertNotIn('pcr',result)
        # Ensure invariants include actually eligible analytical snapshots, not only rejects.
        self.assertGreater(eligible,0)

    def test_options_duplicate_contract_is_rejected_before_oi_aggregation(self):
        s=snapshot();clock=datetime.fromisoformat(s['observed_at'])
        # Non-ATM far contract is duplicated under another strike; this is a malformed chain,
        # regardless of whether either duplicate appears in a chosen spread's legs.
        s['chain'][0]['CE']['contract']=s['chain'][1]['CE']['contract']
        s['chain'][0]['CE']['oi']=10000000
        result=radar.analyze(s,clock)
        self.assertFalse(result['eligible'])
        self.assertEqual(result['reason'],'Duplicate option contract')
        self.assertNotIn('pcr',result)
        for contract in ('', ' ', None, True, ' '+s['chain'][1]['CE']['contract']+' '):
            invalid=snapshot(); invalid['chain'][0]['CE']['contract']=contract
            result=radar.analyze(invalid,clock)
            self.assertFalse(result['eligible'])
            self.assertEqual(result['reason'],'Invalid option contract')
            self.assertNotIn('pcr',result)
