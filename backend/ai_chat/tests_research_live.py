"""Source admission and provider adversarial cases, with no external I/O."""
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from unittest import TestCase
from unittest.mock import Mock

from ai_chat.application.research.evidence import admit_observation
from ai_chat.application.research.live import compile_live, requirements_for
from ai_chat.application.research.provider_contracts import ResearchProviderFailure
from ai_chat.domain.research_contracts import ResearchContractError, ResearchRequest
from ai_chat.domain.research_execution import ResearchAuthority
from ai_chat.infrastructure.research_model import ProviderResearchSynthesizer, ResearchModelConfig
from ai_chat.infrastructure.research_sources import GovernedResearchSourceAdapter, ResearchSourcePolicy

NOW = datetime(2026, 10, 8, 8, tzinfo=timezone.utc)


def live_request():
    return ResearchRequest("live-request", "live-key", "Tóm tắt cổ tức đã trả và trích đoạn nguồn.",
        ("SSI",), date(2026, 10, 8), date(2025, 1, 1), date(2025, 12, 31))


def live_row():
    raw = "| Khoản mục | Năm nay |\n|---|---|\n| Cổ tức đã trả | (100) |"
    cell = {"cell_id": "cell-1", "role": "data", "status": "numeric", "unit": "VND", "period": "2025-12-31",
        "normalized_value": "-100", "column_path": ["Năm nay"], "row_path": ["Cổ tức đã trả"], "position": "flow",
        "raw_value": "(100)", "row_index": 2, "column_index": 1}
    return {"projection_id": 1, "metric_key": "dividends_paid", "value": Decimal("-100"), "unit": "VND",
        "fact_period": date(2025, 12, 31), "fact_consolidated": True, "projection_sha256": "a" * 64,
        "cell_id": "cell-1", "chunk_id": "chunk-1", "column_label": "Năm nay", "row_label": "Cổ tức đã trả",
        "table_id": "table-1", "content": raw, "content_sha256": hashlib.sha256(raw.encode()).hexdigest(),
        "chunk_metadata": {"table_contract": {"raw_markdown": raw},
                           "typed_table_contract_v2": {"table_id": "table-1", "cells": [cell]}},
        "page_start": 20, "page_end": 20, "searchable": True, "document_id": "document-1", "ticker": "SSI",
        "document_period": date(2025, 12, 31), "report_type": "annual_audited_financial_statement",
        "consolidated": True, "tenant_key": "public", "corpus_id": "reviewed-corpus", "version_id": "source-v1",
        "source_sha256": "a" * 64, "source_uri": "https://example.com/report.pdf",
        "source_metadata": {"official_published_at": "2026-03-27"}, "lifecycle": "published", "is_active": True,
        "mechanical_acceptance": "accepted", "retrieval_acceptance": "accepted", "answer_acceptance": "accepted",
        "source_document_verified": True}


class MemoryWarehouse:
    def __init__(self, rows=None):
        self.data = rows or [live_row()]
    def rows(self, **kwargs):
        return tuple(deepcopy(self.data))


def source_fixture():
    authority = ResearchAuthority("user:1", "1", 1, 1, True)
    policy = ResearchSourcePolicy("reviewed-corpus", (("source-v1", "a" * 64),), ("1",), external_processing=True)
    warehouse = MemoryWarehouse()
    adapter = GovernedResearchSourceAdapter(warehouse, policy)
    request = live_request()
    return authority, warehouse, adapter, request, requirements_for(request)


