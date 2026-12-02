# Agent Knowledge Base

System of record for agent context. `AGENTS.md` in the repo root is the
entry point and routing table; it should point here for details.

Agents: start with `AGENTS.md`, then read the relevant file here before working.

## Contents

| File | Purpose | When to read |
|---|---|---|
| `architecture.md` | System layout, data model, URL map | Before structural changes or adding features |
| `conventions.md` | Coding patterns, commands, testing rules | Before writing any code |
| `design.md` | Visual rules for templates, CSS and TypeScript UI | Before touching UI |
| `quality.md` | Quality grade per domain, known gaps | When deciding what to improve |

## How to update

- `architecture.md`: when adding apps, models, routes or dependencies.
- `conventions.md`: when a pattern should be repeated, or an anti-pattern is found.
- `design.md`: when introducing a UI pattern not covered yet.
- `quality.md`: after significant changes (tests added, gaps closed).
