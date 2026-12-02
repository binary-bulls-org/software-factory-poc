#!/usr/bin/env python3
"""Apply the implementation planner's output to a GitHub issue.

Reads the agent output (TYPE: bug|feature, PLAN: ...), then:
- replaces or appends the "### Implementation Plan (AI generated)" section in the issue body
  (the plan is always the last section; everything from its heading onward is replaced)
- adds the "bug" or "feature" label (removing the other one) and swaps "agent-ready" for "planned"

Needs: gh with GH_TOKEN. Use --dry-run to print the new body without changing the issue.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HEADING = "### Implementation Plan (AI generated)"
TYPES = ("bug", "feature")
READY_LABEL = "agent-ready"
PLANNED_LABEL = "planned"


def fail(message: str) -> None:
    print(f"apply_implementation_plan: {message}", file=sys.stderr)
    sys.exit(1)


def gh(*args: str, stdin: str | None = None) -> str:
    result = subprocess.run(["gh", *args], input=stdin, capture_output=True, text=True)
    if result.returncode != 0:
        fail(f"gh {args[0]} {args[1]} failed: {result.stderr.strip()}")
    return result.stdout


def parse_output(text: str) -> tuple[str, str]:
    """Return (type, plan markdown) from the agent output, or fail with a clear reason."""
    lines = text.strip().splitlines()
    issue_type = None
    plan_start = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if issue_type is None and stripped.upper().startswith("TYPE:"):
            issue_type = stripped.split(":", 1)[1].strip().strip("`*").lower()
        elif issue_type is not None and stripped.upper() == "PLAN:":
            plan_start = i + 1
            break

    if issue_type is None:
        fail("agent output has no 'TYPE:' line")
    if issue_type not in TYPES:
        fail(f"agent output has TYPE '{issue_type}', expected one of {TYPES}")
    if plan_start is None:
        fail("agent output has no 'PLAN:' line after 'TYPE:'")

    plan_lines = lines[plan_start:]
    # Tolerate the plan being wrapped in a code fence.
    while plan_lines and not plan_lines[0].strip():
        plan_lines.pop(0)
    if plan_lines and plan_lines[0].strip().startswith("```"):
        plan_lines = plan_lines[1:]
        if plan_lines and plan_lines[-1].strip().startswith("```"):
            plan_lines = plan_lines[:-1]

    # Normalise the heading so later runs can find and replace the section.
    if plan_lines and plan_lines[0].strip().lstrip("#").strip().lower().startswith("implementation plan"):
        plan_lines = plan_lines[1:]
    content = "\n".join(plan_lines).strip()
    if not content:
        fail("agent output has an empty plan")
    return issue_type, f"{HEADING}\n\n{content}"


def strip_old_plan(body: str) -> str:
    lines = body.splitlines()
    for i, line in enumerate(lines):
        if line.strip() == HEADING:
            return "\n".join(lines[:i]).rstrip()
    return body.rstrip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--issue", required=True, type=int, help="issue number")
    parser.add_argument("--output", required=True, type=Path, help="file with the agent output")
    parser.add_argument("--dry-run", action="store_true", help="print the new body, change nothing")
    args = parser.parse_args()

    issue_type, plan = parse_output(args.output.read_text(encoding="utf-8"))

    # Read the issue now (not before the agent ran) so edits made meanwhile are kept.
    issue = json.loads(gh("issue", "view", str(args.issue), "--json", "body,labels"))
    current_labels = {label["name"] for label in issue["labels"]}
    new_body = f"{strip_old_plan(issue.get('body') or '')}\n\n{plan}\n".lstrip()

    add = [issue_type, PLANNED_LABEL]
    remove = [name for name in (READY_LABEL, *TYPES) if name in current_labels and name not in add]

    if args.dry_run:
        print(new_body)
        print(f"--- labels: add {add}, remove {remove}", file=sys.stderr)
        return

    gh("issue", "edit", str(args.issue), "--body-file", "-", stdin=new_body)
    label_args = ["--add-label", ",".join(add)]
    if remove:
        label_args += ["--remove-label", ",".join(remove)]
    gh("issue", "edit", str(args.issue), *label_args)
    print(f"apply_implementation_plan: issue #{args.issue} planned as {issue_type}")


if __name__ == "__main__":
    main()
