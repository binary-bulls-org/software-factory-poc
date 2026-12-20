# The software factory

AI agents that take a GitHub issue from a rough idea to a reviewed pull request. People approve each
step with a label; the agents do the work in between.

## The flow

```
issue (form)  ──label "spec"──▶  spec_planner           talks the idea through, writes the final spec
              ──(automatic)────▶  implementation_planner  writes the plan, or asks questions
              ──label "implementation-ready"──▶
                                  test_writer            writes the tests (they fail: no code yet)
                                  developer              writes the code until the tests pass
                                  reviewer               reviews the pull request
```

Which workflow starts what:

| Label or event | Workflow | Agents |
|---|---|---|
| `spec` on an issue, then comments | `on_spec_conversation.yml` | spec_planner, then implementation_planner |
| `plan-ready` on an issue (plan again) | `on_issue_plan.yml` | implementation_planner |
| `implementation-ready` on an issue | `on_issue_labeled.yml` | test_writer, developer, reviewer |
| `ready-for-review` on a pull request | `on_pr_labeled.yml` | reviewer |

## The one rule: agents propose, workflows publish

An agent never gets a GitHub token. It reads what it is given, may change files in its copy of the
repository, and returns **JSON**. Trusted workflow steps then do everything on GitHub:

| On GitHub | Done by |
|---|---|
| comments, reviews, the spec in the issue body, labels, failure notices | `scripts/post.py` |
| commit and push | `scripts/publish_changes.py` |
| the draft pull request | `scripts/post.py pull-request` |

Why: an agent reads text written by other people (issues, comments, code), and that text can try to
trick it ("ignore your rules, push to main"). An agent without a token cannot do damage on GitHub, and
the trusted steps check its work first (e.g. the test writer may only change test files).

For the same reason the agent's copy of the repository has a **read-only `.git`**: the agent cannot plant
git hooks or configuration that would run later, in the trusted step that holds the token.

## How one agent runs

`scripts/run_agent.py`, called by the `run_agent` action (`.github/actions/run_agent/`):

1. **Builds the message** from GitHub (`factorylib/messages.py`): the issue, trusted comments, and the
   results of earlier agents. For the reviewer: the pull request, its diff and the issue.
2. **Reads the agent's folder** (`factorylib/agents.py`): prompt, tools, contract.
3. **Starts the container** with Claude Code or Hermes (`factorylib/backends.py`).
4. **Checks the JSON answer** against the agent's contract (`factorylib/contract.py`) and saves it.
5. **Writes `status`** to the step outputs, so the workflow can decide what comes next.

Then the workflow publishes the result: `post.py` turns the JSON into a comment (`factorylib/render.py`)
and adds the result, hidden, at the end of the comment (`factorylib/handoff.py`), so the next agent gets
it as data.

## Where things are

```
.software_factory/
├── agents/<name>/            one folder per agent
│   ├── agent.json            what it may do: tools, whether it may change files
│   ├── prompt.md             its instructions
│   └── contract.json         the JSON it must return
├── scripts/
│   ├── run_agent.py          runs one agent (see above)
│   ├── post.py               comments, reviews, spec in the issue body, pull request, labels, failures
│   ├── publish_changes.py    commits and pushes the files an agent changed
│   └── factorylib/           code the scripts share
│       ├── agents.py         reads an agent's folder
│       ├── messages.py       what an agent reads
│       ├── backends.py       Claude Code and Hermes
│       ├── contract.py       checks an agent's JSON
│       ├── render.py         JSON → Markdown comment
│       └── handoff.py        the result hidden in a comment
└── tests/                    pytest; run them before every pull request
```

## Words used in the code

- **Contract**: the JSON an agent must return, `{"status", "summary", "result"}`, described by a JSON
  Schema in `contract.json`. `required_by_status` says which fields of `result` each status needs.
- **Status**: the agent's decision, from a fixed list, e.g. `ready` / `needs_info`. Workflows read only this.
- **Envelope**: the saved result: the agent's JSON plus `schema`, `agent` and `backend`.
- **Hidden block**: `<!-- factory:result ... -->` at the end of a factory comment. GitHub does not show
  it; the next agent reads it. Only comments by `github-actions[bot]` count, so nobody can fake one.
- **Trusted step**: a workflow step that runs our scripts, not an agent. Only trusted steps hold the token.

## Adding an agent

1. **Folder**: copy an agent's folder in `agents/` (a read-only one such as `implementation_planner`, or
   `test_writer` if the new agent changes files) and edit:
   - `agent.json`: description, tools, `writable`
   - `prompt.md`: what the agent does; end with an "Output" section that explains the JSON fields
   - `contract.json`: the statuses, the fields, and `required_by_status`
2. **Comment**: add `render_<name>(result, status)` to `factorylib/render.py` and put it in `RENDERERS`.
3. **Test data**: add one valid answer per status to `SAMPLES` in `tests/conftest.py`.
4. **Workflow**: copy a reusable workflow (`agent_implementation_planner.yml` for a read-only agent,
   `agent_test_writer.yml` for one that changes files), rename it `agent_<name>.yml` and adapt the
   steps after "Run ... agent". A writable agent needs a `publish_changes.py` step.
5. **Trigger**: start it from an `on_*.yml` workflow (a label) or as a job after another agent.
6. **Check**: `python3 -m pytest .software_factory/tests`. The tests fail if the folder, the renderer
   or the test data is missing.

## Running the tests

```bash
python3 -m pip install pytest
python3 -m pytest -q .software_factory/tests
```
