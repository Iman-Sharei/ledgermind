"""pgvector column + HNSW index for agent memory (Postgres with the extension only; a no-op elsewhere)."""

from django.db import migrations


def forwards(apps, schema_editor):
    from apps.agent_ui.services import vector_store

    vector_store.create_schema(schema_editor)


def backwards(apps, schema_editor):
    from apps.agent_ui.services import vector_store

    vector_store.drop_schema(schema_editor)


class Migration(migrations.Migration):
    dependencies = [("agent_ui", "0003_agent_run")]

    operations = [migrations.RunPython(forwards, backwards)]
