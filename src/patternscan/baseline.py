"""The random baseline: would random entry days have done just as well?

Plain English
-------------
Stocks mostly go up over time, so "the pattern made money" proves nothing on its own.
The fair question is: did it do better than picking days at random?

For every real signal we pick a random day from the SAME ticker in the SAME calendar
year, trade it in the SAME direction with the SAME exits (and, for the trade rule, the
same stop distance in %). That gives one "fake pattern" with the same number of trades.
We do this 1,000 times.

How the random days are picked matters. Patterns often fire on several days in a row,
and those trades overlap, so they win or lose together. Independent random days don't
clump like that, which makes random results look too steady and real patterns look
better than they are (we measured this on fake random-walk data: with independent random days,
clumped fake signals came out "significant at 5%" 15% of the time instead of 5%; with
the method below it was 6%). So instead, all of a ticker-year's signals are
slid along the calendar by the same random number of days (wrapping around inside that
year). The clumps stay clumps; only the link to the candles is broken. If the real pattern beats 990 of the 1,000 fakes, it sits at the
99th percentile and its p-value is about 0.01: there's roughly a 1% chance random luck
would do that well.

p-value = (1 + number of random runs at least as good) / (1 + number of runs).
The "+1" stops us ever claiming p = 0 from a finite number of draws.

A second, stricter baseline ("context-only") draws random days only from days that
already satisfy the pattern's context rule (e.g. "in an uptrend"). If a pattern beats
plain random but not context-only, the edge is the trend filter, not the candle shape.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .measure import Panel, trade_rule


def _shift_draws(bucket_of_row: np.ndarray, eligible: np.ndarray, sig_rows: np.ndarray,
                 sig_buckets: np.ndarray, n_draws: int, rng: np.random.Generator) -> np.ndarray:
    """Random entry rows for every draw, as a circular time-shift within each bucket.

    All of a bucket's signals (e.g. NVDA, 2015, bullish) move by the SAME random number of
    trading days, wrapping around inside that bucket's eligible days. This keeps the count,
    ticker, year, direction AND the spacing between signals (patterns often fire on
    several days in a row), but breaks any link to what the candles looked like.
    """
    rows = np.flatnonzero(eligible)
    b = bucket_of_row[rows]
    order = np.lexsort((rows, b))
    rows, b = rows[order], b[order]
    uniq, start, count = np.unique(b, return_index=True, return_counts=True)
    where = {int(u): (int(s0), int(c)) for u, s0, c in zip(uniq, start, count)}
    out = np.empty((n_draws, len(sig_rows)), dtype=np.int64)
    for bk in np.unique(sig_buckets):
        if int(bk) not in where:
            raise ValueError("signal bucket has no eligible days")
        s0, m = where[int(bk)]
        pool = rows[s0:s0 + m]
        idx = np.flatnonzero(sig_buckets == bk)
        pos = np.searchsorted(pool, sig_rows[idx])
        if (pos >= m).any() or (pool[np.minimum(pos, m - 1)] != sig_rows[idx]).any():
            raise ValueError("signal row is not an eligible day")
        shift = rng.integers(0, m, n_draws)
        out[:, idx] = pool[(pos[None, :] + shift[:, None]) % m]
    return out


def random_distribution(sig: pd.DataFrame, panel: Panel, eligible: np.ndarray,
                        n_draws: int, seed: int, target_mult: float = 2.0,
                        context_mask: dict[int, np.ndarray] | None = None,
                        chunk: int = 50) -> dict:
    """Random-entry distribution of mean after-cost returns, matched to `sig`.

    Returns {"fwd_<h>": array(n_draws), "trade": array(n_draws),
             "per_ticker": {ticker: {"fwd_<h>": array}}}.
    With context_mask, random days are drawn only from rows meeting the context rule
    (signals always meet their own context rule, so they are always in that pool).
    """
    rng = np.random.default_rng(seed)
    r = panel.rows
    tick_codes, tick_names = pd.factorize(r["ticker"])
    ty = tick_codes.astype(np.int64) * 10000 + r["year"].to_numpy()
    cost2 = 2 * r["cost"].to_numpy()
    sig_rows = sig["panel_row"].to_numpy(int)
    dirs = sig["direction"].to_numpy(int)
    stop_pct = sig["stop_pct"].to_numpy(float)
    trade_ok = stop_pct > 0
    out = {f"fwd_{h}": np.empty(n_draws) for h in panel.horizons}
    out["trade"] = np.empty(n_draws)
    sig_t = tick_codes[sig_rows]
    present = np.unique(sig_t)
    per_t = {int(t): {f"fwd_{h}": np.empty(n_draws) for h in panel.horizons} for t in present}

    # bucket = ticker x year x direction; draw by circular shift inside each bucket
    draws = np.empty((n_draws, len(sig)), dtype=np.int64)
    for dval in (1, -1):
        idx = np.flatnonzero(dirs == dval)
        if len(idx) == 0:
            continue
        elig = eligible if context_mask is None else (eligible & context_mask[dval])
        draws[:, idx] = _shift_draws(ty, elig, sig_rows[idx], ty[sig_rows[idx]], n_draws, rng)

    dflt = dirs.astype(float)
    for a in range(0, n_draws, chunk):
        b = min(a + chunk, n_draws)
        dr = draws[a:b]                                     # (k, n)
        c2 = cost2[dr]
        for h in panel.horizons:
            fr = dflt[None, :] * r[f"fwd_{h}"].to_numpy()[dr] - c2
            out[f"fwd_{h}"][a:b] = fr.mean(axis=1)
            for t in present:
                m = sig_t == t
                per_t[int(t)][f"fwd_{h}"][a:b] = fr[:, m].mean(axis=1)
        if trade_ok.any():
            k = b - a
            flat = dr[:, trade_ok].ravel()
            tr = trade_rule(panel.paths[flat], np.tile(dirs[trade_ok], k),
                            np.tile(stop_pct[trade_ok], k), target_mult)
            tr = tr.reshape(k, -1) - c2[:, trade_ok]
            out["trade"][a:b] = tr.mean(axis=1)
        else:
            out["trade"][a:b] = np.nan
    out["per_ticker"] = {str(tick_names[t]): v for t, v in per_t.items()}
    return out


def percentile_p(actual: float, dist: np.ndarray) -> tuple[float, float]:
    """(percentile of `actual` within the random distribution, one-sided p-value)."""
    dist = dist[np.isfinite(dist)]
    if not np.isfinite(actual) or len(dist) == 0:
        return float("nan"), float("nan")
    pct = 100.0 * (dist < actual).mean()
    p = (1 + (dist >= actual).sum()) / (1 + len(dist))
    return float(pct), float(p)