class SourceAdmissionTests(TestCase):
    def test_real_kind_candidates_have_cell_page_and_current_grant(self):
        authority, _, adapter, request, requirements = source_fixture()
        candidates = tuple(adapter.retrieve(item, request=request, authority=authority)[0] for item in requirements)
        self.assertEqual([item.reference.source_kind for item in candidates], ["structured", "document"])
        self.assertIn("cell=cell-1|chunk=chunk-1|page=20", candidates[0].reference.locator)
        self.assertEqual(candidates[0].value, Decimal("-100"))
        self.assertIsNone(candidates[1].value)
        for candidate, requirement in zip(candidates, requirements):
            accepted = admit_observation(candidate, requirement, request, authority, adapter, now=NOW)
            self.assertFalse(accepted.grant.fixture)

    def test_mutated_source_coordinates_rights_and_clock_are_rejected(self):
        mutations = [lambda row: row.update(is_active=False), lambda row: row.update(answer_acceptance="pending"),
            lambda row: row.update(source_sha256="b" * 64), lambda row: row.update(fact_consolidated=False),
            lambda row: row.update(unit="million_VND"), lambda row: row.update(value=Decimal("200")),
            lambda row: row.update(content="Changed source"),
            lambda row: row["source_metadata"].update(rights_status="internal-restricted"),
            lambda row: row["source_metadata"].update(revoked=True),
            lambda row: row["source_metadata"].pop("official_published_at"),
            lambda row: row["chunk_metadata"]["typed_table_contract_v2"]["cells"][0].update(column_path=["Năm trước"]),
            lambda row: row["chunk_metadata"]["typed_table_contract_v2"]["cells"][0].update(period="2024-12-31")]
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                authority, warehouse, adapter, request, requirements = source_fixture()
                mutation(warehouse.data[0])
                self.assertEqual(adapter.retrieve(requirements[0], request=request, authority=authority), ())

    def test_future_publication_and_other_owner_cannot_be_admitted(self):
        authority, warehouse, adapter, request, requirements = source_fixture()
        warehouse.data[0]["source_metadata"]["official_published_at"] = "2026-10-09"
        self.assertEqual(adapter.retrieve(requirements[0], request=request, authority=authority), ())
        other = replace(authority, tenant_id="user:2", principal_id="2")
        with self.assertRaises(ResearchContractError):
            adapter.validate_access(requirements, authority=other, source_authority=adapter, now=NOW)

    def test_revocation_and_typed_metadata_change_are_visible_on_read(self):
        authority, warehouse, adapter, request, requirements = source_fixture()
        candidate = adapter.retrieve(requirements[0], request=request, authority=authority)[0]
        grant = adapter.current_grant(candidate.reference, authority=authority, now=NOW)
        warehouse.data[0]["chunk_metadata"]["table_contract"]["review_revision"] = 2
        changed = adapter.current_grant(candidate.reference, authority=authority, now=NOW)
        self.assertNotEqual(changed.source_epoch, grant.source_epoch)
        warehouse.data[0]["is_active"] = False
        with self.assertRaises(ResearchContractError):
            adapter.current_grant(candidate.reference, authority=authority, now=NOW)

    def test_conflicting_values_are_a_gap(self):
        authority, warehouse, adapter, request, requirements = source_fixture()
        other = live_row()
        other["value"] = Decimal("-200")
        other["chunk_metadata"]["typed_table_contract_v2"]["cells"][0]["normalized_value"] = "-200"
        other["chunk_metadata"]["typed_table_contract_v2"]["cells"][0]["raw_value"] = "(200)"
        other["content"] = other["content"].replace("(100)", "(200)")
        other["content_sha256"] = hashlib.sha256(other["content"].encode()).hexdigest()
        other["chunk_metadata"]["table_contract"]["raw_markdown"] = other["content"]
        warehouse.data.append(other)
        self.assertEqual(adapter.retrieve(requirements[0], request=request, authority=authority), ())

    def test_coordinated_projection_and_metadata_mutation_cannot_replace_raw_number(self):
        authority, warehouse, adapter, request, requirements = source_fixture()
        warehouse.data[0]["value"] = Decimal("-200")
        warehouse.data[0]["chunk_metadata"]["typed_table_contract_v2"]["cells"][0]["normalized_value"] = "-200"
        self.assertEqual(adapter.retrieve(requirements[0], request=request, authority=authority), ())

    def test_metric_relabel_cannot_reuse_an_unrelated_source_row(self):
        authority, warehouse, adapter, request, _ = source_fixture()
        warehouse.data[0]["metric_key"] = "net_revenue"
        request = replace(request, question="Tóm tắt doanh thu thuần và trích đoạn nguồn.")
        self.assertEqual(adapter.retrieve(requirements_for(request)[0], request=request, authority=authority), ())

    def test_compiler_is_multi_step_bounded_and_rejects_unrelated_questions(self):
        request = live_request()
        plan = compile_live(request, now=NOW)
        self.assertEqual([step.kind for step in plan.steps], ["retrieve", "retrieve", "finalize"])
        self.assertEqual(plan.budget.max_llm_calls, 1)
        with self.assertRaises(ResearchContractError):
            compile_live(replace(request, question="Dự báo giá cổ phiếu"), now=NOW)


class FakeResponse:
    status_code = 200
    def __init__(self, payload):
        self.payload = payload
        self.closed = False
    def iter_content(self, size):
        yield json.dumps(self.payload).encode()
    def close(self):
        self.closed = True


def model_fixture(*, api_kind="chat_completions"):
    authority, _, adapter, request, requirements = source_fixture()
    accepted = tuple(admit_observation(adapter.retrieve(item, request=request, authority=authority)[0],
        item, request, authority, adapter, now=NOW) for item in requirements)
    session = Mock()
    config = ResearchModelConfig("https://provider.example/v1", "test-model", "test-key", api_kind=api_kind)
    synth = ProviderResearchSynthesizer(config, session=session, external_processing_allowed=True, utc_now=lambda: NOW)
    return synth, session, accepted, request, compile_live(request, now=NOW)


