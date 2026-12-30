"""How sure is sure enough? Picks the lowest confidence threshold that still keeps wrong payments under a limit.

Fixed sequence testing: start at the strictest threshold and loosen it step by step. At each step, compute the exact
(Clopper-Pearson) 95% upper bound for the share of wrong payments among the calibration invoices that would be paid.
Stop at the first step whose bound is above the limit. Because the order is fixed before looking at the answers, testing
many thresholds does not weaken the 95%, and every step passed on the way is allowed. Of those, take the strictest one
that pays as many invoices as the loosest.

The promise holds for invoices like the calibration ones. It says nothing about a kind of invoice never seen before.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.stats import beta

GRID = tuple(np.round(np.concatenate([[0.995], np.arange(0.99, 0.495, -0.01)]), 3))


@dataclass
class Choice:
    threshold: float  # above 1 means: pay nothing automatically
    paid: int
    wrong: int
    bound: float
    steps: list[tuple[float, int, int, float]]


def upper_bound(wrong: int, n: int, level: float = 0.95) -> float:
    return 1.0 if n == 0 or wrong == n else float(beta.ppf(level, wrong + 1, n - wrong))


def starting_point(tuning_confidence: list[float], n_calibration: int, limit: float = 0.02,
                   level: float = 0.95) -> float:
    """Strictest threshold that should leave enough paid invoices to prove anything at all. Even with no wrong payment
    a 2% limit needs 149 of them. Uses only the tuning invoices, so the calibration set is still untouched."""
    needed = 1.15 * np.log(1 - level) / np.log(1 - limit)
    conf = np.asarray(tuning_confidence, float)
    for t in GRID:
        if (conf >= t).sum() * n_calibration / max(1, conf.size) >= needed:
            return float(t)
    return float(GRID[-1])


def choose(confidence: list[float], is_wrong: list[bool], start: float = GRID[0], limit: float = 0.02,
           level: float = 0.95) -> Choice:
    """confidence: 0 for invoices that a rule already holds, so they are never counted as paid."""
    conf, wrong = np.asarray(confidence, float), np.asarray(is_wrong, bool)
    best, steps = Choice(1.01, 0, 0, 1.0, []), []
    for t in GRID:
        if t > start:
            continue
        paid = conf >= t
        n, k = int(paid.sum()), int(wrong[paid].sum())
        bound = upper_bound(k, n, level)
        steps.append((float(t), n, k, bound))
        if bound > limit:
            break
        if n > best.paid:
            best = Choice(float(t), n, k, bound, [])
    best.steps = steps
    return best
