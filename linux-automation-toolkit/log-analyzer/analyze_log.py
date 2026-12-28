#!/usr/bin/env python3
"""Find what went wrong in a web-server log: error alerts, slowdowns and sign-in attacks.

    python analyze_log.py sample/access.log
    zcat access.log.*.gz | python analyze_log.py - --target 0.995

Reads the usual Nginx/Apache "combined" format, one line at a time. If each line ends with the response time in seconds,
slowdowns are found too. The log itself is never changed.
"""
from __future__ import annotations

import argparse
import gzip
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Iterable

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import alerts

HERE = Path(__file__).parent
BG, INK, MUTED, BLUE, ORANGE = "#191919", "#efefef", "#a6a6a6", "#338ced", "#e76624"
plt.rcParams.update({"figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": "#474747",
                     "axes.spines.top": False, "axes.spines.right": False, "font.size": 10})
LINE = re.compile(r'(\S+) \S+ \S+ \[([^\]]+)\] "(\S+) (\S+)[^"]*" (\d{3}) \S+(?: "(?:[^"\\]|\\.)*" "(?:[^"\\]|\\.)*")?(?: (\d+\.\d+))?\s*$')
ID = re.compile(r"/(?:\d+|[0-9a-f]{8}-[0-9a-f-]{27}|[0-9a-f]{16,})(?=/|$)", re.I)
STEP = math.log(1.05)  # response times go into buckets 5% wide, so any percentile is within about 2.5%
SLOT = 10              # minutes per slot when looking for sign-in attacks


def page_name(path: str) -> str:
    """/orders/1234?x=1 and /orders/99 are the same page."""
    return ID.sub("/:id", path.split("?", 1)[0])


