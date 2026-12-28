#!/usr/bin/env python3
"""Plan and read A/B tests on conversion rates.

    python abtest.py size --base 0.10 --lift 0.02
    python abtest.py size --base 0.10 --lift 0.02 --looks 5
    python abtest.py compare --a 500 5000 --b 580 5000 --worthwhile 0.01
"""
from __future__ import annotations

import argparse
import math

import numpy as np
from scipy.stats import norm

import metrics
import sequential

def sample_size(base: float, lift: float, alpha: float = 0.05, power: float = 0.8) -> int:
    """People needed in EACH group to detect a change from base to base + lift."""
    other = base + lift
    if not (0 < base < 1 and 0 < other < 1 and lift != 0):
        raise ValueError("rates must be between 0 and 1, and lift cannot be 0")
    mean = (base + other) / 2
    a = norm.ppf(1 - alpha / 2) * math.sqrt(2 * mean * (1 - mean))
    b = norm.ppf(power) * math.sqrt(base * (1 - base) + other * (1 - other))
    return math.ceil(((a + b) / lift) ** 2)


def wilson(wins: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    """Wilson's range for one rate."""
    z, p = norm.ppf(1 - alpha / 2), wins / n
    middle, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (middle - half) / (1 + z * z / n), (middle + half) / (1 + z * z / n)


def compare(wins_a: int, n_a: int, wins_b: int, n_b: int, alpha: float = 0.05) -> dict[str, float]:
    """Two-sided z-test, with Newcombe's range for the true difference (B minus A).

    Newcombe's range (1998, Statistics in Medicine 17:873) stays sensible for rare events, where the usual one does not.
    """
    if min(n_a, n_b) <= 0 or not (0 <= wins_a <= n_a and 0 <= wins_b <= n_b):
        raise ValueError("wins must be between 0 and the group size")
    pa, pb = wins_a / n_a, wins_b / n_b
    pool = (wins_a + wins_b) / (n_a + n_b)
    se0 = math.sqrt(pool * (1 - pool) * (1 / n_a + 1 / n_b))
    p = 1.0 if se0 == 0 else 2 * norm.sf(abs(pb - pa) / se0)
    (la, ha), (lb, hb) = wilson(wins_a, n_a, alpha), wilson(wins_b, n_b, alpha)
    low, high = pb - pa - math.hypot(pb - lb, ha - pa), pb - pa + math.hypot(hb - pb, pa - la)
    return {"rate_a": pa, "rate_b": pb, "difference": pb - pa, "low": low, "high": high, "p_value": float(p)}


def looks_table(n: int, looks: int) -> list[tuple[int, float, float]]:
    """People per group, |z| and p-value needed to stop at each evenly spaced look."""
    shares = np.arange(1, looks + 1) / looks
    return [(math.ceil(n * share), float(z), float(2 * norm.sf(z))) for share, z in zip(shares, sequential.limits(shares))]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("size", help="plan a test")
    s.add_argument("--base", type=float, required=True, help="rate today, such as 0.10")
    s.add_argument("--lift", type=float, required=True, help="smallest change worth finding, such as 0.02")
    s.add_argument("--looks", type=int, default=1, help="how many times you want to check the result")
    c = sub.add_parser("compare", help="read a finished test")
    c.add_argument("--a", type=int, nargs=2, metavar=("WINS", "PEOPLE"), required=True)
    c.add_argument("--b", type=int, nargs=2, metavar=("WINS", "PEOPLE"), required=True)
    c.add_argument("--worthwhile", type=float, help="smallest gain that repays the cost of the change")
    c.add_argument("--split", type=float, nargs=2, default=(1, 1), metavar=("A", "B"), help="planned split, such as 9 1")
    a = p.parse_args()
    if a.cmd == "size":
        n = sample_size(a.base, a.lift)
        print(f"{n:,} people in each group")
        if a.looks > 1:
            print("Stop early only if the p-value is below the limit for that look:")
            for i, (people, _, limit) in enumerate(looks_table(n, a.looks), 1):
                print(f"  look {i}: {people:>8,} per group   p < {limit:.6f}")
        return
    r = compare(*a.a, *a.b)
    chance = metrics.split_p_value([a.a[1], a.b[1]], a.split)
    print(f"A {r['rate_a']:.2%}, B {r['rate_b']:.2%}. Difference {100 * r['difference']:+.2f} points, "
          f"95% range {100 * r['low']:+.2f} to {100 * r['high']:+.2f}, p = {r['p_value']:.3f}")
    if chance < 0.001:
        print(f"DO NOT USE THIS RESULT: a split this uneven has a {chance:.1g} chance if the setup works. Find the bug first.")
    elif a.worthwhile:
        print(metrics.decide(r["low"], r["high"], a.worthwhile))


if __name__ == "__main__":
    main()
