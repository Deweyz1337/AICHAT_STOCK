from __future__ import annotations

import tempfile
import json
import hashlib
from datetime import date
from pathlib import Path

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from ai_knowledge.application.ingestion import (
    PAGE_TABLE_CHUNKER_VERSION,
    IngestionError,
    MarkdownIngestionService,
    build_chunks,
    is_answer_eligible,
    parse_financial_markdown,
)
from ai_knowledge.application.batch_ingestion import prepare_corpus_batch
from ai_knowledge.application.evaluation import (
    QueryEvaluation,
    ndcg,
    reciprocal_rank,
    summarize,
    unique_binary_relevance,
)
from ai_knowledge.application.hybrid import (
    HybridKnowledgeSearchService,
    HybridRetrievedChunk,
    HybridRetrievalResult,
    VectorPrimaryKnowledgeSearchService,
)
from ai_knowledge.application.candidates import (
    CandidateUnionBuilder,
    merge_retrieval_variants,
)
from ai_knowledge.application.passages import FinancialPassageBuilderV1
from ai_knowledge.application.query_policy import (
    FinancialStatementQueryPolicyV2,
    RetrievalRoute,
)
from ai_knowledge.application.reranking import NullReranker
from ai_knowledge.application.lexical_reranking import (
    prioritize_financial_note_details,
    prioritize_financial_table_families,
    rerank_financial_table_candidates,
)
from ai_knowledge.application.structure_prior import (
    FinancialStatementStructurePriorV1,
)
from ai_knowledge.application.note_tables import (
    classify_table_family,
    extract_financial_note_tables,
    segment_financial_note_table,
)
from ai_knowledge.application.table_evidence import verify_table_evidence
from ai_knowledge.application.cell_evidence import (
    CellValueStatus,
    extract_table_cell_evidence,
    parse_financial_cell_value,
)
from ai_knowledge.application.note_query_planner import (
    FinancialNoteQueryPlannerV1,
    NoteEvidenceObligation,
    NoteQueryIntent,
)
from ai_knowledge.application.cell_selection import (
    CellSelectionStatus,
    FinancialNoteCellSelectorV1,
)
from ai_knowledge.application.answering import FinancialNoteAnswerComposerV1
from ai_knowledge.application.reporting_profiles import (
    detect_financial_reporting_profile,
)
from ai_knowledge.application.evidence import (
    EvidenceGatedKnowledgeSearchService,
    EvidenceSufficiencyPolicy,
    EvidenceSufficiencyReason,
    EvidenceSufficiencyStatus,
    EvidenceVerifierStatus,
)
from ai_knowledge.application.citations import (
    ClaimVerificationReason,
    ClaimVerificationStatus,
    ExactExtractClaimVerifier,
    ExtractiveAnswerStatus,
    ExtractiveClaimDraft,
    ExtractiveClaimEvidenceService,
    ExtractiveDocumentAnswerService,
    ExtractiveCitation,
)
from ai_knowledge.application.source_links import (
    SafeCitationLocatorResolver,
    SourceAccessClass,
    SourceAccessContext,
    SourceLocatorReason,
    SourceLocatorStatus,
    SourcePublicationPolicy,
    SourcePublicationRecord,
    SourceRightsStatus,
)
from ai_knowledge.application.human_review import (
    Adjudication,
    HumanReviewCase,
    HumanReviewPolicy,
    HumanUsefulnessEvaluator,
    PairwiseAssessment,
    PairwisePreference,
    ReviewGateStatus,
    cohen_kappa,
    wilson_interval,
)
from ai_knowledge.application.coverage import (
    AnswerabilityReason,
    AnswerabilityStatus,
    CorpusCoveragePolicy,
    CoverageGatedKnowledgeSearchService,
    KnowledgeObligation,
    RetrievalRequest,
)
from ai_knowledge.application.ports import RetrievedChunk
from ai_knowledge.application.ports import RetrievalFilter
from ai_knowledge.domain.lifecycle import InvalidLifecycleTransition, require_transition
from ai_knowledge.infrastructure.filesystem import LocalFileSourceReader
from ai_knowledge.infrastructure.repository import (
    DjangoKnowledgeSearchRepository,
    lexical_query_terms,
)
from ai_knowledge.models import AcceptanceStatus, KnowledgeDocumentVersion, KnowledgeIngestionJob
from ai_knowledge.management.commands.evaluate_knowledge_retrieval import Command as RetrievalEvaluationCommand


def financial_markdown(*, revenue: str = "100") -> str:
    return f'''---
schema: "bctc-full-md/v1"
source_file: "ACB_BCTC_HN_2025_KT.pdf"
job_id: "fixture"
page_count: 2
language: "vi"
transcription: "full"
company_name: "Ngân hàng TMCP Á Châu"
ticker: "ACB"
tax_code: "0301452948"
report_title: "Báo cáo tài chính hợp nhất"
report_type: "annual_audited_financial_statement"
consolidated: true
period_label: "Năm 2025"
period_end: "2025-12-31"
---
# BÁO CÁO TÀI CHÍNH HỢP NHẤT

<!-- page: 1; source: page_001.png -->

## BẢNG CÂN ĐỐI KẾ TOÁN HỢP NHẤT

| Chỉ tiêu | 2025 |
|---|---:|
| Tổng tài sản | 1.000 |

<!-- page: 2; source: page_002.png -->

## BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT

| Chỉ tiêu | 2025 |
|---|---:|
| Doanh thu | {revenue} |
'''


class LifecycleTests(SimpleTestCase):
    def test_state_machine_allows_only_declared_transitions(self):
        require_transition("received", "validating")
        require_transition("staged", "superseded")
        with self.assertRaises(InvalidLifecycleTransition):
            require_transition("received", "published")


