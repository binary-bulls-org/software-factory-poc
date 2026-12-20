"""Who may talk to the agents: people with write access to the repository.

The permission is asked from the API. The `author_association` of a comment does not tell it: an
organisation member whose membership is private is reported as CONTRIBUTOR, and a member who may only read
is reported as MEMBER.
"""

from __future__ import annotations

import functools
import re
import subprocess
import sys

# The API reports "maintain" as "write" and "triage" as "read".
WRITE_PERMISSIONS = ("admin", "write")

_LOGIN = re.compile(r"[A-Za-z0-9-]+")


class AccessError(Exception):
    """GitHub did not say what a user may do."""


@functools.lru_cache(maxsize=None)
def permission(login: str) -> str:
    """The user's permission on the repository of this run (GH_REPO): admin, write, read or none."""
    if not _LOGIN.fullmatch(login or ""):  # apps and deleted accounts are not users
        return "none"
    result = subprocess.run(
        ["gh", "api", f"repos/{{owner}}/{{repo}}/collaborators/{login}/permission", "--jq", ".permission"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise AccessError(f"could not read the permission of {login}: {result.stderr.strip()}")
    return result.stdout.strip()


def has_write_access(login: str) -> bool:
    """False also when GitHub does not answer: in doubt, the user is not trusted."""
    try:
        return permission(login) in WRITE_PERMISSIONS
    except AccessError as error:
        print(f"access: {error}", file=sys.stderr)
        return False
