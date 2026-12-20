"""Comments for people, made from agent results.

An agent returns data (JSON). This file decides how that data looks on GitHub, so every comment has the
same layout and no workflow has to parse text. There is one function per agent, and a few small helpers
at the top that build Markdown pieces.

To add an agent: write a function render_<agent>(result, status) that returns Markdown, and add it to
RENDERERS at the bottom. `result` is the agent's "result" object; it was already checked against the
agent's contract, so the fields the contract requires are there.
"""

from __future__ import annotations

# --- Helpers: small Markdown pieces ---------------------------------------------------------------------


def clean_text(value) -> str:
    """A value as text, without spaces around it. A missing value becomes ""."""
    if value is None:
        return ""
    return str(value).strip()


def create_bullet_list(items, empty: str = "None") -> list[str]:
    """["a", "b"]  ->  ["- a", "- b"]        []  ->  ["- None"]"""
    lines = []
    for item in items or []:
        if clean_text(item):
            lines.append(f"- {clean_text(item)}")
    if not lines:
        lines.append(f"- {empty}")
    return lines


def create_checklist(items) -> list[str]:
    """["a", "b"]  ->  ["- [ ] a", "- [ ] b"]        []  ->  ["- None"]"""
    lines = []
    for item in items or []:
        if clean_text(item):
            lines.append(f"- [ ] {clean_text(item)}")
    if not lines:
        lines.append("- None")
    return lines


def create_numbered_list(items) -> list[str]:
    """["a", "b"]  ->  ["1. a", "2. b"]        []  ->  ["None"]"""
    lines = []
    for number, item in enumerate(items or [], start=1):
        lines.append(f"{number}. {clean_text(item)}")
    if not lines:
        lines.append("None")
    return lines


def create_section(title: str, lines: list[str]) -> str:
    """A small heading with lines under it:

        #### Title
        line 1
        line 2
    """
    return "\n".join([f"#### {title}", *lines])


def join_blocks(blocks: list[str]) -> str:
    """Blocks of Markdown, one empty line between them. Empty blocks are left out."""
    return "\n\n".join(block for block in blocks if block)


# --- spec_planner ---------------------------------------------------------------------------------------

SPEC_SO_FAR_LABELS = [
    ("type", "Type"),
    ("goal", "Goal"),
    ("behaviour", "Behaviour"),
    ("acceptance_criteria", "Acceptance criteria"),
    ("out_of_scope", "Out of scope"),
    ("constraints", "Constraints"),
    ("open_questions", "Open questions"),
]


def render_spec_so_far(spec: dict) -> str:
    """The spec while the conversation goes on. Only what is known so far:

        **Spec so far**
        - **Goal:** Export reports as CSV
        - **Open questions:**
          - Empty reports?
    """
    lines = []
    for key, label in SPEC_SO_FAR_LABELS:
        value = spec.get(key)
        if isinstance(value, list):
            if value:
                lines.append(f"- **{label}:**")
                for item in value:
                    lines.append(f"  - {clean_text(item)}")
        elif clean_text(value):
            lines.append(f"- **{label}:** {clean_text(value)}")
    if not lines:
        return ""
    return "\n".join(["**Spec so far**", *lines])


def render_final_spec(spec: dict) -> str:
    """The final specification. It also goes into the issue description (post.py set-spec-body):

        ## Final spec

        **Type:** feature

        **Goal:** Users can download a report as CSV.

        #### Acceptance criteria
        - [ ] An empty report produces a CSV with only the header row
        ...
    """
    return join_blocks([
        "## Final spec",
        f"**Type:** {clean_text(spec['type'])}",
        f"**Goal:** {clean_text(spec['goal'])}",
        create_section("Acceptance criteria", create_checklist(spec["acceptance_criteria"])),
        create_section("Out of scope", create_bullet_list(spec["out_of_scope"])),
        create_section("Assumptions", create_bullet_list(spec["assumptions"])),
    ])


def render_spec_planner(result: dict, status: str) -> str:
    """The reply, then the spec so far (status "asking") or the final spec (status "final")."""
    blocks = [clean_text(result["reply"])]
    if status == "final":
        blocks.append(render_final_spec(result["spec"]))
    elif result.get("spec_so_far"):
        blocks.append(render_spec_so_far(result["spec_so_far"]))
    return join_blocks(blocks)


# --- implementation_planner -----------------------------------------------------------------------------


