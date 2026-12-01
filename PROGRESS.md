# PROGRESS

Decision log and frozen definitions. Newest log entries at the bottom.

## Frozen pattern definitions (committed 2026-11-28, before any test was run)

Notation: day t is the day the pattern finishes; t-1 is the day before. body = |close - open|,
range = high - low, upper wick = high - max(open, close), lower wick = min(open, close) - low.
"Long" candle = body >= 60% of range. Green = close > open, red = close < open.

**Context rules** (each pattern uses exactly one, fixed now):

- **Reversal context**: a bullish signal only counts if the lowest low of the pattern's candles
  is within 0.5 x ATR14 of the 20-day low; a bearish signal only if the highest high of the
  pattern's candles is within 0.5 x ATR14 of the 20-day high.
- **Trend context**: a bullish signal only counts if close > 50-day SMA and the SMA is rising
  (SMA50[t] > SMA50[t-5]); a bearish signal only if close < 50-day SMA and it is falling.

**Stop** (for the trade rule): just beyond the pattern: lowest low of the pattern's candles
minus 0.1% (bullish), or highest high plus 0.1% (bearish). Target = 2x the stop distance from
the entry. Exit after 10 trading days if neither is hit.

| # | Pattern | Direction | Candles | Context | Exact definition |
|---|---|---|---|---|---|
| 1 | Bullish engulfing | bull | 2 | reversal (near 20-day low) | t-1 red; t green; open[t] <= close[t-1]; close[t] >= open[t-1]; body[t] > body[t-1] |
| 2 | Bearish engulfing | bear | 2 | reversal (near 20-day high) | mirror of #1 |
| 3 | Hammer | bull | 1 | reversal (near 20-day low) | range > 0; lower wick >= 2x body; lower wick >= 60% of range; upper wick <= 10% of range |
| 4 | Shooting star | bear | 1 | reversal (near 20-day high) | mirror of #3 (long upper wick) |
| 5 | Doji after 5+ day move | bull after a down run, bear after an up run | 1 | reversal | body <= 10% of range, after 5 straight closes in one direction (close[t-1] > close[t-2] > ... > close[t-6], or mirror) |
| 6 | Morning star | bull | 3 | reversal (near 20-day low) | t-2 long red; t-1 body <= 30% of t-2 body and min(open,close)[t-1] < close[t-2]; t green and close[t] > midpoint of t-2 body |
| 7 | Evening star | bear | 3 | reversal (near 20-day high) | mirror of #6 |
| 8 | Bullish harami | bull | 2 | reversal (near 20-day low) | t-1 long red; t green; t body inside t-1 body (open[t] >= close[t-1], close[t] <= open[t-1]); body[t] <= 50% of body[t-1] |
| 9 | Bearish harami | bear | 2 | reversal (near 20-day high) | mirror of #8 |
| 10 | Piercing line | bull | 2 | reversal (near 20-day low) | t-1 long red; t green; open[t] < close[t-1]; close[t] > midpoint of t-1 body; close[t] < open[t-1] |
| 11 | Dark cloud cover | bear | 2 | reversal (near 20-day high) | mirror of #10 |
| 12 | Three white soldiers / black crows | both | 3 | trend | 3 green candles, each body >= 50% of range, each close > previous close, each open within the previous body (open between prior open and prior close). Crows = mirror |
| 13 | Inside bar breakout | direction of the break | 2 | trend | high[t-1] < high[t-2] and low[t-1] > low[t-2]; close[t] > high[t-1] (bull) or close[t] < low[t-1] (bear) |
| 14 | 20-day high breakout on volume | bull | 1 | trend (uptrend) | close[t] > highest high of t-20..t-1; volume[t] >= 1.5 x average volume of t-20..t-1 |
| 15 | Pullback to rising 8-day EMA | bull | 1 | trend (uptrend) | EMA8[t] > EMA8[t-3]; close[t-1] > EMA8[t-1]; low[t] <= EMA8[t]; close[t] > EMA8[t] |

## Decision log

### 2026-11-28 — project set-up
- **Repo**: robertnimmons/pattern-scanner (robbie: "just use the existing pattern-scanner repo").
  It was empty, so the first branch pushed becomes the default branch.
- **Data runs in GitHub Actions**, not on Claude's cloud machine, because Yahoo Finance is blocked
  from there. Actions runners can reach Yahoo, and the daily scanner has to live there anyway.
