"""
pgvector ANN index for agent memory (ADR 0005). Postgres with the `vector` extension only; everywhere else
(SQLite tests, a Postgres without the extension) `memory.retrieve_similar` keeps its brute-force cosine scan.

- The JSON `embedding` stays the source of truth; `embedding_vec vector(AGENT_EMBEDDING_DIMS)` is a derived
  column kept in step by raw SQL (no ORM field, no extra Python dependency) with an HNSW cosine index.
- Shorter vectors (the 256-d offline hash embedder) are zero-padded — cosine is unchanged by zero padding.
  Longer ones are not indexed (they still work through the scan); `text-embedding-3-*` models are asked for
  exactly AGENT_EMBEDDING_DIMS dimensions, so this only happens when the env and the column disagree.
- Per-user filtering: HNSW + `WHERE user_id = …` can return fewer than k rows, so the query turns on pgvector's
  iterative index scan (0.8+) and a larger ef_search; on an older pgvector the settings are skipped.
- Changing AGENT_EMBEDDING_DIMS or the embedding model: `python manage.py agent_memory_rebuild`.
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.db import connection, transaction

logger = logging.getLogger(__name__)

TABLE = "agent_ui_agentmemorychunk"
INDEX = "agent_memory_embedding_hnsw"
EF_SEARCH = 100
_dims_cache: dict[str, int | None] = {}


def _literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{float(v):.7g}" for v in vec) + "]"


def column_dims() -> int | None:
    """Declared dimension of embedding_vec, or None when the column does not exist / not Postgres."""
    if connection.vendor != "postgresql":
        return None
    with connection.cursor() as cur:
        cur.execute(
            "SELECT atttypmod FROM pg_attribute WHERE attrelid = %s::regclass AND attname = 'embedding_vec' AND NOT attisdropped",
            [TABLE],
        )
        row = cur.fetchone()
    return int(row[0]) if row and row[0] and row[0] > 0 else None


def dims() -> int | None:
    """embedding_vec's dimension when ANN search is available (cached per process and database), else None."""
    key = connection.settings_dict.get("NAME") or "default"
    if key not in _dims_cache:
        try:
            _dims_cache[key] = column_dims()
        except Exception as exc:  # pragma: no cover - introspection failure → scan
            logger.warning("pgvector check failed, using the scan: %s", type(exc).__name__)
            _dims_cache[key] = None
    return _dims_cache[key]


def ready() -> bool:
    return dims() is not None


def reset_cache() -> None:
    _dims_cache.clear()


def fit(vec: list[float], dims: int) -> list[float] | None:
    if not vec or len(vec) > dims:
        return None
    return list(vec) + [0.0] * (dims - len(vec))


def store(chunk_id: int, vec: list[float]) -> None:
    size = dims()
    if size is None:
        return
    fitted = fit(vec, size)
    with connection.cursor() as cur:
        cur.execute(f"UPDATE {TABLE} SET embedding_vec = %s::vector WHERE id = %s", [_literal(fitted) if fitted else None, chunk_id])  # noqa: S608 - constant table name


def search(*, user_id: int, embedding_model: str, query_vec: list[float], limit: int, min_score: float) -> list[tuple[int, float]] | None:
    """[(chunk_id, cosine)] best first, or None when ANN is unavailable (caller scans instead)."""
    size = dims()
    fitted = fit(query_vec, size) if size else None
    if fitted is None:
        return None
    literal = _literal(fitted)
    with transaction.atomic(), connection.cursor() as cur:
        cur.execute(f"SET LOCAL hnsw.ef_search = {EF_SEARCH}")
        try:
            with transaction.atomic():
                cur.execute("SET LOCAL hnsw.iterative_scan = 'relaxed_order'")
        except Exception:  # pgvector < 0.8: no iterative scan; ef_search alone still applies
            logger.debug("pgvector iterative scan unavailable")
        cur.execute(
            f"""
            SELECT id, 1 - (embedding_vec <=> %s::vector) AS score
            FROM {TABLE}
            WHERE user_id = %s AND embedding_model = %s AND embedding_vec IS NOT NULL
            ORDER BY embedding_vec <=> %s::vector
            LIMIT %s
            """,  # noqa: S608 - constant table name, values are parameters
            [literal, user_id, embedding_model, literal, limit],
        )
        rows = cur.fetchall()
    return [(int(cid), float(score)) for cid, score in rows if float(score) >= min_score]


def create_schema(schema_editor=None, *, dims: int | None = None) -> bool:
    """Add embedding_vec + HNSW index when the extension can be enabled. Returns whether it exists afterwards."""
    conn = schema_editor.connection if schema_editor else connection
    if conn.vendor != "postgresql":
        return False
    dims = dims or settings.AGENT_EMBEDDING_DIMS
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
        if cur.fetchone() is None:
            logger.warning("pgvector is not installed on this Postgres; agent memory uses the scan.")
            return False
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")  # ALTER TABLE refuses to run with deferred FK checks pending
        cur.execute(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS embedding_vec vector({int(dims)})")
        if int(dims) <= 2000:  # HNSW limit for the `vector` type
            cur.execute(f"CREATE INDEX IF NOT EXISTS {INDEX} ON {TABLE} USING hnsw (embedding_vec vector_cosine_ops)")
    reset_cache()
    return True


def drop_schema(schema_editor=None) -> None:
    conn = schema_editor.connection if schema_editor else connection
    if conn.vendor != "postgresql":
        return
    with conn.cursor() as cur:
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cur.execute(f"DROP INDEX IF EXISTS {INDEX}")
        cur.execute(f"ALTER TABLE {TABLE} DROP COLUMN IF EXISTS embedding_vec")
    reset_cache()
