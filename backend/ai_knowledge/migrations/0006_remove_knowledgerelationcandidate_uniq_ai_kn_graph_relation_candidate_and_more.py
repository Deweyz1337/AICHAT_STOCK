from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('ai_knowledge', '0005_knowledgeentity_knowledgegraphrelease_and_more'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='knowledgerelationcandidate',
            name='uniq_ai_kn_graph_relation_candidate',
        ),
        migrations.AddConstraint(
            model_name='knowledgerelationcandidate',
            constraint=models.UniqueConstraint(fields=('tenant_key', 'corpus_id', 'subject', 'predicate', 'object', 'source_version'), name='uniq_ai_kn_graph_relation_candidate'),
        ),
    ]
