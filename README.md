# Do candlestick patterns beat random entries?

A research tool that tests 15 classic candlestick and breakout patterns on daily data for
17 US stocks and ETFs (2010 to today) and asks one question: **does trading the pattern do
better than trading random days, after costs, out of sample?**

Research only. There is no broker connection and no order code.

> **Status:** complete. The one-time 2021-today holdout ran on 2026-11-29. **No pattern passed.**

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

**No pattern passed.** None of the 15 patterns beat random entries after costs and the
multiple-testing correction in both periods.

- **Training (2010-2020):** 3 of 45 tests passed: bullish engulfing (10-day) and bullish
  harami (5- and 10-day), each about +1 to +1.8% per trade after costs vs +0.2 to +0.6% for
  random entries. But against random days that were also near a 20-day low they were only at the
  79th-90th percentile, so the candle shape added little beyond "buy the dip".
- **Holdout (2021 to Nov 2026, run once):** all three failed. Bullish engulfing at 10 days lost
  0.06% per trade (random: +0.09%); bullish harami beat random only at the 68th and 78th
  percentiles. Across all 45 holdout tests, the best adjusted p-value was 0.63, and 4 tests had raw
  p < 0.10, which is what luck alone predicts (4.5).
- **Breakout and momentum patterns** (inside-bar breakout, 20-day high on 1.5x volume, pullback to
  a rising 8-day EMA) did no better than, and often worse than, random days on the same stocks
  and years, in both periods.
- **Takeaway:** on these 17 liquid US names, these patterns did not show a reliable edge
  over random timing once costs, a fair random baseline and multiple testing were accounted for.
  This does not prove they can never work (other markets, intraday data, combined filters were
  not tested).

Full table, charts and example candles: [report](https://robertnimmons.github.io/pattern-scanner/).

## Interactive charts (research only)

**Live site: <https://robertnimmons.github.io/pattern-scanner/chart/>** (rebuilt after every market close)

> Research tool. Ranges show uncertainty, not predictions. Not trade advice.

A small TradingView-style chart for every ticker, built only from data and results that already
exist (it never re-runs the research or the holdout, and never changes a pattern definition).

| | |
|---|---|
| Chart | Candles, volume, 8 EMA / 20 SMA / 50 SMA toggles |
| Pattern markers | Every place one of the 15 frozen patterns fired. Grey = **failed test** (right now that is all of them). Tap a candle to see the pattern, direction, historical win rate, sample size and verdict |
| Volatility cone | Shaded 68% and 95% ranges for 1-20 trading days ahead (blue) |
| Pattern cone | When a pattern fired that day: 10th-90th and 25th-75th percentile of what price did after the same pattern earlier (purple), with the sample size |
| Replay | Pick any past date: everything after it is hidden, both cones are drawn as of that date, then **Reveal** shows what happened. Step with the buttons or the arrow keys |
| Calibration | How often the ranges actually held, per ticker and over time, and where they fail |

There is deliberately **no single forecast line and no buy/sell arrow** anywhere.

![Chart with volatility cone](docs/img/site/chart.png)

Replay on a past date, before and after **Reveal** (NVDA, 7 May 2024, a bearish harami that had failed the research test):

![Replay](docs/img/site/replay.png)
![Reveal](docs/img/site/reveal.png)

<img src="docs/img/site/phone.png" alt="Phone view" width="300">

### How the cones work, in plain English

- **Volatility cone.** Take how much the price wiggled over the last 20 days (the standard deviation
  of daily % changes, "sigma"). If the next few weeks wiggle about as much, the price after *h* days
  should land within close x e^(+/-1.0 x sigma x sqrt(h)) about 68% of the time and within
  close x e^(+/-1.96 x sigma x sqrt(h)) about 95% of the time. It widens with time because
  uncertainty adds up. It has no opinion about direction.
- **Pattern cone.** "The last N times this pattern fired on this stock, where was the price 1-10
  days later?" shown as percentiles. Fewer than 30 earlier cases on this stock: all 17 tickers are
  pooled. Still fewer than 30: no cone.
- **No peeking.** A cone that starts on a date uses only prices up to that date's close. Tests
  scramble every later price and check nothing changes.

### Calibration, in plain English

A range that says "68%" should contain the outcome about 68 times out of 100: no more (too
cautious), no less (overconfident). Checking that is called **calibration**. For every day since
2010 on every ticker we drew the cone and checked where the price really was 5, 10 and 20 days
later. On the data through 2026-11-27:

| | 5 days | 10 days | 20 days |
|---|---|---|---|
| 68% band held | 68.0% | 67.1% | 65.8% |
| 95% band held | 91.8% | 91.6% | 90.8% |

- The **68% band is about right** on average; the **95% band is too narrow** (price escaped it ~8-9%
  of the time, not 5%). Treat it as roughly a 90% band.
- It fails most **after calm periods** (10-day 68% band held only 56%, because volatility comes back)
  and around **jumps** such as earnings gaps and crashes (Feb 2020 was the worst month: the 95% band
  held only 68% of the time). After jumpy periods it is too wide instead (78%).
- Neighbouring days share most of their window, so the true sample is much smaller than the ~65,000
  windows counted; differences of a point or two mean nothing.

![Calibration page](docs/img/site/calibration.png)

### Run the site yourself (Windows)

```powershell
$env:PYTHONPATH="src"
python -m patternscan.web_export --from-snapshot   # builds web\data\ from the committed prices
python -m http.server 8000 -d web                 # then open http://localhost:8000
```

The chart library is TradingView Lightweight Charts™ v5.2.1, Copyright (c) 2025 TradingView, Inc.,
Apache License 2.0, vendored in `web/vendor/` with its LICENSE and NOTICE; every page links to
[tradingview.com](https://www.tradingview.com/) and shows the TradingView logo on the chart.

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
python -m pytest -q                      # 110 tests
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
src/patternscan/scanner.py    daily scanner (PASS patterns only) + monthly follow-up (+ cone calibration)
src/patternscan/cones.py      volatility / pattern cones and their calibration (chart site only)
src/patternscan/web_export.py writes web/data/*.json for the chart site
web/                          static chart site (Lightweight Charts), JSON schemas in web/schema/
.github/workflows/            tests, research-run, daily-scan (+ site deploy), site, monthly-review
PROGRESS.md                   definitions and every decision with its reason
```
