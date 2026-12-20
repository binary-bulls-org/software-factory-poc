"""The handoff block: an agent's result hidden in the factory's comment on GitHub.

Workflows post every result as a comment: Markdown for people, followed by

    <!-- factory:result <base64 of the result JSON> -->

GitHub does not show HTML comments, so people see only the Markdown, while the next agent gets the result
as data. Base64 keeps the block intact: JSON text may contain `-->`, which would end the HTML comment.

Anyone can paste such a block into their own comment, so only comments written by the factory itself
(the github-actions bot) are read.
"""

from __future__ import annotations

import base64
import binascii
import json
import re

from factorylib import SCHEMA_VERSION

# `gh issue view --json comments` reports the bot as "github-actions", the REST API as "github-actions[bot]".
BOT_LOGINS = {"github-actions", "github-actions[bot]"}

_BLOCK = re.compile(r"<!--\s*factory:result\s+([A-Za-z0-9+/=\s]*?)\s*-->")


def block(result: dict) -> str:
    """The hidden block for a result."""
    raw = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return f"<!-- factory:result {base64.b64encode(raw).decode('ascii')} -->"


def strip(text: str) -> str:
    """The text without any handoff blocks."""
    return _BLOCK.sub("", text or "").rstrip()


def embed(markdown: str, result: dict) -> str:
    """A comment body: the Markdown (with any block in it removed, so a model cannot plant one) and the
    block of the result at the end."""
    return f"{strip(markdown)}\n\n{block(result)}\n"


def _decode(payload: str) -> dict | None:
    """The result in a block's base64 payload, or None when it is not a valid factory result."""
    try:
        data = json.loads(base64.b64decode("".join(payload.split()), validate=True).decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None
    if isinstance(data, dict) and data.get("schema") == SCHEMA_VERSION and isinstance(data.get("agent"), str):
        return data
    return None


def extract(text: str) -> dict | None:
    """The result in a comment body (the last valid block), or None."""
    found = None
    for match in _BLOCK.finditer(text or ""):
        data = _decode(match.group(1))
        if data is not None:
            found = data
    return found


def comment_author(comment: dict) -> str:
    """The login of a comment's author, for comments from `gh issue view` or from the REST API."""
    return ((comment.get("author") or comment.get("user") or {}).get("login")) or ""


def is_bot(comment: dict) -> bool:
    """Whether a comment was written by the factory itself (the github-actions bot)."""
    return comment_author(comment) in BOT_LOGINS


def results(comments: list[dict]) -> list[dict]:
    """The results in the factory's own comments, oldest first."""
    found = []
    for comment in comments:
        if is_bot(comment):
            data = extract(comment.get("body") or "")
            if data is not None:
                found.append(data)
    return found


def latest_results(comments: list[dict]) -> dict[str, dict]:
    """The newest result of each agent, by agent name."""
    latest: dict[str, dict] = {}
    for data in results(comments):
        latest[data["agent"]] = data
    return latest


def latest_result(comments: list[dict], agent: str, status: str | None = None) -> dict | None:
    """The newest result of one agent, optionally with a given status."""
    found = None
    for data in results(comments):
        if data["agent"] == agent and (status is None or data.get("status") == status):
            found = data
    return found
