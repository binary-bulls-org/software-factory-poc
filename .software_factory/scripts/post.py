#!/usr/bin/env python3
"""Publish an agent's result on GitHub: one command per operation.

  post.py comment --issue N --result FILE [--title T] [--note N] [--before FILE]
      Comment on the issue: the title, the note, the Markdown in --before, the rendered result and the
      hidden handoff block (factorylib/handoff.py), so later agents get the result as data.
  post.py review --pr N --result FILE
      Post the rendered result as a review comment on the pull request, with the handoff block.
  post.py set-spec-body --issue N
      Put the latest final specification of the spec planner (from the factory's own comments) into the
      issue description, between <!-- final-spec:start --> and <!-- final-spec:end -->.
  post.py pull-request --issue N --branch B --result FILE [--label L]
      Open a draft pull request from B into the default branch, with the title and body from the developer's
      result and "Closes #N", labelled L; if B already has an open pull request, only add the label. Writes
      pr_number and pr_url to the step outputs.

Runs on the runner with GH_TOKEN (and GH_REPO) set; never inside the agent container.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from factorylib import contract, handoff, render

# GitHub rejects comments, reviews and issue bodies longer than this.
MAX_BODY = 65536

SPEC_START = "<!-- final-spec:start -->"
SPEC_END = "<!-- final-spec:end -->"


def fail(message: str) -> None:
    """Stop with an error message (shown in the workflow log)."""
    print(f"post: {message}", file=sys.stderr)
    sys.exit(1)


def gh(*args: str) -> str:
    """Run a gh command and return what it printed; stop if it fails."""
    result = subprocess.run(["gh", *args], capture_output=True, text=True)
    if result.returncode != 0:
        fail(f"gh {args[0]} {args[1] if len(args) > 1 else ''} failed: {result.stderr.strip()}")
    return result.stdout


def gh_with_body(args: list[str], body: str) -> None:
    """Run a gh command that takes --body-file, with the body in a temporary file."""
    if len(body) > MAX_BODY:
        fail(f"the text is {len(body)} characters long, GitHub allows {MAX_BODY}")
    with tempfile.NamedTemporaryFile("w", suffix=".md", encoding="utf-8", delete=False) as file:
        file.write(body)
        path = file.name
    try:
        gh(*args, "--body-file", path)
    finally:
        Path(path).unlink(missing_ok=True)


def comment_body(data: dict, title: str = "", note: str = "", before: str = "") -> str:
    """The comment: title, note (in italics), the Markdown from --before, the rendered result, and at the
    end the hidden block with the result for the next agent."""
    blocks = [title.strip()]
    if note.strip():
        blocks.append(f"_{note.strip()}_")
    blocks.append(before.strip())
    blocks.append(render.render(data))
    markdown = render.join_blocks(blocks)
    return handoff.embed(markdown, data)


def replace_spec_block(body: str, spec_markdown: str) -> str:
    """The issue body with the specification block replaced (or added at the end)."""
    body = (body or "").replace("\r\n", "\n")
    body = re.sub(re.escape(SPEC_START) + r".*?" + re.escape(SPEC_END), "", body, flags=re.S).strip()
    # The spec text comes from a model: it must not contain the markers, or it could end the block early.
    spec_markdown = spec_markdown.replace(SPEC_START, "").replace(SPEC_END, "").strip()
    block = f"{SPEC_START}\n{spec_markdown}\n{SPEC_END}"
    return f"{body}\n\n{block}\n".lstrip()


def cmd_comment(args: argparse.Namespace) -> None:
    """`post.py comment`: comment on the issue with the rendered result."""
    data = contract.load_result(args.result)
    before = Path(args.before).read_text(encoding="utf-8") if args.before else ""
    gh_with_body(["issue", "comment", str(args.issue)], comment_body(data, args.title, args.note, before))


def cmd_review(args: argparse.Namespace) -> None:
    """`post.py review`: post the rendered result as a review comment on the pull request."""
    data = contract.load_result(args.result)
    gh_with_body(["pr", "review", str(args.pr), "--comment"], comment_body(data))


def cmd_set_spec_body(args: argparse.Namespace) -> None:
    """`post.py set-spec-body`: put the final specification into the issue description."""
    issue = json.loads(gh("issue", "view", str(args.issue), "--json", "body,comments"))
    # Only the factory's own comments are read (see handoff.results), so nobody can plant a specification.
    data = handoff.latest_result(issue.get("comments") or [], "spec_planner", status="final")
    if data is None or not (data.get("result") or {}).get("spec"):
        fail("no final specification from the spec planner in the factory's comments")
    new_body = replace_spec_block(issue.get("body") or "", render.render_final_spec(data["result"]["spec"]))
    gh_with_body(["issue", "edit", str(args.issue)], new_body)


def pr_body(body: str, issue: int) -> str:
    """The pull request body, with "Closes #N" so the issue closes when the pull request is merged."""
    body = (body or "").strip()
    if not re.search(rf"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#{issue}\b", body, re.I):
        body = f"{body}\n\nCloses #{issue}".lstrip()
    return body


def write_step_outputs(**values: str) -> None:
    """Expose values to the workflow as step outputs (GITHUB_OUTPUT is set inside a workflow step)."""
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as file:
            file.writelines(f"{key}={value}\n" for key, value in values.items())


def cmd_pull_request(args: argparse.Namespace) -> None:
    """`post.py pull-request`: open the developer's draft pull request, or label the one that exists."""
    data = contract.load_result(args.result)
    result = data.get("result") or {}
    title = " ".join(str(result.get("pr_title") or "").split())
    if data.get("agent") != "developer" or data.get("status") != "done" or not title:
        fail("the result is not a finished developer result with a pull request title")
    open_prs = json.loads(gh("pr", "list", "--head", args.branch, "--state", "open", "--json", "number,url"))
    if open_prs:
        # A pull request for this branch exists already (e.g. a second run): the push above updated it.
        number, url = open_prs[0]["number"], open_prs[0]["url"]
        gh("pr", "edit", str(number), "--add-label", args.label)
    else:
        repo = [os.environ["GH_REPO"]] if os.environ.get("GH_REPO") else []
        base = gh("repo", "view", *repo, "--json", "defaultBranchRef", "--jq", ".defaultBranchRef.name").strip()
        gh_with_body(
            ["pr", "create", "--draft", "--base", base, "--head", args.branch, "--title", title, "--label", args.label],
            pr_body(result.get("pr_body") or "", args.issue),
        )
        created = json.loads(gh("pr", "view", args.branch, "--json", "number,url"))
        number, url = created["number"], created["url"]
    write_step_outputs(pr_number=str(number), pr_url=url)
    print(f"post: pull request #{number}: {url}")


