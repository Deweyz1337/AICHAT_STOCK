"""Offline regression tests for the bounded complex Chat core."""

from __future__ import annotations

import hashlib
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

from ai_chat.application.complex_chat.composer import ComposerDraft, PreparedComposition
from ai_chat.application.complex_chat.evidence import (
    EvidenceAdmissionError,
    revalidate_answer,
    validate_grant,
)
from ai_chat.application.complex_chat.executor import (
    ComplexChatExecutor,
    _claim_is_supported,
)
from ai_chat.application.complex_chat.math import (
    decimal_delta,
    decimal_percent_change,
    decimal_ratio,
    derive_comparisons,
)
from ai_chat.application.complex_chat.planner import build_plan, classify, should_handle
from ai_chat.domain.complex_chat import (
    AcceptedSourceEvidence,
    ClaimDraft,
    SourceBatch,
    SourceCandidate,
    SourceGrantProof,
)
from ai_chat.domain.contracts import AuthorizationContext, TurnRequest
from ai_chat.infrastructure.complex_chat_model import (
    ComposerUnavailable,
    ProviderComposer,
    ProviderComposerConfig,
    ProviderResponse,
)

NOW = datetime(2026, 10, 13, 3, 0, tzinfo=timezone.utc)
AUTH = AuthorizationContext(
    tenant_key="user:7", principal_id="user:7", policy_version="policy-v1",
)


def sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def comparison_request() -> TurnRequest:
    return TurnRequest(
        text="Phân tích và đối chiếu chất lượng tăng trưởng doanh thu SSI năm 2023 và 2024",
        idempotency_key="test-key",
    )


def candidate(
    obligation_id: str = "metric:operating_revenue:SSI:2023",
    *,
    entity: str = "SSI",
    year: int = 2023,
    value: str = "100",
    kind: str = "R1",
    coverage: str = "exact",
) -> SourceCandidate:
    text = f"{entity} revenue was {value} VND in {year}."
    source_id = f"annual-report:{entity}:{year}"
    return SourceCandidate(
        evidence_id=f"e:{entity}:{year}:{value}", obligation_id=obligation_id,
        source_kind=kind, source_id=source_id, source_version="v1",
        source_sha256=sha(source_id), evidence_sha256=sha(text), text=text,
        locator=f"{source_id}#revenue", coverage=coverage,
        entity_id=entity, entity_role="issuer", period_start=date(year, 1, 1),
        period_end=date(year, 12, 31), known_as_of=datetime(year + 1, 3, 1, tzinfo=timezone.utc),
        scope="consolidated", unit="VND", value=value,
    )


def grant_for(item: SourceCandidate, *, epoch: str = "source-1", expires: datetime | None = None,
              external: bool = True, principal: str | None = None) -> SourceGrantProof:
    kwargs = {}
    if item.source_kind == "R3":
        kwargs = {
            "release_id": item.release_id,
            "release_sha256": item.release_sha256,
            "anchor_source_id": item.anchor_source_id,
            "anchor_source_version": item.anchor_source_version,
            "anchor_source_sha256": item.anchor_source_sha256,
            "anchor_published": True,
            "anchor_revoked": False,
            "anchor_access": True,
            "anchor_process": True,
            "anchor_persist": True,
            "anchor_display": True,
            "anchor_external_processing": external,
            "anchor_valid_until": expires or NOW + timedelta(hours=1),
        }
    return SourceGrantProof(
        tenant_key=AUTH.tenant_key, principal_id=principal or AUTH.principal_id,
        authorization_epoch="auth-epoch-1", policy_epoch=AUTH.policy_version,
        source_epoch=epoch, source_id=item.source_id, source_version=item.source_version,
        source_sha256=item.source_sha256, published=True, revoked=False, access=True,
        process=True, persist=True, display=True, external_processing=external,
        valid_until=expires or NOW + timedelta(hours=1), **kwargs,
    )


class FakeSource:
    def __init__(self, batches: dict[str, SourceBatch]):
        self.batches = batches
        self.calls: list[str] = []

    def retrieve(self, obligation, request, authority, *, now, max_attempts=1):
        self.calls.append(obligation.obligation_id)
        if max_attempts != 1:
            raise AssertionError("R4 core must request a single source attempt")
        return self.batches[obligation.obligation_id]


class FakeAuthority:
    def __init__(self, *, epoch: str = "source-1", expires: datetime | None = None,
                 external: bool = True, principal: str | None = None, drift_after: int | None = None):
        self.epoch = epoch
        self.expires = expires
        self.external = external
        self.principal = principal
        self.drift_after = drift_after
        self.calls = 0

    def current_grant(self, item, authority, *, now):
        self.calls += 1
        epoch = self.epoch
        if self.drift_after is not None and self.calls > self.drift_after:
            epoch = "source-drifted"
        return grant_for(item, epoch=epoch, expires=self.expires, external=self.external,
                         principal=self.principal)


