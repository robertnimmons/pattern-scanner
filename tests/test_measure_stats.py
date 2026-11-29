"""Trade rule, costs, random baseline and Benjamini-Hochberg."""
import numpy as np
import pandas as pd
import pytest

from patternscan.baseline import percentile_p, random_distribution
from patternscan.data import synthetic
from patternscan.measure import build_panel, in_period, trade_rule
from patternscan.stats import benjamini_hochberg, passes

S = {"max_hold_days": 10, "horizons": [1, 5, 10], "target_multiple": 2.0, "stop_buffer": 0.001,
     "cost_per_side": {"etf": 0.0005, "stock": 0.001}}


def slow_trade(path, d, s, mult=2.0):
    """Straightforward day-by-day reference implementation."""
    if s <= 0:
        return np.nan
    for k in range(path.shape[0]):
        o, h, l, c = path[k] * d if d == 1 else (-path[k, 0], -path[k, 2], -path[k, 1], -path[k, 3])
        if l <= -s:
            return min(o, -s)
        if h >= mult * s:
            return max(o, mult * s)
    return (path[-1, 3]) * d


def test_trade_rule_matches_reference():
    panel = build_panel({"X": synthetic(600, seed=5)}, {"X": "etf"}, S)
    rng = np.random.default_rng(1)
    rows = rng.choice(np.arange(20, 580), 300)
    d = rng.choice([-1, 1], 300)
    s = rng.uniform(-0.005, 0.06, 300)
    fast = trade_rule(panel.paths[rows], d, s)
    slow = np.array([slow_trade(panel.paths[r], di, si) for r, di, si in zip(rows, d, s)])
    assert np.allclose(fast, slow, equal_nan=True)


def test_trade_rule_hand_cases():
    # long, stop 2%, target 4%
    p = np.zeros((1, 10, 4))
    p[0, 2] = [0.01, 0.05, 0.0, 0.045]          # day 3 touches +5% -> target +4%
    assert trade_rule(p, np.array([1]), np.array([0.02]))[0] == pytest.approx(0.04)
    p = np.zeros((1, 10, 4))
    p[0, 1] = [-0.03, -0.02, -0.04, -0.035]      # day 2 gaps below the stop -> exit at the open
    assert trade_rule(p, np.array([1]), np.array([0.02]))[0] == pytest.approx(-0.03)
    p = np.zeros((1, 10, 4))
    p[0, 1] = [0.0, 0.05, -0.03, 0.0]            # both touched same day -> assume the stop
    assert trade_rule(p, np.array([1]), np.array([0.02]))[0] == pytest.approx(-0.02)
    p = np.zeros((1, 10, 4))
    p[0, :, 3] = 0.01
    p[0, :, 1] = 0.011
    assert trade_rule(p, np.array([1]), np.array([0.02]))[0] == pytest.approx(0.01)   # time exit
    assert trade_rule(p, np.array([-1]), np.array([0.02]))[0] == pytest.approx(-0.01)  # short loses
    assert np.isnan(trade_rule(p, np.array([1]), np.array([-0.01]))[0])               # gapped through stop


def test_period_purges_trades_that_cross_the_boundary():
    df = synthetic(800, seed=2, start="2020-06-01")
    panel = build_panel({"X": df}, {"X": "etf"}, S)
    ok = in_period(panel, "2020-06-01", "2020-12-31")
    r = panel.rows[ok]
    assert (r["exit_date"] <= "2020-12-31").all()
    assert (r["date"] >= "2020-06-01").all()


def test_random_signals_are_not_significant():
    """On a random walk, randomly chosen 'signals' should look like the random baseline."""
    data = {f"T{i}": synthetic(2000, seed=40 + i) for i in range(3)}
    panel = build_panel(data, {k: "stock" for k in data}, S)
    elig = in_period(panel, "2010-01-01", None)
    rng = np.random.default_rng(7)
    ps = []
    for rep in range(12):
        rows = rng.choice(np.flatnonzero(elig), 300, replace=False)
        sig = pd.DataFrame({"panel_row": rows, "direction": rng.choice([-1, 1], 300),
                            "stop_pct": rng.uniform(0.01, 0.04, 300)})
        dist = random_distribution(sig, panel, elig, 300, seed=rep)
        x = (sig["direction"].to_numpy() * panel.rows["fwd_5"].to_numpy()[rows]
             - 2 * panel.rows["cost"].to_numpy()[rows]).mean()
        ps.append(percentile_p(x, dist["fwd_5"])[1])
    ps = np.array(ps)
    assert 0.2 < ps.mean() < 0.8          # p-values roughly uniform
    assert (ps < 0.01).sum() <= 1


def test_clumped_random_signals_are_not_significant():
    """Signals that come in runs of 4 days (like real patterns) must not look significant
    on a random walk. Independent random draws fail this; the time-shift baseline passes."""
    data = {f"T{i}": synthetic(3000, seed=900 + i) for i in range(6)}
    panel = build_panel(data, {k: "stock" for k in data}, S)
    elig = in_period(panel, "2010-01-01", None)
    pool = np.flatnonzero(elig)
    f5 = panel.rows["fwd_5"].to_numpy() - 2 * panel.rows["cost"].to_numpy()
    rng = np.random.default_rng(5)
    ps = []
    for rep in range(60):
        st = rng.choice(pool, 60, replace=False)
        rows = np.unique(np.concatenate([st + k for k in range(4)]))
        rows = rows[elig[rows]]
        sig = pd.DataFrame({"panel_row": rows, "direction": 1, "stop_pct": 0.02})
        dist = random_distribution(sig, panel, elig, 200, seed=rep)
        ps.append(percentile_p(f5[rows].mean(), dist["fwd_5"])[1])
    ps = np.array(ps)
    assert 0.35 < ps.mean() < 0.65
    assert (ps < 0.10).mean() <= 0.2


def test_costs_are_charged_to_random_too():
    data = {"E": synthetic(1000, seed=1)}
    panel = build_panel(data, {"E": "stock"}, S)
    elig = in_period(panel, "2010-01-01", None)
    rows = np.flatnonzero(elig)
    sig = pd.DataFrame({"panel_row": rows, "direction": 1, "stop_pct": 0.02})
    dist = random_distribution(sig, panel, elig, 50, seed=0)
    gross = panel.rows["fwd_1"].to_numpy()[rows].mean()
    assert np.mean(dist["fwd_1"]) == pytest.approx(gross - 0.002, abs=0.002)


def test_bh_known_values():
    p = np.array([0.01, 0.04, 0.03, 0.005, np.nan])
    adj = benjamini_hochberg(p)
    assert np.allclose(adj[:4], [0.02, 0.04, 0.04, 0.02])
    assert np.isnan(adj[4])


def test_bh_controls_false_discoveries_on_noise():
    rng = np.random.default_rng(0)
    hits = [(benjamini_hochberg(rng.uniform(size=45)) <= 0.10).sum() for _ in range(400)]
    assert np.mean(np.array(hits) > 0) <= 0.15   # any false winner at most ~10% of the time


def test_pass_rule():
    assert passes(150, 0.002, 0.05, 100, 0.10)
    assert not passes(99, 0.002, 0.05, 100, 0.10)        # too few signals
    assert not passes(150, -0.001, 0.01, 100, 0.10)      # beats random but loses money
    assert not passes(150, 0.002, 0.2, 100, 0.10)        # fails multiple-testing
