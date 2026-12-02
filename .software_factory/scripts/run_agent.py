#!/usr/bin/env python3
"""Run a factory agent (Claude Code) in the agent container and save its text output.

The agent gets:
- its system prompt: .software_factory/agents/system_prompts/agent_<name>.md
- the GitHub issue (title + body) as the user message
- the repository mounted read-only at /workspace
- only the tools listed in AGENT_TOOLS

It gets no GitHub token, so it can only return text. Other scripts act on that text.

Needs: docker, gh (with GH_TOKEN), and CLAUDE_CODE_OAUTH_TOKEN in the environment.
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

# Built-in tools each agent may use. Anything not listed is unavailable.
AGENT_TOOLS = {
    "implementation_planner": "Read,Grep,Glob",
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


def run_agent(name: str, user_message: str, image: str, workspace: Path) -> str:
    prompt_file = PROMPTS_DIR / f"agent_{name}.md"
    if not prompt_file.is_file():
        fail(f"no system prompt at {prompt_file}")
    if name not in AGENT_TOOLS:
        fail(f"no tool list configured for agent '{name}'")
    token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")
    if not token:
        fail("CLAUDE_CODE_OAUTH_TOKEN is not set")

    cmd = [
        "docker", "run", "--rm", "-i",
        "-v", f"{workspace}:/workspace:ro",
        "-w", "/workspace",
        "-e", "CLAUDE_CODE_OAUTH_TOKEN",  # value comes from this process's environment
        image,
        "claude", "-p",
        "--append-system-prompt", prompt_file.read_text(encoding="utf-8"),
        "--tools", AGENT_TOOLS[name],
        "--output-format", "text",
    ]
    try:
        result = subprocess.run(
            cmd, input=user_message, capture_output=True, text=True, timeout=TIMEOUT_SECONDS
        )
    except subprocess.TimeoutExpired:
        fail(f"agent timed out after {TIMEOUT_SECONDS // 60} minutes")

    if result.returncode != 0:
        # Claude Code prints some errors (e.g. authentication) to stdout, so show both.
        details = "\n".join(part for part in (result.stdout.strip(), result.stderr.strip()) if part)
        fail(f"agent exited with code {result.returncode}: {details[-2000:] or '(no output)'}")
    output = result.stdout.strip()
    if not output:
        fail("agent returned no output")
    # Never publish output that contains the token (e.g. after a prompt injection).
    if token in output:
        fail("agent output contains the Claude token; refusing to use it")
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--agent", required=True, help="agent name, e.g. implementation_planner")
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
