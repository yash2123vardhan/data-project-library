import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import check_csv as cc


@pytest.fixture(scope="module")
def found():
    df = pd.read_csv(ROOT / "sample/orders.csv", dtype=str)
    issues = cc.find_issues(df, json.loads((ROOT / "sample/rules.json").read_text()))
    return {(r.column, r.check): r.rows for r in issues.itertuples()}


@pytest.mark.parametrize("key, planted", [
    (("city", "missing"), 50), (("amount", "not a number"), 5), (("amount", "extreme value"), 3),
    (("status", "extra spaces"), 20), (("order_date", "not a date"), 4), (("(whole row)", "repeated row"), 6),
    (("order_id", "should be unique"), 6), (("amount", "below 0"), 1), (("amount", "above 1000"), 2)])
def test_every_planted_fault_is_found(found, key, planted):
    assert found[key] == planted


def test_clean_data_has_no_issues():
    assert cc.find_issues(pd.DataFrame({"a": ["1", "2", "3"], "b": ["x", "y", "z"]})).empty


def test_missing_column_is_reported():
    assert cc.find_issues(pd.DataFrame({"a": ["1", "2"]}), {"b": {}}).check.tolist() == ["column is missing"]


def test_report_is_safe_to_open():
    df = pd.DataFrame({"a": ["<script>x</script>", None]})
    assert "<script>" not in cc.report(cc.find_issues(df), df, "x.csv")
