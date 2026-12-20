#!/usr/bin/env python3
"""Run one factory agent in the agent container and save its result.

  run_agent.py --agent test_writer --issue 4 --with-comments --image IMAGE --workspace repo --out result.json
  run_agent.py --agent reviewer --pr 9 --image IMAGE --workspace repo --out result.json

What happens:
1. The message is built from GitHub (factorylib/messages.py): the issue or the pull request.
2. The agent's folder is read (factorylib/agents.py): its prompt, tools and contract.
3. The agent runs in a container (Claude Code or Hermes, see factorylib/backends.py). The container gets
   the model's secret and the checkout at /workspace, nothing else: no GitHub token. The checkout is
   read-only, or for agents that change files writable except .git.
4. The agent's JSON answer is checked against its contract (factorylib/contract.py) and saved to --out.
   Its status is written to the step outputs (status=...), so workflow steps can use it.

The agent only proposes: trusted workflow steps act on the result (post.py comments and opens the pull
request, publish_changes.py commits and pushes the files an agent changed).

Needs: docker, gh (with GH_TOKEN, used here on the runner only), and the secret of one backend.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from factorylib import agents, backends, contract
from factorylib.messages import build_pr_message, build_user_message, fetch_issue, fetch_pr, fetch_pr_diff, linked_issue

TIMEOUT_SECONDS = 15 * 60
REPAIR_TIMEOUT_SECONDS = 5 * 60


def fail(message: str) -> None:
    """Stop with an error message (shown in the workflow log)."""
    raise SystemExit(f"run_agent: {message}")


def workspace_mounts(workspace: Path, writable: bool) -> list[str]:
    """docker run options that mount the checkout at /workspace.

    A writable checkout keeps .git read-only: the agent changes working files only, so the trusted step that
    commits them (publish_changes.py) runs git with the hooks and configuration actions/checkout wrote, not
    ones the agent planted.
    """
    if not writable:
        return ["-v", f"{workspace}:/workspace:ro"]
    if not (workspace / ".git").is_dir():
        fail(f"{workspace} has no .git directory to protect")
    return ["-v", f"{workspace}:/workspace", "-v", f"{workspace / '.git'}:/workspace/.git:ro"]


def docker_command(image: str, workspace: Path, writable: bool, secret_name: str, agent_cmd: list[str]) -> list[str]:
    """The full `docker run` command for one agent: mounts, the model's secret, image and agent command."""
    return [
        "docker", "run", "--rm", "-i",
        "--init",  # reap child processes (Hermes warns when it runs as PID 1)
        *workspace_mounts(workspace, writable),
        "-w", "/workspace",
        "-e", secret_name,  # the only variable the container gets; its value comes from this process
        image,
        *agent_cmd,
    ]


def run_container(cmd: list[str], stdin: str, timeout: int) -> str:
    """Run the container and return what the agent printed."""
    try:
        result = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        fail(f"agent timed out after {timeout // 60} minutes")
    if result.returncode != 0:
        # Claude Code and Hermes print some errors (e.g. authentication) to stdout, so show both.
        details = "\n".join(part for part in (result.stdout.strip(), result.stderr.strip()) if part)
        fail(f"agent exited with code {result.returncode}: {details[-2000:] or '(no output)'}")
    if not result.stdout.strip():
        fail("agent returned no output")
    return result.stdout.strip()


def check_secrets(text: str, secrets: dict[str, str]) -> None:
    """Never publish output that contains a secret (e.g. after a prompt injection)."""
    for name, value in secrets.items():
        if value in text:
            fail(f"agent output contains {name}; refusing to use it")


def valid_json(answer: str, agent_contract: dict) -> dict:
    """The JSON object in a Hermes answer, checked against the contract (raises contract.ContractError)."""
    output = backends.extract_json(answer)
    if output is None:
        raise contract.ContractError("no JSON object with a 'status' field in the answer")
    contract.validate(output, agent_contract)
    return output


def read_claude_answer(answer: str, agent: agents.Agent) -> dict:
    """Take the JSON out of Claude Code's answer and check it against the contract."""
    output = backends.parse_claude(answer)
    try:
        contract.validate(output, agent.contract)
    except contract.ContractError as error:
        fail(f"agent result does not match its contract: {error}")
    return output


