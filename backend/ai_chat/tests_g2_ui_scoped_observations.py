"""Focused guards for the staged, source-observed QT role lookup path."""

from datetime import date
import base64
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase

from ai_chat.application.answer_composition import compose_answer, guard_presentation
from ai_chat.application.answer_delivery import _claim_visible
from ai_chat.application.answer_validation import _canonical_claim, _claim_periods
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.domain.contracts import (
    Answer,
    AnswerRequirements,
    AuthorizationContext,
    EvidenceReceipt,
    Obligation,
    OutputRequirement,
    TurnRequest,
)
from ai_chat.infrastructure.g2_test_snapshot_repository import (
    G2TestSnapshotRelationshipRepository,
    _qt01_role_specific_request,
    _qt01_count_request,
    _qt01_temporal_request,
)
from ai_chat.infrastructure.g2_ui_manifest_registry import approved_manifest_rule
from ai_chat.infrastructure.g2_ui_snapshot_native_worker import (
    _bind_qt01_native_claims,
    run as run_g2_native_worker,
)


class ScopedRoleObservationTests(SimpleTestCase):
    def _claim(self, *, predicate="HAS_EXECUTIVE", role="General Director"):
        return {
            "predicate": predicate,
            "concept_id": "executive_management" if predicate == "HAS_EXECUTIVE" else "chief_accountants",
            "role": role,
            "subject": f"Nguyen Van Thanh — {role}",
            "object_name": "Nguyen Van Thanh",
            "members": ["Nguyen Van Thanh"],
            "ticker": "VSH",
            "validity_status": "point_observation",
            "source_observed_as_of": "2025-12-31",
            "source_observed_as_of_precision": "day",
            "source_observation_evidence_ids": ["date-evidence"],
            "source_observation_assertion_id": "assertion-1",
            "claim_scope": "assertion-1",
            "evidence_ids": ["name-evidence", "date-evidence"],
            "complete": False,
        }

    @staticmethod
    def _receipt(evidence_id="date-evidence", scope="assertion-1"):
        return EvidenceReceipt(
            evidence_id=evidence_id,
            source_type="reviewed_source_evidence",
            source_ref="version-1",
            claim_scope=scope,
            metadata={
                "source_observation_assertion_id": scope,
                "source_evidence_id": "source-" + evidence_id,
                "document_version_id": "version-1",
                "source_locator": {"page": 14, "line": 4},
            },
        )

    def test_point_day_requires_unique_same_assertion_date_evidence(self):
        claim = self._claim()
        answer = Answer("full", "", "relationship_graph", (claim,), (self._receipt(),))
        self.assertEqual(_claim_periods(answer), (date(2025, 12, 31),))

        foreign_scope = Answer(
            "full", "", "relationship_graph", (claim,), (self._receipt(scope="assertion-2"),)
        )
        self.assertEqual(_claim_periods(foreign_scope), ())

        duplicate_receipt = Answer(
            "full", "", "relationship_graph", (claim,), (self._receipt(), self._receipt())
        )
        self.assertEqual(_claim_periods(duplicate_receipt), ())

        missing_observation_link = {**claim, "source_observation_evidence_ids": []}
        missing_link = Answer(
            "full", "", "relationship_graph", (missing_observation_link,), (self._receipt(),)
        )
        self.assertEqual(_claim_periods(missing_link), ())

        non_graph = {**claim, "predicate": None, "metric": "net_revenue"}
        self.assertEqual(_claim_periods(Answer("full", "", "financial_fact", (non_graph,), (self._receipt(),))), ())

    def test_qt01_report_period_never_becomes_claim_membership_period(self):
        source_table_claim = {
            "predicate": "HAS_BOARD_MEMBER",
            "g2_ui_source_table_disclosure": True,
            "period": None,
            "source_report_period": "2025-12-31",
            "valid_from": None,
            "valid_to": None,
        }
        report_period_receipt = self._receipt("report-period", scope="assertion-1")
        report_period_receipt = EvidenceReceipt(
            evidence_id=report_period_receipt.evidence_id,
            source_type=report_period_receipt.source_type,
            source_ref=report_period_receipt.source_ref,
            claim_scope=report_period_receipt.claim_scope,
            metadata={**report_period_receipt.metadata, "period": "2025-12-31"},
        )
        canonical = _canonical_claim(source_table_claim, (report_period_receipt,))
        self.assertIsNone(canonical["period"])
        self.assertEqual(canonical["source_report_period"], "2025-12-31")
        self.assertIsNone(canonical["valid_from"])
        self.assertIsNone(canonical["valid_to"])

        ordinary_claim = {"metric": "revenue", "period": None}
        ordinary = _canonical_claim(ordinary_claim, (report_period_receipt,))
        self.assertEqual(ordinary["period"], "2025-12-31")

        unrelated_source_table_claim = {
            "predicate": "HAS_EXECUTIVE",
            "g2_ui_source_table_disclosure": True,
            "period": None,
        }
        unrelated = _canonical_claim(unrelated_source_table_claim, (report_period_receipt,))
        self.assertEqual(unrelated["period"], "2025-12-31")

        numeric_claim_with_marker = {
            "predicate": "HAS_BOARD_MEMBER",
            "g2_ui_source_table_disclosure": True,
            "metric": "revenue",
            "value": "100",
            "period": None,
        }
        numeric = _canonical_claim(numeric_claim_with_marker, (report_period_receipt,))
        self.assertEqual(numeric["period"], "2025-12-31")

    def test_specific_executive_role_is_lookup_but_general_roster_stays_complete_set(self):
        role_text = "Theo bảng VSH, ai là Tổng giám đốc tại ngày 31/12/2025?"
        role_request = TurnRequest(text=role_text, idempotency_key="role-lookup")
        role_item = Obligation(
            obligation_id="relationship-1",
            kind="relationship",
            entities=("VSH",),
            concept_id="relationship_graph",
            operation="lookup",
            query_text=role_text,
            relation_predicates=("HAS_EXECUTIVE",),
        )
        normalized_role = normalize_obligations(role_request, (role_item,))[0]
        self.assertEqual(normalized_role.requirements.operation, "lookup")
        self.assertFalse(normalized_role.requirements.completeness_required)

        roster_text = "Theo bảng VSH, ban điều hành được ghi nhận tại ngày 31/12/2025 gồm những ai?"
        roster_request = TurnRequest(text=roster_text, idempotency_key="roster")
        roster_item = Obligation(
            obligation_id="relationship-2",
            kind="relationship",
            entities=("VSH",),
            concept_id="relationship_graph",
            operation="list",
            query_text=roster_text,
            relation_predicates=("HAS_EXECUTIVE",),
        )
        normalized_roster = normalize_obligations(roster_request, (roster_item,))[0]
        self.assertEqual(normalized_roster.requirements.operation, "list")
        self.assertTrue(normalized_roster.requirements.completeness_required)

    def test_typed_role_delivery_requires_both_expected_role_and_name(self):
        claim = self._claim(predicate="HAS_CHIEF_ACCOUNTANT", role="Chief Accountant")
        claim["subject"] = "Phan Thi Thanh Thuy — Chief Accountant"
        claim["object_name"] = "Phan Thi Thanh Thuy"
        claim["members"] = ["Phan Thi Thanh Thuy"]
        item = Obligation(
            obligation_id="relationship-1",
            kind="relationship",
            entities=("VSH",),
            operation="lookup",
            query_text="Theo bảng VSH, ai là kế toán trưởng tại ngày 31/12/2025?",
        )
        self.assertTrue(_claim_visible(
            claim,
            "Kế toán trưởng của VSH: Phan Thi Thanh Thuy. (theo nguồn tại ngày 31/12/2025)",
            item,
        ))
        self.assertFalse(_claim_visible(claim, "Tổng giám đốc của VSH: Phan Thi Thanh Thuy.", item))
        self.assertFalse(_claim_visible(claim, "Kế toán trưởng của VSH: Nguyen Van A.", item))

    def test_incomplete_roster_role_rows_have_stable_presentation_guard(self):
        claim = self._claim()
        claim["obligation_id"] = "relationship-1"
        receipts = (self._receipt("name-evidence"), self._receipt("date-evidence"))
        requirements = AnswerRequirements(
            required_concepts=("executive_management",),
            qualitative_concept="executive_management",
            operation="list",
            completeness_required=True,
            output_requirements=(OutputRequirement(
                requirement_id="relationship-1:result",
                goal_id="relationship-1",
                component_kind="result",
                originating_clause="list disclosed executives",
            ),),
        )
        item = Obligation(
            obligation_id="relationship-1",
            kind="relationship",
            entities=("VSH",),
            concept_id="relationship_graph",
            operation="list",
            query_text="Theo bảng VSH, ban điều hành gồm những ai?",
            relation_predicates=("HAS_EXECUTIVE",),
            requirements=requirements,
        )
        answer = Answer(
            state="partial",
            text="",
            capability_id="relationship_graph",
            claims=(claim,),
            evidence=receipts,
            degradation="incomplete_set",
            routing_metadata={
                "answer_authority": {
                    "direct_obligation_ids": ["relationship-1"],
                    "partial_obligation_ids": ["relationship-1"],
                    "unresolved_obligation_ids": [],
                    "reference_claim_indices": [],
                    "residual_reasons": ["completeness_unverified"],
                },
            },
        )
        rendered = compose_answer(answer, (item,))
        self.assertTrue(guard_presentation(answer, rendered))
        self.assertIn("Tổng giám đốc", rendered.text)
        self.assertIn("2025", rendered.text)
        self.assertEqual(rendered.state, "partial")


