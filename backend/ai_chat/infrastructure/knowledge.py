from __future__ import annotations

import re
import unicodedata
from dataclasses import replace
from datetime import date, datetime

from django.conf import settings

from ai_chat.domain.contracts import Answer, AnswerRequirements, AuthorizationContext, EvidenceReceipt, Obligation
from ai_chat.application.report_periods import resolve_qualitative_report_period
from ai_knowledge.application.answering import FinancialNoteAnswerComposerV1
from ai_knowledge.application.cell_evidence import extract_table_cell_evidence
from ai_knowledge.application.cell_selection import FinancialNoteCellSelectorV1
from ai_knowledge.application.lexical_reranking import (
    prioritize_financial_note_details,
    prioritize_financial_table_families,
    rerank_financial_table_candidates,
)
from ai_knowledge.application.note_query_planner import FinancialNoteQueryPlannerV1
from ai_knowledge.application.note_tables import FinancialNoteTable
from ai_knowledge.application.ports import RetrievalFilter
from ai_knowledge.application.source_temporal import column_matches_period_kind, publication_within_cutoff
from ai_knowledge.application.grounded_generation import GroundedAnswerRenderer
from ai_knowledge.application.query_planner_v2 import FinancialQueryPlannerV2
from ai_knowledge.application.coordinate_resolver import (
    FinancialCoordinateResolver,
)
from ai_knowledge.application.financial_coordinates import ResolutionStatus
from ai_knowledge.application.table_candidates import (
    HierarchicalTableCandidateBuilder,
    candidate_table_families,
)
from ai_knowledge.application.table_execution import (
    ExecutionStatus,
    FinancialTableExecutor,
)
from ai_knowledge.application.typed_query import (
    FinancialOperation,
    QueryConstraint,
    QueryPlanningContext,
)
from ai_chat.application.qualitative_documents import ExtractiveDocumentAdapter, is_qualitative_request
from ai_chat.infrastructure.canonical_retrieval import canonical_table_plan
from ai_knowledge.application.verified_claims import VerifiedClaimLedger
from ai_knowledge.infrastructure.repository import DjangoKnowledgeSearchRepository
from clawdata.financial_facts import resolve_metric_keys as resolve_financial_metric_keys
from ai_chat.infrastructure.hybrid_retrieval import chat_search_repository


_DATE_RE = re.compile(
    r"\b(?P<day>\d{1,2})[./-](?P<month>\d{1,2})[./-](?P<year>\d{4})\b"
)
_WRITTEN_DATE_RE = re.compile(
    r"\bngay\s+\d{1,2}\s+thang\s+\d{1,2}\s+nam\s+20\d{2}\b"
)
_QUARTER_RE = re.compile(r"\b(?:q|quy)\s*(?P<quarter>[1-4])\s*(?:nam\s*)?(?P<year>20\d{2})\b")
_YEAR_RE = re.compile(r"\bnam\s+(?P<year>20\d{2})\b")
_BARE_YEAR_RE = re.compile(r"(?<!\d)(?P<year>20\d{2})(?!\d)")
_ANNUAL_REPORT_RE = re.compile(
    r"\b(?:"
    r"bctc|bao cao tai chinh|bao cao kiem toan|kiem toan"
    r")\b.{0,40}\bnam\s+(?P<year>20\d{2})\b"
)


def _fold(value: str) -> str:
    translated = str(value).translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


_STRICT_DOCUMENT_METRIC_SUBJECTS: dict[str, tuple[str, ...]] = {
    # Common statement surface forms.  These are evidence labels, not canned
    # answers: a typed claim still has to carry a matching source cell.
    "net_income_after_tax": (
        "lợi nhuận sau thuế",
        "lợi nhuận trong năm",
        "lãi ròng sau thuế",
        "net income",
        "net profit",
        "profit after tax",
    ),
    "net_revenue": (
        "doanh thu thuần",
        "doanh thu ban hang va cung cap dich vu thuan",
        "net revenue",
    ),
}


