"""Aggregate observed metric values without treating a small sample as a population estimate."""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass


def _valid(v) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return not (isinstance(v, float) and math.isnan(v))
    return False


@dataclass
class MetricStats:
    name: str
    total: int
    values: list[float]

    @property
    def n(self) -> int:
        return len(self.values)

    @property
    def missing(self) -> int:
        return self.total - self.n

    @property
    def mean(self) -> float | None:
        return round(statistics.mean(self.values), 4) if self.values else None

    @property
    def median(self) -> float | None:
        return round(statistics.median(self.values), 4) if self.values else None

    @property
    def zero_share(self) -> float | None:
        return round(sum(1 for x in self.values if x == 0) / self.n, 4) if self.values else None

    def covers(self, threshold: float = 0.8) -> bool:
        """Check whether enough observations exist for a sample estimate."""
        return self.n >= max(1, math.ceil(threshold * self.total))


def aggregate(rows: list[dict], metrics: list[str]) -> list[MetricStats]:
    total = len(rows)
    out = []
    for m in metrics:
        vals = [float(r[m]) for r in rows if m in r and _valid(r[m])]
        out.append(MetricStats(m, total, vals))
    return out


def render(stats: list[MetricStats]) -> str:
    lines = [
        "| метрика | всего | зачётных | пропусков | нулей | среднее | медиана | можно ли брать как оценку выборки |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for s in stats:
        verdict = "да" if s.covers() else f"нет — только {s.n} из {s.total}"
        cells = [
            s.name,
            s.total,
            s.n,
            s.missing,
            "-" if s.zero_share is None else s.zero_share,
            "-" if s.mean is None else s.mean,
            "-" if s.median is None else s.median,
            verdict,
        ]
        lines.append("| " + " | ".join(str(c) for c in cells) + " |")
    return "\n".join(lines)
