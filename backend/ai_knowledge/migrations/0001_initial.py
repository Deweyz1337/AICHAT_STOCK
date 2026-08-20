import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
    ]

    operations = [
        migrations.CreateModel(
            name='KnowledgeDocument',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('tenant_key', models.CharField(db_index=True, default='public', max_length=64)),
                ('corpus_id', models.CharField(db_index=True, max_length=96)),
                ('ticker', models.CharField(db_index=True, max_length=16)),
                ('period_end', models.DateField(db_index=True)),
                ('report_type', models.CharField(max_length=64)),
                ('consolidated', models.BooleanField()),
                ('language', models.CharField(default='vi', max_length=16)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'db_table': 'ai_knowledge_documents',
                'indexes': [models.Index(fields=['tenant_key', 'corpus_id', 'ticker', '-period_end'], name='ai_kn_doc_lookup_idx')],
                'constraints': [models.UniqueConstraint(fields=('tenant_key', 'corpus_id', 'ticker', 'period_end', 'report_type', 'consolidated'), name='uniq_ai_kn_document_identity')],
            },
        ),
        migrations.CreateModel(
            name='KnowledgeDocumentVersion',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('version_id', models.CharField(max_length=71, unique=True)),
                ('source_sha256', models.CharField(max_length=64)),
                ('content_sha256', models.CharField(max_length=64)),
                ('source_uri', models.CharField(max_length=1000)),
                ('source_file', models.CharField(max_length=260)),
                ('source_metadata', models.JSONField(blank=True, default=dict)),
                ('page_count', models.PositiveIntegerField()),
                ('parser_version', models.CharField(max_length=40)),
                ('normalizer_version', models.CharField(max_length=40)),
                ('chunker_version', models.CharField(max_length=40)),
                ('lifecycle', models.CharField(choices=[('received', 'Received'), ('validating', 'Validating'), ('normalized', 'Normalized'), ('chunked', 'Chunked'), ('staged', 'Staged'), ('published', 'Published'), ('rejected', 'Rejected'), ('failed', 'Failed'), ('quarantined', 'Quarantined'), ('superseded', 'Superseded'), ('deleted', 'Deleted')], db_index=True, default='received', max_length=24)),
                ('mechanical_acceptance', models.CharField(choices=[('pending', 'Pending'), ('accepted', 'Accepted'), ('rejected', 'Rejected')], default='pending', max_length=16)),
                ('retrieval_acceptance', models.CharField(choices=[('pending', 'Pending'), ('accepted', 'Accepted'), ('rejected', 'Rejected')], default='pending', max_length=16)),
                ('answer_acceptance', models.CharField(choices=[('pending', 'Pending'), ('accepted', 'Accepted'), ('rejected', 'Rejected')], default='pending', max_length=16)),
                ('is_active', models.BooleanField(db_index=True, default=False)),
                ('published_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('document', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='versions', to='ai_knowledge.knowledgedocument')),
            ],
            options={
                'db_table': 'ai_knowledge_document_versions',
            },
        ),
        migrations.CreateModel(
            name='KnowledgeChunk',
            fields=[
                ('chunk_id', models.CharField(max_length=64, primary_key=True, serialize=False)),
                ('ordinal', models.PositiveIntegerField()),
                ('page_start', models.PositiveIntegerField(blank=True, null=True)),
                ('page_end', models.PositiveIntegerField(blank=True, null=True)),
                ('section_path', models.CharField(blank=True, default='', max_length=500)),
                ('section_type', models.CharField(default='document_page', max_length=48)),
                ('language', models.CharField(default='vi', max_length=16)),
                ('content', models.TextField()),
                ('content_sha256', models.CharField(max_length=64)),
                ('metadata', models.JSONField(blank=True, default=dict)),
                ('searchable', models.BooleanField(db_index=True, default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('version', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='chunks', to='ai_knowledge.knowledgedocumentversion')),
            ],
            options={
                'db_table': 'ai_knowledge_chunks',
                'ordering': ['ordinal'],
            },
        ),
        migrations.CreateModel(
            name='KnowledgeIngestionJob',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('tenant_key', models.CharField(default='public', max_length=64)),
                ('corpus_id', models.CharField(max_length=96)),
                ('idempotency_key', models.CharField(max_length=160)),
                ('source_uri', models.CharField(max_length=1000)),
                ('requested_sha256', models.CharField(blank=True, default='', max_length=64)),
                ('status', models.CharField(choices=[('running', 'Running'), ('succeeded', 'Succeeded'), ('failed', 'Failed'), ('noop', 'No-op')], db_index=True, default='running', max_length=16)),
                ('details', models.JSONField(blank=True, default=dict)),
                ('error_code', models.CharField(blank=True, default='', max_length=64)),
                ('error_message', models.CharField(blank=True, default='', max_length=500)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('completed_at', models.DateTimeField(blank=True, null=True)),
                ('version', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='ingestion_jobs', to='ai_knowledge.knowledgedocumentversion')),
            ],
            options={
                'db_table': 'ai_knowledge_ingestion_jobs',
            },
        ),
        migrations.AddIndex(
            model_name='knowledgedocumentversion',
            index=models.Index(fields=['document', '-created_at'], name='ai_kn_version_doc_idx'),
        ),
        migrations.AddIndex(
            model_name='knowledgedocumentversion',
            index=models.Index(fields=['lifecycle', 'mechanical_acceptance', 'retrieval_acceptance'], name='ai_kn_version_gate_idx'),
        ),
        migrations.AddConstraint(
            model_name='knowledgedocumentversion',
            constraint=models.UniqueConstraint(fields=('document', 'source_sha256'), name='uniq_ai_kn_doc_source_hash'),
        ),
        migrations.AddConstraint(
            model_name='knowledgedocumentversion',
            constraint=models.UniqueConstraint(condition=models.Q(('is_active', True)), fields=('document',), name='uniq_ai_kn_active_version'),
        ),
        migrations.AddConstraint(
            model_name='knowledgedocumentversion',
            constraint=models.CheckConstraint(condition=models.Q(('is_active', False), ('lifecycle', 'published'), _connector='OR'), name='ai_kn_active_is_published'),
        ),
        migrations.AddIndex(
            model_name='knowledgechunk',
            index=models.Index(fields=['version', 'searchable', 'ordinal'], name='ai_kn_chunk_search_idx'),
        ),
        migrations.AddConstraint(
            model_name='knowledgechunk',
            constraint=models.UniqueConstraint(fields=('version', 'ordinal'), name='uniq_ai_kn_chunk_ordinal'),
        ),
        migrations.AddIndex(
            model_name='knowledgeingestionjob',
            index=models.Index(fields=['status', '-created_at'], name='ai_kn_job_status_idx'),
        ),
        migrations.AddConstraint(
            model_name='knowledgeingestionjob',
            constraint=models.UniqueConstraint(fields=('tenant_key', 'corpus_id', 'idempotency_key'), name='uniq_ai_kn_job_idempotency'),
        ),
    ]