class ClaimComposer:
    def __init__(self, *, usage_status="confirmed", raises=False, fixture=False):
        self.calls = 0
        self.usage_status = usage_status
        self.raises = raises
        self.fixture = fixture
        self.received = ()
        self.deadline = None

    def prepare(self, plan, evidence, gaps, *, deadline, max_input_tokens, max_output_tokens):
        self.received = evidence
        self.deadline = deadline
        return PreparedComposition(
            plan=plan, evidence=evidence, gaps=gaps, deadline=deadline,
            max_input_tokens=max_input_tokens, max_output_tokens=max_output_tokens,
            payload={"question": plan.question}, preflight_input_tokens=500,
        )

    def dispatch(self, prepared):
        self.calls += 1
        self.received = prepared.evidence
        if self.raises:
            raise TimeoutError("provider outcome unknown")
        claims = []
        for item in prepared.evidence:
            if isinstance(item, AcceptedSourceEvidence):
                claims.append(ClaimDraft(
                    claim_id=f"claim:{item.candidate.evidence_id}",
                    obligation_id=item.candidate.obligation_id,
                    kind="source_fact", text=item.candidate.text,
                    evidence_ids=(item.candidate.evidence_id,),
                    value=item.candidate.value, unit=item.candidate.unit,
                ))
            else:
                claims.append(ClaimDraft(
                    claim_id=f"claim:{item.evidence_id}", obligation_id=item.obligation_id,
                    kind="calculation", text=item.text,
                    evidence_ids=(item.evidence_id, *item.operand_evidence_ids),
                    value=item.value, unit=item.unit,
                ))
        return ComposerDraft(
            claims=tuple(claims), usage_status=self.usage_status,
            input_tokens=500 if self.usage_status == "confirmed" else None,
            output_tokens=100 if self.usage_status == "confirmed" else None,
            fixture=self.fixture,
        )


class InventingComposer(ClaimComposer):
    def dispatch(self, prepared):
        self.calls += 1
        item = next(item for item in prepared.evidence if isinstance(item, AcceptedSourceEvidence))
        return ComposerDraft(
            claims=(ClaimDraft(
                claim_id="invented", obligation_id=item.candidate.obligation_id,
                kind="source_fact", text="SSI revenue was 999 VND in 2024.",
                evidence_ids=(item.candidate.evidence_id,), value="999", unit="VND",
            ),),
            usage_status="confirmed", input_tokens=400, output_tokens=80,
        )


class SameNumberCauseComposer(ClaimComposer):
    def dispatch(self, prepared):
        self.calls += 1
        item = next(item for item in prepared.evidence if isinstance(item, AcceptedSourceEvidence))
        candidate = item.candidate
        return ComposerDraft(
            claims=(ClaimDraft(
                claim_id="same-number-cause", obligation_id=candidate.obligation_id,
                kind="source_fact", text=f"{candidate.text.rstrip('.')} do gian lận.",
                evidence_ids=(candidate.evidence_id,), value=candidate.value, unit=candidate.unit,
            ),),
            usage_status="confirmed", input_tokens=400, output_tokens=80,
        )


class SameNumberCalculationCauseComposer(ClaimComposer):
    def dispatch(self, prepared):
        self.calls += 1
        item = next(item for item in prepared.evidence if not isinstance(item, AcceptedSourceEvidence))
        return ComposerDraft(
            claims=(ClaimDraft(
                claim_id="same-number-calculation-cause", obligation_id=item.obligation_id,
                kind="calculation", text=f"{item.text.rstrip('.')} do gian lận.",
                evidence_ids=(item.evidence_id, *item.operand_evidence_ids), value=item.value, unit=item.unit,
            ),),
            usage_status="confirmed", input_tokens=400, output_tokens=80,
        )


class LimitationsOnlyComposer(ClaimComposer):
    def dispatch(self, prepared):
        self.calls += 1
        return ComposerDraft(
            claims=(), limitations=("Doanh thu SSI giảm 77% do gian lận.",),
            usage_status="confirmed", input_tokens=400, output_tokens=80,
        )


class InterpretationComposer(ClaimComposer):
    def dispatch(self, prepared):
        base = super().dispatch(prepared)
        sources = [item for item in prepared.evidence if isinstance(item, AcceptedSourceEvidence)]
        derived = [item for item in prepared.evidence if not isinstance(item, AcceptedSourceEvidence)]
        item = derived[0]
        return ComposerDraft(
            claims=base.claims + (ClaimDraft(
                claim_id="conditional-interpretation", obligation_id=item.obligation_id,
                kind="interpretation", text="Hai kỳ có khác biệt cần được xem xét trong bối cảnh báo cáo.",
                evidence_ids=tuple([source.candidate.evidence_id for source in sources] + [item.evidence_id]),
            ),),
            usage_status="confirmed", input_tokens=400, output_tokens=80,
        )


class OneSourceOnlyComposer(ClaimComposer):
    def dispatch(self, prepared):
        self.calls += 1
        item = next(item for item in prepared.evidence if isinstance(item, AcceptedSourceEvidence))
        return ComposerDraft(
            claims=(ClaimDraft(
                claim_id="one-source-only", obligation_id=item.candidate.obligation_id,
                kind="source_fact", text=item.candidate.text,
                evidence_ids=(item.candidate.evidence_id,), value=item.candidate.value,
                unit=item.candidate.unit,
            ),),
            usage_status="confirmed", input_tokens=500, output_tokens=100,
        )


class FakeTransport:
    def __init__(self, *, count=200, response=None):
        self.count = count
        self.response = response or ProviderResponse(
            structured={"claims": [], "limitations": []}, input_tokens=200,
            output_tokens=20, fixture=False,
        )
        self.count_calls = 0
        self.dispatch_calls = 0
        self.last_request = None

    def count_tokens(self, model, system_prompt, payload):
        self.count_calls += 1
        return self.count

    def dispatch_json(self, request):
        self.dispatch_calls += 1
        self.last_request = request
        return self.response


