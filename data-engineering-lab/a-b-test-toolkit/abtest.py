#!/usr/bin/env python3
"""Plan and read A/B tests on conversion rates.

    python abtest.py size --base 0.10 --lift 0.02
    python abtest.py compare --a 500 5000 --b 580 5000
    python abtest.py charts
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.stats import norm

OUT = Path(__file__).parent / "output"
BG, INK, MUTED, BLUE, ORANGE = "#191919", "#efefef", "#a6a6a6", "#338ced", "#e76624"
plt.rcParams.update({"figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": "#474747",
                     "axes.spines.top": False, "axes.spines.right": False, "font.size": 10})


def sample_size(base: float, lift: float, alpha: float = 0.05, power: float = 0.8) -> int:
    """People needed in EACH group to detect a change from base to base + lift."""
    other = base + lift
    if not (0 < base < 1 and 0 < other < 1 and lift != 0):
        raise ValueError("rates must be between 0 and 1, and lift cannot be 0")
    mean = (base + other) / 2
    a = norm.ppf(1 - alpha / 2) * math.sqrt(2 * mean * (1 - mean))
    b = norm.ppf(power) * math.sqrt(base * (1 - base) + other * (1 - other))
    return math.ceil(((a + b) / lift) ** 2)


def compare(wins_a: int, n_a: int, wins_b: int, n_b: int, alpha: float = 0.05) -> dict[str, float]:
    """Two-sided z-test, with a range for the true difference (B minus A)."""
    if min(n_a, n_b) <= 0 or not (0 <= wins_a <= n_a and 0 <= wins_b <= n_b):
        raise ValueError("wins must be between 0 and the group size")
    pa, pb = wins_a / n_a, wins_b / n_b
    pool = (wins_a + wins_b) / (n_a + n_b)
    se0 = math.sqrt(pool * (1 - pool) * (1 / n_a + 1 / n_b))
    se = math.sqrt(pa * (1 - pa) / n_a + pb * (1 - pb) / n_b)
    p = 1.0 if se0 == 0 else 2 * norm.sf(abs(pb - pa) / se0)
    margin = norm.ppf(1 - alpha / 2) * se
    return {"rate_a": pa, "rate_b": pb, "difference": pb - pa, "low": pb - pa - margin, "high": pb - pa + margin, "p_value": float(p)}


def split_is_uneven(n_a: int, n_b: int) -> bool:
    """True if a planned 50/50 split is so uneven that the test setup is probably broken."""
    return 2 * norm.sf(abs(n_a - n_b) / math.sqrt(n_a + n_b)) < 0.001


def false_alarms(looks: int, tests: int = 4000, per_look: int = 500, rate: float = 0.1, seed: int = 1) -> float:
    """Share of tests with NO real difference that still look significant at any of the looks."""
    rng = np.random.default_rng(seed)
    a, b = (rng.binomial(per_look, rate, (tests, looks)).cumsum(axis=1) for _ in range(2))
    n = per_look * np.arange(1, looks + 1)
    pool = (a + b) / (2 * n)
    z = np.abs(b - a) / n / np.sqrt(pool * (1 - pool) * 2 / n)
    return float((z > norm.ppf(0.975)).any(axis=1).mean())


def charts() -> None:
    OUT.mkdir(exist_ok=True)
    fig, (left, right) = plt.subplots(1, 2, figsize=(12, 5))
    lifts = np.array([0.5, 1, 1.5, 2, 3, 4, 5])
    sizes = [sample_size(0.10, x / 100) for x in lifts]
    left.plot(lifts, sizes, color=BLUE, lw=2, marker="o")
    for x, y in zip(lifts, sizes):
        if x in (0.5, 1, 2, 5):
            left.annotate(f"{y:,}", (x, y), xytext=(8, 8), textcoords="offset points")
    left.set(ylim=(0, max(sizes) * 1.12), xlim=(0, 5.6), xlabel="Improvement to detect, percentage points (from a 10% base)")
    left.set_yticks([])
    left.spines["left"].set_visible(False)
    left.set_title("Smaller effects need far more people\n(people needed in each group)", loc="left", weight="bold")
    looks = [1, 2, 5, 10, 20]
    rates = [100 * false_alarms(k) for k in looks]
    right.bar([str(k) for k in looks], rates, color=ORANGE, width=0.6)
    for i, v in enumerate(rates):
        right.text(i, max(v, 5) + 0.5, f"{v:.0f}%", ha="center")
    right.plot([-0.6, 4.4], [5, 5], color=INK, lw=1, ls="--")
    right.text(4.5, 5, "the 5%\nyou expect", va="center", color=INK)
    right.set_xlim(-0.6, 5.4)
    right.set(xlabel="Times you check the result before the test ends")
    right.set_yticks([])
    right.spines["left"].set_visible(False)
    right.set_title("Checking early creates false wins\n(tests with no real difference that look like a win or loss)", loc="left", weight="bold")
    fig.tight_layout(w_pad=4)
    fig.savefig(OUT / "ab_test_lessons.png", dpi=150)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("size")
    s.add_argument("--base", type=float, required=True)
    s.add_argument("--lift", type=float, required=True)
    c = sub.add_parser("compare")
    c.add_argument("--a", type=int, nargs=2, metavar=("WINS", "PEOPLE"), required=True)
    c.add_argument("--b", type=int, nargs=2, metavar=("WINS", "PEOPLE"), required=True)
    sub.add_parser("charts")
    a = p.parse_args()
    if a.cmd == "size":
        print(f"{sample_size(a.base, a.lift):,} people in each group")
    elif a.cmd == "charts":
        charts()
    else:
        r = compare(*a.a, *a.b)
        if split_is_uneven(a.a[1], a.b[1]):
            print("WARNING: the groups are too uneven for a 50/50 split. Check the setup first.")
        print(f"A {r['rate_a']:.2%}, B {r['rate_b']:.2%}. Difference {100 * r['difference']:+.2f} points, "
              f"95% range {100 * r['low']:+.2f} to {100 * r['high']:+.2f}, p = {r['p_value']:.3f}")


if __name__ == "__main__":
    main()
