"""Export static JSON for the charting site (web/).

    python -m patternscan.web_export                   # fresh download (GitHub Actions)
    python -m patternscan.web_export --from-snapshot   # the committed data snapshot (offline)
    python -m patternscan.web_export --synthetic       # fake random-walk data (tests)

Plain English
-------------
The site is "static": plain files, no server. This script does all the maths once and writes
one small JSON file per ticker into web/data/, plus an index and the calibration scorecard.
The browser only draws what is in those files.

It READS research results (results/results.json, results/signals_*.csv, config/pass_list.json).
It never changes a pattern definition and never runs the research or the holdout. Pattern
markers come from running the frozen detectors (patterns.detect) over the price history, the
same way the daily scanner does.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from . import cones as C
from . import data as D
from .patterns import PATTERNS

WEB = D.ROOT / "web"
OUT = WEB / "data"
DISCLAIMER = "Research tool. Ranges show uncertainty, not predictions. Not trade advice."
SCHEMA_VERSION = 1


def _r(x, digits=6):
    """Round to `digits` significant digits; NaN -> None (JSON null)."""
    if x is None:
        return None
    x = float(x)
    if not math.isfinite(x):
        return None
    if x == 0:
        return 0.0
    return float(f"{x:.{digits}g}")


def _git_sha() -> str:
    import subprocess
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=D.ROOT, text=True).strip()
    except Exception:
        return "unknown"


# ------------------------------------------------------------------ research stats
def pattern_info(root: Path = D.ROOT) -> list[dict]:
    """Per pattern: verdict and trade-rule win rate / sample size per period (all tickers),
    plus per-ticker win rates from the saved signal lists. Read-only."""
    res_path = root / "results" / "results.json"
    res = json.loads(res_path.read_text()) if res_path.exists() else {}
    passed = set()
    pl = root / "config" / "pass_list.json"
    if pl.exists():
        passed = {x["pattern"] for x in json.loads(pl.read_text()).get("passed", [])}
    verdict = {v["pattern"]: v for v in res.get("verdict", [])}
    sigs = {}
    for period in ("training", "holdout"):
        f = root / "results" / f"signals_{period}.csv"
        if f.exists():
            sigs[period] = pd.read_csv(f, usecols=["pattern", "ticker", "ret_trade"])
    out = []
    for p in PATTERNS:
        info = {"key": p.key, "number": p.number, "name": p.name, "context": p.context,
                "passed": p.key in passed,
                "verdict": verdict.get(p.key, {}).get("verdict", "NOT TESTED"),
                "periods": {}}
        for period in ("training", "holdout"):
            rows = [r for r in res.get(period) or [] if r["pattern"] == p.key and str(r["horizon"]) == "trade"]
            if not rows:
                continue
            r = rows[0]
            per_t = {}
            if period in sigs:
                g = sigs[period][sigs[period]["pattern"] == p.key].dropna(subset=["ret_trade"])
                for t, gt in g.groupby("ticker"):
                    per_t[t] = {"n": int(len(gt)), "win": _r((gt["ret_trade"] > 0).mean(), 4)}
            info["periods"][period] = {"n": int(r["n"]), "win": _r(r["win_rate"], 4),
                                       "avg": _r(r["mean"], 4), "per_ticker": per_t}
        out.append(info)
    return out


# ------------------------------------------------------------------ trading-day calendar
def next_sessions(last: pd.Timestamp, n: int) -> list[str]:
    """The next n NYSE sessions after `last` (weekdays if the calendar library is missing).
    Only dates, never prices: knowing the calendar is not lookahead."""
    try:
        s = D.nyse_sessions(last + pd.Timedelta(days=1), last + pd.Timedelta(days=n * 2 + 14))
        days = list(s[:n])
    except Exception:
        days = list(pd.bdate_range(last + pd.Timedelta(days=1), periods=n))
    return [d.strftime("%Y-%m-%d") for d in days]


def drop_unfinished_bar(data: dict[str, pd.DataFrame], now: dt.datetime | None = None) -> dict[str, pd.DataFrame]:
    """Remove today's bar if the market has not closed yet (before 4:15 PM New York time).

    Yahoo returns a half-finished candle during the trading day. Drawing a cone "from the close"
    of a day that has not closed would be wrong, so the site only shows finished days.
    """
    from zoneinfo import ZoneInfo
    now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(ZoneInfo("America/New_York"))
    if now.hour * 60 + now.minute >= 16 * 60 + 15:
        return data
    today = pd.Timestamp(now.date())
    return {t: df[df.index < today] for t, df in data.items()}


# ------------------------------------------------------------------ export
def ticker_payload(t: str, kind: str, df: pd.DataFrame, ev: pd.DataFrame, pcones: list) -> dict:
    sig = C.realized_vol(df["close"].to_numpy())
    events = []
    for k, row in enumerate(ev.itertuples()):
        c = pcones[k]
        cone = None
        if c is not None:
            cone = {"src": c["src"], "n": c["n"], "q": [[round(float(v), 4) for v in qh] for qh in c["q"]]}
        events.append({"i": int(row.i), "p": row.pattern, "d": int(row.direction), "cone": cone})
    return {
        "schema": SCHEMA_VERSION,
        "ticker": t, "kind": kind,
        "t": [d.strftime("%Y-%m-%d") for d in df.index],
        "o": [_r(x) for x in df["open"]], "h": [_r(x) for x in df["high"]],
        "l": [_r(x) for x in df["low"]], "c": [_r(x) for x in df["close"]],
        "v": [_r(x, 4) for x in df["volume"]],
        "sigma": [_r(x, 5) for x in sig],
        "future": next_sessions(df.index[-1], C.CONE_DAYS),
        "events": events,
    }


def export(data: dict[str, pd.DataFrame], kinds: dict[str, str], out: Path = OUT,
           root: Path = D.ROOT, source: str = "download", data_hash: str = "") -> dict:
    out.mkdir(parents=True, exist_ok=True)
    events = {t: C.pattern_events(df) for t, df in data.items()}
    pcones = C.pattern_cones(data, events)
    tickers = []
    for t, df in data.items():
        payload = ticker_payload(t, kinds[t], df, events[t], pcones[t])
        (out / f"{t}.json").write_text(json.dumps(payload, separators=(",", ":")))
        tickers.append({"ticker": t, "kind": kinds[t], "first": payload["t"][0], "last": payload["t"][-1],
                        "n_bars": len(df), "n_events": len(payload["events"])})
    cal = C.calibration(data, kinds)
    cal["schema"] = SCHEMA_VERSION
    (out / "calibration.json").write_text(json.dumps(cal, separators=(",", ":")))
    index = {
        "schema": SCHEMA_VERSION,
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "git_sha": _git_sha(), "source": source, "data_hash": data_hash,
        "data_through": max(x["last"] for x in tickers),
        "disclaimer": DISCLAIMER,
        "tickers": tickers,
        "patterns": pattern_info(root),
        "method": {
            "vol_window": C.VOL_WINDOW, "cone_days": C.CONE_DAYS, "z68": C.Z68, "z95": C.Z95,
            "pattern_days": C.PATTERN_DAYS, "min_samples": C.MIN_SAMPLES, "quantiles": list(C.QUANTILES),
        },
    }
    (out / "index.json").write_text(json.dumps(index, separators=(",", ":"), indent=None))
    return index


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--from-snapshot", action="store_true", help="use data/snapshot (offline)")
    g.add_argument("--synthetic", action="store_true", help="fake random-walk data (tests only)")
    ap.add_argument("--refresh", action="store_true", help="force a fresh download")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    if a.synthetic:
        data = {f"FAKE{k}": D.synthetic(1500, seed=k) for k in range(3)}
        kinds = {t: "stock" for t in data}
        source, h = "synthetic", ""
    else:
        data, kinds, _ = D.load_universe(refresh=a.refresh, from_snapshot=a.from_snapshot)
        source = "snapshot" if a.from_snapshot else "download"
        h = D.snapshot_hash() if a.from_snapshot else ""
        if not a.from_snapshot:
            data = drop_unfinished_bar(data)
    idx = export(data, kinds, Path(a.out), source=source, data_hash=h)
    print(f"Wrote {len(idx['tickers'])} tickers + calibration to {a.out} (data through {idx['data_through']}).")


if __name__ == "__main__":
    main()
