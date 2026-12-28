#!/usr/bin/env python3
"""Measure how much indexes speed up SQL queries, and what they cost.

    python speed_lab.py --rows 1000000

Uses SQLite, which comes with Python. Everything runs on made-up data in a temporary file.
"""
from __future__ import annotations

import argparse
import csv
import sqlite3
import statistics
import tempfile
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).parent
BG, INK, MUTED, BLUE, ORANGE = "#191919", "#efefef", "#a6a6a6", "#338ced", "#e76624"
plt.rcParams.update({"figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": "#474747",
                     "axes.spines.top": False, "axes.spines.right": False, "font.size": 10})

QUERIES = {
    "Find one customer's orders": "SELECT * FROM orders WHERE customer_id = 4242",
    "Newest 20 orders": "SELECT * FROM orders ORDER BY order_day DESC, order_id DESC LIMIT 20",
    "One customer, one month": "SELECT sum(amount) FROM orders WHERE customer_id = 77 AND order_day BETWEEN 300 AND 330",
    "Rare status (0.1% of rows)": "SELECT count(*), sum(amount) FROM orders WHERE status = 'disputed'",
    "Common status (90% of rows)": "SELECT count(*), sum(amount) FROM orders WHERE status = 'paid'",
    "Total of everything": "SELECT sum(amount) FROM orders",
}
INDEXES = ["CREATE INDEX by_customer ON orders(customer_id, order_day)", "CREATE INDEX by_day ON orders(order_day)",
           "CREATE INDEX by_status ON orders(status)"]


def build(con: sqlite3.Connection, rows: int) -> None:
    """Repeatable made-up orders. The multipliers only scatter the values."""
    con.executescript("DROP TABLE IF EXISTS orders; CREATE TABLE orders(order_id INTEGER PRIMARY KEY, customer_id INT, "
                      "order_day INT, status TEXT, amount REAL)")
    con.execute("""WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < ?)
        INSERT INTO orders SELECT i, (i * 7919) % 50000, (i * 104729) % 730,
          CASE WHEN i % 1000 = 0 THEN 'disputed' WHEN i % 10 = 1 THEN 'returned' ELSE 'paid' END,
          5 + (i * 31) % 200 FROM n""", (rows,))
    con.commit()


def timed(con: sqlite3.Connection, sql: str, repeat: int = 5) -> tuple[float, list]:
    """Middle of several runs, in milliseconds, after one warm-up run."""
    answer = con.execute(sql).fetchall()
    times = []
    for _ in range(repeat):
        start = time.perf_counter()
        con.execute(sql).fetchall()
        times.append(1000 * (time.perf_counter() - start))
    return statistics.median(times), answer


def plan(con: sqlite3.Connection, sql: str) -> str:
    return "; ".join(r[3] for r in con.execute("EXPLAIN QUERY PLAN " + sql))


def insert_time(con: sqlite3.Connection, count: int = 20_000) -> float:
    data = [(i % 50000, i % 730, "paid", 10.0) for i in range(count)]
    start = time.perf_counter()
    con.executemany("INSERT INTO orders(customer_id, order_day, status, amount) VALUES (?, ?, ?, ?)", data)
    spent = 1000 * (time.perf_counter() - start)
    con.rollback()
    return spent


def run(rows: int, path: Path) -> tuple[list[dict], dict[str, float]]:
    con = sqlite3.connect(path)
    build(con, rows)
    before = {q: timed(con, sql) for q, sql in QUERIES.items()}
    cost = {"insert_before_ms": insert_time(con), "size_before_mb": path.stat().st_size / 1e6}
    for sql in INDEXES:
        con.execute(sql)
    con.execute("ANALYZE")
    con.commit()
    results = []
    for q, sql in QUERIES.items():
        ms, answer = timed(con, sql)
        if sorted(map(str, answer)) != sorted(map(str, before[q][1])):
            raise AssertionError(f"the answer changed: {q}")
        results.append({"query": q, "before_ms": round(before[q][0], 3), "after_ms": round(ms, 3),
                        "times_faster": round(before[q][0] / ms, 2), "plan_after": plan(con, sql)})
    cost |= {"insert_after_ms": insert_time(con), "size_after_mb": path.stat().st_size / 1e6}
    con.close()
    return results, cost


def chart(results: list[dict], rows: int, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(11, 5.6))
    for i, r in enumerate(reversed(results)):
        ax.plot([r["before_ms"], r["after_ms"]], [i, i], color="#5a5a5a", lw=2, zorder=1)
        ax.scatter(r["before_ms"], i, color=ORANGE, s=80, zorder=2, label="Without index" if i == 0 else None)
        ax.scatter(r["after_ms"], i, color=BLUE, s=80, zorder=3, label="With index" if i == 0 else None)
        t = r["times_faster"]
        note = f"{t:,.0f}x faster" if t >= 1.5 else "about the same" if t > 0.85 else f"{1 / t:.1f}x slower"
        ax.text(1.02, i, note, transform=ax.get_yaxis_transform(), va="center")
    ax.set_yticks(range(len(results)), [r["query"] for r in reversed(results)], color=INK)
    ax.set_xscale("log")
    ax.set_xlabel("Milliseconds, log scale (each step is 10 times longer)")
    ax.grid(axis="x", color="#303030")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.14), ncols=2)
    ax.set_title(f"Indexes help when you need a few rows, not most of them ({rows:,} rows)", loc="left", weight="bold", fontsize=13)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rows", type=int, default=1_000_000)
    p.add_argument("--out", type=Path, default=HERE / "output")
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        results, cost = run(a.rows, Path(tmp) / "lab.db")
    a.out.mkdir(exist_ok=True)
    with open(a.out / "results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, results[0], lineterminator="\n")
        w.writeheader()
        w.writerows(results)
    chart(results, a.rows, a.out / "index_speed.png")
    for r in results:
        print(f"{r['query']:30} {r['before_ms']:9.3f} ms -> {r['after_ms']:9.3f} ms   {r['plan_after']}")
    print(f"Adding 20,000 rows: {cost['insert_before_ms']:.0f} ms -> {cost['insert_after_ms']:.0f} ms. "
          f"File size: {cost['size_before_mb']:.0f} MB -> {cost['size_after_mb']:.0f} MB")


if __name__ == "__main__":
    main()
