"""Evidence-based candidate relationship and row-grain inference."""
from datetime import date, datetime, timedelta
import re
from difflib import SequenceMatcher
from typing import Any, Mapping, Sequence


def _missing(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _normalise(value: Any) -> str:
    return str(value).strip()


def _type_family(values: Sequence[Any]) -> str:
    present = [v for v in values if not _missing(v)]
    if not present:
        return "empty"
    if all(isinstance(v, bool) for v in present):
        return "boolean"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in present):
        return "numeric"
    if all(isinstance(v, str) for v in present):
        return "string"
    return "mixed"


class RelationshipAnalyzer:
    """Discovers and checks relationship candidates; findings are never business-confirmed."""

    @staticmethod
    def _tokens(value: str) -> set[str]:
        return {part for part in re.split(r"[^a-z0-9]+", value.casefold()) if part}

    @classmethod
    def _name_signals(cls, parent_table: str, parent_col: str, child_table: str, child_col: str) -> dict[str, Any]:
        parent_tokens = cls._tokens(parent_table)
        parent_col_tokens = cls._tokens(parent_col)
        child_tokens = cls._tokens(child_col)
        # Common key suffixes are removed only for comparing semantic stems.
        parent_stem = parent_col.casefold().removesuffix("_id").removesuffix("id").strip("_")
        child_stem = child_col.casefold().removesuffix("_id").removesuffix("id").strip("_")
        child_table_stem = child_table.casefold().rstrip("s")
        exact_or_suffix = parent_col.casefold() == child_col.casefold() or child_col.casefold().endswith(parent_col.casefold())
        table_key_signal = bool(parent_table.casefold() in child_col.casefold() or child_table_stem in parent_stem or parent_stem in child_stem)
        token_overlap = bool(parent_tokens & child_tokens or parent_col_tokens & child_tokens)
        similarity = SequenceMatcher(None, parent_col.casefold(), child_col.casefold()).ratio()
        return {"exact_or_suffix_name": exact_or_suffix, "table_key_name_signal": table_key_signal,
                "token_overlap_signal": token_overlap, "name_similarity_ratio": round(similarity, 3)}

    def discover_candidates(self, tables: Mapping[str, Sequence[Mapping[str, Any]]],
                            min_overlap_percent: float = 90.0,
                            include_low_confidence: bool = False) -> list[dict[str, Any]]:
        """Generate reviewable parent/child pairs from type, uniqueness, name and overlap evidence.

        Thresholds are caller-configurable and are discovery filters, not calibrated probabilities.
        """
        if not 0.0 <= min_overlap_percent <= 100.0:
            raise ValueError("min_overlap_percent must be between 0 and 100")
        schemas = {}
        for table_name, rows in tables.items():
            columns = set().union(*(row.keys() for row in rows)) if rows else set()
            schemas[table_name] = {column: [row.get(column) for row in rows] for column in columns}
        proposed = []
        for parent_table, parent_columns in schemas.items():
            for parent_col, parent_values in parent_columns.items():
                parent_non_null = [_normalise(v) for v in parent_values if not _missing(v)]
                parent_set = set(parent_non_null)
                if not parent_non_null or len(parent_set) != len(parent_non_null):
                    continue
                parent_family = _type_family(parent_values)
                for child_table, child_columns in schemas.items():
                    if child_table == parent_table:
                        continue
                    for child_col, child_values in child_columns.items():
                        child_non_null = [_normalise(v) for v in child_values if not _missing(v)]
                        if not child_non_null or _type_family(child_values) != parent_family:
                            continue
                        matched = sum(value in parent_set for value in child_non_null)
                        overlap = matched / len(child_non_null) * 100.0
                        names = self._name_signals(parent_table, parent_col, child_table, child_col)
                        name_signal = (names["exact_or_suffix_name"] or names["table_key_name_signal"]
                                       or names["token_overlap_signal"] or names["name_similarity_ratio"] >= 0.72)
                        if overlap < min_overlap_percent and not (include_low_confidence and name_signal):
                            continue
                        if not name_signal and not include_low_confidence:
                            continue
                        evidence = []
                        if len(parent_set) == len(parent_non_null): evidence.append("parent_values_unique")
                        evidence.append("type_family_compatible")
                        evidence.append("exact_child_value_overlap")
                        if name_signal: evidence.append("column_or_table_name_signal")
                        proposed.append({"parent_table": parent_table, "parent_column": parent_col,
                                         "child_table": child_table, "child_column": child_col,
                                         "discovery_evidence": evidence, "name_signals": names,
                                         "discovery_overlap_percent": round(overlap, 2),
                                         "discovery_method": "exact_full_scan_candidate_generation",
                                         "human_review_required": True})
        proposed.sort(key=lambda item: (-item["discovery_overlap_percent"], item["parent_table"],
                                        item["parent_column"], item["child_table"], item["child_column"]))
        return proposed

    @staticmethod
    def _relationship_key(item: Mapping[str, Any]) -> tuple[str, str, str, str]:
        return (str(item["parent_table"]), str(item["parent_column"]),
                str(item["child_table"]), str(item["child_column"]))

    def deduplicate_candidates(self, candidates: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        """Collapse repeated relationship pairs while preserving merged discovery evidence."""
        merged: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        for candidate in candidates:
            key = self._relationship_key(candidate)
            if key not in merged:
                merged[key] = dict(candidate)
                merged[key]["discovery_evidence"] = list(dict.fromkeys(candidate.get("discovery_evidence", [])))
                merged[key]["duplicate_candidate_count"] = 1
                continue
            current = merged[key]
            current["duplicate_candidate_count"] += 1
            current["discovery_evidence"] = list(dict.fromkeys(
                current.get("discovery_evidence", []) + candidate.get("discovery_evidence", [])))
            current["discovery_overlap_percent"] = max(
                current.get("discovery_overlap_percent", 0),
                candidate.get("discovery_overlap_percent", 0))
            current["human_review_required"] = True
        return [merged[k] for k in sorted(merged)]

    def reconcile_declared(self, tables: Mapping[str, Sequence[Mapping[str, Any]]],
                           declared: Sequence[Mapping[str, str]],
                           inferred: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
        """Compare declared dictionary relationships with observed inference evidence.

        This validates structural evidence only; it never certifies business semantics.
        """
        inferred_map = {self._relationship_key(x): x for x in self.deduplicate_candidates(inferred)}
        results = []
        seen = set()
        for declaration in declared:
            key = self._relationship_key(declaration)
            if key in seen:
                results.append({**dict(declaration), "reconciliation_status": "duplicate_declaration",
                                "rejection_reasons": ["The same declared relationship appears more than once."],
                                "human_review_required": True, "business_relationship_confirmed": False})
                continue
            seen.add(key)
            parent_table, parent_col, child_table, child_col = key
            reasons = []
            if parent_table not in tables or child_table not in tables:
                reasons.append("declared_table_not_found")
            elif any(parent_col not in row for row in tables[parent_table]) or any(child_col not in row for row in tables[child_table]):
                reasons.append("declared_column_not_found")
            observed = inferred_map.get(key)
            if reasons:
                status = "declared_not_found"
                evidence = None
            elif observed is None:
                status = "declared_not_observed"
                evidence = None
                reasons.append("No matching inferred candidate was supplied; absence is not proof of invalidity.")
            else:
                evidence = dict(observed)
                if not observed.get("type_compatible", True):
                    reasons.append("incompatible_observed_type_families")
                if observed.get("parent_duplicate_rows", 0) > 0:
                    reasons.append("declared_parent_key_not_unique")
                coverage = observed.get("referential_coverage_percent")
                if coverage is not None and coverage < 100.0:
                    reasons.append("unmatched_child_values_observed")
                if reasons:
                    status = "declared_contradicted"
                elif coverage == 100.0:
                    status = "declared_supported_by_observed_data"
                else:
                    status = "declared_partially_supported"
            results.append({**dict(declaration), "reconciliation_status": status,
                            "rejection_reasons": reasons, "observed_evidence": evidence,
                            "human_review_required": True, "business_relationship_confirmed": False})
        return results

    def analyze(self, tables: Mapping[str, Sequence[Mapping[str, Any]]], candidates: Sequence[Mapping[str, str]]) -> list[dict[str, Any]]:
        findings = []
        for candidate in candidates:
            parent_table, parent_col = candidate["parent_table"], candidate["parent_column"]
            child_table, child_col = candidate["child_table"], candidate["child_column"]
            if parent_table not in tables or child_table not in tables:
                raise KeyError("Candidate relationship references an unknown table")
            parent_rows, child_rows = tables[parent_table], tables[child_table]
            if any(parent_col not in r for r in parent_rows) or any(child_col not in r for r in child_rows):
                raise KeyError("Candidate relationship references an unknown column")
            parent_values = [_normalise(r[parent_col]) for r in parent_rows if not _missing(r[parent_col])]
            child_values = [_normalise(r[child_col]) for r in child_rows if not _missing(r[child_col])]
            parent_set, child_set = set(parent_values), set(child_values)
            parent_duplicate_rows = len(parent_values) - len(parent_set)
            unmatched = child_set - parent_set
            coverage = (sum(v in parent_set for v in child_values) / len(child_values) * 100.0) if child_values else None
            parent_family = _type_family([r[parent_col] for r in parent_rows])
            child_family = _type_family([r[child_col] for r in child_rows])
            compatible = parent_family == child_family or "empty" in (parent_family, child_family)
            name_signal = parent_col.casefold() == child_col.casefold() or child_col.casefold().endswith(parent_col.casefold())
            if not compatible or parent_duplicate_rows:
                classification, confidence = "rejected", "low"
            elif coverage == 100.0 and name_signal:
                classification, confidence = "strong_inferred", "high"
            elif coverage is not None and coverage >= 90.0 and name_signal:
                classification, confidence = "possible", "medium"
            elif coverage == 100.0:
                classification, confidence = "possible", "medium"
            else:
                classification, confidence = "possible", "low"
            findings.append({
                "parent_table": parent_table, "parent_column": parent_col,
                "child_table": child_table, "child_column": child_col,
                "parent_rows_scanned": len(parent_rows), "child_rows_scanned": len(child_rows),
                "parent_non_null_distinct": len(parent_set), "parent_duplicate_rows": parent_duplicate_rows,
                "child_null_rows": len(child_rows) - len(child_values),
                "child_non_null_rows": len(child_values), "matched_child_rows": sum(v in parent_set for v in child_values),
                "unmatched_distinct_child_values": len(unmatched), "referential_coverage_percent": coverage,
                "type_compatible": compatible, "name_similarity_signal": name_signal,
                "method": "exact_normalized_string_membership", "scan_coverage": "full",
                "classification": classification, "confidence": confidence,
                "cardinality": ("one_to_one" if not parent_duplicate_rows and len(child_values) == len(child_set)
                                else "many_to_one" if not parent_duplicate_rows else "undetermined"),
                "cardinality_direction": "child_to_parent",
                "relationship_status": "inferred_candidate",
                "business_relationship_confirmed": False,
                "limitations": ["String-normalized comparison; semantic compatibility requires human review."]
            })
        return findings


class GrainInferer:
    """Produces structural row-grain hypotheses; never derives semantics from filenames."""

    def infer(self, table_name: str, rows: Sequence[Mapping[str, Any]],
              candidate_keys: Sequence[Mapping[str, Any]],
              relationships: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
        viable = [k for k in candidate_keys if k.get("finding") == "candidate_unique_key"]
        if viable:
            keys = [k["fields"] for k in viable]
            confidence = "high" if len(keys) == 1 else "medium"
            observation = "One or more configured field sets are non-null and unique in the scanned rows."
            proposal = f"One row per distinct combination of {', '.join(keys[0])}" if len(keys) == 1 else "One row per candidate key combination (multiple candidates)"
        elif rows:
            repeated = [name for name in rows[0] if len({_normalise(r.get(name)) for r in rows if not _missing(r.get(name))}) < len([r for r in rows if not _missing(r.get(name))])]
            keys, confidence = [], "low"
            observation = "No configured candidate key passed exact uniqueness and null checks."
            proposal = "Row grain undetermined; repeated values observed in: " + (", ".join(repeated[:5]) or "no tested fields")
        else:
            keys, confidence, observation, proposal = [], "low", "No rows were available.", "Row grain not assessable"
        related = [f"{r['child_column']} → {r['parent_table']}.{r['parent_column']}" for r in relationships
                   if r.get("child_table") == table_name]
        return {"table": table_name, "candidate_description": proposal,
                "supporting_observations": [observation], "candidate_keys": keys,
                "relationship_signals": related, "confidence": confidence,
                "human_confirmation": "required", "semantic_grain_confirmed": False,
                "limitations": ["Structural uniqueness does not establish business meaning."]}


class QualityEvaluator:
    """Evaluates only explicitly configured rules; unconfigured dimensions stay not assessed."""
    DIMENSIONS = ("completeness", "uniqueness", "validity", "consistency", "integrity", "timeliness_freshness")

    def _validate_rules(self, rows: Sequence[Mapping[str, Any]], rules: Mapping[str, Any]) -> None:
        if not isinstance(rules, Mapping):
            raise TypeError("rules must be a mapping")
        available = set().union(*(row.keys() for row in rows)) if rows else set()

        def require_field(field: Any, context: str) -> None:
            if not isinstance(field, str) or not field.strip():
                raise ValueError(f"{context} field name must be a non-empty string")
            if rows and field not in available:
                raise ValueError(f"{context} references unknown field: {field}")

        required = rules.get("required_fields", {})
        if not isinstance(required, Mapping):
            raise TypeError("required_fields must be a mapping of field names to rule settings")
        for field in required:
            require_field(field, "required_fields")

        unique_keys = rules.get("unique_keys", [])
        if not isinstance(unique_keys, (list, tuple)):
            raise TypeError("unique_keys must be a list of field lists")
        for fields in unique_keys:
            if not isinstance(fields, (list, tuple)) or not fields:
                raise ValueError("each unique_keys entry must contain at least one field")
            for field in fields:
                require_field(field, "unique_keys")

        allowed_values = rules.get("allowed_values", {})
        if not isinstance(allowed_values, Mapping):
            raise TypeError("allowed_values must be a mapping")
        for field, allowed in allowed_values.items():
            require_field(field, "allowed_values")
            if isinstance(allowed, (str, bytes)) or not isinstance(allowed, (set, frozenset, list, tuple)):
                raise TypeError(f"allowed_values for {field} must be a collection, not a string")

        numeric_bounds = rules.get("numeric_bounds", {})
        if not isinstance(numeric_bounds, Mapping):
            raise TypeError("numeric_bounds must be a mapping")
        for field, bounds in numeric_bounds.items():
            require_field(field, "numeric_bounds")
            if not isinstance(bounds, Mapping) or not ({"min", "max"} & set(bounds)):
                raise ValueError(f"numeric_bounds for {field} must define min and/or max")
            lower, upper = bounds.get("min"), bounds.get("max")
            for label, value in (("min", lower), ("max", upper)):
                if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
                    raise TypeError(f"numeric_bounds {label} for {field} must be numeric")
            if lower is not None and upper is not None and lower > upper:
                raise ValueError(f"numeric_bounds min exceeds max for {field}")

        checks = rules.get("consistency_checks", [])
        if not isinstance(checks, (list, tuple)):
            raise TypeError("consistency_checks must be a list")
        for check in checks:
            if not isinstance(check, Mapping) or "left" not in check or "right" not in check:
                raise ValueError("each consistency check requires left and right fields")
            require_field(check["left"], "consistency_checks")
            require_field(check["right"], "consistency_checks")

        freshness = rules.get("freshness")
        if freshness is not None:
            if not isinstance(freshness, Mapping) or not {"field", "as_of", "max_age_days"} <= set(freshness):
                raise ValueError("freshness requires field, as_of and max_age_days")
            require_field(freshness["field"], "freshness")
            age = freshness["max_age_days"]
            if isinstance(age, bool) or not isinstance(age, int) or age < 0:
                raise ValueError("freshness max_age_days must be a non-negative integer")
            reference = freshness["as_of"]
            if not isinstance(reference, (date, datetime)):
                try:
                    date.fromisoformat(str(reference))
                except ValueError as exc:
                    raise ValueError("freshness as_of must be an ISO date or date/datetime object") from exc

        weights = rules.get("composite_weights")
        if weights is not None:
            if not isinstance(weights, Mapping):
                raise TypeError("composite_weights must be a mapping")
            for dimension, weight in weights.items():
                if dimension not in self.DIMENSIONS:
                    raise ValueError(f"Unknown composite quality dimension: {dimension}")
                if isinstance(weight, bool) or not isinstance(weight, (int, float)) or weight <= 0:
                    raise ValueError("composite weights must be positive numeric values")

    def evaluate(self, rows: Sequence[Mapping[str, Any]], rules: Mapping[str, Any],
                 relationship_findings: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
        self._validate_rules(rows, rules)
        results = {name: {"status": "not_assessed", "passed": 0, "failed": 0,
                          "not_applicable": 0, "denominator": 0, "rule_coverage": 0,
                          "score_percent": None, "limitations": []} for name in self.DIMENSIONS}
        def record(dim: str, passed: int, failed: int, na: int = 0):
            r = results[dim]; r["passed"] += passed; r["failed"] += failed; r["not_applicable"] += na
            r["denominator"] += passed + failed
            r["rule_coverage"] += 1
            r["status"] = "assessed"
        required = rules.get("required_fields", {})
        for field in required:
            total = len(rows); present = sum(field in row and not _missing(row.get(field)) for row in rows)
            record("completeness", present, total - present, 0 if total else 1)
        for fields in rules.get("unique_keys", []):
            keys = [tuple(row.get(f) for f in fields) for row in rows]
            eligible = [k for k in keys if not any(_missing(v) for v in k)]
            duplicate_rows = len(eligible) - len(set(tuple(map(_normalise, k)) for k in eligible))
            record("uniqueness", len(eligible) - duplicate_rows, duplicate_rows + (len(rows)-len(eligible)))
        for field, allowed in rules.get("allowed_values", {}).items():
            assessed = [row.get(field) for row in rows if not _missing(row.get(field))]
            passed = sum(v in allowed for v in assessed)
            record("validity", passed, len(assessed)-passed)
        for field, bounds in rules.get("numeric_bounds", {}).items():
            passed = failed = 0
            for row in rows:
                value = row.get(field)
                if _missing(value):
                    continue
                try:
                    number = float(value)
                    valid = ((bounds.get("min") is None or number >= bounds["min"]) and
                             (bounds.get("max") is None or number <= bounds["max"]))
                except (TypeError, ValueError, OverflowError):
                    valid = False
                passed += int(valid); failed += int(not valid)
            record("validity", passed, failed)
        if rules.get("consistency_checks"):
            for check in rules["consistency_checks"]:
                left, right = check["left"], check["right"]
                assessed = [r for r in rows if not _missing(r.get(left)) and not _missing(r.get(right))]
                passed = sum(_normalise(r[left]) == _normalise(r[right]) for r in assessed)
                record("consistency", passed, len(assessed)-passed)
        if rules.get("relationships"):
            for finding in relationship_findings:
                cov = finding.get("referential_coverage_percent")
                if cov is not None:
                    matched = finding["matched_child_rows"]
                    record("integrity", matched, finding["child_non_null_rows"]-matched)
        freshness = rules.get("freshness")
        if freshness:
            field = freshness["field"]
            reference = freshness["as_of"]
            reference_date = reference.date() if isinstance(reference, datetime) else (reference if isinstance(reference, date) else date.fromisoformat(str(reference)))
            max_age = int(freshness["max_age_days"])
            if max_age < 0:
                raise ValueError("freshness max_age_days must be non-negative")
            passed = failed = 0
            for row in rows:
                value = row.get(field)
                if _missing(value):
                    continue
                try:
                    parsed = value.date() if isinstance(value, datetime) else (value if isinstance(value, date) else datetime.fromisoformat(str(value)).date())
                    age = (reference_date - parsed).days
                    valid = 0 <= age <= max_age
                except (TypeError, ValueError):
                    valid = False
                passed += int(valid); failed += int(not valid)
            record("timeliness_freshness", passed, failed)
        for name in self.DIMENSIONS:
            r = results[name]
            if r["denominator"]:
                r["score_percent"] = round(r["passed"] / r["denominator"] * 100.0, 2)
            if r["status"] == "not_assessed":
                r["limitations"].append("No applicable configured rule was supplied.")
        weights = rules.get("composite_weights")
        assessed = [(name, results[name]["score_percent"], weight) for name, weight in (weights or {}).items()
                    if name in results and results[name]["score_percent"] is not None and weight > 0]
        composite = None
        if assessed:
            total_weight = sum(x[2] for x in assessed)
            composite = round(sum(score * weight for _, score, weight in assessed) / total_weight, 2)
        return {"dimensions": results, "composite_score_percent": composite,
                "composite_weights": {n: w for n, _, w in assessed},
                "composite_status": "configured_partial" if composite is not None and len(assessed) < len([w for w in (weights or {}).values() if w > 0]) else ("configured" if composite is not None else "not_configured"),
                "warning": "Scores measure configured rules only; they are not universally comparable across datasets."}
