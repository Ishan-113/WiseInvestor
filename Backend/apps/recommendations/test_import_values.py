from decimal import Decimal

from django.test import SimpleTestCase

from common.exceptions import ValidationError
from .services import _parse_decimal


class ImportValuesTests(SimpleTestCase):
    def test_financial_values_must_be_finite(self):
        for value in ("NaN", "sNaN", "Infinity", "-Infinity", "bad"):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                _parse_decimal(value)
        self.assertEqual(_parse_decimal(" 12.34 "), Decimal("12.34"))
        self.assertIsNone(_parse_decimal(""))
