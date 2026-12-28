import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import speed_lab as sl


def test_data_is_repeatable_and_has_the_planned_mix():
    con = sqlite3.connect(":memory:")
    sl.build(con, 10_000)
    mix = dict(con.execute("SELECT status, count(*) FROM orders GROUP BY status"))
    assert mix == {"disputed": 10, "returned": 1000, "paid": 8990}


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    return sl.run(50_000, tmp_path_factory.mktemp("lab") / "x.db")


def test_lookup_uses_the_index(lab):
    plans = {r["query"]: r["plan_after"] for r in lab[0]}
    assert "by_customer" in plans["Find one customer's orders"]
    assert "SCAN orders" in plans["Total of everything"]


def test_indexes_make_the_file_bigger(lab):
    assert lab[1]["size_after_mb"] > lab[1]["size_before_mb"]
