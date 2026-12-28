#!/usr/bin/env python3
"""Check a CSV against a written contract, and split it into rows to load and rows to look at.

    python check_csv.py run sample/orders.csv --contract sample/orders.contract.json
    python check_csv.py propose trusted.csv > draft.contract.json

Exit codes: 0 safe to load, 1 the contract is broken, 2 the check itself could not run.
The CSV is never changed.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

import duckdb

TYPES = {"integer": "BIGINT", "number": "DOUBLE", "date": "DATE", "timestamp": "TIMESTAMP", "text": "VARCHAR"}
BLANKS = ["", "NA", "N/A", "NULL", "null", "NaN", "None"]
COLUMN_KEYS = {"type", "max_missing", "min", "max", "allowed", "pattern", "severity"}
TOP_KEYS = {"key", "columns", "references", "rules", "daily"}


class ContractError(ValueError):
    """The contract is wrong, so nothing can be said about the data."""


@dataclass
class Result:
    check: str
    column: str
    severity: str     # "error" stops the load, "warn" does not
    bad: int
    allowed: int      # rows that may be bad before this counts as broken
    first_line: int | None = None
    example: str = ""
    row_level: bool = True

    @property
    def status(self) -> str:
        return "pass" if self.bad <= self.allowed else "FAIL" if self.severity == "error" else "warn"


def name(column: str) -> str:
    return '"' + column.replace('"', '""') + '"'


def text(value) -> str:
    return "'" + str(value).replace("'", "''") + "'"


class Checker:
    def __init__(self, csv: Path, contract: dict, base: Path = Path("."), memory: str = "1GB"):
        self.contract, self.base = contract, base
        self._tmp = tempfile.TemporaryDirectory()  # larger-than-memory files spill to disk here
        self.db = duckdb.connect(f"{self._tmp.name}/check.db", config={"memory_limit": memory, "threads": 2})
        self._validate()
        self._load(csv)

    def close(self) -> None:
        self.db.close()
        self._tmp.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _validate(self) -> None:
        """A typing mistake in a contract must not quietly switch a check off."""
        unknown = set(self.contract) - TOP_KEYS
        for column, spec in self.contract.get("columns", {}).items():
            unknown |= set(spec) - COLUMN_KEYS
            if spec.get("type", "text") not in TYPES:
                raise ContractError(f"{column}: unknown type {spec['type']!r}")
        if unknown:
            raise ContractError(f"unknown settings in the contract: {', '.join(sorted(unknown))}")

    def _load(self, csv: Path) -> None:
        """Read everything as text, so a bad value becomes a finding and not a crash."""
        self.db.execute(f"""CREATE TABLE raw AS SELECT row_number() OVER () AS _row, * FROM read_csv({text(csv)},
            header = true, all_varchar = true, store_rejects = true, nullstr = [{', '.join(map(text, BLANKS))}])""")
        self.columns = [r[0] for r in self.db.execute("DESCRIBE raw").fetchall()][1:]
        self.rows = self.db.execute("SELECT count(*) FROM raw").fetchone()[0]
        self.malformed = self.db.execute("SELECT count(DISTINCT line), min(line) FROM reject_errors").fetchone()
        spec = self.contract.get("columns", {})
        cast = [f"TRY_CAST(nullif(trim({name(c)}), '') AS {TYPES[spec.get(c, {}).get('type', 'text')]}) AS {name(c)}" for c in self.columns]
        self.db.execute(f"CREATE VIEW typed AS SELECT _row, {', '.join(cast)} FROM raw")

    def row_checks(self) -> list[tuple[str, str, str, float, str]]:
        """(check, column, severity, allowed share, SQL that is true for a bad row)"""
        out = []
        for column, spec in self.contract.get("columns", {}).items():
            if column not in self.columns:
                continue
            level, raw, typed = spec.get("severity", "error"), f"r.{name(column)}", f"t.{name(column)}"
            blank = f"nullif(trim({raw}), '') IS NULL"
            if spec.get("max_missing", 1) < 1:
                out.append(("missing", column, level, spec["max_missing"], blank))
            if spec.get("type", "text") != "text":
                out.append((f"not a valid {spec['type']}", column, level, 0, f"NOT ({blank}) AND {typed} IS NULL"))
            out.append(("extra spaces", column, "warn", 0, f"{raw} <> trim({raw}) AND NOT ({blank})"))
            for key, sign in (("min", "<"), ("max", ">")):
                if key in spec:
                    limit = text(spec[key]) if isinstance(spec[key], str) else spec[key]
                    out.append((f"{'below' if key == 'min' else 'above'} {spec[key]}", column, level, 0, f"{typed} {sign} {limit}"))
            if "allowed" in spec:
                out.append(("value not allowed", column, level, 0, f"{typed}::VARCHAR NOT IN ({', '.join(map(text, spec['allowed']))})"))
            if "pattern" in spec:
                out.append(("wrong format", column, level, 0, f"NOT regexp_full_match({typed}::VARCHAR, {text(spec['pattern'])})"))
        for ref in self.contract.get("references", []):
            other = f"read_csv({text(self.base / ref['file'])}, header = true, all_varchar = true)"
            out.append((f"not found in {Path(ref['file']).name}", ref["column"], ref.get("severity", "error"), ref.get("max_bad", 0),
                        f"t.{name(ref['column'])} IS NOT NULL AND t.{name(ref['column'])}::VARCHAR NOT IN "
                        f"(SELECT {name(ref['to'])} FROM {other} WHERE {name(ref['to'])} IS NOT NULL)"))
        for i, rule in enumerate(self.contract.get("rules", [])):
            out.append((rule["name"], "(rule)", rule.get("severity", "error"), rule.get("max_bad", 0), f"NOT coalesce(x._rule{i}, true)"))
        if self.contract.get("key"):
            keys = ", ".join(f"t.{name(c)}" for c in self.contract["key"])
            out.append(("repeated key", ", ".join(self.contract["key"]), "error", 0,
                        f"row_number() OVER (PARTITION BY {keys} ORDER BY t._row) > 1"))
        return out

    def run(self) -> list[Result]:
        results = [Result("line cannot be read", "(file)", "error", self.malformed[0], 0, self.malformed[1], row_level=False)]
        for column in self.contract.get("columns", {}):
            if column not in self.columns:
                results.append(Result("column is missing", column, "error", self.rows, 0, 1, row_level=False))
        gone = [c for c in self.contract.get("key", []) if c not in self.columns]
        if gone:
            raise ContractError(f"key columns not in the file: {', '.join(gone)}")
        if self.rows == 0:
            return results + [Result("file has no rows", "(file)", "error", 1, 0, row_level=False)]
        checks = self.row_checks()
        rules = "".join(f", ({r['sql']}) AS _rule{i}" for i, r in enumerate(self.contract.get("rules", [])))
        flags = "".join(f", coalesce({sql}, false) AS _c{i}" for i, (*_, sql) in enumerate(checks))
        self.db.execute(f"""CREATE OR REPLACE TABLE flags AS SELECT r._row{flags} FROM raw r JOIN typed t USING (_row)
                            JOIN (SELECT _row{rules} FROM typed) x USING (_row)""")
        if checks:
            parts = ", ".join(f"count(*) FILTER (_c{i}), min(_row) FILTER (_c{i})" for i in range(len(checks)))
            totals = self.db.execute(f"SELECT {parts} FROM flags").fetchone()
        for i, (check, column, level, share, _) in enumerate(checks):
            bad, first = totals[2 * i], totals[2 * i + 1]
            example = ""
            if bad and column in self.columns:
                example = str(self.db.execute(f"SELECT {name(column)} FROM raw WHERE _row = {first}").fetchone()[0])
            results.append(Result(check, column, level, bad, int(share * self.rows), first + 1 if first else None, example))
        self.checks = checks
        return results + self.daily()

    def daily(self) -> list[Result]:
        """Days with an odd number of rows, or an odd share of blanks, compared with the same weekday.

        Distance from the middle is measured in robust standard deviations, so one terrible day cannot hide itself.
        """
        spec = self.contract.get("daily")
        if not spec:
            return []
        day, limit, out = spec["date"], spec.get("limit", 6), []
        watch = [("rows", "count(*)", 0.0)] + [(c, f"avg(({name(c)} IS NULL)::INT)", spec.get("min_change", 0.05)) for c in spec.get("blanks", [])]
        for label, measure, least in watch:
            self.db.execute(f"""CREATE OR REPLACE TABLE days AS
                WITH d AS (SELECT ({day})::DATE AS day, {measure} AS value FROM typed WHERE ({day}) IS NOT NULL GROUP BY 1),
                m AS (SELECT dayofweek(day) AS w, median(value) AS middle, 1.4826 * mad(value) AS spread FROM d GROUP BY 1)
                SELECT day, value, middle, (value - middle) / greatest(spread, 0.01 * abs(middle), 1e-9) AS distance
                FROM d JOIN m ON dayofweek(d.day) = m.w WHERE abs(value - middle) >= {least}""")
            odd = self.db.execute(f"SELECT day, value, middle FROM days WHERE abs(distance) > {limit} ORDER BY abs(distance) DESC").fetchall()
            shown = "; ".join(f"{d}: {v:,.0f} against {m:,.0f}" if label == "rows" else f"{d}: {v:.0%} against {m:.0%}" for d, v, m in odd[:3])
            out.append(Result("odd number of rows for the day" if label == "rows" else "odd share of blanks for the day",
                              "(file)" if label == "rows" else label, spec.get("severity", "warn"), len(odd), 0, None, shown, row_level=False))
        return out

    def split(self, results: list[Result], out: Path) -> tuple[int, int]:
        """Write accepted.csv and rejected.csv. A row is rejected if it breaks an error-level check, with the reasons listed.

        Blanks within the allowed share are accepted: a tolerated gap is not a reason to lose a row.
        """
        severe = [(i, c) for i, c in enumerate(self.checks) if c[2] == "error" and not (
            c[0] == "missing" and next(r for r in results if (r.check, r.column) == c[:2]).status == "pass")]
        reasons = ", ".join(f"CASE WHEN _c{i} THEN {text(f'{c[1]}: {c[0]}')} END" for i, c in severe) or "NULL"
        self.db.execute(f"CREATE OR REPLACE TABLE verdict AS SELECT _row, concat_ws('; ', {reasons}) AS _reasons FROM flags")
        columns = ", ".join(f"r.{name(c)}" for c in self.columns)
        out.mkdir(parents=True, exist_ok=True)
        for file, extra, where in (("accepted.csv", "", "= ''"), ("rejected.csv", ", _row + 1 AS _line, _reasons", "<> ''")):
            self.db.execute(f"""COPY (SELECT {columns}{extra} FROM raw r JOIN verdict v USING (_row) WHERE _reasons {where} ORDER BY _row)
                                TO {text(out / file)} (HEADER)""")
        rejected = self.db.execute("SELECT count(*) FROM verdict WHERE _reasons <> ''").fetchone()[0]
        return self.rows - rejected, rejected


def propose(csv: Path, room: float = 0.1) -> dict:
    """Draft a contract from a file you trust. Read it before using it: it can only learn what that file shows."""
    with Checker(csv, {}) as c:
        columns = {}
        for column in c.columns:
            q = f"nullif(trim({name(column)}), '')"
            filled, distinct = c.db.execute(f"SELECT count({q}), approx_count_distinct({q}) FROM raw").fetchone()
            spec: dict = {"type": "text"}
            for kind in ("integer", "number", "date", "timestamp"):
                fits = f"count(TRY_CAST({q} AS {TYPES[kind]}))"
                if kind == "integer":  # 1.5 can be cast to an integer, so check that nothing is lost
                    fits = f"count(*) FILTER (TRY_CAST({q} AS DOUBLE) = floor(TRY_CAST({q} AS DOUBLE)) AND TRY_CAST({q} AS BIGINT) IS NOT NULL)"
                if filled and c.db.execute(f"SELECT {fits} FROM raw").fetchone()[0] == filled:
                    spec["type"] = kind
                    break
            missing = 1 - filled / c.rows if c.rows else 0
            spec["max_missing"] = round(min(1, missing * 1.5), 4)
            if spec["type"] in ("integer", "number"):
                low, high = c.db.execute(f"SELECT min({q}::DOUBLE), max({q}::DOUBLE) FROM raw").fetchone()
                gap = room * (high - low)
                spec |= {"min": 0 if low >= 0 and low - gap < 0 else round(low - gap, 4), "max": round(high + gap, 4)}
            elif spec["type"] == "text" and filled and distinct <= 20:
                spec["allowed"] = [r[0] for r in c.db.execute(f"SELECT DISTINCT {q} FROM raw WHERE {q} IS NOT NULL ORDER BY 1").fetchall()]
            columns[column] = spec
        return {"columns": columns}


def show(results: list[Result], every: bool) -> str:
    lines = [f"{'status':7} {'rows':>9} {'allowed':>8}  check"]
    for r in sorted(results, key=lambda r: ("FAIL", "warn", "pass").index(r.status)):
        if every or r.status != "pass":
            where = f", first at line {r.first_line}" if r.first_line and r.status != "pass" else ""
            lines.append(f"{r.status:7} {r.bad:>9,} {r.allowed:>8,}  {r.column}: {r.check}{where}{f' ({r.example})' if r.example else ''}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="check a file")
    r.add_argument("csv", type=Path)
    r.add_argument("--contract", type=Path, required=True)
    r.add_argument("--split", type=Path, metavar="FOLDER", help="write accepted.csv and rejected.csv here")
    r.add_argument("--json", type=Path, help="save the results for other programs")
    r.add_argument("--memory", default="1GB", help="memory limit, such as 500MB")
    r.add_argument("--all", action="store_true", help="show checks that passed too")
    d = sub.add_parser("propose", help="draft a contract from a trusted file")
    d.add_argument("csv", type=Path)
    a = p.parse_args(argv)
    try:
        if a.cmd == "propose":
            print(json.dumps(propose(a.csv), indent=2))
            return 0
        contract = json.loads(a.contract.read_text(encoding="utf-8"))
        with Checker(a.csv, contract, a.contract.parent, a.memory) as c:
            results = c.run()
            broken = any(x.status == "FAIL" for x in results)
            print(show(results, a.all))
            print(f"\n{c.rows:,} rows, {len(results)} checks: {'NOT SAFE TO LOAD' if broken else 'safe to load'}")
            if a.split and c.rows:
                good, bad = c.split(results, a.split)
                print(f"{good:,} rows accepted, {bad:,} set aside in {a.split}")
            if a.json:
                a.json.write_text(json.dumps([asdict(x) | {"status": x.status} for x in results], indent=2), encoding="utf-8")
        return int(broken)
    except (ContractError, OSError, json.JSONDecodeError, KeyError, duckdb.Error) as error:
        print(f"The check could not run: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
