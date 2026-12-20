"""Shared code for the factory scripts: agent result contracts, the handoff block and rendering.

Every agent returns one JSON object, `{"status", "summary", "result"}`, that matches the contract in
`.software_factory/agents/<agent>/contract.json`. `run_agent.py` validates it and wraps it in an envelope
(`schema`, `agent`, `backend`). Workflows read `status` only; people read Markdown rendered from the
result; later agents read the result from a hidden block in the factory's own comments.
"""

SCHEMA_VERSION = "factory.result/v1"
