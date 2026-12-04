"""Exact-by-default, streaming-friendly first implementation slice."""
from collections import Counter
from math import isfinite
from typing import Iterable, Mapping, Any
from .models import ColumnProfile, DatasetProfile, ProfilingConfig

class DatasetProfiler:
    """Profiles an iterable of row mappings without mutating source rows."""

    def __init__(self, config: ProfilingConfig | None = None):
        self.config = config or ProfilingConfig()

    def profile(self, rows: Iterable[Mapping[str, Any]]) -> DatasetProfile:
        materialized = [dict(row) for row in rows]
        columns = sorted({key for row in materialized for key in row})
        profiles = {
            name: self._profile_column(name, [row.get(name) for row in materialized])
            for name in columns
        }
        duplicate_count = self._duplicate_count(materialized, columns)
        candidates = self._candidate_keys(materialized)
        return DatasetProfile(
            row_count=len(materialized),
            column_count=len(columns),
            columns=profiles,
            full_row_duplicate_count=duplicate_count,
            candidate_keys=candidates,
        )

    def _is_missing(self, value: Any) -> bool:
        if value is None:
            return True
        if isinstance(value, float):
            try:
                if value != value:  # NaN
                    return True
            except TypeError:
                pass
        if isinstance(value, str):
            stripped = value.strip()
            return stripped == "" or stripped.casefold() in {
                marker.casefold() for marker in self.config.missing_markers
            }
        return False

    def _profile_column(self, name: str, values: list[Any]) -> ColumnProfile:
        non_missing = [v for v in values if not self._is_missing(v)]
        counts = Counter(str(v) for v in non_missing)
        top = [
            (value, count, (count / len(non_missing) * 100.0))
            for value, count in counts.most_common(self.config.top_n)
        ] if non_missing else []

        numeric_values = []
        numeric_invalid = 0
        should_profile_numeric = name in self.config.numeric_columns or (
            bool(non_missing) and all(self._is_numeric(v) for v in non_missing)
        )
        if should_profile_numeric:
            for value in non_missing:
                try:
                    number = float(value)
                    if not isfinite(number):
                        raise ValueError
                    numeric_values.append(number)
                except (TypeError, ValueError, OverflowError):
                    numeric_invalid += 1

        mean = variance = minimum = maximum = None
        if numeric_values:
            mean = sum(numeric_values) / len(numeric_values)
            variance = sum((v - mean) ** 2 for v in numeric_values) / len(numeric_values)
            minimum, maximum = min(numeric_values), max(numeric_values)

        return ColumnProfile(
            name=name,
            total_count=len(values),
            missing_count=len(values) - len(non_missing),
            non_missing_count=len(non_missing),
            distinct_count=len(counts),
            numeric_count=len(numeric_values),
            numeric_invalid_count=numeric_invalid,
            minimum=minimum, maximum=maximum, mean=mean,
            population_variance=variance,
            top_values=top,
        )

    @staticmethod
    def _is_numeric(value: Any) -> bool:
        try:
            number = float(value)
            return isfinite(number)
        except (TypeError, ValueError, OverflowError):
            return False

    @staticmethod
    def _duplicate_count(rows: list[dict], columns: list[str]) -> int:
        seen = set()
        duplicates = 0
        for row in rows:
            key = tuple(repr(row.get(column)) for column in columns)
            if key in seen:
                duplicates += 1
            else:
                seen.add(key)
        return duplicates

    def _candidate_keys(self, rows: list[dict]) -> list[dict[str, Any]]:
        candidates = []
        configured = [(name,) for name in self.config.candidate_key_columns]
        configured.extend(self.config.composite_key_candidates)
        for fields in configured:
            if not fields or any(field not in (rows[0] if rows else {}) for field in fields):
                continue
            values = [tuple(row.get(field) for field in fields) for row in rows]
            null_rows = sum(any(self._is_missing(v) for v in key) for key in values)
            non_null = [key for key in values if not any(self._is_missing(v) for v in key)]
            distinct = len(set(non_null))
            duplicate_rows = len(non_null) - distinct
            is_unique = bool(rows) and null_rows == 0 and duplicate_rows == 0
            candidates.append({
                "fields": list(fields),
                "rows_scanned": len(rows),
                "null_rows": null_rows,
                "distinct_non_null": distinct,
                "duplicate_rows": duplicate_rows,
                "uniqueness_ratio_percent": (distinct / len(non_null) * 100.0) if non_null else 0.0,
                "method": "exact",
                "confidence": "high" if is_unique else "low",
                "finding": "candidate_unique_key" if is_unique else "not_unique",
                "business_semantics_confirmed": False,
            })
        return candidates
