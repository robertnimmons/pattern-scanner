"""Statistics: multiple-testing correction and the PASS rule.

Plain English
-------------
We run 45 tests (15 patterns x 3 horizons). Even if no pattern works at all, about 1 in
10 tests will look "significant at 10%" by pure luck, so we'd expect ~4.5 fake winners.

Benjamini-Hochberg (BH) fixes this. Sort the 45 p-values from smallest to largest; the
k-th smallest must be below (k / 45) x 10% to count. The promise: among the tests we
call winners, on average no more than 10% are flukes. We report "adjusted p-values":
a test survives if its adjusted p <= 0.10.
"""
from __future__ import annotations

import numpy as np


def benjamini_hochberg(p: np.ndarray) -> np.ndarray:
    """BH-adjusted p-values (a.k.a. q-values). NaNs stay NaN and are not counted."""
    p = np.asarray(p, float)
    out = np.full_like(p, np.nan)
    ok = np.isfinite(p)
    m = ok.sum()
    if m == 0:
        return out
    pv = p[ok]
    order = np.argsort(pv)
    ranked = pv[order] * m / np.arange(1, m + 1)
    ranked = np.minimum.accumulate(ranked[::-1])[::-1]
    adj = np.empty(m)
    adj[order] = np.minimum(ranked, 1.0)
    out[ok] = adj
    return out


def expected_false_winners(n_tests: int, alpha: float) -> float:
    """How many tests would look 'significant' at raw p <= alpha if nothing worked."""
    return n_tests * alpha


def passes(n: int, mean_after_cost: float, adj_p: float, min_signals: int, q: float) -> bool:
    return bool(n >= min_signals and np.isfinite(mean_after_cost) and mean_after_cost > 0
                and np.isfinite(adj_p) and adj_p <= q)
