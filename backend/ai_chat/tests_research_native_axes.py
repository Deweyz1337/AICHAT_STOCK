"""Pure native-axis and colon-qualified source boundary acceptance cases.

Every source row below is synthetic in-memory test data. No warehouse, provider,
project configuration, or external source is opened by this module.
"""

from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import unittest

from ai_chat.application.research.preparation import render_preparation
from ai_chat.application.research.preparation_catalog import requirements_for_preparation
from ai_chat.domain.research_contracts import ResearchContractError, ResearchRequest, canonical_request_hash
from ai_chat.domain.research_evidence import (
    AcceptedEvidence,
    CandidateObservation,
    ResearchEvidenceReference,
    ResearchEvidenceRequirement,
    ResearchSourceGrant,
)
from ai_chat.domain.research_execution import ResearchAuthority
from ai_chat.domain.research_preparation import ResearchPreparationSnapshot
from ai_chat.domain.research_preparation_request import (
    ResearchPreparationRequest,
    canonical_preparation_request_hash,
)
from ai_chat.infrastructure.research_sources import (
    GovernedResearchSourceAdapter,
    ResearchSourcePolicy,
)


NOW = datetime(2026, 10, 8, 8, 0, tzinfo=timezone.utc)
EXPIRES = NOW + timedelta(hours=24)
POLICY_HASH = "a" * 64
SOURCE_HASH = "c" * 64
CORPUS = "synthetic-r4-corpus"
PRINCIPAL = "synthetic-owner"


def preparation_request(entities=("urn:SSI", "urn:SSI:child")):
    return ResearchPreparationRequest(
        request_id="axes-request",
        idempotency_key="axes-key",
        objective_ids=("net_revenue", "total_assets"),
        entity_ids=tuple(entities),
        as_of=date(2026, 10, 8),
        period_start=date(2025, 1, 1),
        period_end=date(2025, 12, 31),
    )


def synthetic_accepted(requirement, index):
    """Build a render-only synthetic admission bound to one exact root."""
    source_id = f"synthetic-document-{index}"
    source_version = "synthetic-version-1"
    reference = ResearchEvidenceReference(
        evidence_id=f"synthetic-evidence-{index}",
        obligation_id=requirement.obligation_id,
        entity_id=requirement.entity_id,
        source_kind="document" if requirement.obligation_id.startswith("excerpt:") else "structured",
        source_id=source_id,
        source_version=source_version,
        source_hash=SOURCE_HASH,
        locator=f"synthetic-cell-{index}",
        period_start=requirement.period_start,
        period_end=requirement.period_end,
        period_kind=requirement.period_kind,
        known_as_of=date(2026, 3, 27),
        scope=requirement.scope,
        unit=requirement.unit,
        coverage="exact",
    )
    observation = CandidateObservation(
        reference,
        f"Synthetic evidence for {requirement.obligation_id}",
        Decimal("1000") if requirement.obligation_id.startswith("metric:") else None,
    )
    grant = ResearchSourceGrant(
        tenant_id=f"user:{PRINCIPAL}",
        principal_id=PRINCIPAL,
        source_id=source_id,
        source_version=source_version,
        source_hash=SOURCE_HASH,
        authorization_epoch=0,
        policy_epoch=0,
        source_epoch=1,
        valid_until=EXPIRES,
        published=True,
        revoked=False,
        access=True,
        process=True,
        persist=True,
        raw_display=True,
        derived_display=True,
        fixture=False,
    )
    return AcceptedEvidence(observation, grant, NOW)


def snapshot_for(request, accepted_roots=()):
    requirements = requirements_for_preparation(request)
    accepted_roots = set(accepted_roots)
    evidence = tuple(
        synthetic_accepted(item, index)
        for index, item in enumerate(requirements, start=1)
        if item.obligation_id in accepted_roots
    )
    covered = {item.observation.reference.obligation_id for item in evidence}
    missing = tuple(item.obligation_id for item in requirements if item.obligation_id not in covered)
    return ResearchPreparationSnapshot(
        preparation_id="11111111-1111-4111-8111-111111111111",
        request=request,
        request_hash=canonical_preparation_request_hash(request),
        source_policy_hash=POLICY_HASH,
        prepared_at=NOW,
        expires_at=EXPIRES,
        requirements=requirements,
        evidence=evidence,
        missing_obligations=missing,
    )