def _typed_claims_match_guarded_metrics(text: str, claims: tuple[dict, ...]) -> bool:
    """Reject verified cells whose row semantics contradict the user metric.

    Cell-level verification proves that a value came from a published cell; it
    does not by itself prove that retrieval selected the requested row.  R1 and
    R2 therefore share the canonical metric resolver, while this guard checks
    the selected R2 subject before a claim can be promoted to ``full``.
    """
    metric_keys, _unknown = resolve_financial_metric_keys(None, user_message=text)
    guarded = [key for key in metric_keys if key in _STRICT_DOCUMENT_METRIC_SUBJECTS]
    subjects = tuple(_fold(str(claim.get("subject") or "")) for claim in claims)
    canonical_match = all(
        any(
            _fold(alias) in subject
            for subject in subjects
            for alias in _STRICT_DOCUMENT_METRIC_SUBJECTS[key]
        )
        for key in guarded
    )
    if not canonical_match:
        return False
    folded_text = _fold(text)
    # A table-family match is not enough for an aggregate question.  For
    # example, "Hàng hóa" is a component of inventory and cannot be promoted
    # as the total "Hàng tồn kho" value.
    if "hang ton kho" in folded_text and not any(
        "hang ton kho" in subject for subject in subjects
    ):
        return False
    return True


def _typed_claim_guard_failure(text: str, claims: tuple[dict, ...]) -> str | None:
    if not _typed_claims_match_guarded_metrics(text, claims):
        return "metric_mismatch"
    requested_period = _requested_period(text)
    if requested_period is not None:
        claim_periods: list[date] = []
        for claim in claims:
            raw = str(claim.get("period") or "")
            try:
                claim_periods.append(date.fromisoformat(raw))
            except ValueError:
                return "period_unverifiable"
        if claim_periods and any(period != requested_period for period in claim_periods):
            return "period_mismatch"
    requested_scope = _requested_consolidation(text)
    if requested_scope is not None:
        expected = "consolidated" if requested_scope else "separate"
        scopes = tuple(_fold(str(claim.get("scope") or "")) for claim in claims)
        if not scopes or any(scope != expected for scope in scopes):
            return "scope_mismatch"
    return None


def _requested_period(text: str) -> date | None:
    match = _DATE_RE.search(text)
    if match:
        try:
            return date(
                int(match.group("year")),
                int(match.group("month")),
                int(match.group("day")),
            )
        except ValueError:
            return None
    folded = _fold(text)
    quarter = _QUARTER_RE.search(folded)
    if quarter:
        year = int(quarter.group("year"))
        month = int(quarter.group("quarter")) * 3
        day = {3: 31, 6: 30, 9: 30, 12: 31}[month]
        return date(year, month, day)
    annual = _YEAR_RE.search(folded)
    if annual:
        return date(int(annual.group("year")), 12, 31)
    bare_year = _BARE_YEAR_RE.search(folded)
    if bare_year:
        return date(int(bare_year.group("year")), 12, 31)
    return None


def _requested_report_type(text: str) -> str | None:
    folded = _fold(text)
    if _QUARTER_RE.search(folded):
        return "quarterly_financial_statement"
    if _ANNUAL_REPORT_RE.search(folded):
        return "annual_audited_financial_statement"
    return None


def _requested_document_period(text: str) -> date | None:
    """Return an explicitly named report period, never a table-cell date."""
    folded = _fold(text)
    # A date may identify a requested table column (for example an opening
    # balance) rather than the filing that contains it.  Keep searching across
    # eligible documents and let coordinate resolution enforce the cell date.
    if _DATE_RE.search(text) or _WRITTEN_DATE_RE.search(folded):
        return None
    quarter = _QUARTER_RE.search(folded)
    if quarter:
        year = int(quarter.group("year"))
        month = int(quarter.group("quarter")) * 3
        day = {3: 31, 6: 30, 9: 30, 12: 31}[month]
        return date(year, month, day)
    annual = _ANNUAL_REPORT_RE.search(folded)
    if annual:
        return date(int(annual.group("year")), 12, 31)
    bare_year = _BARE_YEAR_RE.search(folded)
    if bare_year:
        return date(int(bare_year.group("year")), 12, 31)
    return None


