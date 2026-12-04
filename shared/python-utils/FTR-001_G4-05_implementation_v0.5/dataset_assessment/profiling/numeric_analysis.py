"""Exact numeric distribution and outlier analysis; flags never mutate records."""
from dataclasses import dataclass, field
from math import sqrt, isfinite, ceil
from typing import Iterable

@dataclass
class NumericAnalysis:
    count: int
    invalid_count: int
    minimum: float | None
    maximum: float | None
    mean: float | None
    population_stddev: float | None
    quantiles: dict[str, float]
    iqr_bounds: tuple[float, float] | None
    iqr_outlier_count: int
    z_score_outlier_count: int
    domain_violation_count: int
    method: str = "exact"
    quantile_method: str = "nearest_rank"
    warnings: list[str] = field(default_factory=list)

class NumericAnalyzer:
    def analyze(self, values: Iterable[object], *, z_threshold: float = 3.0,
                domain_min: float | None = None, domain_max: float | None = None) -> NumericAnalysis:
        if z_threshold <= 0:
            raise ValueError("z_threshold must be positive")
        if domain_min is not None and domain_max is not None and domain_min > domain_max:
            raise ValueError("domain_min cannot exceed domain_max")
        numbers, invalid = [], 0
        for value in values:
            if value is None or (isinstance(value, str) and not value.strip()):
                continue
            try:
                number = float(value)
                if not isfinite(number):
                    raise ValueError
                numbers.append(number)
            except (TypeError, ValueError, OverflowError):
                invalid += 1
        if not numbers:
            return NumericAnalysis(0, invalid, None, None, None, None, {}, None, 0, 0, 0,
                                   warnings=["No valid numeric values were available."])
        ordered = sorted(numbers)
        mean = sum(numbers) / len(numbers)
        variance = sum((x - mean) ** 2 for x in numbers) / len(numbers)
        stddev = sqrt(variance)
        def nearest_rank(p):
            return ordered[max(0, ceil(p * len(ordered)) - 1)]
        q1, median, q3 = nearest_rank(.25), nearest_rank(.5), nearest_rank(.75)
        iqr = q3 - q1
        lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        return NumericAnalysis(
            len(numbers), invalid, ordered[0], ordered[-1], mean, stddev,
            {"p25": q1, "p50": median, "p75": q3}, (lower, upper),
            sum(x < lower or x > upper for x in numbers),
            sum(abs(x - mean) / stddev > z_threshold for x in numbers) if stddev else 0,
            sum((domain_min is not None and x < domain_min) or
                (domain_max is not None and x > domain_max) for x in numbers),
        )
