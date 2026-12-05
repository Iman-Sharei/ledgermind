"""
`python manage.py agent_memory_rebuild [--dims N] [--batch 100]`

Re-embeds every memory chunk with the configured embedder and rebuilds the pgvector column + HNSW index
(run after changing OPENAI_EMBEDDING_MODEL or AGENT_EMBEDDING_DIMS). Without pgvector it only re-embeds.
"""

from actlog import log_event
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.agent_ui.models import AgentMemoryChunk
from apps.agent_ui.services import memory, vector_store
from apps.utils import audit_constants


class Command(BaseCommand):
    help = "Re-embed agent memory and rebuild the pgvector HNSW index."

    def add_arguments(self, parser):
        parser.add_argument("--dims", type=int, default=None, help="vector column size (default AGENT_EMBEDDING_DIMS)")
        parser.add_argument("--batch", type=int, default=100)

    def handle(self, *args, **opts):
        dims = opts["dims"] or settings.AGENT_EMBEDDING_DIMS
        with transaction.atomic():
            vector_store.drop_schema()
            indexed = vector_store.create_schema(dims=dims)
        model = memory.embedding_model_name()
        ids = list(AgentMemoryChunk.objects.order_by("id").values_list("id", flat=True))
        done = 0
        for start in range(0, len(ids), max(1, opts["batch"])):
            chunks = list(AgentMemoryChunk.objects.filter(id__in=ids[start : start + opts["batch"]]).order_by("id"))
            vectors = memory._embed_texts([c.text for c in chunks])
            with transaction.atomic():
                for chunk, vec in zip(chunks, vectors, strict=True):
                    chunk.embedding, chunk.embedding_model = vec, model
                    chunk.save(update_fields=["embedding", "embedding_model", "updated_at"])
                    vector_store.store(chunk.id, vec)
            done += len(chunks)
        log_event(audit_constants.AGENT_MEMORY_REBUILT, metadata={"chunks": done, "dims": dims, "ann": indexed})
        self.stdout.write(f"{done} chunks re-embedded with {model}; pgvector index: {'on' if indexed else 'off (scan)'} ({dims} dims)")
