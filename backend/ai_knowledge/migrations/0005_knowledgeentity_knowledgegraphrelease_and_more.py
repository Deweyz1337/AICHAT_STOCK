import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ai_knowledge', '0004_knowledgereviewdecision'),
    ]

    operations = [
        migrations.CreateModel(
            name='KnowledgeEntity',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('tenant_key', models.CharField(db_index=True, default='public', max_length=64)),
                ('corpus_id', models.CharField(db_index=True, max_length=96)),
                ('entity_type', models.CharField(choices=[('issuer', 'Issuer'), ('person', 'Person'), ('organization', 'Organization')], max_length=24)),
                ('canonical_name', models.CharField(max_length=500)),
                ('authority_kind', models.CharField(max_length=48)),
                ('authority_ref', models.CharField(max_length=256)),
                ('graph_eligible', models.BooleanField(db_index=True, default=False)),
                ('review_status', models.CharField(choices=[('pending', 'Pending'), ('accepted', 'Accepted'), ('rejected', 'Rejected')], db_index=True, default='pending', max_length=16)),
                ('metadata', models.JSONField(blank=True, default=dict)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'db_table': 'ai_knowledge_graph_entities',
                'indexes': [models.Index(fields=['tenant_key', 'corpus_id', 'entity_type', 'graph_eligible'], name='ai_kn_graph_entity_lookup')],
                'constraints': [models.UniqueConstraint(fields=('tenant_key', 'corpus_id', 'authority_kind', 'authority_ref'), name='uniq_ai_kn_graph_entity_authority'), models.CheckConstraint(condition=models.Q(('graph_eligible', False), ('review_status', 'accepted'), _connector='OR'), name='ai_kn_graph_entity_eligible_reviewed')],
            },
        ),
        migrations.CreateModel(
            name='KnowledgeGraphRelease',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('release_id', models.CharField(max_length=96, unique=True)),
                ('tenant_key', models.CharField(default='public', max_length=64)),
                ('corpus_id', models.CharField(max_length=96)),
                ('schema_version', models.CharField(max_length=48)),
                ('extractor_version', models.CharField(max_length=48)),
                ('manifest_sha256', models.CharField(max_length=64, unique=True)),
                ('manifest', models.JSONField()),
                ('status', models.CharField(choices=[('building', 'Building'), ('staged', 'Staged'), ('active', 'Active'), ('retired', 'Retired'), ('failed', 'Failed')], db_index=True, default='building', max_length=16)),
                ('entity_count', models.PositiveIntegerField(default=0)),
                ('relation_count', models.PositiveIntegerField(default=0)),
                ('evidence_count', models.PositiveIntegerField(default=0)),
                ('staged_at', models.DateTimeField(blank=True, null=True)),
                ('activated_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'db_table': 'ai_knowledge_graph_releases',
                'indexes': [models.Index(fields=['tenant_key', 'corpus_id', 'status'], name='ai_kn_graph_release_lookup')],
                'constraints': [models.UniqueConstraint(condition=models.Q(('status', 'active')), fields=('tenant_key', 'corpus_id'), name='uniq_ai_kn_active_graph_release')],
            },
        ),
        migrations.CreateModel(
            name='KnowledgeRelationCandidate',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('tenant_key', models.CharField(db_index=True, default='public', max_length=64)),
                ('corpus_id', models.CharField(db_index=True, max_length=96)),
                ('predicate', models.CharField(choices=[('HAS_BOARD_MEMBER', 'Has board member'), ('HAS_EXECUTIVE', 'Has executive'), ('HAS_SUBSIDIARY', 'Has subsidiary'), ('HAS_ASSOCIATE', 'Has associate')], db_index=True, max_length=64)),
                ('reporting_period_start', models.DateField(blank=True, null=True)),
                ('reporting_period_end', models.DateField(blank=True, null=True)),
                ('valid_from', models.DateField(blank=True, null=True)),
                ('valid_to', models.DateField(blank=True, null=True)),
                ('known_as_of', models.DateTimeField(blank=True, null=True)),
                ('attributes', models.JSONField(blank=True, default=dict)),
                ('extraction_method', models.CharField(max_length=48)),
                ('extraction_version', models.CharField(max_length=48)),
                ('confidence', models.DecimalField(decimal_places=4, max_digits=5)),
                ('graph_eligible', models.BooleanField(db_index=True, default=False)),
                ('ineligibility_code', models.CharField(blank=True, default='', max_length=64)),
                ('review_status', models.CharField(choices=[('pending', 'Pending'), ('accepted', 'Accepted'), ('rejected', 'Rejected')], db_index=True, default='pending', max_length=16)),
                ('access_policy_key', models.CharField(default='rights-pending', max_length=96)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('object', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='object_candidates', to='ai_knowledge.knowledgeentity')),
                ('source_chunk', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='graph_relation_candidates', to='ai_knowledge.knowledgechunk')),
                ('source_version', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='graph_relation_candidates', to='ai_knowledge.knowledgedocumentversion')),
                ('subject', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='subject_candidates', to='ai_knowledge.knowledgeentity')),
            ],
            options={
                'db_table': 'ai_knowledge_graph_relation_candidates',
            },
        ),
        migrations.CreateModel(
            name='KnowledgeRelation',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('predicate', models.CharField(choices=[('HAS_BOARD_MEMBER', 'Has board member'), ('HAS_EXECUTIVE', 'Has executive'), ('HAS_SUBSIDIARY', 'Has subsidiary'), ('HAS_ASSOCIATE', 'Has associate')], db_index=True, max_length=64)),
                ('valid_from', models.DateField(blank=True, null=True)),
                ('valid_to', models.DateField(blank=True, null=True)),
                ('known_as_of', models.DateTimeField(blank=True, null=True)),
                ('reporting_period_end', models.DateField(blank=True, null=True)),
                ('attributes', models.JSONField(blank=True, default=dict)),
                ('access_policy_key', models.CharField(max_length=96)),
                ('tombstoned_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('object', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='object_relations', to='ai_knowledge.knowledgeentity')),
                ('release', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='relations', to='ai_knowledge.knowledgegraphrelease')),
                ('subject', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='subject_relations', to='ai_knowledge.knowledgeentity')),
                ('source_candidate', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='published_relations', to='ai_knowledge.knowledgerelationcandidate')),
            ],
            options={
                'db_table': 'ai_knowledge_graph_relations',
            },
        ),
        migrations.CreateModel(
            name='KnowledgeRelationCorrection',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('field_name', models.CharField(max_length=64)),
                ('old_value', models.JSONField(blank=True, null=True)),
                ('new_value', models.JSONField(blank=True, null=True)),
                ('actor_id', models.CharField(max_length=128)),
                ('reason', models.CharField(max_length=1000)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('candidate', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='corrections', to='ai_knowledge.knowledgerelationcandidate')),
            ],
            options={
                'db_table': 'ai_knowledge_graph_relation_corrections',
            },
        ),
        migrations.CreateModel(
            name='KnowledgeRelationEvidence',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('page_start', models.PositiveIntegerField(blank=True, null=True)),
                ('page_end', models.PositiveIntegerField(blank=True, null=True)),
                ('source_locator', models.CharField(blank=True, default='', max_length=1000)),
                ('evidence_sha256', models.CharField(max_length=64)),
                ('access_policy_snapshot', models.JSONField(default=dict)),
                ('revocation_ref', models.CharField(blank=True, default='', max_length=128)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('chunk', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='graph_relation_evidence', to='ai_knowledge.knowledgechunk')),
                ('document_version', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='graph_relation_evidence', to='ai_knowledge.knowledgedocumentversion')),
                ('relation', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='evidence', to='ai_knowledge.knowledgerelation')),
            ],
            options={
                'db_table': 'ai_knowledge_graph_relation_evidence',
            },
        ),
        migrations.CreateModel(
            name='KnowledgeRelationReviewDecision',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('decision', models.CharField(choices=[('pending', 'Pending'), ('accepted', 'Accepted'), ('rejected', 'Rejected')], max_length=16)),
                ('reviewer_id', models.CharField(max_length=128)),
                ('reason_code', models.CharField(max_length=64)),
                ('reason', models.CharField(max_length=1000)),
                ('artifact_path', models.CharField(blank=True, default='', max_length=1000)),
                ('artifact_sha256', models.CharField(blank=True, default='', max_length=64)),
                ('metadata', models.JSONField(blank=True, default=dict)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('candidate', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='review_decisions', to='ai_knowledge.knowledgerelationcandidate')),
            ],
            options={
                'db_table': 'ai_knowledge_graph_relation_reviews',
            },
        ),
        migrations.CreateModel(
            name='KnowledgeRelationSetCoverage',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('tenant_key', models.CharField(db_index=True, default='public', max_length=64)),
                ('corpus_id', models.CharField(db_index=True, max_length=96)),
                ('predicate', models.CharField(choices=[('HAS_BOARD_MEMBER', 'Has board member'), ('HAS_EXECUTIVE', 'Has executive'), ('HAS_SUBSIDIARY', 'Has subsidiary'), ('HAS_ASSOCIATE', 'Has associate')], max_length=64)),
                ('reporting_period_start', models.DateField(blank=True, null=True)),
                ('reporting_period_end', models.DateField(blank=True, null=True)),
                ('expected_cardinality', models.PositiveIntegerField(blank=True, null=True)),
                ('extracted_cardinality', models.PositiveIntegerField(default=0)),
                ('completeness_status', models.CharField(choices=[('unknown', 'Unknown'), ('partial', 'Partial'), ('complete', 'Complete'), ('rejected', 'Rejected')], db_index=True, default='unknown', max_length=16)),
                ('review_status', models.CharField(choices=[('pending', 'Pending'), ('accepted', 'Accepted'), ('rejected', 'Rejected')], db_index=True, default='pending', max_length=16)),
                ('evidence', models.JSONField(blank=True, default=list)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('subject', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='relation_set_coverage', to='ai_knowledge.knowledgeentity')),
            ],
            options={
                'db_table': 'ai_knowledge_graph_relation_set_coverage',
            },
        ),
        migrations.CreateModel(
            name='KnowledgeEntityAlias',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('alias', models.CharField(max_length=500)),
                ('alias_normalized', models.CharField(max_length=500)),
                ('alias_type', models.CharField(default='source_name', max_length=32)),
                ('language', models.CharField(default='vi', max_length=16)),
                ('source', models.CharField(default='document_metadata', max_length=96)),
                ('review_status', models.CharField(choices=[('pending', 'Pending'), ('accepted', 'Accepted'), ('rejected', 'Rejected')], db_index=True, default='pending', max_length=16)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('entity', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='aliases', to='ai_knowledge.knowledgeentity')),
            ],
            options={
                'db_table': 'ai_knowledge_graph_entity_aliases',
                'indexes': [models.Index(fields=['alias_normalized', 'review_status'], name='ai_kn_graph_alias_lookup')],
                'constraints': [models.UniqueConstraint(fields=('entity', 'alias_normalized', 'language'), name='uniq_ai_kn_graph_entity_alias')],
            },
        ),
        migrations.CreateModel(
            name='KnowledgeEntityMention',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('raw_text', models.CharField(max_length=500)),
                ('normalized_text', models.CharField(max_length=500)),
                ('start_offset', models.PositiveIntegerField(blank=True, null=True)),
                ('end_offset', models.PositiveIntegerField(blank=True, null=True)),
                ('source_locator', models.CharField(blank=True, default='', max_length=1000)),
                ('extraction_method', models.CharField(max_length=48)),
                ('extraction_version', models.CharField(max_length=48)),
                ('confidence', models.DecimalField(decimal_places=4, max_digits=5)),
                ('review_status', models.CharField(choices=[('pending', 'Pending'), ('accepted', 'Accepted'), ('rejected', 'Rejected')], db_index=True, default='pending', max_length=16)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('chunk', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='graph_mentions', to='ai_knowledge.knowledgechunk')),
                ('entity', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='mentions', to='ai_knowledge.knowledgeentity')),
            ],
            options={
                'db_table': 'ai_knowledge_graph_entity_mentions',
                'indexes': [models.Index(fields=['chunk', 'review_status'], name='ai_kn_graph_mention_lookup')],
                'constraints': [models.CheckConstraint(condition=models.Q(('end_offset__isnull', True), ('start_offset__isnull', True), ('end_offset__gte', models.F('start_offset')), _connector='OR'), name='ai_kn_graph_mention_offset_order')],
            },
        ),
        migrations.AddIndex(
            model_name='knowledgerelationcandidate',
            index=models.Index(fields=['tenant_key', 'corpus_id', 'predicate', 'review_status', 'graph_eligible'], name='ai_kn_graph_candidate_lookup'),
        ),
        migrations.AddConstraint(
            model_name='knowledgerelationcandidate',
            constraint=models.UniqueConstraint(fields=('tenant_key', 'corpus_id', 'subject', 'predicate', 'object', 'source_version', 'source_chunk'), name='uniq_ai_kn_graph_relation_candidate'),
        ),
        migrations.AddConstraint(
            model_name='knowledgerelationcandidate',
            constraint=models.CheckConstraint(condition=models.Q(('valid_to__isnull', True), ('valid_from__isnull', True), ('valid_to__gte', models.F('valid_from')), _connector='OR'), name='ai_kn_graph_candidate_valid_order'),
        ),
        migrations.AddConstraint(
            model_name='knowledgerelationcandidate',
            constraint=models.CheckConstraint(condition=models.Q(('graph_eligible', False), models.Q(('review_status', 'accepted'), ('ineligibility_code', '')), _connector='OR'), name='ai_kn_graph_candidate_eligible_reviewed'),
        ),
        migrations.AddConstraint(
            model_name='knowledgerelationcandidate',
            constraint=models.CheckConstraint(condition=models.Q(('subject', models.F('object')), _negated=True), name='ai_kn_graph_candidate_no_self_edge'),
        ),
        migrations.AddConstraint(
            model_name='knowledgerelationcandidate',
            constraint=models.CheckConstraint(condition=models.Q(('predicate__in', ['HAS_BOARD_MEMBER', 'HAS_EXECUTIVE', 'HAS_SUBSIDIARY', 'HAS_ASSOCIATE'])), name='ai_kn_graph_candidate_predicate'),
        ),
        migrations.AddIndex(
            model_name='knowledgerelation',
            index=models.Index(fields=['release', 'subject', 'predicate', 'tombstoned_at'], name='ai_kn_graph_relation_lookup'),
        ),
        migrations.AddConstraint(
            model_name='knowledgerelation',
            constraint=models.UniqueConstraint(fields=('release', 'subject', 'predicate', 'object', 'reporting_period_end'), name='uniq_ai_kn_graph_release_relation', nulls_distinct=False),
        ),
        migrations.AddConstraint(
            model_name='knowledgerelation',
            constraint=models.CheckConstraint(condition=models.Q(('valid_to__isnull', True), ('valid_from__isnull', True), ('valid_to__gte', models.F('valid_from')), _connector='OR'), name='ai_kn_graph_relation_valid_order'),
        ),
        migrations.AddConstraint(
            model_name='knowledgerelation',
            constraint=models.CheckConstraint(condition=models.Q(('subject', models.F('object')), _negated=True), name='ai_kn_graph_relation_no_self_edge'),
        ),
        migrations.AddConstraint(
            model_name='knowledgerelation',
            constraint=models.CheckConstraint(condition=models.Q(('predicate__in', ['HAS_BOARD_MEMBER', 'HAS_EXECUTIVE', 'HAS_SUBSIDIARY', 'HAS_ASSOCIATE'])), name='ai_kn_graph_relation_predicate'),
        ),
        migrations.AddIndex(
            model_name='knowledgerelationcorrection',
            index=models.Index(fields=['candidate', '-created_at'], name='ai_kn_graph_corr_candidate'),
        ),
        migrations.AddIndex(
            model_name='knowledgerelationevidence',
            index=models.Index(fields=['relation', 'document_version'], name='ai_kn_graph_evidence_lookup'),
        ),
        migrations.AddConstraint(
            model_name='knowledgerelationevidence',
            constraint=models.UniqueConstraint(fields=('relation', 'document_version', 'chunk'), name='uniq_ai_kn_graph_relation_evidence'),
        ),
        migrations.AddIndex(
            model_name='knowledgerelationreviewdecision',
            index=models.Index(fields=['candidate', '-created_at'], name='ai_kn_graph_review_candidate'),
        ),
        migrations.AddConstraint(
            model_name='knowledgerelationreviewdecision',
            constraint=models.CheckConstraint(condition=models.Q(('decision__in', ['accepted', 'rejected'])), name='ai_kn_graph_review_terminal_decision'),
        ),
        migrations.AddConstraint(
            model_name='knowledgerelationsetcoverage',
            constraint=models.UniqueConstraint(fields=('tenant_key', 'corpus_id', 'subject', 'predicate', 'reporting_period_end'), name='uniq_ai_kn_graph_relation_coverage', nulls_distinct=False),
        ),
        migrations.AddConstraint(
            model_name='knowledgerelationsetcoverage',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('completeness_status', 'complete'), _negated=True), ('review_status', 'accepted'), _connector='OR'), name='ai_kn_graph_complete_coverage_reviewed'),
        ),
        migrations.AddConstraint(
            model_name='knowledgerelationsetcoverage',
            constraint=models.CheckConstraint(condition=models.Q(('predicate__in', ['HAS_BOARD_MEMBER', 'HAS_EXECUTIVE', 'HAS_SUBSIDIARY', 'HAS_ASSOCIATE'])), name='ai_kn_graph_coverage_predicate'),
        ),
    ]
