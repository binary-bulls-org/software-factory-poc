#!/usr/bin/env python3
"""Commit the files an agent changed and push them to the issue branch.

Agents hold no GitHub token: they only change files in the repository checkout. This script runs on the
runner after the agent, as a trusted workflow step:

1. stages every change in the checkout (respecting .gitignore, and leaving out caches and virtual
   environments that running tests leaves behind, see JUNK),
2. refuses when nothing changed, when a file is outside the allowed folders (--allow), or when a file is in
   a forbidden folder (--forbid),
3. commits as github-actions[bot] and pushes HEAD to --branch (never anywhere else), with the token from
   GH_TOKEN through gh, so the token is never written to disk.

The agent could not have tampered with git itself: run_agent.py mounts the checkout's .git read-only in
the agent container, so hooks and configuration are the ones actions/checkout wrote. Hooks are turned off
here anyway.

  publish_changes.py --repo repo --branch agent/issue-4 --message "test: add tests for #4" \
      --allow "tests/" --out-dir "$RUNNER_TEMP/out"
  publish_changes.py --repo repo --branch agent/issue-4 --result developer.json \
      --forbid ".github/ .software_factory/"

Writes branch, start_sha, head_sha and files (one path per line) to --out-dir (read by post.py comment
--pushed-commit-info), and head_sha to the step outputs.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from factorylib import contract

# Folders and files that running tests or installing dependencies leaves behind. They are never committed,
# even when the repository's .gitignore does not list them.
JUNK = [
    "**/__pycache__/**", "**/*.pyc", "**/.pytest_cache/**", "**/.mypy_cache/**", "**/.ruff_cache/**",
    "**/.tox/**", "**/.venv/**", "**/venv/**", "**/node_modules/**", "**/.coverage", "**/coverage.xml",
]

BOT_NAME = "github-actions[bot]"
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"


def fail(message: str) -> None:
    """Stop with an error message (shown in the workflow log)."""
    print(f"publish_changes: {message}", file=sys.stderr)
    sys.exit(1)


def git(repo: Path, *args: str, check: bool = True) -> str:
    # No hooks and no fsmonitor, whatever the configuration says.
    """Run a git command in the checkout, with hooks and fsmonitor turned off; stop if it fails."""
    cmd = ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *args]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if check and result.returncode != 0:
        fail(f"git {args[0]} failed: {result.stderr.strip()}")
    return result.stdout


def stage(repo: Path) -> list[str]:
    """Stage all changes except JUNK and return the staged paths (deletions included)."""
    git(repo, "add", "--all", "--", ".", *[f":(exclude,glob){pattern}" for pattern in JUNK])
    staged = git(repo, "diff", "--cached", "--name-only", "--no-renames", "-z")
    return sorted(path for path in staged.split("\0") if path)


def check_paths(files: list[str], allow: list[str], forbid: list[str]) -> None:
    """Stop if nothing changed, if a file is outside the allowed folders, or if one is in a forbidden folder."""
    if not files:
        fail("the agent reported changes, but no file changed")
    if allow:
        outside = [path for path in files if not any(path.startswith(prefix) for prefix in allow)]
        if outside:
            fail(f"files outside {' '.join(allow)}: {' '.join(outside)}")
    forbidden = [path for path in files if any(path.startswith(prefix) for prefix in forbid)]
    if forbidden:
        fail(f"files in forbidden folders ({' '.join(forbid)}): {' '.join(forbidden)}")


def publish(repo: Path, branch: str, message: str, allow: list[str], forbid: list[str]) -> tuple[str, str, list[str]]:
    """Commit and push. Returns (start sha, head sha, files)."""
    if not branch.startswith("agent/"):
        fail(f"refusing to push to '{branch}': only agent/ branches")
    start = git(repo, "rev-parse", "HEAD").strip()
    files = stage(repo)
    check_paths(files, allow, forbid)
    git(repo, "-c", f"user.name={BOT_NAME}", "-c", f"user.email={BOT_EMAIL}", "commit", "--quiet", "--no-verify",
        "-m", message)
    head = git(repo, "rev-parse", "HEAD").strip()
    # gh gives git the token from GH_TOKEN; the empty helper first drops any helper from other configuration.
    git(repo, "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
        "push", "--quiet", "origin", f"HEAD:refs/heads/{branch}")
    return start, head, files


def main() -> None:
    """Read the command line, commit and push, and write the outputs."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, required=True, help="the checkout the agent worked in")
    parser.add_argument("--branch", required=True, help="the branch to push to, e.g. agent/issue-4")
    message = parser.add_mutually_exclusive_group(required=True)
    message.add_argument("--message", help="the commit message")
    message.add_argument("--result", type=Path, help="a developer result: its pr_title is the commit message")
    parser.add_argument("--allow", default="", help="space-separated path prefixes; only these may change")
    parser.add_argument("--forbid", default="", help="space-separated path prefixes that must not change")
    parser.add_argument("--out-dir", type=Path, help="where to write start_sha, head_sha and files")
    args = parser.parse_args()

    if args.result:
        message = str((contract.load_result(args.result).get("result") or {}).get("pr_title") or "")
    else:
        message = args.message
    message = " ".join(message.split())  # one line, whatever the agent wrote
    if not message:
        fail("empty commit message")
    start, head, files = publish(args.repo, args.branch, message, args.allow.split(), args.forbid.split())
    if args.out_dir:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / "branch").write_text(args.branch + "\n")
        (args.out_dir / "start_sha").write_text(start + "\n")
        (args.out_dir / "head_sha").write_text(head + "\n")
        (args.out_dir / "files").write_text("".join(f"{path}\n" for path in files))
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as file:
            file.write(f"head_sha={head}\n")
    print(f"publish_changes: pushed {len(files)} file(s) to {args.branch} at {head[:7]}")
    for path in files:
        print(f"  {path}")


if __name__ == "__main__":
    main()