- **Tickers** (robbie): SPY, QQQ, IWM, NVDA, TSLA, AMZN, META, AAPL, MSFT, GOOGL, AMD, NFLX, AVGO,
  MU, COIN, HOOD, INTC. IWM is an ETF, so it gets the ETF cost of 0.05% per side (the spec named
  SPY/QQQ; IWM is just as liquid). COIN (2021) and HOOD (2021) have no training-period data, so they
  can only appear in the holdout, and are flagged as < 8 years.
- **Context choice per pattern**: the single-day and two/three-day reversal shapes (1-11) use the
  reversal context, because they are meant to mark turning points. Patterns 12-15 are momentum /
  continuation ideas, so they use the trend context.
- **"Near" the 20-day low/high = within half an ATR14**, not a fixed %, so the rule means the same
  thing on a calm ETF and a volatile stock.
- **Doji direction**: a doji is a reversal signal, so after 5 up closes it is bearish, after 5 down
  closes bullish. "5+ day move" = 5 consecutive closes in one direction.
- **Stop buffer** = 0.1% beyond the pattern's low/high ("just beyond").
- **PASS also requires a positive average return after costs.** Reason: random entries pay the same
  costs, so "beats random" alone is unaffected by costs; without this, a pattern that loses money
  but loses less than random could pass. This makes the double-cost check meaningful.
- **Which test counts**: the 45 tests are pattern x horizon (1, 5, 10 days) on forward returns.
  A pattern passes if at least one horizon passes in both periods (the same horizon). The 2x-stop
  trade rule is reported next to it and compared with random too, but is not one of the 45.
