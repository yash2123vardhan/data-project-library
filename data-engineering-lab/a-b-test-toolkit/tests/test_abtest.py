import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.stats import chi2_contingency

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import abtest as ab


def test_p_value_matches_the_chi_squared_test():
    ours = ab.compare(500, 5000, 580, 5000)["p_value"]
    theirs = chi2_contingency([[500, 4500], [580, 4420]], correction=False).pvalue
    assert ours == pytest.approx(theirs, rel=1e-9)


def test_planned_size_really_gives_80_percent_power():
    n = ab.sample_size(0.10, 0.02)
    rng = np.random.default_rng(3)
    a, b = rng.binomial(n, 0.10, 4000), rng.binomial(n, 0.12, 4000)
    won = np.mean([ab.compare(x, n, y, n)["p_value"] < 0.05 for x, y in zip(a, b)])
    assert won == pytest.approx(0.80, abs=0.025)


def test_one_look_keeps_false_alarms_near_5_percent_and_many_do_not():
    assert ab.false_alarms(1) == pytest.approx(0.05, abs=0.012)
    assert ab.false_alarms(10) > 0.15


def test_uneven_split_is_flagged():
    assert ab.split_is_uneven(5000, 5600) and not ab.split_is_uneven(5000, 5050)


@pytest.mark.parametrize("args", [(0, 0.1), (0.1, 0), (0.95, 0.1)])
def test_impossible_rates_are_refused(args):
    with pytest.raises(ValueError):
        ab.sample_size(*args)


def test_no_conversions_does_not_crash():
    assert ab.compare(0, 100, 0, 100)["p_value"] == 1
