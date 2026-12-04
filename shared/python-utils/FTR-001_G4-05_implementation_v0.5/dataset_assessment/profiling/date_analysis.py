"""Date profiling using explicit format candidates; ambiguous formats are not guessed."""
from dataclasses import dataclass, field
from datetime import datetime, date
from collections import Counter
from typing import Iterable

DEFAULT_DATE_FORMATS = ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y")

@dataclass
class DateAnalysis:
    total_count: int
    missing_count: int
    valid_count: int
    invalid_count: int
    detected_format: str | None
    format_counts: dict[str, int]
    minimum: str | None
    maximum: str | None
    frequency_by_period: dict[str, int]
    gap_days: list[int] = field(default_factory=list)
    method: str = "exact"
    warnings: list[str] = field(default_factory=list)

class DateAnalyzer:
    def __init__(self, formats: tuple[str, ...] = DEFAULT_DATE_FORMATS, period: str = "month"):
        if not formats:
            raise ValueError("At least one explicit date format is required")
        if period not in {"day", "month", "year"}:
            raise ValueError("period must be day, month or year")
        self.formats, self.period = formats, period

    def analyze(self, values: Iterable[object]) -> DateAnalysis:
        total = missing = invalid = 0
        parsed, counts = [], Counter()
        for value in values:
            total += 1
            if value is None or (isinstance(value, str) and not value.strip()):
                missing += 1
                continue
            if isinstance(value, datetime):
                dt, fmt = value, "python-datetime"
            elif isinstance(value, date):
                dt, fmt = datetime(value.year, value.month, value.day), "python-date"
            else:
                match = None
                if isinstance(value, str):
                    for candidate in self.formats:
                        try:
                            match = (datetime.strptime(value.strip(), candidate), candidate)
                            break
                        except ValueError:
                            continue
                if match is None:
                    invalid += 1
                    continue
                dt, fmt = match
            parsed.append((dt, fmt))
            counts[fmt] += 1
        ranked = counts.most_common()
        detected = ranked[0][0] if ranked and (len(ranked) == 1 or ranked[0][1] > ranked[1][1]) else None
        unique_dates = sorted({dt for dt, _ in parsed})
        frequency = Counter()
        for dt, _ in parsed:
            key = dt.strftime({"day": "%Y-%m-%d", "month": "%Y-%m", "year": "%Y"}[self.period])
            frequency[key] += 1
        gaps = [(unique_dates[i] - unique_dates[i-1]).days for i in range(1, len(unique_dates))]
        warning = [] if detected else (["No unambiguous dominant date format detected."] if parsed else
                                         ["No valid date values were available."])
        return DateAnalysis(total, missing, len(parsed), invalid, detected, dict(counts),
                            unique_dates[0].isoformat() if unique_dates else None,
                            unique_dates[-1].isoformat() if unique_dates else None,
                            dict(sorted(frequency.items())), gaps, warnings=warning)
