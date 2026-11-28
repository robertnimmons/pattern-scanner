"""The 15 pattern definitions. FROZEN: do not edit a definition after seeing results.

Plain English
-------------
Every detector looks at a table of daily candles (open, high, low, close, volume)
and answers, for each day t, "did this pattern finish forming at the close of t?"
It returns +1 (bullish), -1 (bearish) or 0 (nothing).

The golden rule is *no peeking*: the answer for day t may only use day t and
earlier days. In pandas that means we only ever use `.shift(k)` with k >= 0 and
rolling windows that end at t. `tests/test_no_lookahead.py` enforces this.

Each detector has two parts:
  1. the candle SHAPE (`shape_*` functions below), and
  2. one fixed CONTEXT rule (chosen before any testing):
     - "reversal": bullish only counts if the pattern's low is at/near the 20-day
       low; bearish only if the pattern's high is at/near the 20-day high.
     - "trend":    bullish only counts in an uptrend (close above a RISING 50-day
       average); bearish only in a downtrend (close below a FALLING 50-day average).

Shared building blocks (all use bars <= t only):
  body  = |close - open|              range = high - low
  upper = high - max(open, close)     lower = min(open, close) - low
  bull candle: close > open           bear candle: close < open
  SMA50 rising  = SMA50[t] > SMA50[t-5];  falling = SMA50[t] < SMA50[t-5]
  ATR14 = 14-day average of true range
  near 20-day low  = lowest low of the pattern's bars <= (lowest low of the last 20 bars) + 0.5 * ATR14
  near 20-day high = highest high of the pattern's bars >= (highest high of the last 20 bars) - 0.5 * ATR14
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

LONG_BODY = 0.6  # a "long" candle has a body at least 60% of its range


# ---------------------------------------------------------------- helpers
def _parts(df: pd.DataFrame):
    o, h, l, c = df["open"], df["high"], df["low"], df["close"]
    body = (c - o).abs()
    rng = h - l
    upper = h - np.maximum(o, c)
    lower = np.minimum(o, c) - l
    return o, h, l, c, body, rng, upper, lower


def _p(s: pd.Series, k: int) -> pd.Series:
    """Value k bars in the PAST. k must be >= 0 (never look forward)."""
    if k < 0:
        raise ValueError("lookahead: negative shift")
    return s.shift(k)


def _sig(bull: pd.Series | None, bear: pd.Series | None, index) -> pd.Series:
    out = pd.Series(0, index=index, dtype="int8")
    if bull is not None:
        out[bull.fillna(False).astype(bool)] = 1
    if bear is not None:
        out[bear.fillna(False).astype(bool)] = -1
    return out


# ---------------------------------------------------------------- shapes
def shape_bullish_engulfing(df):
    """#1 Yesterday a red candle; today a green candle whose BODY covers yesterday's
    body (open <= yesterday's close, close >= yesterday's open) and is bigger."""
    o, h, l, c, body, *_ = _parts(df)
    cond = ((_p(c, 1) < _p(o, 1)) & (c > o) & (o <= _p(c, 1)) & (c >= _p(o, 1))
            & (body > _p(body, 1)))
    return _sig(cond, None, df.index)


def shape_bearish_engulfing(df):
    """#2 Mirror of #1: yesterday green, today a bigger red body covering it."""
    o, h, l, c, body, *_ = _parts(df)
    cond = ((_p(c, 1) > _p(o, 1)) & (c < o) & (o >= _p(c, 1)) & (c <= _p(o, 1))
            & (body > _p(body, 1)))
    return _sig(None, cond, df.index)


def shape_hammer(df):
    """#3 Long lower wick (>= 2x body and >= 60% of range), tiny upper wick
    (<= 10% of range). Colour does not matter."""
    o, h, l, c, body, rng, upper, lower = _parts(df)
    cond = (rng > 0) & (lower >= 2 * body) & (lower >= 0.6 * rng) & (upper <= 0.1 * rng)
    return _sig(cond, None, df.index)


