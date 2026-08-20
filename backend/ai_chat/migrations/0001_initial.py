# Generated manually for the R1 clean Chat boundary.
from django.db import migrations, models
import django.db.models.deletion
import uuid


class Migration(migrations.Migration):
    initial = True
    dependencies = []

    operations = [
        migrations.CreateModel(
            name="ChatConversation",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("tenant_key", models.CharField(db_index=True, max_length=64)),
                ("principal_id", models.CharField(db_index=True, max_length=128)),
                ("title", models.CharField(blank=True, default="", max_length=200)),
                ("locale", models.CharField(default="vi", max_length=12)),
                ("status", models.CharField(choices=[("active", "Active"), ("archived", "Archived")], db_index=True, default="active", max_length=16)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "db_table": "ai_chat_conversations_v2",
                "indexes": [models.Index(fields=["tenant_key", "principal_id", "-updated_at"], name="ai_chat_v2_conv_owner_idx")],
            },
        ),
        migrations.CreateModel(
            name="ChatTurn",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("tenant_key", models.CharField(db_index=True, max_length=64)),
                ("principal_id", models.CharField(db_index=True, max_length=128)),
                ("idempotency_key", models.CharField(max_length=160)),
                ("input_text", models.TextField()),
                ("request_payload", models.JSONField(blank=True, default=dict)),
                ("capability", models.CharField(default="unknown", max_length=80)),
                ("status", models.CharField(choices=[("admitted", "Admitted"), ("running", "Running"), ("completed", "Completed"), ("failed", "Failed"), ("cancel_requested", "Cancel requested"), ("cancelled", "Cancelled")], db_index=True, default="admitted", max_length=32)),
                ("answer_text", models.TextField(blank=True, default="")),
                ("answer_payload", models.JSONField(blank=True, default=dict)),
                ("error_code", models.CharField(blank=True, default="", max_length=64)),
                ("error_message", models.CharField(blank=True, default="", max_length=500)),
                ("sequence", models.PositiveIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("conversation", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="turns", to="ai_chat.chatconversation")),
            ],
            options={
                "db_table": "ai_chat_turns_v2",
                "indexes": [models.Index(fields=["tenant_key", "principal_id", "-created_at"], name="ai_chat_v2_turn_owner_idx")],
                "constraints": [models.UniqueConstraint(fields=("tenant_key", "principal_id", "idempotency_key"), name="uniq_ai_chat_v2_idempotency")],
            },
        ),
        migrations.CreateModel(
            name="ChatEvent",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("sequence", models.PositiveIntegerField()),
                ("event_type", models.CharField(max_length=32)),
                ("payload", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("turn", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="events", to="ai_chat.chatturn")),
            ],
            options={
                "db_table": "ai_chat_events_v2",
                "ordering": ["sequence"],
                "constraints": [models.UniqueConstraint(fields=("turn", "sequence"), name="uniq_ai_chat_v2_event_sequence")],
            },
        ),
        migrations.CreateModel(
            name="ChatEvidence",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("evidence_id", models.CharField(max_length=160)),
                ("source_type", models.CharField(max_length=48)),
                ("source_ref", models.CharField(max_length=500)),
                ("claim_scope", models.CharField(blank=True, default="", max_length=160)),
                ("metadata", models.JSONField(blank=True, default=dict)),
                ("accepted", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("turn", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="evidence", to="ai_chat.chatturn")),
            ],
            options={
                "db_table": "ai_chat_evidence_v2",
                "constraints": [models.UniqueConstraint(fields=("turn", "evidence_id"), name="uniq_ai_chat_v2_evidence_id")],
            },
        ),
        migrations.CreateModel(
            name="ChatUsageLedger",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("entry_type", models.CharField(choices=[("reserve", "Reserve"), ("settle", "Settle"), ("refund", "Refund")], max_length=16)),
                ("capability", models.CharField(max_length=80)),
                ("llm_calls", models.PositiveIntegerField(default=0)),
                ("tool_calls", models.PositiveIntegerField(default=0)),
                ("input_tokens", models.PositiveIntegerField(blank=True, null=True)),
                ("output_tokens", models.PositiveIntegerField(blank=True, null=True)),
                ("cost_usd", models.DecimalField(blank=True, decimal_places=6, max_digits=14, null=True)),
                ("pricing_snapshot", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("turn", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="usage_entries", to="ai_chat.chatturn")),
            ],
            options={
                "db_table": "ai_chat_usage_ledger_v2",
                "constraints": [models.UniqueConstraint(fields=("turn", "entry_type"), name="uniq_ai_chat_v2_usage_entry")],
            },
        ),
    ]
