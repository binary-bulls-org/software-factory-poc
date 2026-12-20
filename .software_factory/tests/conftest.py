import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

# One valid model answer per agent and status, as the contracts in .software_factory/agents/<agent>/contract.json describe them.
SAMPLES = {
    ("spec_planner", "asking"): {
        "status": "asking",
        "summary": "Asked about the export format",
        "result": {
            "reply": "@anna I understood you want CSV. Should empty reports produce a file?",
            "spec_so_far": {"type": "feature", "goal": "Export reports as CSV", "open_questions": ["Empty reports?"]},
        },
    },
    ("spec_planner", "final"): {
        "status": "final",
        "summary": "Specification complete",
        "result": {
            "reply": "The specification is complete.",
            "spec": {
                "type": "feature",
                "goal": "Users can download a report as CSV.",
                "acceptance_criteria": ["An empty report produces a CSV with only the header row"],
                "out_of_scope": ["Excel export"],
                "assumptions": [],
            },
        },
    },
    ("implementation_planner", "ready"): {
        "status": "ready",
        "summary": "Plan: CSV export",
        "result": {
            "goal": "Add CSV export.",
            "acceptance_criteria": ["Empty report gives a header-only CSV"],
            "files": [{"path": "app/export.py", "change": "add to_csv()"}],
            "steps": ["Add to_csv()", "Add the endpoint"],
            "tests": [{"path": "tests/test_export.py", "description": "empty report", "covers": "Empty report gives a header-only CSV"}],
            "assumptions": [],
            "out_of_scope": ["Excel"],
        },
    },
    ("implementation_planner", "needs_info"): {
        "status": "needs_info",
        "summary": "Questions about the format",
        "result": {
            "clear": "The export goes on the report page.",
            "questions": [{"question": "CSV or XLSX?", "recommended_answer": "CSV, it is simpler."}],
        },
    },
    ("test_writer", "tests_written"): {
        "status": "tests_written",
        "summary": "1 test written",
        "result": {
            "tests": [{"path": "tests/test_export.py", "name": "test_empty_report", "covers": "Empty report gives a header-only CSV"}],
            "run_command": "pytest tests/test_export.py",
            "outcome": "1 new test fails because to_csv() does not exist yet.",
            "notes": [],
        },
    },
    ("test_writer", "blocked"): {
        "status": "blocked",
        "summary": "No plan",
        "result": {"reason": "There is no implementation plan."},
    },
    ("developer", "done"): {
        "status": "done",
        "summary": "CSV export added",
        "result": {
            "summary": "Adds CSV export; the new tests pass.",
            "pr_title": "feat: export reports as CSV",
            "pr_body": "Adds `to_csv()` and the export endpoint. Checked with `pytest tests/test_export.py`.",
        },
    },
    ("developer", "stopped"): {
        "status": "stopped",
        "summary": "Unclear issue",
        "result": {"reason": "The issue does not say where the button goes."},
    },
    ("reviewer", "approve"): {
        "status": "approve",
        "summary": "Approved",
        "result": {
            "summary": "Adds CSV export as asked.",
            "criteria": [{"criterion": "Empty report gives a header-only CSV", "met": True, "reason": "tested"}],
            "findings": [],
        },
    },
    ("reviewer", "changes_requested"): {
        "status": "changes_requested",
        "summary": "1 finding",
        "result": {
            "summary": "Mostly fine.",
            "criteria": [{"criterion": "Quotes values with commas", "met": False, "reason": "not handled"}],
            "findings": [{"path": "app/export.py", "line": 12, "problem": "commas are not quoted", "fix": "use csv.writer"}],
        },
    },
}


@pytest.fixture
def samples():
    import copy

    return copy.deepcopy(SAMPLES)


@pytest.fixture(autouse=True)
def permissions(monkeypatch):
    """Stands in for the permission API: the logins listed here may write, everybody else only reads."""
    from factorylib import access

    writers = {"anna"}
    monkeypatch.setattr(access, "permission", lambda login: "write" if login in writers else "read")
    return writers