- **Random baseline**: same ticker, same calendar year, same direction, same number of trades, same
  exits (same horizons; for the trade rule, the same stop distance as a % of entry). Repeat 1,000
  times. p-value = (1 + draws whose mean >= the pattern's mean) / 1,001. Random days do NOT have to
  satisfy the context rule, so a pattern that "passes" may be riding its context (e.g. uptrend)
  rather than its candle shape; the report also shows a context-only baseline to check this.
- **Period edges**: a training signal only counts if its 10-day exit is also inside 2010-2020
  (no leaking into 2021). Same for the holdout ending today.
- **Gaps through the stop**: if the next day's open is already beyond the stop, the trade-rule
  trade is skipped (you would not enter a trade that is already stopped out). It still counts in
  the forward-return tests. If stop and target are both touched on the same day, assume the stop
  hit first (conservative).
- **Bad bars**: bars with high < low, non-positive prices, or missing values are dropped and
  reported. Zero-volume bars are kept but reported (they only matter for pattern 14). Missing
  trading days are checked against the NYSE calendar and reported.

### 2026-11-28 — random baseline uses a circular time-shift, not independent days
- **What**: within each ticker x year x direction, every draw slides all of the pattern's signals
  by the same random number of eligible trading days (wrapping around inside the year).
- **Why**: patterns often fire on several days in a row, so their trades overlap and win or lose
  together. Independent random days don't clump, which makes the random spread too narrow and the
  pattern look better than it is. Checked on fake random-walk data (no real edge exists), 200
  repeats of clumped random "signals": independent draws called 15% of them significant at 5% and
  19.5% at 10%; the time-shift version 6% and 9.5% (about right). Locked in by
  `tests/test_measure_stats.py::test_clumped_random_signals_are_not_significant`.
- This was decided on synthetic data only, before any real-data result existed.

### 2026-11-28 — dry run on synthetic data only
- Ran the full pipeline on random-walk data to check plumbing, timing (~30 s for 17 tickers) and the
  report. No real data has been analysed yet; Yahoo is blocked from Claude's cloud machine, so the
  first real run is the `research-run` GitHub Action (training only).

### 2026-11-29 — first real training run (2010-2020), GitHub Actions run 46204763284
- **Data**: 17 tickers through 2026-11-27. No bad bars dropped, no missing NYSE days, one
  zero-volume day (AMD). Under 8 years: COIN (5.6 y) and HOOD (5.3 y), both start in 2021,
  so they contribute nothing to training. TSLA starts 2010-06, META 2012-05.
- **Result**: 3 of 45 tests clear the training bar, all bullish reversal patterns:
  bullish engulfing 10d (+1.77% avg after costs vs +0.59% random, n=255, adj p 0.075) and
  bullish harami 5d (+0.96% vs +0.18%, n=302, adj p 0.075) and 10d (+1.77% vs +0.63%, adj p 0.075).
  Nothing bearish and nothing trend/breakout passes. Inside-bar breakout, 20-day breakout and
  the 8-EMA pullback did WORSE than random entries on the same names and years.
- **Luck check**: 5 tests had raw p < 0.10, where ~4.5 are expected by luck alone. So the raw
  count is about what chance would give; BH keeps 3 because their p-values are very small
  (0.003-0.005), but all 3 sit right at the 0.075 edge.
- **Is the candle doing the work?** Against random days that meet the same context rule
  (near a 20-day low), the 3 survivors are only at the 81st-86th percentile. So most of the edge
  looks like "buy near a 20-day low in a bull market", not the candle shape. Added a
  "Candle adds value?" column to the report (report-only, the PASS rule is unchanged).
- **Robustness (training)**: all 3 survive double costs, dropping the best ticker, dropping the best
  year and dropping crash periods. Per-ticker samples are small (10-32 signals each), so per-ticker
  results are noise-level; 4-8 of 15 tickers individually clear the 90th percentile.
- **Not done yet**: the holdout. It needs robbie's go-ahead because it can only be run once.

### 2026-11-29 — save a data snapshot with every run
- **Found**: re-running training on a fresh download (same end date) changed bullish engulfing from
  255 to 258 signals and its adjusted p from 0.075 to 0.090. Yahoo recomputes adjusted prices on each
  download, so candles sitting exactly on a rule's edge can flip.
- **Decision**: prices are rounded to 8 significant digits and saved to `data/snapshot/` (committed),
  with a hash in `results.json`. `--from-snapshot` reproduces a published run exactly.
- **What it tells us**: the 3 training survivors are fragile. Tiny data changes move them across
  most of the distance to the 0.10 line.

### 2026-11-29 — reproducible training numbers (run on commit d3e13b3, data snapshot b73f52b7f14d97c0)
These are the numbers of record for training; earlier runs are superseded (tiny data differences).
| Test | n | Avg after costs | Random avg | Percentile | Adj p | Same-context pct | At 2x costs |
|---|---|---|---|---|---|---|---|
| Bullish engulfing 10d | 258 | +1.73% | +0.59% | 99.5 | 0.090 | 78.5 | +1.55% |
| Bullish harami 5d | 303 | +1.00% | +0.19% | 99.6 | 0.090 | 86.9 | +0.82% |
| Bullish harami 10d | 303 | +1.84% | +0.65% | 99.9 | 0.090 | 89.6 | +1.67% |
5 tests had raw p < 0.10 (4.5 expected by luck). Everything else fails training.

### 2026-11-29 — holdout on hold
- robbie chose to review the code before the one-time holdout run. Nothing runs until robbie says go.

### 2026-11-29 — ONE-TIME HOLDOUT RUN: nothing passed
- robbie: "Run it". Ran via `research-run` (period=holdout, FINAL) on commit 0e74dd7, data through
  2026-11-27, snapshot bdd47ff8a32febb0. Lock written to `results/holdout_lock.json`.
- **Verdict: 0 of 15 patterns PASS.** `config/pass_list.json` is empty, so the daily scanner posts
  nothing (by design).
- Training (re-computed in the same run on the fresh download): the same 3 tests passed, now at
  adj p 0.045 (was 0.090 on the earlier download), which again shows how fragile they are.
- Holdout for those 3: bullish engulfing 10d -0.06% vs random +0.09% (42nd pct); bullish harami
  5d +0.23% vs +0.00% (68th), 10d +0.77% vs +0.21% (78th). None significant.
- Across all 45 holdout tests: best adj p 0.63; 4 raw p < 0.10 vs 4.5 expected by luck.
- Breakout/momentum patterns (13, 14, 15) were at or below random in both periods.
- Per the rules, the holdout cannot be re-run. Any new idea needs a new holdout (e.g. future data
  collected from today, or a different market) and a new PROGRESS entry before it is tested.

### 2026-11-30 — interactive charting site with uncertainty cones (research only)
robbie asked for a simple TradingView-style site with honest ranges. Decisions:
- **Reads only.** `web_export.py` reads results.json, signals_*.csv and pass_list.json and runs the
  frozen detectors (`patterns.detect`) to place markers, like the daily scanner. No pattern
  definition changed, the research and the holdout were not re-run.
- **Stack.** Static site in `web/`, TradingView Lightweight Charts **v5.2.1 vendored** (pinned, with
  its LICENSE and NOTICE; every page credits TradingView with a link and the chart keeps the TV
  logo, as the license asks). Generated JSON (`web/data/`) is NOT committed (it would bloat git every
  day); the `site` workflow builds it from fresh prices (falls back to the snapshot) and deploys
  GitHub Pages: `/` = research report (docs/), `/chart/` = the charting site. `daily-scan` calls
  `site` after each close.
- **Volatility cone.** sigma = sample sd of the last 20 daily log returns ending at the start day;
  band = close x exp(+/- z sigma sqrt(h)), zero drift, z = 0.9945 (68%) and 1.9600 (95%), h = 1..20.
  Zero drift because any drift guess would be a direction call. No centre line is drawn.
- **"Only data before its start date"** is read as: prices up to and including the start day's
  close (the anchor itself is that close, which is known at that moment). Nothing later.
- **Pattern cone.** Same pattern AND same direction; only earlier signals whose full 10-day outcome
  was known by the start day's close; raw close-to-close moves from the signal day's close (not the
  research's next-open entry, and before costs) because the cone is drawn from that close.
  <30 on the ticker -> pool all tickers with the same date cut; still <30 -> hidden. 10 days long
  (the research's max hold). The 50th percentile is a faint dotted edge between two shaded bands,
  not a line on its own.
- **Markers** are plain circles, never arrows. Grey + "failed test" for FAIL (currently all 15).
  The info box shows the research's trade-rule win rate and n for 2010-2020 and 2021-today (all
  tickers) and for this ticker. Note: in replay, the verdict and win rates come from the full
  research, i.e. from after the replay date. They describe the test, not the cone, and are labelled.
- **Calibration** uses every start day with a sigma, horizons 5/10/20, per ticker and pooled, plus
  rolling 1-year hit rates. "Jump" = a one-day move > 4 sigma inside the window (proxy for earnings
  gaps and news; there is no free earnings calendar). Volatility terciles use each ticker's whole
  history: a diagnostic only, never used to draw a cone.
- **Monthly Discord post** now always includes the calibration numbers, even with no live signals.
- **Tests (19 new, 110 total)**: hand-calculated sigma and bands, z values, calibration on ideal
  lognormal data, cones unchanged after scrambling all later prices (3 cut dates, 3 tickers,
  pooled), pattern-cone sample counts, JSON schemas (and a bad file is rejected), the JS cone maths
  equals the Python under Node, disclaimer/attribution on every page, no arrow markers in the code,
  monthly post content.

**Found (data through 2026-11-27, 17 tickers, ~65,000 windows per horizon):**
| | 5d | 10d | 20d |
|---|---|---|---|
| 68% band held | 68.0% | 67.1% | 65.8% |
| 95% band held | 91.8% | 91.6% | 90.8% |
- 68% is about right on average; **95% is too narrow** (fat tails). ETFs 93.8% vs stocks 91.0% (10d).
- After calm periods the 10d bands held only 56% / 85%; after jumpy ones 78% / 97%: the two errors
  partly cancel in the average. Windows with a >4 sigma day are 8.5% of windows but 45% of 95% misses.
- Worst month: Feb 2020 (10d 95% band held 68%). Misses are roughly balanced: 44% below, 56% above.
- Windows overlap heavily, so the effective sample is far smaller than the count.

**Phone load check** (Pixel 5 emulation, 9 Mbps / 60 ms network, 4x CPU slowdown, gzip like GitHub
Pages): first page ~1.0 s; switching through all 17 tickers 0.23-0.58 s each (~150 KB gzipped per
ticker); calibration page 0.4 s.

### 2026-11-30 — site goes live; hide the unfinished day
- PR #1 merged (robbie chose "Merge PR #1 now"); the `site` workflow deployed Pages:
  report at /pattern-scanner/, charts at /pattern-scanner/chart/.
- **Found**: the first deploy ran at 12:20 PM New York time, so Yahoo's half-finished candle for
  today was shown and the cones were drawn "from the close" of a day that had not closed.
- **Fix**: `web_export` drops today's bar when it runs before 4:15 PM New York time (fresh
  downloads only). The after-close rebuild is unaffected.

### 2026-12-01 — the after-close rebuild did not fire on Mon 2026-11-30
- **Found**: no scheduled run of `daily-scan` at all (neither 20:35 nor 21:35 UTC). Workflows are
  active, the file is on the default branch, so this looks like GitHub dropping/delaying a scheduled
  run (it documents that schedules can be delayed or skipped under load; new schedules sometimes
  take a day to register). Triggered `daily-scan` by hand: scan + site deploy succeeded, site now
  shows data through 2026-11-30.
- **Fix**: `site.yml` gets its own backup schedule (22:15 and 23:45 UTC weekdays, 02:30 UTC Tue-Sat),
  so one dropped cron no longer leaves the site stale. Rebuilds are idempotent.