def main() -> None:
    """Read the command line and run the chosen command."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    comment = commands.add_parser("comment", help="comment on an issue with a rendered result")
    comment.add_argument("--issue", type=int, required=True)
    comment.add_argument("--result", type=Path, required=True)
    comment.add_argument("--title", default="", help="Markdown heading, e.g. '## Implementation plan'")
    comment.add_argument("--note", default="", help="one line shown in italics under the title")
    comment.add_argument("--before", type=Path, help="Markdown file shown before the result")
    comment.set_defaults(func=cmd_comment)

    review = commands.add_parser("review", help="post a rendered result as a review comment")
    review.add_argument("--pr", type=int, required=True)
    review.add_argument("--result", type=Path, required=True)
    review.set_defaults(func=cmd_review)

    spec = commands.add_parser("set-spec-body", help="put the final specification into the issue description")
    spec.add_argument("--issue", type=int, required=True)
    spec.set_defaults(func=cmd_set_spec_body)

    pull = commands.add_parser("pull-request", help="open (or update) the developer's draft pull request")
    pull.add_argument("--issue", type=int, required=True)
    pull.add_argument("--branch", required=True)
    pull.add_argument("--result", type=Path, required=True)
    pull.add_argument("--label", default="ready-for-review")
    pull.set_defaults(func=cmd_pull_request)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
