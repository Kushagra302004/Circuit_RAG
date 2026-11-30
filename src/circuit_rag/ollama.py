from __future__ import annotations

import json
import logging
import os
import socket
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .config import Settings


class OllamaError(RuntimeError):
    """Raised when the local Ollama API cannot fulfill a request."""


logger = logging.getLogger(__name__)
_RETRIES = max(0, int(os.getenv("OLLAMA_RETRIES", "2")))


def _timeout(path: str) -> float:
    name = "OLLAMA_EMBED_TIMEOUT" if path == "/api/embed" else "OLLAMA_CHAT_TIMEOUT"
    default = "90" if path == "/api/embed" else "120"
    return max(1.0, float(os.getenv(name, default)))


def _request(path: str, payload: dict[str, Any], settings: Settings) -> dict[str, Any]:
    request = Request(
        f"{settings.ollama_base_url}{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    timeout = _timeout(path)
    for attempt in range(_RETRIES + 1):
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            err_msg = exc.read().decode("utf-8", errors="replace")
            raise OllamaError(f"Ollama returned HTTP {exc.code}: {err_msg}") from exc
        except (TimeoutError, socket.timeout) as exc:
            logger.warning(
                "Ollama request timed out: endpoint=%s model=%s timeout=%.1fs attempt=%d/%d",
                request.full_url,
                payload.get("model", "unknown"),
                timeout,
                attempt + 1,
                _RETRIES + 1,
            )
            if attempt >= _RETRIES:
                raise OllamaError(
                    f"Ollama timed out after {attempt + 1} attempt(s) at {request.full_url} "
                    f"({timeout:g}s each). Check OLLAMA_HOST or OLLAMA_BASE_URL and model availability."
                ) from exc
        except URLError as exc:
            reason = exc.reason
            if isinstance(reason, (TimeoutError, socket.timeout)):
                logger.warning(
                    "Ollama request timed out: endpoint=%s model=%s timeout=%.1fs attempt=%d/%d",
                    request.full_url,
                    payload.get("model", "unknown"),
                    timeout,
                    attempt + 1,
                    _RETRIES + 1,
                )
                if attempt >= _RETRIES:
                    raise OllamaError(
                        f"Ollama timed out after {attempt + 1} attempt(s) at {request.full_url} "
                        f"({timeout:g}s each). Check OLLAMA_HOST or OLLAMA_BASE_URL and model availability."
                    ) from exc
            else:
                logger.warning(
                    "Ollama connection failed: endpoint=%s model=%s attempt=%d/%d error=%s",
                    request.full_url,
                    payload.get("model", "unknown"),
                    attempt + 1,
                    _RETRIES + 1,
                    reason,
                )
                if attempt >= _RETRIES:
                    raise OllamaError(
                        f"Ollama is unavailable at {settings.ollama_base_url} after {attempt + 1} "
                        "attempt(s). Start `ollama serve` and check OLLAMA_HOST or OLLAMA_BASE_URL."
                    ) from exc
        if attempt < _RETRIES:
            time.sleep(min(2 ** attempt, 4))
    raise OllamaError("Ollama request failed without a response.")


def embed(texts: list[str], settings: Settings) -> list[list[float]]:
    response = _request("/api/embed", {"model": settings.embedding_model, "input": texts}, settings)
    embeddings = response.get("embeddings")
    if not embeddings:
        raise OllamaError(f"Ollama returned no embeddings for model {settings.embedding_model}.")
    return embeddings


def chat(
    model: str,
    messages: list[dict[str, Any]],
    settings: Settings,
    temperature: float = 0,
    max_tokens: int | None = None,
) -> str:
    options: dict[str, Any] = {"temperature": temperature}
    if max_tokens is not None:
        options["num_predict"] = max_tokens
    response = _request(
        "/api/chat",
        {"model": model, "messages": messages, "stream": False, "options": options},
        settings,
    )
    content = response.get("message", {}).get("content")
    if not content:
        raise OllamaError(f"Ollama returned no response from model {model}.")
    return str(content)
