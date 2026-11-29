"""Static HTML report (served by GitHub Pages from /docs).

Contents: the verdict, the results table, one chart per pattern showing its return
against the 1,000 random runs, and 3 example charts per pattern with the signal marked.
"""
from __future__ import annotations

import html
import shutil
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from .patterns import BY_KEY, PATTERNS  # noqa: E402

UP, DOWN, ACC, MUTED = "#2a9d6f", "#d1495b", "#3b6fd8", "#8a8f98"


def _pct(x, d=2):
    return "" if x is None or not np.isfinite(x) else f"{x * 100:+.{d}f}%"


def _num(x, fmt="{:.0f}"):
    return "" if x is None or (isinstance(x, float) and not np.isfinite(x)) else fmt.format(x)


def dist_chart(key, tdist, hdist, tr, ho, path, horizons):
    cols = [f"fwd_{h}" for h in horizons] + ["trade"]
    titles = [f"{h}-day" for h in horizons] + ["Trade rule"]
    fig, axes = plt.subplots(1, len(cols), figsize=(11, 2.6))
    for ax, c, t in zip(axes, cols, titles):
        hz = c.replace("fwd_", "") if c != "trade" else "trade"
        for dist, df, colr, lab in ((tdist, tr, ACC, "train"), (hdist, ho, "#e08a1e", "holdout")):
            if dist is None or df is None:
                continue
            arr = dist["random"][c] * 100
            arr = arr[np.isfinite(arr)]
            if len(arr):
                ax.hist(arr, bins=40, color=colr, alpha=0.25)
            row = df[(df.pattern == key) & (df.horizon.astype(str) == str(hz))]
            if len(row) and np.isfinite(row["mean"].iloc[0]):
                ax.axvline(row["mean"].iloc[0] * 100, color=colr, lw=2, label=f"{lab} pattern")
        ax.set_title(t, fontsize=9)
        ax.tick_params(labelsize=7)
        ax.set_yticks([])
        ax.set_xlabel("avg return after costs, %", fontsize=7)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
    axes[0].legend(fontsize=7, frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def candles(ax, df):
    x = np.arange(len(df))
    up = df["close"] >= df["open"]
    colors = np.where(up, UP, DOWN)
    ax.vlines(x, df["low"], df["high"], color=colors, lw=0.8)
    bottom = np.minimum(df["open"], df["close"])
    height = (df["close"] - df["open"]).abs().replace(0, 1e-9)
    ax.bar(x, height, bottom=bottom, color=colors, width=0.7)


def example_chart(df_t, sig_row, p, path, settings):
    t = df_t.index.get_loc(pd.Timestamp(sig_row["date"]))
    a, b = max(0, t - 30), min(len(df_t), t + 1 + settings["max_hold_days"] + 1)
    w = df_t.iloc[a:b]
    fig, ax = plt.subplots(figsize=(5.2, 2.8))
    candles(ax, w)
    i = t - a
    d = int(sig_row["direction"])
    lo, hi = w["low"].min(), w["high"].max()
    ax.axvspan(i - p.bars + 0.5, i + 0.5, color=ACC, alpha=0.15)
    ax.annotate("signal", (i, hi if d == -1 else lo), fontsize=7, color=ACC, ha="center",
                xytext=(0, 8 if d == -1 else -14), textcoords="offset points")
    if t + 1 < len(df_t):
        entry = df_t["open"].iloc[t + 1]
        stop = sig_row["stop"]
        tgt = entry + d * settings["target_multiple"] * abs(entry - stop)
        xe = np.arange(i + 1, min(len(w), i + 1 + settings["max_hold_days"]))
        if len(xe):
            ax.hlines(entry, xe[0] - 0.4, xe[-1] + 0.4, color=MUTED, lw=1, ls=":")
            ax.hlines(stop, xe[0] - 0.4, xe[-1] + 0.4, color=DOWN, lw=1, ls="--")
            ax.hlines(tgt, xe[0] - 0.4, xe[-1] + 0.4, color=UP, lw=1, ls="--")
    ax.set_title(f"{sig_row['ticker']} {pd.Timestamp(sig_row['date']).date()} "
                 f"({'bullish' if d == 1 else 'bearish'})", fontsize=8)
    ax.set_xticks([])
    ax.tick_params(labelsize=7)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def pick_examples(sig: pd.DataFrame, key: str, k=3, seed=0) -> pd.DataFrame:
    s = sig[sig["pattern"] == key]
    if len(s) <= k:
        return s
    rng = np.random.default_rng(seed)
    return s.iloc[np.sort(rng.choice(len(s), k, replace=False))]


CSS = """
:root{--bg:#fbfbfa;--fg:#1d1f23;--muted:#666b73;--line:#e3e4e6;--card:#fff;--pass:#1f7a53;--fail:#a83246;--warn:#a5671a}
@media (prefers-color-scheme: dark){:root{--bg:#141518;--fg:#e8e9eb;--muted:#9aa0a8;--line:#2c2f35;--card:#1b1d21;--pass:#5cc493;--fail:#ec7b8c;--warn:#e3a95b}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 64px}h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:36px 0 8px}h3{font-size:16px;margin:24px 0 6px}
.muted{color:var(--muted)}.banner{border:1px solid var(--line);background:var(--card);border-radius:10px;padding:14px 16px;margin:16px 0}
.tbl{overflow-x:auto;border:1px solid var(--line);border-radius:10px;background:var(--card)}table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}
th,td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}th{position:sticky;top:0;background:var(--card);font-weight:600}
td.l,th.l{text-align:left}.PASS{color:var(--pass);font-weight:700}.FAIL{color:var(--fail)}.TRAIN-OK,.flag{color:var(--warn)}
img{max-width:100%;height:auto;border:1px solid var(--line);border-radius:8px;background:#fff}.ex{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:10px}
code{font-size:13px}details{margin:6px 0}
"""


def _candle_value(tr, ho, r):
    """For horizons that passed training: does the pattern also beat random days that meet
    the SAME context rule (ctx percentile >= 90)? If not, the edge is the context filter
    (e.g. 'buy near a 20-day low'), not the candle shape."""
    hz = r.pass_horizons or r.train_pass_horizons
    if not hz:
        return ""
    out = []
    for h in hz:
        parts = []
        for lab, df in (("train", tr), ("hold", ho)):
            if df is None:
                continue
            row = df[(df.pattern == r.pattern) & (df.horizon.astype(str) == str(h))]
            if len(row) and np.isfinite(row["ctx_percentile"].iloc[0]):
                c = row["ctx_percentile"].iloc[0]
                parts.append(f"{lab} {c:.0f}th")
        ok = all(float(x.split()[1][:-2]) >= 90 for x in parts) if parts else False
        out.append(f"{h}d: {'yes' if ok else 'no'} ({', '.join(parts)})")
    return "; ".join(out)


def build_report(payload, data, tdists, hdists, out: Path, settings):
    out = Path(out)
    img = out / "img"
    if img.exists():
        shutil.rmtree(img)
    img.mkdir(parents=True)
    meta = payload["meta"]
    tr = pd.DataFrame(payload["training"])
    ho = pd.DataFrame(payload["holdout"]) if payload["holdout"] else None
    v = pd.DataFrame(payload["verdict"])
    horizons = settings["horizons"]
    n_pass = int((v.verdict == "PASS").sum())

    h = [f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
         f"<title>Candlestick Pattern Research</title><style>{CSS}</style></head><body><main>",
         "<h1>Do candlestick patterns beat random entries?</h1>",
         f"<p class=muted>Research only, not trading advice. Data through {meta['data_through']} · "
         f"{len(meta['tickers'])} tickers · code {meta['git_sha'][:7]} · generated {meta['generated_utc']}"
         f"{' · <b>SYNTHETIC DATA (dry run)</b>' if meta['synthetic'] else ''}</p>"]
    if ho is None:
        ntr = int(tr["period_pass"].sum())
        h.append(f"<div class=banner><b>Holdout not run yet.</b> These are training-period results (2010-2020) only. "
                 f"{ntr} of 45 tests pass the training bar. With 45 tests at p&lt;0.10, about "
                 f"{meta['expected_false_raw']:.1f} would look good by luck alone, so nothing here is a finding until the "
                 f"2021-today holdout (run once) confirms it.</div>")
    else:
        h.append(f"<div class=banner><b>{'Nothing passed.' if n_pass == 0 else f'{n_pass} of {len(v)} patterns passed.'}</b> "
                 "A pass needs, in both training (2010-2020) and holdout (2021-today): beating 1,000 random-entry runs after "
                 "Benjamini-Hochberg correction at a 10% false discovery rate, a positive average return after costs, and at least "
                 f"100 signals. With 45 tests, about {meta['expected_false_raw']:.1f} would clear raw p&lt;0.10 by luck.</div>")

    # verdict table
    h.append("<h2>Verdict per pattern</h2><div class=tbl><table><tr><th class=l>#</th><th class=l>Pattern</th>"
             "<th class=l>Context</th><th class=l>Verdict</th><th class=l>Training passes</th><th class=l>Holdout passes</th>"
             "<th class=l>Candle adds value?</th></tr>")
    for r in v.itertuples():
        p = BY_KEY[r.pattern]
        hp = "locked" if r.holdout_pass_horizons is None else (", ".join(f"{x}d" for x in r.holdout_pass_horizons) or "none")
        h.append(f"<tr><td class=l>{r.number}</td><td class=l>{html.escape(r.name)}</td><td class=l>{p.context}</td>"
                 f"<td class='l {r.verdict}'>{r.verdict}</td><td class=l>{', '.join(f'{x}d' for x in r.train_pass_horizons) or 'none'}</td>"
                 f"<td class=l>{hp}</td><td class=l>{_candle_value(tr, ho, r)}</td></tr>")
    h.append("</table></div>")

    # full results table
    h.append("<h2>Results table</h2><p class=muted>Average return is per trade, after costs, in the pattern's direction. "
             "Percentile = share of the 1,000 random runs the pattern beat. Adj p = Benjamini-Hochberg across the 45 tests. "
             "Ctx pct = percentile vs random days that meet the same context rule. Flags: <b>T</b> works on 2 or fewer tickers, "
             "<b>Y</b> turns negative without its best year, <b>C</b> turns negative without crash periods, <b>2x</b> negative at double costs.</p>")
    hdr = ("<tr><th class=l>Pattern</th><th>Horizon</th>" +
           "".join(f"<th>{lab} n</th><th>{lab} win</th><th>{lab} avg</th><th>{lab} pct</th><th>{lab} adj p</th><th>{lab} ctx pct</th><th class=l>{lab} flags</th>"
                   for lab in (["Train"] + (["Hold"] if ho is not None else []))) + "</tr>")
    h.append("<div class=tbl><table>" + hdr)

    def cells(df, key, hz):
        r = df[(df.pattern == key) & (df.horizon.astype(str) == str(hz))]
        if not len(r) or r["n"].iloc[0] == 0:
            return "<td>0</td>" + "<td></td>" * 6
        r = r.iloc[0]
        flags = []
        if r.get("period_pass") or (np.isfinite(r["mean"]) and r["mean"] > 0):
            if isinstance(r.get("tickers_working"), list) and len(r["tickers_working"]) <= 2 and len(r["by_ticker"]) > 2:
                flags.append("T")
            if np.isfinite(r.get("mean_ex_best_year", np.nan)) and r["mean_ex_best_year"] <= 0:
                flags.append("Y")
            if np.isfinite(r.get("mean_ex_crashes", np.nan)) and r["mean_ex_crashes"] <= 0:
                flags.append("C")
            if np.isfinite(r.get("mean_2x_cost", np.nan)) and r["mean_2x_cost"] <= 0:
                flags.append("2x")
        small = " flag" if r["n"] < settings["min_signals"] else ""
        passed = " PASS" if r.get("period_pass") else ""
        return (f"<td class='{small}'>{int(r['n'])}</td><td>{_num(r['win_rate'] * 100, '{:.0f}%')}</td><td>{_pct(r['mean'])}</td>"
                f"<td>{_num(r['percentile'])}</td><td class='{passed}'>{_num(r['adj_p'], '{:.3f}')}</td><td>{_num(r['ctx_percentile'])}</td>"
                f"<td class='l flag'>{' '.join(flags)}</td>")
    for p in PATTERNS:
        for hz in horizons + ["trade"]:
            lab = f"{hz}d" if hz != "trade" else "trade rule"
            h.append(f"<tr><td class=l>{p.number}. {html.escape(p.name)}</td><td>{lab}</td>{cells(tr, p.key, hz)}"
                     f"{cells(ho, p.key, hz) if ho is not None else ''}</tr>")
    h.append("</table></div><p class=muted>Orange n = fewer than 100 signals (too small to trust). "
             "The trade rule is shown for learning but is not one of the 45 tests.</p>")

    # per pattern sections
    h.append("<h2>Each pattern</h2>")
    tsig = tdists and next(iter(tdists.values()))["signals"]
    for i, p in enumerate(PATTERNS):
        doc = html.escape((p.shape.__doc__ or "").strip())
        h.append(f"<h3>{p.number}. {html.escape(p.name)}</h3><p class=muted>{doc}<br>Context: {p.context}.</p>")
        td = tdists.get(p.key) if tdists else None
        hd = hdists.get(p.key) if hdists else None
        if td or hd:
            fn = f"dist_{p.key}.png"
            dist_chart(p.key, td, hd, tr, ho, img / fn, horizons)
            h.append(f"<img src='img/{fn}' alt='{html.escape(p.name)} vs random distribution' loading=lazy>")
        if td is not None:
            ex = pick_examples(td["signals"], p.key, 3, seed=i)
            h.append("<div class=ex>")
            for j, (_, srow) in enumerate(ex.iterrows()):
                fn = f"ex_{p.key}_{j}.png"
                example_chart(data[srow["ticker"]], srow, p, img / fn, settings)
                h.append(f"<img src='img/{fn}' alt='example {j + 1}' loading=lazy>")
            h.append("</div><p class=muted>Shaded = the pattern's candles. Dotted = entry (next open), "
                     "red dashed = stop, green dashed = 2x target. Examples come from the training period.</p>")

    # data quality
    h.append("<h2>Data quality</h2><div class=tbl><table><tr><th class=l>Ticker</th><th class=l>From</th><th class=l>To</th>"
             "<th>Years</th><th>Bars</th><th>Dropped bad bars</th><th>Zero volume</th><th>Missing days</th></tr>")
    for q in payload["data_quality"]:
        fl = " flag" if q["short_history"] else ""
        h.append(f"<tr><td class=l>{q['ticker']}</td><td class=l>{q['first_date']}</td><td class=l>{q['last_date']}</td>"
                 f"<td class='{fl}'>{q['years']:.1f}</td><td>{q['n_bars']}</td><td>{len(q['dropped_bad_bars'])}</td>"
                 f"<td>{len(q['zero_volume_days'])}</td><td>{len(q['missing_days'])}</td></tr>")
    h.append("</table></div><p class=muted>Orange years = under 8 years of data.</p>")
    h.append("<h2>Method</h2><p>Signal at the close of day t, entry at the open of day t+1. Costs per side: "
             "0.05% ETFs, 0.10% stocks. Random baseline: for every signal, a random day from the same ticker and year, same "
             "direction, same exits, repeated 1,000 times. Training 2010-2020; holdout 2021-today, run once. "
             "Full definitions and every decision: <code>PROGRESS.md</code> in the repo.</p></main></body></html>")
    (out / "index.html").write_text("\n".join(h), encoding="utf-8")
    (out / ".nojekyll").write_text("")
