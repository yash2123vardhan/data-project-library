"""Decide when errors deserve a page, using an error budget instead of a fixed threshold.

A target of 99.9% leaves a budget of 0.1% failed requests. "Burn rate" is how many times faster than that the budget is
going. An alert needs a high burn rate over a long window (it matters) AND a short one (it is still happening).
Windows and rates: Google, The Site Reliability Workbook, chapter 5, table 5-8. https://sre.google/workbook/alerting-on-slos/
"""
from __future__ import annotations

import numpy as np

PAGE = ((60, 5, 14.4), (360, 30, 6.0))   # long window, short window (minutes), burn rate
TICKET = ((4320, 360, 1.0),)


def window_sum(values: np.ndarray, minutes: int) -> np.ndarray:
    """Sum of the last `minutes` values at each minute. Works on the last axis."""
    total = np.cumsum(values, axis=-1)
    out = total.copy()
    out[..., minutes:] -= total[..., :-minutes]
    return out


def burning(requests: np.ndarray, errors: np.ndarray, target: float = 0.999, windows=PAGE, least_errors: int = 10) -> np.ndarray:
    """True for each minute in which the alert is on.

    `least_errors` in the long window stops a single failure on a quiet night from waking someone up.
    """
    if not 0 < target < 1:
        raise ValueError("target must be between 0 and 1, such as 0.999")
    budget, on = 1 - target, np.zeros(errors.shape, bool)
    for long, short, rate in windows:
        many = window_sum(errors, long)
        hot = many > rate * budget * window_sum(requests, long)
        hot &= window_sum(errors, short) > rate * budget * window_sum(requests, short)
        on |= hot & (many >= least_errors)
    return on


def episodes(on: np.ndarray, gap: int = 30) -> list[tuple[int, int]]:
    """Start and end minute of each alert. Alerts less than `gap` minutes apart count as one."""
    minutes = np.flatnonzero(on)
    if not len(minutes):
        return []
    breaks = np.flatnonzero(np.diff(minutes) > gap)
    starts, ends = np.r_[minutes[0], minutes[breaks + 1]], np.r_[minutes[breaks], minutes[-1]]
    return [(int(a), int(b)) for a, b in zip(starts, ends)]
