#!/usr/bin/env python3
"""Test the checker on 336,776 real flights, then on the same flights with faults planted at known rows.

    python flights_study.py        # about a minute

Compares two contracts: one drafted by `propose` from January to June, and one written by hand.
Data: US Bureau of Transportation Statistics, 2013 flights from New York, via the nycflights13 package (CC0).
"""
from __future__ import annotations

import csv
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import nycflights13 as nyc
import pandas as pd

import check_csv as cc

HERE = Path(__file__).parent
BG, INK, MUTED, BLUE, ORANGE = "#191919", "#efefef", "#a6a6a6", "#338ced", "#e76624"
plt.rcParams.update({"figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": "#474747",
                     "axes.spines.top": False, "axes.spines.right": False, "font.size": 10})


def save_tables(folder: Path) -> pd.DataFrame:
    """Write the package's tables as CSV files and return the flights with whole numbers kept whole."""
    for table in ("airlines", "airports", "planes"):
        getattr(nyc, table).to_csv(folder / f"{table}.csv", index=False)
    flights = nyc.flights.copy()
    for c in flights.select_dtypes("float"):
        flights[c] = flights[c].astype("Int64")
    return flights


# Each fault changes one row the way real systems do. `df` holds text, so any value can be planted.
FAULTS = {
    "Text in a number column": lambda df, i, rng: df.loc[i, ["air_time"]].map(lambda v: "unknown"),
    "Required value lost": lambda df, i, rng: pd.Series({"dest": None}),
    "Code that does not exist": lambda df, i, rng: pd.Series({"origin": "NYC"}),
    "Distance in km, not miles": lambda df, i, rng: pd.Series({"distance": str(round(int(df.at[i, "distance"]) * 1.609))}),
    "Air time in hours, not minutes": lambda df, i, rng: pd.Series({"air_time": str(max(1, round(int(df.at[i, "air_time"]) / 60)))}),
    "Arrival and departure swapped": lambda df, i, rng: pd.Series({"dep_time": df.at[i, "arr_time"], "arr_time": df.at[i, "dep_time"]}),
    "Delay off by 15 minutes": lambda df, i, rng: pd.Series({"dep_delay": str(int(df.at[i, "dep_delay"]) + 15)}),
    "Row sent twice": None,
    "Wrong but real airline": lambda df, i, rng: pd.Series({"carrier": "UA" if df.at[i, "carrier"] != "UA" else "DL"}),
    "Air time 10% too high": lambda df, i, rng: pd.Series({"air_time": str(round(int(df.at[i, "air_time"]) * 1.1))}),
}


def plant(clean: pd.DataFrame, each: int = 200, seed: int = 3) -> tuple[pd.DataFrame, pd.Series]:
    """Return the damaged table and, for each row, the fault planted there ('' for none)."""
    rng = np.random.default_rng(seed)
    df = clean.astype("string").astype(object).where(clean.notna(), None).reset_index(drop=True)
    complete = df.index[df.notna().all(axis=1)]
    chosen = rng.choice(complete, (len(FAULTS), each), replace=False)
    label = pd.Series("", index=df.index)
    copies = []
    for (fault, change), rows in zip(FAULTS.items(), chosen):
        if change is None:
            copies = list(rows)
            continue
        label[rows] = fault
        for i in rows:
            for column, value in change(df, i, rng).items():
                df.at[i, column] = value
    df = pd.concat([df, df.loc[copies]], ignore_index=True)
    return df, pd.concat([label, pd.Series(["Row sent twice"] * len(copies))], ignore_index=True)


def flagged(path: Path, contract: dict, base: Path) -> pd.Series:
    """Rows that break an error-level check. Blanks inside the allowed share do not count."""
    with cc.Checker(path, contract, base) as c:
        results = c.run()
        c.split(results, path.parent / "split")
        return c.db.execute("SELECT _reasons <> '' AS bad FROM verdict ORDER BY _row").df()["bad"]


