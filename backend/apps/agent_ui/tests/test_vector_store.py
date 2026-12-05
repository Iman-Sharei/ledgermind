"""Agent memory search: pgvector HNSW on Postgres (with the extension), cosine scan elsewhere — same answers."""

import pytest
from django.core.management import call_command
from django.db import connection
from django.utils import timezone

from apps.agent_ui.models import AgentMemoryChunk
from apps.agent_ui.services import vector_store
from apps.agent_ui.services.memory import hash_embed, retrieve_similar, upsert_chunk

pg_only = pytest.mark.skipif(connection.vendor != "postgresql", reason="pgvector needs Postgres")


def _seed(user, texts):
    today = timezone.localdate()
    return [upsert_chunk(user=user, source_type="user_note", source_id=i, text=t, occurred_on=today) for i, t in enumerate(texts, 1)]


def test_fit_pads_and_refuses_longer_vectors():
    assert vector_store.fit([1.0, 2.0], 4) == [1.0, 2.0, 0.0, 0.0]
    assert vector_store.fit([1.0] * 5, 4) is None and vector_store.fit([], 4) is None


@pytest.mark.django_db
def test_search_finds_the_right_note_and_never_another_users(user, other_user, settings):
    settings.OPENAI_API_KEY = ""
    _seed(user, ["car insurance renewal in March", "gym membership yearly plan", "dentist crown payment"])
    _seed(other_user, ["car insurance renewal for the other user"])
    found = retrieve_similar(user=user, query="car insurance renewal", top_k=2)
    assert found[0]["text"] == "car insurance renewal in March"
    assert all(AgentMemoryChunk.objects.get(id=r["id"]).user_id == user.id for r in found)


@pytest.mark.django_db
def test_sqlite_or_plain_postgres_falls_back_to_the_scan(user, settings, monkeypatch):
    settings.OPENAI_API_KEY = ""
    monkeypatch.setattr(vector_store, "dims", lambda: None)
    _seed(user, ["car insurance renewal in March"])
    assert vector_store.search(user_id=user.id, embedding_model="hash-256", query_vec=hash_embed("car"), limit=3, min_score=0) is None
    assert retrieve_similar(user=user, query="car insurance")[0]["source_id"] == 1


@pg_only
@pytest.mark.django_db
def test_pgvector_column_index_and_ann_query(user, settings):
    settings.OPENAI_API_KEY = ""
    vector_store.reset_cache()
    assert vector_store.ready() and vector_store.dims() == settings.AGENT_EMBEDDING_DIMS
    chunks = _seed(user, ["car insurance renewal in March", "gym membership yearly plan"])
    with connection.cursor() as cur:
        cur.execute("SELECT count(*) FROM agent_ui_agentmemorychunk WHERE embedding_vec IS NOT NULL AND user_id = %s", [user.id])
        assert cur.fetchone()[0] == 2
        cur.execute("SELECT indexdef FROM pg_indexes WHERE indexname = %s", [vector_store.INDEX])
        assert "hnsw" in cur.fetchone()[0]
    hits = vector_store.search(user_id=user.id, embedding_model="hash-256", query_vec=hash_embed("car insurance"), limit=1, min_score=0)
    assert hits[0][0] == chunks[0].id and 0 < hits[0][1] <= 1.0001


@pytest.mark.django_db
def test_rebuild_reembeds_every_chunk(user, settings):
    settings.OPENAI_API_KEY = ""
    _seed(user, ["car insurance renewal in March"])
    AgentMemoryChunk.objects.update(embedding=[], embedding_model="old-model")
    call_command("agent_memory_rebuild")
    chunk = AgentMemoryChunk.objects.get()
    assert chunk.embedding_model == "hash-256" and len(chunk.embedding) == 256
    assert retrieve_similar(user=user, query="car insurance")[0]["id"] == chunk.id
