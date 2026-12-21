"""The error measures criteria.json names: plain functions over lists of numbers."""

import math
from collections.abc import Sequence


def brier(probabilities: Sequence[float], outcomes: Sequence[bool]) -> float:
    """Mean squared difference between a forecast probability and what happened."""
    if len(probabilities) != len(outcomes) or not outcomes:
        raise ValueError("brier needs as many forecasts as outcomes, at least one")
    return sum(
        (p - float(o)) ** 2 for p, o in zip(probabilities, outcomes, strict=True)
    ) / len(outcomes)


def brier_skill(
    probabilities: Sequence[float], outcomes: Sequence[bool], base_rate: float
) -> float:
    """1 - Brier(model) / Brier(always the base rate): above 0 beats the base rate."""
    reference = brier([base_rate] * len(outcomes), outcomes)
    if reference == 0:
        raise ValueError("the base rate forecasts every outcome exactly")
    return 1 - brier(probabilities, outcomes) / reference


def median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("median of nothing")
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[middle])
    return (ordered[middle - 1] + ordered[middle]) / 2


def quantile(values: Sequence[float], q: float) -> float:
    """Linear-interpolation quantile (numpy's default)."""
    ordered = sorted(values)
    if not ordered:
        raise ValueError("quantile of nothing")
    position = (len(ordered) - 1) * q
    low = math.floor(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def exchange_skill(model: Sequence[float], historical: Sequence[float]) -> float:
    """
    1 - median |log10(model / historical)| / median |log10(historical)|:
    above 0 beats guessing that both sides lose the same.
    """
    errors = [abs(math.log10(m / h)) for m, h in zip(model, historical, strict=True)]
    baseline = median([abs(math.log10(h)) for h in historical])
    if baseline == 0:
        raise ValueError("the 1:1 baseline is exact")
    return 1 - median(errors) / baseline


def _ranks(values: Sequence[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(x: Sequence[float], y: Sequence[float]) -> float:
    """Spearman rank correlation (ties share their mean rank)."""
    if len(x) != len(y) or len(x) < 2:
        raise ValueError("spearman needs two equal series of at least two values")
    rx, ry = _ranks(x), _ranks(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry, strict=True))
    vx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    vy = math.sqrt(sum((b - my) ** 2 for b in ry))
    if vx == 0 or vy == 0:
        return 0.0
    return cov / (vx * vy)
