"""The two programs that can run an agent inside the container, and how to read their answers.

- Claude Code, when CLAUDE_CODE_OAUTH_TOKEN is set. It checks the answer against the contract's schema
  itself (--json-schema) and returns it in the "structured_output" field.
- Hermes Agent on OpenRouter, otherwise (OPENROUTER_API_KEY and HERMES_MODEL). It cannot check a schema,
  so the schema goes into the prompt and the JSON object is taken out of its answer.
"""

from __future__ import annotations

import json
import os
import sys


def choose_backend() -> tuple[str, str, str]:
    """Return (backend, name of the secret's environment variable, secret value)."""
    for backend, env_var in (("claude", "CLAUDE_CODE_OAUTH_TOKEN"), ("hermes", "OPENROUTER_API_KEY")):
        value = os.environ.get(env_var, "").strip()
        if value:
            return backend, env_var, value
    raise SystemExit("run_agent: neither CLAUDE_CODE_OAUTH_TOKEN nor OPENROUTER_API_KEY is set")


def command(backend: str, prompt: str, tools: str, schema: dict) -> list[str]:
    """The command that runs the agent inside the container."""
    if backend == "claude":
        return [
            "claude", "-p",
            "--append-system-prompt", prompt,
            "--tools", tools,
            "--output-format", "json",
            "--json-schema", json.dumps(schema),
        ]

    model = os.environ.get("HERMES_MODEL", "").strip()
    if not model:
        raise SystemExit("run_agent: OPENROUTER_API_KEY is set but HERMES_MODEL is not")
    hermes = [
        "hermes", "chat",
        "--query-file", "-",  # the prompt and the message come on stdin (Hermes has no system-prompt flag)
        "--oneshot", "--quiet",  # answer once and print only the answer
        "--toolsets", tools,
        "--provider", "openrouter",
        "--model", model,
    ]
    if "terminal" in tools.split(","):
        # Nobody is there to approve shell commands. The container is the limit: it holds no GitHub token,
        # and only the working files of /workspace are writable.
        hermes.append("--yolo")
    return hermes


def stdin(backend: str, prompt: str, message: str) -> str:
    """What the agent reads on stdin: Claude gets its prompt as a flag, Hermes in front of the message."""
    if backend == "claude":
        return message
    return f"{prompt}\n\n---\n\n{message}"


def json_instructions(schema: dict) -> str:
    """Added to Hermes's prompt: how to give the final answer."""
    return (
        "## Final answer format\n\n"
        "Your final answer must be exactly one JSON object that matches the JSON Schema below: no text, "
        "no code fences and nothing else before or after it. Use only the fields the schema lists.\n\n"
        f"{json.dumps(schema, indent=2)}"
    )


def extract_json(text: str) -> dict | None:
    """The last JSON object in a text that has a "status" field (Hermes may add notes around it)."""
    decoder = json.JSONDecoder()
    found = None
    start = text.find("{")
    while start != -1:
        try:
            value, _ = decoder.raw_decode(text, start)
        except ValueError:
            value = None
        if isinstance(value, dict) and "status" in value:
            found = value
        start = text.find("{", start + 1)
    return found


def parse_claude(stdout: str) -> dict:
    """The answer of `claude -p --output-format json --json-schema ...`."""
    try:
        data = json.loads(stdout)
    except ValueError:
        raise SystemExit(f"run_agent: Claude Code did not return JSON: {stdout[-500:]}")
    if not isinstance(data, dict):
        raise SystemExit("run_agent: Claude Code returned unexpected JSON")
    if data.get("is_error"):
        error = str(data.get("result"))[-1000:]
        raise SystemExit(f"run_agent: Claude Code reported an error ({data.get('subtype')}): {error}")
    print(f"run_agent: {data.get('num_turns')} turns, cost {data.get('total_cost_usd')} USD", file=sys.stderr)

    if isinstance(data.get("structured_output"), dict):
        return data["structured_output"]
    # Without structured output (e.g. an older Claude Code), look for the object in the text answer.
    output = extract_json(str(data.get("result") or ""))
    if output is None:
        raise SystemExit(f"run_agent: Claude Code returned no structured output (subtype {data.get('subtype')})")
    return output


def repair_message(answer: str, error: str) -> str:
    """The message that asks Hermes, once, to fix the format of its answer."""
    return (
        "Your previous answer does not match the required JSON format.\n\n"
        f"Problem: {error}\n\n"
        f"Your previous answer:\n\n{answer[-20000:]}\n\n"
        "Reply with the corrected JSON object only. Keep the content and fix only the format. Do not use any tools."
    )