class QT01SnapshotBindingTests(SimpleTestCase):
    def _canonical(self):
        document_id = "doc-fpt-qt01"
        source_version_id = "public-pdf-sha256-fpt"
        subject_id = "issuer-source-entity"
        object_id = "board-member-source-entity"
        assertion_id = "assertion-board-member"
        evidence = [
            {
                "id": "evidence-header",
                "source_document_id": document_id,
                "source_chunk_id": "chunk-p90",
                "line_start": 24,
                "line_end": 24,
                "page_start": 90,
                "page_end": 90,
                "excerpt_raw": "BOD member | Title",
                "normalized_fields": {"ticker": "FPT"},
                "source_record_ids": [source_version_id],
            },
            {
                "id": "evidence-row",
                "source_document_id": document_id,
                "source_chunk_id": "chunk-p90",
                "line_start": 28,
                "line_end": 28,
                "page_start": 90,
                "page_end": 90,
                "excerpt_raw": "Mr. Example — Chairman",
                "normalized_fields": {"ticker": "FPT"},
                "source_record_ids": [source_version_id],
            },
        ]
        assertion = {
            "id": assertion_id,
            "record_type": "assertion",
            "subject_id": subject_id,
            "object_id": object_id,
            "predicate": "HAS_BOARD_MEMBER",
            "qualifiers": {"role_raw": "Chairman"},
            "field_evidence": {"qualifiers": ["evidence-row"]},
            "evidence_ids": ["evidence-header", "evidence-row"],
            "source_record_ids": [source_version_id],
        }
        entity = {"id": object_id, "display_name": "Mr. Example"}
        document = {"id": document_id, "source_version_id": source_version_id}
        return {
            "documents": [document],
            "entities": [entity],
            "evidences": evidence,
            "assertions": [assertion],
        }

    def _query(self):
        return {
            "document_id": "doc-fpt-qt01",
            "subject_entity_ids": ["issuer-source-entity"],
        }

    def _native_answer(self):
        scope = "assertion-board-member"
        return {
            "claims": ({
                "predicate": "HAS_BOARD_MEMBER",
                "object_id": "board-member-source-entity",
                "object_name": "Mr. Example",
                "role": "Chairman",
                "evidence_ids": ("evidence-header", "evidence-row"),
            },),
            "evidence": [
                {
                    "evidence_id": evidence_id,
                    "source_ref": "public-pdf-sha256-fpt",
                    "claim_scope": scope,
                    "metadata": {
                        "evidence_id": evidence_id,
                        "relation_id": scope,
                        "predicate": "HAS_BOARD_MEMBER",
                        "ticker": "FPT",
                        "source_document_id": "doc-fpt-qt01",
                        "document_version_id": "public-pdf-sha256-fpt",
                        "source_chunk_id": "chunk-p90",
                        "line_start": line,
                        "line_end": line,
                        "page_start": 90,
                        "page_end": 90,
                        "excerpt_raw": excerpt,
                    },
                }
                for evidence_id, line, excerpt in (
                    ("evidence-header", 24, "BOD member | Title"),
                    ("evidence-row", 28, "Mr. Example — Chairman"),
                )
            ],
        }

    def test_qt01_native_claim_binds_by_exact_assertion_and_receipts(self):
        answer = self._native_answer()
        claims = _bind_qt01_native_claims(answer, self._canonical(), self._query(), "FPT")
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0]["source_observation_assertion_id"], "assertion-board-member")
        self.assertEqual(claims[0]["claim_scope"], "assertion-board-member")

    def test_qt01_native_claim_refuses_name_only_or_foreign_receipt_scope(self):
        answer = self._native_answer()
        answer["claims"] = ({**answer["claims"][0], "object_id": "different-id"},)
        with self.assertRaisesRegex(ValueError, "qt01_native_membership_scope_mismatch"):
            _bind_qt01_native_claims(answer, self._canonical(), self._query(), "FPT")

        answer = self._native_answer()
        answer["evidence"][0]["claim_scope"] = "different-assertion"
        answer["evidence"][0]["metadata"]["relation_id"] = "different-assertion"
        with self.assertRaisesRegex(ValueError, "qt01_native_evidence_scope_mismatch"):
            _bind_qt01_native_claims(answer, self._canonical(), self._query(), "FPT")

        answer = self._native_answer()
        answer["evidence"] = answer["evidence"][1:]
        with self.assertRaisesRegex(ValueError, "qt01_native_evidence_scope_mismatch"):
            _bind_qt01_native_claims(answer, self._canonical(), self._query(), "FPT")

        answer = self._native_answer()
        answer["evidence"].append(dict(answer["evidence"][0]))
        with self.assertRaisesRegex(ValueError, "qt01_native_evidence_scope_mismatch"):
            _bind_qt01_native_claims(answer, self._canonical(), self._query(), "FPT")

        answer = self._native_answer()
        answer["claims"] = ({**answer["claims"][0], "role": "Director"},)
        with self.assertRaisesRegex(ValueError, "qt01_native_membership_scope_mismatch"):
            _bind_qt01_native_claims(answer, self._canonical(), self._query(), "FPT")

    def test_qt01_manifest_forgery_is_not_allowlisted(self):
        filename = "approved_fpt_qt01_manifest001.json"
        self.assertIsNotNone(approved_manifest_rule(
            filename=filename,
            sha256="9349e0647236bb78423631204044443657796669dde6cd5fcc17d4bf20441746",
        ))
        forged = b'{"ticker":"FPT","business_codes":["QT01"]}'
        request = {
            "snapshot": {
                "schema": "g2-ui-chat-snapshot/v1",
                "manifest_source": {
                    "filename": filename,
                    "base64": base64.b64encode(forged).decode("ascii"),
                    "sha256": hashlib.sha256(forged).hexdigest(),
                },
            },
        }
        with self.assertRaisesRegex(ValueError, "trusted_manifest_pin_refused"):
            run_g2_native_worker(request)

        project_root = Path(__file__).resolve().parents[2]
        trusted_path = project_root / "output" / "r3_g2_ui_20261005" / filename
        trusted_raw = trusted_path.read_bytes()
        trusted_manifest = json.loads(trusted_raw.decode("utf-8"))
        embedded_mutation = {**trusted_manifest, "ticker": "VSH"}
        request["snapshot"]["manifest_source"] = {
            "filename": filename,
            "base64": base64.b64encode(trusted_raw).decode("ascii"),
            "sha256": hashlib.sha256(trusted_raw).hexdigest(),
        }
        request["snapshot"]["manifest"] = embedded_mutation
        with self.assertRaisesRegex(ValueError, "embedded_manifest_mismatch"):
            run_g2_native_worker(request)

    def test_qt01_source_table_query_guards_date_role_and_multi_issuer(self):
        generic = "Theo bảng HĐQT trong tài liệu FPT, những thành viên nào được ghi nhận?"
        self.assertFalse(_qt01_temporal_request(generic))
        self.assertFalse(_qt01_role_specific_request(generic))
        self.assertTrue(_qt01_temporal_request("Ban HĐQT VSH hiện tại gồm những ai?"))
        self.assertTrue(_qt01_temporal_request("Ban HĐQT VSH hien tai gồm những ai?"))
        self.assertTrue(_qt01_role_specific_request("Ai là Chủ tịch HĐQT FPT?"))
        count_text = "HĐQT VSH có bao nhiêu thành viên?"
        self.assertTrue(_qt01_count_request(count_text))

        repository = G2TestSnapshotRelationshipRepository(fallback=object())
        auth = AuthorizationContext(tenant_key="public", principal_id="guard-test")
        date_obligation = Obligation(
            obligation_id="relationship-1",
            kind="relationship",
            entities=("VSH",),
            operation="list",
            query_text="Theo bảng HĐQT VSH tại ngày 31/12/2025, gồm những ai?",
            relation_predicates=("HAS_BOARD_MEMBER",),
        )
        with patch.object(repository, "_version", return_value=object()), patch.object(
            repository, "_snapshot", return_value={}
        ):
            date_answer = repository.answer(
                date_obligation.query_text,
                ticker="VSH",
                auth=auth,
                obligation=date_obligation,
            )
        self.assertEqual(date_answer.degradation, "qt01_membership_time_unsupported")

        count_obligation = Obligation(
            obligation_id="relationship-count",
            kind="relationship",
            entities=("VSH",),
            operation="lookup",
            query_text=count_text,
            relation_predicates=("HAS_BOARD_MEMBER",),
        )
        count_request = TurnRequest(text=count_text, idempotency_key="qt01-count")
        normalized_count = normalize_obligations(count_request, (count_obligation,))[0]
        self.assertEqual(normalized_count.requirements.operation, "lookup")
        with patch.object(repository, "_version", return_value=object()), patch.object(
            repository, "_snapshot", return_value={}
        ):
            count_answer = repository.answer(
                count_text,
                ticker="VSH",
                auth=auth,
                obligation=normalized_count,
            )
        self.assertEqual(count_answer.degradation, "qt01_count_unsupported")
        self.assertEqual(count_answer.claims, ())

        mixed = Obligation(
            obligation_id="relationship-2",
            kind="relationship",
            entities=("FPT", "VSH"),
            operation="list",
            query_text=generic,
            relation_predicates=("HAS_BOARD_MEMBER",),
        )
        mixed_answer = repository.answer(generic, ticker="FPT", auth=auth, obligation=mixed)
        self.assertEqual(mixed_answer.degradation, "g2_multi_issuer_unsupported")
