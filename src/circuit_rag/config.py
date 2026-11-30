from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    collection_name: str
    cohere_api_key: str | None
    ollama_base_url: str
    vision_model: str
    embedding_model: str
    answer_model: str
    rerank_model: str
    rerank_provider: str
    candidate_limit: int
    final_limit: int
    adaptive_top_k: bool
    score_drop_threshold: float
    multi_query: bool
    query_variants: int

    @property
    def chroma_dir(self) -> Path:
        return self.data_dir / "chroma"

    @property
    def images_dir(self) -> Path:
        return self.data_dir / "images"

    @property
    def bm25_path(self) -> Path:
        return self.data_dir / "bm25_records.json"


def get_settings() -> Settings:
    load_dotenv(PROJECT_ROOT / ".env")
    config_path = PROJECT_ROOT / "config.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
    ollama = config.get("ollama", {})
    retrieval = config.get("retrieval", {})
    reranker = config.get("reranker", {})
    data_dir = PROJECT_ROOT / config.get("data_dir", "data")
    return Settings(
        data_dir=data_dir,
        collection_name=str(config.get("collection_name", "electronics_documents")),
        cohere_api_key=os.getenv("COHERE_API_KEY") or None,
        ollama_base_url=_ollama_url(
            os.getenv("OLLAMA_HOST")
            or os.getenv("OLLAMA_BASE_URL")
            or ollama.get("base_url", "http://127.0.0.1:11434")
        ),
        vision_model=os.getenv("OLLAMA_VISION_MODEL", ollama.get("vision_model", "gemma3:4b")),
        embedding_model=os.getenv("OLLAMA_EMBEDDING_MODEL", ollama.get("embedding_model", "nomic-embed-text:latest")),
        answer_model=os.getenv("OLLAMA_ANSWER_MODEL", ollama.get("answer_model", "gemma3:4b")),
        rerank_model=os.getenv("COHERE_RERANK_MODEL", reranker.get("model", "rerank-v3.5")),
        rerank_provider=reranker.get("provider", "cohere"),
        candidate_limit=int(retrieval.get("candidate_limit", 12)),
        final_limit=int(retrieval.get("final_limit", 5)),
        adaptive_top_k=bool(retrieval.get("adaptive_top_k", True)),
        score_drop_threshold=float(retrieval.get("score_drop_threshold", 0.08)),
        multi_query=bool(retrieval.get("multi_query", False)),
        query_variants=int(retrieval.get("query_variants", 2)),
    )


def _ollama_url(value: str) -> str:
    """Accept OLLAMA_HOST host:port as well as a full URL in OLLAMA_BASE_URL."""
    value = value.strip().rstrip("/")
    if "://" not in value:
        value = f"http://{value}"
    return value
