import unittest
from dataset_assessment.profiling.inference import RelationshipAnalyzer, GrainInferer, QualityEvaluator

class RelationshipTests(unittest.TestCase):
    def test_exact_relationship_and_no_confirmation(self):
        tables = {"orders": [{"order_id": 1}, {"order_id": 2}], "items": [{"order_id": 1}, {"order_id": 1}, {"order_id": 2}, {"order_id": None}]}
        result = RelationshipAnalyzer().analyze(tables, [{"parent_table":"orders", "parent_column":"order_id", "child_table":"items", "child_column":"order_id"}])[0]
        self.assertEqual(result["referential_coverage_percent"], 100.0)
        self.assertEqual(result["classification"], "strong_inferred")
        self.assertFalse(result["business_relationship_confirmed"])
        self.assertEqual(result["cardinality"], "many_to_one")
    def test_unmatched_child_values_reduce_coverage(self):
        tables = {"p": [{"id": 1}], "c": [{"id": 1}, {"id": 9}]}
        r = RelationshipAnalyzer().analyze(tables, [{"parent_table":"p", "parent_column":"id", "child_table":"c", "child_column":"id"}])[0]
        self.assertEqual(r["referential_coverage_percent"], 50.0)
        self.assertEqual(r["unmatched_distinct_child_values"], 1)

    def test_candidate_discovery_uses_exact_overlap_and_name_evidence(self):
        tables = {
            "customers": [{"customer_id": 1}, {"customer_id": 2}, {"customer_id": 3}],
            "orders": [{"customer_id": 1}, {"customer_id": 1}, {"customer_id": 3}],
        }
        candidates = RelationshipAnalyzer().discover_candidates(tables)
        match = next(c for c in candidates if c["parent_table"] == "customers" and c["child_table"] == "orders")
        self.assertEqual(match["discovery_overlap_percent"], 100.0)
        self.assertIn("parent_values_unique", match["discovery_evidence"])
        self.assertTrue(match["human_review_required"])

    def test_cardinality_is_one_to_one_when_child_values_are_unique(self):
        tables = {"parent": [{"id": 1}, {"id": 2}], "child": [{"parent_id": 1}, {"parent_id": 2}]}
        result = RelationshipAnalyzer().analyze(tables, [{"parent_table":"parent", "parent_column":"id", "child_table":"child", "child_column":"parent_id"}])[0]
        self.assertEqual(result["cardinality"], "one_to_one")
        self.assertEqual(result["cardinality_direction"], "child_to_parent")

    def test_candidate_discovery_threshold_is_validated(self):
        with self.assertRaises(ValueError):
            RelationshipAnalyzer().discover_candidates({}, min_overlap_percent=101)

class GrainQualityTests(unittest.TestCase):
    def test_grain_uses_candidate_key_not_table_name(self):
        rows = [{"line_id": 1}, {"line_id": 2}]
        keys = [{"fields":["line_id"], "finding":"candidate_unique_key"}]
        r = GrainInferer().infer("orders", rows, keys)
        self.assertIn("line_id", r["candidate_description"])
        self.assertFalse(r["semantic_grain_confirmed"])
    def test_unconfigured_quality_dimensions_not_assessed(self):
        rows = [{"id":1,"status":"ok"}, {"id":1,"status":"bad"}]
        r = QualityEvaluator().evaluate(rows, {"required_fields":{"status":True}, "allowed_values":{"status":{"ok"}}, "unique_keys":[["id"]]})
        self.assertEqual(r["dimensions"]["completeness"]["score_percent"], 100.0)
        self.assertEqual(r["dimensions"]["validity"]["score_percent"], 50.0)
        self.assertEqual(r["dimensions"]["uniqueness"]["score_percent"], 50.0)
        self.assertEqual(r["dimensions"]["integrity"]["status"], "not_assessed")
        self.assertIsNone(r["composite_score_percent"])
    def test_composite_only_when_explicitly_weighted(self):
        r = QualityEvaluator().evaluate([{"x":1}], {"required_fields":{"x":True}, "composite_weights":{"completeness":1,"integrity":1}})
        self.assertEqual(r["composite_score_percent"], 100.0)
        self.assertEqual(r["composite_status"], "configured_partial")
    def test_invalid_numeric_values_fail_validity_rule(self):
        r = QualityEvaluator().evaluate([{"amount":"10"}, {"amount":"bad"}], {"numeric_bounds":{"amount":{"min":0,"max":20}}})
        self.assertEqual(r["dimensions"]["validity"]["score_percent"], 50.0)
    def test_freshness_requires_explicit_expectation(self):
        r = QualityEvaluator().evaluate([{"updated":"2024-01-01"}, {"updated":"2023-01-01"}], {"freshness":{"field":"updated", "as_of":"2024-01-05", "max_age_days":10}})
        self.assertEqual(r["dimensions"]["timeliness_freshness"]["score_percent"], 50.0)

if __name__ == "__main__": unittest.main()
