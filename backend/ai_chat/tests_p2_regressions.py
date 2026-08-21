from __future__ import annotations

import json
import logging
import threading
import unittest
import hmac
from datetime import timedelta
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from celery.exceptions import Retry
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, close_old_connections, connection
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from ai_chat.domain.contracts import AuthorizationContext, TurnRequest
from ai_chat.infrastructure.repository import ChatTurnRepository
from ai_chat.models import ChatConversation, ChatEvent, ChatEvidence, ChatTurn, ChatUsageLedger


class IdempotencyTransactionRegressionTests(TestCase):
    def test_integrity_race_rolls_back_implicit_conversation_before_replaying_winner(self):
        auth = AuthorizationContext("public", "guest:race")
        request = TurnRequest(text="P/E là gì?", idempotency_key="implicit-conversation-race")
        winner_conversation = ChatConversation.objects.create(
            tenant_key=auth.tenant_key,
            principal_id=auth.principal_id,
            title="winner",
            locale="vi",
        )
        winner = ChatTurn.objects.create(
            tenant_key=auth.tenant_key,
            principal_id=auth.principal_id,
            conversation=winner_conversation,
            idempotency_key=request.idempotency_key,
            input_text=request.text,
            request_payload={"locale": "vi"},
        )

        # Simulate the narrow concurrent window: the preflight lookup misses,
        # another transaction wins the unique key, then our insert reports
        # IntegrityError. The implicit conversation created by this request
        # must roll back with that failed insert.
        with patch(
            "ai_chat.infrastructure.repository.ChatTurn.objects.get",
            side_effect=[ChatTurn.DoesNotExist, winner],
        ), patch(
            "ai_chat.infrastructure.repository.ChatTurn.objects.create",
            side_effect=IntegrityError("unique idempotency key"),
        ):
            replay, created = ChatTurnRepository().get_or_create(auth, request)

        self.assertFalse(created)
        self.assertEqual(replay.id, winner.id)
        self.assertEqual(ChatConversation.objects.count(), 1)
        self.assertEqual(ChatTurn.objects.count(), 1)


