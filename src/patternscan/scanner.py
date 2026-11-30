"""Daily scanner and monthly follow-up.

    python -m patternscan.scanner daily      # weekdays after the close (GitHub Actions)
    python -m patternscan.scanner monthly    # 1st of each month

Plain English
-------------
The daily scanner only looks for patterns listed in config/pass_list.json, which is
written ONLY by the one-time holdout run. If nothing passed, the list is empty and the
scanner posts nothing. A failed pattern can never produce a post.

Every posted signal is appended to results/live_signals.csv. Once a month we replay those
signals with the same trade rule and compare the real outcome with the backtest, which
is the honest way to see whether the research still holds up. The monthly post also carries
the latest calibration numbers of the chart site's volatility cone (see cones.py).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import data as D
from . import discord
from .measure import trade_rule
from .patterns import BY_KEY, context_frame, detect

ET = ZoneInfo("America/New_York")
LOG = D.ROOT / "results" / "live_signals.csv"
LOG_COLS = ["date", "ticker", "pattern", "direction", "close", "stop", "target_est",
            "hist_win_rate", "hist_n", "hist_avg", "horizons", "posted"]


def load_pass_list() -> list[dict]:
    return json.loads((D.ROOT / "config" / "pass_list.json").read_text()).get("passed", [])


def history_stats(pattern: str) -> dict:
    """Trade-rule win rate, sample size and avg after costs, both periods combined."""
    path = D.ROOT / "results" / "results.json"
    if not path.exists():
        return {"win": np.nan, "n": 0, "avg": np.nan}
    res = json.loads(path.read_text())
    rows = [r for part in ("training", "holdout") for r in (res.get(part) or [])
            if r["pattern"] == pattern and str(r["horizon"]) == "trade" and r.get("n")]
    n = sum(r["n"] for r in rows)
    if n == 0:
        return {"win": np.nan, "n": 0, "avg": np.nan}
    win = sum(r["win_rate"] * r["n"] for r in rows) / n
    avg = sum(r["mean"] * r["n"] for r in rows) / n
    return {"win": win, "n": n, "avg": avg}


def is_session(day: dt.date) -> bool:
    return len(D.nyse_sessions(day, day)) == 1


def read_log() -> pd.DataFrame:
    if LOG.exists():
        return pd.read_csv(LOG, dtype={"date": str})
    return pd.DataFrame(columns=LOG_COLS)


def format_signal(r: dict) -> str:
    arrow = "UP" if r["direction"] == 1 else "DOWN"
    side = "bullish" if r["direction"] == 1 else "bearish"
    win = "n/a" if not np.isfinite(r["hist_win_rate"]) else f"{r['hist_win_rate'] * 100:.0f}%"
    return (f"**{r['ticker']}** {arrow} {BY_KEY[r['pattern']].name} ({side}), close {r['date']}\n"
            f"Stop {r['stop']:.2f} | Target 2x stop from tomorrow's open (~{r['target_est']:.2f} from today's close)\n"
            f"History: trade rule won {win} of {r['hist_n']} signals")


def daily(force: bool = False) -> int:
    now = dt.datetime.now(ET)
    today = now.date()
    if not force:
        if not is_session(today):
            print(f"{today}: market closed (weekend/holiday). Nothing to do.")
            return 0
        if not (16 * 60 + 15 <= now.hour * 60 + now.minute <= 21 * 60):
            print(f"{now:%H:%M} ET is outside the after-close window. Nothing to do.")
            return 0
    passed = load_pass_list()
    if not passed:
        print("No pattern has PASSED. Posting nothing (by design).")
        return 0
    s = D.load_settings()
    buf = s["stop_buffer"]
    log = read_log()
    new = []
    for t in D.load_tickers():
        df, _ = D.clean(D.get(t, s["data_start"], refresh=True), t, check_calendar=False)
        if df.index[-1].date() != today and not force:
            print(f"{t}: no bar for {today} yet, skipped")
            continue
        ctx = context_frame(df)
        for item in passed:
            key = item["pattern"]
            det = detect(df, BY_KEY[key], ctx).iloc[-1]
            d = int(det["direction"])
            if d == 0:
                continue
            date = df.index[-1].strftime("%Y-%m-%d")
            dup = ((log["date"] == date) & (log["ticker"] == t) & (log["pattern"] == key)).any()
            if dup:
                continue
            close = float(df["close"].iloc[-1])
            stop = det["stop_raw"] * (1 - buf) if d == 1 else det["stop_raw"] * (1 + buf)
            hs = history_stats(key)
            new.append({"date": date, "ticker": t, "pattern": key, "direction": d, "close": close,
                        "stop": stop, "target_est": close + d * s["target_multiple"] * abs(close - stop),
                        "hist_win_rate": hs["win"], "hist_n": hs["n"], "hist_avg": hs["avg"],
                        "horizons": ",".join(str(h) for h in item.get("horizons", [])), "posted": ""})
    if not new:
        print("No new signals from PASS patterns today.")
        return 0
    for r in new:
        r["posted"] = discord.post(format_signal(r))
    log = pd.concat([log, pd.DataFrame(new)], ignore_index=True)
    LOG.parent.mkdir(exist_ok=True)
    log.to_csv(LOG, index=False)
    print(f"Posted {len(new)} signal(s).")
    return len(new)


def calibration_text() -> str:
    """Latest volatility-cone calibration numbers (see cones.py), for the monthly post."""
    from . import cones
    try:
        data, kinds, _ = D.load_universe()
        return cones.calibration_message(cones.calibration(data, kinds))
    except Exception as e:  # never let the chart scorecard block the signal review
        return f"Volatility-cone calibration unavailable this month ({type(e).__name__})."


def monthly() -> str | None:
    cal = calibration_text()
    review = signal_review()
    msg = "\n\n".join(x for x in (review, cal) if x)
    discord.post(msg)
    return msg


def signal_review() -> str | None:
    log = read_log()
    if log.empty:
        print("No live signals logged yet. Nothing to review.")
        return "Live signals: none logged (no pattern passed the research test, so the scanner posts nothing)."
    s = D.load_settings()
    kinds = D.load_tickers()
    H = s["max_hold_days"]
    out = []
    for t, g in log.groupby("ticker"):
        df, _ = D.clean(D.get(t, s["data_start"]), t, check_calendar=False)
        idx = {d.strftime("%Y-%m-%d"): i for i, d in enumerate(df.index)}
        for r in g.itertuples():
            i = idx.get(r.date)
            if i is None or i + H >= len(df):
                continue  # not finished yet
            entry = df["open"].iloc[i + 1]
            win = df.iloc[i + 1:i + 1 + H]
            path = (win[["open", "high", "low", "close"]].to_numpy() / entry - 1)[None]
            sp = (entry - r.stop) / entry if r.direction == 1 else (r.stop - entry) / entry
            ret = trade_rule(path, np.array([r.direction]), np.array([sp]), s["target_multiple"])[0]
            ret -= 2 * s["cost_per_side"][kinds.get(t, "stock")]
            out.append({"pattern": r.pattern, "ret": ret, "hist_win": r.hist_win_rate, "hist_avg": r.hist_avg})
    if not out:
        print("No logged signal has finished its 10-day window yet.")
        return "Live signals: none has finished its 10-day window yet."
    o = pd.DataFrame(out)
    lines = [f"Monthly check of live signals ({dt.date.today():%Y-%m}), trade rule after costs:"]
    for k, g in o.groupby("pattern"):
        live = g["ret"].dropna()
        lines.append(f"- {BY_KEY[k].name}: {len(live)} done, won {(live > 0).mean() * 100:.0f}% "
                     f"(backtest {g['hist_win'].iloc[0] * 100:.0f}%), avg {live.mean() * 100:+.2f}% "
                     f"(backtest {g['hist_avg'].iloc[0] * 100:+.2f}%)")
    if len(o) < 30:
        lines.append(f"Only {len(o)} finished signals so far: too few to judge.")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["daily", "monthly"])
    ap.add_argument("--force", action="store_true", help="skip the calendar/time checks (testing)")
    a = ap.parse_args(argv)
    if a.mode == "daily":
        daily(a.force)
    else:
        monthly()


if __name__ == "__main__":
    sys.exit(main())
