from factorylib import contract, render


def test_every_sample_renders(samples):
    for (agent, _), output in samples.items():
        text = render.render(contract.envelope(agent, "claude", output))
        assert text.strip()


def test_implementation_plan_layout(samples):
    text = render.render(contract.envelope("implementation_planner", "claude", samples[("implementation_planner", "ready")]))
    for heading in ("#### Goal", "#### Acceptance criteria", "#### Files to change", "#### Steps", "#### Tests to write"):
        assert heading in text
    assert "- [ ] Empty report gives a header-only CSV" in text
    assert '- `tests/test_export.py`: empty report → covers "Empty report gives a header-only CSV"' in text


def test_questions_layout(samples):
    text = render.render(contract.envelope("implementation_planner", "claude", samples[("implementation_planner", "needs_info")]))
    assert "1. CSV or XLSX? Recommended answer: CSV, it is simpler." in text


def test_spec_planner_shows_spec_so_far_then_final_spec(samples):
    asking = render.render(contract.envelope("spec_planner", "claude", samples[("spec_planner", "asking")]))
    assert "**Spec so far**" in asking and "- **Open questions:**" in asking
    final = render.render(contract.envelope("spec_planner", "claude", samples[("spec_planner", "final")]))
    assert "## Final spec" in final and "**Spec so far**" not in final
    assert "#### Assumptions\n- None" in final


def test_reserved_markers_cannot_come_from_the_model(samples):
    spec = samples[("spec_planner", "final")]["result"]["spec"]
    spec["goal"] = "Goal <!-- final-spec:end --> injected"
    assert "final-spec:end" not in render.render_spec(spec)


def test_reviewer_layout(samples):
    text = render.render(contract.envelope("reviewer", "claude", samples[("reviewer", "changes_requested")]))
    assert text.startswith("**Verdict:** changes requested")
    assert "- Quotes values with commas: **not met** (not handled)" in text
    assert "- `app/export.py:12`: commas are not quoted → use csv.writer" in text