class MemoryWarehouse:
    def __init__(self, rows=()):
        self.data = [deepcopy(row) for row in rows]
        self.calls = []

    def rows(self, **kwargs):
        self.calls.append(kwargs)
        return tuple(deepcopy(self.data))


def source_policy():
    return ResearchSourcePolicy(
        CORPUS,
        (("synthetic-source-v1", SOURCE_HASH),),
        (PRINCIPAL,),
        external_processing=False,
    )


def authority(principal=PRINCIPAL):
    return ResearchAuthority(f"user:{principal}", principal, 0, 0, True)


def synthetic_source_row(entity, metric):
    instant = metric == "total_assets"
    period_end = date(2025, 12, 31)
    row_label = "Tổng tài sản" if instant else "Doanh thu thuần"
    column_label = "Cuối năm nay" if instant else "Năm nay"
    raw = f"| Khoản mục | {column_label} |\n|---|---|\n| {row_label} | 1000 |"
    cell = {
        "cell_id": "synthetic-cell-1",
        "role": "data",
        "status": "numeric",
        "unit": "VND",
        "period": period_end.isoformat(),
        "normalized_value": "1000",
        "column_path": [column_label],
        "row_path": [row_label],
        "position": "closing" if instant else "flow",
        "raw_value": "1000",
        "row_index": 2,
        "column_index": 1,
    }
    content_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return {
        "projection_id": 1,
        "metric_key": metric,
        "value": Decimal("1000"),
        "unit": "VND",
        "fact_period": period_end,
        "fact_consolidated": True,
        "projection_sha256": SOURCE_HASH,
        "cell_id": "synthetic-cell-1",
        "chunk_id": "synthetic-chunk-1",
        "column_label": column_label,
        "row_label": row_label,
        "table_id": "synthetic-table-1",
        "content": raw,
        "content_sha256": content_hash,
        "chunk_metadata": {
            "table_contract": {"raw_markdown": raw},
            "typed_table_contract_v2": {"table_id": "synthetic-table-1", "cells": [cell]},
        },
        "page_start": 1,
        "page_end": 1,
        "searchable": True,
        "document_id": "synthetic-document-1",
        "ticker": entity,
        "document_period": period_end,
        "report_type": "annual_audited_financial_statement",
        "consolidated": True,
        "tenant_key": "public",
        "corpus_id": CORPUS,
        "version_id": "synthetic-source-v1",
        "source_sha256": SOURCE_HASH,
        "source_uri": "https://synthetic.invalid/annual-report.md",
        "source_metadata": {"official_published_at": "2026-03-27"},
        "lifecycle": "published",
        "is_active": True,
        "mechanical_acceptance": "accepted",
        "retrieval_acceptance": "accepted",
        "answer_acceptance": "accepted",
        "source_document_verified": True,
    }


