#!/usr/bin/env python3
"""Measure how often common ways of reading an A/B test are wrong, on made-up users where the truth is known.

    python study.py            # about a minute; writes output/study.csv and output/study.png
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.stats import norm

import metrics
import sequential
from abtest import sample_size

OUT = Path(__file__).parent / "output"
BG, INK, MUTED, BLUE, ORANGE = "#191919", "#efefef", "#a6a6a6", "#338ced", "#e76624"
plt.rcParams.update({"figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": "#474747",
                     "axes.spines.top": False, "axes.spines.right": False, "font.size": 10})


def z_at_looks(rng, base: float, lift: float, per_look: int, looks: int, tests: int) -> np.ndarray:
    a, b = (rng.binomial(per_look, rate, (tests, looks)).cumsum(axis=1) for rate in (base, base + lift))
    n = per_look * np.arange(1, looks + 1)
    pool = (a + b) / (2 * n)
    return (b - a) / n / np.sqrt(pool * (1 - pool) * 2 / n)


def early_stopping(rng, tests: int, looks: int = 10) -> dict:
    """Check ten times. Stop at p < 0.05 every time, or use limits that allow for the checking."""
    n = sample_size(0.10, 0.02)
    step = int(np.ceil(n / looks))
    limit = sequential.limits(np.arange(1, looks + 1) / looks)
    null, real = (np.abs(z_at_looks(rng, 0.10, lift, step, looks, tests)) for lift in (0, 0.02))
    stop = real > limit
    used = np.where(stop.any(axis=1), stop.argmax(axis=1) + 1, looks) * step
    return {"naive": (null > norm.ppf(0.975)).any(axis=1).mean(), "correct": (null > limit).any(axis=1).mean(),
            "power_fixed": (real[:, -1] > norm.ppf(0.975)).mean(), "power_sequential": stop.any(axis=1).mean(),
            "people_saved": 1 - used.mean() / (step * looks)}


def repeat_visits(rng, tests: int, users: int = 1000) -> dict:
    """Orders per visit. Each user has their own buying rate, and a few users make very many visits."""
    def group():
        visits = 1 + rng.negative_binomial(0.8, 0.12, (tests, users))
        return rng.binomial(visits, rng.beta(1, 9, (tests, users))), visits

    (oa, va), (ob, vb) = group(), group()
    correct = metrics.ratio_test(oa, va, ob, vb)["p_value"] < 0.05
    na, nb, wa, wb = (x.sum(axis=1) for x in (va, vb, oa, ob))
    pool = (wa + wb) / (na + nb)
    z = (wb / nb - wa / na) / np.sqrt(pool * (1 - pool) * (1 / na + 1 / nb))
    return {"naive": (np.abs(z) > norm.ppf(0.975)).mean(), "correct": correct.mean()}


def many_metrics(rng, tests: int, count: int = 10, users: int = 500) -> dict:
    """Ten unrelated metrics, no real change. Is at least one of them 'significant'?"""
    p = np.array([metrics.mean_test(*rng.normal(size=(2, count, users)))["p_value"] for _ in range(tests)])
    return {"naive": (p < 0.05).any(axis=1).mean(), "correct": np.mean([(metrics.holm(row) < 0.05).any() for row in p])}


def noise_reduction(rng, tests: int, users: int = 1000, lift: float = 0.10) -> dict:
    """Spending per user. The month before the test explains part of the month during it."""
    def group(gain):
        taste = rng.normal(0, 0.8, (tests, users))
        before, during = (np.exp(taste + rng.normal(0, 0.5, (tests, users))) for _ in range(2))
        return before, during * (1 + gain)

    (xa, a), (xb, b), (xn, null) = group(0), group(lift), group(0)
    plain, better = metrics.mean_test(a, b), metrics.cuped(a, b, xa, xb)
    leaked = metrics.cuped(a, b, xa, xb * (1 + lift))  # the "before" number was really taken after the change went live
    truth = lift * np.exp((0.8**2 + 0.5**2) / 2)
    return {"power_plain": (plain["p_value"] < 0.05).mean(), "power_cuped": (better["p_value"] < 0.05).mean(),
            "variance_cut": 1 - np.mean(better["se"] ** 2) / np.mean(plain["se"] ** 2),
            "false_alarms_cuped": (metrics.cuped(a, null, xa, xn)["p_value"] < 0.05).mean(),
            "effect_found": np.mean(better["difference"]) / truth, "effect_found_leaked": np.mean(leaked["difference"]) / truth}


def lucky_winners(rng, tests: int, base: float = 0.10, lift: float = 0.01) -> list[dict]:
    """Among tests that 'won', how much bigger than the truth does the gain look?"""
    full = sample_size(base, lift)
    out = []
    for share in (0.05, 0.1, 0.2, 0.35, 0.5, 0.75, 1, 1.5):
        n = round(full * share)
        a, b = rng.binomial(n, base, tests) / n, rng.binomial(n, base + lift, tests) / n
        pool = (a + b) / 2
        z = (b - a) / np.sqrt(pool * (1 - pool) * 2 / n)
        won = z > norm.ppf(0.975)
        out.append({"people": n, "power": won.mean(), "exaggeration": (b - a)[won].mean() / lift})
    return out


def run(tests: int = 4000, seed: int = 20261228) -> tuple[dict, list[dict]]:
    rng = np.random.default_rng(seed)
    found = {"early_stopping": early_stopping(rng, 5 * tests), "repeat_visits": repeat_visits(rng, tests),
             "many_metrics": many_metrics(rng, tests), "noise_reduction": noise_reduction(rng, tests)}
    return found, lucky_winners(rng, 25 * tests)


def chart(found: dict, winners: list[dict], path: Path) -> None:
    fig, (left, right) = plt.subplots(1, 2, figsize=(12.5, 4.8), gridspec_kw={"width_ratios": [1.15, 1]})
    names = {"early_stopping": "Check 10 times,\nstop at the first win", "many_metrics": "Look at 10 metrics",
             "repeat_visits": "Count visits\ninstead of people"}
    for i, key in enumerate(reversed(names)):
        naive, right_way = 100 * found[key]["naive"], 100 * found[key]["correct"]
        left.plot([right_way, naive], [i, i], color="#5a5a5a", lw=2, zorder=1)
        left.scatter(naive, i, s=90, color=ORANGE, zorder=2, label="Usual shortcut" if i == 0 else None)
        left.scatter(right_way, i, s=90, color=BLUE, zorder=2, label="Corrected method" if i == 0 else None)
        left.text(naive + 1.4, i, f"{naive:.0f}%", va="center")
        left.text(right_way - 1.4, i, f"{right_way:.0f}%", va="center", ha="right")
    left.axvline(5, color=INK, lw=1, ls="--", zorder=0)
    left.text(5.6, 2.52, "5% planned", va="center")
    left.set_yticks(range(3), list(reversed(names.values())), color=INK)
    left.set(xlim=(0, 1.15 * 100 * max(f["naive"] for f in (found[k] for k in names))), ylim=(-0.5, 2.7),
             xlabel="Tests with no real effect that still look like a win or loss, %")
    left.tick_params(axis="y", length=0)
    left.set_title("Common shortcuts raise false alarms", loc="left", weight="bold")
    left.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.4, -0.16), ncols=2)
    x, y = [100 * w["power"] for w in winners], [w["exaggeration"] for w in winners]
    right.plot(x, y, color=BLUE, lw=2, marker="o", ms=7)
    right.axhline(1, color=INK, lw=1, ls="--")
    right.text(0, 1.06, "the true gain", va="bottom")
    for i in (0, 3, 6):
        right.annotate(f"{y[i]:.1f}x", (x[i], y[i]), xytext=(8, 7), textcoords="offset points")
    right.set(xlim=(0, 100), ylim=(0, max(y) * 1.12), xlabel="Chance that the test finds the real gain, %",
              ylabel="Gain reported by winning tests / true gain")
    right.set_title("Small tests that win overstate the gain", loc="left", weight="bold")
    fig.tight_layout(w_pad=4)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tests", type=int, default=4000, help="simulated tests per question")
    p.add_argument("--out", type=Path, default=OUT)
    a = p.parse_args()
    found, winners = run(a.tests)
    rows = [(study, name, f"{value:.4f}") for study, values in found.items() for name, value in values.items()]
    rows += [("lucky_winners", f"{name}_at_{w['people']}_people", f"{w[name]:.4f}") for w in winners for name in ("power", "exaggeration")]
    a.out.mkdir(parents=True, exist_ok=True)
    with open(a.out / "study.csv", "w", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows([("study", "measure", "value"), *rows])
    chart(found, winners, a.out / "study.png")
    for row in rows:
        print("{:16} {:34} {:>8}".format(*row))


if __name__ == "__main__":
    main()
