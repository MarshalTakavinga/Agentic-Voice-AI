"""Runtime configuration. Every value can be set with a COPILOT_-prefixed environment variable."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="COPILOT_", extra="ignore")

    env: Literal["local", "test", "dev", "staging", "prod"] = "local"
    log_level: str = "INFO"
    data_dir: Path = DATA_DIR

    # Agent API keys, "agent_id:key,agent_id:key". Empty in local/test means every synthetic agent
    # gets the key "local-<agent_id>"; outside local/test an empty value refuses to start.
    agent_keys: SecretStr = SecretStr("")

    # Retrieval. "memory" needs nothing; "pgvector" uses PostgreSQL with the vector extension.
    store: Literal["memory", "pgvector"] = "memory"
    pg_dsn: SecretStr = SecretStr("postgresql://postgres@localhost:5432/copilot")
    embedder: Literal["hashing", "sentence_transformers", "bedrock_titan"] = "hashing"
    st_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    bedrock_embed_model: str = "amazon.titan-embed-text-v2:0"
    aws_region: str = "us-east-1"
    query_expansion: bool = True
    top_k: int = Field(default=5, ge=1, le=20)
    # Chosen on the dev half of the question set plus evals/off_topic.jsonl: at 0.50, 93% of
    # shown suggestions cite the right article and no off-topic utterance triggers one. The
    # scripted calls are NOT used for tuning; they are the held-out test.
    min_confidence: float = Field(default=0.50, ge=0, le=1)

    # Optional Claude phrasing of suggestions and summaries. Off unless enabled and keyed; every
    # LLM output is checked for grounding and replaced by the deterministic version if it fails.
    llm_enabled: bool = False
    anthropic_api_key: SecretStr = SecretStr("")
    llm_model: str = "claude-haiku-5-5"
    llm_timeout_s: float = Field(default=6.0, gt=0, le=30)
    llm_max_tokens: int = Field(default=300, ge=50, le=1024)
    llm_daily_budget_usd: float = Field(default=1.0, ge=0)

    # Sessions.
    session_ttl_s: int = Field(default=7200, ge=60)
    max_sessions: int = Field(default=1000, ge=1)
    max_segment_chars: int = Field(default=2000, ge=50, le=20000)
    max_segments: int = Field(default=500, ge=10)


@lru_cache
def get_settings() -> Settings:
    return Settings()
