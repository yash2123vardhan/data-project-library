#!/usr/bin/env python3
"""Compare alert rules on simulated months where every incident is known.

    python alert_study.py       # about a minute; writes output/alert_study.csv and output/alert_study.png
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import alerts

OUT = Path(__file__).parent / "output"
BG, INK, MUTED, BLUE, ORANGE, GREEN = "#191919", "#efefef", "#a6a6a6", "#338ced", "#e76624", "#2fa86b"
plt.rcParams.update({"figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": "#474747",
                     "axes.spines.top": False, "axes.spines.right": False, "font.size": 10})
DAYS, MINUTES = 30, 30 * 1440
NORMAL_ERRORS = 0.0003                      # share of requests that fail on a good day
TRAFFIC = {"busy": 600, "quiet": 8}         # average requests per minute
INCIDENTS = {"Full outage, 10 minutes": (1.0, 10), "20% fail for 30 minutes": (0.20, 30),
             "3% fail for 3 hours": (0.03, 180), "0.5% fail for 2 days": (0.005, 2880)}  # share failing, minutes


def hourly(requests, errors):
    """At the end of each hour: at least 10 errors and 5% of requests."""
    ends = np.arange(requests.shape[-1]) % 60 == 59
    e, r = alerts.window_sum(errors, 60), alerts.window_sum(requests, 60)
    return ends & (e >= 10) & (e >= 0.05 * r)


def five_minutes(requests, errors):
    """More than 1% of requests failed in the last five minutes."""
    e, r = alerts.window_sum(errors, 5), alerts.window_sum(requests, 5)
    return (r > 0) & (e > 0.01 * r)


RULES = {"Hourly: 5% and 10 errors": hourly, "5 minutes above 1%": five_minutes, "Error budget (page)": alerts.burning,
         "Error budget (page or ticket)": lambda r, e: alerts.burning(r, e) | alerts.burning(r, e, windows=alerts.TICKET)}


def months(rng, average: float, count: int, share: float = 0, length: int = 0):
    """Requests and errors per minute, with one incident per month if `length` is set. Traffic peaks in the afternoon."""
    clock = np.arange(MINUTES) % 1440 / 1440
    requests = rng.poisson(average * (1 + 0.8 * np.sin(2 * np.pi * (clock - 0.375))), (count, MINUTES))
    start = rng.integers(5 * 1440, 25 * 1440, count)
    rate = np.full((count, MINUTES), NORMAL_ERRORS)
    if length:
        for row, s in zip(rate, start):
            row[s:s + length] = share
    return requests, rng.binomial(requests, rate), start


def study(count: int = 100, seed: int = 12) -> list[dict]:
    rng, out = np.random.default_rng(seed), []
    for site, average in TRAFFIC.items():
        requests, errors, _ = months(rng, average, count)
        for name, rule in RULES.items():
            alarms = sum(len(alerts.episodes(row)) for row in rule(requests, errors))
            out.append({"site": site, "rule": name, "incident": "none", "caught": "", "minutes_to_alert": "",
                        "false_alarms_per_month": round(alarms / count, 2)})
        for incident, (share, length) in INCIDENTS.items():
            requests, errors, start = months(rng, average, count, share, length)
            for name, rule in RULES.items():
                waits = []
                for row, s in zip(rule(requests, errors), start):
                    during = np.flatnonzero(row[s:s + length + 60])  # an alert up to an hour late still counts
                    if len(during):
                        waits.append(int(during[0]) + 1)
                out.append({"site": site, "rule": name, "incident": incident, "caught": len(waits) / count,
                            "minutes_to_alert": float(np.median(waits)) if len(waits) >= count / 2 else "", "false_alarms_per_month": ""})
    return out


def chart(rows: list[dict], path: Path) -> None:
    colors = dict(zip(RULES, ("#8a8a8a", ORANGE, BLUE, GREEN)))
    fig, axes = plt.subplots(2, 2, figsize=(12.5, 7.6), gridspec_kw={"width_ratios": [2.3, 1]})
    for line, site in enumerate(TRAFFIC):
        left, right = axes[line]
        for i, rule in enumerate(RULES):
            values = [100 * next(r["caught"] for r in rows if (r["site"], r["rule"], r["incident"]) == (site, rule, k)) for k in INCIDENTS]
            place = np.arange(len(INCIDENTS)) + (i - 1.5) * 0.2
            left.bar(place, values, width=0.17, color=colors[rule], label=rule)
            for x, v in zip(place, values):
                left.text(x, v + 2, f"{v:.0f}", ha="center", fontsize=8.5)
            alarms = next(r["false_alarms_per_month"] for r in rows if (r["site"], r["rule"], r["incident"]) == (site, rule, "none"))
            right.barh(-i, alarms, color=colors[rule], height=0.62)
            right.text(alarms, -i, f"  {alarms:g}", va="center")
        left.set_xticks(range(len(INCIDENTS)), [k.replace(", ", ",\n").replace(" for", "\nfor") for k in INCIDENTS], color=INK)
        left.set(ylim=(0, 118))
        left.set_yticks([])
        left.spines["left"].set_visible(False)
        left.tick_params(axis="x", length=0)
        left.set_title(f"{site.capitalize()} site ({TRAFFIC[site]} requests a minute): incidents caught, %", loc="left", weight="bold")
        right.set_xticks([])
        right.set_yticks([])
        right.spines["bottom"].set_visible(False)
        right.set_xlim(0, 1.25 * max(1, *(r["false_alarms_per_month"] for r in rows if r["incident"] == "none")))
        right.set_title("False alarms per month", loc="left", weight="bold")
    handles, labels = axes[0][0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncols=4, frameon=False)
    fig.tight_layout(rect=(0, 0.05, 1, 1), h_pad=2.5, w_pad=3)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--months", type=int, default=100, help="simulated months per case")
    p.add_argument("--out", type=Path, default=OUT)
    a = p.parse_args()
    rows = study(a.months)
    a.out.mkdir(parents=True, exist_ok=True)
    with open(a.out / "alert_study.csv", "w", newline="") as f:
        w = csv.DictWriter(f, rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    chart(rows, a.out / "alert_study.png")
    for r in rows:
        print(f"{r['site']:6} {r['rule']:30} {r['incident']:26} caught={r['caught']!s:5} wait={r['minutes_to_alert']!s:7} false={r['false_alarms_per_month']}")


if __name__ == "__main__":
    main()
