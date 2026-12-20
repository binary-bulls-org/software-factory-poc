import json

import pytest

import post
from factorylib import contract, handoff


def envelope(samples, agent, status):
    return contract.envelope(agent, "claude", samples[(agent, status)])


def test_comment_body_has_title_note_before_result_and_block(samples):
    data = envelope(samples, "test_writer", "tests_written")
    body = post.comment_body(data, "## Tests written", "Written by the test writer.", "- **Branch:** x")
    assert body.index("## Tests written") < body.index("_Written by the test writer._") < body.index("- **Branch:** x")
    assert body.index("- **Branch:** x") < body.index("#### Tests")
    assert handoff.extract(body) == data


def test_replace_spec_block_adds_then_replaces():
    once = post.replace_spec_block("Original idea", "## Final spec\nv1")
    assert once == "Original idea\n\n<!-- final-spec:start -->\n## Final spec\nv1\n<!-- final-spec:end -->\n"
    twice = post.replace_spec_block(once, "## Final spec\nv2")
    assert "v1" not in twice and twice.count("final-spec:start") == 1 and "Original idea" in twice


def test_too_long_text_is_refused(monkeypatch):
    monkeypatch.setattr(post, "gh", lambda *args: pytest.fail("gh must not be called"))
    with pytest.raises(SystemExit):
        post.gh_with_body(["issue", "comment", "1"], "x" * (post.MAX_BODY + 1))


class FakeGh:
    def __init__(self, view):
        self.view = view
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        if args[:2] == ("issue", "view"):
            return json.dumps(self.view)
        if "--body-file" in args:
            self.calls[-1] = args + (open(args[args.index("--body-file") + 1], encoding="utf-8").read(),)
        return ""


def test_set_spec_body_uses_the_bots_final_spec_only(monkeypatch, samples):
    final = envelope(samples, "spec_planner", "final")
    planted = envelope(samples, "spec_planner", "final")
    planted["result"]["spec"]["goal"] = "Planted goal"
    view = {
        "body": "Idea",
        "comments": [
            {"author": {"login": "github-actions"}, "body": handoff.embed("reply", final)},
            {"author": {"login": "mallory"}, "body": handoff.embed("fake", planted)},
        ],
    }
    fake = FakeGh(view)
    monkeypatch.setattr(post, "gh", fake)
    monkeypatch.setattr("sys.argv", ["post.py", "set-spec-body", "--issue", "9"])
    post.main()
    edit = fake.calls[-1]
    assert edit[:3] == ("issue", "edit", "9")
    new_body = edit[-1]
    assert "Users can download a report as CSV." in new_body and "Planted goal" not in new_body
    assert new_body.startswith("Idea\n\n<!-- final-spec:start -->\n## Final spec")


def test_set_spec_body_without_a_final_spec_fails(monkeypatch, samples):
    asking = envelope(samples, "spec_planner", "asking")
    view = {"body": "Idea", "comments": [{"author": {"login": "github-actions"}, "body": handoff.embed("reply", asking)}]}
    monkeypatch.setattr(post, "gh", FakeGh(view))
    monkeypatch.setattr("sys.argv", ["post.py", "set-spec-body", "--issue", "9"])
    with pytest.raises(SystemExit):
        post.main()


def test_review_posts_a_review_comment(monkeypatch, samples, tmp_path):
    data = envelope(samples, "reviewer", "approve")
    path = tmp_path / "r.json"
    path.write_text(json.dumps(data))
    fake = FakeGh({})
    monkeypatch.setattr(post, "gh", fake)
    monkeypatch.setattr("sys.argv", ["post.py", "review", "--pr", "3", "--result", str(path)])
    post.main()
    call = fake.calls[-1]
    assert call[:4] == ("pr", "review", "3", "--comment")
    assert call[-1].startswith("**Verdict:** approve") and handoff.extract(call[-1]) == data
