# Generated manually because local PostgreSQL was not reachable during makemigrations.

import uuid

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="AnalysisRun",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("tenant_key", models.CharField(db_index=True, max_length=64)),
                ("ticker", models.CharField(db_index=True, max_length=20)),
                ("market", models.CharField(db_index=True, default="VN", max_length=8)),
                ("analysis_date", models.DateField(db_index=True)),
                ("status", models.CharField(choices=[("queued", "Queued"), ("running", "Running"), ("completed", "Completed"), ("failed", "Failed"), ("cancelled", "Cancelled")], db_index=True, default="queued", max_length=20)),
                ("task_id", models.CharField(blank=True, default="", max_length=120)),
                ("output_language", models.CharField(default="Vietnamese", max_length=40)),
                ("config_snapshot", models.JSONField(blank=True, default=dict)),
                ("data_sources", models.JSONField(blank=True, default=dict)),
                ("market_rules_snapshot", models.JSONField(blank=True, default=dict)),
                ("estimated_cost_usd", models.DecimalField(blank=True, decimal_places=6, max_digits=14, null=True)),
                ("disclaimer_version", models.CharField(max_length=80)),
                ("error_code", models.CharField(blank=True, default="", max_length=60)),
                ("error_message", models.CharField(blank=True, default="", max_length=500)),
                ("started_at", models.DateTimeField(blank=True, null=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="ai_analysis_runs", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "db_table": "ai_analysis_runs",
                "ordering": ["-created_at"],
                "indexes": [
                    models.Index(fields=["tenant_key", "ticker", "-created_at"], name="ai_analysis_tenant__c8cb2b_idx"),
                    models.Index(fields=["user", "status", "-created_at"], name="ai_analysis_user_id_4a5f39_idx"),
                    models.Index(fields=["status", "created_at"], name="ai_analysis_status_088e21_idx"),
                ],
            },
        ),
        migrations.CreateModel(
            name="LlmModelPrice",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("provider", models.CharField(max_length=40)),
                ("model", models.CharField(max_length=120)),
                ("input_usd_per_1m_tokens", models.DecimalField(decimal_places=6, max_digits=14)),
                ("output_usd_per_1m_tokens", models.DecimalField(decimal_places=6, max_digits=14)),
                ("effective_from", models.DateField(default=django.utils.timezone.localdate)),
                ("effective_to", models.DateField(blank=True, null=True)),
                ("currency", models.CharField(default="USD", max_length=8)),
                ("source_note", models.CharField(blank=True, default="", max_length=255)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={
                "db_table": "ai_llm_model_prices",
                "indexes": [
                    models.Index(fields=["provider", "model", "is_active"], name="ai_llm_mode_provide_1695e1_idx"),
                ],
            },
        ),
        migrations.CreateModel(
            name="AnalysisDisclaimerAcceptance",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("version", models.CharField(max_length=80)),
                ("accepted_at", models.DateTimeField(auto_now_add=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="ai_disclaimer_acceptances", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "db_table": "ai_disclaimer_acceptances",
            },
        ),
        migrations.CreateModel(
            name="AgentMemoryEntry",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("tenant_key", models.CharField(db_index=True, max_length=64)),
                ("ticker", models.CharField(db_index=True, max_length=20)),
                ("trade_date", models.DateField(db_index=True)),
                ("rating", models.CharField(blank=True, default="", max_length=30)),
                ("decision", models.TextField(blank=True, default="")),
                ("status", models.CharField(choices=[("pending", "Pending"), ("resolved", "Resolved")], default="pending", max_length=20)),
                ("raw_return", models.DecimalField(blank=True, decimal_places=6, max_digits=12, null=True)),
                ("alpha_return", models.DecimalField(blank=True, decimal_places=6, max_digits=12, null=True)),
                ("holding_days", models.IntegerField(blank=True, null=True)),
                ("reflection", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("resolved_at", models.DateTimeField(blank=True, null=True)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="ai_memory_entries", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "db_table": "ai_agent_memory_entries",
            },
        ),
        migrations.CreateModel(
            name="AnalysisEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("event_type", models.CharField(max_length=40)),
                ("message", models.CharField(max_length=500)),
                ("progress", models.PositiveSmallIntegerField(default=0)),
                ("payload", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("analysis_run", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="events", to="aiagents.analysisrun")),
            ],
            options={
                "db_table": "ai_analysis_events",
                "ordering": ["created_at", "id"],
                "indexes": [
                    models.Index(fields=["analysis_run", "created_at"], name="ai_analysis_analysi_3f023b_idx"),
                ],
            },
        ),
        migrations.CreateModel(
            name="AnalysisNewsItem",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("ticker", models.CharField(db_index=True, max_length=20)),
                ("title", models.CharField(max_length=500)),
                ("source_name", models.CharField(blank=True, default="", max_length=160)),
                ("url", models.URLField(blank=True, default="", max_length=1000)),
                ("published_at", models.DateTimeField(blank=True, null=True)),
                ("language", models.CharField(default="vi", max_length=16)),
                ("summary", models.TextField(blank=True, default="")),
                ("matched_terms", models.JSONField(blank=True, default=list)),
                ("relevance_score", models.DecimalField(blank=True, decimal_places=4, max_digits=5, null=True)),
                ("source_quality", models.CharField(blank=True, default="", max_length=40)),
                ("is_stale", models.BooleanField(default=False)),
                ("stale_reason", models.CharField(blank=True, default="", max_length=255)),
                ("raw_payload", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("analysis_run", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="news_items", to="aiagents.analysisrun")),
            ],
            options={
                "db_table": "ai_analysis_news_items",
                "indexes": [
                    models.Index(fields=["analysis_run", "published_at"], name="ai_analysis_analysi_a9b708_idx"),
                    models.Index(fields=["ticker", "published_at"], name="ai_analysis_ticker_8d4867_idx"),
                ],
            },
        ),
        migrations.CreateModel(
            name="AnalysisResult",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("final_decision", models.TextField()),
                ("decision_label", models.CharField(blank=True, default="", max_length=30)),
                ("confidence", models.DecimalField(blank=True, decimal_places=2, max_digits=5, null=True)),
                ("summary_markdown", models.TextField(blank=True, default="")),
                ("full_report_markdown", models.TextField(blank=True, default="")),
                ("report_sections", models.JSONField(blank=True, default=dict)),
                ("final_state", models.JSONField(blank=True, default=dict)),
                ("data_sources", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("analysis_run", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="result", to="aiagents.analysisrun")),
            ],
            options={
                "db_table": "ai_analysis_results",
            },
        ),
        migrations.CreateModel(
            name="AnalysisUsage",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("provider", models.CharField(max_length=40)),
                ("model", models.CharField(max_length=120)),
                ("agent_name", models.CharField(blank=True, default="", max_length=80)),
                ("input_tokens", models.IntegerField(blank=True, null=True)),
                ("output_tokens", models.IntegerField(blank=True, null=True)),
                ("latency_ms", models.IntegerField(blank=True, null=True)),
                ("cost_usd", models.DecimalField(blank=True, decimal_places=6, max_digits=14, null=True)),
                ("source", models.CharField(choices=[("provider", "Provider"), ("callback", "Callback"), ("estimated", "Estimated"), ("manual", "Manual")], default="callback", max_length=30)),
                ("pricing_snapshot", models.JSONField(blank=True, default=dict)),
                ("raw_usage_payload", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("analysis_run", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="usage_rows", to="aiagents.analysisrun")),
            ],
            options={
                "db_table": "ai_analysis_usage",
                "indexes": [
                    models.Index(fields=["analysis_run", "created_at"], name="ai_analysis_analysi_6b9634_idx"),
                    models.Index(fields=["provider", "model", "created_at"], name="ai_analysis_provide_8affdc_idx"),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="llmmodelprice",
            constraint=models.UniqueConstraint(fields=("provider", "model", "effective_from"), name="uniq_ai_llm_model_price_effective_date"),
        ),
        migrations.AddConstraint(
            model_name="analysisdisclaimeracceptance",
            constraint=models.UniqueConstraint(fields=("user", "version"), name="uniq_ai_disclaimer_acceptance"),
        ),
        migrations.AddConstraint(
            model_name="agentmemoryentry",
            constraint=models.UniqueConstraint(fields=("tenant_key", "user", "ticker", "trade_date"), name="uniq_ai_agent_memory_entry_per_user_date"),
        ),
    ]