@override_settings(ROOT_URLCONF="config.urls_chat")
class ConversationRecencyAndBoundedHistoryTests(TestCase):
    def _user(self):
        User = get_user_model()
        return User.objects.create_user(
            email="history-window@example.com",
            username="history-window",
            password="safe-test-password",
        )

    def _conversation(self, user, title: str, *, minutes_ago: int = 0) -> ChatConversation:
        conversation = ChatConversation.objects.create(
            tenant_key=f"user:{user.pk}",
            principal_id=f"user:{user.pk}",
            title=title,
            locale="vi",
        )
        if minutes_ago:
            ChatConversation.objects.filter(id=conversation.id).update(
                updated_at=timezone.now() - timedelta(minutes=minutes_ago)
            )
            conversation.refresh_from_db()
        return conversation

    def _turn(self, user, conversation: ChatConversation, key: str, *, minutes_ago: int) -> ChatTurn:
        turn = ChatTurn.objects.create(
            tenant_key=f"user:{user.pk}",
            principal_id=f"user:{user.pk}",
            conversation=conversation,
            idempotency_key=key,
            input_text=key,
            request_payload={"locale": "vi"},
        )
        ChatTurn.objects.filter(id=turn.id).update(
            created_at=timezone.now() - timedelta(minutes=minutes_ago)
        )
        return turn

    def test_new_turn_touches_existing_conversation_and_reorders_owner_list(self):
        user = self._user()
        auth = AuthorizationContext(f"user:{user.pk}", f"user:{user.pk}")
        target = self._conversation(user, "older", minutes_ago=20)
        newer = self._conversation(user, "newer", minutes_ago=10)
        before = target.updated_at

        ChatTurnRepository().get_or_create(
            auth,
            TurnRequest(
                text="new message",
                idempotency_key="touch-conversation",
                conversation_id=str(target.id),
            ),
        )

        target.refresh_from_db()
        ordered = list(ChatTurnRepository().list_conversations(auth, limit=10, offset=0))
        self.assertGreater(target.updated_at, before)
        self.assertGreater(target.updated_at, newer.updated_at)
        self.assertEqual(ordered[0].id, target.id)

    def test_default_history_is_bounded_and_contains_newest_turn_with_deterministic_pages(self):
        user = self._user()
        conversation = self._conversation(user, "long-history")
        for index in range(101):
            self._turn(user, conversation, f"long-history-{index}", minutes_ago=101 - index)
        newest = ChatTurn.objects.get(idempotency_key="long-history-100")
        self.client.force_login(user)

        first = self.client.get(f"/api/v2/ai/chat/conversations/{conversation.id}/turns")
        second = self.client.get(
            f"/api/v2/ai/chat/conversations/{conversation.id}/turns",
            {"limit": 100, "offset": 100},
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(len(first.json()["turns"]), 100)
        self.assertIn(str(newest.id), {item["turn_id"] for item in first.json()["turns"]})
        self.assertTrue(first.json()["pagination"]["has_more"])
        self.assertEqual(first.json()["pagination"]["next_offset"], 100)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(len(second.json()["turns"]), 1)
        self.assertFalse(second.json()["pagination"]["has_more"])
        self.assertEqual(
            set(item["turn_id"] for item in first.json()["turns"]).intersection(
                item["turn_id"] for item in second.json()["turns"]
            ),
            set(),
        )

    def test_absurd_history_offset_is_rejected_before_database_slice(self):
        user = self._user()
        conversation = self._conversation(user, "offset")
        self.client.force_login(user)

        response = self.client.get(
            f"/api/v2/ai/chat/conversations/{conversation.id}/turns",
            {"offset": "999999999999999999999"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "INVALID_REQUEST")


@override_settings(
    ROOT_URLCONF="config.urls_chat",
    CORS_ALLOWED_ORIGINS=["https://chat-ui.example.test"],
)
class CorsAndOwnerCacheBoundaryTests(TestCase):
    def _user(self):
        User = get_user_model()
        return User.objects.create_user(
            email="cache-boundary@example.com",
            username="cache-boundary",
            password="safe-test-password",
        )

    def _conversation_and_turn(self, user) -> tuple[ChatConversation, ChatTurn]:
        conversation = ChatConversation.objects.create(
            tenant_key=f"user:{user.pk}",
            principal_id=f"user:{user.pk}",
            title="private",
            locale="vi",
        )
        turn = ChatTurn.objects.create(
            tenant_key=f"user:{user.pk}",
            principal_id=f"user:{user.pk}",
            conversation=conversation,
            idempotency_key="private-turn",
            input_text="private",
            request_payload={"locale": "vi"},
        )
        return conversation, turn

    def test_cors_preflight_allows_chat_client_headers(self):
        response = self.client.options(
            "/api/v2/ai/chat/turns",
            HTTP_ORIGIN="https://chat-ui.example.test",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS="idempotency-key,x-chat-locale,last-event-id",
        )

        self.assertEqual(response.status_code, 200)
        allowed = {item.strip().lower() for item in response["access-control-allow-headers"].split(",")}
        self.assertTrue({"idempotency-key", "x-chat-locale", "last-event-id"}.issubset(allowed))

    def test_owner_and_guest_bound_responses_are_private_no_store(self):
        user = self._user()
        conversation, turn = self._conversation_and_turn(user)
        self.client.force_login(user)

        responses = [
            self.client.get("/api/v2/ai/chat/conversations"),
            self.client.get(f"/api/v2/ai/chat/conversations/{conversation.id}/turns"),
            self.client.get(f"/api/v2/ai/chat/turns/{turn.id}"),
            self.client.get(f"/api/v2/ai/chat/turns/{turn.id}/events"),
        ]

        for response in responses:
            self.assertEqual(response.status_code, 200)
            cache_control = response["Cache-Control"].lower()
            self.assertIn("private", cache_control)
            self.assertIn("no-store", cache_control)
            self.assertIn("Cookie", response.get("Vary", ""))


@unittest.skipUnless(connection.vendor == "postgresql", "requires PostgreSQL transaction semantics")
class PostgresIdempotencyConcurrencyRegressionTests(TransactionTestCase):
    """Release/staging gate: concurrent implicit admission cannot orphan a conversation."""

    reset_sequences = True

    def test_concurrent_same_idempotency_key_resolves_one_turn_and_one_conversation(self):
        auth = AuthorizationContext("public", "guest:postgres-race")
        request = TurnRequest(text="P/E là gì?", idempotency_key="postgres-concurrent-race")
        barrier = threading.Barrier(2)
        outcomes: list[tuple[str, bool]] = []
        errors: list[BaseException] = []

        def admit() -> None:
            close_old_connections()
            try:
                turn, created = ChatTurnRepository().get_or_create(auth, request)
                outcomes.append((str(turn.id), created))
            except BaseException as exc:  # surface failures from the worker thread
                errors.append(exc)
            finally:
                close_old_connections()

        original_create = ChatTurn.objects.create

        def synchronize_at_insert(*args, **kwargs):
            # Both threads have already missed the preflight idempotency
            # lookup and created their implicit conversation. Force their
            # actual unique-key inserts to race, not merely their start time.
            barrier.wait(timeout=5)
            return original_create(*args, **kwargs)

        with patch(
            "ai_chat.infrastructure.repository.ChatTurn.objects.create",
            side_effect=synchronize_at_insert,
        ):
            workers = [threading.Thread(target=admit), threading.Thread(target=admit)]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(timeout=10)

        self.assertFalse(errors, errors)
        self.assertEqual(len(outcomes), 2)
        self.assertEqual(len({turn_id for turn_id, _ in outcomes}), 1)
        self.assertEqual(sorted(created for _, created in outcomes), [False, True])
        self.assertEqual(ChatTurn.objects.filter(idempotency_key=request.idempotency_key).count(), 1)
        self.assertEqual(ChatConversation.objects.filter(principal_id=auth.principal_id).count(), 1)


@override_settings(ROOT_URLCONF="config.urls_chat")
class ConversationAndHistoryPaginationTests(TestCase):
    def _user(self, email: str):
        User = get_user_model()
        return User.objects.create_user(
            email=email,
            username=email.split("@", 1)[0],
            password="safe-test-password",
        )

    @staticmethod
    def _auth(user) -> AuthorizationContext:
        return AuthorizationContext(f"user:{user.pk}", f"user:{user.pk}")

    def _conversation(self, user, title: str, *, minutes_ago: int = 0) -> ChatConversation:
        conversation = ChatConversation.objects.create(
            tenant_key=f"user:{user.pk}",
            principal_id=f"user:{user.pk}",
            title=title,
            locale="vi",
        )
        if minutes_ago:
            ChatConversation.objects.filter(id=conversation.id).update(
                updated_at=timezone.now() - timedelta(minutes=minutes_ago)
            )
            conversation.refresh_from_db()
        return conversation

    def _turn(self, user, conversation: ChatConversation, key: str, *, minutes_ago: int = 0) -> ChatTurn:
        turn = ChatTurn.objects.create(
            tenant_key=f"user:{user.pk}",
            principal_id=f"user:{user.pk}",
            conversation=conversation,
            idempotency_key=key,
            input_text=key,
            request_payload={"locale": "vi"},
        )
        if minutes_ago:
            ChatTurn.objects.filter(id=turn.id).update(
                created_at=timezone.now() - timedelta(minutes=minutes_ago)
            )
            turn.refresh_from_db()
        return turn

    def test_repository_conversation_list_uses_single_annotated_query_without_n_plus_one(self):
        from ai_chat.views import _conversation_payload

        user = self._user("conversation-query@example.com")
        auth = self._auth(user)
        for index in range(4):
            conversation = self._conversation(user, f"conversation-{index}", minutes_ago=index)
            for turn_index in range(index + 1):
                self._turn(user, conversation, f"query-{index}-{turn_index}")

        with CaptureQueriesContext(connection) as queries:
            rows = list(ChatTurnRepository().list_conversations(auth, limit=3, offset=0))
            payload = [_conversation_payload(row) for row in rows]

        self.assertEqual(len(queries), 1)
        self.assertEqual([item["turn_count"] for item in payload], [1, 2, 3, 4])

    def test_history_serializer_prefetches_evidence_with_constant_query_count(self):
        from ai_chat.views import _conversation_turns, _turn_payload

        user = self._user("history-query@example.com")
        auth = self._auth(user)
        conversation = self._conversation(user, "history-query")
        for index in range(4):
            turn = self._turn(user, conversation, f"history-query-{index}")
            for evidence_index in range(2):
                ChatEvidence.objects.create(
                    turn=turn,
                    evidence_id=f"history-{index}-evidence-{evidence_index}",
                    source_type="test",
                    source_ref="test://history",
                )

        with CaptureQueriesContext(connection) as queries:
            rows, has_more = _conversation_turns(str(conversation.id), auth, limit=10, offset=0)
            payload = [_turn_payload(row) for row in rows]

        self.assertFalse(has_more)
        self.assertEqual(len(payload), 4)
        self.assertTrue(all(len(item["evidence"]) == 2 for item in payload))
        self.assertEqual(len(queries), 2, "one turn query plus one evidence prefetch query")

    def test_conversation_list_pagination_limit_offset_and_has_more_contract(self):
        user = self._user("conversation-page@example.com")
        self.client.force_login(user)
        for index in range(5):
            self._conversation(user, f"conversation-{index}", minutes_ago=index)

        expected_ids = list(
            ChatConversation.objects.filter(principal_id=f"user:{user.pk}")
            .order_by("-updated_at", "-id")
            .values_list("id", flat=True)
        )
        page = self.client.get("/api/v2/ai/chat/conversations", {"limit": 2, "offset": 1})
        tail = self.client.get("/api/v2/ai/chat/conversations", {"limit": 2, "offset": 3})
        cap = self.client.get("/api/v2/ai/chat/conversations", {"limit": 101})

        self.assertEqual(page.status_code, 200)
        self.assertEqual(
            [item["conversation_id"] for item in page.json()["conversations"]],
            [str(item) for item in expected_ids[1:3]],
        )
        self.assertEqual(
            page.json()["pagination"],
            {"limit": 2, "offset": 1, "next_offset": 3, "has_more": True},
        )
        self.assertEqual(tail.status_code, 200)
        self.assertEqual(len(tail.json()["conversations"]), 2)
        self.assertEqual(tail.json()["pagination"]["has_more"], False)
        self.assertIsNone(tail.json()["pagination"]["next_offset"])
        self.assertEqual(cap.status_code, 400)

    def test_turn_history_is_paginated_capped_and_owner_scoped(self):
        owner = self._user("turn-owner@example.com")
        outsider = self._user("turn-outsider@example.com")
        conversation = self._conversation(owner, "owner-history")
        for index in range(5):
            self._turn(owner, conversation, f"history-{index}", minutes_ago=5 - index)
        expected_newest_first = list(
            ChatTurn.objects.filter(conversation=conversation)
            .order_by("-created_at", "-id")
            .values_list("id", flat=True)
        )

        self.client.force_login(owner)
        page = self.client.get(
            f"/api/v2/ai/chat/conversations/{conversation.id}/turns",
            {"limit": 2, "offset": 1},
        )
        cap = self.client.get(
            f"/api/v2/ai/chat/conversations/{conversation.id}/turns",
            {"limit": 201},
        )
        self.client.force_login(outsider)
        forbidden = self.client.get(f"/api/v2/ai/chat/conversations/{conversation.id}/turns")

        self.assertEqual(page.status_code, 200)
        self.assertEqual(
            [item["turn_id"] for item in page.json()["turns"]],
            [str(item) for item in reversed(expected_newest_first[1:3])],
        )
        self.assertEqual(
            page.json()["pagination"],
            {"limit": 2, "offset": 1, "next_offset": 3, "has_more": True},
        )
        self.assertEqual(cap.status_code, 400)
        self.assertEqual(forbidden.status_code, 404)

    def test_configured_page_max_below_legacy_defaults_bounds_implicit_limits(self):
        user = self._user("small-page-max@example.com")
        conversation = self._conversation(user, "small-page-max")
        for index in range(26):
            self._conversation(user, f"small-conversation-{index}", minutes_ago=index + 1)
        for index in range(76):
            self._turn(user, conversation, f"small-history-{index}", minutes_ago=76 - index)

        self.client.force_login(user)
        with override_settings(AI_CHAT_CONVERSATION_PAGE_MAX=25, AI_CHAT_HISTORY_PAGE_MAX=75):
            conversations = self.client.get("/api/v2/ai/chat/conversations")
            history = self.client.get(f"/api/v2/ai/chat/conversations/{conversation.id}/turns")

        self.assertEqual(conversations.status_code, 200)
        self.assertEqual(conversations.json()["pagination"]["limit"], 25)
        self.assertEqual(len(conversations.json()["conversations"]), 25)
        self.assertTrue(conversations.json()["pagination"]["has_more"])
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.json()["pagination"]["limit"], 75)
        self.assertEqual(len(history.json()["turns"]), 75)
        self.assertTrue(history.json()["pagination"]["has_more"])

    def test_pagination_runtime_validation_rejects_non_positive_configured_limits(self):
        from django.test import RequestFactory

        from ai_chat.views import _page_params

        request = RequestFactory().get("/api/v2/ai/chat/conversations")
        with self.assertRaises(ValueError):
            _page_params(request, default_limit=50, max_limit=0)
        with override_settings(AI_CHAT_PAGE_OFFSET_MAX=0):
            with self.assertRaises(ValueError):
                _page_params(request, default_limit=50, max_limit=100)


class PurgeChatHistoryRegressionTests(TestCase):
    def _conversation(self, title: str, *, old: bool = False) -> ChatConversation:
        conversation = ChatConversation.objects.create(
            tenant_key="public",
            principal_id="guest:purge",
            title=title,
            locale="vi",
        )
        if old:
            ChatConversation.objects.filter(id=conversation.id).update(
                updated_at=timezone.now() - timedelta(days=31)
            )
            conversation.refresh_from_db()
        return conversation

    def _turn(self, conversation: ChatConversation, key: str, *, status: str, completed_at=None) -> ChatTurn:
        return ChatTurn.objects.create(
            tenant_key="public",
            principal_id="guest:purge",
            conversation=conversation,
            idempotency_key=key,
            input_text=key,
            request_payload={"locale": "vi"},
            status=status,
            completed_at=completed_at,
        )

    def test_purge_is_dry_run_by_default_and_execute_only_removes_old_terminal_turns(self):
        old_time = timezone.now() - timedelta(days=31)
        old_terminal = self._turn(
            self._conversation("old-terminal", old=True),
            "old-terminal",
            status=ChatTurn.Status.COMPLETED,
            completed_at=old_time,
        )
        recent_terminal = self._turn(
            self._conversation("recent-terminal"),
            "recent-terminal",
            status=ChatTurn.Status.COMPLETED,
            completed_at=timezone.now() - timedelta(days=1),
        )
        active = self._turn(
            self._conversation("active", old=True),
            "active-queued",
            status=ChatTurn.Status.QUEUED,
        )

        dry_output = StringIO()
        call_command("purge_chat_history", "--tenant-key", "public", "--older-than-days", "30", stdout=dry_output)
        self.assertIn("mode=dry-run", dry_output.getvalue())
        self.assertTrue(ChatTurn.objects.filter(id=old_terminal.id).exists())

        execute_output = StringIO()
        with override_settings(
            AI_CHAT_HISTORY_RETENTION_DAYS=30,
            AI_CHAT_USAGE_RETENTION_DAYS=30,
            AI_CHAT_RETENTION_APPROVAL_REFERENCE="CAB-test",
        ), patch(
            "ai_chat.management.commands.purge_chat_history._governance_policy",
            return_value={
                "approval_status": "approved",
                "retention": {
                    "status": "approved",
                    "chat_history_days": 30,
                    "usage_ledger_days": 30,
                },
            },
        ):
            call_command(
                "purge_chat_history",
                "--tenant-key",
                "public",
                "--older-than-days",
                "30",
                "--execute",
                stdout=execute_output,
            )
        self.assertIn("deleted_turns=1", execute_output.getvalue())
        self.assertFalse(ChatTurn.objects.filter(id=old_terminal.id).exists())
        self.assertTrue(ChatTurn.objects.filter(id=recent_terminal.id).exists())
        self.assertTrue(ChatTurn.objects.filter(id=active.id).exists())


class RetentionGovernanceRegressionTests(TestCase):
    def _old_terminal_with_cascades(self) -> ChatTurn:
        old_time = timezone.now() - timedelta(days=31)
        conversation = ChatConversation.objects.create(
            tenant_key="public",
            principal_id="guest:governance",
            title="governance",
            locale="vi",
        )
        ChatConversation.objects.filter(id=conversation.id).update(updated_at=old_time)
        turn = ChatTurn.objects.create(
            tenant_key="public",
            principal_id="guest:governance",
            conversation=conversation,
            idempotency_key="governed-old-terminal",
            input_text="old terminal",
            request_payload={"locale": "vi"},
            status=ChatTurn.Status.COMPLETED,
            completed_at=old_time,
        )
        ChatEvent.objects.create(turn=turn, sequence=1, event_type="done", payload={"state": "full"})
        ChatEvidence.objects.create(
            turn=turn,
            evidence_id="governance-evidence",
            source_type="test",
            source_ref="test://governance",
        )
        ChatUsageLedger.objects.create(
            turn=turn,
            entry_type=ChatUsageLedger.EntryType.SETTLE,
            capability="test",
            pricing_snapshot={},
        )
        return turn

    def test_retention_without_approved_governance_is_dry_run_only_and_fails_closed_on_execute(self):
        self._old_terminal_with_cascades()
        with override_settings(
            AI_CHAT_HISTORY_RETENTION_DAYS=None,
            AI_CHAT_USAGE_RETENTION_DAYS=None,
            AI_CHAT_RETENTION_APPROVAL_REFERENCE="",
        ):
            dry_output = StringIO()
            call_command("purge_chat_history", "--tenant-key", "public", "--older-than-days", "30", stdout=dry_output)
            self.assertIn("approval_status=pending", dry_output.getvalue())
            self.assertIn("retention_status=approval_required", dry_output.getvalue())
            self.assertIn("candidate_turns=1", dry_output.getvalue())
            with self.assertRaises(CommandError):
                call_command("purge_chat_history", "--tenant-key", "public", "--older-than-days", "30", "--execute", stdout=StringIO())

    def test_execute_requires_compatible_approved_history_and_usage_policy_and_reports_cascades(self):
        turn = self._old_terminal_with_cascades()
        with override_settings(
            AI_CHAT_HISTORY_RETENTION_DAYS=30,
            AI_CHAT_USAGE_RETENTION_DAYS=31,
            AI_CHAT_RETENTION_APPROVAL_REFERENCE="CAB-2026-08-20",
        ):
            with self.assertRaises(CommandError):
                call_command("purge_chat_history", "--tenant-key", "public", "--older-than-days", "30", "--execute", stdout=StringIO())

        with override_settings(
            AI_CHAT_HISTORY_RETENTION_DAYS=30,
            AI_CHAT_USAGE_RETENTION_DAYS=30,
            AI_CHAT_RETENTION_APPROVAL_REFERENCE="CAB-2026-08-20",
        ), patch(
            "ai_chat.management.commands.purge_chat_history._governance_policy",
            return_value={
                "approval_status": "approved",
                "retention": {
                    "status": "approved",
                    "chat_history_days": 30,
                    "usage_ledger_days": 30,
                },
            },
        ):
            dry_output = StringIO()
            call_command("purge_chat_history", "--tenant-key", "public", "--older-than-days", "30", stdout=dry_output)
            self.assertIn("candidate_turns=1", dry_output.getvalue())
            self.assertIn("cascade_events=1", dry_output.getvalue())
            self.assertIn("cascade_evidence=1", dry_output.getvalue())
            self.assertIn("cascade_usage_ledger=1", dry_output.getvalue())
            self.assertIn("post_delete_empty_conversations=1", dry_output.getvalue())

            execute_output = StringIO()
            call_command("purge_chat_history", "--tenant-key", "public", "--older-than-days", "30", "--execute", stdout=execute_output)
            self.assertIn("deleted_turns=1", execute_output.getvalue())
            self.assertIn("deleted_events=1", execute_output.getvalue())
            self.assertIn("deleted_evidence=1", execute_output.getvalue())
            self.assertIn("deleted_usage_ledger=1", execute_output.getvalue())
            self.assertIn("deleted_conversations=1", execute_output.getvalue())
            self.assertFalse(ChatTurn.objects.filter(id=turn.id).exists())
            self.assertEqual(ChatEvent.objects.count(), 0)
            self.assertEqual(ChatEvidence.objects.count(), 0)
            self.assertEqual(ChatUsageLedger.objects.count(), 0)

            repeat_output = StringIO()
            call_command("purge_chat_history", "--tenant-key", "public", "--older-than-days", "30", "--execute", stdout=repeat_output)
            self.assertIn("deleted_turns=0", repeat_output.getvalue())
            self.assertIn("deleted_conversations=0", repeat_output.getvalue())


class RetentionScopeAndDependencyRegressionTests(TestCase):
    @staticmethod
    def _approved_policy() -> dict:
        return {
            "approval_status": "approved",
            "retention": {
                "status": "approved",
                "chat_history_days": 30,
                "usage_ledger_days": 30,
            },
        }

    def _old_terminal(self, tenant_key: str, suffix: str) -> tuple[ChatConversation, ChatTurn]:
        old_time = timezone.now() - timedelta(days=31)
        conversation = ChatConversation.objects.create(
            tenant_key=tenant_key,
            principal_id=f"guest:{tenant_key}",
            title=f"old-{suffix}",
            locale="vi",
        )
        turn = ChatTurn.objects.create(
            tenant_key=tenant_key,
            principal_id=f"guest:{tenant_key}",
            conversation=conversation,
            idempotency_key=f"retention-scope-{suffix}",
            input_text="old terminal",
            request_payload={"locale": "vi"},
            status=ChatTurn.Status.COMPLETED,
            completed_at=old_time,
        )
        ChatConversation.objects.filter(id=conversation.id).update(updated_at=old_time)
        return conversation, turn

    def test_scope_is_explicit_and_tenant_dry_run_predicts_exact_empty_conversations(self):
        conversation_a, turn_a = self._old_terminal("tenant-a", "a")
        conversation_b, turn_b = self._old_terminal("tenant-b", "b")
        with override_settings(
            AI_CHAT_HISTORY_RETENTION_DAYS=30,
            AI_CHAT_USAGE_RETENTION_DAYS=30,
            AI_CHAT_RETENTION_APPROVAL_REFERENCE="CAB-scope",
        ), patch(
            "ai_chat.management.commands.purge_chat_history._governance_policy",
            return_value=self._approved_policy(),
        ):
            with self.assertRaises(CommandError):
                call_command("purge_chat_history", "--older-than-days", "30", stdout=StringIO())
            with self.assertRaises(CommandError):
                call_command("purge_chat_history", "--all-tenants", "--older-than-days", "30", stdout=StringIO())

            output = StringIO()
            call_command(
                "purge_chat_history", "--tenant-key", "tenant-a", "--older-than-days", "30", stdout=output,
            )
            report = output.getvalue()
            self.assertIn("scope=tenant-a", report)
            self.assertIn("candidate_turns=1", report)
            self.assertIn("candidate_conversations=1", report)
            self.assertIn("post_delete_empty_conversations=1", report)
            self.assertTrue(ChatTurn.objects.filter(id=turn_a.id).exists())
            self.assertTrue(ChatTurn.objects.filter(id=turn_b.id).exists())

            execute = StringIO()
            call_command(
                "purge_chat_history", "--tenant-key", "tenant-a", "--older-than-days", "30", "--execute", stdout=execute,
            )
        self.assertIn("deleted_turns=1", execute.getvalue())
        self.assertIn("deleted_conversations=1", execute.getvalue())
        self.assertFalse(ChatConversation.objects.filter(id=conversation_a.id).exists())
        self.assertFalse(ChatTurn.objects.filter(id=turn_a.id).exists())
        self.assertTrue(ChatConversation.objects.filter(id=conversation_b.id).exists())
        self.assertTrue(ChatTurn.objects.filter(id=turn_b.id).exists())

    def test_all_tenants_requires_confirmation_and_predicts_all_tenant_counts(self):
        self._old_terminal("tenant-a", "all-a")
        self._old_terminal("tenant-b", "all-b")
        with override_settings(
            AI_CHAT_HISTORY_RETENTION_DAYS=30,
            AI_CHAT_USAGE_RETENTION_DAYS=30,
            AI_CHAT_RETENTION_APPROVAL_REFERENCE="CAB-scope",
        ), patch(
            "ai_chat.management.commands.purge_chat_history._governance_policy",
            return_value=self._approved_policy(),
        ):
            output = StringIO()
            call_command(
                "purge_chat_history", "--all-tenants", "--confirm-all-tenants", "--older-than-days", "30", stdout=output,
            )
        report = output.getvalue()
        self.assertIn("scope=all", report)
        self.assertIn("candidate_turns=2", report)
        self.assertIn("candidate_conversations=2", report)

    def test_purge_batches_ids_and_declares_minimal_yaml_dependency(self):
        command_source = (Path(settings.BASE_DIR) / "ai_chat" / "management" / "commands" / "purge_chat_history.py").read_text(encoding="utf-8")
        self.assertIn("values_list(\"id\", flat=True)[:batch_size]", command_source)
        self.assertNotIn("list(candidate_qs.values_list(\"id\", flat=True))", command_source)
        self.assertIn("yaml.safe_load", command_source)
        requirements = (Path(settings.BASE_DIR) / "requirements" / "chat.in").read_text(encoding="utf-8")
        self.assertRegex(requirements, r"(?im)^pyyaml(?:[<=>!~].*)?$")


class StructuredLogPrivacyRegressionTests(TestCase):
    def _turn(self) -> ChatTurn:
        conversation = ChatConversation.objects.create(
            tenant_key="public",
            principal_id="guest:log",
            title="log",
            locale="vi",
        )
        return ChatTurn.objects.create(
            tenant_key="public",
            principal_id="guest:log",
            conversation=conversation,
            idempotency_key="log-private",
            input_text="input-secret-should-never-appear",
            answer_text="answer-secret-should-never-appear",
            request_payload={"access_token": "token-secret-should-never-appear"},
            answer_payload={"provider_token": "token-secret-should-never-appear"},
        )

    def test_view_and_worker_structured_logs_exclude_content_and_reserved_record_keys(self):
        from ai_chat.tasks import _log_task_event
        from ai_chat.views import _log_turn_event

        turn = self._turn()
        auth = AuthorizationContext("public", "guest:log")
        reserved = set(logging.makeLogRecord({}).__dict__)

        with patch("ai_chat.views.LOGGER") as view_logger, patch("ai_chat.tasks.LOGGER") as task_logger:
            _log_turn_event("admitted", turn, auth)
            _log_task_event("worker_started", turn)

        for logger in (view_logger, task_logger):
            args, kwargs = logger.info.call_args
            rendered = " ".join(map(str, args)) + " " + str(kwargs)
            payload = json.loads(args[1])
            self.assertNotIn("input-secret-should-never-appear", rendered)
            self.assertNotIn("answer-secret-should-never-appear", rendered)
            self.assertNotIn("token-secret-should-never-appear", rendered)
            self.assertEqual(kwargs, {})
            self.assertFalse(set(payload).intersection(reserved))
            self.assertEqual(payload["turn_id"], str(turn.id))
            self.assertNotEqual(payload["scope"], turn.principal_id)

    @override_settings(AI_CHAT_LOG_HMAC_KEY="test-audit-hmac-key")
    def test_log_scope_is_hmac_json_and_ignores_arbitrary_sensitive_fields(self):
        from ai_chat.tasks import _log_task_event
        from ai_chat.views import _log_turn_event

        turn = self._turn()
        auth = AuthorizationContext("public", "guest:log")
        expected_scope = hmac.new(
            b"test-audit-hmac-key",
            b"public:guest:log",
            "sha256",
        ).hexdigest()[:16]
        sentinel = "sentinel-secret-must-not-log"

        with patch("ai_chat.views.LOGGER") as view_logger, patch("ai_chat.tasks.LOGGER") as task_logger:
            _log_turn_event(
                "admitted",
                turn,
                auth,
                input_text=sentinel,
                answer_text=sentinel,
                token=sentinel,
                arbitrary=sentinel,
                turn_created=True,
            )
            _log_task_event(
                "worker_started",
                turn,
                input_text=sentinel,
                answer_text=sentinel,
                token=sentinel,
                arbitrary=sentinel,
                redelivered=True,
            )

        for logger in (view_logger, task_logger):
            args, kwargs = logger.info.call_args
            payload = json.loads(args[1])
            self.assertEqual(kwargs, {})
            self.assertEqual(payload["scope"], expected_scope)
            self.assertNotIn(sentinel, json.dumps(payload))
            self.assertFalse({"input_text", "answer_text", "token", "arbitrary"}.intersection(payload))
            self.assertTrue(set(payload).issubset({
                "chat_event", "turn_id", "scope", "capability", "status",
                "turn_created", "redelivered", "error_code", "exception",
            }))


@override_settings(
    ROOT_URLCONF="config.urls_chat",
    AI_CHAT_V2_ENABLED=True,
    AI_CHAT_V2_ASYNC_EXECUTION=True,
    AI_CHAT_WORKER_ENABLED=True,
)
class AsyncLifecycleLogRegressionTests(TestCase):
    secret = "lifecycle-secret-must-not-log"

    def _queued_turn(self, key: str) -> ChatTurn:
        auth = AuthorizationContext("public", f"guest:{key}")
        turn, created = ChatTurnRepository().get_or_create(
            auth,
            TurnRequest(text=self.secret, idempotency_key=key),
        )
        self.assertTrue(created)
        ChatTurn.objects.filter(id=turn.id).update(
            answer_text=self.secret,
            request_payload={"access_token": self.secret},
            answer_payload={"token": self.secret},
        )
        return ChatTurnRepository().mark_queued(turn)

    def _task_context(self, *, retries: int = 0, retry_side_effect=None):
        return SimpleNamespace(
            request=SimpleNamespace(delivery_info={"redelivered": False}, retries=retries),
            max_retries=12,
            retry=Mock(side_effect=retry_side_effect),
        )

    def _assert_redacted(self, logger, expected_event: str, **expected_fields):
        payloads = [json.loads(call.args[1]) for call in logger.info.call_args_list]
        payload = next(item for item in payloads if item["chat_event"] == expected_event)
        self.assertNotIn(self.secret, json.dumps(payload))
        self.assertFalse({"input_text", "answer_text", "token", "access_token"}.intersection(payload))
        self.assertEqual(payload["chat_event"], expected_event)
        for field, value in expected_fields.items():
            self.assertEqual(payload[field], value)

    @patch("ai_chat.tasks.enqueue_chat_turn")
    def test_queue_publish_lifecycle_event_is_structured_and_redacted(self, enqueue):
        self.client.get("/api/v2/ai/chat/capabilities")
        with patch("ai_chat.views.LOGGER") as logger:
            response = self.client.post(
                "/api/v2/ai/chat/turns",
                {"text": self.secret, "idempotency_key": "queue-published-log"},
                content_type="application/json",
            )

        self.assertEqual(response.status_code, 202)
        enqueue.assert_called_once_with(response.json()["turn_id"])
        self._assert_redacted(logger, "queue_published")

    @patch("ai_chat.tasks.DjangoCacheAdmission")
    def test_worker_deferred_lifecycle_event_is_structured_and_redacted(self, admission_cls):
        from ai_chat.tasks import execute_chat_turn_task

        turn = self._queued_turn("worker-deferred-log")
        admission_cls.return_value.acquire.return_value = None
        context = self._task_context(retry_side_effect=Retry())
        with patch("ai_chat.tasks.LOGGER") as logger:
            with self.assertRaises(Retry):
                execute_chat_turn_task.run.__func__(context, str(turn.id))

        self._assert_redacted(logger, "worker_deferred")

    def test_worker_cancelled_lifecycle_event_is_structured_and_redacted(self):
        from ai_chat.tasks import execute_chat_turn_task

        turn = self._queued_turn("worker-cancelled-log")
        ChatTurn.objects.filter(id=turn.id).update(status=ChatTurn.Status.CANCEL_REQUESTED)
        with patch("ai_chat.tasks.LOGGER") as logger:
            result = execute_chat_turn_task.run.__func__(self._task_context(), str(turn.id))

        self.assertEqual(result["status"], ChatTurn.Status.CANCELLED)
        self._assert_redacted(logger, "worker_cancelled")

    @override_settings(AI_CHAT_WORKER_ENABLED=False)
    def test_runtime_disabled_failure_event_is_structured_and_redacted(self):
        from ai_chat.tasks import execute_chat_turn_task

        turn = self._queued_turn("worker-runtime-disabled-log")
        with patch("ai_chat.tasks.LOGGER") as logger:
            result = execute_chat_turn_task.run.__func__(self._task_context(), str(turn.id))

        self.assertEqual(result["status"], ChatTurn.Status.FAILED)
        self._assert_redacted(logger, "worker_failed", error_code="CHAT_RUNTIME_DISABLED")


class ChatProcessDeploymentContractTests(SimpleTestCase):
    @staticmethod
    def _root() -> Path:
        return Path(__file__).resolve().parents[2]

    def test_chat_settings_keeps_cors_middleware(self):
        source = (self._root() / "backend" / "config" / "settings_chat.py").read_text(encoding="utf-8")

        self.assertIn('"corsheaders.middleware.CorsMiddleware"', source)
        self.assertIn("_CHAT_MIDDLEWARE_ALLOWLIST", source)

    def test_nginx_exposes_public_health_but_does_not_proxy_readiness_publicly(self):
        config_path = (
            self._root()
            / "deploy"
            / "direct"
            / "nginx.tradingweb.conf"
        )
        if not config_path.exists():
            self.skipTest("production deployment configuration is archived")
        source = config_path.read_text(encoding="utf-8")

        self.assertIn("upstream tradingweb_chat_upstream", source)
        self.assertIn("location = /health/ {", source)
        self.assertIn("proxy_pass http://tradingweb_chat_upstream/health/;", source)
        self.assertIn("location = /ready/ {", source)
        self.assertIn("allow 127.0.0.1;", source)
        self.assertIn("deny all;", source)