def _requested_consolidation(text: str) -> bool | None:
    folded = _fold(text)
    if "hop nhat" in folded:
        return True
    if (
        "bao cao rieng" in folded
        or "bctc rieng" in folded
        or "bao cao tai chinh rieng le" in folded
    ):
        return False
    return None


def _obligation_requirements(obligation: Obligation) -> AnswerRequirements:
    if obligation.requirements is not None:
        return obligation.requirements
    raw = str(obligation.period or "")
    period = None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y"):
        try:
            period = datetime.strptime(raw, fmt).date()
            if fmt == "%Y":
                period = date(period.year, 12, 31)
            break
        except ValueError:
            continue
    return AnswerRequirements(requested_period=period, operation=obligation.operation)


def _canonical_periods(requirements: AnswerRequirements) -> tuple[str, ...]:
    periods = requirements.requested_periods
    if not periods and requirements.requested_period is not None:
        periods = (requirements.requested_period,)
    if not periods and requirements.operation in {"comparison", "period_comparison"}:
        periods = tuple(value for value in (
            requirements.requested_period_from, requirements.requested_period_to
        ) if value is not None)
    return tuple(dict.fromkeys(value.isoformat() for value in periods))


def _qualitative_path(text, obligation=None):
    requirements = getattr(obligation, "requirements", None)
    if requirements is not None:
        if requirements.metric_keys:
            return False
        if requirements.qualitative_concept:
            return True
    return is_qualitative_request(text)


def _canonical_filter(requirements, *, ticker, auth, corpus_id, section_types=()):
    periods = _canonical_periods(requirements)
    cutoff = date.fromisoformat(requirements.knowledge_as_of) if requirements.knowledge_as_of else None
    qualitative = not section_types
    exact_document_period = date.fromisoformat(periods[0]) if qualitative and len(periods) == 1 else None
    return RetrievalFilter(
        tenant_key=auth.tenant_key, corpus_id=corpus_id, ticker=ticker,
        # A canonical observation date is a cell constraint. A later admitted
        # document may contain that cell; its official date is checked separately.
        period_end=exact_document_period,
        period_end_from=(None if exact_document_period else min(date.fromisoformat(value) for value in periods) if periods else requirements.requested_period_from),
        period_end_to=(requirements.requested_period_to if qualitative and not exact_document_period else None),
        consolidated=(requirements.requested_scope == "consolidated" if requirements.requested_scope is not None else None),
        answer_eligible_only=True, section_types=section_types,
        knowledge_as_of=cutoff,
    )


