"""Compare two groups of users on metrics that a simple two-rate test gets wrong."""
from __future__ import annotations

import numpy as np
from scipy.stats import chi2, norm


def _result(difference, se, alpha: float = 0.05) -> dict:
    margin = norm.ppf(1 - alpha / 2) * se
    return {"difference": difference, "se": se, "low": difference - margin, "high": difference + margin,
            "p_value": 2 * norm.sf(np.abs(difference) / se)}


def mean_test(a, b) -> dict:
    """Difference in the average per user, B minus A (Welch, large samples). Works on the last axis."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    se = np.sqrt(a.var(axis=-1, ddof=1) / a.shape[-1] + b.var(axis=-1, ddof=1) / b.shape[-1])
    return _result(b.mean(axis=-1) - a.mean(axis=-1), se)


def cuped(a, b, before_a, before_b) -> dict:
    """The same test after removing what each user's behaviour BEFORE the test already explains.

    `before` must be measured before the test starts. Anything the change could have moved will hide a real effect.
    Source: Deng, Xu, Kohavi and Walker (2013), WSDM.
    """
    a, b, xa, xb = (np.asarray(v, float) for v in (a, b, before_a, before_b))

    def centred(v):
        return v - v.mean(axis=-1, keepdims=True)

    shared = (centred(a) * centred(xa)).sum(-1) + (centred(b) * centred(xb)).sum(-1)
    slope = (shared / ((centred(xa) ** 2).sum(-1) + (centred(xb) ** 2).sum(-1)))[..., None]
    return mean_test(a - slope * xa, b - slope * xb)


def ratio_test(top_a, bottom_a, top_b, bottom_b) -> dict:
    """Difference in a ratio such as orders per visit, when users make several visits each (delta method).

    Pass one total per user. Treating each visit as independent makes results look far more certain than they are.
    Source: Deng, Knoblich and Lu (2018), KDD.
    """
    def one(top, bottom):
        top, bottom = np.asarray(top, float), np.asarray(bottom, float)
        ratio = top.sum(-1) / bottom.sum(-1)
        spread = (top - ratio[..., None] * bottom).var(axis=-1, ddof=1)
        return ratio, spread / top.shape[-1] / bottom.mean(-1) ** 2

    (ra, va), (rb, vb) = one(top_a, bottom_a), one(top_b, bottom_b)
    return _result(rb - ra, np.sqrt(va + vb))


def holm(p_values) -> np.ndarray:
    """Adjusted p-values for several metrics at once. Compare them with 0.05 as usual."""
    p = np.asarray(p_values, float)
    order = np.argsort(p)
    raised = np.maximum.accumulate(p[order] * np.arange(len(p), 0, -1))
    out = np.empty_like(p)
    out[order] = np.minimum(raised, 1)
    return out


def split_p_value(counts, planned=None) -> float:
    """Chance of a split at least this uneven if the assignment works as planned."""
    counts = np.asarray(counts, float)
    planned = np.ones(len(counts)) if planned is None else np.asarray(planned, float)
    expected = counts.sum() * planned / planned.sum()
    return float(chi2.sf(((counts - expected) ** 2 / expected).sum(), len(counts) - 1))


def decide(low: float, high: float, worthwhile: float) -> str:
    """Turn a range into a decision. `worthwhile` is the smallest gain that would repay the cost of the change."""
    if worthwhile <= 0:
        raise ValueError("the smallest worthwhile gain must be above 0")
    if low >= worthwhile:
        return "SHIP: even the low end of the range is worth having"
    if high < 0:
        return "STOP: the change does harm"
    if high < worthwhile:
        return "DROP: any gain is too small to matter"
    if low > 0:
        return "LIKELY GAIN, SIZE UNCERTAIN: B is better, but maybe by less than you need"
    return "NOT ENOUGH DATA: the range covers both no effect and a worthwhile one"
