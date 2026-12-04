import unittest
from dataset_assessment.profiling import NumericAnalyzer, DateAnalyzer

class NumericTests(unittest.TestCase):
    def test_quantiles_outliers_and_domain(self):
        r = NumericAnalyzer().analyze([1, 2, 3, 4, 5, 100], domain_max=50)
        self.assertEqual(r.quantiles, {"p25": 2.0, "p50": 3.0, "p75": 5.0})
        self.assertEqual(r.quantile_method, "nearest_rank")
        self.assertEqual(r.domain_violation_count, 1)
        self.assertEqual(r.iqr_outlier_count, 1)
    def test_invalid_numeric_values(self):
        r = NumericAnalyzer().analyze([None, "", "bad", 4, 8])
        self.assertEqual((r.count, r.invalid_count), (2, 1))
        self.assertEqual(r.mean, 6.0)
    def test_bad_threshold(self):
        with self.assertRaises(ValueError):
            NumericAnalyzer().analyze([1, 2], z_threshold=0)

class DateTests(unittest.TestCase):
    def test_date_profile(self):
        r = DateAnalyzer(period="day").analyze(["2024-01-01", "2024-01-03", None, "", "bad"])
        self.assertEqual((r.valid_count, r.missing_count, r.invalid_count), (2, 2, 1))
        self.assertEqual(r.detected_format, "%Y-%m-%d")
        self.assertEqual(r.gap_days, [2])
        self.assertEqual(r.minimum, "2024-01-01T00:00:00")
    def test_ambiguous_format_is_not_guessed(self):
        r = DateAnalyzer().analyze(["2024-01-02", "03/01/2024"])
        self.assertIsNone(r.detected_format)
        self.assertTrue(r.warnings)

if __name__ == "__main__":
    unittest.main()
