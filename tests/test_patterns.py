"""One hand-built candle sequence that SHOULD trigger and one that SHOULDN'T, per detector.

These test the candle shape on the last bar. Context rules are tested separately below.
"""
import numpy as np
import pytest

from patternscan import patterns as P
from candles import falling, flat, make, rising


def last(shape_fn, bars, **kw):
    return int(shape_fn(make(bars, **kw)).iloc[-1])


CASES = {
    # key: (shape fn, should-trigger bars, expected, should-NOT-trigger bars)
    "bullish_engulfing": (P.shape_bullish_engulfing,
                          [(10, 10.2, 9.4, 9.5), (9.4, 10.4, 9.3, 10.3)], 1,
                          [(10, 10.2, 9.4, 9.5), (9.4, 10.0, 9.3, 9.9)]),
    "bearish_engulfing": (P.shape_bearish_engulfing,
                          [(9.5, 10.1, 9.4, 10), (10.1, 10.2, 9.3, 9.4)], -1,
                          [(9.5, 10.1, 9.4, 10), (10.1, 10.2, 9.5, 9.6)]),
    "hammer": (P.shape_hammer, [(10, 10.05, 9, 9.95)], 1, [(10, 10.6, 9, 9.95)]),
    "shooting_star": (P.shape_shooting_star, [(10, 11, 9.95, 10.05)], -1, [(10, 11, 9.5, 10.05)]),
    "morning_star": (P.shape_morning_star,
                     [(12, 12.1, 10.9, 11), (10.8, 11, 10.6, 10.75), (10.9, 11.8, 10.85, 11.7)], 1,
                     [(12, 12.1, 10.9, 11), (10.8, 11, 10.6, 10.75), (10.9, 11.4, 10.85, 11.3)]),
    "evening_star": (P.shape_evening_star,
                     [(11, 12.1, 10.9, 12), (12.2, 12.4, 12.1, 12.25), (12.1, 12.15, 11.2, 11.3)], -1,
                     [(11, 12.1, 10.9, 12), (12.2, 12.4, 12.1, 12.25), (12.1, 12.15, 11.6, 11.7)]),
    "bullish_harami": (P.shape_bullish_harami,
                       [(12, 12.1, 10.9, 11), (11.2, 11.6, 11.1, 11.5)], 1,
                       [(12, 12.1, 10.9, 11), (11.2, 12.3, 11.1, 12.2)]),
    "bearish_harami": (P.shape_bearish_harami,
                       [(11, 12.1, 10.9, 12), (11.8, 11.9, 11.4, 11.5)], -1,
                       [(11, 12.1, 10.9, 12), (11.8, 11.9, 10.7, 10.8)]),
    "piercing_line": (P.shape_piercing_line,
                      [(12, 12.1, 10.9, 11), (10.8, 11.8, 10.7, 11.7)], 1,
                      [(12, 12.1, 10.9, 11), (10.8, 11.4, 10.7, 11.3)]),
    "dark_cloud_cover": (P.shape_dark_cloud_cover,
                         [(11, 12.1, 10.9, 12), (12.2, 12.3, 11.2, 11.3)], -1,
                         [(11, 12.1, 10.9, 12), (12.2, 12.3, 11.6, 11.7)]),
    "three_white_soldiers": (P.shape_three_soldiers_crows,
                             [(10, 10.6, 9.95, 10.5), (10.3, 11.1, 10.25, 11.0), (10.8, 11.6, 10.75, 11.5)], 1,
                             [(10, 10.6, 9.95, 10.5), (10.3, 11.1, 10.25, 11.0), (10.8, 10.95, 10.1, 10.9)]),
    "three_black_crows": (P.shape_three_soldiers_crows,
                          [(11.5, 11.55, 10.9, 11.0), (11.2, 11.25, 10.4, 10.5), (10.7, 10.75, 9.9, 10.0)], -1,
                          [(11.5, 11.55, 10.9, 11.0), (11.2, 11.25, 10.4, 10.5), (10.7, 10.75, 10.5, 10.6)]),
    "inside_bar_breakout_up": (P.shape_inside_bar_breakout,
                               [(10, 11, 9, 10.5), (10.4, 10.8, 9.5, 10.6), (10.6, 11.2, 10.5, 11.0)], 1,
                               [(10, 11, 9, 10.5), (10.4, 10.8, 9.5, 10.6), (10.6, 11.2, 10.5, 10.7)]),
    "inside_bar_breakout_down": (P.shape_inside_bar_breakout,
                                 [(10, 11, 9, 10.5), (10.4, 10.8, 9.5, 10.6), (10, 10.1, 9.2, 9.3)], -1,
                                 # not an inside bar: day t-1's high is above day t-2's high
                                 [(10, 11, 9, 10.5), (10.4, 11.2, 9.5, 10.6), (10, 10.1, 9.2, 9.3)]),
    "doji_after_down_run": (P.shape_doji_after_move,
                            [(c + .1, c + .3, c - .3, c) for c in (15, 14, 13, 12, 11, 10)] + [(10, 10.5, 9.5, 10.02)], 1,
                            [(c + .1, c + .3, c - .3, c) for c in (15, 14, 13, 13.5, 11, 10)] + [(10, 10.5, 9.5, 10.02)]),
    "doji_after_up_run": (P.shape_doji_after_move,
                          [(c - .1, c + .3, c - .3, c) for c in (10, 11, 12, 13, 14, 15)] + [(15, 15.5, 14.5, 15.02)], -1,
                          # run is there but the last candle is not a doji (big body)
                          [(c - .1, c + .3, c - .3, c) for c in (10, 11, 12, 13, 14, 15)] + [(15, 15.5, 14.5, 15.4)]),
    "breakout_20d_volume": (P.shape_breakout_20d_volume,
                            flat(20) + [(10.2, 11, 10.1, 10.9, 2000)], 1,
                            flat(20) + [(10.2, 11, 10.1, 10.9, 1200)]),
    "ema8_pullback": (P.shape_ema8_pullback,
                      rising(15) + [(12.9, 13.05, 11.8, 13.0)], 1,
                      rising(15) + [(12.9, 13.05, 12.8, 13.0)]),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_shape_triggers(name):
    fn, yes, expected, _ = CASES[name]
    assert last(fn, yes) == expected


@pytest.mark.parametrize("name", sorted(CASES))
def test_shape_does_not_trigger(name):
    fn, _, _, no = CASES[name]
    assert last(fn, no) == 0


def test_every_registered_pattern_has_cases():
    shapes = {c[0] for c in CASES.values()}
    assert {p.shape for p in P.PATTERNS} <= shapes
    assert len(P.PATTERNS) == 15


def test_shapes_only_return_minus_zero_plus():
    from patternscan.data import synthetic
    df = synthetic(800, seed=3)
    for p in P.PATTERNS:
        assert set(np.unique(p.shape(df))) <= {-1, 0, 1}


# ------------------------------------------------------------- context rules
def test_reversal_context_bull_near_low_counts():
    hammer = (10, 10.05, 9, 9.95)
    df = make(falling(40, start=18.0) + [hammer])
    out = P.detect(df, P.BY_KEY["hammer"])
    assert out["direction"].iloc[-1] == 1
    assert out["stop_raw"].iloc[-1] == pytest.approx(9.0)


def test_reversal_context_bull_far_from_low_is_ignored():
    hammer = (20, 20.05, 19.0, 19.95)
    df = make(rising(40, start=10.0) + [hammer])  # hammer near the top of a rise
    assert P.detect(df, P.BY_KEY["hammer"])["direction"].iloc[-1] == 0


def test_trend_context_breakout_in_uptrend_counts():
    bars = rising(60, start=10, step=0.05)
    top = bars[-1][1]
    bars += [(top, top + 0.6, top - 0.1, top + 0.5, 5000)]
    out = P.detect(make(bars), P.BY_KEY["breakout_20d_volume"])
    assert out["direction"].iloc[-1] == 1


def test_trend_context_breakout_in_downtrend_is_ignored():
    bars = falling(60, start=20, step=0.1)
    bottom = bars[-1][3]
    bars += flat(20, price=bottom)
    bars += [(bottom, bottom + 0.9, bottom - 0.1, bottom + 0.8, 5000)]
    df = make(bars)
    assert P.shape_breakout_20d_volume(df).iloc[-1] == 1     # the shape is there...
    assert P.detect(df, P.BY_KEY["breakout_20d_volume"])["direction"].iloc[-1] == 0  # ...but not the context


def test_bearish_stop_is_pattern_high():
    bars = rising(40, start=4.0) + [(11, 12.1, 10.9, 12), (12.2, 12.3, 11.2, 11.3)]  # dark cloud at the top
    out = P.detect(make(bars), P.BY_KEY["dark_cloud_cover"])
    assert out["direction"].iloc[-1] == -1
    assert out["stop_raw"].iloc[-1] == pytest.approx(12.3)
