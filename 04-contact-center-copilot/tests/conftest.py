from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from copilot.agents import load_directory
from copilot.config import Settings
from copilot.embeddings import HashingEmbedder
from copilot.kb import load_articles
from copilot.main import create_app
from copilot.retrieval.memory import MemoryIndex
from copilot.service import Copilot

KEYS = {
    "tier1": "local-a.rivera",
    "billing": "local-j.chen",
    "tech": "local-m.okafor",
    "retention": "local-s.patel",
    "supervisor": "local-l.nguyen",
}


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(env="test", log_level="WARNING")


@pytest.fixture(scope="session")
def articles(settings):
    return load_articles(settings.data_dir)


@pytest.fixture(scope="session")
def embedder():
    return HashingEmbedder()


@pytest.fixture(scope="session")
def index(articles, embedder):
    return MemoryIndex(articles, embedder)


@pytest.fixture(scope="session")
def directory(settings):
    return load_directory(settings)


@pytest.fixture
def copilot(settings, index, embedder) -> Copilot:
    return Copilot(settings, index=index, embedder=embedder)


@pytest.fixture
def agents(directory):
    return {
        "tier1": directory.agents["a.rivera"],
        "billing": directory.agents["j.chen"],
        "tech": directory.agents["m.okafor"],
        "retention": directory.agents["s.patel"],
        "supervisor": directory.agents["l.nguyen"],
    }


@pytest.fixture
def client(settings, copilot) -> TestClient:
    return TestClient(create_app(settings, copilot))


def hdr(role: str) -> dict:
    return {"X-API-Key": KEYS[role]}


PG_DSN = os.environ.get("COPILOT_TEST_PG_DSN")
