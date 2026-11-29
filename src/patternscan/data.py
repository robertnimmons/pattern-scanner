"""Price data: download once, cache to disk, check for bad bars.

Plain English
-------------
We use Yahoo Finance (through the `yfinance` library) for daily candles. Prices are
"adjusted": when a stock splits 2-for-1 or pays a dividend, old prices are rescaled so
that the chart has no fake jump. Without this, a split would look like a 50% crash and
fool the detectors.

Downloads are saved as CSV files in `data/cache/`. A rerun reads the file instead of
downloading again, unless the file is more than a day old (or you pass refresh=True).
We re-download the whole history rather than appending, because every new dividend
changes the adjusted value of all older prices.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data" / "cache"
COLS = ["open", "high", "low", "close", "volume"]


def load_settings() -> dict:
    return json.loads((ROOT / "config" / "settings.json").read_text())


def load_tickers() -> dict[str, str]:
    """ticker -> 'etf' or 'stock'."""
    cfg = json.loads((ROOT / "config" / "tickers.json").read_text())
    out = {}
    for kind in ("etf", "stock"):
        for t in cfg.get(kind, []):
            out[t.upper()] = kind
    return out


def download(ticker: str, start: str) -> pd.DataFrame:
    import yfinance as yf  # imported here so tests never need the network

    for attempt in range(4):
        raw = yf.download(ticker, start=start, auto_adjust=True, progress=False,
                          actions=False, threads=False)
        if len(raw):
            break
        time.sleep(2 ** attempt)
    if raw is None or not len(raw):
        raise RuntimeError(f"no data downloaded for {ticker}")
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)
    raw = raw.rename(columns=str.lower)[COLS]
    raw.index = pd.to_datetime(raw.index).tz_localize(None).normalize()
    raw.index.name = "date"
    return raw


def get(ticker: str, start: str = "2010-01-01", refresh: bool = False,
        max_age_hours: float = 20) -> pd.DataFrame:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{ticker.upper()}.csv"
    fresh = path.exists() and (time.time() - path.stat().st_mtime) < max_age_hours * 3600
    if path.exists() and fresh and not refresh:
        df = pd.read_csv(path, index_col="date", parse_dates=True)
    else:
        df = download(ticker, start)
        df.to_csv(path)
    return df[df.index >= pd.Timestamp(start)]


# ------------------------------------------------------------ quality checks
@dataclass
class QualityReport:
    ticker: str
    first_date: str = ""
    last_date: str = ""
    years: float = 0.0
    short_history: bool = False
    n_bars: int = 0
    dropped_bad_bars: list = field(default_factory=list)
    zero_volume_days: list = field(default_factory=list)
    missing_days: list = field(default_factory=list)

    def summary(self) -> str:
        flag = "  <-- UNDER 8 YEARS" if self.short_history else ""
        return (f"{self.ticker}: {self.first_date} to {self.last_date} ({self.years:.1f} y, "
                f"{self.n_bars} bars){flag}; dropped {len(self.dropped_bad_bars)} bad bars, "
                f"{len(self.zero_volume_days)} zero-volume, {len(self.missing_days)} missing days")


def nyse_sessions(start, end) -> pd.DatetimeIndex:
    import pandas_market_calendars as mcal
    sched = mcal.get_calendar("XNYS").schedule(start_date=start, end_date=end)
    return pd.DatetimeIndex(sched.index).tz_localize(None).normalize()


def clean(df: pd.DataFrame, ticker: str, min_years: float = 8,
          check_calendar: bool = True) -> tuple[pd.DataFrame, QualityReport]:
    """Drop impossible bars and report problems. Returns (clean_df, report)."""
    rep = QualityReport(ticker)
    df = df[COLS].astype(float).sort_index()
    df = df[~df.index.duplicated(keep="last")]
    bad = (df.isna().any(axis=1) | (df[["open", "high", "low", "close"]] <= 0).any(axis=1)
           | (df["high"] < df["low"])
           | (df["high"] < df[["open", "close"]].max(axis=1) * (1 - 1e-6))
           | (df["low"] > df[["open", "close"]].min(axis=1) * (1 + 1e-6)))
    rep.dropped_bad_bars = [d.strftime("%Y-%m-%d") for d in df.index[bad]]
    df = df[~bad]
    rep.zero_volume_days = [d.strftime("%Y-%m-%d") for d in df.index[df["volume"] <= 0]]
    if len(df):
        rep.first_date = df.index[0].strftime("%Y-%m-%d")
        rep.last_date = df.index[-1].strftime("%Y-%m-%d")
        rep.years = (df.index[-1] - df.index[0]).days / 365.25
        rep.n_bars = len(df)
        if check_calendar:
            sessions = nyse_sessions(df.index[0], df.index[-1])
            missing = sessions.difference(df.index)
            rep.missing_days = [d.strftime("%Y-%m-%d") for d in missing]
    rep.short_history = rep.years < min_years
    return df, rep


SNAPSHOT = ROOT / "data" / "snapshot"


def save_snapshot(data: dict[str, pd.DataFrame]) -> None:
    """Save the exact prices a run used (gzip CSV, committed by the workflow).

    Why: Yahoo re-computes adjusted prices on every download, so two downloads of the same
    history differ in the last decimals, and a candle that is exactly on a rule's edge can
    flip. The snapshot makes every published result reproducible with --from-snapshot.
    """
    SNAPSHOT.mkdir(parents=True, exist_ok=True)
    for old in SNAPSHOT.glob("*.csv.gz"):
        old.unlink()
    for t, df in data.items():
        df.to_csv(SNAPSHOT / f"{t}.csv.gz", float_format="%.8g", compression={"method": "gzip", "mtime": 0})


def snapshot_hash() -> str:
    import hashlib
    h = hashlib.sha256()
    for f in sorted(SNAPSHOT.glob("*.csv.gz")):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()[:16]


def load_universe(refresh: bool = False, tickers: list[str] | None = None,
                  from_snapshot: bool = False):
    """Download/cache + clean every ticker. Returns (data dict, kinds dict, reports list)."""
    s = load_settings()
    kinds = load_tickers()
    if tickers:
        kinds = {t: kinds.get(t, "stock") for t in tickers}
    data, reports = {}, []
    for t in kinds:
        if from_snapshot:
            raw = pd.read_csv(SNAPSHOT / f"{t}.csv.gz", index_col="date", parse_dates=True)
        else:
            # round to 8 significant digits so the run matches its saved snapshot exactly
            raw = get(t, s["data_start"], refresh).astype(float)
            raw = raw.map(lambda x: float(f"{x:.8g}"))
        df, rep = clean(raw, t, s["min_years_flag"])
        data[t] = df
        reports.append(rep)
    return data, kinds, reports


def synthetic(n: int = 3000, seed: int = 0, start: str = "2010-01-04") -> pd.DataFrame:
    """Random-walk candles for tests and offline dry runs (NOT real data)."""
    rng = np.random.default_rng(seed)
    ret = rng.normal(0.0003, 0.015, n)
    c = 100 * np.exp(np.cumsum(ret))
    prev = np.r_[100.0, c[:-1]]
    o = prev * np.exp(rng.normal(0, 0.006, n))
    h = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, 0.007, n)))
    l = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, 0.007, n)))
    v = rng.lognormal(15, 0.5, n)
    idx = pd.bdate_range(start, periods=n, name="date")
    return pd.DataFrame({"open": o, "high": h, "low": l, "close": c, "volume": v}, index=idx)
