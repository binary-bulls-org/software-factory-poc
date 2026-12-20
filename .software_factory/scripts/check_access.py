#!/usr/bin/env python3
"""Workflow step: may this user start the agents? Writes allowed=true or allowed=false to the step outputs.

  check_access.py --user LOGIN

Needs GH_TOKEN and GH_REPO. Fails when GitHub does not answer, so that a broken check is visible as a red
run and does not look like a user without access.
"""

from __future__ import annotations

import argparse
import os
import sys

from factorylib import access


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--user", required=True, help="GitHub login")
    args = parser.parse_args()
    try:
        permission = access.permission(args.user)
    except access.AccessError as error:
        print(f"check_access: {error}", file=sys.stderr)
        sys.exit(1)
    allowed = "true" if permission in access.WRITE_PERMISSIONS else "false"
    print(f"check_access: {args.user} has permission '{permission}', allowed={allowed}")
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as file:
            file.write(f"allowed={allowed}\n")


if __name__ == "__main__":
    main()
