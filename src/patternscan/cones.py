"""Uncertainty cones and their calibration (used by the charting site, never by the research).

Plain English
-------------
A "cone" is a range of where the price might be over the next few days, drawn as shaded
bands that widen with time. It is NOT a prediction of one price: it says "if the next few
weeks are about as jumpy as the last 20 days, price should end up inside the dark band about
68% of the time and inside the light band about 95% of the time".

1. Volatility cone (lognormal model)
   - Daily log return r_t = ln(close_t / close_{t-1}).
   - sigma_t = sample standard deviation of the last 20 daily log returns (ending at day t).
   - h trading days ahead: ln(price_{t+h} / close_t) ~ Normal(0, sigma_t^2 * h).
   - So the band is close_t * exp(+/- z * sigma_t * sqrt(h)) with z = 0.9945 for 68% and
     z = 1.9600 for 95% (the two-sided normal quantiles). Zero drift: the model makes no
     guess about direction, and no centre line is drawn.

2. Pattern outcome cone
   - When a pattern fires on day t, look at every EARLIER time the same pattern (same
     direction) fired on the same ticker and whose 10-day outcome was already known by
     day t. Take the 10th/25th/50th/75th/90th percentiles of close_{s+h} / close_s - 1.
   - Under 30 such past cases on this ticker -> pool all tickers (same rule, same date cut).
     Still under 30 -> no cone (too few to say anything).

3. No lookahead. Every cone that starts at the close of day t uses only closes up to and
   including day t (the anchor price itself is day t's close, which is known at that moment).
   Tests in tests/test_cones.py scramble everything after t and check that nothing changes.

4. Calibration ("does the 68% band really hold 68% of the time?")
   For every day t in history: did close_{t+h} land inside the band drawn at t, for
   h = 5, 10 and 20? A well-calibrated band is hit about 68% (or 95%) of the time.
   Windows overlap (day t and day t+1 share 19 of 20 days), so the effective sample is far
   smaller than the number of days; small differences from the target are not meaningful.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

VOL_WINDOW = 20
CONE_DAYS = 20          # volatility cone length (trading days)
PATTERN_DAYS = 10       # pattern cone length (= the research's 10-day max hold)
MIN_SAMPLES = 30
QUANTILES = (10, 25, 50, 75, 90)
Z68 = 0.994457883209753   # NormalDist().inv_cdf(0.84)
Z95 = 1.959963984540054   # NormalDist().inv_cdf(0.975)
CAL_HORIZONS = (5, 10, 20)
JUMP_SIGMAS = 4.0       # a one-day move bigger than this many sigmas counts as a "jump"


# ------------------------------------------------------------------ volatility cone
def log_returns(close: pd.Series | np.ndarray) -> np.ndarray:
    c = np.asarray(close, float)
    r = np.full(len(c), np.nan)
    r[1:] = np.log(c[1:] / c[:-1])
    return r


def realized_vol(close, window: int = VOL_WINDOW) -> np.ndarray:
    """Daily sigma at each day t from the `window` log returns ending at t (closes t-window..t)."""
    r = pd.Series(log_returns(close))
    return r.rolling(window, min_periods=window).std(ddof=1).to_numpy()


def vol_band(price: float, sigma: float, h: int | np.ndarray, z: float):
    """(lower, upper) price band h trading days ahead under the zero-drift lognormal model."""
    w = z * sigma * np.sqrt(h)
    return price * np.exp(-w), price * np.exp(w)


def vol_cone(price: float, sigma: float, days: int = CONE_DAYS) -> dict:
    h = np.arange(1, days + 1)
    lo68, hi68 = vol_band(price, sigma, h, Z68)
    lo95, hi95 = vol_band(price, sigma, h, Z95)
    return {"h": h, "lo68": lo68, "hi68": hi68, "lo95": lo95, "hi95": hi95}


# ------------------------------------------------------------------ pattern cone
def pattern_events(df: pd.DataFrame) -> pd.DataFrame:
    """Every signal of every (frozen) pattern: one row per (bar index, pattern)."""
    from .patterns import PATTERNS, context_frame, detect

    ctx = context_frame(df)
    rows = []
    for p in PATTERNS:
        d = detect(df, p, ctx)["direction"].to_numpy()
        for i in np.flatnonzero(d != 0):
            rows.append((int(i), p.key, int(d[i])))
    ev = pd.DataFrame(rows, columns=["i", "pattern", "direction"])
    return ev.sort_values(["i", "pattern"]).reset_index(drop=True)


def forward_returns(close: np.ndarray, i: np.ndarray, days: int = PATTERN_DAYS) -> np.ndarray:
    """(len(i), days) array of close[i+h]/close[i]-1, NaN past the end of data."""
    c = np.asarray(close, float)
    i = np.asarray(i, int)
    out = np.full((len(i), days), np.nan)
    for h in range(1, days + 1):
        j = i + h
        ok = j < len(c)
        out[ok, h - 1] = c[j[ok]] / c[i[ok]] - 1
    return out


def _known_by(df: pd.DataFrame, i: np.ndarray, days: int) -> np.ndarray:
    """Date when the `days`-day outcome of a signal at bar i is known (NaT if not yet)."""
    idx = df.index
    out = np.full(len(i), np.datetime64("NaT", "ns"), dtype="datetime64[ns]")
    j = np.asarray(i, int) + days
    ok = j < len(idx)
    out[ok] = idx.values[j[ok]]
    return out


def pattern_cones(data: dict[str, pd.DataFrame], events: dict[str, pd.DataFrame],
                  days: int = PATTERN_DAYS, min_n: int = MIN_SAMPLES) -> dict[str, list]:
    """For each ticker, a list aligned with events[ticker]: None or
    {"src": "ticker"|"pooled", "n": int, "q": [[p10,p25,p50,p75,p90] for h=1..days]} (returns).

    Only past signals whose full `days`-day outcome was known by the signal's own close count.
    """
    # one table of every signal with its outcome and the date that outcome became known
    allrows = []
    for t, ev in events.items():
        df = data[t]
        fr = forward_returns(df["close"].to_numpy(), ev["i"].to_numpy(), days)
        e = ev.copy()
        e["ticker"] = t
        e["date"] = df.index.values[ev["i"].to_numpy()]
        e["known"] = _known_by(df, ev["i"].to_numpy(), days)
        e["k"] = np.arange(len(e))
        allrows.append((e, fr))
    out = {}
    pools: dict[tuple, tuple[np.ndarray, np.ndarray]] = {}
    for e, fr in allrows:
        for key, g in e.groupby(["pattern", "direction"]):
            pools.setdefault(key, ([], []))
            pools[key][0].append(g["known"].to_numpy())
            pools[key][1].append(fr[g["k"].to_numpy()])
    pooled = {}
    for key, (kn, frs) in pools.items():
        kn = np.concatenate(kn)
        frs = np.concatenate(frs)
        ok = ~np.isnat(kn)
        order = np.argsort(kn[ok], kind="stable")
        pooled[key] = (kn[ok][order], frs[ok][order])
    for e, fr in allrows:
        t = e["ticker"].iloc[0] if len(e) else None
        res = [None] * len(e)
        for key, g in e.groupby(["pattern", "direction"]):
            kn = g["known"].to_numpy()
            ok = ~np.isnat(kn)
            own_known, own_fr = kn[ok], fr[g["k"].to_numpy()][ok]
            o = np.argsort(own_known, kind="stable")
            own_known, own_fr = own_known[o], own_fr[o]
            pk, pfr = pooled[key]
            for row in g.itertuples():
                cut = np.datetime64(row.date)
                n_own = int(np.searchsorted(own_known, cut, side="right"))
                if n_own >= min_n:
                    sample, src = own_fr[:n_own], "ticker"
                else:
                    n_pool = int(np.searchsorted(pk, cut, side="right"))
                    if n_pool < min_n:
                        continue
                    sample, src = pfr[:n_pool], "pooled"
                q = np.percentile(sample, QUANTILES, axis=0).T   # (days, 5)
                res[row.k] = {"src": src, "n": int(len(sample)), "q": q.tolist()}
        if t is not None:
            out[t] = res
    return out


# ------------------------------------------------------------------ calibration
def calibration_frame(df: pd.DataFrame, horizons=CAL_HORIZONS) -> pd.DataFrame:
    """One row per (start day t, horizon h) where the outcome is known.

    z = ln(close_{t+h}/close_t) / (sigma_t sqrt h); in68 = |z| <= Z68; in95 = |z| <= Z95.
    jump = the window had a one-day move bigger than JUMP_SIGMAS x sigma_t (gap/news proxy).
    """
    c = df["close"].to_numpy(float)
    sig = realized_vol(c)
    r = np.abs(log_returns(c))
    n = len(c)
    frames = []
    for h in horizons:
        i = np.arange(n - h)
        ok = np.isfinite(sig[i]) & (sig[i] > 0)
        i = i[ok]
        z = np.log(c[i + h] / c[i]) / (sig[i] * math.sqrt(h))
        # largest one-day move inside the window (days i+1..i+h), in units of sigma_t
        win = np.lib.stride_tricks.sliding_window_view(np.r_[r[1:], np.nan], h)
        big = np.nanmax(win[i], axis=1) / sig[i]
        frames.append(pd.DataFrame({"date": df.index[i], "h": h, "sigma": sig[i], "z": z,
                                    "in68": np.abs(z) <= Z68, "in95": np.abs(z) <= Z95,
                                    "jump": big > JUMP_SIGMAS}))
    return pd.concat(frames, ignore_index=True)


def _rate(x) -> float | None:
    x = np.asarray(x, float)
    return None if len(x) == 0 else round(float(x.mean()), 4)


def calibration(data: dict[str, pd.DataFrame], kinds: dict[str, str],
                horizons=CAL_HORIZONS, recent_days: int = 252) -> dict:
    """Hit rates per ticker / overall / over time, plus a 'where it fails' breakdown."""
    frames = {}
    for t, df in data.items():
        f = calibration_frame(df, horizons)
        f["ticker"] = t
        f["kind"] = kinds.get(t, "stock")
        # volatility regime relative to the ticker's own history (diagnostic only)
        f["vol_tercile"] = pd.qcut(f["sigma"].rank(method="first"), 3, labels=["calm", "normal", "jumpy"])
        frames[t] = f
    allf = pd.concat(frames.values(), ignore_index=True)
    last_date = max(df.index[-1] for df in data.values())
    recent_cut = last_date - pd.Timedelta(days=int(recent_days * 365 / 252))

    def block(f: pd.DataFrame) -> dict:
        out = {}
        for h in horizons:
            g = f[f["h"] == h]
            out[str(h)] = {"n": int(len(g)), "in68": _rate(g["in68"]), "in95": _rate(g["in95"]),
                           "above95": _rate(g["z"] > Z95), "below95": _rate(g["z"] < -Z95)}
        return out

    per_ticker = {t: {"kind": kinds.get(t, "stock"), "first": f["date"].min().strftime("%Y-%m-%d"),
                      "all": block(f), "recent": block(f[f["date"] >= recent_cut])}
                  for t, f in frames.items()}

    # time series: share of (ticker) windows starting each day that ended inside, then
    # a rolling 252-day average (pooled across tickers)
    series = {}
    for h in horizons:
        g = allf[allf["h"] == h].groupby("date")[["in68", "in95"]].mean().sort_index()
        roll = g.rolling(252, min_periods=126).mean().dropna()
        roll = roll.iloc[::5]  # weekly points are plenty for a chart
        series[str(h)] = {"t": [d.strftime("%Y-%m-%d") for d in roll.index],
                          "in68": [round(float(x), 4) for x in roll["in68"]],
                          "in95": [round(float(x), 4) for x in roll["in95"]]}

    # where the cones fail
    h10 = allf[allf["h"] == 10]
    month = h10.groupby(h10["date"].dt.to_period("M"))[["in68", "in95"]].mean()
    worst = month.sort_values("in95").head(8)
    worst_months = [{"month": str(m), "in68": round(float(r.in68), 3), "in95": round(float(r.in95), 3)}
                    for m, r in worst.iterrows()]
    miss95 = h10[~h10["in95"]]
    by_kind = {k: block(g) for k, g in allf.groupby("kind")}
    by_regime = {str(k): block(g) for k, g in allf.groupby("vol_tercile", observed=True)}
    jump_share = {str(h): {
        "windows_with_jump": _rate(allf[allf["h"] == h]["jump"]),
        "misses95_with_jump": _rate(allf[(allf["h"] == h) & ~allf["in95"]]["jump"]),
        "in95_without_jump": _rate(allf[(allf["h"] == h) & ~allf["jump"]]["in95"]),
        "in95_with_jump": _rate(allf[(allf["h"] == h) & allf["jump"]]["in95"]),
    } for h in horizons}
    return {
        "targets": {"in68": 0.68, "in95": 0.95},
        "horizons": list(horizons),
        "data_through": last_date.strftime("%Y-%m-%d"),
        "recent_from": recent_cut.strftime("%Y-%m-%d"),
        "overall": {"all": block(allf), "recent": block(allf[allf["date"] >= recent_cut])},
        "per_ticker": per_ticker,
        "series": series,
        "fail": {"worst_months_10d": worst_months,
                 "misses95_10d_down_share": _rate(miss95["z"] < 0),
                 "by_kind": by_kind, "by_regime": by_regime, "jumps": jump_share,
                 "jump_sigmas": JUMP_SIGMAS},
    }


def calibration_message(cal: dict) -> str:
    """Short text for the monthly Discord post."""
    o, r = cal["overall"]["all"], cal["overall"]["recent"]
    lines = [f"Volatility-cone calibration (data through {cal['data_through']}, "
             f"{len(cal['per_ticker'])} tickers). Target: 68% band holds 68%, 95% band holds 95%."]
    for h in cal["horizons"]:
        a, b = o[str(h)], r[str(h)]
        lines.append(f"- {h}d: all history 68% band {a['in68'] * 100:.1f}%, 95% band {a['in95'] * 100:.1f}% | "
                     f"last 12 months {b['in68'] * 100:.1f}% / {b['in95'] * 100:.1f}%")
    worst = cal["fail"]["worst_months_10d"][:3]
    if worst:
        lines.append("Worst months for the 10d 95% band: " +
                     ", ".join(f"{w['month']} ({w['in95'] * 100:.0f}%)" for w in worst))
    lines.append("Windows overlap, so small gaps from the target are noise. Ranges, not predictions.")
    return "\n".join(lines)
