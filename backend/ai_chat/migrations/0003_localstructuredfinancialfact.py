from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("ai_chat", "0002_chatturn_queued"),
    ]

    operations = [
        migrations.CreateModel(
            name="LocalStructuredFinancialFact",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("tenant_key", models.CharField(db_index=True, default="public", max_length=64)),
                ("corpus_id", models.CharField(db_index=True, max_length=96)),
                ("ticker", models.CharField(db_index=True, max_length=16)),
                ("metric_key", models.CharField(db_index=True, max_length=80)),
                ("period_end", models.DateField(db_index=True)),
                ("document_period_end", models.DateField(db_index=True)),
                ("value", models.DecimalField(decimal_places=12, max_digits=48)),
                ("unit", models.CharField(blank=True, default="", max_length=32)),
                ("currency", models.CharField(blank=True, default="", max_length=12)),
                ("consolidated", models.BooleanField()),
                ("report_type", models.CharField(max_length=64)),
                ("table_family", models.CharField(max_length=64)),
                ("row_label", models.CharField(max_length=500)),
                ("column_label", models.CharField(blank=True, default="", max_length=500)),
                ("position", models.CharField(blank=True, default="", max_length=24)),
                ("confidence", models.DecimalField(decimal_places=4, max_digits=5)),
                ("document_version_id", models.CharField(max_length=71)),
                ("chunk_id", models.CharField(max_length=64)),
                ("table_id", models.CharField(max_length=64)),
                ("cell_id", models.CharField(max_length=64)),
                ("source_uri", models.CharField(max_length=1000)),
                ("source_file", models.CharField(max_length=260)),
                ("source_locator", models.CharField(blank=True, default="", max_length=1000)),
                ("source_sha256", models.CharField(max_length=64)),
                ("page_start", models.PositiveIntegerField(blank=True, null=True)),
                ("page_end", models.PositiveIntegerField(blank=True, null=True)),
                ("projection_version", models.CharField(default="local-r1-projection/v1", max_length=48)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "db_table": "ai_chat_local_structured_financial_facts",
                "indexes": [
                    models.Index(fields=["tenant_key", "corpus_id", "ticker", "metric_key", "-period_end"], name="ai_chat_local_r1_lookup_idx"),
                    models.Index(fields=["document_version_id", "chunk_id"], name="ai_chat_local_r1_source_idx"),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("tenant_key", "corpus_id", "document_version_id", "chunk_id", "cell_id", "metric_key"),
                        name="uniq_ai_chat_local_r1_source_cell",
                    )
                ],
            },
        ),
    ]
