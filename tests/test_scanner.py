"""Daily scanner safety: nothing posts unless a pattern PASSED, and only PASS patterns post."""
import json

import pandas as pd
import pytest

from patternscan import data as D
from patternscan import discord, scanner


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "results").mkdir()
    for f in ("settings.json", "tickers.json"):
        (tmp_path / "config" / f).write_text((D.ROOT / "config" / f).read_text())
    (tmp_path / "config" / "tickers.json").write_text(json.dumps({"etf": ["AAA"], "stock": []}))
    monkeypatch.setattr(D, "ROOT", tmp_path)
    monkeypatch.setattr(discord, "ROOT", tmp_path)
    monkeypatch.setattr(scanner, "LOG", tmp_path / "results" / "live_signals.csv")
    monkeypatch.setenv("DISCORD_STUB", "1")
    df = D.synthetic(1500, seed=11)
    monkeypatch.setattr(D, "get", lambda *a, **k: df)
    return tmp_path, df


def write_pass(root, items):
    (root / "config" / "pass_list.json").write_text(json.dumps({"passed": items}))


def test_empty_pass_list_posts_nothing(sandbox):
    root, _ = sandbox
    write_pass(root, [])
    assert scanner.daily(force=True) == 0
    assert not (root / "outbox" / "discord_stub.log").exists()
    assert not (root / "results" / "live_signals.csv").exists()


def test_only_pass_patterns_are_posted(sandbox, monkeypatch):
    root, df = sandbox
    from patternscan.patterns import PATTERNS, detect
    # find a pattern that fires on the last bar of some prefix, then end the data there
    for p in PATTERNS:
        d = detect(df, p)["direction"].to_numpy()
        hits = [i for i in range(len(d)) if d[i] != 0 and i > 300]
        if hits:
            cut = df.iloc[: hits[0] + 1]
            break
    monkeypatch.setattr(D, "get", lambda *a, **k: cut)
    fired = [q.key for q in PATTERNS if detect(cut, q)["direction"].iloc[-1] != 0]
    others = [q.key for q in PATTERNS if q.key not in fired]
    write_pass(root, [{"pattern": others[0], "horizons": [5]}])
    assert scanner.daily(force=True) == 0          # a pattern that did not fire -> nothing
    write_pass(root, [{"pattern": fired[0], "horizons": [5]}])
    assert scanner.daily(force=True) == 1
    log = pd.read_csv(root / "results" / "live_signals.csv")
    assert list(log["pattern"]) == [fired[0]]
    text = (root / "outbox" / "discord_stub.log").read_text()
    assert "RESEARCH - not a trade recommendation" in text
    assert scanner.daily(force=True) == 0          # same signal is not posted twice


def test_webhook_url_never_printed(monkeypatch, capsys):
    monkeypatch.delenv("DISCORD_STUB", raising=False)
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://example.invalid/api/webhooks/SECRET123")
    with pytest.raises(RuntimeError) as e:
        discord.post("hello")
    assert "SECRET123" not in str(e.value)
    assert "SECRET123" not in capsys.readouterr().out
