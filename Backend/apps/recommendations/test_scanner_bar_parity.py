"""Synthetic bar aggregation parity across the three frozen scanner paths."""
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
import math
import random
import struct
import unittest
from unittest.mock import patch

from .v55 import paper, rules
from .weighted_risky import engine as weighted
from .hybrid_v55 import engine as hybrid
from .hybrid_v55.forward_decisions import inspect_prefix
from .test_hybrid_forward_decisions import fixture, compression, DAY


def original_bar(b):
    return b[0][0], max(x[1] for x in b), min(x[2] for x in b), b[-1][3], sum(x[4] for x in b)


class ScannerBarParity(unittest.TestCase):
    def assert_same_bar(self, rows):
        old, new = original_bar(rows), rules.bar(rows)
        for expected, actual in zip(old, new):
            self.assertIs(type(actual), type(expected))
            if isinstance(expected, float):
                self.assertEqual(struct.pack("d", expected), struct.pack("d", actual))
            else:
                self.assertEqual(expected, actual)

    def test_random_float_and_integer_bars(self):
        rng = random.Random(20261226)
        for n in (1, 3, 5, 12, 75):
            for _ in range(100):
                rows = []
                for i in range(n):
                    price = rng.uniform(100, 1000)
                    rows.append([price, price+1, price-2, price+.5,
                                 rng.choice([rng.randrange(200000), rng.random()*1e6, 0.])])
                self.assert_same_bar(rows)
                self.assert_same_bar(tuple(tuple(row) for row in rows))

    def test_types_extra_fields_and_float_sum_boundaries(self):
        rows = [[1., 2., -0., .5, 1e16], [2., 3., 0., 3., 1.], [1., 4., -0., 2., -1e16]]
        self.assert_same_bar(rows)
        self.assert_same_bar([[-0., -0., -0., -0., -0.], [0., 0., 0., 0., 0.]])
        self.assert_same_bar([[math.nan, math.nan, math.nan, math.nan, 1.], [1., 2., 0., 1., 2.]])
        for T in (Decimal, Fraction):
            self.assert_same_bar([[T('100.1'), T('101'), T('99'), T('100'), T('0.1'), 'extra'],
                                  [T('100'), T('101'), T('99'), T('100'), T('0.2'), 'extra']])
        for rows in ([], [[1,2,3,4]], [[1,2,3,4,5], [1,2,3]]):
            with self.assertRaises(Exception) as old:
                original_bar(rows)
            with self.assertRaises(type(old.exception)):
                rules.bar(rows)

    def test_history_screen_gaps_and_rejections_match(self):
        rng = random.Random(20261226)
        day = date(2026, 12, 24)
        opening = [[104,106.5,103.5,106,100000], [106,108,106,107.5,200000], [107.5,110,107,109.5,300000]]
        outputs = []
        for j in range(12):
            history = {}
            for d in range(1,61):
                bars = {}
                for k in range(75):
                    if k>=3 and rng.random()<.05:
                        continue
                    p = 100+rng.random()*10
                    bars[k] = [p,p+1.4,p-.1,p+1.2,rng.randrange(100000,300000)]
                history[day-timedelta(days=d)] = bars
            if j%3==0:
                history[day-timedelta(days=1)].pop(1)
            prev = 102 if j%4 else 110
            def evaluate():
                decisions, resistance = {}, {}
                result = paper.candidate('FIXTURE',prev,day,opening,history,decisions,resistance)
                return result,decisions,resistance
            actual = evaluate()
            with patch.object(paper,'bar',original_bar), patch.object(rules,'bar',original_bar):
                expected = evaluate()
            self.assertEqual(repr(expected),repr(actual))
            outputs.append(actual[0] is not None)
        self.assertTrue(any(outputs))
        self.assertFalse(all(outputs))

    def test_hybrid_and_weighted_replay_and_diagnostics_match(self):
        x, y = fixture('WEIGHTED'), compression('COMPRESSION')
        def evaluate():
            w,wd = weighted.prepare([x,y],DAY,DAY)
            c,cd = hybrid.prepare_compression([x,y],DAY,DAY)
            routed = hybrid.route({},w,c)
            return (wd,cd,hybrid.replay(routed),inspect_prefix(DAY,25, ['WEIGHTED'], {'WEIGHTED':None}, {'WEIGHTED':x}))
        actual = evaluate()
        with patch.object(rules,'bar',original_bar):
            expected = evaluate()
        self.assertEqual(repr(actual),repr(expected))
        self.assertTrue(actual[2][1])