def executor_with_comparison(*, authority=None, composer=None, partial=False):
    values = {("SSI", 2023): "100", ("SSI", 2024): "110"}
    plan = build_plan(comparison_request())
    batches = {}
    for obligation in plan.obligations:
        if obligation.kind != "metric":
            continue
        entity = obligation.entities[0]
        year = int(obligation.periods[0])
        item = candidate(
            obligation_id=obligation.obligation_id, entity=entity, year=year,
            value=values[(entity, year)], coverage="partial" if partial else "exact",
        )
        batches[obligation.obligation_id] = SourceBatch(
            obligation_id=obligation.obligation_id,
            coverage="partial" if partial else "exact", candidates=(item,),
        )
    source = FakeSource(batches)
    authority = authority or FakeAuthority()
    composer = composer or ClaimComposer()
    return ComplexChatExecutor(source_port=source, source_authority=authority, composer=composer), source, authority, composer


class ComplexChatPlannerTests(unittest.TestCase):
    def test_simple_lookup_stays_on_existing_route_even_when_question_is_long(self):
        request = TurnRequest(text="Doanh thu SSI và FPT năm 2024 là bao nhiêu?", idempotency_key="k")
        self.assertEqual(classify(request).decision, "simple")
        self.assertFalse(should_handle(request))

    def test_plain_numerical_comparison_stays_on_existing_r1_route(self):
        request = TurnRequest(
            text="So sánh doanh thu SSI và FPT trong năm 2023 và 2024",
            idempotency_key="k",
        )
        self.assertEqual(classify(request).decision, "simple")
        self.assertFalse(should_handle(request))

    def test_cross_source_comparison_builds_finite_r1_and_calculation_obligations(self):
        plan = build_plan(comparison_request(), now=NOW)
        self.assertEqual(plan.intent, "comparison")
        self.assertEqual(plan.entities, ("SSI",))
        self.assertEqual(plan.periods, ("2023", "2024"))
        self.assertEqual([item.kind for item in plan.obligations], ["metric", "metric", "calculation"])
        self.assertEqual(plan.obligations[0].entities, ("SSI",))
        self.assertEqual(plan.obligations[0].periods, ("2023",))
        self.assertEqual(plan.obligations[1].periods, ("2024",))
        self.assertEqual(plan.obligations[2].depends_on, (
            "metric:operating_revenue:SSI:2023", "metric:operating_revenue:SSI:2024",
        ))
        self.assertEqual(plan.obligations[0].metric_key, "operating_revenue")

    def test_multi_company_period_queries_are_fanned_out_to_single_source_axes(self):
        request = TurnRequest(
            text="Phân tích và đối chiếu doanh thu SSI và FPT năm 2023 và 2024",
            idempotency_key="k",
        )
        plan = build_plan(request)
        source_obligations = [item for item in plan.obligations if item.kind == "metric"]
        calculation_obligations = [item for item in plan.obligations if item.kind == "calculation"]
        self.assertEqual(len(source_obligations), 4)
        self.assertEqual(len(calculation_obligations), 2)
        self.assertTrue(all(len(item.entities) == len(item.periods) == 1 for item in source_obligations))

    def test_context_knowledge_cutoff_is_the_same_canonical_plan_input(self):
        text = comparison_request().text
        from_context = build_plan(TurnRequest(
            text=text, idempotency_key="k", context={"known_as_of": "2025-03-31"},
        ))
        from_field = build_plan(TurnRequest(
            text=text, idempotency_key="k", known_as_of="2025-03-31",
        ))
        self.assertEqual(from_context.requested_as_of, date(2025, 3, 31))
        self.assertEqual(from_context.request_hash, from_field.request_hash)
        self.assertIsNone(from_context.clarification)
        self.assertTrue(from_context.obligations)

    def test_iso_observation_dates_are_not_silently_mapped_to_fiscal_year_or_quarter(self):
        for observation_date in ("2024-12-31", "2024-03-31"):
            with self.subTest(observation_date=observation_date):
                plan = build_plan(TurnRequest(
                    text=f"Phân tích sâu doanh thu SSI tại {observation_date}",
                    idempotency_key=f"observation-date-{observation_date}",
                ), now=NOW)
                self.assertEqual(plan.clarification,
                                 "Vui lòng nêu kỳ báo cáo theo năm hoặc quý; ngày quan sát cụ thể chưa được hỗ trợ.")
                self.assertEqual(plan.periods, ())
                self.assertEqual(plan.obligations, ())

    def test_metric_phrase_maps_to_a_single_allowlisted_canonical_r1_key(self):
        request = TurnRequest(
            text="Phân tích doanh thu thuần SSI năm 2023",
            idempotency_key="k",
        )
        plan = build_plan(request)
        self.assertEqual(len(plan.obligations), 1)
        self.assertEqual(plan.obligations[0].metric_key, "net_revenue")
        self.assertEqual(plan.obligations[0].entities, ("SSI",))
        self.assertEqual(plan.obligations[0].periods, ("2023",))

    def test_unresolved_entities_and_historical_periods_return_clarification_without_plan_steps(self):
        entity_missing = build_plan(TurnRequest(text="Phân tích chất lượng tăng trưởng doanh thu trong 2023 và 2024", idempotency_key="k"))
        period_missing = build_plan(TurnRequest(text="Phân tích chất lượng tăng trưởng doanh thu của SSI", idempotency_key="k"))
        self.assertTrue(entity_missing.clarification)
        self.assertTrue(period_missing.clarification)
        self.assertEqual(entity_missing.obligations, ())
        self.assertEqual(period_missing.obligations, ())

    def test_followup_scope_keys_are_consumed_without_reinterpreting_older_claims(self):
        request = TurnRequest(
            text="Phân tích chất lượng tăng trưởng doanh thu",
            idempotency_key="k",
            context={"complex_entities": ["SSI", "FPT"], "complex_periods": ["2023", "2024"]},
        )
        plan = build_plan(request)
        self.assertEqual(plan.entities, ("SSI", "FPT"))
        self.assertEqual(plan.periods, ("2023", "2024"))
        self.assertIsNone(plan.clarification)
        self.assertTrue(all(item.kind in {"metric", "calculation"} for item in plan.obligations))

    def test_future_and_current_information_capabilities_are_not_captured(self):
        request = TurnRequest(text="So sánh SSI và FPT và dự báo giá mục tiêu", idempotency_key="k")
        self.assertEqual(classify(request).decision, "out_of_scope")
        self.assertTrue(should_handle(request))