def read_hermes_answer(answer: str, agent: agents.Agent, prompt: str, image: str, workspace: Path,
                       secret_name: str, secrets: dict[str, str]) -> dict:
    """Take the JSON out of Hermes's answer and check it; if it is wrong, ask Hermes once to fix it."""
    try:
        return valid_json(answer, agent.contract)
    except contract.ContractError as error:
        print(f"run_agent: result does not match the contract ({error}); asking once to fix it", file=sys.stderr)
        # Only the format is fixed: the agent's work is done. Read-only checkout and no shell, so this run
        # cannot change anything.
        repair_agent_cmd = backends.command("hermes", prompt, "file", agent.contract["schema"])
        repair_cmd = docker_command(image, workspace, False, secret_name, repair_agent_cmd)
        repair_stdin = backends.stdin("hermes", prompt, backends.repair_message(answer, str(error)))
        repaired = run_container(repair_cmd, repair_stdin, REPAIR_TIMEOUT_SECONDS)
        check_secrets(repaired, secrets)
        try:
            return valid_json(repaired, agent.contract)
        except contract.ContractError as error2:
            fail(f"agent result does not match its contract, even after one repair: {error2}")


def run_agent(name: str, message: str, image: str, workspace: Path) -> dict:
    """Run one agent and return its result (see contract.envelope)."""
    agent = agents.load_agent(name)
    backend, secret_name, secret = backends.choose_backend()
    secrets = {secret_name: secret}
    if os.environ.get("GH_TOKEN", "").strip():
        # The agent never gets this token; it is checked for anyway, in case it reached the agent another way.
        secrets["GH_TOKEN"] = os.environ["GH_TOKEN"].strip()

    prompt = agent.prompt
    if backend == "hermes":
        prompt += "\n\n" + backends.json_instructions(agent.contract["schema"])

    agent_cmd = backends.command(backend, prompt, agent.tools[backend], agent.contract["schema"])
    cmd = docker_command(image, workspace, agent.writable, secret_name, agent_cmd)
    print(f"run_agent: running {name} with {backend}", file=sys.stderr)
    answer = run_container(cmd, backends.stdin(backend, prompt, message), TIMEOUT_SECONDS)
    check_secrets(answer, secrets)

    if backend == "claude":
        output = read_claude_answer(answer, agent)
    else:
        output = read_hermes_answer(answer, agent, prompt, image, workspace, secret_name, secrets)

    result = contract.envelope(name, backend, output)
    # The first check covered the raw answer; this one covers the result exactly as it will be published.
    check_secrets(json.dumps(result, ensure_ascii=False), secrets)
    return result


def write_step_output(key: str, value: str) -> None:
    """Expose a value to the workflow as a step output (GITHUB_OUTPUT is set inside a workflow step)."""
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as file:
            file.write(f"{key}={value}\n")


def main() -> None:
    """Read the command line, build the message, run the agent and save its result."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--agent", required=True, help="agent name: a folder in .software_factory/agents/")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--issue", type=int, help="issue number")
    target.add_argument("--pr", type=int, help="pull request number")
    parser.add_argument("--image", required=True, help="agent image, e.g. ghcr.io/owner/repo/agent:latest")
    parser.add_argument("--out", required=True, type=Path, help="file to write the agent result to")
    parser.add_argument("--workspace", type=Path, required=True, help="the repository checkout to mount")
    parser.add_argument("--with-comments", action="store_true", help="also give the agent the issue's comments")
    args = parser.parse_args()

    if args.pr is not None:
        pr = fetch_pr(args.pr)
        number = linked_issue(pr)
        issue = fetch_issue(number, with_comments=True) if number else None
        message = build_pr_message(pr, fetch_pr_diff(args.pr), issue)
        what = f"pull request #{args.pr}"
    else:
        message = build_user_message(fetch_issue(args.issue, with_comments=args.with_comments))
        what = f"issue #{args.issue}"

    result = run_agent(args.agent, message, args.image, args.workspace.resolve())
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_step_output("status", result["status"])  # a value from the contract's list: no newlines
    print(f"run_agent: {args.agent} finished for {what} with status {result['status']}: {result['summary']}")


if __name__ == "__main__":
    main()
