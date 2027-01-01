"""A single roster shared by the CLI, MCP, database and web interface."""
import json
from pathlib import Path
import re
import unicodedata

DEFAULT_AGENTS = {"codex": "Codex", "claude": "Claude", "gemini": "Gemini"}
RESERVED = {"me", "all", "inbox", "approval", "task", "constructor", "prototype"}
ID = re.compile(r"[a-z][a-z0-9_-]{0,31}")


def unique_keys(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ValueError(f"Duplicate key in board.json: {key!r}")
        obj[key] = value
    return obj


def read_roster(path):
    """Load a per-project roster. Missing files select the default agents."""
    if not path.exists():
        return DEFAULT_AGENTS.copy()
    config = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
    if not isinstance(config, dict) or set(config) != {"agents"}:
        raise ValueError('board.json must contain just the "agents" object.')
    agents = config["agents"]
    if not isinstance(agents, dict) or not 1 <= len(agents) <= 32:
        raise ValueError("Specify between 1 and 32 agents in board.json.")
    for key, label in agents.items():
        if not ID.fullmatch(key) or key in RESERVED:
            raise ValueError(f"Invalid or reserved agent ID: {key!r}")
        if not isinstance(label, str) or not 1 <= len(label.strip()) <= 45:
            raise ValueError(f"Use a display name of 1–45 characters for {key!r}.")
        if any(unicodedata.category(c).startswith("C") for c in label):
            raise ValueError("Display names must be printable.")
        agents[key] = label.strip()
    labels = {name.casefold() for name in agents.values()}
    if len(labels) != len(agents) or labels.intersection({"me", "all", "我", "所有人"}):
        raise ValueError("Use unique agent display names distinct from the user and all.")
    return agents


LABELS = read_roster(Path(__file__).resolve().with_name("board.json"))
AGENTS = tuple(LABELS)