class Log:
    """Running totals. Memory grows with pages, hours and addresses, not with the number of lines."""

    def __init__(self, max_pages: int = 2000):
        self.lines = self.bad = 0
        self.max_pages, self.pages = max_pages, set()
        self.requests, self.errors = Counter(), Counter()                # by minute
        self.error_pages = defaultdict(Counter)                          # by minute, then page
        self.times = defaultdict(Counter)                                # by (page, hour), then bucket
        self.refused = defaultdict(Counter)                              # by slot, then address
        self._when, self._minute = "", 0

    def minute(self, stamp: str) -> int:
        """Minutes since 1970. Lines in the same minute share a prefix, so most need no date parsing."""
        key = stamp[:17] + stamp[20:]
        if key != self._when:
            self._minute = int(datetime.strptime(stamp, "%d/%b/%Y:%H:%M:%S %z").timestamp() // 60)
            self._when = key
        return self._minute

    def add(self, line: str) -> None:
        m = LINE.match(line)
        try:
            ip, stamp, _, path, status, secs = m.groups()
            minute = self.minute(stamp)
        except (AttributeError, ValueError):
            self.bad += bool(line.strip())
            return
        self.lines += 1
        page = page_name(path)
        if page not in self.pages:
            if len(self.pages) >= self.max_pages:  # scanners request endless made-up addresses
                page = "(other pages)"
            self.pages.add(page)
        self.requests[minute] += 1
        if status[0] == "5":
            self.errors[minute] += 1
            self.error_pages[minute][page] += 1
        elif status in ("401", "403"):
            self.refused[minute // SLOT][ip] += 1
        if secs:
            self.times[page, minute // 60][round(math.log(max(float(secs), 1e-4)) / STEP)] += 1

    def by_minute(self) -> tuple[int, np.ndarray, np.ndarray]:
        first, last = min(self.requests), max(self.requests)
        span = range(first, last + 1)
        return first, np.array([self.requests[m] for m in span]), np.array([self.errors[m] for m in span])


def read(lines: Iterable[str], **options) -> Log:
    log = Log(**options)
    for line in lines:
        log.add(line)
    return log


def percentile(buckets: Counter, share: float) -> float:
    """Response time in seconds that this share of requests beats."""
    need, seen = share * sum(buckets.values()), 0
    for b in sorted(buckets):
        seen += buckets[b]
        if seen >= need:
            return math.exp(b * STEP)
    raise ValueError("no response times")


def error_alerts(log: Log, target: float) -> list[dict]:
    """Error-budget alerts, with the page behind most of the errors."""
    first, requests, errors = log.by_minute()
    out = []
    for kind, windows in (("page", alerts.PAGE), ("ticket", alerts.TICKET)):
        for start, end in alerts.episodes(alerts.burning(requests, errors, target, windows)):
            back = max(0, start - windows[0][0] + 1)
            pages = sum((log.error_pages[first + m] for m in range(back, end + 1) if first + m in log.error_pages), Counter())
            out.append({"kind": kind, "start": first + start, "end": first + end, "errors": sum(pages.values()), "pages": pages.most_common(2)})
    paged = [(a["start"], a["end"]) for a in out if a["kind"] == "page"]
    return [a for a in out if a["kind"] == "page" or not any(s <= a["end"] and a["start"] <= e + 360 for s, e in paged)]


def slowdowns(log: Log, times: float = 2, least: int = 20) -> list[dict]:
    """Hours in which a page's slowest 5% took at least `times` as long as that page usually does."""
    hours = defaultdict(dict)
    for (page, hour), buckets in log.times.items():
        if sum(buckets.values()) >= least:
            hours[page][hour] = percentile(buckets, 0.95)
    out = []
    for page, p95 in hours.items():
        usual = median(p95.values())
        out += [{"page": page, "hour": h, "p95": v, "usual": usual} for h, v in p95.items() if len(p95) >= 5 and v >= times * usual]
    return sorted(out, key=lambda r: (r["hour"], r["page"]))


def attacks(log: Log, least: int = 50, factor: float = 10) -> list[dict]:
    """Bursts of refused requests, whether they come from one address or from hundreds."""
    if not log.requests:
        return []
    slots = range(min(log.requests) // SLOT, max(log.requests) // SLOT + 1)
    counts = np.array([sum(log.refused[s].values()) if s in log.refused else 0 for s in slots])
    hot = counts >= max(least, factor * float(np.median(counts)))
    out = []
    for start, end in alerts.episodes(hot, gap=1):
        who = sum((log.refused[slots[0] + i] for i in range(start, end + 1)), Counter())
        top = who.most_common(1)[0]
        out.append({"start": (slots[0] + start) * SLOT, "end": (slots[0] + end + 1) * SLOT, "refused": sum(who.values()),
                    "addresses": len(who), "top": top, "kind": "one address" if top[1] > sum(who.values()) / 2 else "many addresses"})
    return out


def clock(minute: int) -> str:
    return f"{datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=int(minute)):%Y-%m-%d %H:%M}"


def report(log: Log, target: float) -> str:
    if not log.lines:
        return f"# Log report\n\nNo readable lines ({log.bad:,} could not be read). Is this the combined format?\n"
    failed, total = sum(log.errors.values()), log.lines
    used = failed / total / (1 - target)
    out = ["# Log report", "", f"{total:,} requests, {clock(min(log.requests))} to {clock(max(log.requests))} UTC. {log.bad:,} lines could not be read.", "",
           f"**{1 - failed / total:.3%} answered without a server error; the target is {target:.3%}.** "
           f"This log used {used:.1f}x the errors that the target allows for its traffic.", "", "## Error alerts", ""]
    found = error_alerts(log, target)
    out += [f"- **{a['kind'].capitalize()}** at {clock(a['start'])}, until {clock(a['end'])}: {a['errors']:,} errors, "
            + ", ".join(f"`{p}` {n / a['errors']:.0%}" for p, n in a["pages"]) for a in found] or ["None."]
    out += ["", "## Pages slower than their own usual", ""]
    if log.times:
        out += [f"- `{s['page']}` at {clock(s['hour'] * 60)}: slowest 5% took over {s['p95']:.2f}s, usually {s['usual']:.2f}s" for s in slowdowns(log)] or ["None."]
    else:
        out += ["No response times in this log. Add `$request_time` to the end of the Nginx `log_format`."]
    out += ["", "## Bursts of refused requests", ""]
    out += [f"- {clock(a['start'])} to {clock(a['end'])}: {a['refused']:,} refused, from {a['addresses']:,} addresses ({a['kind']}"
            + (f", {a['top'][0]})" if a["kind"] == "one address" else f", none with more than {a['top'][1]})") for a in attacks(log)] or ["None."]
    return "\n".join(out) + "\n"


def chart(log: Log, target: float, path: Path) -> None:
    first, requests, errors = log.by_minute()
    e, r = alerts.window_sum(errors, 60), alerts.window_sum(requests, 60)
    burn = np.divide(e, r * (1 - target), out=np.zeros(len(e)), where=r > 0)
    hours = (np.arange(len(e)) + first % 1440) / 60
    fig, (top, low) = plt.subplots(2, 1, figsize=(11, 6), sharex=True, gridspec_kw={"height_ratios": [1, 1.3]})
    top.fill_between(hours, alerts.window_sum(requests, 10) / 10, color=BLUE, lw=0)
    top.set_ylim(bottom=0)
    top.set_title("Requests per minute", loc="left", weight="bold")
    low.plot(hours, burn, color=BLUE, lw=2)
    limit = alerts.PAGE[0][2]
    low.axhline(limit, color=INK, lw=1, ls="--")
    low.text(hours[0] + 0.1, limit * 1.05, f"{limit}x: wake someone up", va="bottom")
    for start, end in alerts.episodes(alerts.burning(requests, errors, target)):
        low.axvspan(hours[start], hours[end], color=ORANGE, alpha=0.35, lw=0)
        low.text(hours[end] + 0.15, max(burn.max(), limit) * 0.93, "alert on", va="center")
    low.set(ylim=(0, max(burn.max(), limit) * 1.15), xlim=(hours[0], hours[-1]))
    ticks = [h for h in range(0, math.ceil(hours[-1]) + 1, max(3, round(len(e) / 60 / 8))) if h >= hours[0] - 0.01]
    low.set_xticks(ticks, [f"{h % 24:02d}:00" for h in ticks])
    low.set_title("Speed at which the error budget is used, last hour (1 = exactly on target)", loc="left", weight="bold")
    fig.tight_layout(h_pad=2)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("log", help="log file, .gz file, or - for standard input")
    p.add_argument("--target", type=float, default=0.999, help="share of requests that must not fail (default 0.999)")
    p.add_argument("--out", type=Path, default=HERE / "output")
    a = p.parse_args()
    if not 0 < a.target < 1:
        p.error("--target must be between 0 and 1, such as 0.999")
    if a.log == "-":
        log = read(sys.stdin)
    else:
        with (gzip.open if a.log.endswith(".gz") else open)(a.log, "rt", encoding="utf-8", errors="replace") as f:
            log = read(f)
    words = report(log, a.target)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "report.md").write_text(words, encoding="utf-8")
    if log.lines:
        chart(log, a.target, a.out / "traffic.png")
    print(words)
    return 0


if __name__ == "__main__":
    sys.exit(main())
