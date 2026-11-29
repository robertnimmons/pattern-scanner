"""Turn signals into returns: forward returns and the stop/target trade rule.

Plain English
-------------
A pattern is spotted at the close of day t. We pretend to buy (or short, for a bearish
pattern) at the OPEN of day t+1, because that is the first price you could really get.

Forward return at horizon h = from that open to the close h trading days later
(h = 1 means the close of the same day we entered). For bearish patterns the sign is
flipped, so a positive number always means "the pattern was right".

Trade rule: put a stop just beyond the pattern's low (bullish) or high (bearish), and a
target twice as far away on the other side. Walk forward day by day for up to 10 days:
if the stop is touched we're out at the stop (or at the open, if the price gapped past
it); if the target is touched we're out at the target; if both on the same day we
assume the worse one (the stop). After 10 days we exit at the close.

Costs are subtracted from every trade: two "sides" (in and out), 0.05% each for ETFs
and 0.10% each for single stocks.

To make the random baseline fast, everything is put in one big "panel": one row per
(ticker, day t), holding the returns you'd get by entering at t+1's open.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .patterns import PATTERNS, context_frame, detect, pattern_high, pattern_low


@dataclass
class Panel:
    rows: pd.DataFrame          # one row per (ticker, date t): ticker, date, year, cost, fwd_1.. columns
    paths: np.ndarray           # (n_rows, max_hold, 4) open/high/low/close relative to entry, NaN if beyond data
    horizons: list[int]


def build_panel(data: dict[str, pd.DataFrame], kinds: dict[str, str], settings: dict) -> Panel:
    H = settings["max_hold_days"]
    horizons = settings["horizons"]
    frames, paths = [], []
    for t, df in data.items():
        o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        n = len(df)
        entry = np.full(n, np.nan)
        entry[:-1] = o[1:]                       # entry for signal on row i = open of row i+1
        p = np.full((n, H, 4), np.nan)
        for k in range(H):
            j = np.arange(n) + 1 + k             # bar t+1+k
            ok = j < n
            for m, arr in enumerate((o, h, l, c)):
                p[ok, k, m] = arr[j[ok]] / entry[ok] - 1
        rows = pd.DataFrame({"ticker": t, "date": df.index, "row_in_ticker": np.arange(n),
                             "entry": entry,
                             "cost": settings["cost_per_side"][kinds[t]]})
        for hz in horizons:
            rows[f"fwd_{hz}"] = p[:, hz - 1, 3]   # close of bar t+hz relative to entry
        # last bar index the trade can touch, for period-edge purging
        last = np.arange(n) + H
        rows["exit_date"] = pd.NaT
        okl = last < n
        rows.loc[okl, "exit_date"] = df.index[last[okl]]
        frames.append(rows)
        paths.append(p)
    rows = pd.concat(frames, ignore_index=True)
    rows["year"] = rows["date"].dt.year
    rows["exit_date"] = pd.to_datetime(rows["exit_date"])
    return Panel(rows, np.concatenate(paths, axis=0), horizons)


def in_period(panel: Panel, start: str, end: str | None) -> np.ndarray:
    """Rows whose signal date AND whole 10-day exit window fall inside the period."""
    r = panel.rows
    ok = (r["date"] >= pd.Timestamp(start)) & r["exit_date"].notna()
    if end is not None:
        ok &= r["exit_date"] <= pd.Timestamp(end)
    ok &= np.isfinite(panel.paths[:, :, 3]).all(axis=1)
    return ok.to_numpy()


def collect_signals(data: dict[str, pd.DataFrame], panel: Panel, settings: dict) -> pd.DataFrame:
    """All signals of all patterns, joined to their panel row."""
    buf = settings["stop_buffer"]
    out = []
    offset = 0
    for t, df in data.items():
        ctx = context_frame(df)
        for p in PATTERNS:
            d = detect(df, p, ctx)
            hit = np.flatnonzero(d["direction"].to_numpy() != 0)
            if len(hit) == 0:
                continue
            dirs = d["direction"].to_numpy()[hit].astype(int)
            stop_raw = d["stop_raw"].to_numpy()[hit]
            stop = np.where(dirs == 1, stop_raw * (1 - buf), stop_raw * (1 + buf))
            out.append(pd.DataFrame({"pattern": p.key, "ticker": t, "date": df.index[hit],
                                     "direction": dirs, "stop": stop, "panel_row": offset + hit}))
        offset += len(df)
    sig = pd.concat(out, ignore_index=True) if out else pd.DataFrame(
        columns=["pattern", "ticker", "date", "direction", "stop", "panel_row"])
    entry = panel.rows["entry"].to_numpy()[sig["panel_row"].to_numpy(int)]
    # stop distance as a fraction of the entry price, measured in the trade's direction
    sig["stop_pct"] = np.where(sig["direction"] == 1, (entry - sig["stop"]) / entry,
                               (sig["stop"] - entry) / entry)
    return sig


def trade_rule(paths: np.ndarray, direction: np.ndarray, stop_pct: np.ndarray,
               target_mult: float = 2.0) -> np.ndarray:
    """Gross return of the stop/target/time-exit trade for each row. Vectorised.

    paths: (n, H, 4) open/high/low/close relative to entry. Returns NaN where stop_pct <= 0
    (price already gapped through the stop at the entry open -> trade skipped).
    """
    d = direction.astype(float)[:, None]
    o, h, l, c = paths[..., 0], paths[..., 1], paths[..., 2], paths[..., 3]
    # flip shorts into longs: a short's "high" is the long's low with the sign reversed
    o2, c2 = o * d, c * d
    h2 = np.where(d > 0, h, -l)
    l2 = np.where(d > 0, l, -h)
    s = stop_pct[:, None]
    tgt = target_mult * s
    stop_hit = l2 <= -s
    tgt_hit = h2 >= tgt
    n, H = c.shape
    first_stop = np.where(stop_hit.any(1), stop_hit.argmax(1), H)
    first_tgt = np.where(tgt_hit.any(1), tgt_hit.argmax(1), H)
    rows = np.arange(n)
    ret = c2[:, H - 1].copy()                                     # time exit
    use_t = first_tgt < first_stop
    use_s = (first_stop <= first_tgt) & (first_stop < H)          # same day -> stop first
    ks = np.minimum(first_stop, H - 1)
    kt = np.minimum(first_tgt, H - 1)
    ret[use_s] = np.minimum(o2[rows, ks], -s[:, 0])[use_s]        # gap through stop -> the open
    ret[use_t] = np.maximum(o2[rows, kt], tgt[:, 0])[use_t]       # gap through target -> the open
    ret[stop_pct <= 0] = np.nan
    return ret


def signal_returns(sig: pd.DataFrame, panel: Panel, settings: dict) -> pd.DataFrame:
    """Add after-cost forward returns and trade-rule returns to each signal."""
    r = sig["panel_row"].to_numpy(int)
    d = sig["direction"].to_numpy(float)
    cost2 = 2 * panel.rows["cost"].to_numpy()[r]
    sig = sig.copy()
    for hz in panel.horizons:
        sig[f"ret_{hz}"] = d * panel.rows[f"fwd_{hz}"].to_numpy()[r] - cost2
    sig["ret_trade"] = trade_rule(panel.paths[r], d, sig["stop_pct"].to_numpy(),
                                  settings["target_multiple"]) - cost2
    sig["cost2"] = cost2
    sig["year"] = pd.to_datetime(sig["date"]).dt.year
    return sig


def context_masks(data: dict[str, pd.DataFrame]) -> dict[str, dict[int, np.ndarray]]:
    """For the context-only baseline: per pattern, per direction, which panel rows
    satisfy that pattern's context rule (ignoring the candle shape)."""
    out = {p.key: {1: [], -1: []} for p in PATTERNS}
    for t, df in data.items():
        ctx = context_frame(df)
        for p in PATTERNS:
            if p.context == "trend":
                bull, bear = ctx["uptrend"], ctx["downtrend"]
            else:
                bull = pattern_low(df, p.bars) <= ctx["low20"] + 0.5 * ctx["atr14"]
                bear = pattern_high(df, p.bars) >= ctx["high20"] - 0.5 * ctx["atr14"]
            out[p.key][1].append(bull.fillna(False).to_numpy(bool))
            out[p.key][-1].append(bear.fillna(False).to_numpy(bool))
    return {k: {d: np.concatenate(v[d]) for d in (1, -1)} for k, v in out.items()}
