"""Local embedder service for Otzar semantic search (Addendum 64).

A deliberately tiny HTTP wrapper around a local sentence-transformers
model (default BAAI/bge-m3, 1024 dimensions, multilingual Hebrew +
English). It exists so that BOTH embedding consumers — the Django
query path (semantic_search/embedder.py's LocalEmbedder, via the
Otzar local patch) and the batch embed job
(data/embed_library_local.py) — share exactly one model, loaded once,
on the compose network. Different models' vectors are incomparable,
so the model name is part of the deployment contract: changing it
requires a full re-embed (the pgvector tables' embedding_models row
and the schema dimension are written for this model).

API:
  GET  /health -> {"status": "ok", "model": ..., "dim": 1024}
  POST /embed   {"texts": ["...", ...]}
             -> {"embeddings": [[...], ...], "model": ..., "dim": 1024}

Embeddings are L2-normalized (normalize_embeddings=True), matching
upstream's convention for gemini-embedding-001 vectors.
"""

import os
import threading

from fastapi import FastAPI
from pydantic import BaseModel
from sentence_transformers import SentenceTransformer

MODEL_NAME = os.environ.get("EMBED_MODEL", "BAAI/bge-m3")

# torch inside this container defaults to a single intraop thread,
# which made encoding ~7x slower than the host's cores allow
# (measured: 3.4s per ~1200-char chunk single-threaded). Pin the
# thread count to the visible CPUs unless overridden.
import torch

torch.set_num_threads(
    int(os.environ.get("EMBED_TORCH_THREADS", os.cpu_count() or 4)))

# Loaded once at process start; /health answers only after this
# completes (uvicorn binds after import), so a healthy response
# means the model is ready to serve.
_model = SentenceTransformer(MODEL_NAME, device="cpu")
DIM = _model.get_sentence_embedding_dimension()

# CPU inference is not usefully parallel inside one process for our
# batch sizes; serialize encodes so query latency stays predictable
# while a batch job is running.
_lock = threading.Lock()

app = FastAPI(title="otzar-embedder")


class EmbedRequest(BaseModel):
    texts: list[str]


@app.get("/health")
def health():
    return {"status": "ok", "model": MODEL_NAME, "dim": DIM}


@app.post("/embed")
def embed(req: EmbedRequest):
    if not req.texts:
        return {"embeddings": [], "model": MODEL_NAME, "dim": DIM}
    with _lock:
        vectors = _model.encode(
            req.texts,
            normalize_embeddings=True,
            batch_size=32,
            show_progress_bar=False,
        )
    return {"embeddings": vectors.tolist(), "model": MODEL_NAME, "dim": DIM}
