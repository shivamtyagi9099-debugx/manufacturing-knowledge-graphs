"""Settings, read from the .env file in the project folder (and environment variables)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
CYPHER_DIR = PROJECT_ROOT / "cypher"
EVAL_DIR = PROJECT_ROOT / "eval"
OUT_DIR = PROJECT_ROOT / "out"

DEFAULTS = {
    "NEO4J_URI": "bolt://127.0.0.1:7688",
    "NEO4J_USER": "neo4j",
    "NEO4J_PASSWORD": "",
    "NEO4J_DATABASE": "neo4j",
    "OLLAMA_URL": "http://127.0.0.1:11435",
    "LLM_MODEL": "llama3.2:3b",
    "EMBED_MODEL": "nomic-embed-text",
    "EMBED_DIM": "768",
    "LLM_NUM_CTX": "4096",
    "LLM_TIMEOUT_S": "900",
    "TOP_K_CHUNKS": "2",
    "MAX_FACTS": "24",
}


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


@dataclass(frozen=True)
class Settings:
    neo4j_uri: str
    neo4j_user: str
    neo4j_password: str
    neo4j_database: str
    ollama_url: str
    llm_model: str
    embed_model: str
    embed_dim: int
    llm_num_ctx: int
    llm_timeout_s: int
    top_k_chunks: int
    max_facts: int

    @property
    def embed_prefixes(self) -> tuple[str, str]:
        """(document prefix, query prefix). nomic-embed-text was trained with task prefixes."""
        if "nomic" in self.embed_model.lower():
            return "search_document: ", "search_query: "
        return "", ""


def load_settings(env_file: Path | None = None) -> Settings:
    values = dict(DEFAULTS)
    values.update(_read_env_file(env_file or PROJECT_ROOT / ".env"))
    for key in DEFAULTS:
        if os.environ.get(key):
            values[key] = os.environ[key]
    return Settings(
        neo4j_uri=values["NEO4J_URI"],
        neo4j_user=values["NEO4J_USER"],
        neo4j_password=values["NEO4J_PASSWORD"],
        neo4j_database=values["NEO4J_DATABASE"],
        ollama_url=values["OLLAMA_URL"].rstrip("/"),
        llm_model=values["LLM_MODEL"],
        embed_model=values["EMBED_MODEL"],
        embed_dim=int(values["EMBED_DIM"]),
        llm_num_ctx=int(values["LLM_NUM_CTX"]),
        llm_timeout_s=int(values["LLM_TIMEOUT_S"]),
        top_k_chunks=int(values["TOP_K_CHUNKS"]),
        max_facts=int(values["MAX_FACTS"]),
    )
