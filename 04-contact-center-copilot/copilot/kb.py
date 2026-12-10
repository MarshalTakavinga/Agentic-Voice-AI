"""Knowledge-base articles and the agent groups allowed to read them."""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, Field


class Article(BaseModel):
    id: str
    slug: str
    title: str
    category: str
    groups: list[str] = Field(min_length=1)
    actions: list[str] = Field(default_factory=list)
    updated: str
    body: str

    def visible_to(self, groups: frozenset[str]) -> bool:
        return bool(groups.intersection(self.groups))

    @property
    def text(self) -> str:
        return f"{self.title}. {self.body}"

    def sentences(self) -> list[str]:
        return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", self.body) if s.strip()]


def load_articles(data_dir: Path) -> list[Article]:
    path = data_dir / "kb" / "articles.jsonl"
    with path.open(encoding="utf-8") as f:
        articles = [Article(**json.loads(line)) for line in f if line.strip()]
    ids = [a.id for a in articles]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate article ids")
    return articles
