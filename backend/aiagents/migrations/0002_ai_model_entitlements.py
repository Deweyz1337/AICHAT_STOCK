# Generated manually for auth/model entitlement implementation on 2026-07-08

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


def backfill_ai_tenant_keys(apps, schema_editor):
    AnalysisRun = apps.get_model("aiagents", "AnalysisRun")
    AnalysisDisclaimerAcceptance = apps.get_model("aiagents", "AnalysisDisclaimerAcceptance")

    for run in AnalysisRun.objects.filter(tenant_key="").exclude(user_id=None):
        run.tenant_key = f"user:{run.user_id}"
        run.save(update_fields=["tenant_key"])

    for acceptance in AnalysisDisclaimerAcceptance.objects.filter(tenant_key="").exclude(user_id=None):
        acceptance.tenant_key = f"user:{acceptance.user_id}"
        acceptance.save(update_fields=["tenant_key"])


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("aiagents", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="AiModelProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.SlugField(max_length=60, unique=True)),
                ("name", models.CharField(max_length=120)),
                ("tier", models.CharField(choices=[("low", "Low"), ("premium", "Premium")], db_index=True, default="low", max_length=20)),
                ("llm_provider", models.CharField(default="openai_compatible", max_length=40)),
                ("backend_url", models.URLField(blank=True, default="", max_length=500)),
                ("quick_think_llm", models.CharField(max_length=120)),
                ("deep_think_llm", models.CharField(max_length=120)),
                ("temperature", models.CharField(blank=True, default="", max_length=20)),
                ("max_debate_rounds", models.PositiveSmallIntegerField(default=1)),
                ("max_risk_discuss_rounds", models.PositiveSmallIntegerField(default=1)),
                ("max_recur_limit", models.PositiveSmallIntegerField(default=80)),
                ("daily_run_limit", models.PositiveIntegerField(default=3)),
                ("monthly_run_limit", models.PositiveIntegerField(default=30)),
                ("concurrent_run_limit", models.PositiveSmallIntegerField(default=1)),
                ("requires_verified_email", models.BooleanField(default=False)),
                ("is_active", models.BooleanField(default=True)),
                ("is_default", models.BooleanField(default=False)),
                ("priority", models.IntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "db_table": "ai_model_profiles",
                "ordering": ["-priority", "key"],
                "indexes": [
                    models.Index(fields=["tier", "is_active"], name="ai_model_pr_tier_1dc1a8_idx"),
                    models.Index(fields=["is_default", "is_active"], name="ai_model_pr_is_def_97e5b6_idx"),
                ],
            },
        ),
        migrations.AddField(
            model_name="analysisrun",
            name="model_profile_key",
            field=models.CharField(db_index=True, default="low", max_length=60),
        ),
        migrations.AddField(
            model_name="analysisrun",
            name="model_tier",
            field=models.CharField(db_index=True, default="low", max_length=20),
        ),
        migrations.AddField(
            model_name="analysisdisclaimeracceptance",
            name="tenant_key",
            field=models.CharField(db_index=True, default="", max_length=80),
        ),
        migrations.RunPython(backfill_ai_tenant_keys, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name="analysisdisclaimeracceptance",
            name="uniq_ai_disclaimer_acceptance",
        ),
        migrations.AlterField(
            model_name="analysisrun",
            name="user",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="ai_analysis_runs", to=settings.AUTH_USER_MODEL),
        ),
        migrations.AlterField(
            model_name="analysisdisclaimeracceptance",
            name="user",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="ai_disclaimer_acceptances", to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddConstraint(
            model_name="analysisdisclaimeracceptance",
            constraint=models.UniqueConstraint(fields=("tenant_key", "version"), name="uniq_ai_disclaimer_acceptance_tenant"),
        ),
        migrations.CreateModel(
            name="AiModelEntitlement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("is_active", models.BooleanField(default=True)),
                ("starts_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("expires_at", models.DateTimeField(blank=True, null=True)),
                ("notes", models.CharField(blank=True, default="", max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("granted_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="granted_ai_model_entitlements", to=settings.AUTH_USER_MODEL)),
                ("model_profile", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="entitlements", to="aiagents.aimodelprofile")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="ai_model_entitlements", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "db_table": "ai_model_entitlements",
                "indexes": [
                    models.Index(fields=["user", "is_active"], name="ai_model_en_user_id_08e31c_idx"),
                    models.Index(fields=["starts_at", "expires_at"], name="ai_model_en_starts__a6f237_idx"),
                ],
            },
        ),
        migrations.CreateModel(
            name="AiEntitlementAuditEvent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("event_type", models.CharField(choices=[("granted", "Granted"), ("updated", "Updated"), ("revoked", "Revoked"), ("expired", "Expired")], max_length=30)),
                ("payload", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("actor", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="ai_entitlement_audit_events", to=settings.AUTH_USER_MODEL)),
                ("entitlement", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="audit_events", to="aiagents.aimodelentitlement")),
            ],
            options={
                "db_table": "ai_entitlement_audit_events",
                "indexes": [
                    models.Index(fields=["entitlement", "created_at"], name="ai_entitle_entitle_863b0f_idx"),
                    models.Index(fields=["actor", "created_at"], name="ai_entitle_actor_i_f30c49_idx"),
                    models.Index(fields=["event_type", "created_at"], name="ai_entitle_event_t_dfadff_idx"),
                ],
            },
        ),
    ]
