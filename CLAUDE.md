# Project rules (read at the start of every session, together with PROGRESS.md)

- **Research only.** No broker code, no orders, no live trading, no trading keys. Ever.
- **Frozen definitions.** The 15 pattern definitions in `src/patternscan/patterns.py` were
  committed before any test was run. Never change a definition after seeing results.
  If one is genuinely buggy, log the bug and the fix in PROGRESS.md, and treat every result
  produced before the fix as void.
- **No lookahead.** A pattern is detected at the close of day t; entry is the OPEN of day t+1.
  Detectors may only read bars <= t. `tests/test_no_lookahead.py` must pass.
- **Holdout runs once.** Training = 2010-2020, holdout = 2021-today. The holdout is run ONCE,
  only after all code is final, via `python -m patternscan.run --period holdout --final`.
  The run writes `results/holdout_lock.json`; the code refuses to run it again.
- **PASS rule.** A pattern passes only if, in BOTH periods, it beats random entries
  (Benjamini-Hochberg adjusted p <= 0.10 across the 45 pattern x horizon tests), has a positive
  average return after costs, and has >= 100 signals. Say first if nothing passes.
- **Costs always on.** 0.05% per side for ETFs (SPY, QQQ, IWM), 0.10% per side for single stocks.
- **Run all tests before every push** (`pytest`). CI runs them too.
- **Discord is its own channel.** Webhook only via the GitHub Actions secret `DISCORD_WEBHOOK_URL`.
  Never shared with Opening Brief or paper-trader; never print the URL. Every message is labelled
  RESEARCH, not a trade recommendation. The daily scanner posts only PASS patterns.
- **Separate from Opening Brief and paper-trader.** No shared code, secrets or channels.
- **Log every decision with its reason in PROGRESS.md.**
- robbie is learning and on Windows: explain each major piece in plain English the first time,
  and keep setup steps Windows-friendly.
- End every run with: Blocked on me, Changed, Found, What I should learn next.
