import pytest

import check_access
from factorylib import access, messages

# Taken before the autouse fixture replaces it.
REAL_PERMISSION = access.permission


@pytest.fixture
def api(monkeypatch):
    """The real permission() on a faked `gh`."""
    answers: dict[str, str] = {}

    def run(cmd, **kwargs):
        login = cmd[2].split("/")[-2]
        found = answers.get(login)
        return type("Result", (), {"returncode": 0 if found else 1, "stdout": f"{found}\n", "stderr": "HTTP 403"})()

    REAL_PERMISSION.cache_clear()
    monkeypatch.setattr(access.subprocess, "run", run)
    monkeypatch.setattr(access, "permission", REAL_PERMISSION)
    return answers


@pytest.mark.parametrize("permission, allowed", [("admin", True), ("write", True), ("read", False), ("none", False)])
def test_only_write_access_counts(api, permission, allowed):
    api["anna"] = permission
    assert access.has_write_access("anna") is allowed


def test_no_answer_means_no_access(api):
    assert access.has_write_access("anna") is False


def test_apps_are_not_asked_about(api):
    assert access.has_write_access("app/dependabot") is False


def test_a_private_member_is_trusted_whatever_the_association_says(api):
    api["kamil"] = "write"
    assert messages.trusted({"author": {"login": "kamil"}, "authorAssociation": "CONTRIBUTOR"})


def test_a_member_who_may_only_read_is_not_trusted(api):
    api["reader"] = "read"
    assert not messages.trusted({"author": {"login": "reader"}, "authorAssociation": "MEMBER"})


def test_the_step_reports_the_answer(api, monkeypatch, tmp_path):
    api["anna"] = "write"
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setattr("sys.argv", ["check_access.py", "--user", "anna"])
    check_access.main()
    assert output.read_text() == "allowed=true\n"


def test_the_step_fails_when_github_does_not_answer(api, monkeypatch):
    monkeypatch.setattr("sys.argv", ["check_access.py", "--user", "anna"])
    with pytest.raises(SystemExit) as error:
        check_access.main()
    assert error.value.code == 1
