"""
Personal note/title memory for RAG over the user's own words.

Offline (no API key) we use a hashed bag-of-words + char-trigram embedding: cheap, deterministic
and genuinely lexical (the old bag-of-chars vector made every text look alike).
Each chunk records `embedding_model`; vectors from different embedders are never compared.
Search: pgvector HNSW on Postgres with the extension (vector_store.py), else a cosine scan over the newest
SCAN_LIMIT chunks of the user.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from datetime import date, timedelta

import numpy as np
from actlog import log_event
from django.conf import settings
from django.utils import timezone

from apps.agent_ui.models import AgentMemoryChunk
from apps.agent_ui.services import vector_store
from apps.utils import audit_constants

logger = logging.getLogger(__name__)

HASH_DIM = 256
_TOKEN = re.compile(r"\w+", re.UNICODE)
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
MIN_SCORE = 0.15
SCAN_LIMIT = 500  # ponytail: fallback scan (SQLite / no pgvector) only sees the newest 500 chunks per user


def embedding_model_name() -> str:
    return settings.OPENAI_EMBEDDING_MODEL if settings.OPENAI_API_KEY else f"hash-{HASH_DIM}"


def normalize_text(text: str) -> str:
    text = (text or "").translate(_DIGITS).lower()
    return text.replace("ي", "ی").replace("ك", "ک").replace("‌", " ")


def tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(normalize_text(text)) if len(t) > 1 or t.isdigit()]


def _bucket(feature: str) -> int:
    return int.from_bytes(hashlib.blake2b(feature.encode("utf-8"), digest_size=4).digest(), "big") % HASH_DIM


def hash_embed(text: str) -> list[float]:
    vec = [0.0] * HASH_DIM
    for tok in tokens(text):
        vec[_bucket(f"w:{tok}")] += 1.0
        padded = f"#{tok}#"
        for i in range(len(padded) - 2):
            vec[_bucket(f"c:{padded[i:i + 3]}")] += 0.5
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    if not settings.OPENAI_API_KEY:
        return [hash_embed(t) for t in texts]
    try:
        from langchain_openai import OpenAIEmbeddings

        openai_native = settings.OPENAI_EMBEDDING_MODEL.startswith("text-embedding-3")
        kwargs = {"model": settings.OPENAI_EMBEDDING_MODEL, "api_key": settings.OPENAI_API_KEY}
        if openai_native:
            kwargs["dimensions"] = settings.AGENT_EMBEDDING_DIMS  # fits the pgvector column exactly
        else:
            # Any other model is served through a gateway (OPENAI_BASE_URL): Ollama, LM Studio, vLLM… They take
            # raw strings, not the tiktoken id arrays langchain sends by default, which they reject as "invalid
            # input type". Only genuine OpenAI text-embedding-3 needs the client-side chunking.
            kwargs["check_embedding_ctx_length"] = False
        if settings.OPENAI_BASE_URL:
            kwargs["base_url"] = settings.OPENAI_BASE_URL
        return OpenAIEmbeddings(**kwargs).embed_documents(texts)
    except Exception as exc:
        logger.warning("Embedding call failed, skipping vectors: %s", exc)
        return [[] for _ in texts]


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return -1.0
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom <= 0:
        return -1.0
    return float(np.dot(va, vb) / denom)


def upsert_chunk(*, user, source_type: str, source_id: int, text: str, occurred_on: date | None) -> AgentMemoryChunk | None:
    text = (text or "").strip()
    if len(text) < 3:
        AgentMemoryChunk.objects.filter(user=user, source_type=source_type, source_id=source_id).delete()
        return None
    vectors = _embed_texts([text])
    obj, _ = AgentMemoryChunk.objects.update_or_create(
        user=user,
        source_type=source_type,
        source_id=source_id,
        defaults={
            "text": text[:4000],
            "embedding": vectors[0] if vectors else [],
            "embedding_model": embedding_model_name(),
            "occurred_on": occurred_on,
        },
    )
    vector_store.store(obj.id, obj.embedding)
    return obj


def index_transaction(txn) -> None:
    kinds = AgentMemoryChunk.SourceType
    upsert_chunk(user=txn.user, source_type=kinds.TXN_TITLE, source_id=txn.id, text=txn.title, occurred_on=txn.occurred_on)
    upsert_chunk(user=txn.user, source_type=kinds.TXN_NOTE, source_id=txn.id, text=txn.note, occurred_on=txn.occurred_on)


def index_note(note) -> None:
    upsert_chunk(
        user=note.user,
        source_type=AgentMemoryChunk.SourceType.USER_NOTE,
        source_id=note.id,
        text=f"{note.title}\n{note.body}",
        occurred_on=note.occurred_on,
    )


def forget(*, user_id: int, source_types: list[str], source_id: int) -> None:
    AgentMemoryChunk.objects.filter(user_id=user_id, source_type__in=source_types, source_id=source_id).delete()


def reindex_user_memory(*, user, lookback_days: int = 90) -> int:
    from apps.dues.models import Note
    from apps.ledger.models import Transaction

    since = timezone.localdate() - timedelta(days=lookback_days)
    for txn in Transaction.objects.filter(user=user, occurred_on__gte=since).select_related("user").iterator():
        index_transaction(txn)
    for note in Note.objects.filter(user=user, occurred_on__gte=since).select_related("user").iterator():
        index_note(note)
    count = AgentMemoryChunk.objects.filter(user=user, embedding_model=embedding_model_name()).exclude(embedding=[]).count()
    log_event(audit_constants.AGENT_MEMORY_REINDEXED, user=user, metadata={"chunks": count})
    return count


def retrieve_similar(*, user, query: str, top_k: int | None = None) -> list[dict]:
    top_k = top_k or settings.AGENT_RAG_TOP_K
    query = (query or "").strip()
    if not query:
        return []
    qvecs = _embed_texts([query])
    qvec = qvecs[0] if qvecs else []
    if not qvec:
        return []
    model = embedding_model_name()
    hits = vector_store.search(user_id=user.id, embedding_model=model, query_vec=qvec, limit=top_k, min_score=MIN_SCORE)
    if hits is not None:  # ANN (pgvector)
        by_id = {c.id: c for c in AgentMemoryChunk.objects.filter(user=user, id__in=[cid for cid, _ in hits])}
        pairs = [(by_id[cid], score) for cid, score in hits if cid in by_id]
    else:  # scan
        chunks = AgentMemoryChunk.objects.filter(user=user, embedding_model=model).exclude(embedding=[]).order_by("-occurred_on", "-id")[:SCAN_LIMIT]
        pairs = [(c, cosine(qvec, c.embedding or [])) for c in chunks]
    scored = []
    for c, score in pairs:
        if score < MIN_SCORE:
            continue
        scored.append(
            {
                "id": c.id,
                "source_type": c.source_type,
                "source_id": c.source_id,
                "text": c.text,
                "occurred_on": c.occurred_on.isoformat() if c.occurred_on else None,
                "score": round(score, 4),
            }
        )
    scored.sort(key=lambda r: r["score"], reverse=True)
    return scored[:top_k]
