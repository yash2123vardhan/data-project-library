#!/usr/bin/env python3
"""When does an index pay for itself in PostgreSQL? Four experiments on made-up orders.

    python pg_lab.py                    # 3 million rows, about 5 minutes
    python pg_lab.py --rows 300000      # quick look

1. crossover  Read a growing share of the table with every scan type. Where does the index stop winning,
              and does the planner switch at the right place?
2. covering   What does an index that holds every needed column buy?
3. writes     What does each index cost on INSERT and UPDATE?
4. estimates  What happens when columns depend on each other and the planner does not know?
"""
from __future__ import annotations

import argparse
import csv
import statistics
from pathlib import Path

from pg_server import server

HERE = Path(__file__).parent
SHARES = [0.00001, 0.0001, 0.001, 0.003, 0.01, 0.03, 0.1, 0.2, 0.35, 0.5, 0.75, 1.0]  # part of the table read
SCANS = {"seq": "enable_seqscan", "index": "enable_indexscan", "bitmap": "enable_bitmapscan"}
NODE = {"Seq Scan": "seq", "Index Scan": "index", "Bitmap Heap Scan": "bitmap", "Index Only Scan": "index only"}


def build(con, rows: int) -> None:
    """Two keys hold the same values 1..rows. `placed` follows the order on disk, `scattered` is shuffled."""
    con.execute("DROP TABLE IF EXISTS orders")
    con.execute("SELECT setseed(0.42)")
    con.execute(f"""CREATE TABLE orders AS
        SELECT i AS placed, (row_number() OVER (ORDER BY random()))::int AS scattered,
               (random() * 200)::numeric(8, 2) AS amount, repeat('x', 60) AS note
        FROM generate_series(1, {int(rows)}) i""")
    con.execute("CREATE TABLE sorted AS SELECT * FROM orders ORDER BY placed")
    con.execute("DROP TABLE orders")
    con.execute("ALTER TABLE sorted RENAME TO orders")
    con.execute("CREATE INDEX orders_placed ON orders (placed)")
    con.execute("CREATE INDEX orders_scattered ON orders (scattered)")
    con.execute("VACUUM (FREEZE, ANALYZE) orders")


def explain(con, sql: str) -> dict:
    return con.execute(f"EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) {sql}").fetchone()[0][0]


def scan_node(plan: dict) -> dict:
    """The part of the plan that reads the table."""
    while "Plans" in plan and plan["Node Type"] not in NODE:
        plan = plan["Plans"][0]
    return plan


def measure(con, sql: str, repeat: int) -> dict:
    explain(con, sql)  # warm-up
    runs = [explain(con, sql) for _ in range(repeat)]
    node = scan_node(runs[0]["Plan"])
    return {"scan": NODE[node["Node Type"]], "ms": statistics.median(r["Execution Time"] for r in runs),
            "pages": node["Shared Hit Blocks"] + node["Shared Read Blocks"]}


def force(con, scan: str | None) -> None:
    """Allow only one kind of scan, or all of them for None."""
    for name, setting in SCANS.items():
        con.execute(f"SET {setting} = {'on' if scan in (None, name) else 'off'}")


def crossover(con, rows: int, repeat: int = 5, shares=SHARES) -> list[dict]:
    out = []
    for key in ("placed", "scattered"):
        for share in shares:
            sql = f"SELECT sum(amount) FROM orders WHERE {key} <= {max(1, round(rows * share))}"
            row = {"key": key, "share": share}
            for scan in SCANS:
                force(con, scan)
                m = measure(con, sql, repeat)
                if m["scan"] != scan:
                    raise RuntimeError(f"asked for a {scan} scan, got {m['scan']}")
                row |= {f"{scan}_ms": round(m["ms"], 3), f"{scan}_pages": m["pages"]}
            force(con, None)
            best = min(row[f"{s}_ms"] for s in SCANS)
            for name, cost in (("default", 4.0), ("ssd", 1.1)):
                con.execute(f"SET random_page_cost = {cost}")
                plan = con.execute(f"EXPLAIN (FORMAT JSON) {sql}").fetchone()[0][0]["Plan"]
                pick = NODE[scan_node(plan)["Node Type"]]
                row |= {f"pick_{name}": pick, f"regret_{name}": round(row[f"{pick}_ms"] / best, 2)}
            con.execute("RESET random_page_cost")
            out.append(row)
    return out


def covering(con, rows: int, repeat: int = 5) -> list[dict]:
    """Read 1% of the table through the shuffled key: plain index against one that also stores the amount."""
    sql = f"SELECT sum(amount) FROM orders WHERE scattered <= {round(rows * 0.01)}"
    size = "SELECT pg_relation_size(%s) / 1e6"
    out = [{"index": "plain", **measure(con, sql, repeat), "size_mb": float(con.execute(size, ["orders_scattered"]).fetchone()[0])}]
    con.execute("CREATE INDEX orders_covering ON orders (scattered) INCLUDE (amount)")
    con.execute("VACUUM ANALYZE orders")
    out.append({"index": "covering", **measure(con, sql, repeat),
                "size_mb": float(con.execute(size, ["orders_covering"]).fetchone()[0])})
    con.execute("DROP INDEX orders_covering")
    return out