def shape_shooting_star(df):
    """#4 Mirror of #3: long upper wick, tiny lower wick."""
    o, h, l, c, body, rng, upper, lower = _parts(df)
    cond = (rng > 0) & (upper >= 2 * body) & (upper >= 0.6 * rng) & (lower <= 0.1 * rng)
    return _sig(None, cond, df.index)


def shape_doji_after_move(df):
    """#5 Doji (body <= 10% of range) right after 5+ closes in a row in one direction
    (close[t-1] > close[t-2] > ... > close[t-6], or the mirror).
    After a run UP it is bearish (-1); after a run DOWN it is bullish (+1)."""
    o, h, l, c, body, rng, *_ = _parts(df)
    doji = (rng > 0) & (body <= 0.1 * rng)
    up = pd.Series(True, index=df.index)
    dn = pd.Series(True, index=df.index)
    for k in range(1, 6):
        up &= _p(c, k) > _p(c, k + 1)
        dn &= _p(c, k) < _p(c, k + 1)
    return _sig(doji & dn, doji & up, df.index)


def shape_morning_star(df):
    """#6 Day t-2 long red candle; day t-1 small body (<= 30% of day t-2's body) whose
    body dips below day t-2's close; day t green and closes above the midpoint of
    day t-2's body."""
    o, h, l, c, body, rng, *_ = _parts(df)
    first = (_p(c, 2) < _p(o, 2)) & (_p(body, 2) >= LONG_BODY * _p(rng, 2))
    star = (_p(body, 1) <= 0.3 * _p(body, 2)) & (np.minimum(_p(o, 1), _p(c, 1)) < _p(c, 2))
    third = (c > o) & (c > (_p(o, 2) + _p(c, 2)) / 2)
    return _sig(first & star & third, None, df.index)


def shape_evening_star(df):
    """#7 Mirror of #6: long green, small body poking above its close, then a red
    candle closing below the first candle's body midpoint."""
    o, h, l, c, body, rng, *_ = _parts(df)
    first = (_p(c, 2) > _p(o, 2)) & (_p(body, 2) >= LONG_BODY * _p(rng, 2))
    star = (_p(body, 1) <= 0.3 * _p(body, 2)) & (np.maximum(_p(o, 1), _p(c, 1)) > _p(c, 2))
    third = (c < o) & (c < (_p(o, 2) + _p(c, 2)) / 2)
    return _sig(None, first & star & third, df.index)


def shape_bullish_harami(df):
    """#8 Day t-1 long red candle; day t green with its body inside day t-1's body
    and at most half its size."""
    o, h, l, c, body, rng, *_ = _parts(df)
    cond = ((_p(c, 1) < _p(o, 1)) & (_p(body, 1) >= LONG_BODY * _p(rng, 1)) & (c > o)
            & (o >= _p(c, 1)) & (c <= _p(o, 1)) & (body <= 0.5 * _p(body, 1)))
    return _sig(cond, None, df.index)


def shape_bearish_harami(df):
    """#9 Mirror of #8: long green, then a small red body inside it."""
    o, h, l, c, body, rng, *_ = _parts(df)
    cond = ((_p(c, 1) > _p(o, 1)) & (_p(body, 1) >= LONG_BODY * _p(rng, 1)) & (c < o)
            & (o <= _p(c, 1)) & (c >= _p(o, 1)) & (body <= 0.5 * _p(body, 1)))
    return _sig(None, cond, df.index)


def shape_piercing_line(df):
    """#10 Day t-1 long red; day t opens below day t-1's close, closes green above the
    midpoint of day t-1's body but below day t-1's open (so not an engulfing)."""
    o, h, l, c, body, rng, *_ = _parts(df)
    mid = (_p(o, 1) + _p(c, 1)) / 2
    cond = ((_p(c, 1) < _p(o, 1)) & (_p(body, 1) >= LONG_BODY * _p(rng, 1)) & (c > o)
            & (o < _p(c, 1)) & (c > mid) & (c < _p(o, 1)))
    return _sig(cond, None, df.index)