def speed(source: Path, contract: Path, folder: Path) -> list[dict]:
    """Time and peak memory in a fresh process (Linux only), on the file as it is and on a file ten times longer."""
    body = source.read_text().split("\n", 1)
    big = folder / "big.csv"
    with open(big, "w") as f:
        f.write(body[0] + "\n")
        for _ in range(10):
            f.write(body[1])
    spec = json.loads(contract.read_text())
    spec.pop("key")  # the copies would all count as repeats
    (folder / "speed.json").write_text(json.dumps(spec))
    out = []
    for path in (source, big):
        start = time.perf_counter()
        code = f"""import sys; sys.path.insert(0, {str(HERE)!r}); import check_csv
check_csv.main(['run', {str(path)!r}, '--contract', {str(folder / 'speed.json')!r}, '--memory', '500MB'])
print(next(line.split()[1] for line in open('/proc/self/status') if line.startswith('VmHWM')))"""
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        out.append({"file_mb": round(path.stat().st_size / 1e6), "seconds": round(time.perf_counter() - start, 1),
                    "peak_memory_mb": round(int(done.stdout.split()[-1]) / 1024)})
    return out


def chart(scores: list[dict], path: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12, 5), sharey=True)
    part = scores[::-1]
    for ax, key, title in zip(axes, ("drafted", "by_hand"), ("Contract drafted from past data", "Contract written by hand")):
        values = [100 * s[key] for s in part]
        ax.barh([s["fault"] for s in part], values, color=BLUE, height=0.62)
        for i, v in enumerate(values):
            ax.text(v, i, f" {v:.0f}%", va="center")
        ax.set(xlim=(0, 115))
        ax.set_xticks([])
        ax.spines["bottom"].set_visible(False)
        ax.tick_params(axis="y", labelcolor=INK, length=0)
        ax.set_title(title, loc="left", weight="bold")
    fig.suptitle("Planted faults caught: rules that compare columns find what single-column checks miss", x=0.01, ha="left",
                 weight="bold", fontsize=13)
    fig.tight_layout(rect=(0, 0, 1, 0.98), w_pad=3)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    out = HERE / "output"
    contract_file = HERE / "flights" / "flights.contract.json"
    by_hand = json.loads(contract_file.read_text())
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        flights = save_tables(folder)
        source = folder / "flights.csv"
        flights.to_csv(source, index=False)
        print("1. The real file, as published\n")
        with cc.Checker(source, by_hand, folder) as c:
            results = c.run()
        report = cc.show(results, every=False)
        print(report)
        (out / "real_flights.txt").write_text(report + "\n", encoding="utf-8")

        first, second = flights[flights.month <= 6], flights[flights.month > 6]
        first.to_csv(folder / "first.csv", index=False)
        drafted = cc.propose(folder / "first.csv")
        damaged, label = plant(second)
        second.to_csv(folder / "second.csv", index=False)
        damaged.to_csv(folder / "damaged.csv", index=False)
        drafted_all = json.loads(json.dumps(drafted))
        for column in ("month", "time_hour"):  # July cannot fit limits learned from January to June
            drafted["columns"][column] = {"type": drafted["columns"][column]["type"]}
        contracts = {"drafted": drafted, "by_hand": by_hand}
        hits = {k: flagged(folder / "damaged.csv", v, folder) for k, v in contracts.items()}
        scores = [{"fault": f, **{k: float(h[label == f].mean()) for k, h in hits.items()}} for f in FAULTS]
        clean = {k: int(flagged(folder / "second.csv", v, folder).sum()) for k, v in contracts.items()}
        untouched = int(flagged(folder / "second.csv", drafted_all, folder).sum())
        print(f"\n2. Planted faults, {len(second):,} flights from July to December\n")
        for s in scores:
            print(f"{s['fault']:32} drafted {s['drafted']:5.0%}   by hand {s['by_hand']:5.0%}")
        print(f"Real rows wrongly set aside: drafted {clean['drafted']:,}, by hand {clean['by_hand']:,}. "
              f"The draft used exactly as proposed: {untouched:,}")
        scores.append({"fault": "real rows set aside (count)", **clean})
        with open(out / "planted_faults.csv", "w", newline="") as f:
            w = csv.DictWriter(f, scores[0], lineterminator="\n")
            w.writeheader()
            w.writerows(scores)
        chart(scores[:-1], out / "planted_faults.png")
        print("\n3. Speed, with DuckDB limited to 500 MB\n")
        for s in speed(source, contract_file, folder):
            print(s)


if __name__ == "__main__":
    main()
