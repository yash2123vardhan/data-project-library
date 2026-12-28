"""Draw the two PostgreSQL charts from the CSV files in output/."""
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = Path(__file__).parent / "output"
BG, INK, MUTED, BLUE, ORANGE, GREEN = "#191919", "#efefef", "#a6a6a6", "#338ced", "#e76624", "#2fa86b"
plt.rcParams.update({"figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": "#474747",
                     "axes.spines.top": False, "axes.spines.right": False, "font.size": 10})
SCANS = {"seq": ("Read whole table", ORANGE), "index": ("Index scan", BLUE), "bitmap": ("Bitmap scan", GREEN)}


def read(name: str) -> list[dict]:
    with open(OUT / f"pg_{name}.csv", newline="") as f:
        return list(csv.DictReader(f))


def crossover() -> None:
    rows = read("crossover")
    fig, axes = plt.subplots(1, 2, figsize=(12, 5.4), sharey=True)
    for ax, key, title in zip(axes, ("placed", "scattered"), ("Rows stored next to each other", "Rows spread across the table")):
        part = [r for r in rows if r["key"] == key and float(r["share"]) >= 0.001]
        share = [100 * float(r["share"]) for r in part]
        for scan, (name, color) in SCANS.items():
            ax.plot(share, [float(r[f"{scan}_ms"]) for r in part], color=color, lw=2, label=name)
        ax.scatter(share, [float(r[f"{r['pick_default']}_ms"]) for r in part], s=70, facecolor=BG, edgecolor=INK,
                   lw=1.6, zorder=5, label="Planner's choice (default settings)")
        ax.set(xscale="log", yscale="log", xlabel="Share of the table read (log scale)")
        ax.set_xticks([0.1, 1, 10, 100], ["0.1%", "1%", "10%", "100%"])
        ax.set_title(title, loc="left", weight="bold")
        ax.grid(axis="y", color="#303030")
        ax.set_axisbelow(True)
    axes[0].set_yticks([1, 10, 100, 1000], ["1 ms", "10 ms", "100 ms", "1 s"])
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncols=4, frameon=False)
    fig.suptitle("The same share of rows can be cheap or expensive, depending on where they sit in the table",
                 x=0.01, ha="left", weight="bold", fontsize=13)
    fig.tight_layout(rect=(0, 0.06, 1, 0.98), w_pad=3)
    fig.savefig(OUT / "pg_crossover.png", dpi=150)
    plt.close(fig)


def writes() -> None:
    rows = read("writes")[::-1]
    fig, axes = plt.subplots(1, 2, figsize=(12, 3.9), sharey=True)
    for ax, kind, title in zip(axes, ("insert", "update"), ("Add 100,000 rows", "Update one column in 100,000 rows")):
        values = [float(r[f"{kind}_ms"]) for r in rows]
        ax.barh([r["setup"] for r in rows], values, color=BLUE, height=0.6)
        for i, (v, r) in enumerate(zip(values, rows)):
            ax.text(v, i, f"  {v:,.0f} ms, {float(r[f'{kind}_wal_mb']):.0f} MB log", va="center")
        ax.set_xlim(0, max(values) * 1.4)
        ax.set_xticks([])
        ax.spines["bottom"].set_visible(False)
        ax.tick_params(axis="y", labelcolor=INK, length=0)
        ax.set_title(title, loc="left", weight="bold")
    fig.suptitle("Every index slows inserts. An index on the column you update slows updates most",
                 x=0.01, ha="left", weight="bold", fontsize=13)
    fig.tight_layout(rect=(0, 0, 1, 0.98), w_pad=3)
    fig.savefig(OUT / "pg_writes.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    crossover()
    writes()