def shape_dark_cloud_cover(df):
    """#11 Mirror of #10: long green, then opens above its close and closes red
    below its body midpoint but above its open."""
    o, h, l, c, body, rng, *_ = _parts(df)
    mid = (_p(o, 1) + _p(c, 1)) / 2
    cond = ((_p(c, 1) > _p(o, 1)) & (_p(body, 1) >= LONG_BODY * _p(rng, 1)) & (c < o)
            & (o > _p(c, 1)) & (c < mid) & (c > _p(o, 1)))
    return _sig(None, cond, df.index)


def shape_three_soldiers_crows(df):
    """#12 Three white soldiers (+1): three green candles in a row, each body >= 50%
    of its range, each close above the previous close, each open inside the
    previous body. Three black crows (-1): the mirror."""
    o, h, l, c, body, rng, *_ = _parts(df)
    bull = pd.Series(True, index=df.index)
    bear = pd.Series(True, index=df.index)
    for k in range(0, 3):
        bull &= (_p(c, k) > _p(o, k)) & (_p(body, k) >= 0.5 * _p(rng, k))
        bear &= (_p(c, k) < _p(o, k)) & (_p(body, k) >= 0.5 * _p(rng, k))
    for k in range(0, 2):  # candle k compared with candle k+1 (the one before it)
        bull &= (_p(c, k) > _p(c, k + 1)) & (_p(o, k) >= _p(o, k + 1)) & (_p(o, k) <= _p(c, k + 1))
        bear &= (_p(c, k) < _p(c, k + 1)) & (_p(o, k) <= _p(o, k + 1)) & (_p(o, k) >= _p(c, k + 1))
    return _sig(bull, bear, df.index)


def shape_inside_bar_breakout(df):
    """#13 Day t-1 is an inside bar (high below and low above day t-2's). Day t CLOSES
    above the inside bar's high (+1) or below its low (-1)."""
    o, h, l, c, *_ = _parts(df)
    inside = (_p(h, 1) < _p(h, 2)) & (_p(l, 1) > _p(l, 2))
    return _sig(inside & (c > _p(h, 1)), inside & (c < _p(l, 1)), df.index)


def shape_breakout_20d_volume(df):
    """#14 Close above the highest high of the previous 20 days, on volume >= 1.5x the
    previous 20 days' average volume. Bullish only."""
    c, h, v = df["close"], df["high"], df["volume"]
    prior_high = _p(h, 1).rolling(20, min_periods=20).max()
    prior_vol = _p(v, 1).rolling(20, min_periods=20).mean()
    cond = (c > prior_high) & (v >= 1.5 * prior_vol) & (prior_vol > 0)
    return _sig(cond, None, df.index)


def shape_ema8_pullback(df):
    """#15 robbie's filter. The 8-day EMA is rising (EMA8[t] > EMA8[t-3]); yesterday
    closed above it; today's low touches or dips below it but today closes back
    above it. Bullish only."""
    c, l = df["close"], df["low"]
    ema = c.ewm(span=8, adjust=False, min_periods=8).mean()
    cond = (ema > _p(ema, 3)) & (_p(c, 1) > _p(ema, 1)) & (l <= ema) & (c > ema)
    return _sig(cond, None, df.index)


# ---------------------------------------------------------------- registry
@dataclass(frozen=True)
class Pattern:
    number: int
    key: str
    name: str
    shape: Callable[[pd.DataFrame], pd.Series]
    context: str   # "reversal" or "trend"
    bars: int      # how many candles make up the pattern (used for the stop and the 20-day test)


