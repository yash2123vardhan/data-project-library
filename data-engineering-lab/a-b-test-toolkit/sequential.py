"""Early-stopping limits that keep false alarms at the planned level.

Uses the Lan-DeMets spending method with an O'Brien-Fleming shape: be very strict early, close to normal at the end.
Sources: O'Brien and Fleming (1979), Biometrics 35:549. Lan and DeMets (1983), Biometrika 70:659.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import brentq
from scipy.stats import norm

GRID = np.linspace(-9, 9, 2401)


def spent(share: np.ndarray, alpha: float = 0.05) -> np.ndarray:
    """False-alarm budget used up once this share of the data is in."""
    return 4 * norm.sf(norm.ppf(1 - alpha / 4) / np.sqrt(share))


def limits(shares, alpha: float = 0.05) -> np.ndarray:
    """|z| needed to stop at each look. `shares` rises to 1, for example [0.25, 0.5, 0.75, 1]."""
    shares = np.asarray(shares, dtype=float)
    if shares.ndim != 1 or not len(shares) or shares[0] <= 0 or (np.diff(shares) <= 0).any() or not np.isclose(shares[-1], 1):
        raise ValueError("shares must rise from above 0 to exactly 1")
    budget = np.diff(np.concatenate([[0], spent(shares, alpha)]))
    # Follow the running score B = z * sqrt(share) through each look, keeping only tests that have not stopped.
    out = [norm.ppf(1 - budget[0] / 2)]
    points = GRID * np.sqrt(shares[0])
    step = points[1] - points[0]
    weight = norm.pdf(GRID) / np.sqrt(shares[0]) * (np.abs(GRID) < out[0]) * step
    for k in range(1, len(shares)):
        gap = np.sqrt(shares[k] - shares[k - 1])

        def leaves(z: float) -> float:
            edge = z * np.sqrt(shares[k])
            return float(weight @ (norm.sf((edge - points) / gap) + norm.cdf((-edge - points) / gap))) - budget[k]

        out.append(brentq(leaves, 0.5, 9))
        new = GRID * np.sqrt(shares[k])
        step = new[1] - new[0]
        density = np.array([weight @ norm.pdf((x - points) / gap) / gap for x in new])
        points, weight = new, density * (np.abs(GRID) < out[-1]) * step
    return np.array(out)