def chat_response(ids, **changes):
    response = {"id": "response-1", "model": "test-model", "usage": {"prompt_tokens": 300, "completion_tokens": 30},
        "choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"selected_evidence_ids": ids})}}]}
    response.update(changes)
    return response


class ModelBoundaryTests(TestCase):
    def test_provider_selects_ids_while_server_preserves_values_and_text(self):
        synth, session, evidence, request, plan = model_fixture()
        ids = [item.observation.reference.evidence_id for item in evidence]
        response = FakeResponse(chat_response(ids))
        session.post.return_value = response
        findings, usage = synth.finalize(evidence, request=request, plan=plan)
        self.assertEqual(findings[0].text, evidence[0].observation.text)
        self.assertEqual(findings[0].value, Decimal("-100"))
        self.assertEqual((usage.llm_calls, usage.input_tokens, usage.output_tokens), (1, 300, 30))
        self.assertEqual(session.post.call_count, 1)
        self.assertFalse(session.post.call_args.kwargs["allow_redirects"])
        self.assertTrue(response.closed)
        self.assertEqual(synth.last_receipt["provider_billing"], "unreconciled")
        self.assertNotIn("test-key", repr(synth.config))

    def test_unknown_duplicate_or_extra_output_is_rejected_with_usage_retained(self):
        for mode in ("unknown", "duplicate", "extra", "refused", "truncated"):
            with self.subTest(mode=mode):
                synth, session, evidence, request, plan = model_fixture()
                key = evidence[0].observation.reference.evidence_id
                response = chat_response(["invented"] if mode == "unknown" else [key, key] if mode == "duplicate" else [key])
                if mode == "extra":
                    response["choices"][0]["message"]["content"] = json.dumps({"selected_evidence_ids": [key], "value": 999})
                elif mode == "refused":
                    response["choices"][0]["message"]["refusal"] = "refused"
                elif mode == "truncated":
                    response["choices"][0]["finish_reason"] = "length"
                session.post.return_value = FakeResponse(response)
                with self.assertRaises(ResearchProviderFailure) as caught:
                    synth.finalize(evidence, request=request, plan=plan)
                self.assertEqual(caught.exception.usage.llm_calls, 1)
                self.assertEqual(session.post.call_count, 1)

    def test_missing_usage_and_timeout_are_unknown_and_never_retried(self):
        import requests
        for timeout in (False, True):
            synth, session, evidence, request, plan = model_fixture()
            if timeout:
                session.post.side_effect = requests.Timeout("private text must not propagate")
            else:
                session.post.return_value = FakeResponse(chat_response([], usage=None))
            with self.assertRaises(ResearchProviderFailure) as caught:
                synth.finalize(evidence, request=request, plan=plan)
            self.assertIsNone(caught.exception.usage)
            self.assertNotIn("private text", str(caught.exception))
            self.assertEqual(session.post.call_count, 1)

    def test_responses_transport_uses_strict_schema_and_disables_storage(self):
        synth, session, evidence, request, plan = model_fixture(api_kind="responses")
        key = evidence[0].observation.reference.evidence_id
        session.post.return_value = FakeResponse({"id": "response-2", "model": "test-model", "status": "completed",
            "usage": {"input_tokens": 300, "output_tokens": 20}, "output": [{"type": "message", "content": [
                {"type": "output_text", "text": json.dumps({"selected_evidence_ids": [key]})}]}]})
        findings, _ = synth.finalize(evidence, request=request, plan=plan)
        self.assertEqual(len(findings), 1)
        payload = session.post.call_args.kwargs["json"]
        self.assertFalse(payload["store"])
        self.assertTrue(payload["text"]["format"]["strict"])

    def test_quota_rejection_is_typed_and_does_not_invent_usage(self):
        synth, session, evidence, request, plan = model_fixture()
        response = FakeResponse({"error": {"code": "insufficient_user_quota", "message": "balance=0"}})
        response.status_code = 400
        session.post.return_value = response
        with self.assertRaises(ResearchProviderFailure) as caught:
            synth.finalize(evidence, request=request, plan=plan)
        self.assertEqual(caught.exception.code, "provider_quota_exhausted")
        self.assertIsNone(caught.exception.usage)

    def test_malformed_choice_keeps_known_usage_in_a_safe_failure(self):
        synth, session, evidence, request, plan = model_fixture()
        session.post.return_value = FakeResponse(chat_response([], choices=[None]))
        with self.assertRaises(ResearchProviderFailure) as caught:
            synth.finalize(evidence, request=request, plan=plan)
        self.assertEqual(caught.exception.usage.input_tokens, 300)

    def test_expired_or_oversized_input_is_blocked_before_io(self):
        synth, session, evidence, request, plan = model_fixture()
        final = replace(plan.steps[-1], allocation=replace(plan.steps[-1].allocation, input_tokens=1100))
        small = replace(plan, budget=replace(plan.budget, max_input_tokens=1100, finalization_input_tokens=1100),
                        steps=(*plan.steps[:-1], final))
        with self.assertRaises(ResearchContractError):
            synth.preflight(evidence, request=request, plan=small)
        synth.utc_now = lambda: NOW + timedelta(hours=1)
        with self.assertRaises(ResearchContractError):
            synth.preflight(evidence, request=request, plan=plan)
        session.post.assert_not_called()