class ComplexChatEvidenceTests(unittest.TestCase):
    def test_decimal_math_has_explicit_zero_denominator_behavior(self):
        from decimal import Decimal
        self.assertEqual(decimal_delta(Decimal(10), Decimal("12.5")), Decimal("2.5"))
        self.assertEqual(decimal_percent_change(Decimal(10), Decimal(12)), Decimal(20))
        with self.assertRaises(ZeroDivisionError):
            decimal_percent_change(Decimal(0), Decimal(1))
        with self.assertRaises(ZeroDivisionError):
            decimal_ratio(Decimal(1), Decimal(0))

    def test_r3_grant_must_bind_active_release_and_source_anchor_rights(self):
        raw_text = "SSI owns a material interest in Example Ltd."
        item = SourceCandidate(
            evidence_id="g:e-1", obligation_id="relationship:requested", source_kind="R3",
            source_id="graph-edge:e-1", source_version="release-1", source_sha256=sha("edge"),
            evidence_sha256=sha(raw_text), text=raw_text, locator="release-1/e-1", coverage="exact",
            entity_id="SSI", entity_role="shareholder", valid_from=date(2023, 1, 1),
            known_as_of=datetime(2026, 1, 1, tzinfo=timezone.utc), release_id="release-1",
            release_sha256=sha("manifest"), graph_subject="SSI", graph_predicate="owns",
            graph_object="Example Ltd", anchor_source_id="annual-report:SSI:2023",
            anchor_source_version="v1", anchor_source_sha256=sha("doc"),
            anchor_evidence_id="doc:e-1", anchor_evidence_sha256=sha("page"),
        )
        valid = grant_for(item)
        validate_grant(item, valid, AUTH, now=NOW, require_external_processing=True)
        denied = grant_for(item, external=False)
        with self.assertRaises(EvidenceAdmissionError):
            validate_grant(item, denied, AUTH, now=NOW, require_external_processing=True)
        changed = SourceGrantProof(
            **{**valid.__dict__, "release_sha256": sha("different-manifest")}
        )
        with self.assertRaises(EvidenceAdmissionError):
            validate_grant(item, changed, AUTH, now=NOW)

    def test_provider_composer_is_default_off_and_requires_injected_transport(self):
        plan = build_plan(comparison_request())
        item = candidate()
        accepted = AcceptedSourceEvidence(candidate=item, grant=grant_for(item), admitted_at=NOW)
        disabled = ProviderComposer(ProviderComposerConfig(), FakeTransport())
        with self.assertRaises(ComposerUnavailable):
            disabled.prepare(plan, (accepted,), (), deadline=NOW + timedelta(minutes=2))
        enabled_without_transport = ProviderComposer(ProviderComposerConfig(
            enabled=True, provider_id="mock", model="mock-model", credential_ref="test-slot",
        ))
        with self.assertRaises(ComposerUnavailable):
            enabled_without_transport.prepare(plan, (accepted,), (), deadline=NOW + timedelta(minutes=2))

    def test_provider_composer_uses_offline_transport_once_and_holds_unknown_usage(self):
        plan = build_plan(comparison_request())
        item = candidate()
        accepted = AcceptedSourceEvidence(candidate=item, grant=grant_for(item), admitted_at=NOW)
        transport = FakeTransport(response=ProviderResponse(
            structured={"claims": [{
                "claim_id": "c1", "obligation_id": "metric:operating_revenue:SSI:2023", "kind": "source_fact",
                "text": item.text, "evidence_ids": [item.evidence_id], "value": item.value, "unit": item.unit,
            }], "limitations": []}, input_tokens=None, output_tokens=None,
        ))
        adapter = ProviderComposer(ProviderComposerConfig(
            enabled=True, provider_id="mock", model="mock-model", credential_ref="test-slot",
        ), transport)
        prepared = adapter.prepare(plan, (accepted,), (), deadline=NOW + timedelta(minutes=2))
        draft = adapter.dispatch(prepared)
        self.assertEqual(transport.count_calls, 1)
        self.assertEqual(transport.dispatch_calls, 1)
        self.assertEqual(draft.usage_status, "unknown")
        self.assertEqual(draft.claims[0].evidence_ids, (item.evidence_id,))
        self.assertNotIn("complex_grant", str(transport.last_request.payload))

    def test_provider_composer_rejects_input_over_cap_before_dispatch(self):
        plan = build_plan(comparison_request())
        item = candidate()
        accepted = AcceptedSourceEvidence(candidate=item, grant=grant_for(item), admitted_at=NOW)
        transport = FakeTransport(count=16_001)
        adapter = ProviderComposer(ProviderComposerConfig(
            enabled=True, provider_id="mock", model="mock-model", credential_ref="test-slot",
        ), transport)
        with self.assertRaises(ComposerUnavailable):
            adapter.prepare(plan, (accepted,), (), deadline=NOW + timedelta(minutes=2))
        self.assertEqual(transport.dispatch_calls, 0)


