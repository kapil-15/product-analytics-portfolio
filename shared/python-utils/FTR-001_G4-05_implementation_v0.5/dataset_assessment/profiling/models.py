"""Typed domain models for profiling results. No dataframe dependency."""
from dataclasses import dataclass, field
from typing import Any

@dataclass(frozen=True)
class ProfilingConfig:
    missing_markers: frozenset[str] = frozenset()
    top_n: int = 10
    rare_category_max_percent: float | None = None
    numeric_columns: frozenset[str] = frozenset()
    candidate_key_columns: tuple[str, ...] = ()
    composite_key_candidates: tuple[tuple[str, ...], ...] = ()

    def __post_init__(self):
        if self.top_n < 1:
            raise ValueError("top_n must be >= 1")
        if self.rare_category_max_percent is not None and not 0 <= self.rare_category_max_percent <= 100:
            raise ValueError("rare_category_max_percent must be between 0 and 100")

@dataclass
class ColumnProfile:
    name: str
    total_count: int
    missing_count: int
    non_missing_count: int
    distinct_count: int
    distinct_method: str = "exact"
    numeric_count: int = 0
    numeric_invalid_count: int = 0
    minimum: float | None = None
    maximum: float | None = None
    mean: float | None = None
    population_variance: float | None = None
    top_values: list[tuple[str, int, float]] = field(default_factory=list)
    scan_method: str = "full"
    limitations: list[str] = field(default_factory=list)

@dataclass
class DatasetProfile:
    row_count: int
    column_count: int
    columns: dict[str, ColumnProfile]
    full_row_duplicate_count: int
    candidate_keys: list[dict[str, Any]]
    scan_method: str = "full"
    status: str = "complete"
    warnings: list[str] = field(default_factory=list)