def render_implementation_planner(result: dict, status: str) -> str:
    """The plan (status "ready"), or what is clear and the questions (status "needs_info"):

        #### Goal
        Add CSV export.

        #### Files to change
        - `app/export.py`: add to_csv()

        #### Tests to write
        - `tests/test_export.py`: empty report → covers "Empty report gives a header-only CSV"
        ...
    """
    if status == "needs_info":
        questions = []
        for number, item in enumerate(result["questions"], start=1):
            question = clean_text(item["question"])
            answer = clean_text(item["recommended_answer"])
            questions.append(f"{number}. {question} Recommended answer: {answer}")
        return join_blocks([
            create_section("What is clear", [clean_text(result["clear"])]),
            create_section("Questions", questions),
        ])

    files = []
    for item in result["files"]:
        files.append(f"- `{clean_text(item['path'])}`: {clean_text(item['change'])}")

    tests = []
    for item in result["tests"]:
        path = clean_text(item["path"])
        description = clean_text(item["description"])
        covers = clean_text(item["covers"])
        tests.append(f'- `{path}`: {description} → covers "{covers}"')

    return join_blocks([
        create_section("Goal", [clean_text(result["goal"])]),
        create_section("Acceptance criteria", create_checklist(result["acceptance_criteria"])),
        create_section("Files to change", files or ["- None"]),
        create_section("Steps", create_numbered_list(result["steps"])),
        create_section("Tests to write", tests or ["- None"]),
        create_section("Assumptions", create_bullet_list(result["assumptions"])),
        create_section("Out of scope", create_bullet_list(result["out_of_scope"])),
    ])


# --- test_writer ----------------------------------------------------------------------------------------


def render_test_writer(result: dict, status: str) -> str:
    """The tests and how to run them (status "tests_written"), or why it stopped (status "blocked"):

        #### Tests
        - `tests/test_export.py`: `test_empty_report` → covers "Empty report gives a header-only CSV"

        #### How to run
        `pytest tests/test_export.py`
        ...
    """
    if status == "blocked":
        return create_section("Reason", [clean_text(result["reason"])])

    tests = []
    for item in result["tests"]:
        path = clean_text(item["path"])
        name = clean_text(item["name"])
        covers = clean_text(item["covers"])
        tests.append(f'- `{path}`: `{name}` → covers "{covers}"')

    return join_blocks([
        create_section("Tests", tests),
        create_section("How to run", [f"`{clean_text(result['run_command'])}`"]),
        create_section("Result", [clean_text(result["outcome"])]),
        create_section("Notes for the developer", create_bullet_list(result["notes"])),
    ])


# --- developer ------------------------------------------------------------------------------------------


def render_developer(result: dict, status: str) -> str:
    """One or two sentences on the change (status "done"), or why it stopped (status "stopped")."""
    if status == "stopped":
        return f"**The developer agent stopped.** {clean_text(result['reason'])}"
    return clean_text(result["summary"])


# --- reviewer -------------------------------------------------------------------------------------------


def render_reviewer(result: dict, status: str) -> str:
    """The review:

        **Verdict:** changes requested

        #### Summary
        Mostly fine.

        #### Acceptance criteria
        - Quotes values with commas: **not met** (not handled)

        #### Findings
        - `app/export.py:12`: commas are not quoted → use csv.writer
    """
    if status == "approve":
        verdict = "approve"
    else:
        verdict = "changes requested"

    criteria = []
    for item in result["criteria"]:
        if item["met"]:
            met = "met"
        else:
            met = "not met"
        line = f"- {clean_text(item['criterion'])}: **{met}**"
        if clean_text(item["reason"]):
            line += f" ({clean_text(item['reason'])})"
        criteria.append(line)

    findings = []
    for item in result["findings"]:
        place = clean_text(item["path"])
        if item["line"]:
            place += f":{item['line']}"
        line = f"- `{place}`: {clean_text(item['problem'])}"
        if clean_text(item["fix"]):
            line += f" → {clean_text(item['fix'])}"
        findings.append(line)

    return join_blocks([
        f"**Verdict:** {verdict}",
        create_section("Summary", [clean_text(result["summary"])]),
        create_section("Acceptance criteria", criteria or ["- None"]),
        create_section("Findings", findings or ["None"]),
    ])


# --- Facts from the workflow (not from an agent) ---------------------------------------------------------


def render_pushed_commit(repo_url: str, branch: str, start: str, head: str, files: list[str]) -> str:
    """Where a pushed change is, with links (start and head are commit hashes, before and after the push):

        - **Branch:** [`agent/issue-4`](https://github.com/o/r/tree/agent/issue-4), commit [`a1b2c3d`](...)
        - **Changes:** [1234567...a1b2c3d](https://github.com/o/r/compare/1234567...a1b2c3d)
        - **Files:**
          - `tests/test_export.py`
    """
    short_start = start[:7]
    short_head = head[:7]
    lines = [
        f"- **Branch:** [`{branch}`]({repo_url}/tree/{branch}), commit [`{short_head}`]({repo_url}/commit/{head})",
        f"- **Changes:** [{short_start}...{short_head}]({repo_url}/compare/{start}...{head})",
        "- **Files:**",
    ]
    for file in files:
        lines.append(f"  - `{file}`")
    return "\n".join(lines)


# --- Which function renders which agent ------------------------------------------------------------------

RENDERERS = {
    "spec_planner": render_spec_planner,
    "implementation_planner": render_implementation_planner,
    "test_writer": render_test_writer,
    "developer": render_developer,
    "reviewer": render_reviewer,
}


def render(data: dict) -> str:
    """Markdown for a stored result (the envelope run_agent.py writes)."""
    renderer = RENDERERS.get(data["agent"])
    if renderer is None:
        return clean_text(data.get("summary"))
    return renderer(data.get("result") or {}, data["status"]).strip()
