import django.contrib.postgres.indexes
import django.contrib.postgres.search
from django.db import migrations


def populate_search_vectors(apps, schema_editor):
    if schema_editor.connection.vendor == 'postgresql':
        schema_editor.execute(
            "UPDATE ai_knowledge_chunks "
            "SET search_vector = to_tsvector('simple', COALESCE(content, ''))"
        )


def clear_search_vectors(apps, schema_editor):
    if schema_editor.connection.vendor == 'postgresql':
        schema_editor.execute("UPDATE ai_knowledge_chunks SET search_vector = NULL")


class Migration(migrations.Migration):

    dependencies = [
        ('ai_knowledge', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='knowledgechunk',
            name='search_vector',
            field=django.contrib.postgres.search.SearchVectorField(editable=False, null=True),
        ),
        migrations.RunPython(populate_search_vectors, clear_search_vectors),
        migrations.AddIndex(
            model_name='knowledgechunk',
            index=django.contrib.postgres.indexes.GinIndex(fields=['search_vector'], name='ai_kn_chunk_fts_gin'),
        ),
    ]
