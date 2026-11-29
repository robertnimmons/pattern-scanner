"""No-lookahead tests: a detector's answer for day t must not depend on any day after t.

Two independent checks, for every pattern (with its context rule and stop):
1. Truncation: running on data that ENDS at day t gives the same answer for t as
   running on the full history.
2. Poisoning: scrambling every bar after day t changes nothing up to day t.
A third test proves the checks would catch a detector that cheats.
"""
import numpy as np
import pandas as pd
import pytest

from patternscan import patterns as P
from patternscan.data import synthetic
from patternscan.measure import build_panel

DF = synthetic(1500, seed=11)


def _check_truncation(detect_fn, df, cuts):
    full = detect_fn(df)
    for t in cuts:
        part = detect_fn(df.iloc[: t + 1])
        a, b = full.iloc[t], part.iloc[-1]
        if not (a["direction"] == b["direction"] and
                (np.isnan(a["stop_raw"]) and np.isnan(b["stop_raw"]) or np.isclose(a["stop_raw"], b["stop_raw"]))):
            return False
    return True


def _check_poison(detect_fn, df, cuts, seed=0):
    full = detect_fn(df)
    rng = np.random.default_rng(seed)
    for t in cuts:
        bad = df.copy()
        n = len(bad) - t - 1
        noise = rng.lognormal(0, 1, (n, 1))
        bad.iloc[t + 1:, :4] = bad.iloc[t + 1:, :4].to_numpy() * noise
        bad.iloc[t + 1:, 4] = rng.lognormal(20, 2, n)
        got = detect_fn(bad).iloc[: t + 1]
        exp = full.iloc[: t + 1]
        if not (got["direction"].equals(exp["direction"]) and
                np.allclose(got["stop_raw"], exp["stop_raw"], equal_nan=True)):
            return False
    return True


def _cuts(det):
    hits = np.flatnonzero(det["direction"].to_numpy() != 0)
    rng = np.random.default_rng(0)
    pick = list(rng.choice(hits, min(15, len(hits)), replace=False)) if len(hits) else []
    return sorted(set(pick + [60, 200, 777, 1200, 1497]))


@pytest.mark.parametrize("p", P.PATTERNS, ids=lambda p: p.key)
def test_truncation(p):
    fn = lambda d: P.detect(d, p)  # noqa: E731
    assert _check_truncation(fn, DF, _cuts(fn(DF)))


@pytest.mark.parametrize("p", P.PATTERNS, ids=lambda p: p.key)
def test_poisoned_future(p):
    fn = lambda d: P.detect(d, p)  # noqa: E731
    assert _check_poison(fn, DF, _cuts(fn(DF))[:8])


def test_checks_catch_a_cheating_detector():
    def cheat_shape(df):  # peeks at tomorrow's close
        return P._sig(df["close"].shift(-1) > df["close"], None, df.index)
    cheat = P.Pattern(99, "cheat", "Cheat", cheat_shape, "reversal", 1)
    fn = lambda d: P.detect(d, cheat)  # noqa: E731
    cuts = _cuts(fn(DF))
    assert not _check_truncation(fn, DF, cuts)
    assert not _check_poison(fn, DF, cuts)


def test_negative_shift_is_refused():
    with pytest.raises(ValueError):
        P._p(DF["close"], -1)


def test_entry_is_next_open():
    s = {"max_hold_days": 10, "horizons": [1, 5, 10], "cost_per_side": {"etf": 0.0005, "stock": 0.001}}
    panel = build_panel({"X": DF}, {"X": "etf"}, s)
    r = panel.rows
    assert r["entry"].iloc[100] == DF["open"].iloc[101]
    assert r["fwd_1"].iloc[100] == pytest.approx(DF["close"].iloc[101] / DF["open"].iloc[101] - 1)
    assert r["fwd_5"].iloc[100] == pytest.approx(DF["close"].iloc[105] / DF["open"].iloc[101] - 1)
    assert np.isnan(r["entry"].iloc[-1])