class ComplexChatExecutionTests(unittest.TestCase):
    def test_executor_deadline_never_outlives_delayed_acquisition_deadline(self):
        composer = ClaimComposer()
        executor, _, _, _ = executor_with_comparison(composer=composer)
        acquired_deadline = NOW + timedelta(seconds=45)
        delayed_start = NOW + timedelta(seconds=20)
        answer = executor.execute(
            comparison_request(), AUTH, clock=lambda: delayed_start,
            execution_deadline=acquired_deadline,
        )
        self.assertEqual(answer.state, "full")
        self.assertEqual(composer.deadline, acquired_deadline)

    def test_expired_acquisition_deadline_stops_before_sources_and_model(self):
        executor, source, authority, composer = executor_with_comparison()
        answer = executor.execute(
            comparison_request(), AUTH, clock=lambda: NOW,
            execution_deadline=NOW - timedelta(seconds=1),
        )
        metadata = answer.routing_metadata["complex_chat"]
        self.assertEqual(answer.state, "insufficient")
        self.assertEqual(source.calls, [])
        self.assertEqual(authority.calls, 0)
        self.assertEqual(composer.calls, 0)
        self.assertEqual(metadata["source_call_count"], 0)
        self.assertFalse(metadata["model_call"]["called"])
        self.assertTrue(all(gap["reason_code"] == "deadline_exceeded" for gap in metadata["gaps"]))
        self.assertTrue(revalidate_answer(answer, AUTH, None, now=NOW))

    def test_claim_citations_cannot_mix_unrelated_obligation_evidence(self):
        request = TurnRequest(
            text="Phân tích và đối chiếu chất lượng tăng trưởng doanh thu SSI và FPT năm 2023 và 2024",
            idempotency_key="mixed-citations",
        )
        plan = build_plan(request, now=NOW)
        accepted = []
        for obligation in plan.obligations:
            if obligation.kind != "metric":
                continue
            entity = obligation.entities[0]
            year = int(obligation.periods[0])
            item = candidate(
                obligation_id=obligation.obligation_id,
                entity=entity,
                year=year,
                value="100" if year == 2023 else "110",
            )
            accepted.append(AcceptedSourceEvidence(
                candidate=item, grant=grant_for(item), admitted_at=NOW,
            ))
        derived = derive_comparisons(plan, tuple(accepted))
        evidence_by_id = {item.candidate.evidence_id: item for item in accepted}
        evidence_by_id.update({item.evidence_id: item for item in derived})
        foreign = next(
            item for item in accepted
            if item.candidate.entity_id == "FPT" and item.candidate.period_end.year == 2023
        )
        ssi_2023 = next(
            item for item in accepted
            if item.candidate.entity_id == "SSI" and item.candidate.period_end.year == 2023
        )
        source_claim = ClaimDraft(
            claim_id="mixed-source", obligation_id=ssi_2023.candidate.obligation_id,
            kind="source_fact", text=ssi_2023.candidate.text,
            evidence_ids=(ssi_2023.candidate.evidence_id, foreign.candidate.evidence_id),
            value=ssi_2023.candidate.value, unit=ssi_2023.candidate.unit,
        )
        self.assertFalse(_claim_is_supported(source_claim, plan, evidence_by_id))

        ssi_calculation = next(item for item in derived if item.entity_id == "SSI")
        ssi_calc_plan = next(item for item in plan.obligations
                             if item.obligation_id == ssi_calculation.obligation_id)
        calculation_claim = ClaimDraft(
            claim_id="mixed-calculation", obligation_id=ssi_calculation.obligation_id,
            kind="calculation", text=ssi_calculation.text,
            evidence_ids=(
                ssi_calculation.evidence_id,
                *ssi_calculation.operand_evidence_ids,
                foreign.candidate.evidence_id,
            ),
            value=ssi_calculation.value, unit=ssi_calculation.unit,
        )
        self.assertTrue(set(ssi_calc_plan.depends_on).isdisjoint({foreign.candidate.obligation_id}))
        self.assertFalse(_claim_is_supported(calculation_claim, plan, evidence_by_id))

        interpretation_claim = ClaimDraft(
            claim_id="mixed-interpretation", obligation_id=ssi_calculation.obligation_id,
            kind="interpretation", text="Hai doanh nghiệp có diễn biến cần xem xét riêng.",
            evidence_ids=(
                ssi_calculation.evidence_id,
                *ssi_calculation.operand_evidence_ids,
                foreign.candidate.evidence_id,
            ),
        )
        self.assertFalse(_claim_is_supported(interpretation_claim, plan, evidence_by_id))

    def test_simple_request_does_not_touch_any_ports(self):
        executor, source, authority, composer = executor_with_comparison()
        answer = executor.execute(
            TurnRequest(text="Doanh thu SSI năm 2024?", idempotency_key="k"), AUTH, clock=lambda: NOW,
        )
        self.assertIsNone(answer)
        self.assertEqual(source.calls, [])
        self.assertEqual(authority.calls, 0)
        self.assertEqual(composer.calls, 0)

    def test_exact_analysis_runs_two_axis_source_requests_and_one_composition_call(self):
        executor, source, authority, composer = executor_with_comparison()
        callback_calls = []
        answer = executor.execute(
            comparison_request(), AUTH, clock=lambda: NOW,
            before_composition=lambda: callback_calls.append("fenced"),
        )
        self.assertEqual(answer.state, "full")
        self.assertEqual(source.calls, ["metric:operating_revenue:SSI:2023", "metric:operating_revenue:SSI:2024"])
        self.assertEqual(composer.calls, 1)
        self.assertEqual(callback_calls, ["fenced"])
        metadata = answer.routing_metadata["complex_chat"]
        self.assertEqual(metadata["source_call_count"], 2)
        self.assertEqual(metadata["model_calls"], 1)
        self.assertFalse(metadata["semantic_quality_evaluated"])
        self.assertEqual(len(answer.evidence), 3)  # two source receipts and one derived calculation
        self.assertTrue(revalidate_answer(answer, AUTH, authority, now=NOW))

    def test_stale_source_grant_stops_before_composer_and_worker_callback(self):
        authority = FakeAuthority(expires=NOW - timedelta(seconds=1))
        executor, _, _, composer = executor_with_comparison(authority=authority)
        callback_calls = []
        answer = executor.execute(
            comparison_request(), AUTH, clock=lambda: NOW,
            before_composition=lambda: callback_calls.append("should-not-run"),
        )
        self.assertNotEqual(answer.state, "full")
        self.assertEqual(composer.calls, 0)
        self.assertEqual(callback_calls, [])
        self.assertTrue(any(g["reason_code"] == "source_rights_changed" for g in answer.routing_metadata["complex_chat"]["gaps"]))

    def test_authorization_epoch_drift_at_composition_boundary_drops_sources(self):
        authority = FakeAuthority(drift_after=2)
        executor, _, _, composer = executor_with_comparison(authority=authority)
        callback_calls = []
        answer = executor.execute(
            comparison_request(), AUTH, clock=lambda: NOW,
            before_composition=lambda: callback_calls.append("should-not-run"),
        )
        self.assertEqual(composer.calls, 0)
        self.assertEqual(callback_calls, [])
        self.assertNotEqual(answer.state, "full")
        self.assertTrue(any(g["reason_code"] == "source_rights_changed" for g in answer.routing_metadata["complex_chat"]["gaps"]))

    def test_external_processing_denial_never_calls_model_or_worker_effect_callback(self):
        authority = FakeAuthority(external=False)
        executor, _, _, composer = executor_with_comparison(authority=authority)
        callback_calls = []
        answer = executor.execute(
            comparison_request(), AUTH, clock=lambda: NOW,
            before_composition=lambda: callback_calls.append("called"),
        )
        self.assertEqual(composer.calls, 0)
        self.assertEqual(callback_calls, [])
        self.assertTrue(any(g["reason_code"] == "external_processing_forbidden" for g in answer.routing_metadata["complex_chat"]["gaps"]))

    def test_default_off_provider_preflight_does_not_cross_worker_dispatch_fence(self):
        transport = FakeTransport()
        composer = ProviderComposer(ProviderComposerConfig(), transport)
        executor, _, _, _ = executor_with_comparison(composer=composer)
        callback_calls = []
        answer = executor.execute(
            comparison_request(), AUTH, clock=lambda: NOW,
            before_composition=lambda: callback_calls.append("dispatched"),
        )
        metadata = answer.routing_metadata["complex_chat"]
        self.assertEqual(metadata["model_calls"], 0)
        self.assertFalse(metadata["model_call"]["called"])
        self.assertEqual(callback_calls, [])
        self.assertEqual(transport.count_calls, 0)
        self.assertEqual(transport.dispatch_calls, 0)

    def test_partial_source_coverage_cannot_produce_full_answer(self):
        executor, _, _, composer = executor_with_comparison(partial=True)
        answer = executor.execute(comparison_request(), AUTH, clock=lambda: NOW)
        self.assertEqual(composer.calls, 1)
        self.assertEqual(answer.state, "partial")
        self.assertTrue(any(g["reason_code"] == "source_partial" for g in answer.routing_metadata["complex_chat"]["gaps"]))
        self.assertNotIn("source_partial", answer.text)
        self.assertNotIn("metric:operating_revenue:SSI:2023", answer.text)
        self.assertNotIn("e:SSI:2023:100", answer.text)
        self.assertIn("Dữ liệu nguồn mới bao phủ một phần phạm vi.", answer.text)

    def test_claiming_only_one_period_cannot_mark_two_period_analysis_full(self):
        composer = OneSourceOnlyComposer()
        executor, _, _, _ = executor_with_comparison(composer=composer)
        answer = executor.execute(comparison_request(), AUTH, clock=lambda: NOW)
        self.assertEqual(answer.state, "partial")
        self.assertEqual(len(answer.claims), 1)
        self.assertEqual(answer.claims[0]["obligation_id"], "metric:operating_revenue:SSI:2023")

    def test_callback_denial_is_before_model_dispatch(self):
        executor, _, _, composer = executor_with_comparison()
        answer = executor.execute(
            comparison_request(), AUTH, clock=lambda: NOW, before_composition=lambda: False,
        )
        metadata = answer.routing_metadata["complex_chat"]
        self.assertEqual(answer.state, "failed")
        self.assertFalse(metadata["model_call"]["called"])
        self.assertEqual(metadata["model_calls"], 0)
        self.assertEqual(composer.calls, 0)

    def test_unknown_provider_outcome_is_retained_and_never_retried(self):
        composer = ClaimComposer(raises=True)
        executor, _, _, _ = executor_with_comparison(composer=composer)
        answer = executor.execute(comparison_request(), AUTH, clock=lambda: NOW)
        metadata = answer.routing_metadata["complex_chat"]
        self.assertEqual(answer.state, "review_required")
        self.assertEqual(composer.calls, 1)
        self.assertTrue(metadata["model_call"]["called"])
        self.assertEqual(metadata["model_call"]["status"], "dispatched_unknown")
        self.assertEqual(metadata["model_call"]["usage_status"], "unknown")
        self.assertEqual(metadata["model_calls"], 1)

    def test_unknown_usage_and_fixture_output_are_held(self):
        for composer in (ClaimComposer(usage_status="unknown"), ClaimComposer(fixture=True)):
            executor, _, _, _ = executor_with_comparison(composer=composer)
            answer = executor.execute(comparison_request(), AUTH, clock=lambda: NOW)
            self.assertEqual(answer.state, "review_required")
            self.assertTrue(answer.routing_metadata["complex_chat"]["model_call"]["called"])

    def test_unsupported_numeric_claim_is_removed_and_answer_is_not_marked_full(self):
        composer = InventingComposer()
        executor, _, _, _ = executor_with_comparison(composer=composer)
        answer = executor.execute(comparison_request(), AUTH, clock=lambda: NOW)
        self.assertEqual(composer.calls, 1)
        self.assertEqual(answer.claims, ())
        self.assertEqual(answer.state, "insufficient")
        self.assertTrue(any(g["reason_code"] == "composition_invalid" for g in answer.routing_metadata["complex_chat"]["gaps"]))

    def test_same_number_does_not_authorize_fabricated_source_cause(self):
        composer = SameNumberCauseComposer()
        executor, _, _, _ = executor_with_comparison(composer=composer)
        answer = executor.execute(comparison_request(), AUTH, clock=lambda: NOW)
        self.assertEqual(composer.calls, 1)
        self.assertEqual(answer.claims, ())
        self.assertEqual(answer.state, "insufficient")
        self.assertNotIn("gian lận", answer.text)
        self.assertNotIn("composition_invalid", answer.text)

    def test_same_number_does_not_authorize_fabricated_calculation_cause(self):
        composer = SameNumberCalculationCauseComposer()
        executor, _, _, _ = executor_with_comparison(composer=composer)
        answer = executor.execute(comparison_request(), AUTH, clock=lambda: NOW)
        self.assertEqual(composer.calls, 1)
        self.assertEqual(answer.claims, ())
        self.assertEqual(answer.state, "insufficient")
        self.assertNotIn("gian lận", answer.text)

    def test_model_limitations_without_claims_are_never_rendered(self):
        composer = LimitationsOnlyComposer()
        executor, _, _, _ = executor_with_comparison(composer=composer)
        answer = executor.execute(comparison_request(), AUTH, clock=lambda: NOW)
        self.assertEqual(composer.calls, 1)
        self.assertEqual(answer.claims, ())
        self.assertEqual(answer.state, "insufficient")
        self.assertNotIn("77%", answer.text)
        self.assertNotIn("gian lận", answer.text)

    def test_interpretation_is_clearly_conditional_without_quality_evaluation(self):
        composer = InterpretationComposer()
        executor, _, _, _ = executor_with_comparison(composer=composer)
        answer = executor.execute(comparison_request(), AUTH, clock=lambda: NOW)
        metadata = answer.routing_metadata["complex_chat"]
        self.assertEqual(answer.state, "conditional")
        self.assertFalse(metadata["semantic_quality_evaluated"])
        self.assertEqual(metadata["semantic_status"], "conditional_unverified")
        self.assertIn("chưa qua đánh giá chất lượng", answer.text)

    def test_history_revalidation_fails_after_rights_epoch_changes(self):
        executor, _, authority, _ = executor_with_comparison()
        answer = executor.execute(comparison_request(), AUTH, clock=lambda: NOW)
        changed = FakeAuthority(epoch="source-2")
        self.assertFalse(revalidate_answer(answer, AUTH, changed, now=NOW))
        self.assertTrue(revalidate_answer(answer, AUTH, authority, now=NOW))

    def test_evidence_free_clarify_and_out_of_scope_templates_need_no_authority(self):
        executor, _, _, composer = executor_with_comparison()
        clarification = executor.execute(
            TurnRequest(text="Phân tích tăng trưởng doanh thu năm 2024", idempotency_key="clarify"),
            AUTH, clock=lambda: NOW,
        )
        out_of_scope = executor.execute(
            TurnRequest(text="Dự báo giá mục tiêu SSI", idempotency_key="out-of-scope"),
            AUTH, clock=lambda: NOW,
        )
        self.assertEqual(clarification.state, "clarify")
        self.assertEqual(clarification.routing_metadata["complex_chat"]["evidence_free_template"], "clarification")
        self.assertEqual(out_of_scope.state, "out_of_scope")
        self.assertEqual(out_of_scope.routing_metadata["complex_chat"]["evidence_free_template"], "out_of_scope")
        for answer in (clarification, out_of_scope):
            self.assertEqual(answer.claims, ())
            self.assertEqual(answer.evidence, ())
            self.assertFalse(answer.routing_metadata["complex_chat"]["model_call"]["called"])
            self.assertTrue(revalidate_answer(answer, AUTH, None, now=NOW))
        self.assertEqual(composer.calls, 0)

    def test_iso_observation_date_clarification_is_storable_and_never_calls_ports(self):
        executor, source, _, composer = executor_with_comparison()
        for observation_date in ("2024-12-31", "2024-03-31"):
            with self.subTest(observation_date=observation_date):
                answer = executor.execute(
                    TurnRequest(
                        text=f"Phân tích sâu doanh thu SSI tại {observation_date}",
                        idempotency_key=f"observation-date-{observation_date}",
                    ),
                    AUTH, clock=lambda: NOW,
                )
                self.assertEqual(answer.state, "clarify")
                self.assertEqual(answer.text,
                                 "Vui lòng nêu kỳ báo cáo theo năm hoặc quý; ngày quan sát cụ thể chưa được hỗ trợ.")
                self.assertEqual(answer.routing_metadata["complex_chat"]["obligations"], [])
                self.assertEqual(answer.routing_metadata["complex_chat"]["source_call_count"], 0)
                self.assertFalse(answer.routing_metadata["complex_chat"]["model_call"]["called"])
                self.assertTrue(revalidate_answer(answer, AUTH, None, now=NOW))
        self.assertEqual(source.calls, [])
        self.assertEqual(composer.calls, 0)

    def test_all_source_gaps_return_safe_storable_template_without_model_call(self):
        plan = build_plan(comparison_request())
        source_batches = {
            item.obligation_id: SourceBatch(
                obligation_id=item.obligation_id, coverage="none", complete_set=True,
            )
            for item in plan.obligations if item.kind in {"metric", "document", "relationship"}
        }
        source = FakeSource(source_batches)
        composer = ClaimComposer()
        executor = ComplexChatExecutor(source_port=source, source_authority=None, composer=composer)
        answer = executor.execute(comparison_request(), AUTH, clock=lambda: NOW)
        metadata = answer.routing_metadata["complex_chat"]
        self.assertEqual(answer.state, "insufficient")
        self.assertEqual(answer.text, "Chưa đủ bằng chứng có quyền để tổng hợp câu trả lời.")
        self.assertEqual(answer.claims, ())
        self.assertEqual(answer.evidence, ())
        self.assertEqual(metadata["evidence_free_template"], "all_source_gaps")
        self.assertEqual(metadata["model_calls"], 0)
        self.assertFalse(metadata["model_call"]["called"])
        self.assertEqual(answer.degradation, "no_eligible_coverage")
        self.assertEqual(composer.calls, 0)
        self.assertTrue(revalidate_answer(answer, AUTH, None, now=NOW))

    def test_evidence_free_templates_reject_claims_changed_text_and_forged_dispatch(self):
        plan = build_plan(comparison_request())
        source = FakeSource({
            item.obligation_id: SourceBatch(
                obligation_id=item.obligation_id, coverage="none", complete_set=True,
            )
            for item in plan.obligations if item.kind in {"metric", "document", "relationship"}
        })
        answer = ComplexChatExecutor(
            source_port=source, source_authority=None, composer=ClaimComposer(),
        ).execute(comparison_request(), AUTH, clock=lambda: NOW)
        self.assertIsNotNone(answer)
        self.assertFalse(revalidate_answer(replace(answer, text="SSI tăng trưởng 10%."), AUTH, None, now=NOW))
        self.assertFalse(revalidate_answer(replace(answer, claims=({"claim_id": "invented"},)), AUTH, None, now=NOW))
        forged_route = dict(answer.routing_metadata)
        forged_metadata = dict(forged_route["complex_chat"])
        forged_metadata["model_call"] = {**forged_metadata["model_call"], "called": True}
        forged_route["complex_chat"] = forged_metadata
        self.assertFalse(revalidate_answer(replace(answer, routing_metadata=forged_route), AUTH, None, now=NOW))
        missing_gap_route = dict(answer.routing_metadata)
        missing_gap_metadata = dict(missing_gap_route["complex_chat"])
        missing_gap_metadata["gaps"] = missing_gap_metadata["gaps"][:-1]
        missing_gap_route["complex_chat"] = missing_gap_metadata
        self.assertFalse(revalidate_answer(replace(answer, routing_metadata=missing_gap_route), AUTH, None, now=NOW))

    def test_partial_answer_with_source_receipts_still_requires_each_fresh_grant(self):
        executor, _, _, _ = executor_with_comparison(partial=True)
        answer = executor.execute(comparison_request(), AUTH, clock=lambda: NOW)
        self.assertEqual(answer.state, "partial")
        source_receipts = [
            item for item in answer.evidence
            if not (isinstance(item.metadata, dict) and item.metadata.get("complex_derived") is True)
        ]
        self.assertEqual(len(source_receipts), 2)
        self.assertFalse(revalidate_answer(answer, AUTH, None, now=NOW))
        current = FakeAuthority()
        self.assertTrue(revalidate_answer(answer, AUTH, current, now=NOW))
        self.assertEqual(current.calls, len(source_receipts))
        changed = FakeAuthority(epoch="source-revoked")
        self.assertFalse(revalidate_answer(answer, AUTH, changed, now=NOW))


if __name__ == "__main__":
    unittest.main()
