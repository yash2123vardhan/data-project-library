"""Check behaviour that must hold on any computer. Timings are never tested, because they vary."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("psycopg")
import pg_lab as lab
import pg_server

pytestmark = pytest.mark.skipif(pg_server.find_bin() is None, reason="PostgreSQL is not installed")
ROWS = 100_000


@pytest.fixture(scope="module")
def con():
    with pg_server.server() as connection:
        lab.build(connection, ROWS)
        yield connection


def test_both_keys_hold_the_same_values_in_a_different_order(con):
    same, distinct = con.execute("SELECT sum(placed) = sum(scattered), count(DISTINCT scattered) FROM orders").fetchone()
    assert same and distinct == ROWS
    order = dict(con.execute("SELECT attname, correlation FROM pg_stats WHERE tablename = 'orders'"))
    assert order["placed"] > 0.99 and abs(order["scattered"]) < 0.1


def test_every_scan_type_is_really_used_and_scattered_rows_touch_more_pages(con):
    rows = lab.crossover(con, ROWS, repeat=1, shares=[0.01])  # raises if the forced scan is not used
    pages = {r["key"]: r["index_pages"] for r in rows}
    assert pages["scattered"] > 10 * pages["placed"]


def test_forcing_a_scan_never_changes_the_answer(con):
    answers = set()
    for scan in (*lab.SCANS, None):
        lab.force(con, scan)
        answers.add(con.execute("SELECT sum(amount) FROM orders WHERE scattered <= 5000").fetchone()[0])
    assert len(answers) == 1


def test_covering_index_avoids_the_table(con):
    assert [r["scan"] for r in lab.covering(con, ROWS, repeat=1)][1] == "index only"


def test_index_on_the_updated_column_stops_in_page_updates(con):
    hot = {r["setup"]: r["hot_percent"] for r in lab.writes(con, batch=5_000, repeat=1)}
    assert hot["5 indexes"] > 95 and hot["1 index, on the updated column"] == 0


def test_extended_statistics_fix_the_row_estimate(con):
    before, after = lab.estimates(con, repeat=1)
    assert before["rows_expected"] < before["rows_real"] / 10
    assert after["rows_expected"] == pytest.approx(after["rows_real"], rel=0.25)
