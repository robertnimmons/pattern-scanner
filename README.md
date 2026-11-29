# Do candlestick patterns beat random entries?

A research tool that tests 15 classic candlestick and breakout patterns on daily data for
17 US stocks and ETFs (2010 to today) and asks one question: **does trading the pattern do
better than trading random days, after costs, out of sample?**

Research only. There is no broker connection and no order code.

> **Status:** code, tests and the training-period (2010-2020) run are done. The 2021-today holdout has
> **not** been run yet; it runs once, after the code is frozen. Until then, nothing here
> is a finding.

## What was tested

| | |
|---|---|
| Patterns | Engulfing (bull/bear), hammer, shooting star, doji after a 5-day run, morning/evening star, harami (bull/bear), piercing line, dark cloud cover, three white soldiers / black crows, inside-bar breakout, 20-day high breakout on 1.5x volume, pullback to a rising 8-day EMA |
| Universe | SPY, QQQ, IWM, NVDA, TSLA, AMZN, META, AAPL, MSFT, GOOGL, AMD, NFLX, AVGO, MU, COIN, HOOD, INTC (split/dividend-adjusted daily bars from Yahoo Finance) |
| Periods | Training 2010-2020, holdout 2021-today (run once) |
| Measures | Forward return at 1, 5 and 10 days; a fixed trade rule (stop beyond the pattern, 2x target, 10-day time exit) |
| Costs | 0.05% per side for ETFs, 0.10% per side for single stocks |

## How

1. **Definitions first.** Every pattern's exact rule and its one context filter (near a
   20-day low/high, or with the 50-day trend) was written and committed
   ([first commit](PROGRESS.md#frozen-pattern-definitions-committed-2026-11-28-before-any-test-was-run))
   before any data was analysed.
2. **No lookahead.** Signals use the close of day t; entry is the open of day t+1. Tests
   re-run every detector on truncated and on deliberately scrambled future data and fail if
   any answer changes, and a deliberately cheating detector is shown to be caught.
3. **Random baseline.** Each pattern is compared with 1,000 random versions of itself: same
   tickers, years, direction, number of trades and exits. The random dates are a circular
   time-shift of the real ones, which keeps the clumping of overlapping trades; with
   independent random days, a calibration test on random-walk data showed ~3x too many false
   "significant" results.
4. **Multiple testing.** 15 patterns x 3 horizons = 45 tests, corrected with
   Benjamini-Hochberg at a 10% false discovery rate.
5. **Pass rule.** In BOTH periods: beats random (adjusted p <= 0.10), positive average return
   after costs, at least 100 signals. Results are also broken down per ticker, per year,
   without crash periods and at double costs.

## What was found

**Training period only (2010-2020); not yet confirmed out of sample.**

- 3 of 45 pattern x horizon tests beat random entries after the multiple-testing correction:
  bullish engulfing (10-day) and bullish harami (5- and 10-day). All three sit near the edge
  (adjusted p = 0.09 against a 0.10 bar), and the raw number of "good-looking" tests (5) is
  about what luck alone would produce (4.5).
- Against random days that are also near a 20-day low, these patterns are unremarkable
  (79th-90th percentile), so the edge appears to come mostly from buying dips in a rising
  market rather than from the candle shape.
- No bearish pattern beat random, and the breakout / momentum patterns (inside-bar breakout,
  20-day high on volume, 8-day EMA pullback) did worse than random.

See the [report](https://robertnimmons.github.io/pattern-scanner/) for the full table.

## Limits (read before quoting anything)

- 17 large, heavily traded US names; results may not carry over to other markets.
- Survivorship: the watchlist is today's winners (NVDA, AVGO...). Patterns are compared with
  random days on the same names, which removes most of this bias from the comparison, but not
  from the absolute returns.
- Yahoo Finance data is free and occasionally wrong; bad bars are dropped and reported.
- COIN and HOOD only exist from 2021, so they appear only in the holdout.
- Daily bars can't tell whether a stop or target was hit first on the same day; the stop is
  assumed (conservative).

## Run it yourself (Windows)

```powershell
git clone https://github.com/robertnimmons/pattern-scanner
cd pattern-scanner
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q                      # 91 tests
$env:PYTHONPATH="src"
python -m patternscan.run --synthetic    # offline dry run on fake data
python -m patternscan.run                # training period on real data (downloads + caches)
git config core.hooksPath scripts        # run the tests before every push
```

## Layout

```
src/patternscan/patterns.py   15 frozen detectors + context rules
src/patternscan/data.py       download, cache, bad-bar checks
src/patternscan/measure.py    forward returns, trade rule, costs
src/patternscan/baseline.py   random-entry distribution
src/patternscan/stats.py      Benjamini-Hochberg, pass rule
src/patternscan/run.py        full run -> results/, docs/ (report), Discord summary
src/patternscan/scanner.py    daily scanner (PASS patterns only) + monthly follow-up
.github/workflows/            tests, research-run, daily-scan, monthly-review
PROGRESS.md                   definitions and every decision with its reason
```
