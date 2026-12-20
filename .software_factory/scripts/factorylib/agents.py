"""The factory's agents. Each agent is one folder in .software_factory/agents/:

    .software_factory/agents/<name>/
        agent.json      what the agent may do: its tools for each backend, and whether it may change files
        prompt.md       its system prompt: who it is, what to do, what to return
        contract.json   the JSON it must return (see contract.py)

To add an agent, see .software_factory/README.md.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from factorylib import contract

AGENTS_DIR = Path(__file__).resolve().parents[2] / "agents"


@dataclass
class Agent:
    """One agent, as read from its folder."""
    name: str
    description: str
    tools: dict  # tools for each backend, e.g. {"claude": "Read,Grep,Glob", "hermes": "file"}
    writable: bool  # True: may change the files of the checkout (never .git)
    prompt: str
    contract: dict


def agent_names(agents_dir: Path = AGENTS_DIR) -> list[str]:
    """The names of all agents (one folder each)."""
    return sorted(folder.name for folder in agents_dir.iterdir() if (folder / "agent.json").is_file())


def load_agent(name: str, agents_dir: Path = AGENTS_DIR) -> Agent:
    """Read an agent's folder. Raises SystemExit when the folder or one of its files is missing."""
    folder = agents_dir / name
    for file in ("agent.json", "prompt.md", "contract.json"):
        if not (folder / file).is_file():
            raise SystemExit(f"agent '{name}': {folder / file} is missing")
    config = json.loads((folder / "agent.json").read_text(encoding="utf-8"))
    return Agent(
        name=name,
        description=config["description"],
        tools=config["tools"],
        writable=config["writable"],
        prompt=(folder / "prompt.md").read_text(encoding="utf-8"),
        contract=contract.load_contract(folder / "contract.json"),
    )
