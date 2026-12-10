"""Agent directory and API-key authentication.

An agent's groups decide which articles they can retrieve and which actions they can approve.
Groups are looked up here from the API key; a request can never claim them.
"""

from __future__ import annotations

import hmac
import json
from pathlib import Path

from pydantic import BaseModel, Field

from copilot.config import Settings


class Agent(BaseModel):
    id: str
    name: str
    groups: frozenset[str] = Field(min_length=1)


class AgentDirectory:
    def __init__(self, agents: list[Agent], keys: dict[str, str]):
        self.agents = {a.id: a for a in agents}
        unknown = set(keys) - set(self.agents)
        if unknown:
            raise ValueError(f"API keys configured for unknown agents: {sorted(unknown)}")
        self._keys = [(key, agent_id) for agent_id, key in keys.items()]

    def authenticate(self, presented: str | None) -> Agent | None:
        if not presented:
            return None
        found = None
        for key, agent_id in self._keys:  # compare against every key: no early exit on match
            if hmac.compare_digest(presented.encode(), key.encode()):
                found = agent_id
        return self.agents.get(found) if found else None


def _parse_keys(raw: str) -> dict[str, str]:
    keys: dict[str, str] = {}
    for pair in filter(None, (p.strip() for p in raw.split(","))):
        agent_id, sep, key = pair.partition(":")
        if not sep or not key:
            raise ValueError("COPILOT_AGENT_KEYS must look like 'agent_id:key,agent_id:key'")
        keys[agent_id.strip()] = key.strip()
    return keys


def load_directory(settings: Settings) -> AgentDirectory:
    data = json.loads(Path(settings.data_dir / "agents.json").read_text(encoding="utf-8"))
    agents = [Agent(**a) for a in data["agents"]]
    keys = _parse_keys(settings.agent_keys.get_secret_value())
    if not keys:
        if settings.env not in ("local", "test"):
            raise RuntimeError("COPILOT_AGENT_KEYS must be set outside local/test environments")
        keys = {a.id: f"local-{a.id}" for a in agents}
    return AgentDirectory(agents, keys)
