"""Tiny helper to build hand-made candle sequences for tests."""
import pandas as pd


def make(bars, volume=1000.0, start="2015-01-05"):
    """bars: list of (open, high, low, close) or (open, high, low, close, volume)."""
    rows = []
    for b in bars:
        o, h, l, c = b[:4]
        v = b[4] if len(b) > 4 else volume
        rows.append({"open": o, "high": h, "low": l, "close": c, "volume": v})
    return pd.DataFrame(rows, index=pd.bdate_range(start, periods=len(rows), name="date"))


def flat(n, price=10.0):
    return [(price, price + 0.5, price - 0.5, price)] * n


def falling(n, start=20.0, step=0.2):
    return [(start - step * k + 0.05, start - step * k + 0.15, start - step * k - 0.1, start - step * k - 0.05)
            for k in range(n)]


def rising(n, start=10.0, step=0.2):
    return [(start + step * k - 0.05, start + step * k + 0.1, start + step * k - 0.15, start + step * k + 0.05)
            for k in range(n)]
