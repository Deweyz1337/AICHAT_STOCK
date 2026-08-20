from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import yaml
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError
from django.db.models import Exists, OuterRef
from django.utils import timezone

from ai_chat.models import ChatConversation, ChatEvent, ChatEvidence, ChatTurn, ChatUsageLedger


class Command(BaseCommand):
    help = "Report or purge terminal Chat v2 history under the approved retention policy."

    def add_arguments(self, parser):
        scope = parser.add_mutually_exclusive_group(required=True)
        scope.add_argument("--tenant-key", default=None, help="Purge one tenant scope only.")
        scope.add_argument("--all-tenants", action="store_true", help="Allow every tenant only with --confirm-all-tenants.")
        parser.add_argument("--confirm-all-tenants", action="store_true", help="Required acknowledgement for --all-tenants.")
        parser.add_argument("--older-than-days", type=int, default=None)
        parser.add_argument("--history-days", type=int, default=None)
        parser.add_argument("--usage-days", type=int, default=None)
        parser.add_argument("--approval-reference", default=None)
        parser.add_argument("--batch-size", type=int, default=None)
        parser.add_argument("--execute", action="store_true", help="Actually delete rows; default is dry-run.")

    def handle(self, *args, **options):
        if options["all_tenants"] and not options["confirm_all_tenants"]:
            raise CommandError("refusing global purge: pass --confirm-all-tenants with --all-tenants")
        tenant_key = options.get("tenant_key")
        history_days = options.get("history_days")
        if history_days is None:
            history_days = options.get("older_than_days")
        if history_days is None:
            history_days = _optional_days(getattr(settings, "AI_CHAT_HISTORY_RETENTION_DAYS", None))
        usage_days = options.get("usage_days")
        if usage_days is None:
            usage_days = _optional_days(getattr(settings, "AI_CHAT_USAGE_RETENTION_DAYS", None))
        approval = (options.get("approval_reference") or getattr(
            settings, "AI_CHAT_RETENTION_APPROVAL_REFERENCE", ""
        )).strip()
        batch_size = options.get("batch_size")
        if batch_size is None:
            batch_size = int(getattr(settings, "AI_CHAT_RETENTION_BATCH_SIZE", 500))
        if batch_size < 1 or batch_size > 5000:
            raise CommandError("batch-size must be between 1 and 5000")
        if history_days is not None and history_days < 1:
            raise CommandError("history-days must be >= 1")
        if usage_days is not None and usage_days < 1:
            raise CommandError("usage-days must be >= 1")

        governance = _governance_policy()
        retention = governance.get("retention") or {}
        approval_status = str(governance.get("approval_status") or "")
        retention_status = str(retention.get("status") or "")
        configured_history = _optional_days(retention.get("chat_history_days"))
        configured_usage = _optional_days(retention.get("usage_ledger_days"))
        policy_state = f"approval_status={approval_status or 'unknown'} retention_status={retention_status or 'unknown'}"

        if options["execute"]:
            if not approval:
                raise CommandError("refusing execute: explicit retention approval reference is required")
            if history_days is None or usage_days is None:
                raise CommandError("refusing execute: history and usage retention days must both be configured")
            if history_days != usage_days:
                raise CommandError("refusing execute: history and usage retention cutoffs must be equal")
            if approval_status != "approved" or retention_status != "approved":
                raise CommandError(f"refusing execute: retention policy is not approved ({policy_state})")
            if configured_history != history_days or configured_usage != usage_days:
                raise CommandError("refusing execute: requested cutoffs do not match the approved governance policy")
        elif history_days is None:
            self.stdout.write(f"mode=dry-run {policy_state} history_days=null usage_days={_display(usage_days)}")
            self.stdout.write("No rows deleted. Configure history/usage periods and approval before --execute.")
            return

        if usage_days is None:
            usage_days = history_days
        cutoff = timezone.now() - timedelta(days=history_days)
        terminal = {ChatTurn.Status.COMPLETED, ChatTurn.Status.FAILED, ChatTurn.Status.CANCELLED}
        try:
            candidate_qs = ChatTurn.objects.filter(
                status__in=terminal, completed_at__isnull=False, completed_at__lt=cutoff,
            ).order_by("completed_at", "id")
            if tenant_key:
                candidate_qs = candidate_qs.filter(tenant_key=tenant_key)
            candidate_count = candidate_qs.count()
            candidate_ids = candidate_qs.values("id")
            cascade_events = ChatEvent.objects.filter(turn_id__in=candidate_ids).count()
            cascade_evidence = ChatEvidence.objects.filter(turn_id__in=candidate_ids).count()
            cascade_usage = ChatUsageLedger.objects.filter(turn_id__in=candidate_ids).count()
            affected_conversations = candidate_qs.values("conversation_id").distinct()
            retained_turn = ChatTurn.objects.filter(
                conversation_id=OuterRef("pk"),
            ).exclude(id__in=candidate_ids)
            post_delete_empty = ChatConversation.objects.filter(
                id__in=affected_conversations, updated_at__lt=cutoff,
            ).annotate(has_retained_turn=Exists(retained_turn)).filter(
                has_retained_turn=False,
            ).count()
        except OperationalError as exc:
            raise CommandError("Chat retention tables are unavailable; refusing purge") from exc

        mode = "execute" if options["execute"] else "dry-run"
        governance_label = "approved" if approval_status == "approved" and retention_status == "approved" else "approval_required"
        self.stdout.write(
            f"mode={mode} scope={'all' if options['all_tenants'] else tenant_key} governance={governance_label} {policy_state} history_days={history_days} usage_days={usage_days} "
            f"candidate_turns={candidate_count} cascade_events={cascade_events} "
            f"cascade_evidence={cascade_evidence} cascade_usage_ledger={cascade_usage} "
            f"candidate_events={cascade_events} candidate_evidence={cascade_evidence} "
            f"candidate_usage_entries={cascade_usage} candidate_conversations={post_delete_empty} "
            f"post_delete_empty_conversations={post_delete_empty}"
        )
        if not options["execute"]:
            self.stdout.write("No rows deleted. Re-run with --execute after reviewing counts and approval.")
            return

        deleted = {"turns": 0, "events": 0, "evidence": 0, "usage_ledger": 0, "conversations": 0, "rows": 0}
        while True:
            ids = list(candidate_qs.values_list("id", flat=True)[:batch_size])
            if not ids:
                break
            conversation_ids = list(ChatTurn.objects.filter(
                id__in=ids,
            ).values_list("conversation_id", flat=True).distinct())
            _merge_delete_breakdown(deleted, ChatTurn.objects.filter(id__in=ids).delete()[1])
            # Only inspect conversations touched by this batch; never load
            # the complete affected set into memory or delete unrelated old
            # conversations.
            conversation_qs = ChatConversation.objects.filter(
                id__in=conversation_ids, updated_at__lt=cutoff, turns__isnull=True,
            )
            _merge_delete_breakdown(deleted, conversation_qs.delete()[1])
        self.stdout.write(self.style.SUCCESS(
            "deleted_rows={rows} deleted_turns={turns} deleted_events={events} "
            "deleted_evidence={evidence} deleted_usage_ledger={usage_ledger} "
            "deleted_usage_entries={usage_ledger} "
            "deleted_conversations={conversations}".format(**deleted)
        ))


def _optional_days(value) -> int | None:
    if value in (None, "", "null"):
        return None
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise CommandError("retention days must be an integer or null") from exc


def _display(value) -> str:
    return "null" if value is None else str(value)


def _governance_policy() -> dict:
    path = Path(settings.BASE_DIR).parent / "contracts" / "ai_chat" / "v2" / "governance_matrix.v1.yaml"
    try:
        with path.open("r", encoding="utf-8") as handle:
            value = yaml.safe_load(handle) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise CommandError("retention governance policy is unavailable; refusing purge") from exc
    if not isinstance(value, dict):
        raise CommandError("retention governance policy is invalid; refusing purge")
    return value


def _merge_delete_breakdown(target: dict[str, int], breakdown: dict[str, int]) -> None:
    for label, count in breakdown.items():
        target["rows"] += count
        lowered = label.lower()
        if "chatturn" in lowered:
            target["turns"] += count
        elif "chatevent" in lowered:
            target["events"] += count
        elif "chatevidence" in lowered:
            target["evidence"] += count
        elif "chatusageledger" in lowered:
            target["usage_ledger"] += count
        elif "chatconversation" in lowered:
            target["conversations"] += count
