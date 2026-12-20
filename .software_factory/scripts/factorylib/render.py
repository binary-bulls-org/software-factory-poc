"""Markdown for people, rendered from agent results.

The model returns data; the layout of every comment is decided here, so it is always the same and no
workflow has to parse it. Workflows add their own heading and note (they know which step of the process
the comment belongs to); this module renders the agent's part.
"""

from __future__ import annotations

from typing import Callable

# Text in results comes from a model; these markers are used by the workflows and must not appear in it.
_RESERVED = ("<!-- final-spec:start -->", "<!-- final-spec:end -->")


def _clean(text) -> str:
    text = str(text or "").strip()
    for marker in _RESERVED:
        text = text.replace(marker, "")
    return text


def _bullets(items, empty: str = "None") -> list[str]:
    items = [_clean(item) for item in (items or []) if _clean(item)]
    return [f"- {item}" for item in items] or [f"- {empty}"]


def _checklist(items) -> list[str]:
    return [f"- [ ] {_clean(item)}" for item in (items or []) if _clean(item)] or ["- None"]


def _section(title: str, lines: list[str]) -> list[str]:
    return [f"#### {title}", *lines, ""]


def render_spec(spec: dict) -> str:
    """The final specification, as it goes into the issue description."""
    lines = [
        "## Final spec",
        "",
        f"**Type:** {_clean(spec.get('type'))}",
        "",
        f"**Goal:** {_clean(spec.get('goal'))}",
        "",
        *_section("Acceptance criteria", _checklist(spec.get("acceptance_criteria"))),
        *_section("Out of scope", _bullets(spec.get("out_of_scope"))),
        *_section("Assumptions", _bullets(spec.get("assumptions"))),
    ]
    return "\n".join(lines).rstrip()


def _spec_so_far(spec: dict) -> list[str]:
    labels = [
        ("type", "Type"), ("goal", "Goal"), ("behaviour", "Behaviour"),
        ("acceptance_criteria", "Acceptance criteria"), ("out_of_scope", "Out of scope"),
        ("constraints", "Constraints"), ("open_questions", "Open questions"),
    ]
    lines = []
    for key, label in labels:
        value = spec.get(key)
        if isinstance(value, list):
            items = [_clean(item) for item in value if _clean(item)]
            if items:
                lines.append(f"- **{label}:**")
                lines += [f"  - {item}" for item in items]
        elif _clean(value):
            lines.append(f"- **{label}:** {_clean(value)}")
    return ["**Spec so far**", *lines] if lines else []


def spec_planner(result: dict, status: str) -> str:
    parts = [_clean(result.get("reply"))]
    if status == "final" and result.get("spec"):
        parts.append(render_spec(result["spec"]))
    elif result.get("spec_so_far"):
        parts.append("\n".join(_spec_so_far(result["spec_so_far"])))
    return "\n\n".join(part for part in parts if part)


def implementation_planner(result: dict, status: str) -> str:
    if status == "needs_info":
        questions = []
        for index, item in enumerate(result.get("questions") or [], start=1):
            line = f"{index}. {_clean(item.get('question'))}"
            if _clean(item.get("recommended_answer")):
                line += f" Recommended answer: {_clean(item.get('recommended_answer'))}"
            questions.append(line)
        lines = [
            *_section("What is clear", [_clean(result.get("clear"))]),
            *_section("Questions", questions or ["None"]),
        ]
        return "\n".join(lines).rstrip()
    files = [f"- `{_clean(item.get('path'))}`: {_clean(item.get('change'))}" for item in result.get("files") or []]
    steps = [f"{index}. {_clean(step)}" for index, step in enumerate(result.get("steps") or [], start=1)]
    tests = [
        f"- `{_clean(item.get('path'))}`: {_clean(item.get('description'))} → covers \"{_clean(item.get('covers'))}\""
        for item in result.get("tests") or []
    ]
    lines = [
        *_section("Goal", [_clean(result.get("goal"))]),
        *_section("Acceptance criteria", _checklist(result.get("acceptance_criteria"))),
        *_section("Files to change", files or ["- None"]),
        *_section("Steps", steps or ["None"]),
        *_section("Tests to write", tests or ["- None"]),
        *_section("Assumptions", _bullets(result.get("assumptions"))),
        *_section("Out of scope", _bullets(result.get("out_of_scope"))),
    ]
    return "\n".join(lines).rstrip()


def test_writer(result: dict, status: str) -> str:
    if status == "blocked":
        return "\n".join(_section("Reason", [_clean(result.get("reason"))])).rstrip()
    tests = [
        f"- `{_clean(item.get('path'))}`: `{_clean(item.get('name'))}` → covers \"{_clean(item.get('covers'))}\""
        for item in result.get("tests") or []
    ]
    lines = [
        *_section("Tests", tests or ["- None"]),
        *_section("How to run", [f"`{_clean(result.get('run_command'))}`"]),
        *_section("Result", [_clean(result.get("outcome"))]),
        *_section("Notes for the developer", _bullets(result.get("notes"))),
    ]
    return "\n".join(lines).rstrip()


def developer(result: dict, status: str) -> str:
    if status == "stopped":
        return f"**The developer agent stopped.** {_clean(result.get('reason'))}"
    return _clean(result.get("summary"))


def reviewer(result: dict, status: str) -> str:
    verdict = "approve" if status == "approve" else "changes requested"
    criteria = [
        f"- {_clean(item.get('criterion'))}: **{'met' if item.get('met') else 'not met'}**"
        + (f" ({_clean(item.get('reason'))})" if _clean(item.get("reason")) else "")
        for item in result.get("criteria") or []
    ]
    findings = []
    for item in result.get("findings") or []:
        where = _clean(item.get("path"))
        if item.get("line"):
            where += f":{item['line']}"
        line = f"- `{where}`: {_clean(item.get('problem'))}"
        if _clean(item.get("fix")):
            line += f" → {_clean(item.get('fix'))}"
        findings.append(line)
    lines = [
        f"**Verdict:** {verdict}",
        "",
        *_section("Summary", [_clean(result.get("summary"))]),
        *_section("Acceptance criteria", criteria or ["- None"]),
        *_section("Findings", findings or ["None"]),
    ]
    return "\n".join(lines).rstrip()


RENDERERS: dict[str, Callable[[dict, str], str]] = {
    "spec_planner": spec_planner,
    "implementation_planner": implementation_planner,
    "test_writer": test_writer,
    "developer": developer,
    "reviewer": reviewer,
}


def render(data: dict) -> str:
    """Markdown for a stored result (an envelope from run_agent.py)."""
    renderer = RENDERERS.get(data["agent"])
    if renderer is None:
        return _clean(data.get("summary"))
    return renderer(data.get("result") or {}, data["status"]).strip()
