import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.stats import chi2_contingency, ttest_ind

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import abtest as ab
import metrics
import sequential
import study


def test_p_value_matches_the_chi_squared_test():
    ours = ab.compare(500, 5000, 580, 5000)["p_value"]
    theirs = chi2_contingency([[500, 4500], [580, 4420]], correction=False).pvalue
    assert ours == pytest.approx(theirs, rel=1e-9)


def test_range_matches_newcombes_published_example():
    r = ab.compare(48, 80, 56, 70)  # his example (a): 56/70 - 48/80 = 0.2000, range 0.0524 to 0.3339
    assert (r["difference"], r["low"], r["high"]) == pytest.approx((0.2, 0.0524, 0.3339), abs=5e-5)


def test_range_covers_the_truth_even_for_rare_events():
    rng = np.random.default_rng(8)
    pairs = zip(rng.binomial(300, 0.01, 3000), rng.binomial(300, 0.02, 3000))
    hit = [r["low"] <= 0.01 <= r["high"] for r in (ab.compare(x, 300, y, 300) for x, y in pairs)]
    assert np.mean(hit) > 0.94


@pytest.mark.parametrize("args", [(0, 0.1), (0.1, 0), (0.95, 0.1)])
def test_impossible_rates_are_refused(args):
    with pytest.raises(ValueError):
        ab.sample_size(*args)


def test_no_conversions_does_not_crash():
    assert ab.compare(0, 100, 0, 100)["p_value"] == 1


def test_early_stopping_limits_match_published_values():
    # Five even looks, two-sided 5%, Lan-DeMets spending with the O'Brien-Fleming shape
    assert sequential.limits(np.arange(1, 6) / 5) == pytest.approx([4.877, 3.357, 2.680, 2.290, 2.031], abs=0.001)


def test_one_look_is_the_ordinary_test_and_uneven_looks_work():
    assert sequential.limits([1])[0] == pytest.approx(1.95996, abs=1e-4)
    assert (np.diff(sequential.limits([0.1, 0.5, 0.6, 1])) < 0).all()


@pytest.mark.parametrize("shares", [[], [0.5], [0.5, 0.5, 1], [0, 1], [0.6, 0.4, 1]])
def test_bad_look_plans_are_refused(shares):
    with pytest.raises(ValueError):
        sequential.limits(shares)


def test_mean_test_is_close_to_welch():
    rng = np.random.default_rng(1)
    a, b = rng.exponential(1, 4000), rng.exponential(1.05, 4100)
    assert metrics.mean_test(a, b)["p_value"] == pytest.approx(ttest_ind(b, a, equal_var=False).pvalue, abs=1e-3)


def test_ratio_error_matches_a_bootstrap():
    rng = np.random.default_rng(2)
    visits = 1 + rng.negative_binomial(0.8, 0.12, (2, 3000))
    orders = rng.binomial(visits, rng.beta(1, 9, (2, 3000)))
    ours = metrics.ratio_test(orders[0], visits[0], orders[1], visits[1])["se"]
    pick = rng.integers(0, 3000, (2, 1500, 3000))
    ratio = [orders[i][pick[i]].sum(1) / visits[i][pick[i]].sum(1) for i in range(2)]
    assert ours == pytest.approx((ratio[1] - ratio[0]).std(), rel=0.08)


def test_holm_by_hand():
    assert metrics.holm([0.04, 0.01, 0.03]) == pytest.approx([0.06, 0.03, 0.06])


def test_split_check_allows_planned_uneven_splits():
    assert metrics.split_p_value([9000, 1000], [9, 1]) == pytest.approx(1)
    assert metrics.split_p_value([5000, 5600]) < 0.001 < metrics.split_p_value([5000, 5050])


@pytest.mark.parametrize("low, high, word", [(0.02, 0.05, "SHIP"), (-0.03, -0.01, "STOP"), (-0.002, 0.004, "DROP"),
                                             (0.002, 0.03, "LIKELY"), (-0.01, 0.03, "NOT ENOUGH")])
def test_decisions(low, high, word):
    assert metrics.decide(low, high, 0.01).startswith(word)


def test_corrected_methods_hold_5_percent_and_shortcuts_do_not():
    found, winners = study.run(tests=1500, seed=4)
    for name in ("early_stopping", "repeat_visits", "many_metrics"):
        assert found[name]["correct"] == pytest.approx(0.05, abs=0.018), name
        assert found[name]["naive"] > 0.14, name
    assert found["early_stopping"]["power_fixed"] == pytest.approx(0.80, abs=0.02)
    assert found["noise_reduction"]["false_alarms_cuped"] == pytest.approx(0.05, abs=0.018)
    assert found["noise_reduction"]["effect_found"] == pytest.approx(1, abs=0.05)
    assert winners[0]["exaggeration"] > 3 > 1.1 > winners[-1]["exaggeration"]


def test_command_line_refuses_a_broken_split():
    run = subprocess.run([sys.executable, ROOT / "abtest.py", "compare", "--a", "500", "5000", "--b", "580", "5600"],
                         capture_output=True, text=True, check=True)
    assert "DO NOT USE" in run.stdout
