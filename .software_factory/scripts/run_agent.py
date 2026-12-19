#!/usr/bin/env python3
"""Run a factory agent in the agent container and save its text output.

Backend, chosen by which secret is set:
- CLAUDE_CODE_OAUTH_TOKEN set      -> Claude Code
- otherwise OPENROUTER_API_KEY set -> Hermes Agent on OpenRouter, model from HERMES_MODEL

The agent gets:
- its system prompt: .software_factory/agents/system_prompts/agent_<name>.md
- the GitHub issue or pull request (title + body) as the user message; with --with-comments also
  the issue's comments (e.g. the implementation plan) written by
  people with write access or by the factory
- the repository at /workspace, writable only for agents with "writable"
- only the tools listed in AGENTS for that backend

Agents without "github" get no GitHub token, so they can only return text; other scripts act on
that text. Agents with "github" get a shell and this process's GH_TOKEN for gh and git (see
docker/with-github-auth.sh). What they can do on GitHub is limited by the token's permissions,
which the workflow sets (e.g. read-only for the reviewer).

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

# Per agent: the tools it may use per backend (anything not listed is unavailable), and whether it
# may use GitHub. Claude: built-in tool names; its shell commands are further limited by
# docker/managed-settings.json. Hermes: toolset names ("file" can also write, so read-only agents
# rely on the read-only mount; "terminal" is the shell). Hermes has no command allowlist, so
# protect the default branch with branch protection.
AGENTS = {
    "developer": {
        "tools": {"claude": "Read,Grep,Glob,Edit,Write,Bash", "hermes": "file,terminal"},
        "github": True,
        "writable": True,
    },
    "reviewer": {
        "tools": {"claude": "Read,Grep,Glob,Bash", "hermes": "file,terminal"},
        "github": True,
        "writable": False,
    },
    "spec_planner": {
        "tools": {"claude": "Read,Grep,Glob", "hermes": "file"},
        "github": False,
        "writable": False,
    },
    "implementation_planner": {
        "tools": {"claude": "Read,Grep,Glob", "hermes": "file"},
        "github": False,
        "writable": False,
    },
    "test_writer": {
        "tools": {"claude": "Read,Grep,Glob,Edit,Write,Bash", "hermes": "file,terminal"},
        "github": True,
        "writable": True,
    },
}

# Commits made by agents.
GIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "github-actions[bot]",
    "GIT_AUTHOR_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com",
    "GIT_COMMITTER_NAME": "github-actions[bot]",
    "GIT_COMMITTER_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com",
}

TIMEOUT_SECONDS = 15 * 60


def fail(message: str) -> None:
    print(f"run_agent: {message}", file=sys.stderr)
    sys.exit(1)


def fetch_issue(number: int, with_comments: bool = False) -> dict:
    fields = "number,title,body" + (",comments" if with_comments else "")
    result = subprocess.run(
        ["gh", "issue", "view", str(number), "--json", fields],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        fail(f"could not read issue #{number}: {result.stderr.strip()}")
    return json.loads(result.stdout)


def fetch_pr(number: int) -> dict:
    result = subprocess.run(
        ["gh", "pr", "view", str(number), "--json", "number,title,body,headRefName,baseRefName,isDraft"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        fail(f"could not read pull request #{number}: {result.stderr.strip()}")
    return json.loads(result.stdout)


def trusted(comment: dict) -> bool:
    """Whether a comment may reach an agent. Anyone can comment on an issue of a public repository, and some
    agents hold a write token, so only people with write access and the factory's own comments count."""
    author = (comment.get("author") or {}).get("login")
    return author == "github-actions" or comment.get("authorAssociation") in ("OWNER", "MEMBER", "COLLABORATOR")


def build_user_message(issue: dict) -> str:
    body = (issue.get("body") or "").strip() or "(empty)"
    message = f"GitHub issue #{issue['number']}\n\nTITLE: {issue['title']}\n\nBODY:\n{body}\n"
    comments = issue.get("comments")
    if comments is None:
        return message
    comments = [comment for comment in comments if trusted(comment)]
    parts = [message, f"\nCOMMENTS ({len(comments)}, oldest first):\n"]
    for comment in comments:
        author = (comment.get("author") or {}).get("login") or "unknown"
        text = (comment.get("body") or "").strip() or "(empty)"
        parts.append(f"\n--- comment by @{author} ---\n{text}\n")
    return "".join(parts)


