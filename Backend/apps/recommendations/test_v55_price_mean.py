"""Verify the V55 SMA mean's exact semantics, including near-threshold prices."""
from decimal import Decimal
from fractions import Fraction
import math
import random
import statistics
import struct

from django.test import SimpleTestCase

from .v55.engine import _price_mean


class V55PriceMeanTests(SimpleTestCase):
    def assert_exact_mean(self, values):
        expected = statistics.mean(values)
        actual = _price_mean(values)
        self.assertIs(type(actual), type(expected))
        if isinstance(expected, float):
            self.assertEqual(struct.pack("d", actual), struct.pack("d", expected))
        else:
            self.assertEqual(actual, expected)

    def test_exact_integer_float_and_mixed_means(self):
        for values in ([1, 2, 3], [1, 2], [2**100, 2**100], [1., 2, 3],
                       [-0., -0.], [100.01]*9, [1e300, -1e300, 1e-300],
                       [float.fromhex("0x0.0000000000001p-1022"), 0.],
                       [2**60 + 1, 2**60 + 2, 2**60 + 3],
                       [Decimal("100.01"), Decimal("100.02")],
                       [Fraction(1, 3), Fraction(2, 3)]):
            with self.subTest(values=values):
                self.assert_exact_mean(values)

    def test_random_exact_mean_across_magnitude_and_mixed_types(self):
        rng = random.Random(55)
        for _ in range(1_000):
            values = [rng.choice([rng.randint(-2**60, 2**60),
                                  rng.uniform(-1, 1)*2.**rng.randint(-1000, 1000),
                                  rng.randrange(100_000)/100])
                      for _ in range(rng.randint(1, 9))]
            self.assert_exact_mean(values)

    def test_special_values_and_empty_inputs_use_stdlib(self):
        self.assertTrue(math.isnan(_price_mean([100., float("nan")])))
        self.assert_exact_mean([float("inf"), 100.])
        with self.assertRaises(statistics.StatisticsError):
            _price_mean([])
