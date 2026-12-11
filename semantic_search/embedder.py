import math
import os
import random
import time

import requests

_MODEL = "gemini-embedding-001"
_DIM = 1536

# --- Otzar local patch (Addendum 64): local embedder backend ---------------
# Upstream is Gemini-only. Otzar runs semantic search against a self-hosted
# embedder service (fork: deploy/embedder - BAAI/bge-m3, 1024-dim,
# L2-normalized, CPU) selected by the SEMANTIC_EMBEDDER_BACKEND setting/env
# ("local"). The same class serves the query path here and the batch embed
# job (data/embed_library_local.py), so both sides always use one model.
_LOCAL_MODEL = "BAAI/bge-m3"
_LOCAL_DIM = 1024


def semantic_embedder_backend() -> str:
    try:
        from django.conf import settings

        backend = getattr(settings, "SEMANTIC_EMBEDDER_BACKEND", "")
    except Exception:
        backend = ""
    return backend or os.environ.get("SEMANTIC_EMBEDDER_BACKEND", "gemini")


def embedding_dimensions() -> int:
    return _LOCAL_DIM if semantic_embedder_backend() == "local" else _DIM


def _local_embedder_url() -> str:
    try:
        from django.conf import settings

        url = getattr(settings, "LOCAL_EMBEDDER_URL", "")
    except Exception:
        url = ""
    return (url or os.environ.get("LOCAL_EMBEDDER_URL", "http://embedder:8000")).rstrip("/")
_GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
_RETRYABLE_EXCEPTIONS = (
    requests.exceptions.ConnectionError,
    requests.exceptions.Timeout,
)


class EmbeddingError(Exception):
    pass


class GeminiEmbedder:
    def __init__(
        self,
        api_key: str,
        timeout_seconds: int = 60,
        max_retries: int = 5,
        initial_backoff_seconds: float = 1.0,
    ):
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.initial_backoff_seconds = initial_backoff_seconds
        self.session = requests.Session()

    def _backoff(self, attempt: int) -> None:
        delay = self.initial_backoff_seconds * (2**attempt) + random.uniform(0, self.initial_backoff_seconds)
        time.sleep(delay)

    def embed_text(self, text: str, task_type: str) -> list[float]:
        url = f"{_GEMINI_API_BASE}/models/{_MODEL}:embedContent"
        body = {
            "content": {"parts": [{"text": text}]},
            "outputDimensionality": _DIM,
            "taskType": task_type,
        }
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                response = self.session.post(
                    url,
                    params={"key": self.api_key},
                    json=body,
                    timeout=self.timeout_seconds,
                )
            except _RETRYABLE_EXCEPTIONS as exc:
                last_error = exc
                if attempt < self.max_retries - 1:
                    self._backoff(attempt)
                continue

            if response.status_code in _RETRYABLE_STATUS_CODES:
                last_error = EmbeddingError(f"{response.status_code} {response.text[:200]}")
                if attempt < self.max_retries - 1:
                    self._backoff(attempt)
                continue

            if not response.ok:
                raise EmbeddingError(f"Embedding failed: {response.status_code} {response.text}")

            payload = response.json()
            values = (payload.get("embedding") or {}).get("values")
            if values is None:
                raise EmbeddingError(f"Missing embedding values in response: {payload}")
            return values

        detail = f": {last_error}" if last_error is not None else ""
        raise EmbeddingError(f"Embedding failed after {self.max_retries} attempts{detail}")


def l2_normalize_vector(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0:
        return vector
    return [v / norm for v in vector]


class LocalEmbedder:
    """Embeddings from the Otzar embedder service (see module header).

    Same call surface as GeminiEmbedder for embed_text /
    embed_texts only, so callers swap backends without code
    changes. It does NOT copy GeminiEmbedder's retry/backoff
    behaviour: a local embedder failure raises at once.
    task_type is accepted for interface parity; bge-m3 uses one
    representation for queries and documents.
    """

    def __init__(
        self,
        base_url: str | None = None,
        timeout_seconds: int = 120,
    ):
        self.base_url = (base_url or _local_embedder_url()).rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.session = requests.Session()

    def embed_texts(self, texts: list[str], task_type: str) -> list[list[float]]:
        if not texts:
            return []
        try:
            response = self.session.post(
                f"{self.base_url}/embed",
                json={"texts": texts},
                timeout=self.timeout_seconds,
            )
        except _RETRYABLE_EXCEPTIONS as exc:
            raise EmbeddingError(f"Local embedder unreachable at {self.base_url}: {exc}") from exc
        if not response.ok:
            raise EmbeddingError(
                f"Local embedder failed: {response.status_code} {response.text[:200]}"
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise EmbeddingError("Local embedder returned invalid JSON") from exc
        if not isinstance(payload, dict) or payload.get("model") != _LOCAL_MODEL:
            raise EmbeddingError(f"Expected local embedding model {_LOCAL_MODEL}")
        embeddings = payload.get("embeddings")
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise EmbeddingError("Local embedder returned the wrong number of embeddings")
        for vector in embeddings:
            if not isinstance(vector, list) or len(vector) != _LOCAL_DIM:
                raise EmbeddingError(f"Expected a {_LOCAL_DIM}-dimensional embedding")
            if not all(type(v) in (float, int) and -1.001 <= v <= 1.001 for v in vector) or not any(vector):
                raise EmbeddingError("Expected finite, normalized local embedding values")
        # The service already L2-normalizes; re-normalizing is idempotent
        # and keeps the upstream invariant local to this module.
        return [l2_normalize_vector(v) for v in embeddings]

    def embed_text(self, text: str, task_type: str) -> list[float]:
        return self.embed_texts([text], task_type)[0]


def embed_query(query: str, api_key: str | None = None) -> list[float]:
    if semantic_embedder_backend() == "local":
        return LocalEmbedder().embed_text(query, "RETRIEVAL_QUERY")
    return l2_normalize_vector(GeminiEmbedder(api_key=api_key).embed_text(query, "RETRIEVAL_QUERY"))


def embed_documents(texts: list[str], api_key: str | None = None) -> list[list[float]]:
    if semantic_embedder_backend() == "local":
        return LocalEmbedder().embed_texts(texts, "RETRIEVAL_DOCUMENT")
    embedder = GeminiEmbedder(api_key=api_key)
    return [embedder.embed_text(text, "RETRIEVAL_DOCUMENT") for text in texts]
