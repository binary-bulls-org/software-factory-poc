#!/usr/bin/env python3
"""Run a factory agent in the agent container and save its text output.

Backend, chosen by which secret is set:
- CLAUDE_CODE_OAUTH_TOKEN set      -> Claude Code
- otherwise OPENROUTER_API_KEY set -> Hermes Agent on OpenRouter, model from HERMES_MODEL

The agent gets:
- its system prompt: .software_factory/agents/system_prompts/agent_<name>.md
- the GitHub issue (title + body) as the user message
- the repository mounted read-only at /workspace
- only the tools listed in AGENT_TOOLS for that backend

It gets no GitHub token, so it can only return text. Other scripts act on that text.

Needs: docker, gh (with GH_TOKEN), and one of the secrets above in the environment.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PROMPTS_DIR = REPO_ROOT / ".software_factory" / "agents" / "system_prompts"

# Tools each agent may use, per backend. Anything not listed is unavailable.
# Claude: built-in tool names. Hermes: toolset names ("file" can also write, but /workspace is
# mounted read-only, and leaving out "terminal" means no shell).
AGENT_TOOLS = {
    "issue_commenter": {"claude": "Read,Grep,Glob", "hermes": "file"},
}

TIMEOUT_SECONDS = 15 * 60


def fail(message: str) -> None:
    print(f"run_agent: {message}", file=sys.stderr)
    sys.exit(1)


def fetch_issue(number: int) -> dict:
    result = subprocess.run(
        ["gh", "issue", "view", str(number), "--json", "number,title,body"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        fail(f"could not read issue #{number}: {result.stderr.strip()}")
    return json.loads(result.stdout)


def build_user_message(issue: dict) -> str:
    body = (issue.get("body") or "").strip() or "(empty)"
    return f"GitHub issue #{issue['number']}\n\nTITLE: {issue['title']}\n\nBODY:\n{body}\n"


def choose_backend() -> tuple[str, str, str]:
    """Return (backend, name of the secret's env var, secret value)."""
    for backend, env_var in (("claude", "CLAUDE_CODE_OAUTH_TOKEN"), ("hermes", "OPENROUTER_API_KEY")):
        value = os.environ.get(env_var, "").strip()
        if value:
            return backend, env_var, value
    fail("neither CLAUDE_CODE_OAUTH_TOKEN nor OPENROUTER_API_KEY is set")


def agent_command(backend: str, system_prompt: str, tools: str) -> list[str]:
    """The command run inside the container."""
    if backend == "claude":
        return [
            "claude", "-p",
            "--append-system-prompt", system_prompt,
            "--tools", tools,
            "--output-format", "text",
        ]
    model = os.environ.get("HERMES_MODEL", "").strip()
    if not model:
        fail("OPENROUTER_API_KEY is set but HERMES_MODEL is not (e.g. a ':free' model id from openrouter.ai/models)")
    # Hermes has no system-prompt flag: the prompt goes in front of the user message (see run_agent).
    # --query-file - reads it from stdin; --oneshot -Q answers once and prints only the answer.
    return [
        "hermes", "chat",
        "--query-file", "-", "--oneshot", "--quiet",
        "--toolsets", tools,
        "--provider", "openrouter",
        "--model", model,
    ]


def run_agent(name: str, user_message: str, image: str, workspace: Path) -> str:
    prompt_file = PROMPTS_DIR / f"agent_{name}.md"
    if not prompt_file.is_file():
        fail(f"no system prompt at {prompt_file}")
    if name not in AGENT_TOOLS:
        fail(f"no tool list configured for agent '{name}'")
    backend, secret_var, secret = choose_backend()
    system_prompt = prompt_file.read_text(encoding="utf-8")

    stdin = user_message
    if backend == "hermes":
        stdin = f"{system_prompt}\n\n---\n\n{user_message}"

    cmd = [
        "docker", "run", "--rm", "-i",
        "--init",  # reap child processes (Hermes warns when it runs as PID 1)
        "-v", f"{workspace}:/workspace:ro",
        "-w", "/workspace",
        "-e", secret_var,  # value comes from this process's environment
        image,
        *agent_command(backend, system_prompt, AGENT_TOOLS[name][backend]),
    ]
    print(f"run_agent: running {name} with {backend}", file=sys.stderr)
    try:
        result = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        fail(f"agent timed out after {TIMEOUT_SECONDS // 60} minutes")

    if result.returncode != 0:
        # Claude Code and Hermes print some errors (e.g. authentication) to stdout, so show both.
        details = "\n".join(part for part in (result.stdout.strip(), result.stderr.strip()) if part)
        fail(f"agent exited with code {result.returncode}: {details[-2000:] or '(no output)'}")
    output = result.stdout.strip()
    if not output:
        fail("agent returned no output")
    # Never publish output that contains the secret (e.g. after a prompt injection).
    if secret in output:
        fail(f"agent output contains {secret_var}; refusing to use it")
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--agent", required=True, help="agent name, e.g. issue_commenter")
    parser.add_argument("--issue", required=True, type=int, help="issue number")
    parser.add_argument("--image", required=True, help="agent image, e.g. ghcr.io/owner/repo/agent:latest")
    parser.add_argument("--out", required=True, type=Path, help="file to write the agent output to")
    parser.add_argument("--workspace", type=Path, default=REPO_ROOT, help="repo checkout to mount (default: this repo)")
    args = parser.parse_args()

    issue = fetch_issue(args.issue)
    output = run_agent(args.agent, build_user_message(issue), args.image, args.workspace.resolve())
    args.out.write_text(output + "\n", encoding="utf-8")
    print(f"run_agent: {args.agent} finished for issue #{args.issue}, output in {args.out}")


if __name__ == "__main__":
    main()
