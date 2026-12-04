import unittest
from dataset_assessment.profiling.inference import RelationshipAnalyzer, QualityEvaluator


class RelationshipReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.tables = {
            "customers": [{"customer_id": 1}, {"customer_id": 2}],
            "orders": [{"customer_id": 1}, {"customer_id": 2}, {"customer_id": 9}],
        }
        self.analyzer = RelationshipAnalyzer()
        self.candidate = {
            "parent_table": "customers", "parent_column": "customer_id",
            "child_table": "orders", "child_column": "customer_id",
            "discovery_evidence": ["exact_overlap"], "discovery_overlap_percent": 66.67,
        }

    def test_dedup_merges_evidence(self):
        second = dict(self.candidate, discovery_evidence=["name_signal"], discovery_overlap_percent=80)
        result = self.analyzer.deduplicate_candidates([self.candidate, second])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["duplicate_candidate_count"], 2)
        self.assertEqual(set(result[0]["discovery_evidence"]), {"exact_overlap", "name_signal"})
        self.assertEqual(result[0]["discovery_overlap_percent"], 80)

    def test_declared_relationship_is_contradicted_by_unmatched_values(self):
        inferred = self.analyzer.analyze(self.tables, [self.candidate])
        result = self.analyzer.reconcile_declared(self.tables, [self.candidate], inferred)[0]
        self.assertEqual(result["reconciliation_status"], "declared_contradicted")
        self.assertIn("unmatched_child_values_observed", result["rejection_reasons"])
        self.assertFalse(result["business_relationship_confirmed"])

    def test_declared_relationship_supported_when_full_coverage(self):
        tables = {"customers": [{"customer_id": 1}, {"customer_id": 2}],
                  "orders": [{"customer_id": 1}, {"customer_id": 2}]}
        inferred = self.analyzer.analyze(tables, [self.candidate])
        result = self.analyzer.reconcile_declared(tables, [self.candidate], inferred)[0]
        self.assertEqual(result["reconciliation_status"], "declared_supported_by_observed_data")

    def test_missing_declared_column_reported(self):
        declared = [dict(self.candidate, parent_column="unknown_id")]
        result = self.analyzer.reconcile_declared(self.tables, declared, [])[0]
        self.assertEqual(result["reconciliation_status"], "declared_not_found")
        self.assertIn("declared_column_not_found", result["rejection_reasons"])

    def test_duplicate_declaration_reported(self):
        results = self.analyzer.reconcile_declared(self.tables, [self.candidate, self.candidate], [])
        self.assertEqual(results[1]["reconciliation_status"], "duplicate_declaration")


class QualityRuleValidationTests(unittest.TestCase):
    def setUp(self):
        self.evaluator = QualityEvaluator()
        self.rows = [{"id": 1, "amount": 10, "status": "ok", "updated": "2024-01-01"}]

    def test_rejects_unknown_field(self):
        with self.assertRaisesRegex(ValueError, "unknown field"):
            self.evaluator.evaluate(self.rows, {"required_fields": {"missing": True}})

    def test_rejects_empty_unique_key(self):
        with self.assertRaises(ValueError):
            self.evaluator.evaluate(self.rows, {"unique_keys": [[]]})

    def test_rejects_string_allowed_values(self):
        with self.assertRaises(TypeError):
            self.evaluator.evaluate(self.rows, {"allowed_values": {"status": "ok"}})

    def test_rejects_inverted_numeric_bounds(self):
        with self.assertRaises(ValueError):
            self.evaluator.evaluate(self.rows, {"numeric_bounds": {"amount": {"min": 20, "max": 10}}})

    def test_rejects_malformed_consistency_check(self):
        with self.assertRaises(ValueError):
            self.evaluator.evaluate(self.rows, {"consistency_checks": [{"left": "status"}]})

    def test_rejects_invalid_freshness_age(self):
        with self.assertRaises(ValueError):
            self.evaluator.evaluate(self.rows, {"freshness": {"field": "updated", "as_of": "2024-01-02", "max_age_days": -1}})

    def test_rejects_unknown_composite_dimension(self):
        with self.assertRaises(ValueError):
            self.evaluator.evaluate(self.rows, {"composite_weights": {"accuracy": 1}})

    def test_rejects_non_positive_weight(self):
        with self.assertRaises(ValueError):
            self.evaluator.evaluate(self.rows, {"composite_weights": {"validity": 0}})


if __name__ == "__main__":
    unittest.main()