class DjangoFinancialNoteKnowledgeRepository:
    """Feature-gated lexical R2 adapter; no embedding model is loaded in ASGI."""

    def __init__(
        self,
        repository: DjangoKnowledgeSearchRepository | None = None,
        *,
        corpus_id: str | None = None,
    ):
        self.repository = repository if repository is not None else chat_search_repository()
        self.corpus_id = corpus_id or str(
            getattr(settings, "AI_KNOWLEDGE_CORPUS_ID", "vn100-r2")
        )
        self.planner = FinancialNoteQueryPlannerV1()
        self.selector = FinancialNoteCellSelectorV1()
        self.composer = FinancialNoteAnswerComposerV1()

    @staticmethod
    def _table(chunk) -> FinancialNoteTable | None:
        metadata = chunk.metadata or {}
        contract = metadata.get("table_contract") or {}
        raw = str(contract.get("raw_markdown") or "")
        table_id = str(contract.get("table_id") or "")
        group_key = str(contract.get("table_group_key") or "")
        if not raw or not table_id or not group_key:
            return None
        return FinancialNoteTable(
            table_id=table_id,
            group_key=group_key,
            page_start=int(contract.get("page_start") or chunk.page_start or 0),
            page_end=int(contract.get("page_end") or chunk.page_end or 0),
            table_ordinal_on_page=int(
                metadata.get("table_ordinal_on_page") or 0
            ),
            note_number=str(contract.get("note_number") or ""),
            note_title=str(contract.get("note_title") or ""),
            table_title=str(contract.get("table_title") or ""),
            table_family=str(contract.get("table_family") or "other_financial_note"),
            industry_profile=str(
                (contract.get("reporting_profile") or {}).get(
                    "industry_family",
                    "unknown",
                )
            ),
            unit=str(contract.get("unit") or ""),
            unit_source=str(contract.get("unit_source") or "unknown"),
            column_labels=tuple(contract.get("column_labels") or ()),
            row_labels=tuple(contract.get("row_labels") or ()),
            source_line_start=int(contract.get("source_line_start") or 0),
            source_line_end=int(contract.get("source_line_end") or 0),
            row_count=int(contract.get("row_count") or 0),
            column_count=int(contract.get("column_count") or 0),
            raw_markdown=raw,
            extractor_version=str(
                contract.get("extractor_version")
                or "financial-note-table-extractor/v1"
            ),
        )

    def answer(
        self,
        text: str,
        *,
        ticker: str,
        auth: AuthorizationContext,
        obligation: Obligation | None = None,
    ) -> Answer | None:
        if obligation is not None:
            return Answer("review_required", "Adapter tài liệu V1 chưa hỗ trợ đầy đủ hợp đồng yêu cầu chuẩn.", "document_explanation", degradation="canonical_requirements_unsupported_v1")
        plan = self.planner.plan(text)
        requested_period = _requested_period(text)
        rows = []
        seen = set()
        filters = RetrievalFilter(
            tenant_key=auth.tenant_key,
            corpus_id=self.corpus_id,
            ticker=ticker,
            period_end=requested_period,
            report_type=_requested_report_type(text),
            consolidated=_requested_consolidation(text),
            answer_eligible_only=True,
            section_types=("financial_note_table",),
        )
        filter_candidates = [filters]
        if filters.report_type:
            filter_candidates.append(
                RetrievalFilter(
                    tenant_key=filters.tenant_key,
                    corpus_id=filters.corpus_id,
                    ticker=filters.ticker,
                    period_end=filters.period_end,
                    consolidated=filters.consolidated,
                    answer_eligible_only=filters.answer_eligible_only,
                    section_types=filters.section_types,
                )
            )
        for active_filters in filter_candidates:
            for variant in plan.retrieval_queries:
                for chunk in self.repository.search_text(
                    variant,
                    active_filters,
                    limit=50,
                ):
                    if chunk.chunk_id not in seen:
                        seen.add(chunk.chunk_id)
                        rows.append(chunk)
            if rows:
                break
        rows = list(
            prioritize_financial_note_details(
                prioritize_financial_table_families(
                    rerank_financial_table_candidates(
                        text,
                        tuple(rows),
                        limit=30,
                    ),
                    plan.inferred_table_families,
                )
            )
        )
        tables: dict[str, tuple[FinancialNoteTable, str, str]] = {}
        for row in rows:
            table = self._table(row)
            if table is not None:
                tables.setdefault(
                    table.table_id,
                    (table, row.document_version_id, row.period_end),
                )
        if not tables:
            return None
        deduplicated_evidence = {}
        for table, document_version_id, document_period_end in tables.values():
            for cell in extract_table_cell_evidence(
                table,
                document_version_id=document_version_id,
                document_period_end=document_period_end,
            ):
                identity = (
                    cell.document_version_id,
                    cell.table_group_key,
                    cell.row_path,
                    cell.column_path,
                    cell.value_raw,
                )
                deduplicated_evidence.setdefault(identity, cell)
        evidence = tuple(deduplicated_evidence.values())
        selection = self.selector.select(text, plan, evidence)
        composed = self.composer.compose(text, plan, selection)
        return Answer(
            state=composed.state,
            capability_id="document_explanation",
            text=composed.text,
            claims=composed.claims,
            evidence=tuple(
                EvidenceReceipt(
                    evidence_id=row["evidence_id"],
                    source_type=row["source_type"],
                    source_ref=row["source_ref"],
                    claim_scope=row["claim_scope"],
                    metadata=row["metadata"],
                )
                for row in composed.evidence
            ),
            degradation=composed.degradation,
        )


