import django.db.models.deletion
import uuid
from django.db import migrations, models


def reset_unreviewed_document_entities(apps, schema_editor):
    entity = apps.get_model('ai_knowledge', 'KnowledgeEntity')
    entity.objects.using(schema_editor.connection.alias).filter(
        authority_kind='issuer_registry',
    ).update(
        authority_kind='document_metadata_tax_code',
        review_status='pending',
        graph_eligible=False,
    )


class Migration(migrations.Migration):

    dependencies = [
        ('ai_knowledge', '0006_remove_knowledgerelationcandidate_uniq_ai_kn_graph_relation_candidate_and_more'),
    ]

    operations = [
        migrations.CreateModel(
            name='KnowledgeEntityReviewDecision',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('decision', models.CharField(choices=[('pending', 'Pending'), ('accepted', 'Accepted'), ('rejected', 'Rejected')], max_length=16)),
                ('reviewer_id', models.CharField(max_length=128)),
                ('authority_kind_snapshot', models.CharField(max_length=48)),
                ('authority_ref_snapshot', models.CharField(max_length=256)),
                ('reason_code', models.CharField(max_length=64)),
                ('reason', models.CharField(max_length=1000)),
                ('artifact_path', models.CharField(blank=True, default='', max_length=1000)),
                ('artifact_sha256', models.CharField(blank=True, default='', max_length=64)),
                ('metadata', models.JSONField(blank=True, default=dict)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('entity', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='review_decisions', to='ai_knowledge.knowledgeentity')),
            ],
            options={
                'db_table': 'ai_knowledge_graph_entity_reviews',
                'indexes': [models.Index(fields=['entity', '-created_at'], name='ai_kn_graph_entity_review')],
                'constraints': [models.CheckConstraint(condition=models.Q(('decision__in', ['accepted', 'rejected'])), name='ai_kn_graph_entity_review_terminal')],
            },
        ),
        migrations.RunPython(reset_unreviewed_document_entities, migrations.RunPython.noop),
    ]
