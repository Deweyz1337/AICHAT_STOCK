"""Focused, read-only tests for audited role-date reconciliation planning."""

from __future__ import annotations

import hashlib
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from ai_knowledge.application.graph_staging import DETERMINISTIC_EXTRACTOR_VERSION, extract_relation_rows
from ai_knowledge.application.role_date_reconciliation import (
    POLICY_VERSION,
    RoleDateReconciliationError,
    build_plan,
    candidate_matches_plan,
    candidate_plan_item,
    exact_source_rows,
    safe_new_bounds,
    unicode_person_identity,
    validate_frozen_plan,
)


CONTENT = (
    "## Ban Tổng Giám đốc\n"
    "| Họ và tên | Chức vụ | Thời điểm |\n"
    "|---|---|---|\n"
    "| Ông Nguyễn Văn Mẫu | Tổng Giám đốc | Bổ nhiệm ngày 03/03/2025 |\n"
)


class RoleDateReconciliationTests(unittest.TestCase):
    def mapping(self, **updates):
        result = {
            "candidate_id": "b7d5c1b4-7b2d-4ac7-a2d9-111111111111",
            "tenant_key": "public",
            "corpus_id": "corpus-1",
            "subject_id": "issuer-1",
            "object_id": "person-1",
            "object_canonical_name": "Ông Nguyễn Văn Mẫu",
            "entity_type": "person",
            "predicate": "HAS_EXECUTIVE",
            "reporting_period_end": date(2025, 12, 31),
            "valid_from": None,
            "valid_to": None,
            "review_status": "pending",
            "graph_eligible": False,
            "extraction_method": "deterministic_table",
            "extraction_version": "older-extractor",
            "source_version_id": "version-1",
            "source_version_source_sha256": "a" * 64,
            "source_version_content_sha256": "b" * 64,
            "source_lifecycle": "published",
            "source_is_active": True,
            "source_answer_acceptance": "accepted",
            "source_chunk_id": "chunk-1",
            "source_chunk_content_sha256": hashlib.sha256(CONTENT.encode()).hexdigest(),
            "raw_line": "| Ông Nguyễn Văn Mẫu | Tổng Giám đốc | Bổ nhiệm ngày 03/03/2025 |",
        }
        result.update(updates)
        return result

    def test_current_parser_finds_one_unicode_exact_row_and_explicit_bound(self):
        rows = exact_source_rows(self.mapping(), CONTENT)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].valid_from, date(2025, 3, 3))
        self.assertEqual(rows[0].predicate, "HAS_EXECUTIVE")

    def test_plan_is_pending_only_and_freezes_required_proof(self):
        item = candidate_plan_item(self.mapping(), source_content=CONTENT)
        self.assertIsNotNone(item)
        self.assertEqual(item["candidate_id"], "b7d5c1b4-7b2d-4ac7-a2d9-111111111111")
        self.assertEqual(item["source_version_id"], "version-1")
        self.assertEqual(item["source_chunk_id"], "chunk-1")
        self.assertEqual(item["source_chunk_content_sha256"], hashlib.sha256(CONTENT.encode()).hexdigest())
        self.assertEqual(item["old_bounds"], {"valid_from": None, "valid_to": None})
        self.assertEqual(item["new_bounds"], {"valid_from": "2025-03-03", "valid_to": None})
        self.assertEqual(item["parser_version"], DETERMINISTIC_EXTRACTOR_VERSION)

        self.assertIsNone(candidate_plan_item(self.mapping(review_status="accepted"), source_content=CONTENT))
        self.assertIsNone(candidate_plan_item(self.mapping(review_status="rejected"), source_content=CONTENT))

    def test_identity_preserves_unicode_distinctions(self):
        self.assertNotEqual(unicode_person_identity("Ông Tuân"), unicode_person_identity("Ông Tuấn"))
        self.assertEqual(unicode_person_identity("Bà  Nguyễn Văn Mẫu"), unicode_person_identity("Nguyễn Văn Mẫu"))
        self.assertIsNone(candidate_plan_item(
            self.mapping(object_canonical_name="Ông Nguyễn Văn Mẩu"), source_content=CONTENT,
        ))

    def test_missing_or_contradictory_parser_dates_are_not_inferred_or_overwritten(self):
        no_date = "## Ban Tổng Giám đốc\n| Ông Nguyễn Văn Mẫu | Tổng Giám đốc |\n"
        self.assertEqual(exact_source_rows(self.mapping(raw_line="| Ông Nguyễn Văn Mẫu | Tổng Giám đốc |"), no_date)[0].valid_from, None)
        self.assertIsNone(candidate_plan_item(
            self.mapping(raw_line="| Ông Nguyễn Văn Mẫu | Tổng Giám đốc |"), source_content=no_date,
        ))
        row = exact_source_rows(self.mapping(), CONTENT)[0]
        self.assertIsNone(safe_new_bounds(self.mapping(valid_from=date(2025, 4, 1)), row))

    def test_changed_source_row_or_content_fails_frozen_preflight(self):
        item = candidate_plan_item(self.mapping(), source_content=CONTENT)
        self.assertIsNotNone(item)
        self.assertTrue(candidate_matches_plan(
            self.mapping(), item, source_content=CONTENT,
        ))
        self.assertFalse(candidate_matches_plan(
            self.mapping(review_status="accepted"), item, source_content=CONTENT,
        ))
        self.assertFalse(candidate_matches_plan(
            self.mapping(source_chunk_content_sha256="c" * 64), item, source_content=CONTENT,
        ))
        self.assertFalse(candidate_matches_plan(
            self.mapping(), item, source_content=CONTENT.replace("03/03/2025", "04/03/2025"),
        ))

    def test_frozen_plan_guards_all_candidate_scope_fields(self):
        item = candidate_plan_item(self.mapping(), source_content=CONTENT)
        self.assertIsNotNone(item)
        for field, changed in (
            ("tenant_key", "other-tenant"),
            ("corpus_id", "other-corpus"),
            ("subject_id", "other-subject"),
            ("reporting_period_end", date(2024, 12, 31)),
            ("extraction_method", "other-method"),
            ("extraction_version", "other-version"),
            ("object_canonical_name", "Ông Người Khác"),
            ("entity_type", "organization"),
            ("graph_eligible", True),
        ):
            with self.subTest(field=field):
                self.assertFalse(candidate_matches_plan(
                    self.mapping(**{field: changed}), item, source_content=CONTENT,
                ))

    def test_apply_locks_inside_transaction_before_current_state_preflight(self):
        from ai_knowledge.application.role_date_reconciliation import apply_frozen_plan

        mapping = self.mapping()
        item = candidate_plan_item(mapping, source_content=CONTENT)
        plan = build_plan(tenant_key="public", corpus_id="corpus-1", items=[item])
        calls = []
        candidate = SimpleNamespace(
            id=mapping["candidate_id"], tenant_key="public", corpus_id="corpus-1",
            subject_id=mapping["subject_id"], predicate=mapping["predicate"],
            object_id=mapping["object_id"], object=SimpleNamespace(
                canonical_name=mapping["object_canonical_name"], entity_type="person",
            ), source_version=SimpleNamespace(
                version_id=mapping["source_version_id"],
                source_sha256=mapping["source_version_source_sha256"],
                content_sha256=mapping["source_version_content_sha256"],
                lifecycle=mapping["source_lifecycle"], is_active=True,
                answer_acceptance=mapping["source_answer_acceptance"],
            ), source_chunk=SimpleNamespace(
                section_path="", content=CONTENT,
                content_sha256=mapping["source_chunk_content_sha256"],
            ), attributes={"raw_line": mapping["raw_line"]},
            source_chunk_id=mapping["source_chunk_id"],
            reporting_period_end=mapping["reporting_period_end"],
            review_status="pending", graph_eligible=False,
            extraction_method="deterministic_table", extraction_version="older-extractor",
            valid_from=None, valid_to=None,
        )
        candidate.save = Mock()
        manager = Mock()
        using = manager.using.return_value
        locked = using.select_for_update.side_effect = lambda: calls.append("lock") or using
        del locked
        using.select_related.return_value.get.side_effect = lambda **kwargs: calls.append("get") or candidate
        correction_manager = Mock()
        transaction_cm = MagicMock()
        transaction_cm.__enter__.side_effect = lambda: calls.append("enter")
        transaction_cm.__exit__.return_value = False
        with patch("ai_knowledge.models.KnowledgeRelationCandidate") as candidate_model, \
                patch("ai_knowledge.models.KnowledgeRelationCorrection") as correction_model, \
                patch("django.db.transaction.atomic", return_value=transaction_cm) as atomic:
            candidate_model.objects = manager
            correction_model.objects = correction_manager
            result = apply_frozen_plan(
                plan=plan, alias="knowledge", actor_id="reviewer", reason="audited",
            )
        self.assertEqual(result, 1)
        atomic.assert_called_once_with(using="knowledge")
        self.assertLess(calls.index("enter"), calls.index("lock"))
        self.assertLess(calls.index("lock"), calls.index("get"))
        using.select_for_update.assert_called_once_with()
        correction_manager.using.return_value.create.assert_called_once()

    def test_plan_validation_rejects_mutation_and_plan_id_is_deterministic(self):
        item = candidate_plan_item(self.mapping(), source_content=CONTENT)
        first = build_plan(tenant_key="public", corpus_id="corpus-1", items=[item])
        second = build_plan(tenant_key="public", corpus_id="corpus-1", items=[dict(item)])
        self.assertEqual(first["plan_id"], second["plan_id"])
        validate_frozen_plan(first)
        first["items"][0]["new_bounds"]["valid_from"] = "2025-03-04"
        with self.assertRaisesRegex(RoleDateReconciliationError, "plan_id mismatch"):
            validate_frozen_plan(first)

        legacy = dict(second, policy_version="r3-role-date-reconciliation-v1")
        with self.assertRaisesRegex(RoleDateReconciliationError, "policy version mismatch"):
            validate_frozen_plan(legacy)

    def test_apply_plan_requires_explicit_frozen_plan_and_is_not_called_by_tests(self):
        from ai_knowledge.management.commands.reconcile_graph_role_dates import Command

        with self.assertRaisesRegex(Exception, "--apply requires --plan"):
            Command().handle(apply=True, plan=None, actor_id="reviewer", reason="reviewed")


if __name__ == "__main__":
    unittest.main()
