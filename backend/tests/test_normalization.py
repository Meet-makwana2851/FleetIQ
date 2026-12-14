import unittest
from decimal import Decimal
from app.normalization import normalize_date, normalize_numeric


class NormalizationTests(unittest.TestCase):
    def test_meters_convert_to_kilometres(self):
        self.assertEqual(Decimal(normalize_numeric("distance_km", "1250", "m")), Decimal("1.250"))

    def test_us_gallons_convert_to_litres(self):
        self.assertEqual(Decimal(normalize_numeric("litres", "2", "us_gallon")), Decimal("7.570823568"))

    def test_currency_requires_inr(self):
        with self.assertRaisesRegex(ValueError, "Unknown unit"):
            normalize_numeric("amount_inr", "100", "usd")

    def test_rejects_non_finite_values(self):
        with self.assertRaisesRegex(ValueError, "finite"):
            normalize_numeric("distance_km", "NaN", "km")

    def test_indian_date_order_is_explicit(self):
        self.assertEqual(normalize_date("03/04/2026"), "2026-04-03")


if __name__ == "__main__":
    unittest.main()
