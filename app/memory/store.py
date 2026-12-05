"""Semantic memory layer for StratGlens.

Backed by a local Chroma vector collection. Embeddings are produced by a
pluggable callable; the default :class:`HashingEmbedder` is deterministic and
fully offline (no model download), which keeps unit tests hermetic and the demo
dependency-light. Swap in a stronger embedder (Voyage AI, sentence-transformers,
etc.) by passing ``embedder=`` to :class:`MemoryStore` without touching callers.

The store is intentionally synchronous: Chroma's client is sync, and memory
operations are fast local reads/writes. The async service layer calls it in a
thread when needed.
"""

from __future__ import annotations

import hashlib
import math
import re
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

_TOKEN_RE = re.compile(r"[a-z0-9]+")

Embedder = Callable[[Sequence[str]], list[list[float]]]


class HashingEmbedder:
    """Deterministic bag-of-words hashing embedder.

    Tokens are hashed into a fixed-dimension vector of counts, then L2
    normalized, so cosine similarity approximates lexical overlap. Crude
    semantically, but stable, offline, and good enough to demonstrate recall.
    """

    def __init__(self, dim: int = 512) -> None:
        self.dim = dim

    def _bucket(self, token: str) -> int:
        digest = hashlib.md5(token.encode("utf-8")).hexdigest()
        return int(digest, 16) % self.dim

    def embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for token in _TOKEN_RE.findall(text.lower()):
            vec[self._bucket(token)] += 1.0
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            # Avoid zero vectors (Chroma cosine space dislikes them).
            vec[0] = 1.0
            return vec
        return [v / norm for v in vec]

    def __call__(self, texts: Sequence[str]) -> list[list[float]]:
        return [self.embed_one(t) for t in texts]


@dataclass
class MemoryHit:
    id: str
    text: str
    kind: str
    key: str
    score: float  # cosine similarity in [0, 1]; higher is closer
    meta: dict[str, Any] = field(default_factory=dict)


class MemoryStore:
    """Vector-backed memory with write / search / consolidate.

    Parameters
    ----------
    client:
        A Chroma client. If omitted, an ephemeral in-memory client is used
        (ideal for tests).
    collection_name:
        Name of the Chroma collection.
    embedder:
        Callable mapping a list of strings to a list of vectors. Defaults to
        :class:`HashingEmbedder`.
    """

    def __init__(
        self,
        client: Any | None = None,
        collection_name: str = "memory",
        embedder: Embedder | None = None,
    ) -> None:
        if client is None:
            import chromadb

            client = chromadb.EphemeralClient()
        self._client = client
        self._embedder = embedder or HashingEmbedder()
        self._collection = client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    # -- internals -------------------------------------------------------- #
    def _reserved_meta(self, kind: str, key: str, meta: dict | None) -> dict:
        payload = {"kind": kind, "key": key}
        for k, v in (meta or {}).items():
            # Chroma metadata values must be scalar.
            if isinstance(v, (str, int, float, bool)):
                payload[k] = v
            else:
                payload[k] = str(v)
        return payload

    # -- public API ------------------------------------------------------- #
    def write(
        self,
        kind: str,
        key: str,
        text: str,
        meta: dict | None = None,
        dedup_threshold: float = 0.97,
    ) -> str:
        """Store a memory and return its embedding id.

        If an existing memory of the same ``kind`` is near-identical
        (cosine similarity >= ``dedup_threshold``), it is updated in place
        instead of adding a duplicate.
        """
        embedding = self._embedder([text])[0]

        existing = self._search_embedding(embedding, kind=kind, k=1)
        if existing and existing[0].score >= dedup_threshold:
            hit = existing[0]
            self._collection.update(
                ids=[hit.id],
                documents=[text],
                embeddings=[embedding],
                metadatas=[self._reserved_meta(kind, key, meta)],
            )
            return hit.id

        mem_id = uuid.uuid4().hex
        self._collection.add(
            ids=[mem_id],
            documents=[text],
            embeddings=[embedding],
            metadatas=[self._reserved_meta(kind, key, meta)],
        )
        return mem_id

    def _search_embedding(
        self, embedding: list[float], kind: str | None, k: int
    ) -> list[MemoryHit]:
        if self._collection.count() == 0:
            return []
        where = {"kind": kind} if kind else None
        res = self._collection.query(
            query_embeddings=[embedding],
            n_results=min(k, max(1, self._collection.count())),
            where=where,
            include=["documents", "metadatas", "distances"],
        )
        hits: list[MemoryHit] = []
        ids = (res.get("ids") or [[]])[0]
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        for i, mem_id in enumerate(ids):
            meta = dict(metas[i] or {})
            # Chroma cosine "distance" = 1 - cosine_similarity.
            score = 1.0 - float(dists[i])
            hits.append(
                MemoryHit(
                    id=mem_id,
                    text=docs[i],
                    kind=str(meta.pop("kind", "")),
                    key=str(meta.pop("key", "")),
                    score=round(score, 6),
                    meta=meta,
                )
            )
        return hits

    def search(self, query: str, kind: str | None = None, k: int = 5) -> list[MemoryHit]:
        embedding = self._embedder([query])[0]
        return self._search_embedding(embedding, kind=kind, k=k)

    def consolidate(self, kind: str | None = None, threshold: float = 0.97) -> int:
        """Merge near-duplicate memories. Returns the number removed."""
        where = {"kind": kind} if kind else None
        data = self._collection.get(where=where, include=["embeddings", "metadatas"])
        ids = data.get("ids")
        ids = list(ids) if ids is not None else []
        embeddings = data.get("embeddings")
        embeddings = list(embeddings) if embeddings is not None else []
        kept: list[list[float]] = []
        to_delete: list[str] = []
        for mem_id, emb in zip(ids, embeddings):
            dup = any(_cosine(emb, keep) >= threshold for keep in kept)
            if dup:
                to_delete.append(mem_id)
            else:
                kept.append(list(emb))
        if to_delete:
            self._collection.delete(ids=to_delete)
        return len(to_delete)

    def count(self) -> int:
        return self._collection.count()


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def default_memory_store() -> MemoryStore:
    """Persistent memory store rooted at the configured vector directory."""
    import chromadb

    from app.config import settings

    client = chromadb.PersistentClient(path=settings.vector_dir)
    return MemoryStore(client=client)