PATTERNS: list[Pattern] = [
    Pattern(1, "bullish_engulfing", "Bullish engulfing", shape_bullish_engulfing, "reversal", 2),
    Pattern(2, "bearish_engulfing", "Bearish engulfing", shape_bearish_engulfing, "reversal", 2),
    Pattern(3, "hammer", "Hammer", shape_hammer, "reversal", 1),
    Pattern(4, "shooting_star", "Shooting star", shape_shooting_star, "reversal", 1),
    Pattern(5, "doji_after_move", "Doji after 5+ day move", shape_doji_after_move, "reversal", 1),
    Pattern(6, "morning_star", "Morning star", shape_morning_star, "reversal", 3),
    Pattern(7, "evening_star", "Evening star", shape_evening_star, "reversal", 3),
    Pattern(8, "bullish_harami", "Bullish harami", shape_bullish_harami, "reversal", 2),
    Pattern(9, "bearish_harami", "Bearish harami", shape_bearish_harami, "reversal", 2),
    Pattern(10, "piercing_line", "Piercing line", shape_piercing_line, "reversal", 2),
    Pattern(11, "dark_cloud_cover", "Dark cloud cover", shape_dark_cloud_cover, "reversal", 2),
    Pattern(12, "three_soldiers_crows", "Three white soldiers / black crows", shape_three_soldiers_crows, "trend", 3),
    Pattern(13, "inside_bar_breakout", "Inside bar breakout", shape_inside_bar_breakout, "trend", 2),
    Pattern(14, "breakout_20d_volume", "20-day high breakout on 1.5x volume", shape_breakout_20d_volume, "trend", 1),
    Pattern(15, "ema8_pullback", "Pullback to rising 8-day EMA", shape_ema8_pullback, "trend", 1),
]
BY_KEY = {p.key: p for p in PATTERNS}


# ---------------------------------------------------------------- context + stop
def context_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Indicators used by the context rules. All causal (bars <= t)."""
    c, h, l = df["close"], df["high"], df["low"]
    sma50 = c.rolling(50, min_periods=50).mean()
    tr = pd.concat([h - l, (h - _p(c, 1)).abs(), (l - _p(c, 1)).abs()], axis=1).max(axis=1)
    atr14 = tr.rolling(14, min_periods=14).mean()
    return pd.DataFrame({
        "uptrend": (c > sma50) & (sma50 > _p(sma50, 5)),
        "downtrend": (c < sma50) & (sma50 < _p(sma50, 5)),
        "low20": l.rolling(20, min_periods=20).min(),
        "high20": h.rolling(20, min_periods=20).max(),
        "atr14": atr14,
    }, index=df.index)


def pattern_low(df, bars):
    return df["low"].rolling(bars, min_periods=bars).min()


def pattern_high(df, bars):
    return df["high"].rolling(bars, min_periods=bars).max()


def detect(df: pd.DataFrame, pattern: Pattern, ctx: pd.DataFrame | None = None) -> pd.DataFrame:
    """Signals for one pattern with its context rule applied.

    Returns a frame indexed like df with columns:
      direction (+1/-1/0) and stop (price just beyond the pattern's low/high, NaN if no signal).
    """
    if ctx is None:
        ctx = context_frame(df)
    raw = pattern.shape(df)
    plow, phigh = pattern_low(df, pattern.bars), pattern_high(df, pattern.bars)
    if pattern.context == "reversal":
        ok_bull = plow <= ctx["low20"] + 0.5 * ctx["atr14"]
        ok_bear = phigh >= ctx["high20"] - 0.5 * ctx["atr14"]
    elif pattern.context == "trend":
        ok_bull, ok_bear = ctx["uptrend"], ctx["downtrend"]
    else:
        raise ValueError(pattern.context)
    ok_bull = ok_bull.fillna(False).astype(bool)
    ok_bear = ok_bear.fillna(False).astype(bool)
    direction = raw.where(((raw == 1) & ok_bull) | ((raw == -1) & ok_bear), 0).astype("int8")
    stop = pd.Series(np.nan, index=df.index)
    stop[direction == 1] = plow[direction == 1]
    stop[direction == -1] = phigh[direction == -1]
    return pd.DataFrame({"direction": direction, "stop_raw": stop}, index=df.index)


def detect_all(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    ctx = context_frame(df)
    return {p.key: detect(df, p, ctx) for p in PATTERNS}
