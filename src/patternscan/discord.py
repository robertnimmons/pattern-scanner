"""Discord posting, with a stub until the webhook exists.

Plain English
-------------
A Discord "webhook" is a secret URL: anything POSTed to it appears as a message in one
channel. The URL is a password, so it lives only in the GitHub Actions secret
DISCORD_WEBHOOK_URL and is never printed or committed.

If the secret isn't set (or DISCORD_STUB=1), messages are printed and appended to
`outbox/discord_stub.log` instead, so everything can be built and tested without it.
Every message starts with the RESEARCH label.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LABEL = "**RESEARCH - not a trade recommendation.**"
LIMIT = 1900  # Discord's hard limit is 2000 characters


def _webhook() -> str | None:
    if os.environ.get("DISCORD_STUB") == "1":
        return None
    url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    return url or None


def post(text: str) -> str:
    """Post one message. Returns 'sent' or 'stub'. Long text is split into chunks."""
    body = f"{LABEL}\n{text}".strip()
    chunks = [body[i:i + LIMIT] for i in range(0, len(body), LIMIT)] or [body]
    url = _webhook()
    if url is None:
        out = ROOT / "outbox"
        out.mkdir(exist_ok=True)
        with open(out / "discord_stub.log", "a", encoding="utf-8") as f:
            f.write(f"--- {dt.datetime.now(dt.timezone.utc).isoformat()} ---\n{body}\n")
        print("[discord stub] " + body.replace("\n", "\n[discord stub] "))
        return "stub"
    for ch in chunks:
        req = urllib.request.Request(url, data=json.dumps({"content": ch}).encode(),
                                     headers={"Content-Type": "application/json",
                                              "User-Agent": "pattern-scanner-research"})
        try:
            urllib.request.urlopen(req, timeout=20).read()
        except Exception as e:  # never echo the URL
            raise RuntimeError(f"Discord post failed: {type(e).__name__}") from None
    return "sent"