class DjangoFinancialNoteKnowledgeRepositoryV2:
    """Typed-table QA adapter with deterministic execution and fail-closed states."""

    def __init__(
        self,
        repository: DjangoKnowledgeSearchRepository | None = None,
        *,
        corpus_id: str | None = None,
        planner: FinancialQueryPlannerV2 | None = None,
        candidate_builder: HierarchicalTableCandidateBuilder | None = None,
        resolver: FinancialCoordinateResolver | None = None,
        executor: FinancialTableExecutor | None = None,
        renderer: GroundedAnswerRenderer | None = None,
    ):
        self.repository = repository if repository is not None else chat_search_repository()
        self.corpus_id = corpus_id or str(
            getattr(settings, "AI_KNOWLEDGE_CORPUS_ID", "vn100-r2")
        )
        self.planner = planner or FinancialQueryPlannerV2()
        self.candidate_builder = (
            candidate_builder or HierarchicalTableCandidateBuilder()
        )
        self.resolver = resolver or FinancialCoordinateResolver(
            self.candidate_builder
        )
        self.executor = executor or FinancialTableExecutor()
        self.renderer = renderer or GroundedAnswerRenderer()
        self.qualitative = ExtractiveDocumentAdapter(self.repository, corpus_id=self.corpus_id)

    def _tables(self, query, filters, **kwargs):
        search = getattr(self.repository, "search_typed_tables", None)
        if callable(search):
            return search(query, filters, **kwargs)
        return self.repository.iter_typed_tables(filters, **kwargs)

    def _canonical_plan_and_filter(self, text, ticker, auth, obligation):
        requirements = _obligation_requirements(obligation)
        canonical_ticker = (obligation.entities or (ticker,))[0]
        plan = canonical_table_plan(
            self.planner, text, ticker=canonical_ticker, locale=auth.locale,
            requirements=requirements, periods=_canonical_periods(requirements),
        )
        filters = _canonical_filter(
            requirements, ticker=plan.ticker, auth=auth, corpus_id=self.corpus_id,
            # Canonical metrics also live in the primary financial statements.
            # Keep family/cell constraints in the resolver; the section filter
            # must not exclude those already accepted typed tables.
            section_types=("financial_note_table", "balance_sheet", "income_statement", "cash_flow"),
        )
        return plan, filters

    def _with_source_dates(self, answer, filters):
        if filters.knowledge_as_of is None:
            return answer
        if not answer.evidence:
            if answer.state == "insufficient" and answer.degradation in {"no_eligible_cells", "qualitative_no_evidence"}:
                return replace(
                    answer,
                    text="Chưa tìm được nguồn có ngày công bố chính thức đủ điều kiện theo mốc yêu cầu; chưa thể phân biệt thiếu nguồn với thiếu metadata ngày công bố.",
                    degradation="source_cutoff_unverifiable_or_unavailable",
                )
            return answer
        read_dates = getattr(self.repository, "source_publications", None)
        versions = tuple(dict.fromkeys(str(item.metadata.get("document_version_id") or "") for item in answer.evidence))
        dates = read_dates(filters, versions) if callable(read_dates) else {}
        if not all(version and publication_within_cutoff({"official_published_at": dates.get(version)}, filters.knowledge_as_of) for version in versions):
            return Answer(
                "insufficient", "Chưa xác minh được ngày công bố chính thức của mọi nguồn theo mốc yêu cầu.",
                "document_explanation", degradation="source_cutoff_unverifiable",
            )
        return replace(answer, evidence=tuple(replace(
            item, metadata={**item.metadata, "official_published_at": dates[item.metadata["document_version_id"]]},
        ) for item in answer.evidence))

    @staticmethod
    def _with_period_basis(answer, obligation):
        requirements = getattr(obligation, "requirements", None)
        kind = getattr(requirements, "period_kind", None)
        if kind not in {"quarter", "year_to_date", "annual"}:
            return answer
        # The annotation records an observed column property, not a copy of
        # the request. A missing/contradictory source column remains unverified.
        evidence = tuple(replace(receipt, metadata={**receipt.metadata, "period_kind": kind})
            if isinstance(receipt.metadata.get("column_path"), (list, tuple))
            and column_matches_period_kind(receipt.metadata["column_path"], kind)
            else receipt for receipt in answer.evidence)
        return replace(answer, evidence=evidence)

    def answer(
        self,
        text: str,
        *,
        ticker: str,
        auth: AuthorizationContext,
        obligation: Obligation | None = None,
    ) -> Answer:
        # Qualitative/list/entity facts live in page chunks rather than typed
        # financial tables. Dispatch them first, while retaining the existing
        # numeric coordinate path unchanged.
        if _qualitative_path(text, obligation):
            if obligation is None:
                return self.qualitative.answer(text, ticker=ticker, auth=auth)
            requirements = _obligation_requirements(obligation)
            if requirements.unresolved:
                return Answer("review_required", "Yêu cầu còn phần chưa được xác định để truy xuất.", "document_explanation", degradation="canonical_requirements_unresolved")
            filters = _canonical_filter(requirements, ticker=(obligation.entities or (ticker,))[0], auth=auth, corpus_id=self.corpus_id)
            return self._with_source_dates(self.qualitative.answer(text, ticker=filters.ticker, auth=auth,
                retrieval_filter=filters, concept_id=requirements.qualitative_concept), filters)
        requested_report_type = _requested_report_type(text)
        requested_consolidation = _requested_consolidation(text)
        plan = self.planner.plan(
            text,
            QueryPlanningContext(
                ticker=ticker,
                report_type="",
                consolidated=requested_consolidation,
                locale=auth.locale,
            ),
        )
        canonical_filters = None
        if obligation is not None:
            try:
                plan, canonical_filters = self._canonical_plan_and_filter(text, ticker, auth, obligation)
            except ValueError as error:
                return Answer("review_required", "Ràng buộc yêu cầu chưa được adapter tài liệu hỗ trợ đầy đủ.", "document_explanation", degradation=str(error))
        if plan.clarification_required:
            grounded = self.renderer.render_clarification(plan)
            return self._answer(grounded)

        requested_document_period = _requested_document_period(text)
        earliest_cell_period = (
            min(date.fromisoformat(value) for value in plan.periods)
            if plan.periods
            else None
        )
        filters = RetrievalFilter(
            tenant_key=auth.tenant_key,
            corpus_id=self.corpus_id,
            ticker=plan.ticker or ticker,
            period_end=requested_document_period,
            report_type=plan.report_type or requested_report_type,
            consolidated=(
                plan.consolidated
                if plan.consolidated is not None
                else requested_consolidation
            ),
            answer_eligible_only=True,
            section_types=("financial_note_table",),
            period_end_from=(
                earliest_cell_period
                if requested_document_period is None
                else None
            ),
            # An explicit note/table anchor may legitimately refer to the
            # newest annual or prior-period disclosure when the latest
            # quarterly filing does not repeat that table. Retrieve across
            # eligible document periods, then let coordinate resolution pick
            # the newest document that actually contains the anchored table.
            latest_period_only=(
                not plan.periods
                and not plan.explicit_table_title_terms
            ),
        )
        if canonical_filters is not None:
            filters = canonical_filters
        tables = self._tables(
            text, filters,
            limit=50,
            table_families=(
                ()
                if plan.explicit_table_title_terms
                else candidate_table_families(plan.table_families)
            ),
            table_title_terms=plan.table_title_terms,
        )
        resolved_operations = {
            FinancialOperation.POINT_LOOKUP,
            FinancialOperation.MATRIX_LOOKUP,
            FinancialOperation.COMPARISON,
            FinancialOperation.AGGREGATION,
            FinancialOperation.TABLE_SUMMARY,
            FinancialOperation.SOURCE_TRACE,
            FinancialOperation.MULTI_TABLE_COMPOSITION,
        }
        candidates = None
        if plan.operation in resolved_operations:
            resolution = self.resolver.resolve(plan, tables)
            execution = self.executor.execute_resolved(plan, resolution)
        else:
            candidates = self.candidate_builder.build(plan, tables)
            execution = self.executor.execute(plan, candidates)
        fallback_operations = {
            FinancialOperation.POINT_LOOKUP,
            FinancialOperation.ROW_LOOKUP,
            FinancialOperation.COLUMN_LOOKUP,
            FinancialOperation.MATRIX_LOOKUP,
        }
        if (
            execution.status == ExecutionStatus.INSUFFICIENT_EVIDENCE
            and plan.position == "closing"
            and plan.periods
            and plan.operation in fallback_operations
        ):
            opening_constraints = tuple(
                QueryConstraint(
                    dimension=constraint.dimension,
                    value=(
                        "opening"
                        if constraint.dimension == "position"
                        else constraint.value
                    ),
                    required=constraint.required,
                )
                for constraint in plan.column_dimensions
            )
            if not any(
                constraint.dimension == "position"
                for constraint in opening_constraints
            ):
                opening_constraints += (
                    QueryConstraint(
                        dimension="position",
                        value="opening",
                        required=True,
                    ),
                )
            fallback_plan = replace(
                plan,
                position="opening",
                column_dimensions=opening_constraints,
                reasons=plan.reasons + ("opening_cell_fallback",),
            )
            fallback_filters = replace(
                filters,
                period_end=None,
                period_end_from=date.fromisoformat(plan.periods[0]),
            )
            fallback_tables = self._tables(
                text, fallback_filters,
                limit=50,
                table_families=(
                    ()
                    if fallback_plan.explicit_table_title_terms
                    else candidate_table_families(
                        fallback_plan.table_families
                    )
                ),
                table_title_terms=fallback_plan.table_title_terms,
            )
            if fallback_plan.operation in resolved_operations:
                fallback_resolution = self.resolver.resolve(
                    fallback_plan,
                    fallback_tables,
                )
                fallback_execution = self.executor.execute_resolved(
                    fallback_plan,
                    fallback_resolution,
                )
            else:
                fallback_candidates = self.candidate_builder.build(
                    fallback_plan,
                    fallback_tables,
                )
                fallback_execution = self.executor.execute(
                    fallback_plan,
                    fallback_candidates,
                )
            if (
                fallback_execution.status
                != ExecutionStatus.INSUFFICIENT_EVIDENCE
            ):
                plan = fallback_plan
                execution = fallback_execution
        ledger = VerifiedClaimLedger.from_execution(execution)
        grounded = self.renderer.render(
            text,
            plan,
            execution,
            ledger,
            locale=auth.locale,
        )
        guard_failure = (
            _typed_claim_guard_failure(text, grounded.claims)
            if obligation is None and grounded.state in {"full", "partial", "conditional"} and grounded.claims
            else None
        )
        if guard_failure:
            explanations = {
                "metric_mismatch": "nhãn chỉ tiêu",
                "period_mismatch": "kỳ báo cáo",
                "period_unverifiable": "kỳ báo cáo có thể kiểm chứng",
                "scope_mismatch": "phạm vi hợp nhất/riêng lẻ",
            }
            return Answer(
                state="insufficient",
                capability_id="document_explanation",
                text=(
                    f"Chưa tìm thấy ô BCTC có {explanations[guard_failure]} đúng với yêu cầu; "
                    "không sử dụng kết quả gần giống về từ khóa."
                ),
                degradation=guard_failure,
            )
        return self._with_source_dates(self._with_period_basis(self._answer(grounded), obligation), filters)

    def probe_coverage(self, obligation, *, tenant_key: str = "public") -> bool:
        """Check published typed-table coverage without executing or composing claims."""
        ticker = (obligation.entities or (None,))[0]
        if not ticker:
            return False
        concept_terms = {
            "loans": "dư nợ cho vay khách hàng",
            "cash": "tiền mặt",
            "receivables": "khoản phải thu",
            "inventory": "hàng tồn kho",
        }
        concept_id = str(obligation.concept_id or "")
        query = str(getattr(obligation, "query_text", "") or "").strip()
        if not query:
            query = concept_terms.get(concept_id, "")
        if not query:
            return None
        if getattr(obligation, "requirements", None) is not None:
            auth = AuthorizationContext(tenant_key, "coverage-probe")
            if _qualitative_path(query, obligation):
                requirements = obligation.requirements
                if requirements.unresolved:
                    return False
                filters = _canonical_filter(requirements, ticker=ticker, auth=auth, corpus_id=self.corpus_id)
                search = getattr(self.repository, "search_text", None)
                return bool(search(query, filters, limit=1)) if callable(search) else False
            try:
                planning, filters = self._canonical_plan_and_filter(query, ticker, auth, obligation)
            except ValueError:
                return False
            if planning.clarification_required:
                return False
            tables = self._tables(
                query, filters, limit=50,
                table_families=(() if planning.explicit_table_title_terms else candidate_table_families(planning.table_families)),
                table_title_terms=planning.table_title_terms,
            )
            return self.resolver.resolve(planning, tables).status == ResolutionStatus.RESOLVED
        # Qualitative facts (board members, management, subsidiaries, ...)
        # are stored in searchable page chunks, not typed financial tables.
        # Sending them through the numeric table planner produces no table
        # family and incorrectly reports that the published corpus is absent.
        # A positive lexical hit is sufficient to admit the real extractive
        # pipeline.  A miss remains ``unknown`` so that the extractor can
        # return the precise ``qualitative_no_evidence`` state instead of the
        # misleading corpus-level rejection used for proven coverage gaps.
        if is_qualitative_request(query):
            search = getattr(self.repository, "search_text", None)
            if not callable(search):
                return None
            selection = resolve_qualitative_report_period(query)
            filters = RetrievalFilter(
                tenant_key=tenant_key,
                corpus_id=self.corpus_id,
                ticker=str(ticker).upper(),
                period_end=selection.exact,
                period_end_from=selection.period_from,
                period_end_to=selection.period_to,
                report_type=_requested_report_type(query),
                consolidated=_requested_consolidation(query),
                answer_eligible_only=True,
            )
            return True if search(query, filters, limit=1) else None
        if obligation.period:
            query = f"{query} {obligation.period}"
        planning = self.planner.plan(
            query,
            QueryPlanningContext(ticker=str(ticker).upper(), report_type="", locale="vi"),
        )
        if planning.clarification_required or not planning.table_families:
            return False
        period_end = None
        raw_period = str(obligation.period or "")
        folded_query = _fold(query)
        closing_cues = (
            "cuoi nam",
            "ket thuc nam",
            "bao cao tai chinh nam",
            "bao cao kiem toan nam",
            "annual",
            "year end",
        )
        if any(marker in folded_query for marker in closing_cues):
            period_end = _requested_document_period(query)
        if period_end is None and not raw_period:
            return None
        if period_end is None and re.fullmatch(r"20\d{2}", raw_period):
            if not any(
                marker in folded_query
                for marker in closing_cues
            ):
                # A bare year without an annual/closing cue may refer to any
                # quarter in that year and is not exact coverage.
                return False
            period_end = date(int(raw_period), 12, 31)
        for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
            if period_end is not None:
                break
            try:
                period_end = datetime.strptime(raw_period, fmt).date()
                break
            except ValueError:
                continue
        filters = RetrievalFilter(
            tenant_key=tenant_key,
            corpus_id=self.corpus_id,
            ticker=str(ticker).upper(),
            period_end=period_end,
            answer_eligible_only=True,
            section_types=("financial_note_table",),
            consolidated=planning.consolidated if planning.consolidated is not None else _requested_consolidation(query),
            report_type=planning.report_type or _requested_report_type(query),
        )
        primary_family = {
            "loans": "loans_and_credit_quality",
            "cash": "cash_and_cash_equivalents",
            "receivables": "receivables",
            "inventory": "inventory",
        }.get(str(obligation.concept_id or ""))
        families = (primary_family,) if primary_family else candidate_table_families(planning.table_families)
        tables = self._tables(
            query, filters,
            limit=50,
            table_families=families,
            table_title_terms=planning.table_title_terms,
        )
        return bool(tables)

    @staticmethod
    def _answer(grounded) -> Answer:
        return Answer(
            state=grounded.state,
            capability_id="document_explanation",
            text=grounded.text,
            claims=grounded.claims,
            evidence=tuple(
                EvidenceReceipt(
                    evidence_id=row["evidence_id"],
                    source_type=row["source_type"],
                    source_ref=row["source_ref"],
                    claim_scope=row["claim_scope"],
                    metadata=row["metadata"],
                )
                for row in grounded.evidence
            ),
            degradation=grounded.degradation,
        )
