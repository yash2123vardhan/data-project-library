import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import check_csv as cc

ORDERS = ROOT / "sample/orders.csv"
CONTRACT = json.loads((ROOT / "sample/orders.contract.json").read_text())


def check(tmp_path, body: str, contract: dict) -> dict:
    path = tmp_path / "x.csv"
    path.write_text(body)
    with cc.Checker(path, contract, tmp_path) as c:
        return {(r.column, r.check): r for r in c.run()}


@pytest.fixture(scope="module")
def orders():
    with cc.Checker(ORDERS, CONTRACT) as c:
        return {(r.column, r.check): r.bad for r in c.run()}


@pytest.mark.parametrize("key, planted", [
    (("city", "missing"), 50), (("amount", "not a valid number"), 5), (("amount", "above 1000"), 2), (("amount", "below 0"), 1),
    (("status", "extra spaces"), 20), (("order_date", "not a valid date"), 4), (("order_id", "repeated key"), 6)])
def test_every_planted_fault_is_counted(orders, key, planted):
    assert orders[key] == planted


def test_split_loses_no_row_and_the_good_half_passes(tmp_path):
    with cc.Checker(ORDERS, CONTRACT) as c:
        good, bad = c.split(c.run(), tmp_path)
        assert good + bad == c.rows == 1006
    assert "order_id: repeated key" in (tmp_path / "rejected.csv").read_text()
    with cc.Checker(tmp_path / "accepted.csv", CONTRACT) as again:
        assert again.rows == good and not [r for r in again.run() if r.status == "FAIL"]


def test_blanks_within_the_allowance_are_kept(tmp_path):
    path = tmp_path / "x.csv"
    path.write_text("id,v\n1,a\n2,\n3,c\n4,d\n")
    with cc.Checker(path, {"columns": {"v": {"max_missing": 0.25}}}) as c:
        assert c.split(c.run(), tmp_path) == (4, 0)


def test_a_line_with_too_many_cells_is_reported_not_dropped_silently(tmp_path):
    found = check(tmp_path, "id,v\n" + "".join(f"{i},a\n" for i in range(50)) + "7,a,b,c\n8,z\n", {})
    assert found[("(file)", "line cannot be read")].status == "FAIL"


def test_line_numbers_point_at_the_file(tmp_path):
    found = check(tmp_path, "id\n1\n2\nx\n", {"columns": {"id": {"type": "integer"}}})
    assert found[("id", "not a valid integer")].first_line == 4


def test_missing_column_and_empty_file(tmp_path):
    assert check(tmp_path, "a\n1\n", {"columns": {"b": {}}})[("b", "column is missing")].status == "FAIL"
    assert check(tmp_path, "a,b\n", {})[("(file)", "file has no rows")].status == "FAIL"


def test_rules_compare_columns_and_ignore_blanks(tmp_path):
    rule = {"rules": [{"name": "end after start", "sql": "b >= a"}], "columns": {"a": {"type": "integer"}, "b": {"type": "integer"}}}
    assert check(tmp_path, "a,b\n1,2\n10,9\n5,\n", rule)[("(rule)", "end after start")].bad == 1


def test_reference_to_another_file(tmp_path):
    (tmp_path / "cities.csv").write_text("code\nCHI\nNYC\n")
    contract = {"references": [{"column": "city", "file": "cities.csv", "to": "code"}]}
    assert check(tmp_path, "city,n\nCHI,1\nLON,2\n,3\n", contract)[("city", "not found in cities.csv")].bad == 1


def test_a_quiet_day_stands_out(tmp_path):
    body = "day,n\n" + "".join(f"2026-01-{d:02d},{i}\n" for d in range(1, 29) for i in range(2 if d == 14 else 30))
    found = check(tmp_path, body, {"columns": {"day": {"type": "date"}}, "daily": {"date": "day"}})
    odd = found[("(file)", "odd number of rows for the day")]
    assert odd.bad == 1 and "2026-01-14" in odd.example and odd.status == "warn"


def test_odd_column_names_and_quotes_are_safe(tmp_path):
    found = check(tmp_path, 'my "col",it\'s\n1,a\n1,b\n', {"key": ['my "col"'], "columns": {"it's": {"allowed": ["a", "it's"]}}})
    assert found[("it's", "value not allowed")].bad == 1


@pytest.mark.parametrize("contract", [{"colums": {}}, {"columns": {"a": {"mx": 3}}}, {"columns": {"a": {"type": "int"}}}])
def test_a_spelling_mistake_in_the_contract_is_an_error(tmp_path, contract):
    with pytest.raises(cc.ContractError):
        check(tmp_path, "a\n1\n", contract)


def test_exit_codes(tmp_path):
    def code(*args):
        return subprocess.run([sys.executable, ROOT / "check_csv.py", *map(str, args)], capture_output=True).returncode

    good, contract = tmp_path / "good.csv", tmp_path / "c.json"
    good.write_text("a\n1\n2\n")
    contract.write_text('{"columns": {"a": {"type": "integer"}}}')
    assert code("run", good, "--contract", contract) == 0
    assert code("run", ORDERS, "--contract", ROOT / "sample/orders.contract.json") == 1
    assert code("run", tmp_path / "none.csv", "--contract", contract) == 2


def test_a_drafted_contract_accepts_its_own_file(tmp_path):
    path = tmp_path / "x.csv"
    path.write_text("n,x,c\n" + "".join(f"{i},{i / 2},{'ab'[i % 2]}\n" for i in range(100)))
    draft = cc.propose(path)
    assert (draft["columns"]["n"]["type"], draft["columns"]["x"]["type"], draft["columns"]["c"]["allowed"]) == ("integer", "number", ["a", "b"])
    with cc.Checker(path, draft) as c:
        assert all(r.status == "pass" for r in c.run())
