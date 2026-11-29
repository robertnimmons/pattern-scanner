"""Full research run.

    python -m patternscan.run                       # training period only (2010-2020)
    python -m patternscan.run --period holdout --final   # ONE-TIME holdout run
    python -m patternscan.run --synthetic           # offline dry run on fake data

The holdout run also re-runs training, applies the PASS rule, writes
config/pass_list.json, and locks itself (results/holdout_lock.json) so it can never be
run a second time by accident.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import data as D
from . import discord
from .baseline import percentile_p, random_distribution
from .measure import (build_panel, collect_signals, context_masks, in_period,
                      signal_returns)
from .patterns import BY_KEY, PATTERNS
from .stats import benjamini_hochberg, expected_false_winners, passes

ROOT = D.ROOT
RESULTS = ROOT / "results"
LOCK = RESULTS / "holdout_lock.json"

CRASHES = [  # well-known sharp sell-offs, used only for the robustness check
    ("2011-07-22", "2011-10-04"), ("2015-08-17", "2015-09-30"), ("2018-10-01", "2018-12-24"),
    ("2020-02-19", "2020-04-30"), ("2022-01-03", "2022-10-14"), ("2025-02-19", "2025-04-30"),
]


def git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def analyse_period(name, start, end, sig_all, panel, cmasks, settings, keep_dists):
    elig = in_period(panel, start, end)
    sig = sig_all[elig[sig_all["panel_row"].to_numpy(int)]].reset_index(drop=True)
    rows, dists = [], {}
    for i, p in enumerate(PATTERNS):
        s = sig[sig["pattern"] == p.key].reset_index(drop=True)
        base = dict(period=name, pattern=p.key, number=p.number, name=p.name,
                    n_bull=int((s["direction"] == 1).sum()), n_bear=int((s["direction"] == -1).sum()))
        if len(s) == 0:
            for h in panel.horizons + ["trade"]:
                rows.append({**base, "horizon": h, "n": 0})
            continue
        seed = settings["random_seed"] + 1000 * i + (0 if name == "training" else 500)
        rd = random_distribution(s, panel, elig, settings["n_random"], seed,
                                 settings["target_multiple"])
        try:
            cd = random_distribution(s, panel, elig, settings["n_random"], seed + 7,
                                     settings["target_multiple"], context_mask=cmasks[p.key])
        except ValueError:
            cd = None
        if keep_dists:
            dists[p.key] = {"random": rd, "context": cd, "signals": s}
        for h in panel.horizons + ["trade"]:
            col = f"ret_{h}"
            x = s[col].to_numpy(float)
            ok = np.isfinite(x)
            x_ok, s_ok = x[ok], s[ok]
            mean = float(x_ok.mean()) if ok.any() else float("nan")
            key = "trade" if h == "trade" else f"fwd_{h}"
            pct, pv = percentile_p(mean, rd[key])
            cpct, cpv = percentile_p(mean, cd[key]) if cd is not None else (np.nan, np.nan)
            row = {**base, "horizon": h, "n": int(ok.sum()),
                   "win_rate": float((x_ok > 0).mean()) if ok.any() else np.nan,
                   "mean": mean, "median": float(np.median(x_ok)) if ok.any() else np.nan,
                   "random_mean": float(np.nanmean(rd[key])), "percentile": pct, "p": pv,
                   "ctx_percentile": cpct, "ctx_p": cpv,
                   "mean_2x_cost": float((x_ok - s_ok["cost2"].to_numpy()).mean()) if ok.any() else np.nan}
            # robustness: tickers
            by_t = {}
            for t, g in s_ok.groupby("ticker"):
                m_t = float(g[col].mean())
                tp = (percentile_p(m_t, rd["per_ticker"][t][key])[0]
                      if h != "trade" and t in rd["per_ticker"] else np.nan)
                by_t[t] = {"n": int(len(g)), "mean": m_t, "percentile": tp}
            row["by_ticker"] = by_t
            row["tickers_working"] = sorted(t for t, v in by_t.items()
                                            if v["mean"] > 0 and (np.isnan(v["percentile"]) or v["percentile"] >= 90))
            contrib = s_ok.groupby("ticker")[col].sum().sort_values(ascending=False)
            row["mean_ex_best_ticker"] = (float(s_ok[s_ok["ticker"] != contrib.index[0]][col].mean())
                                          if len(contrib) > 1 else np.nan)
            ycon = s_ok.groupby("year")[col].sum().sort_values(ascending=False)
            row["best_year"] = int(ycon.index[0]) if len(ycon) else None
            row["mean_ex_best_year"] = (float(s_ok[s_ok["year"] != ycon.index[0]][col].mean())
                                        if len(ycon) > 1 else np.nan)
            dts = pd.to_datetime(s_ok["date"])
            in_crash = np.zeros(len(s_ok), bool)
            for a, b in CRASHES:
                in_crash |= ((dts >= a) & (dts <= b)).to_numpy()
            row["n_in_crashes"] = int(in_crash.sum())
            row["mean_ex_crashes"] = float(x_ok[~in_crash].mean()) if (~in_crash).any() else np.nan
            row["by_year"] = {int(y): float(v) for y, v in s_ok.groupby("year")[col].mean().items()}
            rows.append(row)
        print(f"  [{name}] {p.number:>2} {p.name}: {len(s)} signals", flush=True)
    df = pd.DataFrame(rows)
    test = df["horizon"] != "trade"
    df["adj_p"] = np.nan
    df.loc[test, "adj_p"] = benjamini_hochberg(df.loc[test, "p"].to_numpy(float))
    q, mn = settings["fdr_q"], settings["min_signals"]
    df["period_pass"] = [passes(int(r.n), r.mean if "mean" in df else np.nan, r.adj_p, mn, q)
                         if r.horizon != "trade" else False for r in df.itertuples()]
    df["survives_2x_cost"] = [bool(r.period_pass and r.mean_2x_cost > 0) for r in df.itertuples()]
    return df, dists, sig


def combine(train: pd.DataFrame, hold: pd.DataFrame | None) -> pd.DataFrame:
    """Pattern-level verdict: PASS if the same horizon passes in both periods."""
    out = []
    for p in PATTERNS:
        t = train[(train.pattern == p.key) & (train.horizon != "trade")]
        h = hold[(hold.pattern == p.key) & (hold.horizon != "trade")] if hold is not None else None
        passed_h = []
        for hz in t["horizon"]:
            tp = bool(t[t.horizon == hz]["period_pass"].iloc[0])
            hp = bool(h[h.horizon == hz]["period_pass"].iloc[0]) if h is not None else False
            if tp and hp:
                passed_h.append(int(hz))
        verdict = "PASS" if passed_h else ("FAIL" if hold is not None else
                                           ("TRAIN-OK" if t["period_pass"].any() else "FAIL"))
        out.append({"pattern": p.key, "number": p.number, "name": p.name, "verdict": verdict,
                    "pass_horizons": passed_h,
                    "train_pass_horizons": [int(x) for x in t[t.period_pass]["horizon"]],
                    "holdout_pass_horizons": ([int(x) for x in h[h.period_pass]["horizon"]]
                                              if h is not None else None)})
    return pd.DataFrame(out)


def _jsonable(df: pd.DataFrame):
    return json.loads(df.to_json(orient="records", default_handler=str))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", choices=["training", "holdout"], default="training")
    ap.add_argument("--final", action="store_true", help="required for the one-time holdout run")
    ap.add_argument("--synthetic", action="store_true", help="offline dry run on fake data")
    ap.add_argument("--refresh", action="store_true", help="force re-download")
    ap.add_argument("--tickers", nargs="*", help="override config/tickers.json (dry runs)")
    ap.add_argument("--n-random", type=int, help="override draws (dry runs only)")
    ap.add_argument("--no-post", action="store_true")
    ap.add_argument("--from-snapshot", action="store_true",
                    help="re-run on the exact data saved by the last real run (data/snapshot)")
    a = ap.parse_args(argv)
    settings = D.load_settings()
    if a.n_random:
        settings["n_random"] = a.n_random
    out_dir = RESULTS / ("synthetic" if a.synthetic else "")
    out_dir.mkdir(parents=True, exist_ok=True)

    if a.period == "holdout" and not a.synthetic:
        if not a.final:
            sys.exit("Refusing: the holdout runs ONCE. Re-run with --final when ALL code is final.")
        if LOCK.exists():
            sys.exit(f"Refusing: the holdout was already run ({LOCK.read_text().strip()}).")

    # ---------------- data
    if a.synthetic:
        names = a.tickers or ["SYN1", "SYN2", "SYN3"]
        data = {t: D.synthetic(4200, seed=i, start="2010-01-04") for i, t in enumerate(names)}
        kinds = {t: ("etf" if i == 0 else "stock") for i, t in enumerate(names)}
        reports = []
        for t in names:
            data[t], rep = D.clean(data[t], t, settings["min_years_flag"], check_calendar=False)
            reports.append(rep)
    else:
        data, kinds, reports = D.load_universe(a.refresh, a.tickers, from_snapshot=a.from_snapshot)
        if not a.from_snapshot:
            D.save_snapshot(data)
    print("Data quality:")
    for rep in reports:
        print("  " + rep.summary())
    (out_dir / "data_quality.json").write_text(json.dumps([r.__dict__ for r in reports], indent=1))

    # ---------------- signals
    panel = build_panel(data, kinds, settings)
    sig = signal_returns(collect_signals(data, panel, settings), panel, settings)
    cmasks = context_masks(data)
    today = panel.rows["date"].max().strftime("%Y-%m-%d")

    train, tdists, tsig = analyse_period("training", settings["training_start"], settings["training_end"],
                                         sig, panel, cmasks, settings, keep_dists=True)
    hold = hdists = hsig = None
    if a.period == "holdout":
        if not a.synthetic:
            LOCK.write_text(json.dumps({"run_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                                        "git_sha": git_sha(), "data_through": today}))
        hold, hdists, hsig = analyse_period("holdout", settings["holdout_start"], None,
                                            sig, panel, cmasks, settings, keep_dists=True)
    verdict = combine(train, hold)

    # ---------------- save
    meta = {"generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "git_sha": git_sha(), "synthetic": a.synthetic, "data_through": today,
            "tickers": kinds, "data_hash": ("synthetic" if a.synthetic else D.snapshot_hash()),
            "settings": settings, "holdout_run": hold is not None,
            "n_tests": int((train.horizon != "trade").sum()),
            "expected_false_raw": expected_false_winners(int((train.horizon != "trade").sum()),
                                                         settings["fdr_q"])}
    payload = {"meta": meta, "verdict": _jsonable(verdict), "training": _jsonable(train),
               "holdout": _jsonable(hold) if hold is not None else None,
               "data_quality": [r.__dict__ for r in reports]}
    (out_dir / "results.json").write_text(json.dumps(payload, indent=1, default=str))
    flat_cols = ["period", "number", "name", "horizon", "n", "n_bull", "n_bear", "win_rate", "mean",
                 "random_mean", "percentile", "p", "adj_p", "ctx_percentile", "period_pass",
                 "mean_2x_cost", "mean_ex_best_ticker", "mean_ex_best_year", "mean_ex_crashes"]
    allp = pd.concat([train] + ([hold] if hold is not None else []))
    allp.reindex(columns=flat_cols).to_csv(out_dir / "results_table.csv", index=False)
    tsig.to_csv(out_dir / "signals_training.csv", index=False)
    if hsig is not None:
        hsig.to_csv(out_dir / "signals_holdout.csv", index=False)
    if hold is not None and not a.synthetic:
        passed = [{"pattern": r.pattern, "horizons": r.pass_horizons} for r in verdict.itertuples()
                  if r.verdict == "PASS"]
        (ROOT / "config" / "pass_list.json").write_text(json.dumps(
            {"_comment": "Written by the one-time holdout run.", "generated_utc": meta["generated_utc"],
             "git_sha": meta["git_sha"], "passed": passed}, indent=1))

    # ---------------- report
    from .report import build_report
    docs = ROOT / ("docs" if not a.synthetic else "results/synthetic/site")
    build_report(payload, data, tdists, hdists, docs, settings)
    print(f"Report written to {docs / 'index.html'}")

    # ---------------- summary + discord
    msg = summary_text(payload, settings)
    print("\n" + msg)
    if not a.no_post:
        if a.synthetic:
            import os
            os.environ["DISCORD_STUB"] = "1"
        discord.post(msg)
    return payload


def _top3(df, settings):
    """Best 3 tests: enough signals first, then lowest adjusted p, then highest average."""
    t = df[(df.horizon != "trade") & (df.n > 0)].copy()
    t["big"] = t["n"] >= settings["min_signals"]
    return t.sort_values(["big", "adj_p", "mean"], ascending=[False, True, False]).head(3)


def summary_text(payload, settings) -> str:
    v = pd.DataFrame(payload["verdict"])
    meta = payload["meta"]
    n_pass = int((v.verdict == "PASS").sum())
    lines = [f"Pattern research run ({meta['data_through']}){' [SYNTHETIC DATA]' if meta['synthetic'] else ''}",
             f"Tested {len(v)} patterns x 3 horizons on {len(meta['tickers'])} tickers."]
    if payload["holdout"] is None:
        tr = pd.DataFrame(payload["training"])
        ok = int(tr["period_pass"].sum())
        lines.append(f"Training only (2010-2020). Holdout still locked. "
                     f"{ok} of 45 tests pass training; ~{meta['expected_false_raw']:.1f} would look good by luck at raw p<0.10.")
        top = _top3(tr, settings)
        lines.append("Best training tests (not a pass yet):")
    else:
        lines.append(f"PASSED both periods: {n_pass} of {len(v)}" + (" - NOTHING PASSED." if n_pass == 0 else "."))
        ho = pd.DataFrame(payload["holdout"])
        top = _top3(ho, settings)
        lines.append("Top 3 by holdout result:")
    for r in top.itertuples():
        lines.append(f"- {r.name} {r.horizon}d: {r.mean * 100:+.2f}% avg after costs, "
                     f"n={r.n}, beat {r.percentile:.0f}% of random runs, adj p={r.adj_p:.2f}")
    lines.append(f"Report: {settings['report_url']}")
    return "\n".join(lines)


if __name__ == "__main__":
    main()
