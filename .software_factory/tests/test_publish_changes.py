import json
import subprocess

import pytest

import publish_changes
from factorylib import contract


def run(*cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repos(tmp_path):
    """A remote (bare) repository with one commit on main, and a checkout of it, as the runner has."""
    remote = tmp_path / "remote.git"
    run("git", "init", "--quiet", "--bare", "--initial-branch=main", str(remote))
    seed = tmp_path / "seed"
    run("git", "init", "--quiet", "--initial-branch=main", str(seed))
    (seed / "app.py").write_text("print('hi')\n")
    (seed / "tests").mkdir()
    (seed / "tests" / "test_old.py").write_text("def test_old(): pass\n")
    run("git", "add", ".", cwd=seed)
    run("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "init", cwd=seed)
    run("git", "push", "--quiet", str(remote), "main", cwd=seed)
    checkout = tmp_path / "repo"
    run("git", "clone", "--quiet", str(remote), str(checkout))
    return remote, checkout


def publish(monkeypatch, checkout, *args):
    monkeypatch.setattr("sys.argv", ["publish_changes.py", "--repo", str(checkout), *args])
    publish_changes.main()


def remote_files(remote, branch):
    return run("git", "--git-dir", str(remote), "ls-tree", "-r", "--name-only", branch).splitlines()


def test_commits_and_pushes_test_files_but_not_caches(monkeypatch, repos, tmp_path):
    remote, checkout = repos
    (checkout / "tests" / "test_new.py").write_text("def test_new(): assert False\n")
    (checkout / "tests" / "__pycache__").mkdir()
    (checkout / "tests" / "__pycache__" / "test_new.cpython-312.pyc").write_bytes(b"\0")
    (checkout / ".venv" / "bin").mkdir(parents=True)
    (checkout / ".venv" / "bin" / "python").write_text("")
    out = tmp_path / "out"
    publish(monkeypatch, checkout, "--branch", "agent/issue-4", "--message", "test: add tests for #4",
            "--allow", "tests/", "--out-dir", str(out))
    assert "tests/test_new.py" in remote_files(remote, "agent/issue-4")
    assert not any("__pycache__" in f or ".venv" in f for f in remote_files(remote, "agent/issue-4"))
    assert (out / "files").read_text() == "tests/test_new.py\n"
    assert (out / "branch").read_text() == "agent/issue-4\n"
    head = run("git", "--git-dir", str(remote), "rev-parse", "agent/issue-4")
    assert (out / "head_sha").read_text().strip() == head
    log = run("git", "--git-dir", str(remote), "log", "-1", "--format=%an|%s", "agent/issue-4")
    assert log == "github-actions[bot]|test: add tests for #4"
    assert remote_files(remote, "main") == ["app.py", "tests/test_old.py"]  # main is untouched


def test_refuses_files_outside_the_allowed_folders(monkeypatch, repos):
    remote, checkout = repos
    (checkout / "tests" / "test_new.py").write_text("x\n")
    (checkout / "app.py").write_text("changed\n")
    with pytest.raises(SystemExit):
        publish(monkeypatch, checkout, "--branch", "agent/issue-4", "--message", "m", "--allow", "tests/")
    assert run("git", "--git-dir", str(remote), "branch", "--list", "agent/issue-4") == ""


def test_refuses_forbidden_folders(monkeypatch, repos):
    remote, checkout = repos
    (checkout / ".github" / "workflows").mkdir(parents=True)
    (checkout / ".github" / "workflows" / "evil.yml").write_text("on: push\n")
    with pytest.raises(SystemExit):
        publish(monkeypatch, checkout, "--branch", "agent/issue-4", "--message", "m", "--forbid", ".github/ .software_factory/")
    assert run("git", "--git-dir", str(remote), "branch", "--list", "agent/issue-4") == ""


def test_a_deleted_file_counts_as_a_change(monkeypatch, repos):
    _, checkout = repos
    (checkout / "app.py").unlink()  # outside tests/
    with pytest.raises(SystemExit):
        publish(monkeypatch, checkout, "--branch", "agent/issue-4", "--message", "m", "--allow", "tests/")


def test_refuses_when_nothing_changed(monkeypatch, repos):
    _, checkout = repos
    (checkout / "tests" / "__pycache__").mkdir()
    (checkout / "tests" / "__pycache__" / "x.pyc").write_bytes(b"\0")  # junk only
    with pytest.raises(SystemExit):
        publish(monkeypatch, checkout, "--branch", "agent/issue-4", "--message", "m")


def test_pushes_only_to_agent_branches(monkeypatch, repos):
    remote, checkout = repos
    (checkout / "app.py").write_text("changed\n")
    with pytest.raises(SystemExit):
        publish(monkeypatch, checkout, "--branch", "main", "--message", "m")
    assert remote_files(remote, "main") == ["app.py", "tests/test_old.py"]


def test_hooks_in_the_checkout_never_run(monkeypatch, repos, tmp_path):
    _, checkout = repos
    marker = tmp_path / "hook-ran"
    for hook in ("pre-commit", "commit-msg", "pre-push"):
        path = checkout / ".git" / "hooks" / hook
        path.write_text(f"#!/bin/sh\ntouch {marker}\n")
        path.chmod(0o755)
    (checkout / "app.py").write_text("changed\n")
    publish(monkeypatch, checkout, "--branch", "agent/issue-4", "--message", "m")
    assert not marker.exists()


def test_commit_message_from_a_developer_result(monkeypatch, repos, samples, tmp_path):
    remote, checkout = repos
    output = samples[("developer", "done")]
    output["result"]["pr_title"] = "feat: export\n\nreports as CSV"
    result = tmp_path / "developer.json"
    result.write_text(json.dumps(contract.envelope("developer", "claude", output)))
    (checkout / "app.py").write_text("changed\n")
    publish(monkeypatch, checkout, "--branch", "agent/issue-4", "--result", str(result),
            "--forbid", ".github/ .software_factory/")
    subject = run("git", "--git-dir", str(remote), "log", "-1", "--format=%s", "agent/issue-4")
    assert subject == "feat: export reports as CSV"