def writes(con, batch: int = 100_000, repeat: int = 3) -> list[dict]:
    """Time and write-ahead log per batch as indexes are added. `touched` is the column the UPDATE changes."""
    setups = [("no extra index", []), ("1 index", ["a"]), ("3 indexes", ["a", "b", "c"]),
              ("5 indexes", ["a", "b", "c", "d", "e"]), ("1 index, on the updated column", ["touched"])]
    out = []
    for name, columns in setups:
        runs = []
        for _ in range(repeat):
            con.execute("DROP TABLE IF EXISTS w")
            con.execute("""CREATE TABLE w (id int PRIMARY KEY, a int, b int, c int, d int, e int, touched int)
                           WITH (fillfactor = 50)""")  # room on each page for new row versions
            for c in columns:
                con.execute(f"CREATE INDEX ON w ({c})")
            con.execute("SELECT setseed(0.1)")
            values = ", ".join(["(random() * 1e9)::int"] * 6)
            insert = timed_write(con, f"INSERT INTO w SELECT i, {values} FROM generate_series(1, {batch}) i")
            con.execute("VACUUM ANALYZE w")
            con.execute("CHECKPOINT")
            update = timed_write(con, "UPDATE w SET touched = touched + 1")
            con.execute("SELECT pg_stat_force_next_flush()")
            done, hot = con.execute("SELECT n_tup_upd, n_tup_hot_upd FROM pg_stat_user_tables WHERE relname = 'w'").fetchone()
            runs.append((*insert, *update, 100 * hot / done))
        mid = [statistics.median(col) for col in zip(*runs)]
        out.append({"setup": name, "insert_ms": round(mid[0], 1), "insert_wal_mb": round(mid[1], 1),
                    "update_ms": round(mid[2], 1), "update_wal_mb": round(mid[3], 1), "hot_percent": round(mid[4], 1)})
    con.execute("DROP TABLE w")
    return out


def estimates(con, repeat: int = 5) -> list[dict]:
    """Country, region and city move together, but by default the planner multiplies their shares as if unrelated."""
    n = con.execute("SELECT count(*) FROM orders").fetchone()[0]
    con.execute("DROP TABLE IF EXISTS shops")
    con.execute(f"""CREATE TABLE shops AS SELECT i AS shop_id, i % 50 AS city, i % 50 / 5 AS region, i % 50 / 10 AS country
                    FROM generate_series(1, {n}) i""")
    con.execute("ANALYZE shops")
    sql = """SELECT sum(o.amount) FROM shops s JOIN orders o ON o.scattered = s.shop_id
             WHERE s.city = 7 AND s.region = 1 AND s.country = 0"""
    out = []
    for name in ("default statistics", "extended statistics"):
        if name.startswith("extended"):
            con.execute("CREATE STATISTICS shops_place (dependencies, mcv) ON city, region, country FROM shops")
            con.execute("ANALYZE shops")
        explain(con, sql)
        runs = [explain(con, sql) for _ in range(repeat)]
        plan = runs[0]["Plan"]
        join = next(node for node in walk(plan) if "Join Type" in node)
        shops = next(node for node in walk(plan) if node.get("Relation Name") == "shops")
        out.append({"statistics": name, "rows_expected": shops["Plan Rows"], "rows_real": shops["Actual Rows"],
                    "join": join["Node Type"], "ms": round(statistics.median(r["Execution Time"] for r in runs), 1)})
    con.execute("DROP TABLE shops")
    return out


def walk(plan: dict):
    yield plan
    for child in plan.get("Plans", []):
        yield from walk(child)


def timed_write(con, sql: str) -> tuple[float, float]:
    before = con.execute("SELECT pg_current_wal_insert_lsn()").fetchone()[0]
    ms = con.execute(f"EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) {sql}").fetchone()[0][0]["Execution Time"]
    wal = con.execute("SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(), %s) / 1e6", [before]).fetchone()[0]
    return ms, float(wal)


def save(rows: list[dict], path: Path) -> None:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rows", type=int, default=3_000_000)
    p.add_argument("--out", type=Path, default=HERE / "output")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    with server() as con:
        print(con.execute("SELECT version()").fetchone()[0])
        build(con, a.rows)
        pages, mb = con.execute("SELECT relpages, pg_relation_size('orders') / 1e6 FROM pg_class WHERE relname = 'orders'").fetchone()
        print(f"{a.rows:,} rows, {pages:,} pages, {mb:.0f} MB")
        for name, rows in (("crossover", crossover(con, a.rows)), ("covering", covering(con, a.rows)), ("writes", writes(con)),
                           ("estimates", estimates(con))):
            save(rows, a.out / f"pg_{name}.csv")
            print(f"\n{name}")
            for r in rows:
                print("  " + "  ".join(f"{k}={v:.3f}" if isinstance(v, float) else f"{k}={v}" for k, v in r.items()))


if __name__ == "__main__":
    main()