def build_pr_message(pr: dict) -> str:
    body = (pr.get("body") or "").strip() or "(empty)"
    draft = " (draft)" if pr.get("isDraft") else ""
    return (
        f"GitHub pull request #{pr['number']}{draft}\n\nTITLE: {pr['title']}\n\n"
        f"BRANCH: {pr['headRefName']} -> {pr['baseRefName']}\n\nBODY:\n{body}\n"
    )


def choose_backend() -> tuple[str, str, str]:
    """Return (backend, name of the secret's env var, secret value)."""
    for backend, env_var in (("claude", "CLAUDE_CODE_OAUTH_TOKEN"), ("hermes", "OPENROUTER_API_KEY")):
        value = os.environ.get(env_var, "").strip()
        if value:
            return backend, env_var, value
    fail("neither CLAUDE_CODE_OAUTH_TOKEN nor OPENROUTER_API_KEY is set")


def agent_command(backend: str, system_prompt: str, tools: str, github: bool) -> list[str]:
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
    # --yolo: nobody is there to approve shell commands; the container, the token's permissions and
    # branch protection are the limits.
    return [
        "hermes", "chat",
        "--query-file", "-", "--oneshot", "--quiet",
        "--toolsets", tools,
        "--provider", "openrouter",
        "--model", model,
        *(["--yolo"] if github else []),
    ]


def run_agent(name: str, user_message: str, image: str, workspace: Path) -> str:
    prompt_file = PROMPTS_DIR / f"agent_{name}.md"
    if not prompt_file.is_file():
        fail(f"no system prompt at {prompt_file}")
    if name not in AGENTS:
        fail(f"agent '{name}' is not configured in AGENTS")
    agent = AGENTS[name]
    backend, secret_var, secret = choose_backend()
    secrets = {secret_var: secret}
    system_prompt = prompt_file.read_text(encoding="utf-8")

    stdin = user_message
    if backend == "hermes":
        stdin = f"{system_prompt}\n\n---\n\n{user_message}"

    env_args = ["-e", secret_var]  # values come from this process's environment
    mount = f"{workspace}:/workspace:ro"
    wrapper: list[str] = []
    if agent["github"]:
        gh_token = os.environ.get("GH_TOKEN", "").strip()
        if not gh_token:
            fail(f"agent '{name}' uses GitHub but GH_TOKEN is not set")
        secrets["GH_TOKEN"] = gh_token
        env_args += ["-e", "GH_TOKEN"]
        if os.environ.get("GH_REPO"):
            env_args += ["-e", "GH_REPO"]
        for key, value in GIT_IDENTITY.items():
            env_args += ["-e", f"{key}={value}"]
        wrapper = ["with-github-auth"]
    if agent["writable"]:
        mount = f"{workspace}:/workspace"

    cmd = [
        "docker", "run", "--rm", "-i",
        "--init",  # reap child processes (Hermes warns when it runs as PID 1)
        "-v", mount,
        "-w", "/workspace",
        *env_args,
        image,
        *wrapper,
        *agent_command(backend, system_prompt, agent["tools"][backend], agent["github"]),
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
    # Never publish output that contains a secret (e.g. after a prompt injection).
    for var, value in secrets.items():
        if value in output:
            fail(f"agent output contains {var}; refusing to use it")
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--agent", required=True, help="agent name")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--issue", type=int, help="issue number")
    target.add_argument("--pr", type=int, help="pull request number")
    parser.add_argument("--image", required=True, help="agent image, e.g. ghcr.io/owner/repo/agent:latest")
    parser.add_argument("--out", required=True, type=Path, help="file to write the agent output to")
    parser.add_argument("--workspace", type=Path, default=REPO_ROOT, help="repo checkout to mount (default: this repo)")
    parser.add_argument("--with-comments", action="store_true", help="also give the agent the issue's comments")
    args = parser.parse_args()

    if args.pr is not None:
        message, what = build_pr_message(fetch_pr(args.pr)), f"pull request #{args.pr}"
    else:
        issue = fetch_issue(args.issue, with_comments=args.with_comments)
        message, what = build_user_message(issue), f"issue #{args.issue}"
    output = run_agent(args.agent, message, args.image, args.workspace.resolve())
    args.out.write_text(output + "\n", encoding="utf-8")
    print(f"run_agent: {args.agent} finished for {what}, output in {args.out}")


if __name__ == "__main__":
    main()
