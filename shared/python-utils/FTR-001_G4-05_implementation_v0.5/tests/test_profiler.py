import math
import unittest
from dataset_assessment.profiling import DatasetProfiler, ProfilingConfig

class DatasetProfilerTests(unittest.TestCase):
    def test_counts_missing_numeric_and_duplicates(self):
        rows = [
            {"id": 1, "amount": 10, "category": "A"},
            {"id": 2, "amount": 20, "category": "A"},
            {"id": 3, "amount": None, "category": "B"},
            {"id": 3, "amount": None, "category": "B"},
        ]
        result = DatasetProfiler(ProfilingConfig(candidate_key_columns=("id",))).profile(rows)
        self.assertEqual(result.row_count, 4)
        self.assertEqual(result.column_count, 3)
        self.assertEqual(result.full_row_duplicate_count, 1)
        self.assertEqual(result.columns["amount"].missing_count, 2)
        self.assertEqual(result.columns["amount"].mean, 15.0)
        self.assertEqual(result.columns["category"].distinct_count, 2)
        self.assertEqual(result.candidate_keys[0]["finding"], "not_unique")

    def test_empty_and_whitespace_are_missing(self):
        result = DatasetProfiler().profile([{"x": ""}, {"x": "   "}, {"x": "v"}])
        self.assertEqual(result.columns["x"].missing_count, 2)

    def test_configured_missing_marker(self):
        result = DatasetProfiler(ProfilingConfig(missing_markers=frozenset({"unknown"}))).profile(
            [{"x": "unknown"}, {"x": "known"}]
        )
        self.assertEqual(result.columns["x"].missing_count, 1)

    def test_unique_candidate_key_is_not_business_certification(self):
        result = DatasetProfiler(ProfilingConfig(candidate_key_columns=("id",))).profile(
            [{"id": 1}, {"id": 2}]
        )
        candidate = result.candidate_keys[0]
        self.assertEqual(candidate["finding"], "candidate_unique_key")
        self.assertFalse(candidate["business_semantics_confirmed"])

    def test_source_rows_are_not_mutated(self):
        source = [{"x": 1}, {"x": 2}]
        before = [row.copy() for row in source]
        DatasetProfiler().profile(source)
        self.assertEqual(source, before)

if __name__ == "__main__":
    unittest.main()