class NativePreparationAxisTests(unittest.TestCase):
    def test_compiler_keeps_zero_one_and_multiple_colon_entity_ids_whole(self):
        cases = ("SSI", "urn:SSI", "urn:provider:SSI:class:A")
        for entity in cases:
            with self.subTest(entity=entity):
                request = preparation_request((entity,))
                requirements = requirements_for_preparation(request)
                self.assertEqual(len(requirements), 4)
                self.assertEqual({item.entity_id for item in requirements}, {entity})
                self.assertEqual(
                    {item.obligation_id for item in requirements},
                    {
                        f"metric:{entity}:net_revenue",
                        f"excerpt:{entity}:net_revenue",
                        f"metric:{entity}:total_assets",
                        f"excerpt:{entity}:total_assets",
                    },
                )
                self.assertEqual(
                    {item.period_kind for item in requirements if "net_revenue" in item.obligation_id},
                    {"year"},
                )
                self.assertEqual(
                    {item.period_kind for item in requirements if "total_assets" in item.obligation_id},
                    {"instant"},
                )

    def test_empty_partial_and_full_rendering_preserves_entity_and_missing_root_kind(self):
        request = preparation_request()
        requirements = requirements_for_preparation(request)
        empty_text = render_preparation(snapshot_for(request))
        for entity in request.entity_ids:
            for label in ("Doanh thu thuần", "Tổng tài sản"):
                self.assertIn(f"{label} · {entity}", empty_text)
                line = next(line for line in empty_text.splitlines() if f"{label} · {entity}" in line)
                self.assertIn("giá trị", line)
                self.assertIn("trích đoạn", line)
        self.assertIn("Chưa có bằng chứng", empty_text)

        metric_root = "metric:urn:SSI:net_revenue"
        partial_text = render_preparation(snapshot_for(request, (metric_root,)))
        partial_line = next(
            line for line in partial_text.splitlines()
            if "Doanh thu thuần · urn:SSI:" in line
        )
        self.assertIn("Có một phần bằng chứng", partial_text)
        self.assertIn("trích đoạn", partial_line)
        self.assertNotIn("giá trị", partial_line)
        self.assertIn("Doanh thu thuần · urn:SSI:child", partial_text)

        full_text = render_preparation(snapshot_for(request, (item.obligation_id for item in requirements)))
        self.assertIn("Đủ bằng chứng", full_text)
        for label in ("Doanh thu thuần", "Tổng tài sản"):
            for entity in request.entity_ids:
                with self.subTest(label=label, entity=entity):
                    self.assertIn(f"- {label} · {entity}: Đủ bằng chứng", full_text)
        self.assertNotIn("Chưa có bằng chứng đạt yêu cầu:", full_text)

    def test_v1_rendered_bytes_remain_frozen(self):
        request = ResearchRequest(
            request_id="v1-render-request",
            idempotency_key="v1-render-key",
            question="Summarize the reported revenue for the selected period.",
            entity_ids=("VCB",),
            as_of=date(2026, 10, 5),
            period_start=date(2025, 1, 1),
            period_end=date(2025, 12, 31),
        )
        requirement = ResearchEvidenceRequirement(
            "metric:VCB:net_revenue", "VCB", request.period_start, request.period_end,
            "year", "consolidated", "VND",
        )
        frozen = ResearchPreparationSnapshot(
            preparation_id="22222222-2222-4222-8222-222222222222",
            request=request,
            request_hash=canonical_request_hash(request),
            source_policy_hash=POLICY_HASH,
            prepared_at=datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc),
            expires_at=datetime(2026, 10, 6, 12, 0, tzinfo=timezone.utc),
            requirements=(requirement,),
            evidence=(),
            missing_obligations=(requirement.obligation_id,),
        )
        expected = "\n".join((
            "Bộ nguồn đã kiểm tra — chưa tạo báo cáo bằng mô hình",
            "Câu hỏi: Summarize the reported revenue for the selected period.",
            "Ngày giới hạn dữ liệu: 2026-10-05",
            "Thời điểm chuẩn bị: 2026-10-05T12:00:00+00:00",
            "Số lần gọi mô hình: 0. Phạm vi kiểm tra chỉ gồm các ô và trích đoạn yêu cầu.",
            "",
            "Chưa có bằng chứng đạt yêu cầu cho:",
            "metric:VCB:net_revenue",
            "",
            "Đây là bộ nguồn để kiểm tra và tiếp tục xử lý; không phải kết luận nghiên cứu.",
            "Không chứng nhận toàn bộ báo cáo, nguồn hiện tại hoặc triển vọng đầu tư.",
        ))
        self.assertEqual(render_preparation(frozen).encode("utf-8"), expected.encode("utf-8"))


class NativeSourceColonBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.policy = source_policy()
        self.owner = authority()

    @staticmethod
    def requirement(kind, entity, suffix):
        obligation_id = f"{kind}:{entity}:{suffix}"
        catalog_requirement = next((item for item in requirements_for_preparation(
            preparation_request((entity,))) if item.obligation_id == obligation_id), None)
        if catalog_requirement is not None:
            return catalog_requirement
        return ResearchEvidenceRequirement(
            obligation_id, entity, date(2025, 1, 1), date(2025, 12, 31),
            "year", "consolidated", "VND",
        )

    def test_exact_full_entity_prefix_and_catalog_suffix_reach_fake_warehouse(self):
        for entity in ("urn:SSI", "urn:SSI:child"):
            for suffix in ("net_revenue", "total_assets"):
                for kind in ("metric", "excerpt"):
                    with self.subTest(entity=entity, suffix=suffix, kind=kind):
                        warehouse = MemoryWarehouse((synthetic_source_row(entity, suffix),))
                        adapter = GovernedResearchSourceAdapter(warehouse, self.policy)
                        requirement = self.requirement(kind, entity, suffix)
                        candidates = adapter.retrieve(requirement, request=preparation_request((entity,)),
                                                      authority=self.owner)
                        self.assertEqual(len(candidates), 1)
                        self.assertEqual(candidates[0].reference.obligation_id,
                                         f"{kind}:{entity}:{suffix}")
                        self.assertEqual(candidates[0].reference.entity_id, entity)
                        self.assertEqual(warehouse.calls, [{
                            "entity": entity,
                            "metric": suffix,
                            "period_end": requirement.period_end,
                            "corpus_id": CORPUS,
                        }])

    def test_mismatched_prefix_kind_and_unknown_or_extra_suffix_fail_before_rows(self):
        mismatched_entity = ResearchEvidenceRequirement(
            "metric:urn:SSI:net_revenue", "urn:SSI:child",
            date(2025, 1, 1), date(2025, 12, 31), "year", "consolidated", "VND",
        )
        malformed = (
            self.requirement("metric", "urn:SSI", "child:net_revenue"),
            mismatched_entity,
            self.requirement("other", "urn:SSI", "net_revenue"),
            self.requirement("metric", "urn:SSI", "unknown_metric"),
            self.requirement("metric", "urn:SSI", "net_revenue:total_assets"),
            self.requirement("excerpt", "urn:SSI:child", "unknown_objective"),
        )
        for requirement in malformed:
            with self.subTest(obligation_id=requirement.obligation_id, entity=requirement.entity_id):
                warehouse = MemoryWarehouse()
                adapter = GovernedResearchSourceAdapter(warehouse, self.policy)
                with self.assertRaises(ResearchContractError):
                    adapter._eligible(requirement, self.owner)
                self.assertEqual(warehouse.calls, [])

    def test_owner_corpus_hash_version_and_revoked_rights_rows_remain_denied(self):
        requirement = self.requirement("metric", "urn:SSI", "net_revenue")
        base = synthetic_source_row("urn:SSI", "net_revenue")
        cases = (
            ("wrong owner", authority("different-owner"), lambda row: None),
            ("wrong corpus", self.owner, lambda row: row.update(corpus_id="different-corpus")),
            ("wrong pinned hash", self.owner, lambda row: row.update(source_sha256="d" * 64)),
            ("unknown source version", self.owner, lambda row: row.update(version_id="other-version")),
            ("revoked rights", self.owner, lambda row: row["source_metadata"].update(rights_status="revoked")),
        )
        for label, owner, mutate in cases:
            with self.subTest(case=label):
                row = deepcopy(base)
                mutate(row)
                warehouse = MemoryWarehouse((row,))
                adapter = GovernedResearchSourceAdapter(warehouse, self.policy)
                self.assertEqual(adapter._eligible(requirement, owner), ())
                self.assertEqual(len(warehouse.calls), 1)


if __name__ == "__main__":
    unittest.main()