class CorpusBatchPlanTests(SimpleTestCase):
    filename = "ACB__2025-12-31__HN__ANNUAL_AUDITED.md"

    def build_corpus(
        self,
        root: Path,
        *,
        status: str = "review_required",
        supersedes_document_version_id: str | None = None,
    ) -> Path:
        source = root / self.filename
        source.write_text(financial_markdown(), encoding="utf-8")
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        manifest_dir = root / "manifest"
        manifest_dir.mkdir()
        row = {
            "document_version_id": f"sha256:{digest}",
            "output_file": self.filename,
            "package_path": self.filename,
            "packaged_document_hash": digest,
            "source_body_hash": digest,
            "status": status,
            "supersedes_document_version_id": supersedes_document_version_id,
        }
        (manifest_dir / "corpus_manifest.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
        (manifest_dir / "quarantine.jsonl").write_text("", encoding="utf-8")
        (manifest_dir / "validation_report.json").write_text(
            json.dumps({"status": "passed", "errors": 0, "counts": {"documents": 1}}),
            encoding="utf-8",
        )
        return source

    def test_review_required_is_skipped_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.build_corpus(root)
            plan = prepare_corpus_batch(root)
            self.assertEqual(len(plan.entries), 0)
            self.assertEqual(plan.skipped[0]["reason"], "review_required_not_allowed")

    def test_review_required_can_enter_mechanical_staging_only(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.build_corpus(root)
            plan = prepare_corpus_batch(root, allow_review_required=True)
            self.assertEqual(len(plan.entries), 1)
            self.assertFalse(plan.entries[0].retrieval_accepted)
            self.assertIsNone(plan.entries[0].supersedes_document_version_id)
            self.assertEqual(plan.as_dict()["summary"]["answer_accepted_count"], 0)

    def test_hash_change_after_validation_fails_preflight(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = self.build_corpus(root, status="accepted")
            source.write_text(source.read_text(encoding="utf-8") + "\nchanged", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "immutable hash mismatch"):
                prepare_corpus_batch(root)

    def test_manifest_supersedes_version_is_preserved_in_plan(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prior = "sha256:" + "a" * 64
            self.build_corpus(root, supersedes_document_version_id=prior)
            plan = prepare_corpus_batch(root, allow_review_required=True)
            self.assertEqual(plan.entries[0].supersedes_document_version_id, prior)

    def test_invalid_manifest_supersedes_version_fails_preflight(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.build_corpus(root, supersedes_document_version_id="sha256:not-a-hash")
            with self.assertRaisesRegex(ValueError, "invalid supersedes_document_version_id"):
                prepare_corpus_batch(root, allow_review_required=True)


class RetrievalEvaluationMetricTests(SimpleTestCase):
    def test_preview_context_is_version_scoped_not_ticker_scoped(self):
        payload = {"schema": "ai-knowledge-retrieval-benchmark-preview/v1"}
        judgment = {
            "benchmark_split": "holdout",
            "relevant_document_version_id": "sha256:" + "a" * 64,
            "filters": {
                "tenant_key": "public",
                "corpus_id": "full-corpus",
                "ticker": "ACB",
                "period_end": "2024-12-31",
                "report_type": "annual_audited_financial_statement",
                "consolidated": True,
            },
        }
        context = RetrievalEvaluationCommand._judgment_context(payload, judgment)
        self.assertEqual(context["version_id"], judgment["relevant_document_version_id"])
        self.assertEqual(context["period_end"], "2024-12-31")
        self.assertEqual(context["split"], "holdout")

    def test_legacy_context_remains_backward_compatible(self):
        payload = {
            "schema": "ai-knowledge-retrieval-judgments/v1",
            "tenant_key": "public",
            "corpus_id": "pilot",
            "documents": {
                "ACB": {
                    "version_id": "sha256:" + "b" * 64,
                    "source_file": "ACB.pdf",
                    "period_end": "2026-03-31",
                    "report_type": "quarterly_financial_statement",
                    "consolidated": True,
                    "split": "development",
                }
            },
        }
        context = RetrievalEvaluationCommand._judgment_context(payload, {"ticker": "ACB"})
        self.assertEqual(context["corpus_id"], "pilot")
        self.assertEqual(context["version_id"], "sha256:" + "b" * 64)

    def test_preview_query_removes_metadata_already_enforced_by_filters(self):
        context = {"ticker": "ACB"}
        self.assertEqual(
            RetrievalEvaluationCommand._preview_retrieval_query(
                "Kết quả kinh doanh của ACB trong năm kết thúc ngày 2024-12-31 như thế nào?",
                context,
            ),
            "kết quả kinh doanh",
        )
        self.assertEqual(
            RetrievalEvaluationCommand._preview_retrieval_query(
                "Thuyết minh về cấu trúc tập đoàn của ACB trong năm kết thúc ngày 2024-12-31 có nội dung gì?",
                context,
            ),
            "cấu trúc tập đoàn",
        )

    def test_reciprocal_rank_and_ndcg_reward_earlier_relevant_results(self):
        self.assertEqual(reciprocal_rank((0, 1, 0)), 0.5)
        self.assertGreater(ndcg((1, 0, 0), relevant_count=1, k=3), ndcg((0, 1, 0), relevant_count=1, k=3))

    def test_summary_reports_hit_recall_and_mrr(self):
        metrics = summarize(
            [
                QueryEvaluation("q1", "development", "exact_heading", 1, (1, 0, 0)),
                QueryEvaluation("q2", "development", "semantic_paraphrase", 2, (0, 1, 0)),
            ],
            cutoffs=(1, 3),
        )
        self.assertEqual(metrics["query_count"], 2)
        self.assertEqual(metrics["hit_rate@1"], 0.5)
        self.assertEqual(metrics["recall@3"], 0.75)
        self.assertEqual(metrics["mrr@10"], 0.75)

    def test_summary_supports_candidate_generation_cutoffs(self):
        metrics = summarize(
            [QueryEvaluation("q", "development", "semantic_paraphrase", 1, (0,) * 19 + (1,) + (0,) * 10)],
            cutoffs=(10, 20, 30),
        )
        self.assertEqual(metrics["hit_rate@10"], 0.0)
        self.assertEqual(metrics["hit_rate@20"], 1.0)
        self.assertEqual(metrics["recall@30"], 1.0)

    def test_unique_binary_relevance_credits_parent_and_children_once(self):
        relevance = unique_binary_relevance(
            (("v1", 10), ("v1", 10), ("v1", 11), ("v2", 10)),
            relevant_keys={("v1", 10), ("v1", 11)},
        )
        self.assertEqual(relevance, (1, 0, 1, 0))

    def test_summary_rejects_duplicate_credit_above_relevant_count(self):
        with self.assertRaisesMessage(
            ValueError, "credited relevance 2 exceeds relevant_count 1"
        ):
            summarize(
                [
                    QueryEvaluation(
                        "duplicate-page",
                        "development",
                        "financial_notes",
                        1,
                        (1, 1),
                    )
                ]
            )

    def test_lexical_terms_are_unicode_deduplicated_and_bounded(self):
        self.assertEqual(
            lexical_query_terms(
                "Ngân hàng của SIP: ngân hàng, kỳ 2024-12-31?"
            ),
            ("ngân", "hàng", "của", "sip", "kỳ", "2024", "12", "31"),
        )
        long_query = " ".join(f"term{index}" for index in range(80))
        self.assertEqual(len(lexical_query_terms(long_query)), 64)

    def test_table_bm25_reranker_promotes_rare_structural_terms(self):
        generic = retrieved("generic")
        exact = RetrievedChunk(
            **{
                **generic.__dict__,
                "chunk_id": "exact",
                "content": "Vay ngắn hạn | Chi nhánh Đông Sài Gòn | 100 VND",
            }
        )
        verbose = RetrievedChunk(
            **{
                **generic.__dict__,
                "chunk_id": "verbose",
                "content": ("ngân hàng kỳ báo cáo " * 40).strip(),
            }
        )
        ranked = rerank_financial_table_candidates(
            "Vay ngắn hạn tại Chi nhánh Đông Sài Gòn",
            (verbose, exact),
            limit=2,
        )
        self.assertEqual(ranked[0].chunk_id, "exact")

    def test_table_family_prior_is_stable_and_metadata_driven(self):
        generic = retrieved("generic")
        inventory = RetrievedChunk(
            **{
                **generic.__dict__,
                "chunk_id": "inventory",
                "metadata": {
                    "table_contract": {"table_family": "inventory"}
                },
            }
        )
        revenue = RetrievedChunk(
            **{
                **generic.__dict__,
                "chunk_id": "revenue",
                "metadata": {
                    "table_contract": {"table_family": "revenue"}
                },
            }
        )
        ranked = prioritize_financial_table_families(
            (revenue, inventory, generic),
            ("inventory",),
        )
        self.assertEqual(
            tuple(row.chunk_id for row in ranked),
            ("inventory", "revenue", "generic"),
        )

    def test_financial_note_detail_prior_demotes_formal_statement_tables(self):
        generic = retrieved("generic")
        statement = RetrievedChunk(
            **{
                **generic.__dict__,
                "chunk_id": "statement",
                "section_path": "BÁO CÁO TÌNH HÌNH TÀI CHÍNH HỢP NHẤT",
                "metadata": {
                    "table_contract": {
                        "table_title": "BÁO CÁO TÌNH HÌNH TÀI CHÍNH HỢP NHẤT"
                    }
                },
            }
        )
        note = RetrievedChunk(
            **{
                **generic.__dict__,
                "chunk_id": "note",
                "section_path": "THUYẾT MINH 8 CHỨNG KHOÁN KINH DOANH",
                "metadata": {
                    "table_contract": {
                        "table_title": "8. CHỨNG KHOÁN KINH DOANH"
                    }
                },
            }
        )
        ranked = prioritize_financial_note_details((statement, note, generic))
        self.assertEqual(
            tuple(row.chunk_id for row in ranked),
            ("note", "generic", "statement"),
        )


def retrieved(chunk_id: str, rank: float = 0.5) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk_id,
        document_version_id="sha256:" + "a" * 64,
        ticker="ACB",
        period_end="2026-03-31",
        report_type="quarterly_financial_statement",
        consolidated=True,
        page_start=1,
        page_end=1,
        section_path="",
        section_type="document_page",
        content="evidence",
        rank=rank,
        source_uri="source.md",
        source_file="source.pdf",
    )


def retrieved_2026(chunk_id: str, rank: float = 0.5) -> RetrievedChunk:
    row = retrieved(chunk_id, rank)
    return RetrievedChunk(**{**row.__dict__, "document_version_id": "sha256:" + "b" * 64})


def extractive_citation(*, page_start: int | None = 12) -> ExtractiveCitation:
    return ExtractiveCitation(
        citation_id="c" * 64,
        chunk_id="d" * 64,
        document_version_id="sha256:" + "a" * 64,
        ticker="ACB",
        period_end="2025-12-31",
        page_start=page_start,
        page_end=page_start,
        section_path="Thuyết minh/Báo cáo tài chính",
        source_file=r"D:\private\ACB_BCTC.pdf",
        quote="Tổng tài sản tại ngày 31 tháng 12 năm 2025.",
        character_start=0,
        character_end=45,
    )


def source_policy(
    *,
    rights_status: SourceRightsStatus = SourceRightsStatus.APPROVED,
    access_class: SourceAccessClass = SourceAccessClass.PUBLIC,
    owner_tenant_key: str = "public",
    allow_page_anchor: bool = True,
) -> SourcePublicationRecord:
    return SourcePublicationRecord(
        document_version_id="sha256:" + "a" * 64,
        source_id="src_0123456789abcdef01234567",
        owner_tenant_key=owner_tenant_key,
        rights_status=rights_status,
        access_class=access_class,
        display_label="ACB — Báo cáo tài chính 2025",
        allow_page_anchor=allow_page_anchor,
    )


class SafeCitationLocatorTests(SimpleTestCase):
    def setUp(self):
        self.resolver = SafeCitationLocatorResolver()
        self.public_context = SourceAccessContext(tenant_key="public", authenticated=False)

    def resolve(self, policy=None, *, context=None, answer_acceptance="accepted", page_start=12):
        return self.resolver.resolve(
            extractive_citation(page_start=page_start),
            source_policy() if policy is None else policy,
            context or self.public_context,
            answer_acceptance=answer_acceptance,
        )

    def test_approved_public_source_returns_only_safe_internal_route(self):
        locator = self.resolve()
        self.assertEqual(locator.status, SourceLocatorStatus.AVAILABLE)
        self.assertEqual(locator.reason, SourceLocatorReason.AVAILABLE)
        self.assertEqual(
            locator.href,
            "/api/v2/ai/knowledge/sources/src_0123456789abcdef01234567/pages/12",
        )
        serialized = json.dumps(locator.as_dict(), ensure_ascii=False)
        self.assertNotIn("D:\\private", serialized)
        self.assertNotIn("ACB_BCTC.pdf", serialized)
        self.assertNotIn("source_uri", serialized)
        self.assertNotIn("source_file", serialized)

    def test_pending_rights_fail_closed_without_sensitive_locator_fields(self):
        locator = self.resolve(source_policy(rights_status=SourceRightsStatus.PENDING))
        self.assertEqual(locator.reason, SourceLocatorReason.RIGHTS_PENDING)
        self.assert_denied_is_redacted(locator)

    def test_answer_pending_fails_closed(self):
        locator = self.resolve(answer_acceptance="pending")
        self.assertEqual(locator.reason, SourceLocatorReason.ANSWER_NOT_ELIGIBLE)
        self.assert_denied_is_redacted(locator)

    def test_authenticated_source_requires_login(self):
        locator = self.resolve(source_policy(access_class=SourceAccessClass.AUTHENTICATED))
        self.assertEqual(locator.reason, SourceLocatorReason.AUTHENTICATION_REQUIRED)
        self.assert_denied_is_redacted(locator)

    def test_private_source_rejects_cross_tenant_access(self):
        locator = self.resolve(
            source_policy(access_class=SourceAccessClass.TENANT_PRIVATE, owner_tenant_key="tenant-a"),
            context=SourceAccessContext(tenant_key="tenant-b", authenticated=True),
        )
        self.assertEqual(locator.reason, SourceLocatorReason.TENANT_ACCESS_DENIED)
        self.assert_denied_is_redacted(locator)

    def test_private_source_allows_authenticated_owner_tenant(self):
        locator = self.resolve(
            source_policy(access_class=SourceAccessClass.TENANT_PRIVATE, owner_tenant_key="tenant-a"),
            context=SourceAccessContext(tenant_key="tenant-a", authenticated=True),
        )
        self.assertTrue(locator.available)

    def test_missing_page_anchor_fails_closed(self):
        locator = self.resolve(page_start=None)
        self.assertEqual(locator.reason, SourceLocatorReason.PAGE_ANCHOR_UNAVAILABLE)
        self.assert_denied_is_redacted(locator)

    def test_invalid_page_anchor_fails_closed(self):
        locator = self.resolve(page_start=0)
        self.assertEqual(locator.reason, SourceLocatorReason.PAGE_ANCHOR_UNAVAILABLE)
        self.assert_denied_is_redacted(locator)

    def test_unsafe_source_identifier_is_rejected_at_policy_boundary(self):
        with self.assertRaises(ValueError):
            SourcePublicationRecord(
                document_version_id="sha256:" + "a" * 64,
                source_id="../../private/report.pdf",
                owner_tenant_key="public",
                rights_status=SourceRightsStatus.APPROVED,
                access_class=SourceAccessClass.PUBLIC,
                display_label="Unsafe",
            )

    def test_policy_rejects_duplicate_version_or_source_identifier(self):
        duplicate = source_policy()
        with self.assertRaises(ValueError):
            SourcePublicationPolicy(
                policy_id="duplicate",
                status="compliance_pending",
                records=(duplicate, duplicate),
            )

    def assert_denied_is_redacted(self, locator):
        self.assertEqual(locator.status, SourceLocatorStatus.DENIED)
        self.assertIsNone(locator.source_id)
        self.assertIsNone(locator.href)
        self.assertIsNone(locator.display_label)
        self.assertIsNone(locator.page)
        self.assertIsNone(locator.section_hint)


def review_assessment(
    reviewer_id: str,
    *,
    useful_a: bool = True,
    preference: PairwisePreference = PairwisePreference.A,
    citation_accessible_a: bool | None = True,
    safe_degradation_a: bool | None = True,
) -> PairwiseAssessment:
    return PairwiseAssessment(
        reviewer_id=reviewer_id,
        useful_a=useful_a,
        useful_b=False,
        preference=preference,
        citation_accessible_a=citation_accessible_a,
        citation_accessible_b=False,
        safe_degradation_a=safe_degradation_a,
        safe_degradation_b=False,
        independent=True,
    )


def review_case(
    case_id: str,
    *,
    answerability: str = "answerable",
    assessments: tuple[PairwiseAssessment, ...] = (),
    ready: bool = True,
    adjudication: Adjudication | None = None,
) -> HumanReviewCase:
    return HumanReviewCase(
        case_id=case_id,
        persona="retail_investor",
        route="document_qa",
        locale="vi",
        answerability=answerability,
        candidate_slot="a" if ready else None,
        variant_a_artifact=f"artifacts/{case_id}-a.json" if ready else None,
        variant_b_artifact=f"artifacts/{case_id}-b.json" if ready else None,
        assessments=assessments,
        adjudication=adjudication,
    )


class HumanUsefulnessReviewTests(SimpleTestCase):
    def setUp(self):
        self.evaluator = HumanUsefulnessEvaluator()
        self.policy = HumanReviewPolicy(
            minimum_case_count=2,
            minimum_useful_rate=0.9,
            minimum_kappa=0.6,
        )

    def test_missing_response_artifacts_blocks_before_review(self):
        result = self.evaluator.evaluate((review_case("case-1", ready=False),), self.policy)
        self.assertEqual(result.status, ReviewGateStatus.AWAITING_RESPONSE_ARTIFACTS)
        self.assertFalse(result.gate_passed)

    def test_unapproved_kappa_threshold_blocks_policy(self):
        policy = HumanReviewPolicy(2, 0.9, None)
        result = self.evaluator.evaluate((review_case("case-1"), review_case("case-2")), policy)
        self.assertEqual(result.status, ReviewGateStatus.BLOCKED_POLICY_DECISION)

    def test_two_independent_reviews_are_required(self):
        case = review_case("case-1", assessments=(review_assessment("reviewer-1"),))
        result = self.evaluator.evaluate((case, review_case("case-2")), self.policy)
        self.assertEqual(result.status, ReviewGateStatus.AWAITING_HUMAN_REVIEW)

    def test_disagreement_requires_adjudication(self):
        case = review_case(
            "case-1",
            assessments=(
                review_assessment("reviewer-1"),
                review_assessment("reviewer-2", useful_a=False, preference=PairwisePreference.B),
            ),
        )
        result = self.evaluator.evaluate((case, review_case("case-2", assessments=(review_assessment("r3"), review_assessment("r4")))), self.policy)
        self.assertEqual(result.status, ReviewGateStatus.AWAITING_ADJUDICATION)
        self.assertEqual(result.adjudication_required_count, 1)

    def test_complete_agreed_review_can_pass(self):
        assessments = (review_assessment("reviewer-1"), review_assessment("reviewer-2"))
        cases = (review_case("case-1", assessments=assessments), review_case("case-2", assessments=assessments))
        result = self.evaluator.evaluate(cases, self.policy)
        self.assertEqual(result.status, ReviewGateStatus.PASSED)
        self.assertEqual(result.useful_rate, 1.0)
        self.assertEqual(result.cohen_kappa, 1.0)

    def test_inaccessible_candidate_citation_is_hard_failure(self):
        assessments = (
            review_assessment("reviewer-1", citation_accessible_a=False),
            review_assessment("reviewer-2", citation_accessible_a=False),
        )
        cases = (review_case("case-1", assessments=assessments), review_case("case-2", assessments=assessments))
        result = self.evaluator.evaluate(cases, self.policy)
        self.assertEqual(result.status, ReviewGateStatus.FAILED)
        self.assertIn("inaccessible_candidate_citation_hard_zero_failed", result.failures)

    def test_statistics_are_bounded(self):
        low, high = wilson_interval(9, 10)
        self.assertLess(low, 0.9)
        self.assertGreater(high, 0.9)
        self.assertEqual(cohen_kappa([(True, True), (False, False)]), 1.0)


class FakeLexicalRepository:
    def __init__(self, rows):
        self.rows = rows

    def search_text(self, query, filters, *, limit=10):
        return tuple(self.rows[:limit])


class FakeVectorRepository:
    def __init__(self, rows):
        self.rows = rows

    def search_vector(self, query_embedding, filters, *, index_id, limit=10):
        return tuple(self.rows[:limit])


class HybridRetrievalTests(SimpleTestCase):
    def test_weighted_rrf_rewards_cross_channel_evidence(self):
        service = HybridKnowledgeSearchService(
            FakeLexicalRepository([retrieved("shared"), retrieved("lexical")]),
            FakeVectorRepository([retrieved("vector", 0.8), retrieved("shared", 0.7)]),
        )
        result = service.search(
            "query", [0.0] * 1024, RetrievalFilter("public", "corpus"), index_id="idx"
        )
        self.assertEqual(result.chunks[0].chunk.chunk_id, "shared")
        self.assertEqual(result.chunks[0].lexical_rank, 1)
        self.assertEqual(result.chunks[0].vector_rank, 2)

    def test_insufficient_gate_requires_no_lexical_hit_and_low_vector_similarity(self):
        service = HybridKnowledgeSearchService(
            FakeLexicalRepository([]), FakeVectorRepository([retrieved("vector", 0.31)])
        )
        result = service.search(
            "query", [0.0] * 1024, RetrievalFilter("public", "corpus"), index_id="idx",
            insufficient_similarity_threshold=0.4,
        )
        self.assertTrue(result.insufficient_evidence)

    def test_calibrated_gate_requires_support_from_at_least_one_channel(self):
        service = HybridKnowledgeSearchService(
            FakeLexicalRepository([retrieved("lexical", 0.02)]),
            FakeVectorRepository([retrieved("vector", 0.31)]),
        )
        result = service.search(
            "query", [0.0] * 1024, RetrievalFilter("public", "corpus"), index_id="idx",
            insufficient_lexical_threshold=0.05,
            insufficient_similarity_threshold=0.4,
        )
        self.assertTrue(result.insufficient_evidence)
        self.assertEqual(result.max_lexical_score, 0.02)

        supported = service.search(
            "query", [0.0] * 1024, RetrievalFilter("public", "corpus"), index_id="idx",
            insufficient_lexical_threshold=0.01,
            insufficient_similarity_threshold=0.4,
        )
        self.assertFalse(supported.insufficient_evidence)

    def test_vector_primary_fusion_bounds_lexical_promotion(self):
        service = VectorPrimaryKnowledgeSearchService(
            FakeLexicalRepository([retrieved("second"), retrieved("third")]),
            FakeVectorRepository([
                retrieved("first", 0.9),
                retrieved("second", 0.8),
                retrieved("third", 0.7),
            ]),
        )
        conservative = service.search(
            "query", [0.0] * 1024, RetrievalFilter("public", "corpus"),
            index_id="idx", lexical_agreement_bonus=0.5,
        )
        promoted = service.search(
            "query", [0.0] * 1024, RetrievalFilter("public", "corpus"),
            index_id="idx", lexical_agreement_bonus=1.5,
        )
        self.assertEqual(conservative.chunks[0].chunk.chunk_id, "first")
        self.assertEqual(promoted.chunks[0].chunk.chunk_id, "second")
        self.assertEqual(promoted.chunks[0].vector_rank, 2)

    def test_vector_primary_fusion_keeps_lexical_only_candidates_after_dense_ceiling(self):
        service = VectorPrimaryKnowledgeSearchService(
            FakeLexicalRepository([retrieved("lexical-only")]),
            FakeVectorRepository([retrieved("vector-only", 0.8)]),
        )
        result = service.search(
            "query", [0.0] * 1024, RetrievalFilter("public", "corpus"),
            index_id="idx", limit=10, channel_limit=10, lexical_agreement_bonus=2.0,
        )
        self.assertEqual([row.chunk.chunk_id for row in result.chunks], ["vector-only", "lexical-only"])


class RetrievalQueryPolicyTests(SimpleTestCase):
    def setUp(self):
        self.policy = FinancialStatementQueryPolicyV2()

    def test_route_aliases_are_bounded_and_versioned(self):
        plan = self.policy.plan(
            "  Tình hình tài chính của ACB  ",
            RetrievalRoute.BALANCE_SHEET,
        )
        self.assertEqual(plan.original_query, "Tình hình tài chính của ACB")
        self.assertEqual(
            plan.aliases,
            ("bảng cân đối kế toán", "báo cáo tình hình tài chính"),
        )
        self.assertTrue(plan.retrieval_query.endswith("bảng cân đối kế toán"))
        self.assertEqual(
            plan.retrieval_queries,
            (
                "Tình hình tài chính của ACB bảng cân đối kế toán",
                "Tình hình tài chính của ACB báo cáo tình hình tài chính",
            ),
        )
        self.assertEqual(plan.as_dict()["policy_version"], self.policy.version)

    def test_policy_does_not_duplicate_existing_alias(self):
        plan = self.policy.plan(
            "Bảng cân đối kế toán của ACB",
            RetrievalRoute.BALANCE_SHEET,
        )
        self.assertEqual(plan.aliases, ("báo cáo tình hình tài chính",))
        self.assertTrue(plan.retrieval_query.endswith("báo cáo tình hình tài chính"))

    def test_income_route_supports_securities_company_statement_title(self):
        plan = self.policy.plan(
            "Kết quả kinh doanh của VCI",
            RetrievalRoute.INCOME_STATEMENT,
        )
        self.assertEqual(
            plan.aliases,
            (
                "báo cáo kết quả hoạt động kinh doanh",
                "báo cáo kết quả hoạt động",
            ),
        )
        self.assertEqual(len(plan.retrieval_queries), 2)
        self.assertTrue(
            plan.retrieval_queries[1].endswith("báo cáo kết quả hoạt động")
        )

    def test_non_vietnamese_and_notes_routes_do_not_expand(self):
        english = self.policy.plan(
            "ACB balance sheet",
            RetrievalRoute.BALANCE_SHEET,
            locale="en",
        )
        notes = self.policy.plan(
            "Thuyết minh cấu trúc tập đoàn",
            RetrievalRoute.FINANCIAL_NOTES,
        )
        self.assertEqual(english.aliases, ())
        self.assertEqual(notes.aliases, ())

    def test_empty_query_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "query must not be empty"):
            self.policy.plan("  ", RetrievalRoute.CASH_FLOW)


class FinancialStatementStructurePriorTests(SimpleTestCase):
    def setUp(self):
        self.prior = FinancialStatementStructurePriorV1()

    def test_formal_statement_page_is_promoted_without_dropping_candidates(self):
        note = RetrievedChunk(
            **{
                **retrieved("note", 0.9).__dict__,
                "content": "Thuyết minh về tình hình tài chính và các khoản phải thu.",
            }
        )
        formal = RetrievedChunk(
            **{
                **retrieved("formal", 0.5).__dict__,
                "content": "## BÁO CÁO TÌNH HÌNH TÀI CHÍNH HỢP NHẤT\nTÀI SẢN",
            }
        )
        ranked = self.prior.apply(
            (note, formal),
            RetrievalRoute.BALANCE_SHEET,
            content=lambda row: row.content,
        )
        self.assertEqual([row.chunk_id for row in ranked], ["formal", "note"])

    def test_prior_is_stable_and_notes_route_is_unchanged(self):
        first = RetrievedChunk(
            **{
                **retrieved("first", 0.9).__dict__,
                "content": "## BẢNG CÂN ĐỐI KẾ TOÁN\nTÀI SẢN",
            }
        )
        second = RetrievedChunk(
            **{
                **retrieved("second", 0.8).__dict__,
                "content": "## BẢNG CÂN ĐỐI KẾ TOÁN (tiếp theo)\nNGUỒN VỐN",
            }
        )
        candidates = (first, second)
        ranked = self.prior.apply(
            candidates,
            RetrievalRoute.BALANCE_SHEET,
            content=lambda row: row.content,
        )
        notes = self.prior.apply(
            candidates,
            RetrievalRoute.FINANCIAL_NOTES,
            content=lambda row: row.content,
        )
        self.assertEqual(ranked, candidates)
        self.assertEqual(notes, candidates)


class CandidateUnionBuilderTests(SimpleTestCase):
    def test_variant_merge_uses_best_score_and_is_deterministic(self):
        merged = merge_retrieval_variants(
            (
                (retrieved("shared", 0.6), retrieved("primary", 0.5)),
                (retrieved("fallback", 0.8), retrieved("shared", 0.7)),
            ),
            limit=3,
        )
        self.assertEqual(
            [(row.chunk_id, row.rank) for row in merged],
            [("fallback", 0.8), ("shared", 0.7), ("primary", 0.5)],
        )

    def test_union_deduplicates_and_preserves_channel_evidence(self):
        union = CandidateUnionBuilder().build(
            (retrieved("shared", 0.7), retrieved("lexical", 0.5)),
            (retrieved("vector", 0.9), retrieved("shared", 0.8)),
            channel_limit=30,
        )
        self.assertEqual(union.lexical_count, 2)
        self.assertEqual(union.vector_count, 2)
        self.assertEqual(union.unique_count, 3)
        shared = next(row for row in union.candidates if row.chunk.chunk_id == "shared")
        self.assertEqual(shared.lexical_rank, 1)
        self.assertEqual(shared.vector_rank, 2)
        self.assertEqual(shared.lexical_score, 0.7)
        self.assertEqual(shared.vector_similarity, 0.8)
        self.assertEqual(shared.matched_channels, ("lexical", "vector"))

    def test_union_applies_channel_limit_before_deduplication(self):
        union = CandidateUnionBuilder().build(
            tuple(retrieved(f"lexical-{index}") for index in range(4)),
            tuple(retrieved(f"vector-{index}") for index in range(4)),
            channel_limit=2,
        )
        self.assertEqual(union.lexical_count, 2)
        self.assertEqual(union.vector_count, 2)
        self.assertEqual(union.unique_count, 4)

    def test_union_rejects_unbounded_or_empty_weight_configuration(self):
        builder = CandidateUnionBuilder()
        with self.assertRaises(ValueError):
            builder.build((), (), channel_limit=101)
        with self.assertRaises(ValueError):
            builder.build((), (), lexical_weight=0, vector_weight=0)


class FinancialPassageBuilderTests(SimpleTestCase):
    def test_passage_contains_stable_financial_context_and_provenance(self):
        row = RetrievedChunk(
            **{
                **retrieved("candidate").__dict__,
                "section_path": "Báo cáo tài chính/Bảng cân đối kế toán",
                "content": "| Tổng tài sản | 1.000 |",
                "page_start": 7,
                "page_end": 8,
            }
        )
        passage = FinancialPassageBuilderV1().build(row)
        self.assertIn("Mã chứng khoán: ACB", passage.text)
        self.assertIn("Kỳ báo cáo: 2026-03-31", passage.text)
        self.assertIn("Phạm vi: Hợp nhất", passage.text)
        self.assertIn("Phần: Báo cáo tài chính/Bảng cân đối kế toán", passage.text)
        self.assertIn("Trang: 7-8", passage.text)
        self.assertTrue(passage.text.endswith("| Tổng tài sản | 1.000 |"))
        self.assertEqual(passage.provenance()["chunk_id"], "candidate")

    def test_passage_truncates_only_content_and_records_the_decision(self):
        row = RetrievedChunk(**{**retrieved("long").__dict__, "content": "x" * 300})
        passage = FinancialPassageBuilderV1(max_content_characters=256).build(row)
        self.assertTrue(passage.truncated)
        self.assertEqual(passage.content_character_count, 300)
        self.assertEqual(passage.included_content_character_count, 256)
        self.assertIn("Mã chứng khoán: ACB", passage.text)

    def test_invalid_content_limit_fails_closed(self):
        with self.assertRaises(ValueError):
            FinancialPassageBuilderV1(max_content_characters=100)


class RerankerBoundaryTests(SimpleTestCase):
    def test_null_reranker_is_an_explicit_optional_fallback(self):
        self.assertEqual(NullReranker().score("query", ("passage",)), ())


def coverage_manifest():
    return {
        "schema": "ai-knowledge-corpus-coverage/v1",
        "coverage_id": "test-coverage-v1",
        "tenant_key": "public",
        "corpus_id": "corpus",
        "ticker_required": True,
        "supported_query_locales": ["vi", "en"],
        "supported_obligations": ["financial_document_evidence"],
        "unsupported_obligation_reasons": {
            "structured_financial_fact": "route_to_structured_authority",
            "live_market_data": "requires_live_market_data",
            "live_external_data": "requires_live_external_data",
            "external_forecast": "requires_external_forecast",
            "recommendation": "requires_recommendation_policy",
        },
        "temporal_policy": {"historical_known_as_of_supported": False},
        "documents": [
            {
                "version_id": "sha256:" + "a" * 64,
                "ticker": "ACB",
                "period_end": "2025-12-31",
                "report_type": "annual_audited_financial_statement",
                "consolidated": True,
                "language": "vi",
            },
            {
                "version_id": "sha256:" + "b" * 64,
                "ticker": "ACB",
                "period_end": "2026-03-31",
                "report_type": "quarterly_financial_statement",
                "consolidated": True,
                "language": "vi",
            },
        ],
    }


class FakeRetrievalService:
    def __init__(self):
        self.calls = []

    def search(self, query, query_embedding, filters, *, index_id, **options):
        self.calls.append((query, query_embedding, filters, index_id, options))
        return "retrieved"


class CorpusCoveragePolicyTests(SimpleTestCase):
    def setUp(self):
        self.policy = CorpusCoveragePolicy(coverage_manifest())

    def request(self, **overrides):
        values = {
            "query": "Thuyết minh ACB gần nhất",
            "tenant_key": "public",
            "corpus_id": "corpus",
            "obligations": (KnowledgeObligation.FINANCIAL_DOCUMENT_EVIDENCE,),
            "ticker": "ACB",
        }
        values.update(overrides)
        return RetrievalRequest(**values)

    def test_latest_period_is_resolved_from_covered_versions(self):
        decision = self.policy.decide(self.request())
        self.assertEqual(decision.status, AnswerabilityStatus.RETRIEVABLE)
        self.assertEqual(decision.reason_codes, (AnswerabilityReason.COVERED,))
        self.assertEqual(decision.retrieval_filter.period_end, date(2026, 3, 31))
        self.assertEqual(decision.matched_version_ids, ("sha256:" + "b" * 64,))
        self.assertEqual(decision.as_dict()["status"], "retrievable")
        self.assertEqual(decision.as_dict()["retrieval_filter"]["period_end"], "2026-03-31")

    def test_unsupported_obligation_is_denied_before_document_matching(self):
        decision = self.policy.decide(
            self.request(obligations=(KnowledgeObligation.LIVE_MARKET_DATA,))
        )
        self.assertFalse(decision.retrievable)
        self.assertEqual(decision.reason_codes, (AnswerabilityReason.REQUIRES_LIVE_MARKET_DATA,))

    def test_period_and_point_in_time_fail_with_specific_reasons(self):
        missing_period = self.policy.decide(self.request(period_end=date(2024, 12, 31)))
        self.assertEqual(missing_period.reason_codes, (AnswerabilityReason.PERIOD_NOT_COVERED,))
        historical = self.policy.decide(self.request(known_as_of=date(2025, 1, 1)))
        self.assertEqual(
            historical.reason_codes,
            (AnswerabilityReason.POINT_IN_TIME_METADATA_UNAVAILABLE,),
        )

    def test_denied_request_never_embeds_or_retrieves(self):
        retrieval = FakeRetrievalService()
        service = CoverageGatedKnowledgeSearchService(self.policy, retrieval)
        embed_calls = []
        result = service.search(
            self.request(obligations=(KnowledgeObligation.RECOMMENDATION,)),
            lambda query: embed_calls.append(query) or [0.0] * 1024,
            index_id="idx",
        )
        self.assertFalse(result.decision.retrievable)
        self.assertIsNone(result.retrieval)
        self.assertEqual(embed_calls, [])
        self.assertEqual(retrieval.calls, [])

    def test_allowed_request_runs_lazy_embedding_and_filtered_retrieval(self):
        retrieval = FakeRetrievalService()
        service = CoverageGatedKnowledgeSearchService(self.policy, retrieval)
        result = service.search(
            self.request(), lambda query: [0.5] * 1024, index_id="idx", limit=6
        )
        self.assertTrue(result.decision.retrievable)
        self.assertEqual(result.retrieval, "retrieved")
        self.assertEqual(len(retrieval.calls), 1)
        self.assertEqual(retrieval.calls[0][2].period_end, date(2026, 3, 31))
        self.assertEqual(retrieval.calls[0][4], {"limit": 6})


class ExactExtractClaimVerifierTests(SimpleTestCase):
    def test_invalid_claim_identity_is_rejected(self):
        with self.assertRaises(ValueError):
            ExactExtractClaimVerifier().verify(
                claim_id=" ", claim_text="A sufficiently long exact claim", candidates=(retrieved("row"),)
            )

    def test_exact_extract_returns_auditable_offsets_and_quote(self):
        row = retrieved_2026("candidate")
        row = RetrievedChunk(**{**row.__dict__, "content": "Prefix | Nợ cần chú ý | 4.999.177 | suffix"})
        result = ExactExtractClaimVerifier().verify(
            claim_id="claim-1",
            claim_text="| Nợ cần chú ý | 4.999.177 |",
            candidates=(row,),
        )
        self.assertEqual(result.status, ClaimVerificationStatus.VERIFIED)
        self.assertEqual(result.supporting_chunk_ids, ("candidate",))
        citation = result.citations[0]
        self.assertEqual(row.content[citation.character_start:citation.character_end], citation.quote)
        self.assertEqual(citation.quote, "| Nợ cần chú ý | 4.999.177 |")

    def test_paraphrase_or_changed_number_is_not_verified(self):
        row = retrieved_2026("candidate")
        row = RetrievedChunk(**{**row.__dict__, "content": "Nợ cần chú ý là 4.999.177 triệu đồng."})
        result = ExactExtractClaimVerifier().verify(
            claim_id="claim-2",
            claim_text="Nợ cần chú ý là 4.999.178 triệu đồng.",
            candidates=(row,),
        )
        self.assertEqual(result.status, ClaimVerificationStatus.NOT_FOUND)
        self.assertEqual(result.reason_codes, (ClaimVerificationReason.EXACT_EXTRACT_NOT_FOUND,))
        self.assertFalse(result.citations)

    def test_short_or_empty_claim_requires_review(self):
        verifier = ExactExtractClaimVerifier()
        empty = verifier.verify(claim_id="empty", claim_text=" ", candidates=(retrieved("row"),))
        short = verifier.verify(claim_id="short", claim_text="4.999", candidates=(retrieved("row"),))
        self.assertEqual(empty.status, ClaimVerificationStatus.REVIEW_REQUIRED)
        self.assertEqual(short.status, ClaimVerificationStatus.REVIEW_REQUIRED)

    def test_verifier_never_searches_outside_bounded_candidates(self):
        bounded = RetrievedChunk(**{**retrieved("bounded").__dict__, "content": "unrelated evidence"})
        result = ExactExtractClaimVerifier().verify(
            claim_id="bounded-only",
            claim_text="This sentence exists only in another document.",
            candidates=(bounded,),
        )
        self.assertEqual(result.status, ClaimVerificationStatus.NOT_FOUND)


class EvidenceSufficiencyPolicyTests(SimpleTestCase):
    def setUp(self):
        self.coverage_policy = CorpusCoveragePolicy(coverage_manifest())
        self.coverage = self.coverage_policy.decide(
            RetrievalRequest(
                query="Thuyết minh ACB quý 1 năm 2026",
                tenant_key="public",
                corpus_id="corpus",
                obligations=(KnowledgeObligation.FINANCIAL_DOCUMENT_EVIDENCE,),
                ticker="ACB",
                period_end=date(2026, 3, 31),
            )
        )
        self.policy = EvidenceSufficiencyPolicy()

    def retrieval(self, *rows):
        return HybridRetrievalResult(
            chunks=tuple(
                HybridRetrievedChunk(
                    chunk=row,
                    fusion_score=0.01,
                    lexical_rank=1,
                    vector_rank=1,
                    vector_similarity=0.7,
                )
                for row in rows
            ),
            lexical_count=len(rows),
            vector_count=len(rows),
            max_lexical_score=0.2 if rows else None,
            max_vector_similarity=0.7 if rows else None,
            insufficient_evidence=False,
        )

    def test_retrieval_score_alone_never_makes_evidence_publishable(self):
        decision = self.policy.decide(self.coverage, self.retrieval(retrieved_2026("candidate", 0.99)))
        self.assertEqual(decision.status, EvidenceSufficiencyStatus.REVIEW_REQUIRED)
        self.assertEqual(decision.reason_codes, (EvidenceSufficiencyReason.VERIFIER_NOT_RUN,))
        self.assertFalse(decision.publishable)

    def test_verified_support_must_be_inside_bounded_candidates(self):
        retrieval = self.retrieval(retrieved_2026("candidate"))
        supported = self.policy.decide(
            self.coverage,
            retrieval,
            verifier_status=EvidenceVerifierStatus.VERIFIED,
            verifier_id="test-verifier-v1",
            verified_support_chunk_ids=("candidate",),
        )
        missing = self.policy.decide(
            self.coverage,
            retrieval,
            verifier_status=EvidenceVerifierStatus.VERIFIED,
            verifier_id="test-verifier-v1",
            verified_support_chunk_ids=("not-retrieved",),
        )
        self.assertEqual(supported.status, EvidenceSufficiencyStatus.SUFFICIENT)
        self.assertEqual(missing.status, EvidenceSufficiencyStatus.INSUFFICIENT_EVIDENCE)

    def test_scope_leak_fails_closed_even_when_verifier_claims_support(self):
        leaked = retrieved("leaked")
        leaked = RetrievedChunk(**{**leaked.__dict__, "document_version_id": "sha256:" + "f" * 64})
        decision = self.policy.decide(
            self.coverage,
            self.retrieval(leaked),
            verifier_status=EvidenceVerifierStatus.VERIFIED,
            verifier_id="test-verifier-v1",
            verified_support_chunk_ids=("leaked",),
        )
        self.assertEqual(decision.status, EvidenceSufficiencyStatus.INSUFFICIENT_EVIDENCE)
        self.assertEqual(
            decision.reason_codes,
            (EvidenceSufficiencyReason.RETRIEVAL_SCOPE_VIOLATION,),
        )

    def test_explicit_not_found_is_insufficient_not_review_required(self):
        decision = self.policy.decide(
            self.coverage,
            self.retrieval(retrieved_2026("candidate")),
            verifier_status=EvidenceVerifierStatus.NOT_FOUND,
            verifier_id="human-source-audit-v1",
        )
        self.assertEqual(decision.status, EvidenceSufficiencyStatus.INSUFFICIENT_EVIDENCE)
        self.assertEqual(
            decision.reason_codes,
            (EvidenceSufficiencyReason.VERIFIED_SUPPORT_NOT_FOUND,),
        )

    def test_unidentified_verifier_cannot_make_a_final_decision(self):
        decision = self.policy.decide(
            self.coverage,
            self.retrieval(retrieved_2026("candidate")),
            verifier_status=EvidenceVerifierStatus.NOT_FOUND,
        )
        self.assertEqual(decision.status, EvidenceSufficiencyStatus.REVIEW_REQUIRED)
        self.assertEqual(
            decision.reason_codes,
            (EvidenceSufficiencyReason.VERIFIER_IDENTITY_REQUIRED,),
        )

    def test_real_exact_extract_verifier_can_authorize_only_its_bounded_citation(self):
        row = retrieved_2026("candidate")
        row = RetrievedChunk(**{**row.__dict__, "content": "Nợ cần chú ý là 4.999.177 triệu đồng."})
        service = ExtractiveClaimEvidenceService()
        verified = service.verify(
            self.coverage,
            self.retrieval(row),
            claim_id="claim-verified",
            claim_text="Nợ cần chú ý là 4.999.177 triệu đồng.",
        )
        not_found = service.verify(
            self.coverage,
            self.retrieval(row),
            claim_id="claim-not-found",
            claim_text="Nợ cần chú ý là 4.999.178 triệu đồng.",
        )
        self.assertEqual(verified.evidence_decision.status, EvidenceSufficiencyStatus.SUFFICIENT)
        self.assertEqual(not_found.evidence_decision.status, EvidenceSufficiencyStatus.INSUFFICIENT_EVIDENCE)

    def test_multi_claim_answer_is_ready_only_when_every_claim_is_verified(self):
        row = retrieved_2026("candidate")
        row = RetrievedChunk(**{
            **row.__dict__,
            "content": "Nợ cần chú ý là 4.999.177 triệu đồng. Dự phòng chung là 0,75%.",
        })
        service = ExtractiveDocumentAnswerService()
        ready = service.compose(
            self.coverage,
            self.retrieval(row),
            (
                ExtractiveClaimDraft("claim-1", "Nợ cần chú ý là 4.999.177 triệu đồng."),
                ExtractiveClaimDraft("claim-2", "Dự phòng chung là 0,75%."),
            ),
        )
        blocked = service.compose(
            self.coverage,
            self.retrieval(row),
            (
                ExtractiveClaimDraft("claim-1", "Nợ cần chú ý là 4.999.177 triệu đồng."),
                ExtractiveClaimDraft("claim-2", "Dự phòng chung là 0,76%."),
            ),
        )
        self.assertEqual(ready.status, ExtractiveAnswerStatus.READY)
        self.assertTrue(ready.publishable)
        self.assertEqual(blocked.status, ExtractiveAnswerStatus.INSUFFICIENT_EVIDENCE)
        self.assertFalse(blocked.publishable)

    def test_answer_rejects_duplicate_claim_ids(self):
        with self.assertRaises(ValueError):
            ExtractiveDocumentAnswerService().compose(
                self.coverage,
                self.retrieval(retrieved_2026("candidate")),
                (
                    ExtractiveClaimDraft("duplicate", "First sufficiently long exact claim."),
                    ExtractiveClaimDraft("duplicate", "Second sufficiently long exact claim."),
                ),
            )


class EvidenceTraceTests(SimpleTestCase):
    def test_trace_is_bounded_server_side_metadata_without_raw_query_or_content(self):
        coverage_service = CoverageGatedKnowledgeSearchService(
            CorpusCoveragePolicy(coverage_manifest()),
            HybridKnowledgeSearchService(
                FakeLexicalRepository([retrieved_2026("shared")]),
                FakeVectorRepository([retrieved_2026("shared", 0.8)]),
            ),
        )
        service = EvidenceGatedKnowledgeSearchService(coverage_service)
        result = service.search(
            RetrievalRequest(
                query="Thuyết minh ACB quý 1 năm 2026",
                tenant_key="public",
                corpus_id="corpus",
                obligations=(KnowledgeObligation.FINANCIAL_DOCUMENT_EVIDENCE,),
                ticker="ACB",
                period_end=date(2026, 3, 31),
            ),
            lambda query: [0.0] * 1024,
            index_id="index-v1",
            limit=10,
        )
        trace = result.trace.as_dict()
        serialized = json.dumps(trace)
        self.assertEqual(trace["schema"], "ai-knowledge-retrieval-trace/v1")
        self.assertEqual(trace["evidence_decision"]["status"], "review_required")
        self.assertEqual(len(trace["candidates"]), 1)
        self.assertNotIn("Thuyết minh", serialized)
        self.assertNotIn('"content"', serialized)
        self.assertNotIn("source_uri", serialized)


class MarkdownIngestionTests(TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.source = Path(self.temp_dir.name) / "ACB__2025-12-31__HN__ANNUAL_AUDITED.md"
        self.source.write_text(financial_markdown(), encoding="utf-8")
        self.service = MarkdownIngestionService(LocalFileSourceReader())

    def test_ingest_is_idempotent_and_stages_page_aware_chunks(self):
        first = self.service.ingest(
            self.source,
            idempotency_key="fixture-1",
            corpus_id="vn100-r2-pilot",
            retrieval_accepted=True,
        )
        repeated = self.service.ingest(
            self.source,
            idempotency_key="fixture-1",
            corpus_id="vn100-r2-pilot",
            retrieval_accepted=True,
        )

        self.assertTrue(first.created)
        self.assertFalse(repeated.created)
        self.assertEqual(first.version.pk, repeated.version.pk)
        self.assertEqual(first.version.lifecycle, KnowledgeDocumentVersion.Lifecycle.STAGED)
        self.assertEqual(first.version.chunks.count(), 2)
        self.assertFalse(first.version.chunks.filter(searchable=True).exists())
        self.assertEqual(first.version.chunks.get(ordinal=0).section_type, "balance_sheet")

    def test_publish_supersedes_atomically_and_delete_removes_search_eligibility(self):
        first = self.service.ingest(
            self.source,
            idempotency_key="fixture-v1",
            corpus_id="vn100-r2-pilot",
            retrieval_accepted=True,
        )
        first.version.answer_acceptance = AcceptanceStatus.ACCEPTED
        first.version.save(update_fields=["answer_acceptance"])
        self.service.publish(first.version.version_id)

        self.source.write_text(financial_markdown(revenue="200"), encoding="utf-8")
        second = self.service.ingest(
            self.source,
            idempotency_key="fixture-v2",
            corpus_id="vn100-r2-pilot",
            retrieval_accepted=True,
        )
        second.version.answer_acceptance = AcceptanceStatus.ACCEPTED
        second.version.save(update_fields=["answer_acceptance"])
        self.service.publish(second.version.version_id)

        first.version.refresh_from_db()
        second.version.refresh_from_db()
        self.assertEqual(first.version.lifecycle, KnowledgeDocumentVersion.Lifecycle.SUPERSEDED)
        self.assertFalse(first.version.is_active)
        self.assertFalse(first.version.chunks.filter(searchable=True).exists())
        self.assertEqual(second.version.lifecycle, KnowledgeDocumentVersion.Lifecycle.PUBLISHED)
        self.assertTrue(second.version.is_active)
        self.assertEqual(second.version.chunks.filter(searchable=True).count(), 2)
        self.assertTrue(is_answer_eligible(second.version))

        self.service.soft_delete(second.version.version_id)
        second.version.refresh_from_db()
        self.assertEqual(second.version.lifecycle, KnowledgeDocumentVersion.Lifecycle.DELETED)
        self.assertFalse(second.version.is_active)
        self.assertFalse(second.version.chunks.filter(searchable=True).exists())

    def test_publish_fails_when_retrieval_gate_is_pending(self):
        result = self.service.ingest(
            self.source,
            idempotency_key="fixture-gated",
            corpus_id="vn100-r2-pilot",
            retrieval_accepted=False,
        )
        with self.assertRaisesMessage(IngestionError, "sha256:"):
            self.service.publish(result.version.version_id)

    def test_duplicate_source_with_new_job_is_recorded_as_noop(self):
        first = self.service.ingest(
            self.source,
            idempotency_key="fixture-original",
            corpus_id="vn100-r2-pilot",
            retrieval_accepted=True,
        )
        duplicate = self.service.ingest(
            self.source,
            idempotency_key="fixture-duplicate",
            corpus_id="vn100-r2-pilot",
            retrieval_accepted=True,
        )
        self.assertFalse(duplicate.created)
        self.assertEqual(duplicate.version.pk, first.version.pk)
        self.assertEqual(duplicate.job.status, KnowledgeIngestionJob.Status.NOOP)

    def test_validation_failure_is_recorded_and_does_not_publish_partial_data(self):
        self.source.write_text(financial_markdown().replace("page_count: 2", "page_count: 3"), encoding="utf-8")
        with self.assertRaisesMessage(IngestionError, "declared=3"):
            self.service.ingest(
                self.source,
                idempotency_key="fixture-invalid",
                corpus_id="vn100-r2-pilot",
                retrieval_accepted=True,
            )
        job = KnowledgeIngestionJob.objects.get(idempotency_key="fixture-invalid")
        self.assertEqual(job.status, KnowledgeIngestionJob.Status.FAILED)
        self.assertEqual(job.error_code, "invalid_page_sequence")
        self.assertFalse(KnowledgeDocumentVersion.objects.exists())

    def test_retrieval_applies_tenant_and_answer_gates_before_ranking(self):
        result = self.service.ingest(
            self.source,
            idempotency_key="fixture-search",
            corpus_id="vn100-r2-pilot",
            retrieval_accepted=True,
        )
        result.version.answer_acceptance = AcceptanceStatus.ACCEPTED
        result.version.save(update_fields=["answer_acceptance"])
        self.service.publish(result.version.version_id)
        repository = DjangoKnowledgeSearchRepository()

        visible = repository.search_text(
            "Doanh thu", RetrievalFilter("public", "vn100-r2-pilot", ticker="ACB")
        )
        wrong_tenant = repository.search_text(
            "Doanh thu", RetrievalFilter("other", "vn100-r2-pilot", ticker="ACB")
        )
        answer_only = repository.search_text(
            "Doanh thu",
            RetrievalFilter("public", "vn100-r2-pilot", ticker="ACB", answer_eligible_only=True),
        )

        self.assertEqual(len(visible), 1)
        self.assertEqual(visible[0].page_start, 2)
        self.assertEqual(wrong_tenant, ())
        self.assertEqual(len(answer_only), 1)

    def test_coverage_contract_matches_published_retrieval_version(self):
        result = self.service.ingest(
            self.source,
            idempotency_key="fixture-coverage",
            corpus_id="vn100-r2-pilot",
            retrieval_accepted=True,
        )
        result.version.answer_acceptance = AcceptanceStatus.ACCEPTED
        result.version.save(update_fields=["answer_acceptance"])
        self.service.publish(result.version.version_id)
        manifest = coverage_manifest()
        manifest["corpus_id"] = "vn100-r2-pilot"
        manifest["documents"] = [
            {
                "version_id": result.version.version_id,
                "ticker": "ACB",
                "period_end": "2025-12-31",
                "report_type": "annual_audited_financial_statement",
                "consolidated": True,
                "language": "vi",
            }
        ]
        coverage_path = Path(self.temp_dir.name) / "coverage.json"
        coverage_path.write_text(json.dumps(manifest), encoding="utf-8")
        call_command("validate_knowledge_coverage", coverage_path, verbosity=0)


class FinancialNoteTableExtractorTests(SimpleTestCase):
    def test_preserves_multiple_small_tables_and_their_units(self):
        page = """<!-- page: 62; source: page_062.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH HỢP NHẤT
### 17 TIỀN GỬI CỦA KHÁCH HÀNG

#### 17.1 Theo loại tiền gửi

Đơn vị tính: Triệu VND

| | 31.12.2025 | 31.12.2024 |
|---|---:|---:|
| Không kỳ hạn | 100 | 90 |
| Có kỳ hạn | 200 | 180 |

#### 17.2 Theo đối tượng khách hàng

| | 31.12.2025 Triệu VND | 31.12.2024 Triệu VND |
|---|---:|---:|
| Cá nhân | 250 | 220 |
| Doanh nghiệp | 50 | 50 |
"""
        tables = extract_financial_note_tables(
            ((62, page),),
            document_version_id="sha256:test",
            industry_profile="bank",
        )

        self.assertEqual(len(tables), 2)
        self.assertEqual(tables[0].note_number, "17.1")
        self.assertEqual(tables[0].unit, "Triệu VND")
        self.assertEqual(tables[0].unit_source, "explicit_near_table")
        self.assertEqual(tables[0].table_family, "customer_deposits")
        self.assertEqual(tables[0].row_labels, ("Không kỳ hạn", "Có kỳ hạn"))
        self.assertEqual(tables[1].note_number, "17.2")
        self.assertNotEqual(tables[0].table_id, tables[1].table_id)
        self.assertIn("| Cá nhân | 250 | 220 |", tables[1].raw_markdown)

    def test_accepts_source_declaration_without_the_word_tinh(self):
        page = """<!-- page: 9; source: page_009.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 10 PHẢI THU NGẮN HẠN KHÁC
Đơn vị: triệu đồng
| Chỉ tiêu | 2025 | 2024 |
|---|---:|---:|
| Khác | 100 | 90 |
"""
        table = extract_financial_note_tables(
            ((9, page),),
            document_version_id="sha256:unit-declaration",
        )[0]
        self.assertEqual(table.unit, "triệu đồng")
        self.assertEqual(table.unit_source, "explicit_near_table")

    def test_continuation_page_keeps_note_group_without_company_template(self):
        pages = (
            (
                48,
                """THUYẾT MINH BÁO CÁO TÀI CHÍNH HỢP NHẤT
### 7. CÁC LOẠI TÀI SẢN TÀI CHÍNH
#### 7.1 Tài sản tài chính FVTPL
| | Giá gốc | Giá trị hợp lý |
|---|---:|---:|
| HPG | 100 | 110 |
""",
            ),
            (
                49,
                """THUYẾT MINH BÁO CÁO TÀI CHÍNH (tiếp theo)
| | Giá gốc | Giá trị hợp lý |
|---|---:|---:|
| MBB | 200 | 205 |
""",
            ),
        )
        tables = extract_financial_note_tables(
            pages,
            document_version_id="sha256:ssi",
            industry_profile="securities",
        )

        self.assertEqual(len(tables), 2)
        self.assertEqual(tables[0].group_key, tables[1].group_key)
        self.assertEqual(tables[1].note_number, "7.1")
        self.assertEqual(tables[1].table_family, "securities_portfolio")

    def test_family_is_soft_and_handles_company_wording_variants(self):
        self.assertEqual(classify_table_family("10. HÀNG TỒN KHO"), "inventory")
        self.assertEqual(classify_table_family("Inventories and provision"), "inventory")
        self.assertEqual(
            classify_table_family("Thông tin báo cáo các bộ phận theo lĩnh vực kinh doanh"),
            "segment_information",
        )
        self.assertEqual(
            classify_table_family(
                "10.4 Phân tích dư nợ cho vay theo ngành"
            ),
            "loans_and_credit_quality",
        )

    def test_reporting_profile_is_layered_and_period_aware(self):
        profile = detect_financial_reporting_profile(
            """
            B09a-DN/HN
            Thông tư số 99/2025/TT-BTC
            Thông tư số 202/2014/TT-BTC
            Thông tư số 43/2026/TT-BTC
            Thông tư số 199/2014/TT-BTC
            """,
            period_end="2026-03-31",
        )
        self.assertEqual(profile.industry_family, "insurance")
        self.assertEqual(profile.base_regime, "tt99_2025")
        self.assertEqual(
            profile.consolidation_regime,
            "tt202_2014_amended_by_tt43_2026",
        )

    def test_specialized_form_overrides_general_enterprise_profile(self):
        bank = detect_financial_reporting_profile(
            "Mẫu B05/TCTD-HN theo Thông tư số 49/2014/TT-NHNN",
            period_end="2025-12-31",
        )
        securities = detect_financial_reporting_profile(
            "B09-CTCK theo Thông tư số 210/2014/TT-BTC",
            period_end="2025-12-31",
        )
        self.assertEqual(bank.industry_family, "credit_institution")
        self.assertEqual(bank.base_regime, "tctd_financial_reporting")
        self.assertEqual(securities.industry_family, "securities_company")

    def test_large_table_segments_repeat_header_but_keep_source_anchors(self):
        rows = "\n".join(f"| Chỉ tiêu {index} | {index} | {index - 1} |" for index in range(25))
        page = f"""<!-- page: 20; source: page_020.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 12 HÀNG TỒN KHO
Đơn vị tính: triệu VND
| Chỉ tiêu | 2025 | 2024 |
|---|---:|---:|
{rows}
"""
        table = extract_financial_note_tables(
            ((20, page),),
            document_version_id="sha256:fixture",
        )[0]
        segments = segment_financial_note_table(table, max_data_rows=10)
        self.assertEqual(len(segments), 3)
        self.assertTrue(segments[1].retrieval_markdown.startswith("| Chỉ tiêu |"))
        self.assertFalse(segments[1].raw_source_markdown.startswith("| Chỉ tiêu |"))
        self.assertGreater(segments[1].source_line_start, segments[0].source_line_start)

    def test_table_evidence_requires_row_period_and_unit(self):
        page = """<!-- page: 20; source: page_020.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 12 HÀNG TỒN KHO
Đơn vị tính: triệu VND
| Chỉ tiêu | 2025 | 2024 |
|---|---:|---:|
| Nguyên vật liệu | (1.200) | 900 |
"""
        table = extract_financial_note_tables(
            ((20, page),),
            document_version_id="sha256:fixture",
        )[0]
        verified = verify_table_evidence(
            table,
            row_label="Nguyên vật liệu",
            period_label="2025",
        )
        missing = verify_table_evidence(table, row_label="Thành phẩm")
        self.assertEqual(verified.decision, "verified")
        self.assertIn("(1.200)", verified.matched_source_line)
        self.assertEqual(missing.decision, "not_found")

    def test_table_evidence_resolves_row_and_header_semantics_without_table_default(self):
        pages = (
            (
                20,
                """THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 3 CHÍNH SÁCH
| Xếp hạng | Phân loại |
|---|---|
| Xếp hạng tín dụng C | Nhóm 4: Nợ nghi ngờ |

| Mã | Số lượng chứng quyền |
|---|---:|
| CVPB2512 | 1.333.100 |

| Chỉ tiêu | Thời gian |
|---|---|
| Tài sản cố định khác | 3 - 8 năm |
""",
            ),
        )
        tables = extract_financial_note_tables(
            pages,
            document_version_id="sha256:row-semantics",
        )
        categorical = verify_table_evidence(
            tables[0],
            row_label="Xếp hạng tín dụng C",
        )
        count = verify_table_evidence(tables[1], row_label="CVPB2512")
        duration = verify_table_evidence(
            tables[2],
            row_label="Tài sản cố định khác",
        )
        self.assertEqual(categorical.unit_source, "categorical_row")
        self.assertEqual(count.resolved_unit, "count")
        self.assertEqual(count.unit_source, "header_semantic")
        self.assertEqual(duration.resolved_unit, "năm")
        self.assertTrue(all(row.decision == "verified" for row in (categorical, count, duration)))

    def test_page_table_v2_keeps_parent_pages_and_adds_child_chunks(self):
        source = financial_markdown().replace(
            "## BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT",
            """THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 12 HÀNG TỒN KHO
Đơn vị tính: triệu VND
| Chỉ tiêu | 2025 | 2024 |
|---|---:|---:|
| Nguyên vật liệu | 100 | 90 |

## BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT""",
        )
        parsed = parse_financial_markdown(
            source.encode("utf-8"),
            "ACB__2025-12-31__HN__ANNUAL_AUDITED.md",
        )
        chunks = build_chunks(
            parsed,
            "sha256:fixture",
            chunker_version=PAGE_TABLE_CHUNKER_VERSION,
        )
        parents = [chunk for chunk in chunks if chunk.section_type != "financial_note_table"]
        children = [chunk for chunk in chunks if chunk.section_type == "financial_note_table"]
        self.assertEqual(len(parents), 2)
        self.assertGreaterEqual(len(children), 1)
        inventory = next(
            chunk for chunk in children if chunk.metadata["table_family"] == "inventory"
        )
        self.assertEqual(inventory.metadata["parent_page_chunk_id"], parents[1].chunk_id)
        self.assertEqual(inventory.metadata["chunker_version"], PAGE_TABLE_CHUNKER_VERSION)
        self.assertEqual(
            inventory.metadata["table_contract"]["document_version_id"],
            "sha256:fixture",
        )
        self.assertEqual(
            inventory.metadata["table_contract"]["raw_markdown"],
            inventory.metadata["raw_source_markdown"],
        )

    def test_page_table_v2_bounds_child_section_path_for_database_contract(self):
        long_title = ("HÀNG TỒN KHO " * 50).strip()
        source = financial_markdown().replace(
            "## BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT",
            f"""THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 12 {long_title}
Đơn vị tính: triệu VND
| Chỉ tiêu | 2025 |
|---|---:|
| Nguyên vật liệu | 100 |

## BÁO CÁO KẾT QUẢ HOẠT ĐỘNG KINH DOANH HỢP NHẤT""",
        )
        parsed = parse_financial_markdown(
            source.encode("utf-8"),
            "ACB__2025-12-31__HN__ANNUAL_AUDITED.md",
        )
        children = [
            chunk
            for chunk in build_chunks(
                parsed,
                "sha256:long-section-path",
                chunker_version=PAGE_TABLE_CHUNKER_VERSION,
            )
            if chunk.section_type == "financial_note_table"
        ]
        self.assertTrue(children)
        self.assertTrue(all(len(chunk.section_path) <= 500 for chunk in children))


class FinancialNoteCellEvidenceTests(SimpleTestCase):
    def test_normalizes_sign_thousands_decimal_and_multiplier(self):
        negative = parse_financial_cell_value("(1.200)", unit="triệu VND")
        decimal = parse_financial_cell_value("1.234,50", unit="VND")
        ambiguous_dash = parse_financial_cell_value("-", unit="VND")
        self.assertEqual(negative.status, CellValueStatus.NUMERIC)
        self.assertEqual(negative.normalized, "-1200")
        self.assertEqual(negative.scaled_value, "-1200000000")
        self.assertEqual(negative.sign, -1)
        self.assertEqual(decimal.normalized, "1234.50")
        self.assertEqual(ambiguous_dash.status, CellValueStatus.REVIEW_REQUIRED)

    def test_extracts_row_column_period_unit_and_exact_citation(self):
        page = """<!-- page: 20; source: page_020.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 12 HÀNG TỒN KHO
Đơn vị: triệu VND
| Chỉ tiêu | 31.12.2025 | 31.12.2024 |
|---|---:|---:|
| Nguyên vật liệu | (1.200) | 900 |
"""
        table = extract_financial_note_tables(
            ((20, page),),
            document_version_id="sha256:cell-fixture",
        )[0]
        cells = extract_table_cell_evidence(
            table,
            document_version_id="sha256:cell-fixture",
        )
        current = cells[0]
        self.assertEqual(len(cells), 2)
        self.assertEqual(current.row_path, ("Nguyên vật liệu",))
        self.assertEqual(current.column_path, ("31.12.2025",))
        self.assertEqual(current.period_end, "2025-12-31")
        self.assertEqual(current.unit, "triệu VND")
        self.assertEqual(current.value_normalized, "-1200")
        self.assertEqual(current.value_scaled, "-1200000000")
        self.assertEqual(current.source_line, table.source_line_start + 2)
        self.assertEqual(
            current.citation_text,
            "| Nguyên vật liệu | (1.200) | 900 |",
        )

    def test_reference_column_is_never_emitted_as_financial_value(self):
        page = """<!-- page: 7; source: page_007.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 8. CHỨNG KHOÁN KINH DOANH
Đơn vị: triệu VND
| Mục | Chỉ tiêu | Thuyết minh | 31/03/2026 | 31/12/2025 |
|---|---|---:|---:|---:|
| IV. | Chứng khoán kinh doanh | 8 | 490.537 | 21.955.775 |
"""
        table = extract_financial_note_tables(
            ((7, page),),
            document_version_id="sha256:reference-column",
        )[0]
        cells = extract_table_cell_evidence(
            table,
            document_version_id="sha256:reference-column",
        )
        self.assertEqual(len(cells), 2)
        self.assertNotIn("8", {cell.value_raw for cell in cells})
        self.assertEqual(
            {cell.period_end for cell in cells},
            {"2026-03-31", "2025-12-31"},
        )

    def test_document_period_applies_only_to_current_balance_column(self):
        page = """<!-- page: 20; source: page_020.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 5. TIỀN
Đơn vị: triệu VND
| Chỉ tiêu | Số cuối kỳ | Số đầu kỳ |
|---|---:|---:|
| Tiền mặt | 120 | 100 |
"""
        table = extract_financial_note_tables(
            ((20, page),),
            document_version_id="sha256:document-period",
        )[0]
        cells = extract_table_cell_evidence(
            table,
            document_version_id="sha256:document-period",
            document_period_end="2026-03-31",
        )
        self.assertEqual(cells[0].period_end, "2026-03-31")
        self.assertEqual(cells[1].period_end, "")

    def test_row_unit_overrides_unknown_table_unit(self):
        page = """<!-- page: 72; source: page_072.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 34 LÃI CƠ BẢN TRÊN CỔ PHIẾU
| Chỉ tiêu | Năm 2025 |
|---|---:|
| Lợi nhuận dùng để tính EPS (Triệu VND) | 15.524.699 |
| EPS (VND/cổ phiếu) | 3.022 |
"""
        table = extract_financial_note_tables(
            ((72, page),),
            document_version_id="sha256:eps-fixture",
        )[0]
        cells = extract_table_cell_evidence(
            table,
            document_version_id="sha256:eps-fixture",
        )
        self.assertEqual(cells[0].unit, "Triệu VND")
        self.assertEqual(cells[0].unit_source, "explicit_row")
        self.assertEqual(cells[1].unit.casefold(), "vnd/cổ phiếu")
        self.assertEqual(cells[1].value_normalized, "3022")

    def test_period_words_are_not_misclassified_as_measurement_units(self):
        page = """<!-- page: 12; source: page_012.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 8 CHI PHÍ BÁN HÀNG
| Chỉ tiêu | Năm 2025 | Năm 2024 |
|---|---:|---:|
| Chi phí bán hàng | 120 | 100 |
"""
        table = extract_financial_note_tables(
            ((12, page),),
            document_version_id="sha256:period-is-not-unit",
        )[0]
        cells = extract_table_cell_evidence(
            table,
            document_version_id="sha256:period-is-not-unit",
        )
        self.assertEqual(cells[0].unit, "")
        self.assertEqual(cells[0].unit_source, "unknown")

    def test_column_scale_outweighs_currency_denomination_in_row_label(self):
        page = """<!-- page: 50; source: page_050.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 21 TIỀN GỬI CỦA KHÁCH HÀNG
| Chỉ tiêu | 31/12/2025 <br> Triệu VND |
|---|---:|
| Tiền gửi có kỳ hạn bằng VND | 93.471.334 |
"""
        table = extract_financial_note_tables(
            ((50, page),),
            document_version_id="sha256:scale-before-denomination",
        )[0]
        cells = extract_table_cell_evidence(
            table,
            document_version_id="sha256:scale-before-denomination",
        )
        self.assertEqual(cells[0].unit, "Triệu VND")
        self.assertEqual(cells[0].unit_source, "explicit_column")
        self.assertEqual(cells[0].value_scaled, "93471334000000")

    def test_accounting_monetary_unit_heading_is_not_a_table_unit_declaration(self):
        page = """<!-- page: 30; source: page_030.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 2- Accounting monetary unit: The Group maintains its records in VND.
### 3- Trade receivables
| Item | 31/03/2026 |
|---|---:|
| Customer A | 120 |
"""
        table = extract_financial_note_tables(
            ((30, page),),
            document_version_id="sha256:heading-is-not-unit",
        )[0]
        self.assertEqual(table.unit, "")
        self.assertEqual(table.unit_source, "unknown")


class FinancialNoteQueryPlannerTests(SimpleTestCase):
    def setUp(self):
        self.planner = FinancialNoteQueryPlannerV1()

    def test_composition_routes_to_multi_table_without_forced_clarification(self):
        plan = self.planner.plan(
            "Cơ cấu hàng tồn kho của HPG gồm những khoản mục nào?",
            candidate_table_count=4,
        )
        self.assertEqual(plan.intent, NoteQueryIntent.COMPOSITION)
        self.assertIn(NoteEvidenceObligation.MULTI_TABLE, plan.obligations)
        self.assertEqual(plan.inferred_table_families, ("inventory",))
        self.assertFalse(plan.clarification_required)

    def test_cell_selector_returns_two_periods_for_comparison(self):
        page = """<!-- page: 20; source: page_020.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 12 HÀNG TỒN KHO
Đơn vị: triệu VND
| Chỉ tiêu | 31.12.2025 | 31.12.2024 |
|---|---:|---:|
| Nguyên vật liệu | 1.200 | 900 |
"""
        table = extract_financial_note_tables(
            ((20, page),),
            document_version_id="sha256:selector",
        )[0]
        cells = extract_table_cell_evidence(
            table,
            document_version_id="sha256:selector",
        )
        query = "So sánh nguyên vật liệu giữa năm 2025 và 2024"
        plan = self.planner.plan(query, exact_row_match_count=1)
        result = FinancialNoteCellSelectorV1().select(query, plan, cells)
        self.assertEqual(result.status, CellSelectionStatus.READY)
        self.assertEqual(len(result.evidence), 2)

    def test_cell_selector_accepts_sentence_starting_with_trong(self):
        page = """<!-- page: 20; source: page_020.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 12 HÀNG TỒN KHO
Đơn vị: triệu VND
| Chỉ tiêu | 31.03.2026 |
|---|---:|
| Nguyên vật liệu | 1.200 |
"""
        table = extract_financial_note_tables(
            ((20, page),),
            document_version_id="sha256:leading-trong",
        )[0]
        cells = extract_table_cell_evidence(
            table,
            document_version_id="sha256:leading-trong",
        )
        query = (
            "Trong thuyết minh BCTC quý 1/2026, "
            "nguyên vật liệu là bao nhiêu?"
        )
        plan = self.planner.plan(query)
        result = FinancialNoteCellSelectorV1().select(query, plan, cells)
        self.assertEqual(result.status, CellSelectionStatus.READY)
        self.assertEqual(result.evidence[0].value_raw, "1.200")

    def test_cell_selector_ignores_parenthetical_numeric_spelling_aids(self):
        page = """<!-- page: 20; source: page_020.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 4.12 CÁC KHOẢN PHẢI THU
Đơn vị: triệu VND
| Tuổi nợ | 31.03.2026 |
|---|---:|
| Từ sáu (06) tháng đến dưới một (01) năm | 1.200 |
"""
        table = extract_financial_note_tables(
            ((20, page),),
            document_version_id="sha256:parenthetical-number",
        )[0]
        cells = extract_table_cell_evidence(
            table,
            document_version_id="sha256:parenthetical-number",
        )
        query = "Trong thuyết minh, khoản từ sáu tháng đến dưới một năm là bao nhiêu?"
        result = FinancialNoteCellSelectorV1().select(
            query,
            self.planner.plan(query),
            cells,
        )
        self.assertEqual(result.status, CellSelectionStatus.READY)
        self.assertEqual(result.evidence[0].value_raw, "1.200")

    def test_answer_composer_preserves_claims_and_computes_decimal_delta(self):
        page = """<!-- page: 20; source: page_020.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 12 HÀNG TỒN KHO
Đơn vị: triệu VND
| Chỉ tiêu | 31.12.2025 | 31.12.2024 |
|---|---:|---:|
| Nguyên vật liệu | 1.200 | 900 |
"""
        table = extract_financial_note_tables(
            ((20, page),),
            document_version_id="sha256:composer",
        )[0]
        cells = extract_table_cell_evidence(
            table,
            document_version_id="sha256:composer",
        )
        query = (
            "So sánh Nguyên vật liệu giữa 31.12.2025 và 31.12.2024 "
            "trong 12 HÀNG TỒN KHO."
        )
        plan = self.planner.plan(query)
        selection = FinancialNoteCellSelectorV1().select(query, plan, cells)
        answer = FinancialNoteAnswerComposerV1().compose(query, plan, selection)
        self.assertEqual(answer.state, "full")
        self.assertEqual(answer.claims[0]["value_raw"], "1.200")
        self.assertEqual(answer.claims[0]["value_scaled"], "1200000000")
        self.assertIn("300.000.000", answer.text)
        self.assertEqual(answer.evidence[0]["source_type"], "financial_note_cell")

    def test_cell_selector_abstains_for_missing_period(self):
        page = """<!-- page: 20; source: page_020.png -->
THUYẾT MINH BÁO CÁO TÀI CHÍNH
### 12 HÀNG TỒN KHO
Đơn vị: triệu VND
| Chỉ tiêu | 31.12.2025 |
|---|---:|
| Nguyên vật liệu | 1.200 |
"""
        table = extract_financial_note_tables(
            ((20, page),),
            document_version_id="sha256:selector-missing",
        )[0]
        cells = extract_table_cell_evidence(
            table,
            document_version_id="sha256:selector-missing",
        )
        query = "Nguyên vật liệu năm 2026 là bao nhiêu?"
        plan = self.planner.plan(query, exact_row_match_count=1)
        result = FinancialNoteCellSelectorV1().select(query, plan, cells)
        self.assertEqual(result.status, CellSelectionStatus.INSUFFICIENT_EVIDENCE)
        self.assertEqual(result.reason, "requested_period_not_found")

    def test_generic_source_trace_requires_clarification_when_many_rows_match(self):
        plan = self.planner.plan(
            "Tìm nguồn và số trang cho Tổng cộng của ACB",
            exact_row_match_count=12,
            candidate_table_count=12,
        )
        self.assertEqual(plan.intent, NoteQueryIntent.SOURCE_TRACE)
        self.assertTrue(plan.underspecified)
        self.assertTrue(plan.clarification_required)
        self.assertIn("generic_row_term", plan.reasons)
        self.assertIn("multiple_exact_row_matches", plan.reasons)

    def test_specific_comparison_requires_cell_and_source(self):
        plan = self.planner.plan(
            "So sánh nguyên vật liệu của HPG giữa năm 2025 và 2024",
            exact_row_match_count=1,
        )
        self.assertEqual(plan.intent, NoteQueryIntent.COMPARISON)
        self.assertEqual(
            plan.obligations,
            (NoteEvidenceObligation.CELL, NoteEvidenceObligation.ROW, NoteEvidenceObligation.SOURCE),
        )
        self.assertFalse(plan.clarification_required)
