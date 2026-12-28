#!/usr/bin/env python3
"""Find what is going wrong in a web-server log.

    python analyze_log.py sample/access.log

Reads the usual Nginx/Apache "combined" format. If each line ends with the response time in seconds,
slow pages are listed too. Files ending in .gz work as well. The log itself is never changed.
"""
from __future__ import annotations

import argparse
import gzip
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median, quantiles

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).parent
BG, INK, MUTED, BLUE, ORANGE = "#191919", "#efefef", "#a6a6a6", "#338ced", "#e76624"
plt.rcParams.update({"figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": "#474747",
                     "axes.spines.top": False, "axes.spines.right": False, "font.size": 10})
LINE = re.compile(r'(?P<ip>\S+) \S+ \S+ \[(?P<time>[^\]]+)\] "(?P<method>\S+) (?P<path>\S+)[^"]*" (?P<status>\d{3}) \S+'
                  r'(?: "[^"]*" "[^"]*")?(?: (?P<secs>\d+\.\d+))?\s*$')


def read(path: Path) -> tuple[list[dict], int]:
    """Return parsed requests and the number of lines that could not be read."""
    rows, bad = [], 0
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as f:
        for line in f:
            m = LINE.match(line)
            try:
                rows.append({"ip": m["ip"], "time": datetime.strptime(m["time"], "%d/%b/%Y:%H:%M:%S %z"),
                             "path": m["path"].split("?")[0], "status": int(m["status"]),
                             "secs": float(m["secs"]) if m["secs"] else None})
            except (TypeError, ValueError):
                bad += bool(line.strip())
    return rows, bad


def hour(r: dict) -> datetime:
    return r["time"].replace(minute=0, second=0)


def server_errors(rows: list[dict]) -> list[tuple]:
    """Hours where at least 5% of requests failed and there were 10 or more failures."""
    total, failed, pages = Counter(), Counter(), defaultdict(Counter)
    for r in rows:
        total[hour(r)] += 1
        if r["status"] >= 500:
            failed[hour(r)] += 1
            pages[hour(r)][r["path"]] += 1
    return [(h, n, 100 * n / total[h], pages[h].most_common(1)[0][0]) for h, n in sorted(failed.items())
            if n >= 10 and n / total[h] >= 0.05]


def slow_pages(rows: list[dict], least: int = 20) -> list[tuple]:
    """Pages by the time that 95% of requests beat."""
    times = defaultdict(list)
    for r in rows:
        if r["secs"] is not None:
            times[r["path"]].append(r["secs"])
    out = [(p, len(t), median(t), quantiles(t, n=20)[-1]) for p, t in times.items() if len(t) >= least]
    return sorted(out, key=lambda x: -x[3])


def busy_visitors(rows: list[dict], factor: int = 20) -> list[tuple]:
    """Addresses with at least `factor` times the usual number of requests, and their share refused (401 or 403)."""
    count, refused = Counter(r["ip"] for r in rows), Counter(r["ip"] for r in rows if r["status"] in (401, 403))
    if not count:
        return []
    usual = median(count.values())
    return [(ip, n, 100 * refused[ip] / n) for ip, n in count.most_common() if n >= max(100, factor * usual)]


def chart(rows: list[dict], path: Path) -> None:
    good, bad = Counter(), Counter()
    for r in rows:
        (bad if r["status"] >= 500 else good)[hour(r)] += 1
    hours = sorted(good | bad)
    fig, ax = plt.subplots(figsize=(11, 5))
    names = [f"{h:%H}:00" for h in hours]
    ax.bar(names, [good[h] for h in hours], color=BLUE, label="Answered", width=0.75)
    ax.bar(names, [bad[h] for h in hours], bottom=[good[h] for h in hours], color=ORANGE, label="Server error (5xx)",
           width=0.75, edgecolor=BG, linewidth=1)
    ax.set_xticks(range(0, len(hours), 3))
    ax.tick_params(length=0)
    ax.set_ylabel("Requests per hour")
    ax.legend(frameon=False, loc="upper right")
    peak = max(hours, key=lambda h: bad[h])
    title = f"Errors peaked at {peak:%H}:00, with {bad[peak]:,} failed requests" if bad[peak] else "No server errors"
    ax.set_title(title, loc="left", weight="bold", fontsize=13)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def report(rows: list[dict], bad: int) -> str:
    out = [f"# Log report\n\n{len(rows):,} requests from {len({r['ip'] for r in rows}):,} addresses. {bad} lines could not be read.\n"]
    errors, slow, busy = server_errors(rows), slow_pages(rows), busy_visitors(rows)
    out.append("## Hours with many server errors\n")
    out += [f"- {h:%Y-%m-%d %H}:00: {n:,} errors, {p:.0f}% of requests, mostly `{page}`" for h, n, p, page in errors] or ["None."]
    out.append("\n## Slowest pages\n")
    out += ["| Page | Requests | Typical | 95% are faster than |\n|---|---:|---:|---:|"] if slow else ["No response times in this log."]
    out += [f"| `{p}` | {n:,} | {m:.2f}s | {q:.2f}s |" for p, n, m, q in slow[:5]]
    out.append("\n## Unusually busy addresses\n")
    out += [f"- {ip}: {n:,} requests, {f:.0f}% refused" + (". Looks like password guessing" if f > 50 else "") for ip, n, f in busy] or ["None."]
    return "\n".join(out) + "\n"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("log", type=Path)
    p.add_argument("--out", type=Path, default=HERE / "output")
    a = p.parse_args()
    rows, bad = read(a.log)
    if not rows:
        raise SystemExit("No readable lines. Is this an Nginx or Apache access log?")
    a.out.mkdir(parents=True, exist_ok=True)
    text = report(rows, bad)
    (a.out / "report.md").write_text(text)
    chart(rows, a.out / "traffic.png")
    print(text)


if __name__ == "__main__":
    main()
