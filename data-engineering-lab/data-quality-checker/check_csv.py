#!/usr/bin/env python3
"""Check a CSV for common problems before you use it.

    python check_csv.py sample/orders.csv --rules sample/rules.json

Writes output/report.html and output/issues.png. Exits with code 1 if it finds a problem,
so it can stop an automated job. The CSV itself is never changed.
"""
from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

HERE = Path(__file__).parent
BG, INK, MUTED, BLUE, ORANGE = "#191919", "#efefef", "#a6a6a6", "#338ced", "#e76624"
plt.rcParams.update({"figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": "#474747",
                     "axes.spines.top": False, "axes.spines.right": False, "font.size": 10})


def find_issues(df: pd.DataFrame, rules: dict | None = None) -> pd.DataFrame:
    """Return one row per problem: column, check, how many rows, and an example."""
    rows: list[tuple] = []

    def add(column: str, check: str, bad: pd.Series) -> None:
        if bad.any():
            example = "" if column == "(whole row)" else repr(df.loc[bad, column].iloc[0])
            rows.append((column, check, int(bad.sum()), example, int(bad.idxmax()) + 2))  # +2: header, and lines start at 1

    df = df.reset_index(drop=True)
    add("(whole row)", "repeated row", df.duplicated())
    for col in df:
        text = df[col]
        blank = text.isna() | text.str.strip().eq("")
        add(col, "missing", blank)
        add(col, "extra spaces", text.str.strip().ne(text) & ~blank)
        filled = ~blank
        if filled.sum() and text[filled].nunique() == 1 and filled.sum() > 1:
            rows.append((col, "only one value", int(filled.sum()), repr(text[filled].iloc[0]), 2))
        number = pd.to_numeric(text.str.strip(), errors="coerce")
        share = number[filled].notna().mean() if filled.any() else 0
        if share >= 0.8:  # mostly numbers, so treat it as a number column
            add(col, "not a number", filled & number.isna())
            q1, q3 = number.quantile([0.25, 0.75])
            if q3 > q1:
                add(col, "extreme value", (number < q1 - 3 * (q3 - q1)) | (number > q3 + 3 * (q3 - q1)))
        elif "date" in col.lower():
            add(col, "not a date", filled & pd.to_datetime(text, errors="coerce", format="%Y-%m-%d").isna())
        rule = (rules or {}).get(col, {})
        if rule.get("unique"):
            add(col, "should be unique", filled & text.duplicated())
        if "allowed" in rule:
            add(col, "value not allowed", filled & ~text.str.strip().isin(rule["allowed"]))
        if "min" in rule:
            add(col, f"below {rule['min']}", number < rule["min"])
        if "max" in rule:
            add(col, f"above {rule['max']}", number > rule["max"])
    for col in rules or {}:
        if col not in df:
            rows.append((col, "column is missing", len(df), "", 1))
    out = pd.DataFrame(rows, columns=["column", "check", "rows", "example", "first_line"])
    return out.sort_values("rows", ascending=False, ignore_index=True)


def chart(issues: pd.DataFrame, path: Path) -> None:
    top = issues[issues.check != "only one value"].head(12)[::-1]  # that one is a note, not a fault
    fig, ax = plt.subplots(figsize=(9, 1.6 + 0.42 * len(top)))
    ax.barh(top.column + ": " + top.check, top.rows, color=BLUE, height=0.62)
    for i, v in enumerate(top.rows):
        ax.text(v, i, f" {v:,}", va="center")
    ax.tick_params(axis="y", labelcolor=INK, length=0)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.set_title("Rows affected by each problem", loc="left", weight="bold", fontsize=13)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def report(issues: pd.DataFrame, df: pd.DataFrame, name: str) -> str:
    cells = "".join("<tr>" + "".join(f"<td>{html.escape(str(v))}</td>" for v in r) + "</tr>" for r in issues.values)
    table = f"<table><tr><th>Column<th>Problem<th>Rows<th>Example<th>First line</tr>{cells}</table>" if len(issues) else ""
    picture = '<img src="issues.png" alt="Rows affected by each problem">' if (issues.check != "only one value").any() else ""
    return f"""<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Data check: {html.escape(name)}</title><style>body{{font:16px/1.5 system-ui;background:{BG};color:{INK};max-width:900px;margin:40px auto;padding:0 20px}}
table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:8px;border-bottom:1px solid #383838}}img{{max-width:100%}}</style>
<h1>{html.escape(name)}</h1><p>{len(df):,} rows, {df.shape[1]} columns, {len(issues)} problems found.</p>{picture}{table}</html>"""


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("csv", type=Path)
    p.add_argument("--rules", type=Path, help="JSON file with your own rules")
    p.add_argument("--out", type=Path, default=HERE / "output")
    a = p.parse_args()
    df = pd.read_csv(a.csv, dtype=str, keep_default_na=False, na_values=["", "NA", "NULL", "null", "NaN"])
    issues = find_issues(df, json.loads(a.rules.read_text()) if a.rules else None)
    a.out.mkdir(parents=True, exist_ok=True)
    if (issues.check != "only one value").any():
        chart(issues, a.out / "issues.png")
    (a.out / "report.html").write_text(report(issues, df, a.csv.name), encoding="utf-8")
    print(issues.to_string(index=False) if len(issues) else "No problems found.")
    return int(len(issues) > 0)


if __name__ == "__main__":
    sys.exit(main())
