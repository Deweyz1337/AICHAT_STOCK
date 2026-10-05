from django.test import SimpleTestCase

from ai_chat.application.source_comparison import (
    compare_sources,
    requires_source_preference,
    source_comparison_requested,
    source_identity,
    source_observations,
    required_source_count,
)
from ai_chat.application.request_normalization import normalize_obligations
from ai_chat.domain.contracts import AnswerRequirements, EvidenceReceipt
from ai_chat.domain.contracts import Obligation, TurnRequest


class SourceComparisonTests(SimpleTestCase):
    @staticmethod
    def receipt(
        evidence_id,
        *,
        primary=None,
        version="ingest-v1",
        source_uri=None,
        cell="cell-1",
        source_type="document_chunk",
        source_authority=None,
        value="100",
    ):
        metadata = {
            "ticker": "DGW",
            "metric": "net_revenue",
            "period": "FY",
            "period_end": "2025-12-31",
            "scope": "consolidated",
            "unit": "VND",
            "value": value,
            "document_version_id": version,
            "cell_id": cell,
        }
        if primary:
            metadata["primary_source_ref"] = primary
        if source_uri:
            metadata["source_uri"] = source_uri
        if source_authority:
            metadata["source_authority"] = source_authority
        return EvidenceReceipt(
            evidence_id,
            source_type,
            source_uri or "structured-source",
            "DGW net_revenue FY 2025",
            metadata,
        )

    @staticmethod
    def claim(*evidence_ids, value="100"):
        return {
            "ticker": "DGW",
            "metric": "net_revenue",
            "period": "FY",
            "period_end": "2025-12-31",
            "scope": "consolidated",
            "unit": "VND",
            "value": value,
            "evidence_ids": list(evidence_ids),
        }

    def test_primary_publication_identity_collapses_pages_and_ingestion_versions(self):
        first = self.receipt(
            "e1",
            primary="https://issuer.example/reports/2025.pdf#page=10",
            version="ingest-a",
            cell="A10",
        )
        second = self.receipt(
            "e2",
            primary="https://ISSUER.example/reports/2025.pdf?page=22",
            version="ingest-b",
            cell="B22",
        )

        left = source_identity(first)
        right = source_identity(second)

        self.assertEqual(left.key, right.key)
        self.assertTrue(left.independence_known)
        self.assertEqual(left.kind, "primary")

    def test_version_ids_and_receipt_ids_alone_are_not_independent_sources(self):
        first = self.receipt("e1", version="ingest-a", cell=None)
        second = self.receipt("e2", version="ingest-b", cell=None)
        claims = (self.claim("e1"), self.claim("e2"))
        observations = source_observations(claims, (first, second))

        result = compare_sources(observations)

        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.independent_source_count, 0)
        self.assertEqual(result.reason_code, "source_comparison_independence_unknown")

    def test_projection_uris_do_not_count_without_primary_publication_identity(self):
        first = self.receipt(
            "r1",
            version="projection-a",
            source_uri="knowledge://mirror/a",
            source_authority="published_r2_typed_cell_projection",
        )
        second = self.receipt(
            "r2",
            version="projection-b",
            source_uri="knowledge://mirror/b",
            source_authority="published_r2_typed_cell_projection",
        )
        result = compare_sources(
            source_observations(
                (self.claim("r1"), self.claim("r2")),
                (first, second),
            )
        )

        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.independent_source_count, 0)
        self.assertTrue(all(item.identity.kind == "projection" for item in result.observations))

    def test_two_distinct_primary_publications_with_same_value_agree(self):
        first = self.receipt(
            "a",
            primary="publication://issuer/2025/annual",
            version="sha256:" + "a" * 64,
        )
        second = self.receipt(
            "b",
            primary="publication://exchange/2025/annual",
            version="sha256:" + "b" * 64,
        )
        result = compare_sources(
            source_observations(
                (self.claim("a", "b"),),
                (first, second),
            )
        )

        self.assertEqual(result.status, "agree")
        self.assertTrue(result.independent)
        self.assertEqual(result.independent_source_count, 2)
        self.assertEqual(len(result.duplicate_observations), 0)

    def test_verified_content_hash_keeps_different_primary_refs_as_one_source(self):
        content_hash = "sha256:" + "c" * 64
        first = self.receipt(
            "a",
            primary="publication://issuer/2025/annual",
            version=content_hash,
            source_uri="https://issuer.example/annual-2025.pdf",
        )
        second = self.receipt(
            "b",
            primary="publication://exchange/mirror/2025/annual",
            version=content_hash,
            source_uri="https://exchange.example/archive/annual-2025.pdf",
        )

        result = compare_sources(
            source_observations(
                (self.claim("a"), self.claim("b")),
                (first, second),
            )
        )

        self.assertEqual(result.status, "duplicate")
        self.assertEqual(result.independent_source_count, 1)
        self.assertEqual(result.reason_code, "source_comparison_duplicate_source")

    def test_publication_path_case_is_preserved_when_provenance_is_distinct(self):
        first = self.receipt(
            "a",
            source_uri="https://issuer.example/reports/Annual-2025.pdf",
            version="sha256:" + "a" * 64,
        )
        second = self.receipt(
            "b",
            source_uri="https://issuer.example/reports/annual-2025.pdf",
            version="sha256:" + "b" * 64,
        )

        left = source_identity(first)
        right = source_identity(second)
        result = compare_sources(
            source_observations(
                (self.claim("a"), self.claim("b")),
                (first, second),
            )
        )

        self.assertNotEqual(left.key, right.key)
        self.assertEqual(result.status, "agree")
        self.assertEqual(result.independent_source_count, 2)

    def test_distinct_primary_publications_with_different_values_conflict(self):
        first = self.receipt(
            "a",
            primary="publication://issuer/2025/annual",
            version="sha256:" + "a" * 64,
            value="100",
        )
        second = self.receipt(
            "b",
            primary="publication://exchange/2025/annual",
            version="sha256:" + "b" * 64,
            value="101",
        )
        result = compare_sources(
            source_observations(
                (self.claim("a", "b", value="100"),),
                (first, second),
            )
        )

        self.assertEqual(result.status, "conflict")
        self.assertTrue(result.independent)
        self.assertEqual(
            {item.evidence_id for item in result.conflicting_observations},
            {"a", "b"},
        )

    def test_one_claim_cannot_clone_its_value_into_a_second_receipt(self):
        first = self.receipt(
            "a",
            primary="publication://issuer/2025/annual",
            version="sha256:" + "a" * 64,
            value="100",
        )
        second = self.receipt(
            "b",
            primary="publication://exchange/2025/annual",
            version="sha256:" + "b" * 64,
            value="101",
        )
        observations = source_observations(
            (self.claim("a", "b", value="100"),),
            (first, second),
        )

        self.assertEqual([item.value for item in observations], ["100", "101"])
        self.assertEqual(compare_sources(observations).status, "conflict")

    def test_same_content_hash_collapses_mirror_uris_to_one_source(self):
        content_hash = "sha256:" + "c" * 64
        first = self.receipt(
            "a",
            version=content_hash,
            source_uri="https://issuer.example/reports/2025.pdf",
        )
        second = self.receipt(
            "b",
            version=content_hash,
            source_uri="https://mirror.example/reports/2025.pdf",
        )

        result = compare_sources(
            source_observations(
                (self.claim("a", "b"),),
                (first, second),
            )
        )

        self.assertEqual(result.status, "duplicate")
        self.assertEqual(result.independent_source_count, 1)

    def test_same_primary_publication_is_duplicate_even_with_different_receipt_ids(self):
        first = self.receipt(
            "a",
            primary="publication://issuer/2025/annual",
            version="ingest-a",
            cell="A10",
        )
        second = self.receipt(
            "b",
            primary="publication://issuer/2025/annual",
            version="ingest-b",
            cell="B11",
        )
        result = compare_sources(
            source_observations(
                (self.claim("a", "b"),),
                (first, second),
            )
        )

        self.assertEqual(result.status, "duplicate")
        self.assertEqual(result.independent_source_count, 1)
        self.assertEqual([item.evidence_id for item in result.duplicate_observations], ["b"])

    def test_missing_provenance_stays_unknown_even_when_values_match(self):
        first = self.receipt("a", version=None, cell=None)
        second = self.receipt("b", version=None, cell=None)
        result = compare_sources(
            source_observations(
                (self.claim("a", "b"),),
                (first, second),
            )
        )

        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.independent_source_count, 0)
        self.assertEqual(result.reason_code, "source_comparison_independence_unknown")

    def test_unknown_or_mismatched_unit_cannot_be_presented_as_agreement(self):
        first = self.receipt("a", primary="publication://issuer/2025/annual")
        second = self.receipt("b", primary="publication://exchange/2025/annual")
        second = EvidenceReceipt(
            second.evidence_id,
            second.source_type,
            second.source_ref,
            second.claim_scope,
            {**second.metadata, "unit": None},
        )

        result = compare_sources(
            source_observations(
                (self.claim("a", "b"),),
                (first, second),
            )
        )

        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.reason_code, "source_comparison_observation_incomplete")

    def test_ungrounded_claim_is_not_counted_as_a_source_observation(self):
        receipt = self.receipt("grounded", primary="publication://issuer/2025/annual")
        observations = source_observations(
            (self.claim("grounded"), self.claim("missing")),
            (receipt,),
        )

        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0].evidence_id, "grounded")

    def test_reference_wording_does_not_imply_source_comparison(self):
        self.assertFalse(source_comparison_requested("Số liệu tham khảo của DGW năm 2025"))
        self.assertFalse(requires_source_preference("Số liệu tham khảo của DGW năm 2025"))
        self.assertFalse(source_comparison_requested("So sánh doanh thu DGW năm 2024 và 2025"))
        self.assertFalse(source_comparison_requested("Đối chiếu doanh thu DGW năm 2024 và 2025"))
        self.assertFalse(source_comparison_requested("Ghi rõ các nguồn đã dùng"))
        self.assertFalse(source_comparison_requested("Trích nguồn từ các tài liệu liên quan"))

    def test_explicit_cross_source_language_is_detected_without_implying_preference(self):
        text = "Cho biết doanh thu theo hai nguồn đã đối chiếu và ghi là số liệu tham khảo."

        self.assertTrue(source_comparison_requested(text))
        self.assertFalse(requires_source_preference(text))
        self.assertTrue(source_comparison_requested("Đối chiếu giữa hai tài liệu"))

    def test_preference_is_detected_only_when_requested(self):
        self.assertTrue(requires_source_preference("Nguồn nào nên được ưu tiên khi có chênh lệch?"))
        self.assertTrue(source_comparison_requested("Nguồn nào nên được ưu tiên khi có chênh lệch?"))
        self.assertFalse(requires_source_preference("Theo hai nguồn đã đối chiếu"))

    def test_explicit_source_count_is_preserved_and_not_inferred(self):
        self.assertEqual(required_source_count("đối chiếu giữa ba nguồn"), 3)
        self.assertEqual(required_source_count("cross-check 4 documents"), 4)
        self.assertIsNone(required_source_count("đối chiếu doanh thu 2024 và 2025"))
        self.assertTrue(source_comparison_requested("đối chiếu giữa ba nguồn"))

        first = self.receipt(
            "a",
            primary="publication://issuer/2025/annual",
            version="sha256:" + "a" * 64,
            value="100",
        )
        second = self.receipt(
            "b",
            primary="publication://exchange/2025/annual",
            version="sha256:" + "b" * 64,
            value="100",
        )
        result = compare_sources(
            source_observations(
                (self.claim("a"), self.claim("b")),
                (first, second),
            ),
            require_independent=required_source_count("đối chiếu giữa ba nguồn") or 2,
        )

        self.assertEqual(result.status, "unknown")
        self.assertEqual(result.independent_source_count, 2)
        self.assertEqual(result.required_independent_sources, 3)

    def test_normalization_maps_explicit_source_relation_but_not_reference_wording(self):
        source_request = TurnRequest(
            "Doanh thu thuần DGW năm 2025 theo hai nguồn đã đối chiếu",
            "normalize-source",
            ticker="DGW",
        )
        reference_request = TurnRequest(
            "Doanh thu thuần DGW năm 2025 là số liệu tham khảo",
            "normalize-reference",
            ticker="DGW",
        )
        source_item = Obligation(
            "metric",
            "structured_fact",
            ("DGW",),
            concept_id="net_revenue",
            operation="lookup",
            query_text=source_request.text,
        )
        reference_item = Obligation(
            "metric",
            "structured_fact",
            ("DGW",),
            concept_id="net_revenue",
            operation="lookup",
            query_text=reference_request.text,
        )

        source_normalized = normalize_obligations(source_request, (source_item,))
        reference_normalized = normalize_obligations(reference_request, (reference_item,))

        source_metric = next(item for item in source_normalized if item.obligation_id == "metric")
        reference_metric = next(item for item in reference_normalized if item.obligation_id == "metric")
        self.assertEqual(source_metric.operation, "source_arbitration")
        self.assertEqual(source_metric.requirements.operation, "source_arbitration")
        self.assertEqual(reference_metric.operation, "lookup")
        self.assertEqual(reference_metric.requirements.operation, "lookup")

    def test_numeric_period_comparison_is_not_reclassified_as_source_arbitration(self):
        request = TurnRequest(
            "Đối chiếu doanh thu DGW năm 2024 và 2025",
            "normalize-period-comparison",
            ticker="DGW",
        )
        item = Obligation(
            "metric",
            "comparison",
            ("DGW",),
            concept_id="net_revenue",
            operation="comparison",
            query_text=request.text,
        )

        normalized = normalize_obligations(request, (item,))

        metric = next(item for item in normalized if item.obligation_id == "metric")
        self.assertEqual(metric.requirements.operation, "comparison")
        self.assertNotEqual(metric.requirements.operation, "source_arbitration")

    def test_canonical_bridge_builds_source_operands_without_numeric_period_comparison(self):
        from ai_chat.infrastructure.canonical_retrieval import canonical_table_plan
        from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
        from ai_knowledge.application.typed_query import AnswerShape, FinancialOperation

        requirements = AnswerRequirements(
            metric_keys=("net_revenue",),
            operation="source_arbitration",
            requested_period=None,
            requested_scope="consolidated",
        )
        plan = canonical_table_plan(
            FinancialQueryPlannerV2(),
            "Doanh thu thuần DGW năm 2025 theo hai nguồn đã đối chiếu",
            ticker="DGW",
            locale="vi",
            requirements=requirements,
            periods=("2025-12-31",),
        )

        self.assertEqual(plan.operation, FinancialOperation.MULTI_TABLE_COMPOSITION)
        self.assertEqual(plan.answer_shape, AnswerShape.COMPOSITION)
        self.assertEqual(len(plan.operands), 1)
        self.assertEqual(plan.operands[0].periods, ("2025-12-31",))
