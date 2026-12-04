"""Phase 24: the error measures criteria.json names, on numbers worked by hand."""

import math

import pytest

from skyvault.validation.metrics import (
    brier,
    brier_skill,
    exchange_skill,
    median,
    quantile,
    spearman,
)


def test_brier_and_its_skill_against_the_base_rate():
    outcomes = [True, True, False, True]
    assert brier([1.0, 1.0, 0.0, 1.0], outcomes) == 0.0
    assert brier([0.5] * 4, outcomes) == 0.25
    # the base rate 0.75 scores (3 * 0.0625 + 0.5625) / 4 = 0.1875
    assert brier_skill([0.75] * 4, outcomes, 0.75) == 0.0
    assert brier_skill([1.0, 1.0, 0.0, 1.0], outcomes, 0.75) == 1.0
    assert brier_skill([0.5] * 4, outcomes, 0.75) == pytest.approx(1 - 0.25 / 0.1875)
    # a model that never gives the attacker a chance is worse than the base rate
    assert brier_skill([0.0] * 4, outcomes, 0.75) < 0


def test_exchange_skill_compares_against_one_to_one():
    historical = [10.0, 0.1, 2.0]
    assert exchange_skill(historical, historical) == 1.0
    assert exchange_skill([1.0, 1.0, 1.0], historical) == 0.0
    # each model ratio a factor 10 off: median error 1 against baseline median 1
    assert exchange_skill([100.0, 1.0, 20.0], historical) == pytest.approx(1 - 1 / 1.0)
    assert exchange_skill([0.01, 10.0, 0.5], historical) < 0
    with pytest.raises(ValueError):
        exchange_skill([2.0], [1.0])


def test_median_and_quantiles():
    assert median([3, 1, 2]) == 2
    assert median([4, 1, 3, 2]) == 2.5
    values = [10, 20, 30, 40, 50]
    assert quantile(values, 0.25) == 20
    assert quantile(values, 0.5) == 30
    assert quantile([1, 2], 0.25) == 1.25
    with pytest.raises(ValueError):
        median([])


def test_spearman_with_ties():
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    # ties share their mean rank: x ranks 1, 2.5, 2.5, 4
    rho = spearman([1, 2, 2, 3], [1, 2, 3, 4])
    assert rho == pytest.approx(0.9486833, abs=1e-6)
    assert spearman([1, 1, 1], [1, 2, 3]) == 0.0
    assert not math.isnan(spearman([1, 2], [2, 1]))
