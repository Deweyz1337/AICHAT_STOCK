"""P0 obligation-level validation for published chat answers.

Evidence verification proves that a value exists in an admitted source.  It
does not prove that the value satisfies the user's question.  This module is a
second, fail-closed boundary shared by R1 and R2: it compiles the question into
business obligations and prevents an incomplete or semantically incompatible
claim from being labelled ``full``.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict, replace
from datetime import date
from typing import Any, Iterable

from ai_chat.application.qualitative_documents import (
    EXPLANATION_CLAIM_TYPE,
    EXPLANATION_CONCEPT_ID,
    _explanation_metric_cause_supported,
    resolve_explanation_metric,
    resolve_intent,
)
from ai_chat.application.financial_arithmetic import (
    ArithmeticError as FinancialArithmeticError, canonical_unit, convert_value,
    decimal_value, evaluate_binary, unit_spec,
)
from ai_chat.application.report_periods import resolve_qualitative_report_period
from ai_chat.application.financial_document_discovery import (
    relation_lender_aliases,
    relation_lender_key,
)
from ai_chat.application.source_comparison import (
    compare_sources, required_source_count, source_observations,
    source_comparison_requested, source_preference_requested,
)
from ai_chat.domain.contracts import (
    Answer, AnswerRequirements as AnswerObligation, EvidenceReceipt,
    Obligation, RequiredFacet, TurnRequest, is_probe_reason_code,
)
from ai_chat.domain.intent import narrow_metric_obligations, resolve_temporal_intent
from clawdata.financial_facts import (
    METRICS,
    metric_descendant_keys,
    resolve_metric_keys,
)


_VALIDATION_VERSION = "answer-obligation-validator/v5"
_SOURCE_STATUS_REASONS = frozenset({
    "requirements_unresolved", "unsupported_plan", "discovery_not_run",
    "no_evidence_found", "partial_evidence_found", "planning_error",
    "coverage_probe_error", "coverage_unavailable", "source_probe_negative",
})


def _is_source_status_reason(value: object) -> bool:
    """Accept the shared probe vocabulary and adapter-specific detail codes."""

    return str(value or "").strip() in _SOURCE_STATUS_REASONS or is_probe_reason_code(value)


def _probe_reason_key(value: object) -> str:
    """Map bounded adapter detail to the stable user-facing reason key."""

    reason = str(value or "").strip()
    if reason.startswith("financial_discovery_error:"):
        return "financial_discovery_error"
    return reason


_FINANCIAL_DOCUMENT_TOPIC_IDS = frozenset({
    "loan_industry_breakdown", "borrower_companies",
    "lender_debt_ranking", "collateral_assets",
})

# A typed document observation is a more useful explanation for an empty
# result than the generic bookkeeping failures produced while the claim is
# filtered (``obligation_unanswered``/``entities_incomplete``).  Keep those
# raw failures in semantic-validation diagnostics, but collapse them at the
# final authority boundary when the adapter supplied its scoped observation
# reason.
_TOPIC_OBSERVATION_GENERIC_REASONS = frozenset({
    "claims_rejected", "no_valid_claims", "obligation_unanswered",
    "entities_incomplete", "missing_entities", "entity_unverified",
    "financial_requirement_unresolved", "topic_facts_unverified",
})

_NON_RESIDUAL_TOPIC_COVERAGE_REASONS = frozenset({
    "financial_document_complete_observation",
    "financial_document_partial_observation",
})

# A route/probe outcome describes which source path was attempted.  A
# successful path is not itself a remaining answer gap; the semantic and
# completeness ledgers below carry any limitation that still applies to the
# selected claims.  Keep the generic probe spelling here as well because
# older adapters use it instead of the document-specific reason above.
_NON_RESIDUAL_PROBE_REASONS = frozenset({
    *_NON_RESIDUAL_TOPIC_COVERAGE_REASONS,
    "partial_evidence_found",
    "exact_evidence_found",
    "structured_cell_covered",
})


def _financial_topic_ids(item: Obligation) -> frozenset[str]:
    requirements = item.requirements
    values = {
        str(value)
        for value in (
            item.concept_id,
            *(requirements.required_concepts if requirements else ()),
            requirements.qualitative_concept if requirements else None,
        )
        if value
    }
    return frozenset(values & _FINANCIAL_DOCUMENT_TOPIC_IDS)


def _topic_observation_reason(item: Obligation, answer: Answer) -> str | None:
    """Return a source adapter's detail reason scoped to one topic item.

    ``routing_metadata`` is the existing hand-off between the bounded
    document adapter and final composition.  Requiring both the finite topic
    id and an obligation topic match prevents a mixed turn's observation
    detail from being attributed to an unrelated metric or document goal.
    """

    topics = _financial_topic_ids(item)
    if not topics:
        return None
    metadata = answer.routing_metadata
    if not isinstance(metadata, dict):
        return None
    topic = str(metadata.get("financial_document_topic") or "").strip()
    if topic not in topics:
        return None
    reason = str(metadata.get("observation_reason") or "").strip()
    return reason if reason and is_probe_reason_code(reason) else None


def _latest_support_topic(item: Obligation) -> bool:
    requirements = item.requirements
    return bool(
        item.answer_role == "support"
        and requirements is not None
        and set(requirements.unresolved) == {"latest_period_unverified"}
        and _financial_topic_ids(item)
    )


_BORROWER_RELATIONSHIP = "lender_to_borrower"
_REAL_ESTATE_INDUSTRY_TERMS = (
    "real estate", "real_estate", "bat dong san", "bds", "property",
)
_RELATION_SOURCE_KEYS = (
    "source_issuer_ticker", "source_ticker", "source_issuer", "document_issuer",
    "issuer_ticker", "document_ticker",
)
_RELATION_LENDER_KEYS = (
    "lender_ticker", "query_lender", "lender_key", "lender_alias", "lender",
)
_RELATION_DIRECTION_KEYS = (
    "relationship", "relationship_direction", "direction", "relation_direction",
    "direction_basis", "relation_anchor",
)
_RELATION_SCOPE_KEYS = (
    "borrower_scope", "entity_scope", "relationship_scope", "scope_kind",
)


def _relation_values(source: object, keys: Iterable[str]) -> tuple[str, ...]:
    if not isinstance(source, dict):
        return ()
    values: list[str] = []
    for key in keys:
        raw = source.get(key)
        if isinstance(raw, (list, tuple, set)):
            values.extend(str(value).strip() for value in raw if str(value).strip())
        elif raw not in (None, ""):
            values.append(str(raw).strip())
    return tuple(dict.fromkeys(value for value in values if value))


def _relation_ids(source: object, *keys: str) -> tuple[str, ...]:
    if not isinstance(source, dict):
        return ()
    values: list[str] = []
    for key in keys:
        raw = source.get(key)
        if isinstance(raw, (list, tuple, set)):
            values.extend(str(value).strip() for value in raw if str(value).strip())
        elif raw not in (None, ""):
            values.append(str(raw).strip())
    return tuple(dict.fromkeys(value for value in values if value))


def _relation_source_value(fact: dict[str, Any], receipts: tuple[EvidenceReceipt, ...]) -> str:
    """Prefer the fact's true reporting issuer over the query lender.

    Topic discovery intentionally keeps ``claim.ticker`` as the requested
    lender.  A borrower relation may be observed in that lender's borrower
    document (or in a consolidated borrower report), so the source issuer is
    read from the role-bound fact/receipt fields instead of replacing the
    query entity globally.
    """

    values = _relation_values(fact, _RELATION_SOURCE_KEYS)
    if values:
        return values[0]
    for receipt in receipts:
        values = _relation_values(receipt.metadata, _RELATION_SOURCE_KEYS)
        if values:
            return values[0]
    for receipt in receipts:
        value = receipt.metadata.get("ticker")
        if value:
            return str(value).strip()
    return ""


def _relation_entity_matches(value: object, entity: str) -> bool:
    actual = str(value or "").strip()
    expected = str(entity or "").strip()
    if not actual or not expected:
        return False
    expected_key = relation_lender_key(expected, expected.upper())
    actual_key = relation_lender_key(actual)
    if expected_key or actual_key:
        return bool(expected_key and actual_key and expected_key == actual_key)
    return _fold(actual) == _fold(expected)


def _relation_is_real_estate(value: object) -> bool:
    folded = _fold(value)
    return bool(folded) and any(_fold(term) in folded for term in _REAL_ESTATE_INDUSTRY_TERMS)


def _relation_lender_anchor_matches(value: object, quote: object) -> bool:
    """Match a lender identity as a bounded alias in its bound source row.

    Tickers such as ``MBB`` and ``VPB`` are valid three-character identities;
    a blanket length-at-least-four guard would reject the canonical bank
    anchor even when the source quote contains it.  Resolve aliases through
    the producer's lender registry and keep token boundaries so an arbitrary
    short substring cannot satisfy the role proof.
    """

    folded_quote = _fold(quote)
    if not folded_quote:
        return False
    raw_value = str(value or "").strip()
    folded_value = _fold(raw_value)
    if not folded_value or len(folded_value.replace(" ", "")) < 3:
        return False
    key = relation_lender_key(raw_value, raw_value.upper())
    aliases = relation_lender_aliases(ticker=key) if key else (raw_value,)
    for alias in aliases:
        folded_alias = _fold(alias)
        if not folded_alias:
            continue
        pattern = re.escape(folded_alias).replace(r"\ ", r"\s+")
        if re.search(rf"(?<![a-z0-9]){pattern}(?![a-z0-9])", folded_quote):
            return True
    return False


def _relation_bank_side_customer_table_anchor(
    value: object,
    fact: dict[str, Any],
    receipt: EvidenceReceipt,
    *,
    industry_required: bool = False,
) -> bool:
    """Accept a bank-side customer row when issuer identity proves the lender.

    A bank's own borrower table often names the lender only in the report
    issuer/header metadata; repeating the bank ticker in every customer row
    is not required.  This compatibility path stays narrow: the bound
    receipt must identify the requested lender as its issuer, the fact must be
    a legal borrower row, and the quoted block must contain a named customer
    loan table.  Cross-issuer borrower reports still use the literal lender
    anchor checked by :func:`_relation_lender_anchor_matches`.
    """

    if not _relation_entity_matches(value, fact.get("lender_ticker") or fact.get("lender")):
        return False
    if str(fact.get("relationship") or "").strip().lower() != _BORROWER_RELATIONSHIP:
        return False
    if str(fact.get("borrower_scope") or "").strip() != "legal_entity":
        return False
    if fact.get("exact_legal_borrower_confirmed") is not True:
        return False
    borrower = _fold(fact.get("borrower"))
    if not borrower:
        return False

    metadata = receipt.metadata if isinstance(receipt.metadata, dict) else {}
    issuer_values = _relation_values(metadata, _RELATION_SOURCE_KEYS)
    if not issuer_values:
        issuer_values = _relation_values(metadata, ("ticker",))
    if not any(_relation_entity_matches(value, fact.get("lender_ticker") or fact.get("lender")) for value in issuer_values):
        return False

    quote = " ".join(
        str(metadata.get(key) or "")
        for key in ("quote", "table_title", "section_path", "source_context")
    )
    folded_quote = _fold(quote)
    # Require both a customer-name column and an explicit loan/customer
    # heading.  A nearby generic borrowing sentence or an investment table
    # with an ``Ngành`` column is insufficient evidence for this exception.
    has_customer_heading = any(
        cue in folded_quote
        for cue in (
            "cho vay khach hang",
            "khach hang vay",
            "customer loans",
            "loan customers",
            "borrower customers",
        )
    )
    has_customer_column = any(
        cue in folded_quote
        for cue in (
            "ten khach hang",
            "ten cong ty",
            "customer name",
            "company name",
            "borrower name",
        )
    )
    if not has_customer_heading or not has_customer_column or borrower not in folded_quote:
        return False
    if industry_required:
        if not _relation_is_real_estate(fact.get("industry") or fact.get("industry_label")):
            return False
        if not any(cue in folded_quote for cue in ("nganh nghe", "nganh", "industry", "sector")):
            return False
        if not _relation_is_real_estate(quote):
            return False
    return True


def _relation_scope(fact: dict[str, Any], claim: dict[str, Any], receipts: tuple[EvidenceReceipt, ...]) -> str:
    values = _relation_values(fact, _RELATION_SCOPE_KEYS)
    if values:
        return _fold(values[0]).replace(" ", "_")
    values = _relation_values(claim, _RELATION_SCOPE_KEYS)
    if values:
        return _fold(values[0]).replace(" ", "_")
    for receipt in receipts:
        values = _relation_values(receipt.metadata, _RELATION_SCOPE_KEYS)
        if values:
            return _fold(values[0]).replace(" ", "_")
    return ""


def _relation_periods(
    fact: dict[str, Any],
    claim: dict[str, Any],
    receipts: tuple[EvidenceReceipt, ...],
) -> tuple[date, ...]:
    values: list[date] = []
    for source in (fact, claim, *(receipt.metadata for receipt in receipts)):
        if not isinstance(source, dict):
            continue
        for key in ("period_end", "period", "cell_period", "date"):
            parsed = _parse_date(source.get(key))
            if parsed is not None:
                values.append(parsed)
                break
    return tuple(dict.fromkeys(values))


def _is_borrower_relation_obligation(obligation: Obligation) -> bool:
    requirements = obligation.requirements
    topic_values = {
        str(value)
        for value in (
            obligation.concept_id,
            *(requirements.required_concepts if requirements else ()),
            requirements.qualitative_concept if requirements else None,
        )
        if value
    }
    return "borrower_companies" in topic_values


def _financial_relation_check(
    claim: dict[str, Any],
    receipts: tuple[EvidenceReceipt, ...],
    obligation: Obligation,
) -> tuple[tuple[str, ...], tuple[str, ...], bool]:
    """Validate the borrower relation's source and role contract.

    The query names the lender, while the reporting issuer can be another
    company in a consolidated borrower document.  Only role-bound facts and
    receipt-linked industry evidence may authorize that cross-issuer case.
    The third return value says that this narrow exception may bypass the
    ordinary receipt-ticker/entity subset check; it never applies to scalar
    numeric claims.
    """

    requirements = obligation.requirements
    if not _is_borrower_relation_obligation(obligation):
        return (), (), False
    expected_lenders = tuple(
        str(value).strip().upper()
        for value in obligation.entities
        if str(value).strip()
    )
    facts = claim.get("facts")
    records = tuple(
        fact for fact in facts if isinstance(fact, dict)
    ) if isinstance(facts, (list, tuple)) else ()
    if not records:
        return ("relation_facts_unverified",), (), False
    receipt_by_id = {
        str(receipt.evidence_id): receipt
        for receipt in receipts if receipt.evidence_id
    }
    receipt_ids = set(receipt_by_id)
    query_text = _fold(obligation.query_text)
    asks_real_estate = any(_fold(term) in query_text for term in _REAL_ESTATE_INDUSTRY_TERMS)
    asks_another_industry = (
        any(term in query_text for term in ("nganh", "nganh nghe", "sector", "industry"))
        and not asks_real_estate
    )
    rejections: list[str] = []
    warnings: list[str] = []
    saw_cross_issuer = False
    cross_issuer_safe = True

    def source_identity_value(receipt: EvidenceReceipt) -> str:
        explicit = _relation_values(receipt.metadata, _RELATION_SOURCE_KEYS)
        if explicit:
            return explicit[0]
        return str(receipt.metadata.get("ticker") or "").strip()

    def receipt_period(receipt: EvidenceReceipt) -> date | None:
        metadata = receipt.metadata
        for key in ("cell_period", "period_end", "period", "date"):
            value = _parse_date(metadata.get(key))
            if value is not None:
                return value
        return None

    for fact in records:
        relationship = str(fact.get("relationship") or "").strip().lower()
        if relationship != _BORROWER_RELATIONSHIP:
            rejections.append("relation_wrong_direction")
        borrower = str(fact.get("borrower") or "").strip()
        if not borrower:
            rejections.append("relation_borrower_unverified")
        lender_values = _relation_values(fact, _RELATION_LENDER_KEYS)
        lender_matches = tuple(
            _relation_entity_matches(value, expected_lenders[0])
            for value in lender_values
        ) if expected_lenders else ()
        if not lender_values:
            rejections.append("relation_lender_unverified")
        elif expected_lenders and (not any(lender_matches) or not all(lender_matches)):
            # Do not let one matching lender field hide a conflicting lender
            # field copied from another row.
            rejections.append("relation_lender_mismatch")

        industry = fact.get("industry") or fact.get("industry_label")
        industry_is_real_estate = _relation_is_real_estate(industry)
        if asks_real_estate and not industry_is_real_estate:
            rejections.append("relation_industry_mismatch")
        elif asks_another_industry and industry:
            rejections.append("relation_industry_unsupported")
            warnings.append("relation_industry_filter_unrequested")
        elif not asks_real_estate and not asks_another_industry and industry_is_real_estate:
            # A generic borrower request must not silently publish a BĐS-only
            # slice as the complete borrower set.
            warnings.append("relation_industry_filter_unrequested")

        source_ids = set(_relation_ids(
            fact, "source_evidence_ids", "source_evidence_id", "evidence_ids",
        ))
        source_bound = tuple(
            receipt_by_id[evidence_id]
            for evidence_id in source_ids.intersection(receipt_ids)
        )
        schema_marked = any(
            fact.get(key) not in (None, "", (), [], {})
            for key in (
                "source_ticker", "source_issuer", "source_issuer_ticker",
                "lender_ticker", "borrower_scope", "industry_evidence_ids",
                "document_version_id", "chunk_id", "source_evidence_ids",
            )
        )
        if schema_marked and (
            not str(fact.get("document_version_id") or "").strip()
            or not str(fact.get("chunk_id") or "").strip()
        ):
            rejections.append("relation_fact_locator_unverified")
        # New relation observations are per-fact contracts: an explicit
        # source id and both locators are required.  Keep one narrow legacy
        # escape hatch for the old bank-side adapter, whose fact was emitted
        # inside one real loan table and therefore had only the claim-level
        # receipt.  A bare quote or a multi-receipt claim never qualifies for
        # that compatibility path.
        legacy_single_receipt = (
            not schema_marked
            and len(records) == 1
            and len(receipts) == 1
        )
        if schema_marked:
            if not source_ids or not source_bound:
                rejections.append("relation_source_evidence_unverified")
        elif not source_ids or not source_bound:
            if not legacy_single_receipt:
                rejections.append("relation_source_evidence_unverified")
        if not source_bound and legacy_single_receipt:
            source_bound = receipts

        fact_version = str(fact.get("document_version_id") or "").strip()
        fact_chunk = str(fact.get("chunk_id") or "").strip()
        for receipt in source_bound:
            metadata = receipt.metadata
            receipt_version = str(metadata.get("document_version_id") or "").strip()
            receipt_chunk = str(metadata.get("chunk_id") or receipt.source_ref or "").strip()
            if schema_marked and not receipt_version:
                rejections.append("relation_source_version_mismatch")
            if schema_marked and not receipt_chunk:
                rejections.append("relation_source_chunk_mismatch")
            if fact_version and receipt_version and fact_version != receipt_version:
                rejections.append("relation_source_version_mismatch")
            if fact_chunk and receipt_chunk and fact_chunk != receipt_chunk:
                rejections.append("relation_source_chunk_mismatch")
            # If the producer recorded typed roles on the receipt, one of
            # those rows must match this fact. This prevents cross-row copying.
            receipt_facts = metadata.get("facts") or metadata.get("typed_facts")
            if isinstance(receipt_facts, (list, tuple)):
                matching = False
                for receipt_fact in receipt_facts:
                    if not isinstance(receipt_fact, dict):
                        continue
                    role_match = (
                        str(receipt_fact.get("borrower") or "").strip() == borrower
                        and str(receipt_fact.get("relationship") or "").strip().lower() == relationship
                        and (
                            not lender_values
                            or any(
                                _relation_entity_matches(receipt_fact.get(key), expected_lenders[0])
                                for key in _RELATION_LENDER_KEYS
                                if receipt_fact.get(key)
                            )
                        )
                    )
                    if not role_match:
                        continue
                    fact_sources = _relation_values(fact, _RELATION_SOURCE_KEYS)
                    receipt_fact_sources = _relation_values(receipt_fact, _RELATION_SOURCE_KEYS)
                    if fact_sources and receipt_fact_sources and not any(
                        _relation_entity_matches(actual, expected)
                        for actual in receipt_fact_sources
                        for expected in fact_sources
                    ):
                        continue
                    fact_period = _parse_date(fact.get("period_end") or fact.get("period"))
                    receipt_fact_period = _parse_date(
                        receipt_fact.get("period_end") or receipt_fact.get("period")
                    )
                    if fact_period and receipt_fact_period and fact_period != receipt_fact_period:
                        continue
                    fact_industry = fact.get("industry") or fact.get("industry_label")
                    receipt_fact_industry = receipt_fact.get("industry") or receipt_fact.get("industry_label")
                    if fact_industry and receipt_fact_industry and not (
                        _relation_is_real_estate(fact_industry)
                        == _relation_is_real_estate(receipt_fact_industry)
                    ):
                        continue
                    matching = True
                    break
                if not matching:
                    rejections.append("relation_fact_role_unverified")
            quote = str(metadata.get("quote") or "")
            if quote and lender_values and not any(
                _relation_lender_anchor_matches(value, quote)
                for value in lender_values
            ) and not any(
                _relation_bank_side_customer_table_anchor(
                    value,
                    fact,
                    receipt,
                    industry_required=asks_real_estate,
                )
                for value in lender_values
            ):
                rejections.append("relation_lender_anchor_unverified")

        # A fact's issuer is authoritative only when every receipt bound to
        # that fact reports the same issuer.  Checking merely one matching
        # receipt would let a copied row borrow the top-level source ticker.
        fact_source_values = _relation_values(fact, _RELATION_SOURCE_KEYS)
        if fact_source_values and source_bound:
            for receipt in source_bound:
                actual_source = source_identity_value(receipt)
                if not actual_source or not any(
                    _relation_entity_matches(actual_source, value)
                    for value in fact_source_values
                ):
                    rejections.append("relation_source_issuer_mismatch")

        industry_ids = set(_relation_ids(fact, "industry_evidence_ids"))
        nested_industry = fact.get("industry_evidence")
        if isinstance(nested_industry, dict) and nested_industry.get("evidence_id"):
            industry_ids.add(str(nested_industry["evidence_id"]))
        industry_scope = _fold(fact.get("industry_evidence_scope")).replace(" ", "_")
        if asks_real_estate:
            borrower_row_scope = industry_scope == "borrower_row"
            legacy_same_row = (
                not schema_marked
                and source_bound
                and bool(expected_lenders)
                and _relation_entity_matches(source_identity_value(source_bound[0]), expected_lenders[0])
            )
            if not industry_ids and not borrower_row_scope and not legacy_same_row:
                rejections.append("relation_industry_evidence_unverified")
            if industry_ids:
                matched_industry_receipts = tuple(
                    receipt_by_id[evidence_id]
                    for evidence_id in industry_ids.intersection(receipt_ids)
                )
                if not matched_industry_receipts:
                    rejections.append("relation_industry_evidence_unverified")
                for industry_receipt in matched_industry_receipts:
                    metadata = industry_receipt.metadata
                    industry_quote = " ".join(
                        str(metadata.get(key) or "")
                        for key in ("industry", "industry_label", "quote", "source_context")
                    )
                    if not _relation_is_real_estate(industry_quote):
                        rejections.append("relation_industry_evidence_mismatch")
                    industry_version = str(metadata.get("document_version_id") or "").strip()
                    if not industry_version or not fact_version or industry_version != fact_version:
                        rejections.append("relation_industry_version_mismatch")
                    industry_source = source_identity_value(industry_receipt)
                    fact_source_values = _relation_values(fact, _RELATION_SOURCE_KEYS)
                    if fact_source_values and (
                        not industry_source
                        or not any(
                            _relation_entity_matches(industry_source, value)
                            for value in fact_source_values
                        )
                    ):
                        rejections.append("relation_industry_issuer_mismatch")
                    industry_chunk = str(metadata.get("chunk_id") or industry_receipt.source_ref or "").strip()
                    if industry_scope == "borrower_row" and not industry_chunk:
                        rejections.append("relation_industry_chunk_mismatch")
                    if fact_chunk and industry_chunk and industry_chunk != fact_chunk:
                        # A separate same-version activity chunk is valid; a
                        # different chunk is expected for that contract.
                        if industry_scope == "borrower_row":
                            rejections.append("relation_industry_chunk_mismatch")
                    fact_period = _parse_date(fact.get("period_end") or fact.get("period"))
                    industry_period = receipt_period(industry_receipt)
                    if fact_period and (industry_period is None or fact_period != industry_period):
                        rejections.append("relation_industry_period_mismatch")
            elif borrower_row_scope:
                if not source_bound or not any(
                    _relation_is_real_estate(
                        " ".join(
                            str(receipt.metadata.get(key) or "")
                            for key in ("industry", "industry_label", "quote", "source_context")
                        )
                    )
                    for receipt in source_bound
                ):
                    rejections.append("relation_industry_evidence_unverified")
            elif legacy_same_row:
                if not source_bound or not any(
                    _relation_is_real_estate(
                        " ".join(
                            str(receipt.metadata.get(key) or "")
                            for key in ("industry", "industry_label", "quote", "source_context")
                        )
                    )
                    for receipt in source_bound
                ):
                    rejections.append("relation_industry_evidence_unverified")

        source_value = _relation_source_value(fact, source_bound or receipts)
        source_explicit = bool(_relation_values(fact, _RELATION_SOURCE_KEYS)) or any(
            _relation_values(receipt.metadata, _RELATION_SOURCE_KEYS)
            for receipt in (source_bound or receipts)
        )
        if not source_value:
            rejections.append("relation_source_issuer_unverified")
            cross_issuer_safe = False
        source_is_expected = bool(expected_lenders) and _relation_entity_matches(
            source_value, expected_lenders[0],
        )
        if source_explicit and expected_lenders and not source_is_expected:
            saw_cross_issuer = True
            # Require an explicit true source identity on the bound receipt;
            # query-lender ``metadata.ticker`` alone cannot authorize this.
            actual_sources = tuple(
                source_identity_value(receipt)
                for receipt in (source_bound or receipts)
                if source_identity_value(receipt)
            )
            if not actual_sources or not any(
                _relation_entity_matches(value, source_value)
                for value in actual_sources
            ):
                rejections.append("relation_source_issuer_mismatch")
                cross_issuer_safe = False
            role_bound = (
                relationship == _BORROWER_RELATIONSHIP
                and bool(borrower)
                and bool(lender_values)
                and bool(source_bound)
                and bool(source_ids.intersection(receipt_ids))
            )
            if not role_bound:
                rejections.append("relation_cross_issuer_unverified")
                cross_issuer_safe = False
        elif not source_is_expected and expected_lenders:
            rejections.append("relation_source_issuer_unverified")
            cross_issuer_safe = False

        bound_periods = tuple(
            period for receipt in (source_bound or ())
            if (period := receipt_period(receipt)) is not None
        )
        fact_period = _parse_date(fact.get("period_end") or fact.get("period"))
        if fact_period is None and len(set(bound_periods)) == 1:
            # A single bound receipt may supply the fact's period.  The
            # claim-level period is deliberately excluded: one claim may
            # contain rows from several issuers/periods.
            fact_period = bound_periods[0]
        if fact_period is None:
            rejections.append("relation_period_unverified")
        elif fact_period is not None and bound_periods and fact_period not in bound_periods:
            rejections.append("relation_period_mismatch")

        # Apply dated obligations to each role-bound fact.  A top-level claim
        # period is only a summary chosen by the adapter and must not mask a
        # row from another period.  Latest/current requests intentionally do
        # not impose a single date here; their freshness remains an explicit
        # authority obligation.
        if fact_period is not None and requirements is not None:
            requested_periods = tuple(requirements.requested_periods or ())
            if requested_periods:
                if fact_period not in requested_periods:
                    rejections.append("relation_period_mismatch")
            elif requirements.requested_period is not None:
                if fact_period != requirements.requested_period:
                    rejections.append("relation_period_mismatch")
            elif requirements.requested_period_from and requirements.requested_period_to:
                if not (
                    requirements.requested_period_from
                    <= fact_period
                    <= requirements.requested_period_to
                ):
                    rejections.append("relation_period_mismatch")

        scope = _relation_scope(fact, claim, source_bound or receipts)
        exact_confirmed = fact.get("exact_legal_borrower_confirmed") is True
        if scope in {"consolidated_group_reference", "reporting_entity_reference"} or fact.get("exact_legal_borrower_confirmed") is False:
            warnings.append("legal_borrower_unresolved")
            if scope == "consolidated_group_reference":
                observed_scope = _scope_result(
                    Answer("full", "", "document_explanation", (claim,), source_bound or receipts),
                    "consolidated",
                )
                if observed_scope == "mismatch":
                    rejections.append("relation_group_scope_mismatch")
        elif scope and scope not in {"legal_entity", "exact_legal_borrower"}:
            rejections.append("relation_scope_unverified")
        elif not scope and not exact_confirmed and schema_marked:
            rejections.append("relation_scope_unverified")
    return (
        tuple(dict.fromkeys(rejections)),
        tuple(dict.fromkeys(warnings)),
        bool(saw_cross_issuer and cross_issuer_safe and not rejections),
    )


def _financial_relation_rejections(
    claim: dict[str, Any],
    receipts: tuple[EvidenceReceipt, ...],
    obligation: Obligation,
) -> tuple[str, ...]:
    return _financial_relation_check(claim, receipts, obligation)[0]


def _financial_relation_warnings(
    claim: dict[str, Any],
    receipts: tuple[EvidenceReceipt, ...],
    obligation: Obligation,
) -> tuple[str, ...]:
    return _financial_relation_check(claim, receipts, obligation)[1]


def _financial_relation_cross_issuer_verified(
    claim: dict[str, Any],
    receipts: tuple[EvidenceReceipt, ...],
    obligation: Obligation,
) -> bool:
    return _financial_relation_check(claim, receipts, obligation)[2]


def _topic_observation_rejections(
    claim: dict[str, Any],
    obligation: Obligation,
) -> tuple[str, ...]:
    """Reject a topic-shaped quote that has not proved the requested facts.

    Discovery can intentionally return a supporting quote so a dated source
    observation remains useful beside an unmet ``latest`` goal.  A topic
    mention, or a table-shaped quote without extracted entities, cannot itself
    discharge a list/breakdown/ranking obligation.  This check is kept at both
    semantic validation and final authority because legacy adapters may skip
    one of those passes.
    """

    if str(claim.get("claim_type") or "").lower() in {"derived", "calculated"}:
        return ()
    concept = str(claim.get("concept_id") or "")
    requirements = obligation.requirements
    required_topics = {
        str(value) for value in (
            *(requirements.required_concepts if requirements else ()),
            requirements.qualitative_concept if requirements else None,
            obligation.concept_id,
        ) if value
    }
    if concept not in _FINANCIAL_DOCUMENT_TOPIC_IDS and not (required_topics & _FINANCIAL_DOCUMENT_TOPIC_IDS):
        return ()
    if required_topics & _FINANCIAL_DOCUMENT_TOPIC_IDS and concept not in required_topics:
        return ("topic_concept_mismatch",)
    reasons: list[str] = []
    facts = claim.get("facts")
    if not isinstance(facts, (list, tuple)) or not facts or not all(isinstance(fact, dict) for fact in facts):
        reasons.append("topic_facts_unverified")
        return tuple(dict.fromkeys(reasons))
    records = tuple(fact for fact in facts if isinstance(fact, dict))
    if concept == "loan_industry_breakdown":
        if not any(str(fact.get("industry") or "").strip() for fact in records):
            reasons.append("topic_industry_unverified")
        if not any(
            (fact.get("amount") is not None and str(fact.get("amount_unit") or "").strip())
            or (fact.get("percentage") is not None and str(fact.get("percentage_unit") or "").strip())
            for fact in records
        ):
            reasons.append("topic_industry_values_unverified")
    elif concept == "borrower_companies":
        if not any(str(fact.get("borrower") or "").strip() for fact in records):
            reasons.append("topic_borrower_unverified")
        if not any(
            str(fact.get("relationship") or "").strip() == "lender_to_borrower"
            for fact in records
        ) and str(claim.get("relationship_direction") or "").strip() != "lender_to_borrower":
            reasons.append("topic_direction_unverified")
    elif concept == "lender_debt_ranking":
        if not any(
            str(fact.get("lender") or "").strip()
            and fact.get("amount") is not None
            and str(fact.get("amount_unit") or "").strip()
            for fact in records
        ):
            reasons.append("topic_lender_amount_unverified")
    elif concept == "collateral_assets":
        if not any(
            str(fact.get("asset_or_project") or "").strip()
            and str(fact.get("relationship") or "").strip() == "collateral_for_debt"
            for fact in records
        ):
            reasons.append("topic_collateral_unverified")
    return tuple(dict.fromkeys(reasons))


def obligation_label(item: Obligation) -> str:
    labels = {'subsidiaries': 'công ty con', 'associates': 'công ty liên kết',
        'contribution_to_business_results': 'mức đóng góp vào kết quả kinh doanh',
        'loan_industry_breakdown': 'cơ cấu dư nợ theo ngành',
        'borrower_companies': 'các công ty vay vốn',
        'lender_debt_ranking': 'xếp hạng bên cho vay',
        'collateral_assets': 'tài sản hoặc dự án thế chấp'}
    req = item.requirements
    if item.obligation_id == 'unexecuted-analysis':
        label = 'phần phân tích được yêu cầu'
    else:
        concept = item.concept_id or (req.qualitative_concept if req else None)
        label = labels.get(concept) or (_METRICS_BY_KEY[concept].label if concept in _METRICS_BY_KEY else 'phần yêu cầu này')
    return label + (' (' + ', '.join(item.entities) + ')' if item.entities else '')
_VALIDATABLE_STATES = {"full", "conditional", "partial"}


def _fold(value: object) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"})
    normalized = "".join(
        character
        for character in unicodedata.normalize("NFD", translated).casefold()
        if unicodedata.category(character) != "Mn"
    )
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


_METRICS_BY_KEY = {item.key: item for item in METRICS}


# ``margin_lending`` is a point-in-time carrying amount.  The current
# governed registry has no margin-only interest/revenue measure, and a broad
# income row in an issuer report cannot be safely treated as one.  Keep the
# wording test here so the standalone validator and the request normalizer
# share the same semantic boundary.
MARGIN_LENDING_INCOME_MEASURE_REASON = "margin_lending_income_measure_unsupported"
_MARGIN_FLOW_TERMS = (
    "thu nhap", "doanh thu", "lai", "income", "revenue", "interest",
)
_MARGIN_LENDING_TERMS = (
    "cho vay margin", "cho vay ky quy", "du no margin",
    "du no cho vay ky quy", "margin lending", "margin loan",
    "margin balance", "margin debt", "margin interest",
)
_MARGIN_CLAUSE_BREAK = re.compile(r"\b(?:va|and|so voi|compared with|versus|vs)\b")


def _has_margin_lending_income_request(value: object) -> bool:
    """Recognize an explicit margin-income phrase without broad aliases.

    The check requires an income/revenue/interest word to be close to a
    margin-lending phrase.  Clause connectors are excluded from the middle so
    a request such as ``operating revenue ... and margin balance`` remains two
    independent requirements instead of being misclassified as margin
    revenue.  A bare ``margin`` or a broad ``lãi từ các khoản cho vay`` row is
    intentionally insufficient evidence for this unsupported measure.
    """
    folded = _fold(value)
    if not folded:
        return False
    flow_re = re.compile(
        rf"(?<![a-z0-9])(?:{'|'.join(re.escape(term) for term in _MARGIN_FLOW_TERMS)})(?![a-z0-9])"
    )
    margin_re = re.compile(
        rf"(?<![a-z0-9])(?:{'|'.join(re.escape(term) for term in sorted(_MARGIN_LENDING_TERMS, key=len, reverse=True))})(?![a-z0-9])"
    )
    flows = tuple(flow_re.finditer(folded))
    margins = tuple(margin_re.finditer(folded))
    for flow in flows:
        for margin in margins:
            if margin.start() >= flow.end():
                middle = folded[flow.end():margin.start()]
            elif flow.start() >= margin.end():
                middle = folded[margin.end():flow.start()]
            else:
                # A flow token can be contained in ``margin interest``; the
                # separate trailing ``income`` token still establishes the
                # requested measure.
                continue
            if len(middle.split()) <= 10 and not _MARGIN_CLAUSE_BREAK.search(middle):
                return True
    # ``income from margin`` is a common compact English form.  Requiring the
    # preposition keeps ``gross margin`` and generic margin ratios out.
    return bool(re.search(
        r"\b(?:income|revenue|interest)\b\s+(?:from|of)\s+margin\b",
        folded,
    ))


EXPLANATION_METRIC_FACET_ID = "issuer_performance_metric"
EXPLANATION_METRIC_UNRESOLVED_REASON = "explanation_metric_unresolved"


def _requested_explanation_metric(value: object) -> str | None:
    """Return the closed qualitative metric resolver's single metric.

    The qualitative adapter owns the vocabulary and intentionally returns
    ``None`` for generic or multi-metric causal wording.  Keeping this call
    behind one helper lets the planner and validator share that decision
    without copying aliases into either boundary.
    """
    try:
        metric = resolve_explanation_metric(str(value or ""))
    except (AttributeError, TypeError, ValueError):
        return None
    metric = str(metric or "").strip()
    return metric or None


def compile_answer_obligation(request: TurnRequest) -> AnswerObligation:
    text = request.text
    folded = _fold(text)
    metrics, _unknown = resolve_metric_keys(None, user_message=text)
    metrics = narrow_metric_obligations(text, metrics)
    if not _contains_phrase(folded, 'vay ngan han') and not _contains_phrase(folded, 'short term borrowings'):
        # Accent folding makes "ngân hàng" start with "ngắn hạn". Require
        # word boundaries before accepting that specific maturity metric.
        metrics = [m for m in metrics if m != 'short_term_borrowings']
    facets: list[RequiredFacet] = []
    required_concepts: list[str] = []

    # Preserve requested group amounts as document facets. The broad "nợ xấu"
    # alias in the shared metric catalog must not turn them into a percentage.
    group_numbers = []
    if 'no' in folded.split() and not any(cue in folded for cue in ('ty le', 'ratio', 'percentage')):
        for match in re.finditer(r'\bnhom\s+([1-5](?:\s*(?:,|va|hoac)?\s*(?:nhom\s+)?[1-5])*)\b', folded):
            group_numbers.extend(re.findall(r'\b[1-5]\b', match.group(1)))
    if group_numbers:
        metrics = [m for m in metrics if m not in {'npl_ratio', 'customer_loans'}]
        group_labels = {'1':'no du tieu chuan', '2':'no can chu y', '3':'no duoi tieu chuan', '4':'no nghi ngo', '5':'no co kha nang mat von'}
        for number in dict.fromkeys(group_numbers):
            facets.append(RequiredFacet('debt_group_' + number, (group_labels[number], 'no nhom ' + number, 'nhom ' + number), 'VND'))

    if (
        any(term in folded for term in ("vay ngan hang", "short term bank borrowings"))
        and any(_contains_phrase(folded, term) for term in ("ngan han", "short term"))
    ):
        facets.append(RequiredFacet(
            "short_term_bank_borrowings",
            ("vay ngan hang", "short term bank borrowings"),
            "VND",
        ))

    # The question asks for the EPS denominator, not EPS itself.  Treat the
    # denominator as a typed facet with a share-count unit contract.
    if "co phieu" in folded and "binh quan" in folded:
        metrics = [metric for metric in metrics if metric not in {"basic_eps", "diluted_eps"}]
        facets.append(RequiredFacet(
            "weighted_average_shares",
            (
                "so luong co phieu pho thong luu hanh binh quan",
                "so co phieu luu hanh binh quan",
                "weighted average shares",
            ),
            "shares",
        ))

    # Some required operands do not yet have canonical R1 metric keys.  They
    # still form explicit business obligations and must not disappear merely
    # because the metric registry cannot retrieve them yet.
    if "vay ngan han" in folded and "dai han" in folded:
        facets.extend((
            RequiredFacet("short_term_borrowings", ("vay ngan han", "short term borrowings"), "VND"),
            RequiredFacet("long_term_borrowings", ("vay dai han", "long term borrowings"), "VND"),
        ))
    if "no ngan han" in folded and "dai han" in folded:
        metrics = [*metrics, "non_current_liabilities"]
    if "tai san co dinh" in folded:
        cash_purchase = bool(re.search(r"\bchi\b.{0,35}\b(?:mua|mua sam)\b", folded))
        cash_disposal = "thanh ly" in folded and any(
            term in folded for term in ("tien thu", "thu bao nhieu", "thu tu")
        )
        if cash_purchase or cash_disposal:
            metrics = [metric for metric in metrics if metric != "fixed_assets"]
        if cash_purchase:
            metrics.append("capital_expenditure_cash_outflow")
        if cash_disposal:
            metrics.append("proceeds_from_fixed_asset_disposals")
    if "trong nuoc" in folded and "xuat khau" in folded:
        facets.extend((
            RequiredFacet("domestic", ("trong nuoc", "noi dia", "domestic")),
            RequiredFacet("export", ("xuat khau", "export")),
        ))
    if any(term in folded for term in ("van de kiem toan trong yeu", "key audit matter", "kam")):
        facets.append(RequiredFacet(
            "key_audit_matters",
            ("van de kiem toan trong yeu", "cac van de kiem toan trong yeu", "key audit matter"),
        ))
    if "y kien kiem toan" in folded or "audit opinion" in folded:
        facets.append(RequiredFacet(
            "audit_opinion",
            ("y kien cua kiem toan vien", "y kien kiem toan", "audit opinion"),
        ))
    if "chu tich" in folded:
        facets.append(RequiredFacet("chairman", ("chu tich", "chairman")))
    if "tong giam doc" in folded:
        facets.append(RequiredFacet(
            "chief_executive",
            ("tong giam doc", "chief executive", "ceo"),
        ))
    if any(term in folded for term in ("doanh thu ban hang va cung cap dich vu", "doanh thu ban hang cung cap dich vu", "gross revenue")):
        facets.append(RequiredFacet("gross_revenue", ("doanh thu ban hang va cung cap dich vu", "doanh thu ban hang cung cap dich vu", "gross revenue"), "VND"))
    if any(term in folded for term in ("giam tru doanh thu", "revenue deductions")):
        facets.append(RequiredFacet("revenue_deductions", ("cac khoan giam tru doanh thu", "giam tru doanh thu", "revenue deductions"), "VND"))
    if any(term in folded for term in ("phai thu", "receivable")):
        # A balance alone cannot answer a question about debtor identities
        # and credit quality. Keep these independently checkable requirements.
        for facet_id, cues, aliases in (
            ("receivable_counterparties", ("doi tac nao", "khach hang nao", "doi tuong nao", "counterparties"), ("doi tac", "khach hang", "doi tuong phai thu", "counterparties")),
            ("receivable_overdue", ("qua han", "overdue"), ("qua han", "overdue")),
            ("receivable_unsecured", ("khong co tai san bao dam", "unsecured"), ("khong co tai san bao dam", "khong co tai san dam bao", "unsecured")),
            ("receivable_extended", ("gia han", "extended"), ("gia han", "extended")),
            ("receivable_provision", ("trich lap du phong", "provision"), ("trich lap du phong", "du phong phai thu", "provision")),
        ):
            if any(cue in folded for cue in cues):
                facets.append(RequiredFacet(facet_id, aliases))

    if any(
        term in folded
        for term in (
            "thanh vien hdqt doc lap",
            "thanh vien doc lap",
            "independent director",
            "independent board member",
        )
    ):
        facets.append(RequiredFacet(
            "independent_board_member",
            (
                "thanh vien hdqt doc lap",
                "thanh vien hoi dong quan tri doc lap",
                "thanh vien doc lap",
                "independent director",
                "independent board member",
            ),
        ))

    qualitative = resolve_intent(text)
    explanation_metric = _requested_explanation_metric(text)
    inferred_explanation = bool(
        explanation_metric
        and any(
            _contains_phrase(folded, cue)
            for cue in (
                "giai trinh", "issuer performance explanation",
                "company published explanation",
            )
        )
        and (qualitative is None or qualitative.concept_id == EXPLANATION_CONCEPT_ID)
    )
    if qualitative:
        required_concepts.append(qualitative.concept_id)
    if inferred_explanation and EXPLANATION_CONCEPT_ID not in required_concepts:
        required_concepts.append(EXPLANATION_CONCEPT_ID)
    if inferred_explanation:
        # Explanation is a document claim with a metric facet.  It must not
        # become a numeric R1 metric requirement merely because the question
        # names the statement row that the issuer explains.
        facets.append(RequiredFacet(
            EXPLANATION_METRIC_FACET_ID,
            (explanation_metric,),
        ))
        if any(term in folded for term in (
            "dieu chinh", "trinh bay lai", "restated", "adjusted",
            "cung mot phuong phap", "same accounting method",
        )):
            facets.append(RequiredFacet(
                "issuer_performance_basis",
                ("adjusted", "restated", "recast", "dieu chinh", "trinh bay lai"),
            ))

    board_requested = any(
        term in folded
        for term in ("hoi dong quan tri", "hdqt", "board of directors")
    )
    executives_requested = any(
        term in folded
        for term in ("ban dieu hanh", "ban tong giam doc", "executive management")
    )
    difference_membership = board_requested and executives_requested and any(
        term in folded for term in ("khong dong thoi", "ngoai", "tru", "set difference")
    )
    simultaneous_membership = not difference_membership and board_requested and executives_requested and any(
        term in folded for term in ("dong thoi", "vua", "both", "giao nhau")
    )
    if simultaneous_membership or difference_membership:
        required_concepts.extend(("board_of_directors", "executive_management"))
    if qualitative and qualitative.concept_id == "board_of_directors" and any(
        phrase in folded for phrase in ("gom nhung ai", "danh sach", "thanh phan", "members")
    ):
        # A supposedly complete board roster without its chair is not complete.
        facets.append(RequiredFacet("chairman", ("chu tich", "chairman")))

    operation = (
        "set_difference" if difference_membership
        else "set_intersection" if simultaneous_membership
        else _operation(folded, metrics)
    )
    roster_concepts = {"board_of_directors", "executive_management", "supervisory_board"}
    explicit_completeness = any(
        phrase in folded
        for phrase in (
            "chi khi co bang chung cho thay danh sach la day du",
            "danh sach day du",
            "day du tat ca",
            "complete list",
            "only if complete",
        )
    )
    roster_list = bool(set(required_concepts) & roster_concepts) and operation == "list"
    temporal = resolve_temporal_intent(text, request.known_as_of)
    requested_period = None
    requested_period_from = None
    requested_period_to = None
    qualitative_period = (
        resolve_qualitative_report_period(text)
        if qualitative is not None
        else None
    )
    if qualitative_period is not None and qualitative_period.mode == "year_window":
        requested_period_from = qualitative_period.period_from
        requested_period_to = qualitative_period.period_to
    elif temporal.period_explicit:
        requested_period = date.fromisoformat(temporal.requested_as_of)
    elif bare_year := re.search(r"(?<!\d)(20\d{2})(?!\d)", folded):
        requested_period = date(int(bare_year.group(1)), 12, 31)
    from ai_chat.domain.intent import reporting_scopes
    scopes = reporting_scopes(text)
    requested_scope = scopes[0] if len(scopes) == 1 else None
    unresolved: list[str] = []
    if _has_margin_lending_income_request(folded):
        unresolved.append(MARGIN_LENDING_INCOME_MEASURE_REASON)
    if (
        qualitative
        and qualitative.concept_id == EXPLANATION_CONCEPT_ID
        and explanation_metric is None
    ):
        # A generic "why"/"explain" request cannot select a source metric.
        # Preserve the existing causal-analysis gate instead of allowing a
        # document mention to discharge an unspecified explanation.
        unresolved.append(EXPLANATION_METRIC_UNRESOLVED_REASON)
    return AnswerObligation(
        metric_keys=tuple(dict.fromkeys(metrics)),
        facets=tuple(_deduplicate_facets(facets)),
        required_concepts=tuple(dict.fromkeys(required_concepts)),
        operation=operation,
        requested_period=requested_period,
        requested_period_from=requested_period_from,
        requested_period_to=requested_period_to,
        requested_scope=requested_scope,
        qualitative_concept=(
            qualitative.concept_id if qualitative
            else EXPLANATION_CONCEPT_ID if inferred_explanation
            else None
        ),
        completeness_required=explicit_completeness or roster_list,
        unresolved=tuple(dict.fromkeys(unresolved)),
    )


def _operation(folded: str, metrics: list[str]) -> str:
    if any(phrase in folded for phrase in ("neu co nhieu nguon", "hai tai lieu", "nguon nao nen duoc uu tien")):
        return "source_arbitration"
    if any(phrase in folded for phrase in ("lon nhat", "cao nhat", "thap nhat", "nhieu nhat", "it nhat", "xep hang", "ranking")):
        return "ranking"
    if any(phrase in folded for phrase in ("phan tram thay doi", "ty le tang truong", "tang bao nhieu phan tram", "percentage change", "tang truong")):
        return "percentage_change"
    if metrics and len(re.findall(r"\b20\d{2}\b", folded)) >= 2:
        if re.search(r"\btru\b", folded) and not any(cue in folded for cue in ("giam tru", "ngoai tru", "tru khi")):
            return "difference"
        if any(cue in folded for cue in ("ty le", "ratio")) and any(cue in folded for cue in (" tren ", " over ", " divided by ")):
            return "ratio"
    if "chenh lech" in folded or "difference" in folded or re.search(r"(?:rieng(?: le)?|hop nhat)\s+tru\s+(?:rieng(?: le)?|hop nhat)", folded) or re.search(r"\b20\d{2}\s+tru\s+(?:nam\s+)?20\d{2}\b", folded):
        return "difference"
    if any(phrase in folded for phrase in ("thay doi", "bien dong", "toc do tang", "tang hay giam")):
        return "period_comparison"
    if any(phrase in folded for phrase in ("tinh tong", "cong lai", "tong vay ngan han va dai han")):
        return "aggregation"
    if any(phrase in folded for phrase in (
        "ty trong tung",
        "ty trong doanh thu tung",
        "phan khuc kinh doanh",
        "theo phan khuc",
        "theo mang",
        "theo thi truong",
        "co cau",
    )):
        return "breakdown"
    if any(phrase in folded for phrase in ("gom nhung ai", "danh sach", "liet ke")):
        return "list"
    if "so sanh" in folded or "compare" in folded:
        return "comparison"
    if len(metrics) > 1 or re.search(r"\bgom\b.+\bva\b", folded):
        return "multi_lookup"
    return "lookup"


def _deduplicate_facets(facets: Iterable[RequiredFacet]) -> list[RequiredFacet]:
    output: list[RequiredFacet] = []
    seen: set[str] = set()
    for facet in facets:
        if facet.facet_id not in seen:
            seen.add(facet.facet_id)
            output.append(facet)
    return output


_FINANCIAL_ANSWER_CAPABILITIES = {
    "financial_fact", "financial_ratio", "cash_flow", "document_explanation", "comparison",
}


def calculation_gap_text(claims: tuple[dict, ...], obligations: tuple[Obligation, ...], failures=()) -> str:
    """Describe absent operands from accepted requirements and validated claims.

    This does not relax source validation or infer a value. It also runs after
    publication re-renders retained claims, so a partial answer keeps the
    explanation of which input still needs verified evidence.
    """
    missing = []
    for item in obligations:
        req = item.requirements
        if req is None or req.operation not in {"difference", "percentage_change", "ratio"}:
            continue
        periods = req.requested_periods or ((req.requested_period,) if req.requested_period else ())
        for ticker in item.entities:
            for metric in req.metric_keys:
                for period in periods:
                    available = any(
                        claim.get("claim_type") not in {"derived", "calculated"}
                        and str(claim.get("ticker") or "").upper() == ticker.upper()
                        and _claim_matches_metric(claim, _claim_subjects(claim), metric)
                        and _parse_claim_period(claim) == period
                        and (not req.requested_scope or _scope_from_claim(claim) == req.requested_scope)
                        for claim in claims
                    )
                    if not available:
                        spec = _METRICS_BY_KEY.get(metric)
                        parts = [ticker, spec.label if spec else metric, str(period)]
                        if req.requested_scope:
                            parts.append({"consolidated": "hợp nhất", "separate": "riêng"}.get(req.requested_scope, req.requested_scope))
                        if req.period_kind:
                            parts.append({"annual": "cả năm", "quarter": "riêng quý", "year_to_date": "lũy kế"}.get(req.period_kind, req.period_kind))
                        if req.knowledge_as_of:
                            parts.append(f"nguồn công bố đến {req.knowledge_as_of}")
                        missing.append("- " + " · ".join(parts))
    if missing:
        return "Chưa thể tính kết quả vì còn thiếu số liệu đã kiểm chứng:\n" + "\n".join(dict.fromkeys(missing))
    if any(failure.startswith("zero_denominator:") for failure in failures):
        return "Chưa thể tính tỷ lệ vì số ở mẫu số bằng 0."
    return ""


def validate_answer_obligations(
    request: TurnRequest,
    answer: Answer,
    *,
    obligations: tuple[Obligation, ...] | None = None,
) -> Answer:
    """Validate against accepted requirements; legacy callers compile once.

    Canonical callers never reinterpret request.text here. Source verification
    remains upstream; this boundary rejects source-backed but irrelevant claims.
    """
    constraint_gaps = tuple(dict.fromkeys(
        reason for item in (obligations or ()) if item.requirements
        for reason in item.requirements.unresolved
    ))
    if answer.state == "insufficient" and constraint_gaps:
        # Keep a source status observed during execution alongside the
        # semantic gap.  In particular, ``no_evidence_found`` must not be
        # rewritten as ``requirements_unresolved`` and ``coverage_probe_error``
        # must never look like an empty corpus.
        source_reason = answer.degradation if _is_source_status_reason(answer.degradation) else None
        observation_reasons = tuple(dict.fromkeys(
            reason
            for item in (obligations or ())
            for reason in (_topic_observation_reason(item, answer),)
            if reason
        ))
        reasons = tuple(dict.fromkeys((*(
            (source_reason,) if source_reason and source_reason != "requirements_unresolved" else ()
        ), *observation_reasons, *constraint_gaps)))
        return replace(answer, text=_requirement_gap_text(reasons),
            degradation=source_reason or "requirements_unresolved",
            routing_metadata={
                **answer.routing_metadata,
                "requirement_gaps": list(constraint_gaps),
                "source_status_reason": source_reason,
                "observation_reasons": list(observation_reasons),
            })
    if answer.state not in _VALIDATABLE_STATES:
        return answer
    if obligations is None:
        requirement = compile_answer_obligation(request)
        context = request.context if isinstance(request.context, dict) else {}
        entities = tuple(dict.fromkeys(
            str(entity).upper()
            for entity in (
                *(context.get("requested_tickers") or ()),
                request.ticker or "",
            )
            if str(entity).strip()
        ))
        answer = replace(
            answer,
            routing_metadata={
                **answer.routing_metadata,
                "source_comparison_query": request.text,
            },
        )
        return _validate_requirement(answer, requirement, entities=entities)
    fingerprint = hashlib.sha256(json.dumps(
        [asdict(item) for item in obligations], default=str, sort_keys=True,
        ensure_ascii=False, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()
    content_fingerprint = _answer_fingerprint(answer)
    previous = answer.routing_metadata.get("semantic_validation")
    if (isinstance(previous, dict) and previous.get("version") == _VALIDATION_VERSION
            and previous.get("requirements_fingerprint") == fingerprint
            and previous.get("content_fingerprint") == content_fingerprint):
        return answer
    relevant = tuple(item for item in obligations if item.kind != "education")
    requirements = tuple(item for item in relevant if item.requirements and item.requirements.applicable)
    if not requirements and not constraint_gaps and answer.capability_id not in _FINANCIAL_ANSWER_CAPABILITIES:
        return answer
    unknown = tuple(item.obligation_id for item in relevant
                    if item.requirements is None
                    or (
                        item.requirements.unresolved
                        and not _latest_support_topic(item)
                    )
                    or not item.requirements.applicable)
    kept: list[dict] = []
    kept_receipts: dict[str, EvidenceReceipt] = {}
    rejections: list[dict] = []
    assigned: dict[str, list[int]] = {item.obligation_id: [] for item in requirements}
    for index, claim in enumerate(answer.claims):
        receipts = _receipts_for_claim(answer, claim, index)
        if claim.get("output_type") == "education" and any(item.kind == "education" for item in obligations):
            kept.append(claim)
            kept_receipts.update((item.evidence_id, item) for item in receipts)
            continue
        reasons: set[str] = set()
        matches: list[Obligation] = []
        for item in requirements:
            rejected = _claim_rejections(claim, receipts, item, requirements)
            if not rejected:
                matches.append(item)
            reasons.update(rejected)
        if not matches:
            rejections.append({"claim_index": index, "claim_id": str(claim.get("claim_id") or ""),
                               "reasons": sorted(reasons or {"financial_requirement_unresolved"})})
            continue
        accepted_index = len(kept)
        kept.append(_canonical_claim(claim, receipts))
        kept_receipts.update((item.evidence_id, item) for item in receipts)
        for item in matches:
            assigned[item.obligation_id].append(accepted_index)
    safe_metadata = {**answer.routing_metadata}
    # _render_kept_claims below canonicalizes the visible text. Keep the
    # original response wording only for a source-comparison obligation;
    # otherwise this internal preservation field would pollute the routing
    # metadata contract of ordinary answers.
    if any(_source_comparison_obligation(item, fallback_text=request.text) for item in obligations):
        safe_metadata["source_comparison_answer_text"] = answer.text
    safe = replace(
        answer,
        claims=tuple(kept),
        evidence=tuple(kept_receipts.values()),
        routing_metadata=safe_metadata,
    )
    if rejections or _has_financial_values(safe.claims):
        safe = replace(safe, text=_render_kept_claims(safe.claims, locale=request.locale or "vi"))
    evaluations: list[dict] = []
    failures: list[str] = []
    if unknown:
        failures.append("financial_requirement_unresolved")
    if rejections:
        failures.append("claims_rejected")
    for item in requirements:
        indexes = assigned[item.obligation_id]
        scoped_claims = tuple(safe.claims[index] for index in indexes)
        scoped_receipts: dict[str, EvidenceReceipt] = {}
        for index in indexes:
            scoped_receipts.update((receipt.evidence_id, receipt) for receipt in _receipts_for_claim(safe, safe.claims[index], index))
        scoped = replace(
            safe,
            claims=scoped_claims,
            evidence=tuple(scoped_receipts.values()),
            routing_metadata={
                **safe.routing_metadata,
                "source_comparison_query": item.query_text,
            },
        )
        # Scope and source compatibility were checked per claim (including
        # every operand of a cross-scope calculation), not across an answer's
        # union of evidence from several legitimate scopes.
        result = _validate_requirement(
            scoped,
            replace(item.requirements, requested_scope=None),
            entities=item.entities,
        )
        detail = dict(result.routing_metadata.get("semantic_validation") or {})
        detail["obligation_id"] = item.obligation_id
        detail["requested_scope"] = item.requirements.requested_scope
        detail["knowledge_as_of"] = item.requirements.knowledge_as_of
        detail["requested_unit"] = item.requirements.requested_unit
        if not scoped_claims:
            detail.update(passed=False, failures=["obligation_unanswered"])
        if item.requirements.unresolved:
            detail.update(passed=False, unresolved=list(item.requirements.unresolved))
            if not _latest_support_topic(item):
                detail["failures"] = [*detail.get("failures", ()), "financial_requirement_unresolved"]
        observation_reason = _topic_observation_reason(item, answer)
        if observation_reason:
            detail["observation_reason"] = observation_reason
            detail["source_observation_reason"] = observation_reason
            detail["failures"] = [
                *detail.get("failures", ()), observation_reason,
            ]
        relation_warnings = tuple(dict.fromkeys(
            warning
            for index in indexes
            for warning in _financial_relation_warnings(
                safe.claims[index],
                _receipts_for_claim(safe, safe.claims[index], index),
                item,
            )
        ))
        if relation_warnings:
            detail["relation_warnings"] = list(relation_warnings)
            detail["failures"] = [
                *detail.get("failures", ()), *relation_warnings,
            ]
        if _latest_support_topic(item):
            # ``_validate_requirement`` also sees the unresolved freshness
            # marker and returns its legacy umbrella failure.  Remove that
            # duplicate from the scoped semantic detail; the freshness
            # marker itself remains in ``unresolved`` and final authority.
            detail["failures"] = [
                reason
                for reason in detail.get("failures", ())
                if reason != "financial_requirement_unresolved"
            ]
        observed_entities = {str(claim.get("ticker") or "").upper() for claim in scoped_claims}
        observed_entities.update(str(receipt.metadata.get("ticker") or "").upper() for receipt in scoped_receipts.values())
        missing_entities = sorted(set(item.entities) - observed_entities)
        if missing_entities:
            detail.update(passed=False, missing_entities=missing_entities)
            detail["failures"] = [*detail.get("failures", ()), "entities_incomplete"]
        evaluations.append(detail)
        failures.extend(detail.get("failures", ()))
    if not kept:
        failures.append("no_valid_claims")
    validation = {
        "version": _VALIDATION_VERSION,
        "requirements_fingerprint": fingerprint,
        "passed": not failures,
        "failures": list(dict.fromkeys(failures)),
        "obligations": evaluations,
        "unresolved_obligations": list(unknown),
        "rejected_claims": rejections,
    }
    # Do not retain pre-validation prose after rejecting a claim: it may still
    # contain the rejected number even when answer.claims has been filtered.
    text = safe.text
    if not kept:
        safe = replace(safe, state="insufficient", text="Chưa có bằng chứng đúng với yêu cầu để đưa ra câu trả lời.",
                       degradation="semantic_validation_failed")
    elif failures:
        prefix = "Chỉ xác nhận được các phần có bằng chứng phù hợp; yêu cầu chưa được đáp ứng đầy đủ.\n"
        safe = replace(safe, state="partial", text=text if text.startswith(prefix) else prefix + text,
                       degradation="semantic_validation_partial")
    else:
        safe = replace(safe, text=text)
        if safe.state == "partial":
            prefix = "Yêu cầu mới được đáp ứng một phần; chưa đủ bằng chứng để kết luận toàn bộ.\n"
            while text.startswith(prefix):
                text = text[len(prefix):]
            safe = replace(safe, text=prefix + text)
    if constraint_gaps:
        safe = replace(safe, text=safe.text + "\n\n" + _requirement_gap_text(constraint_gaps))
    missing_parts = [obligation_label(item) for item in obligations
        if any(detail.get('obligation_id') == item.obligation_id and detail.get('missing_entities') for detail in evaluations)]
    if missing_parts:
        safe = replace(safe, text=safe.text + "\n\nChưa đủ bằng chứng cho: " + "; ".join(dict.fromkeys(missing_parts)) + ".")
    if failures:
        gap = calculation_gap_text(safe.claims, obligations, answer.routing_metadata.get("operation_failures", ()))
        if gap:
            safe = replace(safe, text=safe.text + "\n\n" + gap)
    validation["content_fingerprint"] = _answer_fingerprint(safe)
    return replace(safe, routing_metadata={**safe.routing_metadata, "semantic_validation": validation})


_FINAL_AUTHORITY_VERSION = "answer-authority/v1"
_NUMERIC_OPERATIONS = {"difference", "percentage_change", "ratio", "sum", "aggregation"}
_RESEARCH_ANALYSIS_GAPS = {
    "causal_analysis_unsupported",
    "entity_contribution_analysis_unsupported",
    "cross_metric_growth_analysis_unsupported",
}
_RESEARCH_EXECUTION_CASCADE_REASONS = {
    # R1 can report these generic empty-result diagnostics when a typed
    # research obligation is intentionally unsupported. They remain in the
    # raw validation metadata, but do not become separate user-facing limits
    # for that analysis obligation.
    "obligation_unanswered",
    "financial_requirement_unresolved",
    "entities_incomplete",
    "missing_entities",
    "missing_metrics",
    "entity_unverified",
}


def _claim_obligation_ids(claim: dict[str, Any]) -> tuple[str, ...]:
    values: list[str] = []
    for key in ("obligation_ids", "obligation_id"):
        raw = claim.get(key)
        if isinstance(raw, (list, tuple, set)):
            values.extend(str(value) for value in raw if value)
        elif raw:
            values.append(str(raw))
    return tuple(dict.fromkeys(values))


def _validation_obligation_details(answer: Answer) -> dict[str, dict[str, Any]]:
    validation = answer.routing_metadata.get("semantic_validation")
    if not isinstance(validation, dict):
        return {}
    details = validation.get("obligations")
    if not isinstance(details, (list, tuple)):
        return {}
    return {
        str(detail.get("obligation_id")): dict(detail)
        for detail in details
        if isinstance(detail, dict) and detail.get("obligation_id")
    }


def _authority_reason_codes(
    item: Obligation,
    detail: dict[str, Any] | None,
    answer: Answer,
) -> tuple[str, ...]:
    reasons: list[str] = []
    requirements = item.requirements
    if requirements is not None:
        reasons.extend(str(value) for value in requirements.unresolved if value)
    if detail:
        for key in ("failures", "unresolved"):
            values = detail.get(key) or ()
            if isinstance(values, str):
                values = (values,)
            reasons.extend(str(value) for value in values if value)
    # An accepted claim is the selected source outcome for this obligation.
    # Probe candidates are often retained for audit (for example an R1 miss
    # followed by an R2 hit), so compute this before collecting their status
    # reasons. A stale miss must not downgrade a later successful fallback.
    has_matching_claim = any(
        _authority_claim_matches(claim, index, item, (item,), answer)
        for index, claim in enumerate(answer.claims)
    )
    # Step outcomes are the scoped record of a probe/source status. Keep it
    # with this obligation so mixed turns do not attribute one item's no-hit
    # or planning error to every other item.
    outcomes = answer.routing_metadata.get("obligation_results") or ()
    if isinstance(outcomes, dict):
        outcomes = outcomes.values()
    for outcome in outcomes:
        if not isinstance(outcome, dict) or str(outcome.get("obligation_id") or "") != item.obligation_id:
            continue
        reason = str(outcome.get("reason") or "")
        if (
            _is_source_status_reason(reason)
            and reason not in _NON_RESIDUAL_PROBE_REASONS
            and not has_matching_claim
        ):
            reasons.append(reason)
        break
    # Coverage candidates retain the typed probe reason even after execution
    # rewrites the step outcome to a semantic-validation status.  Scope the
    # lookup by obligation so one topic in a mixed turn cannot explain away a
    # different obligation.
    candidates = answer.routing_metadata.get("route_candidates") or ()
    if isinstance(candidates, dict):
        candidates = candidates.values()
    for candidate in candidates:
        if not isinstance(candidate, dict) or str(candidate.get("obligation_id") or "") != item.obligation_id:
            continue
        reason = str(candidate.get("reason_code") or candidate.get("reason") or "")
        coverage = str(candidate.get("coverage") or candidate.get("status") or "").strip().lower()
        if reason in _NON_RESIDUAL_PROBE_REASONS or coverage in {"exact", "partial", "full"}:
            # Exact/partial probe coverage describes routing evidence, not a
            # remaining answer gap.  The claim and completeness ledger carry
            # the actual publication state.
            continue
        if has_matching_claim:
            # A successful fallback (for example R2 after an R1 miss) makes a
            # stale earlier negative probe non-contributing to this goal.
            continue
        if _is_source_status_reason(reason):
            reasons.append(reason)
    source_reason = answer.routing_metadata.get("source_status_reason")
    source_reason_owner = str(
        answer.routing_metadata.get("source_status_obligation_id") or ""
    ).strip()
    if source_reason and _is_source_status_reason(source_reason) and (
        not has_matching_claim
        and (not _financial_topic_ids(item) or source_reason_owner == item.obligation_id)
    ):
        reasons.append(str(source_reason))
    observation_reason = _topic_observation_reason(item, answer)
    if observation_reason:
        # Keep the adapter's precise detail in the final ledger.  Generic
        # claim-filter diagnostics describe the validator's mechanics and
        # would incorrectly suggest that the issuer/entity was not identified
        # when the source was searched but its requested fields were not
        # extractable.
        reasons = [
            reason for reason in reasons
            if reason not in _TOPIC_OBSERVATION_GENERIC_REASONS
        ]
        reasons.append(observation_reason)
    if _latest_support_topic(item):
        # A latest support item is intentionally useful dated evidence.  Its
        # sole unmet contract is freshness; do not add a second unresolved
        # identity/operation reason merely because the source was partial.
        reasons = [
            reason for reason in reasons
            if reason != "financial_requirement_unresolved"
        ]
    reasons = [
        reason
        for reason in reasons
        if reason not in _NON_RESIDUAL_PROBE_REASONS
    ]
    operation_failures = answer.routing_metadata.get("operation_failures") or ()
    if isinstance(operation_failures, dict):
        operation_failures = operation_failures.values()
    requirement = item.requirements
    for failure in operation_failures:
        if isinstance(failure, dict):
            failure_id = failure.get("obligation_id")
            reason = failure.get("reason") or failure.get("code")
            if (not failure_id or str(failure_id) == item.obligation_id) and reason:
                reasons.append(str(reason))
            continue
        failure = str(failure or "")
        parts = failure.split(":")
        operation = requirement.operation if requirement is not None else item.operation
        metric_keys = set(requirement.metric_keys if requirement is not None else ())
        belongs = False
        if failure.startswith("unsupported_operation:"):
            belongs = len(parts) > 1 and parts[1] == item.obligation_id
        elif failure.startswith(("calculation_requires_two_operands:", "duplicate_operand_coordinates:", "incompatible_operand_periods:", "conflicting_operand_order:")):
            belongs = len(parts) >= 3 and parts[1] == operation and parts[2] in metric_keys
        elif failure.startswith(("zero_denominator:", "unsupported_unit_conversion:")):
            belongs = len(parts) >= 3 and (parts[1] == operation and parts[2] in metric_keys or parts[-1] == item.obligation_id)
        elif failure == "conflicting_requested_units":
            belongs = bool(requirement and requirement.requested_unit)
        if belongs:
            reasons.append(failure)
    if (
        item.kind == "research"
        and requirements is not None
        and set(requirements.unresolved) & _RESEARCH_ANALYSIS_GAPS
    ):
        reasons = [
            reason for reason in reasons
            if reason not in _RESEARCH_EXECUTION_CASCADE_REASONS
        ]
    return tuple(dict.fromkeys(reasons))


def _latest_support_obligation(item: Obligation) -> bool:
    """Whether a support item still carries the user's unmet latest goal."""
    return bool(
        item.answer_role == "support"
        and item.requirements is not None
        and set(item.requirements.unresolved) == {"latest_period_unverified"}
    )


def _authority_claim_is_direct(
    claim: dict[str, Any],
    item: Obligation,
    *,
    contribution_goal: bool = False,
    receipts: tuple[EvidenceReceipt, ...] = (),
    all_obligations: tuple[Obligation, ...] = (),
) -> bool:
    """Return whether a verified claim answers this obligation's question.

    A relation roster or investment-balance quote is useful evidence for a
    contribution question, but it is not itself a contribution conclusion.
    This distinction is intentionally made from typed claim concepts and
    operation metadata; the final boundary never re-parses the user prompt.
    """
    requirements = item.requirements
    if item.kind == "education":
        topic = str(claim.get("topic_id") or claim.get("concept_id") or "")
        return claim.get("output_type") == "education" and (
            not item.concept_id or topic == str(item.concept_id)
        )
    if requirements is None:
        return False
    if _is_explanation_requirement(requirements):
        return not _explanation_claim_rejections(claim, receipts, item)
    # A support obligation may carry an unresolved parent analysis while its
    # typed source claim remains useful as evidence. Direct obligations keep
    # the stricter fail-closed behavior.
    if requirements.unresolved and item.answer_role != "support":
        causal_research = (
            item.kind == "research"
            and set(requirements.unresolved) <= _RESEARCH_ANALYSIS_GAPS
            and _is_typed_research_result(claim)
        )
        if not causal_research:
            return False
    if _topic_observation_rejections(claim, item):
        return False
    if _financial_relation_rejections(claim, receipts, item):
        return False
    concept = str(claim.get("concept_id") or "")
    required_concepts = {
        str(value) for value in requirements.required_concepts if value
    }
    required_concepts.add(str(requirements.qualitative_concept or ""))
    required_concepts.discard("")
    if contribution_goal:
        if concept in {"subsidiaries", "associates", "related_parties", "investment_in_associates"}:
            return False
        if concept == "contribution_to_business_results" or claim.get("contribution") is not None:
            return True
        # A derived/ranked claim can answer the analysis only when the source
        # contract explicitly labels it as the requested contribution result.
        operation = str(claim.get("operation") or claim.get("claim_type") or "")
        return bool(
            operation in {"contribution", "contribution_analysis"}
            and concept not in {"subsidiaries", "associates"}
        )
    if required_concepts and concept not in required_concepts:
        return False
    if requirements.metric_keys:
        subjects = _claim_subjects(claim)
        if not any(_claim_matches_metric(claim, subjects, metric) for metric in requirements.metric_keys):
            return False
    if requirements.facets:
        subjects = _claim_subjects(claim)
        if not any(
            any(_contains_phrase(subject, alias) for subject in subjects for alias in facet.aliases)
            for facet in requirements.facets
        ) and not required_concepts:
            return False
    return bool(required_concepts or requirements.metric_keys or requirements.facets or not requirements.applicable)


def _authority_claim_matches(
    claim: dict[str, Any],
    index: int,
    item: Obligation,
    all_items: tuple[Obligation, ...],
    answer: Answer | None = None,
) -> bool:
    owners = set(_claim_obligation_ids(claim))
    if owners and item.obligation_id not in owners:
        return False
    contribution_goal = bool(
        item.concept_id == "contribution_to_business_results"
        or item.requirements and (
            "contribution_to_business_results" in item.requirements.required_concepts
            or item.requirements.qualitative_concept == "contribution_to_business_results"
            or "entity_contribution_analysis_unsupported" in item.requirements.unresolved
        )
    )
    # Unowned claims are common in legacy adapters. Assign them by their
    # typed metric/concept only; this keeps stable index refs without letting
    # an unscoped prose string discharge a different multi-part obligation.
    receipts = _receipts_for_claim(answer, claim, index) if answer is not None else ()
    return _authority_claim_is_direct(
        claim,
        item,
        contribution_goal=contribution_goal,
        receipts=receipts,
        all_obligations=all_items,
    )


def _authority_has_derived_result(claims: tuple[dict[str, Any], ...], item: Obligation) -> bool:
    operation = _authority_item_operation(item)
    if operation in {"ranking", "maximum", "minimum"}:
        return any(_claim_has_typed_rank_result(claim, operation) for claim in claims)
    if operation not in _NUMERIC_OPERATIONS:
        return True
    return any(
        _is_derived(claim)
        and str(claim.get("operation") or "").lower() == operation
        and isinstance(claim.get("operands"), (list, tuple, dict))
        and len(claim.get("operands") or ()) >= 2
        for claim in claims
    )


def _authority_period_comparison_is_incomplete(
    claim_indexes: tuple[int, ...],
    answer: Answer,
) -> bool:
    """Return whether a comparison has fewer than two observed periods.

    ``period_comparison`` is satisfied by two verified observations, so it is
    intentionally excluded from ``_NUMERIC_OPERATIONS`` (which require a
    derived claim).  At the final authority boundary, however, one observed
    period is source evidence for the comparison rather than a direct answer.
    Scope the period scan to this obligation so a separate amount lookup
    cannot accidentally supply the missing comparison period.
    """
    if not claim_indexes:
        return False
    claims = tuple(answer.claims[index] for index in claim_indexes)
    if any(_is_derived(claim) for claim in claims):
        return False
    evidence_ids = {
        str(evidence_id)
        for claim in claims
        for evidence_id in claim.get("evidence_ids") or ()
    }
    receipt_ids = {
        receipt.evidence_id
        for index in claim_indexes
        for receipt in _receipts_for_claim(answer, answer.claims[index], index)
    }
    scoped_evidence = tuple(
        evidence for evidence in answer.evidence
        if evidence.evidence_id in evidence_ids or evidence.evidence_id in receipt_ids
    )
    scoped_answer = replace(answer, claims=claims, evidence=scoped_evidence)
    return len(set(_claim_periods(scoped_answer))) < 2


def _authority_item_operation(item: Obligation) -> str:
    operation = item.operation
    if operation in {"lookup", "coordinate"} and item.requirements is not None:
        operation = item.requirements.operation
    operation = operation.lower()
    return operation


def _source_comparison_obligation(
    item: Obligation,
    *,
    fallback_text: object = "",
) -> bool:
    """Return whether an obligation needs the preserved pre-render text.

    The original response is needed only while evaluating an explicit
    source-comparison or source-preference request.  Keeping it on every
    validated answer makes the public routing metadata contract unstable and
    exposes an internal implementation detail on unrelated lookups.
    """

    if _authority_item_operation(item) == "source_arbitration":
        return True
    query = item.query_text or fallback_text
    return source_comparison_requested(query) or source_preference_requested(query)


_SOURCE_COMPARISON_FAILURES = {
    "none": "source_comparison_missing_second_source",
    "single": "source_comparison_missing_second_source",
    "duplicate": "source_comparison_same_publication_duplicate",
    "agree": None,
    "conflict": "source_comparison_real_conflict",
    "unknown": "source_comparison_independence_unknown",
}


def _source_comparison_observations(answer: Answer) -> tuple[Any, ...]:
    """Join only verified, non-derived claims to their admitted receipts."""

    claims = tuple(
        claim for claim in answer.claims
        if not _is_derived(claim)
        and str(claim.get("verification_status") or "").lower()
        not in {"unverified", "rejected", "invalid"}
        and claim.get("verified") is not False
    )
    if not claims:
        # ``source_observations`` intentionally supports receipt-only probes,
        # but rejected claims must never re-enter source comparison through
        # their metadata receipts.
        return ()
    return source_observations(claims, answer.evidence)


def _source_comparison_query(answer: Answer, text: object = "") -> str:
    if text:
        return str(text)
    metadata = answer.routing_metadata if isinstance(answer.routing_metadata, dict) else {}
    return str(
        metadata.get("source_preference_query")
        or metadata.get("source_comparison_query")
        or metadata.get("request_text")
        or metadata.get("query_text")
        or ""
    )


def _source_preference_satisfied(
    answer: Answer,
    comparison: Any,
    *,
    text: object = "",
) -> bool:
    """Require an explicit resolution when the user asks which source wins.

    Two matching receipts establish agreement, but they do not by themselves
    answer a preference question.  The only automatic resolution is the
    bounded case where the answer explicitly explains that both independent
    sources agree and therefore no source needs priority.  A conflict or
    unknown preference remains partial because no verified selection policy is
    available at this boundary.
    """

    query = _source_comparison_query(answer, text)
    if not source_preference_requested(query):
        return True
    if getattr(comparison, "status", None) != "agree":
        return False
    metadata = answer.routing_metadata if isinstance(answer.routing_metadata, dict) else {}
    response_text = metadata.get("source_comparison_answer_text") or answer.text
    folded = _fold(response_text)
    agreement = any(
        cue in folded
        for cue in (
            "hai nguon cung",
            "hai tai lieu cung",
            "cac nguon cung",
            "cac tai lieu cung",
            "cung ghi nhan",
            "cung cho cung gia tri",
            "ket qua thong nhat",
            "ket qua giong nhau",
            "both sources",
            "same value",
            "sources agree",
        )
    )
    no_priority = any(
        cue in folded
        for cue in (
            "khong can uu tien",
            "khong can chon nguon",
            "khong can chon tai lieu",
            "khong co nguon nao can uu tien",
            "khong nguon nao can uu tien",
            "no source needs priority",
            "no source preference is needed",
        )
    )
    return agreement and no_priority


def _required_source_count(answer: Answer, text: object = "") -> int:
    raw_text = text
    if not raw_text:
        metadata = answer.routing_metadata if isinstance(answer.routing_metadata, dict) else {}
        raw_text = (
            metadata.get("request_text")
            or metadata.get("query_text")
            or metadata.get("source_comparison_query")
            or ""
        )
    return required_source_count(raw_text) or 2


def _source_comparison_detail(answer: Answer, *, text: object = "") -> dict[str, Any]:
    comparison = compare_sources(_source_comparison_observations(answer))
    if comparison.required_independent_sources != _required_source_count(answer, text):
        comparison = compare_sources(
            comparison.observations,
            require_independent=_required_source_count(answer, text),
        )
    detail = comparison.as_dict()
    detail["failure_reason"] = _SOURCE_COMPARISON_FAILURES.get(comparison.status)
    detail["helper_reason_code"] = comparison.reason_code
    detail["preference_requested"] = source_preference_requested(
        _source_comparison_query(answer, text)
    )
    detail["preference_satisfied"] = _source_preference_satisfied(
        answer, comparison, text=text,
    )
    return detail


def _source_comparison_failure(answer: Answer, *, text: object = "") -> str | None:
    comparison = compare_sources(
        _source_comparison_observations(answer),
        require_independent=_required_source_count(answer, text),
    )
    failure = _SOURCE_COMPARISON_FAILURES.get(comparison.status)
    if comparison.status == "unknown":
        if comparison.reason_code == "source_comparison_observation_incomplete":
            return "source_comparison_observation_incomplete"
        if comparison.reason_code == "source_comparison_mismatched_facts":
            return "source_comparison_mismatched_facts"
    if comparison.status == "duplicate" and comparison.reason_code == "source_comparison_same_source_conflict":
        return "source_comparison_same_publication_conflict"
    return failure


def _source_comparison_for_indexes(
    answer: Answer,
    indexes: Iterable[int],
    *,
    text: object = "",
) -> dict[str, Any]:
    selected = tuple(
        int(index) for index in indexes
        if isinstance(index, int) and 0 <= index < len(answer.claims)
    )
    claims = tuple(answer.claims[index] for index in selected)
    receipts: dict[str, EvidenceReceipt] = {}
    for index in selected:
        for receipt in _receipts_for_claim(answer, answer.claims[index], index):
            receipts[receipt.evidence_id] = receipt
    scoped = replace(answer, claims=claims, evidence=tuple(receipts.values()))
    return _source_comparison_detail(scoped, text=text)


_COMPARISON_DEPENDENCY_OPERATIONS = frozenset({
    "difference", "percentage_change", "ratio", "period_comparison", "comparison",
})
_COMPARISON_MISSING_PERIOD_REASONS = frozenset({
    "comparison_period_unresolved", "operation_incomplete", "derived_operation_unverified",
})
_KNOWN_PERIOD_MISSING_REASONS = frozenset({
    "missing_known_period_value", "known_period_value_missing",
    "missing_period_value", "period_value_missing", "missing_comparison_period_value",
})


def _dependency_period_tokens(item: Obligation) -> tuple[str, ...]:
    requirements = item.requirements
    if requirements is None:
        return ()
    values = tuple(requirements.requested_periods or ())
    if not values:
        values = tuple(value for value in (
            requirements.requested_period,
            requirements.requested_period_from,
            requirements.requested_period_to,
        ) if value is not None)
    return tuple(dict.fromkeys(str(value) for value in values if value is not None))


def _comparison_dependency_signature(item: Obligation) -> tuple[object, ...] | None:
    """Return normalized comparison-input identity, or ``None`` if unproven."""
    requirements = item.requirements
    if item.answer_role == "support" or requirements is None:
        return None
    operation = _authority_item_operation(item)
    if operation not in _COMPARISON_DEPENDENCY_OPERATIONS:
        return None
    metrics = tuple(dict.fromkeys(
        str(value) for value in (
            *(requirements.metric_keys or ()),
            item.concept_id or "",
        ) if value
    ))
    entities = tuple(sorted(dict.fromkeys(
        str(value).upper() for value in item.entities if str(value).strip()
    )))
    scope = str(requirements.requested_scope or "").strip().casefold()
    periods = _dependency_period_tokens(item)
    # A dependency edge must be based on a concrete input contract.  Missing
    # entity/metric/scope/period context is precisely where two obligations
    # can look similar while referring to different source cells.
    if not metrics or not entities or not scope or not periods:
        return None
    return entities, metrics, scope, periods, str(requirements.period_kind or "")


def _comparison_receipt_signature(
    answer: Answer,
    item: Obligation,
) -> tuple[tuple[str, ...], ...]:
    """Collect stable source identity used to confirm shared inputs.

    Period labels and claim scopes may legitimately differ between a direct
    source fact and the period-comparison adapter even when both point to the
    same typed source cell.  Cell/version identity is the conservative common
    provenance signal here; normalized obligation periods and scope are
    checked separately by ``_comparison_dependency_signature``.
    """
    records: set[tuple[str, ...]] = set()
    for index, claim in enumerate(answer.claims):
        owners = _claim_obligation_ids(claim)
        if owners and item.obligation_id not in owners:
            continue
        if not owners and len(answer.claims) != 1:
            continue
        sources: list[dict[str, Any]] = [claim]
        sources.extend(
            receipt.metadata for receipt in _receipts_for_claim(answer, claim, index)
            if isinstance(receipt.metadata, dict)
        )
        for source in sources:
            if not isinstance(source, dict):
                continue
            raw_cells: list[object] = []
            for key in ("source_cell_id", "cell_id", "source_cell", "source_cell_ids"):
                value = source.get(key)
                if isinstance(value, (list, tuple, set)):
                    raw_cells.extend(value)
                elif value:
                    raw_cells.append(value)
            versions = tuple(
                str(source.get(key) or "").strip().casefold()
                for key in ("document_version_id", "version_id", "document_version")
                if source.get(key)
            )
            for cell in raw_cells:
                cell_value = str(cell).strip().casefold()
                if cell_value:
                    records.add((cell_value, *versions))
    return tuple(sorted(records))


def _comparison_dependency_reason_class(reasons: Iterable[str]) -> str:
    values = tuple(str(reason) for reason in reasons if reason)
    if any(
        reason in _KNOWN_PERIOD_MISSING_REASONS
        or reason.startswith("missing_known_period_value:")
        or reason.startswith("known_period_value_missing:")
        for reason in values
    ):
        return "known_period_missing"
    if any(
        reason in _COMPARISON_MISSING_PERIOD_REASONS
        or reason.startswith("calculation_requires_two_operands:")
        for reason in values
    ):
        return "comparison_incomplete"
    return "other"


def _comparison_goal_label(item: Obligation) -> str:
    operation = _authority_item_operation(item)
    operation_labels = {
        "difference": "chênh lệch",
        "percentage_change": "tỷ lệ thay đổi",
        "ratio": "tỷ lệ",
        "period_comparison": "so sánh giữa các kỳ",
        "comparison": "so sánh",
    }
    return f"{operation_labels.get(operation, operation)} {obligation_label(item)}".strip()


def _comparison_dependency_contexts(
    answer: Answer,
    items: tuple[Obligation, ...],
) -> dict[str, dict[str, Any]]:
    """Build explicit shared-input edges without merging obligation outcomes."""
    details = _validation_obligation_details(answer)
    groups: dict[tuple[object, ...], list[tuple[Obligation, str, tuple[tuple[str, ...], ...]]]] = {}
    for item in items:
        signature = _comparison_dependency_signature(item)
        if signature is None:
            continue
        reasons = _authority_reason_codes(item, details.get(item.obligation_id), answer)
        reason_class = _comparison_dependency_reason_class(reasons)
        if reason_class == "other":
            continue
        groups.setdefault(signature, []).append((
            item,
            reason_class,
            _comparison_receipt_signature(answer, item),
        ))

    contexts: dict[str, dict[str, Any]] = {}
    for signature, members in groups.items():
        operations = {_authority_item_operation(item) for item, _reason_class, _receipts in members}
        reason_classes = {reason_class for _item, reason_class, _receipts in members}
        receipt_sets = [
            set(receipts) for _item, _reason_class, receipts in members if receipts
        ]
        # Pair a calculation with its period-comparison consequence.  Do not
        # connect two unresolved labels merely because their metric matches,
        # and do not connect known-period-missing with unknown comparison data.
        if "period_comparison" not in operations or not operations.intersection(
            _COMPARISON_DEPENDENCY_OPERATIONS - {"period_comparison"}
        ):
            continue
        if len(reason_classes) != 1 or reason_classes != {"comparison_incomplete"}:
            continue
        if len(receipt_sets) > 1 and not set.intersection(*receipt_sets):
            continue
        entities, metrics, scope, periods, period_kind = signature
        readable = "-".join(
            str(value).replace(" ", "_")
            for value in (*entities, *metrics, scope, *periods)
            if value
        )
        dependency_id = f"comparison:{readable}"[:180]
        for item, _reason_class, _receipts in members:
            contexts[item.obligation_id] = {
                "dependency_id": dependency_id,
                "dependency_scope": {
                    "entities": list(entities),
                    "metric_keys": list(metrics),
                    "requested_scope": scope,
                    "requested_periods": list(periods),
                    "period_kind": period_kind,
                },
                "goal_id": item.obligation_id,
                "goal_label": _comparison_goal_label(item),
            }
    return contexts


def _claim_has_typed_list_identity(claim: dict[str, Any]) -> bool:
    """Return whether a list claim carries an accepted member identity."""
    for key in ("members", "member_names", "identities", "identity_claims"):
        values = claim.get(key)
        if isinstance(values, dict):
            values = tuple(values.values())
        if isinstance(values, (list, tuple, set)) and any(
            value not in (None, "") for value in values
        ):
            return True
    claim_type = str(claim.get("claim_type") or "").lower()
    if claim_type in {"identity", "entity_identity", "member", "roster_member"}:
        return any(
            claim.get(key) not in (None, "")
            for key in (
                "identity", "name", "member_name", "person_name",
                "holder_name", "shareholder_name", "company_name", "entity_name",
            )
        )
    # Financial-document adapters expose typed rows rather than a separate
    # ``members`` array.  One validated direct row is still a useful partial
    # list observation; requiring a completeness marker here would turn a
    # dated collateral/borrower fact into a reference-only quote.
    if claim.get("direct") is True:
        concept = str(claim.get("concept_id") or claim.get("topic") or "")
        facts = claim.get("facts")
        if concept in _FINANCIAL_DOCUMENT_TOPIC_IDS and isinstance(facts, (list, tuple)):
            for fact in facts:
                if not isinstance(fact, dict):
                    continue
                if concept == "loan_industry_breakdown":
                    has_value = (
                        fact.get("amount") is not None
                        and str(fact.get("amount_unit") or "").strip()
                    ) or (
                        fact.get("percentage") is not None
                        and str(fact.get("percentage_unit") or "").strip()
                    )
                    if str(fact.get("industry") or "").strip() and has_value:
                        return True
                elif concept == "borrower_companies":
                    if (
                        str(fact.get("borrower") or "").strip()
                        and str(fact.get("relationship") or "").strip()
                        == "lender_to_borrower"
                    ):
                        return True
                elif concept == "lender_debt_ranking":
                    if (
                        str(fact.get("lender") or "").strip()
                        and fact.get("amount") is not None
                        and str(fact.get("amount_unit") or "").strip()
                    ):
                        return True
                elif concept == "collateral_assets":
                    if (
                        str(fact.get("asset_or_project") or "").strip()
                        and str(fact.get("relationship") or "").strip()
                        == "collateral_for_debt"
                    ):
                        return True
    return False


def _claim_has_typed_rank_result(claim: dict[str, Any], operation: str) -> bool:
    """Return whether a claim carries a selected, typed ranking result.

    A related-party table or prose excerpt may be useful evidence while still
    lacking the winner required by ``maximum``/``minimum``.  Only a typed
    ranking claim or an explicit selected/winner marker may discharge that
    operation.
    """
    claim_operation = str(claim.get("operation") or "").lower()
    claim_type = str(claim.get("claim_type") or "").lower()
    accepted_operations = {operation}
    if operation in {"maximum", "minimum"}:
        accepted_operations.add("ranking")
    if claim_operation not in accepted_operations and claim_type not in {
        "ranking", "ranked", "maximum", "minimum",
    }:
        return False
    has_identity_or_marker = _claim_has_typed_list_identity(claim) or any(
        claim.get(key) not in (None, "", (), [], {})
        for key in (
            "winner", "winner_name", "selected", "selected_member", "top",
            "rank", "ranked", "ranking_result", "maximum", "minimum",
        )
    )
    if not has_identity_or_marker:
        return False
    if claim_type in {"ranking", "ranked", "maximum", "minimum"}:
        return True
    return any(
        claim.get(key) not in (None, "", (), [], {})
        for key in (
            "winner", "winner_name", "selected", "selected_member", "top",
            "rank", "ranked", "ranking_result",
        )
    )


def _is_typed_research_result(claim: dict[str, Any]) -> bool:
    claim_type = str(claim.get("claim_type") or "").lower()
    operation = str(claim.get("operation") or "").lower()
    return (
        claim_type in {"research", "causal", "causal_analysis", "analysis", "explanation"}
        or operation in {"research", "causal_analysis"}
        or any(claim.get(key) not in (None, "", (), [], {}) for key in ("cause", "causes", "drivers", "explanation"))
    )


def _list_quote_requires_reference(
    item: Obligation,
    claim_indexes: tuple[int, ...],
    answer: Answer,
    detail: dict[str, Any] | None,
) -> bool:
    """Keep an incomplete quote-only roster as evidence, not an answer."""
    operation = _authority_item_operation(item)
    if operation in {"ranking", "maximum", "minimum"}:
        return bool(claim_indexes) and not any(
            _claim_has_typed_rank_result(answer.claims[index], operation)
            for index in claim_indexes
        )
    if operation not in {"list", "complete_set"} or not claim_indexes:
        return False
    failures = detail.get("failures") if isinstance(detail, dict) else ()
    if isinstance(failures, str):
        failures = (failures,)
    if "operation_incomplete" not in set(failures or ()) and not (
        item.requirements and item.requirements.completeness_required
    ):
        return False
    return not any(
        _claim_has_typed_list_identity(answer.claims[index])
        for index in claim_indexes
    )


def _authority_final_status(
    item: Obligation,
    direct_claims: tuple[dict[str, Any], ...],
    detail: dict[str, Any] | None,
    reasons: tuple[str, ...],
    answer: Answer,
) -> tuple[str, bool]:
    requirements = item.requirements
    if requirements is None:
        return ("full" if direct_claims else "insufficient", bool(direct_claims))
    if not direct_claims:
        return "insufficient", False
    failures = list(reasons)
    if detail and detail.get("passed") is False:
        failures.extend(str(value) for value in detail.get("failures") or () if value)
    if requirements.unresolved:
        causal_research = (
            item.kind == "research"
            and set(requirements.unresolved) <= _RESEARCH_ANALYSIS_GAPS
            and any(_is_typed_research_result(claim) for claim in direct_claims)
        )
        if not causal_research:
            return "partial", False
        failures = [
            failure for failure in failures
            if failure not in _RESEARCH_ANALYSIS_GAPS
        ]
    if not _authority_has_derived_result(direct_claims, item):
        # Missing operands are a partial computation, never a conditional
        # result. The operation failure remains visible in routing metadata.
        return "partial", False
    if failures:
        return "partial", False
    return "full", True


def reconcile_answer_obligations(
    answer: Answer,
    obligations: tuple[Obligation, ...] | None = None,
) -> Answer:
    """Give the final answer one authoritative state and residual ledger.

    This runs after all source fallback and semantic validation. It consumes
    accepted claims and their existing validation metadata; it does not invoke
    retrieval, parsing, calculation, or an LLM. The composer can therefore
    render the exact result of this reconciliation for every publication
    channel.
    """
    # Education is an independent direct deliverable. It has no financial
    # requirements, but it must remain in the final authority ledger so a
    # mixed education + financial turn cannot lose the valid definition while
    # the numeric obligation is downgraded.
    items = tuple(obligations or ())
    if not items:
        return answer
    details = _validation_obligation_details(answer)
    comparison_contexts = _comparison_dependency_contexts(answer, items)
    contribution_items = tuple(
        item for item in items
        if item.concept_id == "contribution_to_business_results"
        or item.requirements and (
            "contribution_to_business_results" in item.requirements.required_concepts
            or item.requirements.qualitative_concept == "contribution_to_business_results"
            or "entity_contribution_analysis_unsupported" in item.requirements.unresolved
        )
    )
    authority_items: list[dict[str, Any]] = []
    reference_indexes: set[int] = set()
    direct_obligation_ids: list[str] = []
    partial_obligation_ids: list[str] = []
    unresolved_obligation_ids: list[str] = []
    residual_reasons: list[str] = []
    statuses: dict[str, str] = {}
    for item in items:
        detail = details.get(item.obligation_id)
        claim_indexes = tuple(
            index for index, claim in enumerate(answer.claims)
            if _authority_claim_matches(claim, index, item, items, answer)
        )
        operation = _authority_item_operation(item)
        source_comparison: dict[str, Any] | None = None
        if operation == "source_arbitration":
            source_comparison = _source_comparison_for_indexes(
                answer,
                claim_indexes,
                text=item.query_text,
            )
        # Roster and investment claims are references when an explicit
        # contribution-analysis obligation is still unresolved.
        # Normalization records the user's purpose.  A source adapter may
        # choose ``list`` for a roster lookup even when that lookup is only
        # evidence for an unsupported contribution analysis, so operation
        # alone cannot establish an independent list deliverable.  Preserve
        # the legacy operation fallback for obligations created before the
        # typed role was introduced.
        explicit_list_goal = item.answer_role == "direct" and (
            item.operation in {"list", "complete_set"} or bool(
                item.requirements and item.requirements.operation in {"list", "complete_set"}
            )
        )
        support_role = item.answer_role == "support"
        legacy_related_context = item.answer_role == "direct" and not explicit_list_goal
        reference_insufficient = _list_quote_requires_reference(
            item, claim_indexes, answer, detail,
        )
        reference = support_role and bool(claim_indexes)
        reference = reference or (bool(contribution_items) and item not in contribution_items and (
            support_role or legacy_related_context
        ) and any(
            str(answer.claims[index].get("concept_id") or "") in {
                "subsidiaries", "associates", "related_parties", "investment_in_associates",
            }
            for index in claim_indexes
        ))
        source_reference = bool(
            source_comparison
            and source_comparison.get("status") in {"single", "duplicate", "conflict", "unknown"}
            and source_comparison.get("evidence_ids")
        )
        reference = reference or reference_insufficient or source_reference
        reference_claims = claim_indexes if reference else ()
        if reference:
            reference_indexes.update(claim_indexes)
            claim_indexes = ()

        # Source operands are useful evidence but cannot answer a pure
        # calculation request when the derived result was never produced.
        # Keep an explicitly requested scalar amount direct when normalization
        # created a separate lookup obligation for it.  A period comparison
        # has a different success shape (two observed periods rather than a
        # derived claim), but its single-period source is still reference
        # evidence at this final authority boundary.
        period_comparison_incomplete = (
            operation == "period_comparison"
            and _authority_period_comparison_is_incomplete(claim_indexes, answer)
        )
        calculation_incomplete = bool(
            operation in _NUMERIC_OPERATIONS
            and claim_indexes
            and not _authority_has_derived_result(
                tuple(answer.claims[index] for index in claim_indexes), item,
            )
        ) or period_comparison_incomplete
        if calculation_incomplete:
            direct_elsewhere: set[int] = set()
            for index in claim_indexes:
                claim = answer.claims[index]
                if _is_derived(claim):
                    continue
                if any(
                    other is not item
                    and other.answer_role == "direct"
                    and _authority_item_operation(other) not in (
                        _NUMERIC_OPERATIONS | {"period_comparison", "comparison"}
                    )
                    and _authority_claim_matches(claim, index, other, items, answer)
                    for other in items
                ):
                    direct_elsewhere.add(index)
            operand_references = tuple(
                index for index in claim_indexes
                if index not in direct_elsewhere and not _is_derived(answer.claims[index])
            )
            if operand_references:
                reference_claims = tuple(dict.fromkeys((*reference_claims, *operand_references)))
                reference_indexes.update(operand_references)
                claim_indexes = tuple(index for index in claim_indexes if index not in operand_references)
                reference = True
        scoped_claims = tuple(answer.claims[index] for index in claim_indexes)
        reasons = _authority_reason_codes(item, detail, answer)
        if period_comparison_incomplete:
            # The final ledger should tell the user which part is missing;
            # semantic validation keeps ``operation_incomplete`` in its raw
            # diagnostics, while authority uses this scoped explanation.
            reasons = tuple(
                reason for reason in reasons if reason != "operation_incomplete"
            )
            reasons = tuple(dict.fromkeys((*reasons, "comparison_period_unresolved")))
        status, passed = _authority_final_status(item, scoped_claims, detail, reasons, answer)
        if (
            status == "partial"
            and item.requirements is not None
            and item.requirements.operation in _NUMERIC_OPERATIONS
            and not _authority_has_derived_result(scoped_claims, item)
        ):
            reasons = tuple(dict.fromkeys((*reasons, "operation_incomplete")))
        # A source validation detail can be stale after fallback; claims are
        # the accepted publication set, while the detail supplies reasons.
        if reference:
            status, passed = ("insufficient", False) if reference_insufficient else ("partial", False)
        statuses[item.obligation_id] = status
        if passed:
            direct_obligation_ids.append(item.obligation_id)
        elif status == "partial":
            partial_obligation_ids.append(item.obligation_id)
        else:
            unresolved_obligation_ids.append(item.obligation_id)
        if not passed and (
            item.answer_role != "support" or _latest_support_obligation(item)
        ):
            residual_reasons.extend(reasons or ("obligation_unanswered",))
        authority_item = {
            "obligation_id": item.obligation_id,
            "kind": item.kind,
            "concept_id": item.concept_id,
            "qualitative_concept": (
                item.requirements.qualitative_concept
                if item.requirements is not None
                else None
            ),
            "operation": operation,
            "answer_role": item.answer_role,
            "direct_claim_indices": list(claim_indexes),
            "reference_claim_indices": list(reference_claims),
            "status": status,
            "passed": passed,
            "reasons": list(dict.fromkeys(reasons)),
            "unresolved": list(item.requirements.unresolved if item.requirements else ()),
            "reference_only": reference,
        }
        if source_comparison is not None:
            authority_item["source_comparison"] = source_comparison
        # This metadata is an explicit shared-input edge for the composer.
        # It does not alter status, direct/reference ownership, or residual
        # reason cardinality for either obligation.
        authority_item.update(comparison_contexts.get(item.obligation_id, {}))
        authority_items.append(authority_item)

    if not authority_items:
        return answer
    # A reference-only roster is useful context but cannot make the turn a
    # partial contribution answer. Count only obligations with accepted direct
    # claim indexes here; reference indexes remain separately expandable.
    has_direct = any(bool(item.get("direct_claim_indices")) for item in authority_items)
    has_reference = bool(reference_indexes)
    has_partial_source_reference = any(
        bool(item.get("reference_claim_indices"))
        and isinstance(item.get("source_comparison"), dict)
        and item["source_comparison"].get("status") in {"single", "duplicate", "conflict", "unknown"}
        for item in authority_items
    )
    required_authority_items = [
        item for item in authority_items
        if item["answer_role"] != "support"
        or set(item.get("unresolved") or ()) == {"latest_period_unverified"}
    ]
    passed_all = bool(required_authority_items) and all(
        item["passed"] for item in required_authority_items
    )
    # Preserve terminal states selected by admission/policy. Reconciliation
    # governs only publishable execution states.
    if answer.state in {"clarify", "out_of_scope", "review_required", "failed"}:
        final_state = answer.state
    elif passed_all and not residual_reasons:
        # Preserve a source-supported condition; only incomplete obligations
        # are downgraded by this boundary.
        final_state = "conditional" if answer.state == "conditional" else "full"
    elif has_direct or has_partial_source_reference:
        final_state = "partial"
    elif has_reference:
        final_state = "insufficient"
    else:
        final_state = "insufficient"
    residual_reasons = list(dict.fromkeys(residual_reasons))
    authority = {
        "version": _FINAL_AUTHORITY_VERSION,
        "source_state": answer.state,
        "final_state": final_state,
        "passed": final_state == "full",
        "obligations": authority_items,
        "direct_obligation_ids": list(dict.fromkeys(direct_obligation_ids)),
        "partial_obligation_ids": list(dict.fromkeys(partial_obligation_ids)),
        "unresolved_obligation_ids": list(dict.fromkeys(unresolved_obligation_ids)),
        "reference_claim_indices": sorted(reference_indexes),
        "residual_reasons": residual_reasons,
    }
    metadata = dict(answer.routing_metadata)
    metadata["answer_authority"] = authority
    outcomes = metadata.get("obligation_results")
    if isinstance(outcomes, (list, tuple)):
        updated_outcomes = []
        for outcome in outcomes:
            if not isinstance(outcome, dict):
                updated_outcomes.append(outcome)
                continue
            outcome = dict(outcome)
            obligation_id = str(outcome.get("obligation_id") or "")
            if obligation_id in statuses:
                outcome["source_status"] = outcome.get("source_status", outcome.get("status"))
                outcome["status"] = statuses[obligation_id]
                outcome["final_status"] = statuses[obligation_id]
            updated_outcomes.append(outcome)
        metadata["obligation_results"] = updated_outcomes
    component_states = metadata.get("component_states")
    if isinstance(component_states, dict):
        updated_states = dict(component_states)
        route_statuses: dict[str, list[str]] = {}
        for outcome in metadata.get("obligation_results", ()):
            if isinstance(outcome, dict) and outcome.get("route_id") and outcome.get("status"):
                route_statuses.setdefault(str(outcome["route_id"]), []).append(str(outcome["status"]))
        for route_id, route_values in route_statuses.items():
            updated_states[route_id] = "full" if all(value == "full" for value in route_values) else "partial" if any(value in {"full", "partial"} for value in route_values) else "insufficient"
        metadata["component_states"] = updated_states
    degradation = answer.degradation
    if final_state == "full":
        degradation = None
    elif final_state == "partial" and not degradation:
        degradation = "obligations_incomplete"
    elif final_state == "insufficient" and not degradation:
        degradation = "obligations_unresolved"
    return replace(answer, state=final_state, degradation=degradation, routing_metadata=metadata)


def apply_delivery_acceptance(answer: Answer, acceptance: Any) -> Answer:
    """Apply the post-compose result at the existing authority boundary.

    The composer never changes business state.  This helper records the
    independent delivery check and, when a verified direct claim was omitted
    from the final text, downgrades publication to ``partial`` with a scoped
    delivery reason.  Source/evidence gaps stay separate and retain the
    authority's data-status semantics.
    """
    if acceptance is None:
        return answer
    try:
        acceptance_data = acceptance.as_dict()
    except AttributeError:
        acceptance_data = {
            "valid": bool(getattr(acceptance, "valid", False)),
            "missing_components": list(getattr(acceptance, "missing_components", ()) or ()),
            "delivery_missing_reasons": list(getattr(acceptance, "delivery_missing_reasons", ()) or ()),
            "evidence_complete": bool(getattr(acceptance, "evidence_complete", True)),
            "blocked_components": list(getattr(acceptance, "blocked_components", ()) or ()),
            "source_missing_reasons": list(getattr(acceptance, "source_missing_reasons", ()) or ()),
        }
    metadata = dict(answer.routing_metadata)
    metadata["delivery_acceptance"] = acceptance_data
    authority = metadata.get("answer_authority")
    if not isinstance(authority, dict) or acceptance_data.get("valid"):
        if not isinstance(authority, dict):
            return replace(answer, routing_metadata=metadata)
        # A bounded retry may call this helper after a previous delivery
        # failure was applied. Rebuild from the preserved source authority so
        # stale delivery reasons cannot survive a successful recomposition or
        # erase an independent source gap.
        source_authority = metadata.get("delivery_source_authority")
        if not isinstance(source_authority, dict):
            return replace(answer, routing_metadata=metadata)
        restored = dict(source_authority)
        restored.pop("delivery_missing_components", None)
        restored.pop("delivery_missing_reasons", None)
        restored["evidence_complete"] = bool(
            restored.get("evidence_complete", acceptance_data.get("evidence_complete", True))
        )
        metadata["answer_authority"] = restored
        source_state = str(metadata.get("delivery_source_state") or restored.get("final_state") or answer.state)
        if source_state not in {
            "full", "conditional", "partial", "clarify", "insufficient",
            "review_required", "out_of_scope", "failed",
        }:
            source_state = answer.state
        source_degradation = metadata.get("delivery_source_degradation")
        if source_state == "full":
            degradation = source_degradation
        elif source_state == "partial":
            degradation = source_degradation or "obligations_incomplete"
        elif source_state == "insufficient":
            degradation = source_degradation or "obligations_unresolved"
        else:
            degradation = source_degradation
        return replace(answer, state=source_state, degradation=degradation, routing_metadata=metadata)

    # Preserve the authority before this delivery decision changes its final
    # state. The snapshot is intentionally source-only and is reused on each
    # later call; obligation statuses and source residuals are never merged.
    source_authority = metadata.get("delivery_source_authority")
    if not isinstance(source_authority, dict):
        source_authority = dict(authority)
        source_authority.pop("delivery_missing_components", None)
        source_authority.pop("delivery_missing_reasons", None)
        metadata["delivery_source_authority"] = dict(source_authority)
        metadata["delivery_source_state"] = answer.state
        metadata["delivery_source_degradation"] = answer.degradation
    authority = dict(source_authority)
    delivery_reasons = tuple(dict.fromkeys(
        str(reason) for reason in acceptance_data.get("delivery_missing_reasons") or () if reason
    ))
    blocked = tuple(dict.fromkeys(
        str(value) for value in acceptance_data.get("blocked_components") or () if value
    ))
    source_reasons = tuple(dict.fromkeys(
        str(reason) for reason in acceptance_data.get("source_missing_reasons") or () if reason
    ))
    residual = list(dict.fromkeys(str(value) for value in authority.get("residual_reasons") or () if value))
    residual.extend(reason for reason in delivery_reasons if reason not in residual)
    # A source gap normally already has a precise semantic reason (for
    # example missing_metrics or operation_incomplete).  Keep a bounded
    # fallback only when no such reason exists; never label a valid source as
    # insufficient data merely because the renderer omitted a component.
    if blocked and not residual:
        residual.extend(reason for reason in source_reasons if reason not in residual)
    authority["residual_reasons"] = list(dict.fromkeys(residual))
    authority["delivery_missing_components"] = list(dict.fromkeys(
        str(value) for value in acceptance_data.get("missing_components") or () if value
    ))
    authority["delivery_missing_reasons"] = list(delivery_reasons)
    authority["evidence_complete"] = bool(acceptance_data.get("evidence_complete", True))

    current_state = answer.state
    if current_state in {"clarify", "out_of_scope", "review_required", "failed"}:
        final_state = current_state
    elif delivery_reasons:
        # The independent check proved that the source-backed component exists
        # but was not delivered.  This is useful partial content, never an
        # ``insufficient`` data claim.
        final_state = "partial" if answer.claims else "insufficient"
    elif blocked:
        # Keep source authority's state when available.  If it was incorrectly
        # full because a required output component was missing from an older
        # normalized contract, derive the conservative state from claims.
        final_state = current_state
        if final_state == "full":
            final_state = "partial" if answer.claims else "insufficient"
    else:
        final_state = current_state
    authority["final_state"] = final_state
    authority["passed"] = final_state == "full"
    metadata["answer_authority"] = authority
    degradation = answer.degradation
    if delivery_reasons and final_state == "partial":
        degradation = "delivery_incomplete"
    elif final_state == "partial" and not degradation:
        degradation = "obligations_incomplete"
    elif final_state == "insufficient" and not degradation:
        degradation = "obligations_unresolved"
    return replace(answer, state=final_state, degradation=degradation, routing_metadata=metadata)


def _answer_fingerprint(answer: Answer) -> str:
    return hashlib.sha256(json.dumps({"text": answer.text, "claims": answer.claims,
        "evidence": [asdict(item) for item in answer.evidence]}, sort_keys=True,
        default=str, ensure_ascii=False).encode("utf-8")).hexdigest()


def _receipts_for_claim(answer: Answer, claim: dict, index: int) -> tuple[EvidenceReceipt, ...]:
    ids = set(str(value) for value in claim.get("evidence_ids", ()))
    if ids:
        return tuple(item for item in answer.evidence if item.evidence_id in ids)
    claim_id = str(claim.get("claim_id") or "")
    linked = tuple(item for item in answer.evidence if claim_id and item.claim_scope == claim_id)
    if linked:
        return linked
    if len(answer.evidence) == 1:
        return answer.evidence
    if len(answer.evidence) == len(answer.claims):
        return (answer.evidence[index],)
    return ()


_EXPLANATION_ISSUER_KEYS = ("ticker",)
_EXPLANATION_METRIC_KEYS = ("metric",)
_EXPLANATION_PERIOD_KEYS = ("period_end",)
_EXPLANATION_SCOPE_KEYS = ("scope",)
_EXPLANATION_BASIS_KEYS = ("comparability_basis",)


def _is_explanation_requirement(req: AnswerObligation | None) -> bool:
    if req is None:
        return False
    return bool(
        req.qualitative_concept == EXPLANATION_CONCEPT_ID
        or EXPLANATION_CONCEPT_ID in req.required_concepts
    ) and any(
        facet.facet_id == EXPLANATION_METRIC_FACET_ID
        for facet in req.facets
    )


def _explanation_period(value: Any, source: dict[str, Any] | None = None) -> date | None:
    if isinstance(value, date):
        return value
    parsed = _parse_date(value)
    if parsed:
        return parsed
    raw = str(value or "").strip()
    year = (source or {}).get("year") if isinstance(source, dict) else None
    # Keep quarter forms useful for typed source metadata without guessing a
    # year from the surrounding question.
    match = re.fullmatch(r"(?:(20\d{2})[-/]?)?Q([1-4])", raw, re.IGNORECASE)
    if match and (match.group(1) or year):
        actual_year = int(match.group(1) or year)
        month = int(match.group(2)) * 3
        return date(actual_year, month, {3: 31, 6: 30, 9: 30, 12: 31}[month])
    return None


def _explanation_source_periods(
    claim: dict[str, Any],
    receipts: tuple[EvidenceReceipt, ...],
) -> tuple[date, ...]:
    periods: list[date] = []
    sources = (claim, *(receipt.metadata for receipt in receipts))
    for source in sources:
        if not isinstance(source, dict):
            continue
        for key in _EXPLANATION_PERIOD_KEYS:
            parsed = _explanation_period(source.get(key), source)
            if parsed:
                periods.append(parsed)
    return tuple(dict.fromkeys(periods))


def _canonical_explanation_scope(value: Any) -> str | None:
    folded = _fold(value)
    return (
        "consolidated" if folded in {"consolidated", "hop nhat"}
        else "separate" if folded in {"separate", "standalone", "rieng le"}
        else None
    )


def _canonical_explanation_basis(value: Any) -> str | None:
    folded = _fold(value)
    if any(token in folded for token in ("adjusted", "restated", "recast", "dieu chinh", "trinh bay lai")):
        return "adjusted"
    if any(token in folded for token in ("reported", "as reported", "original", "bao cao", "cong bo")):
        return "reported"
    return None


def _explanation_quote_has_cause(quote: Any, metric: str) -> bool:
    """Use the literal source line as a cause only when it is metric-linked."""
    canonical_metric = {
        "net revenue": "net_revenue",
        "doanh thu thuan": "net_revenue",
        "net income after tax": "net_income_after_tax",
        "profit after tax": "net_income_after_tax",
    }.get(_fold(metric), metric)
    if canonical_metric not in _METRICS_BY_KEY:
        return False
    # Reuse the adapter's linkage rule so a shared HDC revenue/profit causal
    # sentence remains admissible while adjacent-metric explanations stay
    # rejected consistently at both boundaries.
    return bool(_explanation_metric_cause_supported(str(quote or ""), canonical_metric))


def _explanation_claim_rejections(
    claim: dict[str, Any],
    receipts: tuple[EvidenceReceipt, ...],
    obligation: Obligation,
) -> tuple[str, ...]:
    """Validate the closed issuer-explanation claim contract.

    The claim is accepted only when its typed metric, cause, source issuer,
    period, scope, and comparison basis are independently present.  A
    request ticker copied onto a claim is not treated as proof of the source
    issuer; source metadata must carry an issuer identity as well.
    """
    req = obligation.requirements
    if not _is_explanation_requirement(req):
        return ()
    failures: list[str] = []

    def field(source: dict[str, Any], keys: tuple[str, ...]) -> Any:
        for key in keys:
            value = source.get(key)
            if value not in (None, "", (), [], {}):
                return value
        return None

    def canonical_metric(value: Any) -> str | None:
        folded = _fold(value)
        if not folded:
            return None
        for key, spec in _METRICS_BY_KEY.items():
            if folded in {_fold(key), _fold(spec.label), *(_fold(alias) for alias in spec.aliases)}:
                return key
        return folded

    claim_type = str(claim.get("claim_type") or "").strip().lower()
    if claim_type != EXPLANATION_CLAIM_TYPE:
        failures.append("explanation_claim_type_mismatch")
    if str(claim.get("concept_id") or "") != EXPLANATION_CONCEPT_ID:
        failures.append("explanation_concept_mismatch")

    metric_facets = tuple(
        facet for facet in req.facets
        if facet.facet_id == EXPLANATION_METRIC_FACET_ID
    )
    expected_metrics = {
        canonical_metric(alias)
        for facet in metric_facets
        for alias in facet.aliases
        if canonical_metric(alias)
    }
    claim_metric = canonical_metric(field(claim, _EXPLANATION_METRIC_KEYS))

    # The adapter duplicates source coordinates on the bound receipt. Compare
    # claim and receipt independently; a correct claim must not mask a wrong
    # source coordinate, and vice versa.
    bound_receipts = tuple(
        receipt for receipt in receipts
        if _fold(receipt.metadata.get("source_kind")) == "company published"
    )
    if not bound_receipts:
        failures.append("explanation_source_unverified")
    receipt_metrics: list[str | None] = []
    receipt_issuers: list[str] = []
    receipt_periods: list[date] = []
    receipt_scopes: list[str] = []
    receipt_bases: list[str] = []
    claim_periods = _explanation_source_periods(claim, ())
    claim_scope = _canonical_explanation_scope(field(claim, _EXPLANATION_SCOPE_KEYS))
    claim_basis = _canonical_explanation_basis(field(claim, _EXPLANATION_BASIS_KEYS))
    claim_issuer = str(field(claim, _EXPLANATION_ISSUER_KEYS) or "").strip().upper()

    if claim_metric is None or not expected_metrics or claim_metric not in expected_metrics:
        failures.append("explanation_metric_mismatch")
    if not claim_periods:
        failures.append("explanation_period_unverified")
    if claim_scope is None:
        failures.append("explanation_scope_unverified")
    if claim_basis is None:
        failures.append("explanation_basis_unverified")

    claim_quote = str(claim.get("quote") or claim.get("text") or "").strip()
    metric = next(iter(expected_metrics), "")
    if not _explanation_quote_has_cause(claim_quote, metric):
        failures.append("explanation_cause_unverified")

    for receipt in bound_receipts:
        metadata = receipt.metadata
        receipt_metric = canonical_metric(field(metadata, _EXPLANATION_METRIC_KEYS))
        receipt_metrics.append(receipt_metric)
        if receipt_metric is None or not expected_metrics or receipt_metric not in expected_metrics:
            failures.append("explanation_metric_mismatch")
        if claim_metric is not None and receipt_metric is not None and receipt_metric != claim_metric:
            failures.append("explanation_metric_mismatch")

        issuer = str(field(metadata, _EXPLANATION_ISSUER_KEYS) or "").strip().upper()
        if issuer:
            receipt_issuers.append(issuer)
        else:
            failures.append("explanation_issuer_unverified")
        if claim_issuer and issuer and claim_issuer != issuer:
            failures.append("explanation_issuer_mismatch")

        periods = _explanation_source_periods({}, (receipt,))
        receipt_periods.extend(periods)
        if not periods:
            failures.append("explanation_period_unverified")
        elif claim_periods and not set(periods).intersection(claim_periods):
            failures.append("explanation_period_mismatch")

        scope = _canonical_explanation_scope(field(metadata, _EXPLANATION_SCOPE_KEYS))
        if scope:
            receipt_scopes.append(scope)
        else:
            failures.append("explanation_scope_unverified")
        if claim_scope and scope and claim_scope != scope:
            failures.append("explanation_scope_mismatch")

        basis = _canonical_explanation_basis(field(metadata, _EXPLANATION_BASIS_KEYS))
        if basis:
            receipt_bases.append(basis)
        else:
            failures.append("explanation_basis_unverified")
        if claim_basis and basis and claim_basis != basis:
            failures.append("explanation_basis_mismatch")

        receipt_quote = str(metadata.get("quote") or "").strip()
        if not claim_quote or not receipt_quote or receipt_quote != claim_quote:
            failures.append("explanation_quote_unverified")
        if not metadata.get("document_version_id"):
            failures.append("explanation_source_unverified")

    requested_issuers = {str(value).strip().upper() for value in obligation.entities if str(value).strip()}
    if not receipt_issuers:
        failures.append("explanation_issuer_unverified")
    elif requested_issuers and not set(receipt_issuers).intersection(requested_issuers):
        failures.append("explanation_issuer_mismatch")
    if claim_issuer and requested_issuers and claim_issuer not in requested_issuers:
        failures.append("explanation_issuer_mismatch")

    source_periods = tuple(dict.fromkeys((*claim_periods, *receipt_periods)))
    expected_periods = tuple(req.requested_periods or ())
    if not expected_periods and req.requested_period is not None:
        expected_periods = (req.requested_period,)
    if req.requested_period_from and req.requested_period_to:
        if not any(req.requested_period_from <= value <= req.requested_period_to for value in source_periods):
            failures.append("explanation_period_mismatch" if source_periods else "explanation_period_unverified")
    elif expected_periods and not any(value in expected_periods for value in source_periods):
        failures.append("explanation_period_mismatch" if source_periods else "explanation_period_unverified")

    if req.requested_scope and receipt_scopes and req.requested_scope not in receipt_scopes:
        failures.append("explanation_scope_mismatch")
    if not receipt_scopes:
        failures.append("explanation_scope_unverified")

    expected_bases = {
        "adjusted"
        if any(_fold(alias) in {"adjusted", "restated", "dieu chinh", "trinh bay lai"}
               for facet in req.facets if facet.facet_id == "issuer_performance_basis" for alias in facet.aliases)
        else "reported"
    }
    if not receipt_bases:
        failures.append("explanation_basis_unverified")
    elif not set(receipt_bases).issubset(expected_bases):
        failures.append("explanation_basis_mismatch")
    return tuple(dict.fromkeys(failures))


def _claim_rejections(
    claim: dict,
    receipts: tuple[EvidenceReceipt, ...],
    obligation: Obligation,
    all_obligations: tuple[Obligation, ...] = (),
) -> tuple[str, ...]:
    req = obligation.requirements
    # A bounded dated observation may be retained as a reference for a latest
    # request.  Its freshness obligation remains unresolved in final
    # authority; support role only prevents the useful dated quote from being
    # discarded before that authority pass. Other unresolved identities and
    # unsupported plans remain fail-closed.
    latest_support_observation = bool(
        obligation.answer_role == "support"
        and req.unresolved
        and set(req.unresolved) == {"latest_period_unverified"}
    )
    if req.unresolved and not latest_support_observation:
        # Claims for a weaker surrogate requirement cannot stand in for an
        # unsupported original request, even when the source itself is valid.
        return tuple(req.unresolved)
    if _is_explanation_requirement(req):
        return _explanation_claim_rejections(claim, receipts, obligation)
    if _is_derived(claim) and not claim.get('operation'):
        # R2's accepted/verified label is not a substitute for a calculation
        # contract. Missing operation previously bypassed operand validation.
        return ('derived_operation_unverified',)
    if _is_derived(claim) and str(claim.get("operation") or "") in {
        "difference", "percentage_change", "ratio", "sum", "aggregation", "comparison", "period_comparison",
    }:
        return _derived_claim_rejections(claim, receipts, obligation, all_obligations or (obligation,))
    topic_rejections = _topic_observation_rejections(claim, obligation)
    if topic_rejections:
        return topic_rejections
    relation_rejections = _financial_relation_rejections(claim, receipts, obligation)
    if relation_rejections:
        return relation_rejections
    subjects = _claim_subjects(claim)
    metrics = {metric: (0,) for metric in req.metric_keys if _claim_matches_metric(claim, subjects, metric)}
    # An explicit incompatible metric id is stronger than a coincidental alias
    # in a copied row path or quote.
    if claim.get("metric") and req.metric_keys and claim["metric"] not in req.metric_keys:
        metrics = {}
    facets = {facet.facet_id: (0,) for facet in req.facets
              if any(_contains_phrase(subject, alias) for subject in subjects for alias in facet.aliases)}
    concept_match = str(claim.get("concept_id") or "") in {*req.required_concepts, req.qualitative_concept}
    reasons: list[str] = []
    if concept_match and claim.get("concept_id") == "related_parties" and not facets and any(
        facet.facet_id == "receivable_counterparties" for facet in req.facets
    ):
        reasons.append("dependent_subject_unverified")
    if not metrics and not facets and not concept_match and req.operation != "source_arbitration":
        reasons.append("metric_mismatch" if req.metric_keys else "facet_mismatch")
    numeric = bool(metrics) or any(facet.expected_unit and facet.facet_id in facets for facet in req.facets)
    if numeric and _claim_numeric_value(claim, tuple(metrics)) is None:
        reasons.append("numeric_value_unverified")
    one = Answer("full", "", "document_explanation", (claim,), receipts)
    relation_cross_issuer = _financial_relation_cross_issuer_verified(claim, receipts, obligation)
    if relation_cross_issuer:
        # For a verified borrower relation, ``claim.ticker`` is the queried
        # lender and receipt ``ticker`` may be the reporting borrower issuer.
        # The role-bound relation check has already matched both identities;
        # do not run the scalar issuer subset rule against the source issuer.
        tickers = {
            str(value).upper()
            for value in (claim.get("ticker"),)
            if value
        }
    else:
        tickers = {str(value).upper() for value in (claim.get("ticker"), *(receipt.metadata.get("ticker") for receipt in receipts)) if value}
    if obligation.entities and tickers and not tickers.issubset({value.upper() for value in obligation.entities}):
        reasons.append("entity_mismatch")
    elif obligation.entities and not tickers:
        reasons.append("entity_unverified")
    scope = _scope_result(one, req.requested_scope)
    if scope == "mismatch":
        reasons.append("scope_mismatch")
    elif scope == "unknown":
        reasons.append("scope_unverified")
    periods = _claim_periods(one)
    if (
        numeric
        and _parse_claim_period(claim) is None
        and _bound_point_observation_period(claim, receipts) is None
    ):
        # A report's date is not the date of every numeric cell it contains.
        # Qualitative document statements may still use document period_end,
        # but a numeric cell needs its own cell period (or a source ``period``
        # explicitly emitted for that cell).  Never borrow a document-only
        # ``period_end`` from the receipt.
        periods = tuple(
            value for receipt in receipts
            if (value := _numeric_receipt_period(receipt.metadata)) is not None
        )
    expected_periods = getattr(req, "requested_periods", ())
    if expected_periods:
        if any(value not in expected_periods for value in periods):
            reasons.append("period_mismatch")
        if not periods:
            reasons.append("period_unverified")
    else:
        period_result = _period_result(one, req.requested_period, req.requested_period_from, req.requested_period_to, observed_periods=periods)
        if period_result in {"prior", "future"}:
            reasons.append("period_mismatch")
        elif period_result == "unknown":
            reasons.append("period_unverified")
    if req.period_kind in {"quarter", "year_to_date", "annual"} and _needs_period_kind(req):
        kinds = tuple(_fold(value) for value in (
            claim.get("period_kind") or claim.get("period_basis"),
            *(receipt.metadata.get("period_kind") or receipt.metadata.get("period_basis") for receipt in receipts),
        ) if value)
        expected = _fold(req.period_kind)
        aliases = {"ytd": "year to date", "quarter only": "quarter", "standalone quarter": "quarter", "fy": "annual", "full year": "annual"}
        if not kinds:
            reasons.append("period_kind_unverified")
        elif any(aliases.get(value, value) != expected for value in kinds):
            reasons.append("period_kind_mismatch")
    if _unit_failures(one, req, metrics, facets):
        reasons.append("unit_mismatch")
    if req.requested_unit and not _requested_unit_matches(str(claim.get("unit") or ""), req.requested_unit):
        reasons.append("requested_unit_mismatch")
    if _hierarchy_failures(one, req, metrics):
        reasons.append("metric_hierarchy_mismatch")
    # Borrower observations carry their own source, period, and role binding
    # per fact.  The generic claim-level consistency pass would compare the
    # summary period against every receipt and reject a valid mixed-period
    # observation when one older row is present.
    if not _is_borrower_relation_obligation(obligation):
        reasons.extend(_source_consistency_rejections(claim, receipts, req, metrics, facets))
    if _relation_role_failures(claim, receipts, obligation):
        reasons.append("role_mismatch")
    if claim.get("unit_conversion") is not None:
        reasons.extend(_conversion_rejections(claim, receipts, obligation, all_obligations or (obligation,)))
    if _claim_period_coordinate_conflict(claim):
        reasons.append("period_mismatch")
    cutoff = _parse_date(req.knowledge_as_of)
    if cutoff:
        published = tuple(_parse_date(receipt.metadata.get("official_published_at")
                          or receipt.metadata.get("source_publication_date"))
                          for receipt in receipts)
        # available_at/ingested_at is an ingestion timestamp, not proof that a
        # public disclosure existed by the user's knowledge cutoff.
        if not published or any(value is None for value in published):
            reasons.append("knowledge_cutoff_unverified")
        if any(value is not None and value > cutoff for value in published):
            reasons.append("knowledge_cutoff_mismatch")
    return tuple(dict.fromkeys(reasons))


_RELATION_CONCEPT_PREDICATES = {
    "subsidiaries": "HAS_SUBSIDIARY",
    "associates": "HAS_ASSOCIATE",
    "board_of_directors": "HAS_BOARD_MEMBER",
    "executive_management": "HAS_EXECUTIVE",
    "chief_accountant": "HAS_CHIEF_ACCOUNTANT",
}


def _relation_role_failures(
    claim: dict,
    receipts: tuple[EvidenceReceipt, ...],
    obligation: Obligation,
) -> bool:
    """Reject an explicitly reported relation predicate with the wrong role.

    R2 document quotes often do not carry a graph predicate, so absence of a
    predicate remains acceptable.  When a claim or receipt does provide one,
    however, it must agree with the obligation's requested relation.  This is
    deliberately a small boundary check: it does not infer a relation from a
    company name or from prose in ``Answer.text``.
    """
    requirements = obligation.requirements
    if requirements is None:
        return False
    expected = {str(value).upper() for value in obligation.relation_predicates if value}
    if not expected:
        concepts = (
            *requirements.required_concepts,
            requirements.qualitative_concept,
            obligation.concept_id,
        )
        expected = {
            _RELATION_CONCEPT_PREDICATES[str(value)]
            for value in concepts
            if str(value) in _RELATION_CONCEPT_PREDICATES
        }
    if not expected:
        return False

    canonical_predicates = {
        "HAS_ASSOCIATE", "HAS_SUBSIDIARY", "HAS_BOARD_MEMBER", "HAS_EXECUTIVE",
        "HAS_SHAREHOLDER", "HAS_CHIEF_ACCOUNTANT",
    }
    role_aliases = {
        "ASSOCIATE": "HAS_ASSOCIATE", "ASSOCIATES": "HAS_ASSOCIATE",
        "SUBSIDIARY": "HAS_SUBSIDIARY", "SUBSIDIARIES": "HAS_SUBSIDIARY",
        "BOARD_MEMBER": "HAS_BOARD_MEMBER", "BOARD_OF_DIRECTORS": "HAS_BOARD_MEMBER",
        "EXECUTIVE": "HAS_EXECUTIVE", "EXECUTIVE_MANAGEMENT": "HAS_EXECUTIVE",
        "CHIEF_ACCOUNTANT": "HAS_CHIEF_ACCOUNTANT",
        "SHAREHOLDER": "HAS_SHAREHOLDER", "SHAREHOLDERS": "HAS_SHAREHOLDER",
    }
    expected = {
        role_aliases.get(value, value)
        for value in expected
    }

    def values(source: object) -> set[str]:
        if not isinstance(source, dict):
            return set()
        result: set[str] = set()
        for key in ("predicate", "relation_predicate", "relation_role"):
            value = source.get(key)
            if isinstance(value, (list, tuple, set)):
                result.update(str(item).upper() for item in value if item)
            elif value:
                result.add(str(value).upper())
        raw = source.get("relation_predicates")
        if isinstance(raw, (list, tuple, set)):
            result.update(str(item).upper() for item in raw if item)
        elif raw:
            result.add(str(raw).upper())
        return result

    actual = values(claim)
    for receipt in receipts:
        actual.update(values(receipt.metadata))
    if not actual:
        return False
    # Accept canonical graph predicates and common role labels emitted by
    # adapters. Ignore arbitrary financial field names: a ``predicate`` such
    # as ``carrying_amount`` is a measure, not proof of a relation role.
    normalized = {
        role_aliases.get(value, value)
        for value in actual
        if value in canonical_predicates or value in role_aliases
    }
    return bool(normalized) and not normalized.issubset(expected)


def _claim_numeric_value(claim: dict, metrics: tuple[str, ...]):
    values = [claim.get("value"), claim.get("value_scaled")]
    values.extend(claim.get(field) for metric in metrics for field in _STRUCTURED_CLAIM_FIELDS.get(metric, (metric,)))
    for value in values:
        if value is not None:
            return decimal_value(value)
    return None


def _needs_period_kind(requirement: AnswerObligation) -> bool:
    metrics = set(requirement.metric_keys)
    for key in tuple(metrics):
        spec = _METRICS_BY_KEY.get(key)
        if spec is not None:
            metrics.update(spec.operand_keys)
    return any(_METRICS_BY_KEY.get(key) is not None and _METRICS_BY_KEY[key].statement_type in {"income_statement", "cash_flow"}
               for key in metrics) or any(facet.facet_id in {"gross_revenue", "revenue_deductions"} for facet in requirement.facets)


def _source_consistency_rejections(claim: dict, receipts: tuple[EvidenceReceipt, ...], req: AnswerObligation,
                                  metrics: dict, facets: dict) -> tuple[str, ...]:
    """Check explicit cell attributes, without confusing document and cell time."""
    from ai_knowledge.application.source_temporal import column_period_conflicts

    failures: list[str] = []
    claimed_period = _parse_claim_period(claim)
    claimed_metric = str(claim.get("metric") or "")
    expected_units = {
        _METRICS_BY_KEY[metric].unit for metric in metrics if metric in _METRICS_BY_KEY
    } | {facet.expected_unit for facet in req.facets if facet.facet_id in facets and facet.expected_unit}
    for receipt in receipts:
        metadata = receipt.metadata
        # period_end on document evidence can be 2025 while its comparative
        # cell is 2024. Only an explicit cell period / period+year is binding.
        source_period = (
            _numeric_receipt_period(metadata)
            if metrics or facets
            else _parse_date(metadata.get("cell_period")) or _parse_claim_period(metadata)
        )
        column_path = metadata.get("column_path") or metadata.get("column_label") or ()
        if column_period_conflicts(column_path, source_period or claimed_period):
            failures.append("source_column_period_mismatch")
        if claimed_period and source_period and claimed_period != source_period:
            failures.append("source_period_mismatch")
        source_unit = metadata.get("unit")
        if source_unit and expected_units and not any(_unit_compatible(str(source_unit), expected) for expected in expected_units):
            failures.append("source_unit_mismatch")
        source_metric = str(metadata.get("metric") or metadata.get("metric_key") or "")
        if claimed_metric and source_metric in _METRICS_BY_KEY and source_metric != claimed_metric:
            failures.append("source_metric_mismatch")
        field_code = metadata.get("field_code")
        if claimed_metric in _METRICS_BY_KEY and field_code:
            expected_code = _METRICS_BY_KEY[claimed_metric].field_code
            if expected_code and str(field_code) != expected_code:
                failures.append("source_metric_mismatch")
        row_path = metadata.get("row_path")
        if metrics and isinstance(row_path, (list, tuple)) and row_path:
            leaf = str(row_path[-1] or "").strip(" ▪•-\t")
            source_matches = {
                key for key in _METRICS_BY_KEY
                if _claim_matches_metric({"subject": leaf}, (_fold(leaf),), key)
            }
            if source_matches and not source_matches.intersection(metrics):
                failures.append("source_metric_mismatch")
    return tuple(dict.fromkeys(failures))


def _derived_claim_rejections(claim: dict, receipts: tuple[EvidenceReceipt, ...], obligation: Obligation,
                              obligations: tuple[Obligation, ...]) -> tuple[str, ...]:
    req = obligation.requirements
    operation = str(claim.get("operation") or "")
    if req.metric_keys and claim.get("metric") not in req.metric_keys:
        return ("metric_mismatch",)
    equivalent = {"sum": "aggregation", "comparison": "period_comparison"}
    if equivalent.get(operation, operation) != equivalent.get(req.operation, req.operation):
        return ("operation_mismatch",)
    operands = claim.get("operands")
    if not isinstance(operands, (list, tuple)) or len(operands) < 2 or not all(isinstance(value, dict) for value in operands):
        return ("operands_unverified",)
    matched_current = False
    for operand in operands:
        if _is_derived(operand):
            return ("nested_operands_unverified",)
        ids = set(operand.get("evidence_ids") or ())
        sources = tuple(receipt for receipt in receipts if receipt.evidence_id in ids)
        if not sources:
            return ("operands_unverified",)
        matches = []
        for candidate in obligations:
            if candidate.requirements is None or not candidate.requirements.applicable:
                continue
            source_requirement = replace(candidate.requirements, requested_unit=None)
            if not _claim_rejections(operand, sources, replace(candidate, requirements=source_requirement)):
                matches.append(candidate.obligation_id)
        if not matches:
            return ("operand_requirement_mismatch",)
        matched_current = matched_current or obligation.obligation_id in matches
    if not matched_current:
        return ("metric_mismatch",)
    operand_dates = tuple(_parse_claim_period(operand) for operand in operands)
    if operation in {"difference", "percentage_change", "ratio"} and len({
        (operand.get("ticker"), _scope_from_claim(operand), when)
        for operand, when in zip(operands, operand_dates)
    }) != len(operands):
        return ("duplicate_operand_coordinates",)
    if all(operand_dates) and len(set(operand_dates)) == 2:
        if req.operand_order == "latest_first":
            expected_dates = tuple(sorted(operand_dates, reverse=True))
        else:
            expected_dates = req.requested_periods
            if len(expected_dates) != 2:
                expected_dates = tuple(dict.fromkeys(
                    required.requested_period for candidate in obligations
                    if (required := candidate.requirements) is not None
                    and required.requested_period is not None
                    and set(required.metric_keys).intersection(req.metric_keys)
                ))
        if len(expected_dates) == 2 and operand_dates != expected_dates:
            return ("operand_order_mismatch",)
    operand_scopes = tuple(_scope_from_claim(operand) for operand in operands)
    expected_scopes = tuple(dict.fromkeys(candidate.requirements.requested_scope for candidate in obligations
        if candidate.requirements and candidate.requirements.requested_scope
        and set(candidate.requirements.metric_keys).intersection(req.metric_keys)))
    if len(expected_scopes) == 2 and all(operand_scopes) and len(set(operand_scopes)) == 2 and operand_scopes != expected_scopes:
        return ("operand_order_mismatch",)
    if operation in {"percentage_change", "ratio"}:
        if str(claim.get("unit") or "").strip() not in {"%", "ratio", "x", "times"}:
            return ("unit_mismatch",)
    elif req.requested_unit and not _requested_unit_matches(str(claim.get("unit") or ""), req.requested_unit):
        return ("requested_unit_mismatch",)
    if operation in {"difference", "percentage_change", "ratio"}:
        try:
            calculated = evaluate_binary(operation, operands, target_unit=str(claim.get("unit") or ""))
        except FinancialArithmeticError as exc:
            return (f"arithmetic_{exc.reason}",)
        if decimal_value(claim.get("value")) != calculated.value:
            return ("calculated_value_mismatch",)
    if claim.get("unit_conversion") is not None:
        return _conversion_rejections(claim, receipts, obligation, obligations)
    return ()


def _scope_from_claim(claim: dict) -> str | None:
    value = _fold(claim.get("scope"))
    return "consolidated" if value in {"consolidated", "hop nhat"} else "separate" if value in {"separate", "standalone", "rieng le"} else None


def _conversion_rejections(claim: dict, receipts: tuple[EvidenceReceipt, ...], obligation: Obligation,
                           obligations: tuple[Obligation, ...]) -> tuple[str, ...]:
    conversion = claim.get("unit_conversion")
    if not isinstance(conversion, dict):
        return ("unit_conversion_unverified",)
    source = conversion.get("source_claim")
    if not isinstance(source, dict) or source.get("unit_conversion") is not None:
        return ("unit_conversion_unverified",)
    source_value = source.get("value") if source.get("value") is not None else source.get("value_scaled")
    if decimal_value(conversion.get("source_value")) != decimal_value(source_value) or conversion.get("source_unit") != source.get("unit"):
        return ("unit_conversion_source_mismatch",)
    if not _requested_unit_matches(str(conversion.get("target_unit") or ""), str(claim.get("unit") or "")):
        return ("unit_conversion_target_mismatch",)
    try:
        result = convert_value(source_value, str(source.get("unit") or ""), str(claim.get("unit") or ""))
    except FinancialArithmeticError as exc:
        return (f"conversion_{exc.reason}",)
    if decimal_value(claim.get("value")) != result.value or decimal_value(conversion.get("factor")) != result.factor:
        return ("unit_conversion_value_mismatch",)
    source_obligation = replace(obligation, requirements=replace(obligation.requirements, requested_unit=None))
    return _claim_rejections(source, receipts, source_obligation, obligations)


def _canonical_claim(claim: dict, receipts: tuple[EvidenceReceipt, ...] = ()) -> dict:
    # QT01 disclosures are source-table observations.  Their document report
    # period is retained separately as ``source_report_period`` and does not
    # establish an effective or membership date for a person.  In particular,
    # do not let the generic receipt-period fallback below repopulate a null
    # claim period from a report-period citation.
    predicate = str(claim.get("predicate") or claim.get("relation_predicate") or "").strip().upper()
    has_numeric_payload = any(
        claim.get(key) is not None for key in ("metric", "value", "value_scaled")
    )
    if (
        claim.get("g2_ui_source_table_disclosure") is True
        and predicate == "HAS_BOARD_MEMBER"
        and _is_governed_graph_claim(claim)
        and not has_numeric_payload
    ):
        return claim
    if _is_derived(claim) and claim.get("operation") in {"difference", "percentage_change", "ratio"}:
        result = evaluate_binary(claim["operation"], claim["operands"], target_unit=claim["unit"])
        return {**claim, "formula": result.formula}
    if _parse_claim_period(claim) is None:
        numeric = bool(
            claim.get("metric")
            or claim.get("value") is not None
            or claim.get("value_scaled") is not None
        )
        periods = {
            value for receipt in receipts
            if (value := (
                _numeric_receipt_period(receipt.metadata)
                if numeric
                else _parse_date(receipt.metadata.get("cell_period")) or _parse_claim_period(receipt.metadata)
            )) is not None
        }
        if len(periods) == 1:
            return {**claim, "period": next(iter(periods)).isoformat()}
    return claim


def _has_financial_values(claims: tuple[dict, ...]) -> bool:
    return any(claim.get("output_type") != "education" and (
        claim.get("value") is not None or claim.get("value_scaled") is not None
        or claim.get("metric") in _METRICS_BY_KEY
    ) for claim in claims)


def _requested_unit_matches(actual: str, requested: str) -> bool:
    actual_spec = unit_spec(actual)
    requested_spec = unit_spec(requested)
    if actual_spec is not None or requested_spec is not None:
        # The arithmetic registry owns aliases and semantic dimensions.
        # Comparing dimension plus scale keeps percentage points distinct from
        # percent and keeps a requested billion conversion distinct from
        # million-scale output.
        return actual_spec is not None and actual_spec == requested_spec
    # Preserve the historical behavior for an unregistered custom unit while
    # refusing to equate it with a registered unit above.
    return _fold(actual) == _fold(requested)


def _render_kept_claims(claims: tuple[dict, ...], *, locale: str = "vi") -> str:
    lines: list[str] = []
    for claim in claims:
        if claim.get("output_type") == "education":
            # The education claim identifies immutable reviewed registry
            # content. Re-render that content, never the mixed numeric draft.
            from ai_chat.application.education import default_education_resolver
            resolver = default_education_resolver()
            topic = str(claim.get("topic_id") or "")
            if topic in resolver.registry.topics:
                selected = locale if locale in {"vi", "en", "zh-CN", "zh-TW"} else "vi"
                lines.append(resolver._render((topic,), ("definition", "formula", "interpretation", "caveats"), False, selected))
            continue
        label = str(claim.get("label") or claim.get("subject") or claim.get("metric") or claim.get("concept_id") or "Kết quả")
        value = claim.get("value") if claim.get("value") is not None else claim.get("value_scaled")
        if value is None and claim.get("metric"):
            value = claim.get(claim["metric"])
        if value is None:
            value = claim.get("quote") or claim.get("object") or claim.get("text") or "Đã có bằng chứng phù hợp"
        period = str(claim.get("period") or "")
        if claim.get("year") and period.upper() in {"FY", "Y", "ANNUAL", "Q1", "Q2", "Q3", "Q4"}:
            period = f"{period}/{claim['year']}"
        elif not period:
            period = str(claim.get("period_end") or claim.get("date") or "")
        details = " · ".join(str(value) for value in (claim.get("ticker"), period, claim.get("scope")) if value)
        lines.append(f"- {label}: {value} {claim.get('unit') or ''}".rstrip() + (f" ({details})" if details else ""))
        if claim.get("formula") and _is_derived(claim):
            lines.append(f"  Công thức: {claim['formula']}.")
    if any(claim.get("period_fallback_applied") is True for claim in claims):
        lines.append("Lưu ý: số liệu được lấy từ kỳ gần nhất có dữ liệu.")
    return "\n".join(lines)


def _validate_requirement(
    answer: Answer,
    obligation: AnswerObligation,
    *,
    entities: tuple[str, ...] = (),
) -> Answer:
    """Downgrade a publishable answer that does not satisfy its obligations.

    This function never upgrades an answer.  Source verification remains the
    responsibility of ``bind_verified_claims``; this validator decides only
    whether the verified claims are relevant and complete enough for ``full``.
    """
    if answer.state not in _VALIDATABLE_STATES or not answer.claims:
        return answer
    if any(claim.get("output_type") == "education" for claim in answer.claims):
        non_education = tuple(
            claim for claim in answer.claims if claim.get("output_type") != "education"
        )
        if not non_education:
            return answer

    if obligation.unresolved:
        # A direct validator call may arrive without the normalized
        # obligation tuple.  Preserve the same fail-closed semantic boundary
        # used by ``bind_verified_claims`` rather than allowing a matching
        # surrogate claim to publish.
        failures = tuple(dict.fromkeys((
            "financial_requirement_unresolved",
            *obligation.unresolved,
        )))
        validation = {
            "version": _VALIDATION_VERSION,
            "passed": False,
            "required_metrics": list(obligation.metric_keys),
            "required_periods": [value.isoformat() for value in obligation.requested_periods],
            "unresolved": list(obligation.unresolved),
            "failures": list(failures),
        }
        return replace(
            answer,
            state="insufficient",
            text=_requirement_gap_text(obligation.unresolved),
            claims=(),
            evidence=(),
            degradation="requirements_unresolved",
            routing_metadata={
                **answer.routing_metadata,
                "requirement_gaps": list(obligation.unresolved),
                "semantic_validation": validation,
            },
        )

    if not obligation.applicable:
        return answer

    claim_texts = tuple(_claim_subjects(claim) for claim in answer.claims)
    metric_matches: dict[str, tuple[int, ...]] = {}
    for metric in obligation.metric_keys:
        metric_matches[metric] = tuple(
            index
            for index, (claim, subjects) in enumerate(zip(answer.claims, claim_texts))
            if _claim_matches_metric(claim, subjects, metric)
        )
    facet_matches: dict[str, tuple[int, ...]] = {}
    for facet in obligation.facets:
        facet_matches[facet.facet_id] = tuple(
            index
            for index, subjects in enumerate(claim_texts)
            if any(_contains_phrase(subject, alias) for subject in subjects for alias in facet.aliases)
        )
    concept_matches: dict[str, tuple[int, ...]] = {}
    for concept in obligation.required_concepts:
        concept_matches[concept] = tuple(
            index
            for index, claim in enumerate(answer.claims)
            if str(claim.get("concept_id") or "") == concept
        )

    missing_metrics = tuple(metric for metric, matches in metric_matches.items() if not matches)
    missing_facets = tuple(facet for facet, matches in facet_matches.items() if not matches)
    missing_concepts = tuple(
        concept for concept, matches in concept_matches.items() if not matches
    )
    matched_indexes = {
        index
        for matches in (
            *metric_matches.values(),
            *facet_matches.values(),
            *concept_matches.values(),
        )
        for index in matches
    }
    if obligation.qualitative_concept:
        qualitative_matches = {
            index
            for index, claim in enumerate(answer.claims)
            if str(claim.get("concept_id") or "") == obligation.qualitative_concept
        }
        matched_indexes.update(qualitative_matches)

    failures: list[str] = []
    fatal: list[str] = []
    if _is_explanation_requirement(obligation):
        explanation_candidates = tuple(
            (index, claim)
            for index, claim in enumerate(answer.claims)
            if str(claim.get("claim_type") or "").lower() == EXPLANATION_CLAIM_TYPE
            or str(claim.get("concept_id") or "") == EXPLANATION_CONCEPT_ID
        )
        if not explanation_candidates:
            fatal.append("explanation_claim_missing")
        for index, claim in explanation_candidates:
            fatal.extend(_explanation_claim_rejections(
                claim,
                _receipts_for_claim(answer, claim, index),
                Obligation(
                    obligation_id="validation",
                    kind="document_fact",
                    entities=entities,
                    requirements=obligation,
                ),
            ))
    if obligation.metric_keys and not any(metric_matches.values()):
        fatal.append("metric_mismatch")
    elif missing_metrics:
        failures.append("missing_metrics")
    if obligation.facets and not any(facet_matches.values()):
        # A matched canonical metric may still be useful when an auxiliary
        # operand/facet is absent, so only reject if nothing relevant matched.
        if not matched_indexes:
            fatal.append("facet_mismatch")
        else:
            failures.append("missing_facets")
    elif missing_facets:
        failures.append("missing_facets")
    if obligation.required_concepts and not any(concept_matches.values()):
        fatal.append("concept_mismatch")
    elif missing_concepts:
        failures.append("missing_concepts")

    hierarchy_failures = _hierarchy_failures(answer, obligation, metric_matches)
    if hierarchy_failures:
        fatal.append("metric_hierarchy_mismatch")

    unit_failures = _unit_failures(
        answer,
        obligation,
        metric_matches,
        facet_matches,
    )
    if unit_failures:
        fatal.append("unit_mismatch")

    if obligation.requested_periods:
        observed = set(_claim_periods(answer))
        period_result = "exact" if set(obligation.requested_periods).issubset(observed) else "unknown"
    else:
        period_result = _period_result(
            answer,
            obligation.requested_period,
            obligation.requested_period_from,
            obligation.requested_period_to,
        )
    if period_result == "future":
        fatal.append("period_mismatch")
    elif period_result in {"prior", "unknown"}:
        failures.append("period_not_exact")

    scope_result = _scope_result(answer, obligation.requested_scope)
    if scope_result == "mismatch":
        fatal.append("scope_mismatch")
    elif scope_result == "unknown":
        failures.append("scope_unverified")

    if not _operation_satisfied(obligation, answer, metric_matches, matched_indexes):
        failures.append("operation_incomplete")
        if obligation.operation == "period_comparison":
            observed_periods = set(_claim_periods(answer))
            if len(observed_periods) < 2 and not any(
                _is_derived(claim) for claim in answer.claims
            ):
                failures.append("comparison_period_unresolved")

    # A topic extractor may expose useful row facts while marking the
    # requested field set as unsupported (for example an industry amount with
    # no percentage column). Keep those facts as partial evidence, but never
    # let a ``complete`` marker on the quote promote the unsupported
    # observation to a full topic answer.
    topic_ids = _FINANCIAL_DOCUMENT_TOPIC_IDS.intersection(
        {str(value) for value in obligation.required_concepts if value}
        | {str(obligation.qualitative_concept or "")}
        | {str(getattr(obligation, "concept_id", "") or "")}
    )
    if topic_ids and any(
        str(claim.get("concept_id") or "") in topic_ids
        and claim.get("direct") is not True
        for claim in answer.claims
    ):
        failures.append("topic_observation_support_only")

    if obligation.completeness_required and not _completeness_satisfied(answer):
        failures.append("completeness_unverified")

    source_comparison: dict[str, Any] | None = None
    if obligation.operation == "source_arbitration":
        source_comparison = _source_comparison_detail(answer)
        source_failure = _source_comparison_failure(answer)
        if source_failure:
            failures.append(source_failure)
        if (
            source_comparison.get("preference_requested")
            and not source_comparison.get("preference_satisfied")
        ):
            failures.append("source_preference_unresolved")

    failures = list(dict.fromkeys(failures))
    fatal = list(dict.fromkeys(fatal))
    validation = {
        "version": _VALIDATION_VERSION,
        "passed": not failures and not fatal,
        "operation": obligation.operation,
        "required_metrics": list(obligation.metric_keys),
        "matched_metrics": [key for key, matches in metric_matches.items() if matches],
        "missing_metrics": list(missing_metrics),
        "required_facets": [facet.facet_id for facet in obligation.facets],
        "missing_facets": list(missing_facets),
        "required_concepts": list(obligation.required_concepts),
        "missing_concepts": list(missing_concepts),
        "completeness_required": obligation.completeness_required,
        "required_periods": [value.isoformat() for value in obligation.requested_periods],
        "requested_scope": obligation.requested_scope,
        "failures": [*fatal, *failures],
    }
    if source_comparison is not None:
        validation["source_comparison"] = source_comparison
    metadata = {**answer.routing_metadata, "semantic_validation": validation}
    if fatal:
        return Answer(
            state="insufficient",
            capability_id=answer.capability_id,
            text=(
                "Kết quả truy xuất đã bị bộ kiểm tra nghiệp vụ P0 loại bỏ vì "
                f"{_reason_text([*fatal, *failures])}. "
                "Chưa có bằng chứng đúng và đủ để trả lời yêu cầu này."
            ),
            degradation="semantic_validation_failed",
            routing_metadata=metadata,
        )
    if failures:
        safe_text = re.sub(
            r"(?m)^-\s*Đã xác minh\s*[—-]\s*",
            "- Bằng chứng mới đáp ứng một phần — ",
            answer.text,
        )
        return replace(
            answer,
            state="partial",
            text=(
                "Chưa thể xác nhận đây là câu trả lời đầy đủ vì "
                f"{_reason_text(failures)}.\n{safe_text}"
            ),
            degradation="semantic_validation_partial",
            routing_metadata=metadata,
        )
    return replace(answer, routing_metadata=metadata)


def _claim_subjects(claim: dict) -> tuple[str, ...]:
    values: list[str] = []
    for key in ("metric", "label", "subject", "predicate", "quote"):
        value = claim.get(key)
        if value:
            values.append(_fold(value))
    return tuple(dict.fromkeys(value for value in values if value))


def _contains_phrase(subject: str, alias: str) -> bool:
    folded_alias = _fold(alias)
    return bool(
        folded_alias
        and re.search(
            rf"(?<![a-z0-9]){re.escape(folded_alias)}(?![a-z0-9])",
            subject,
        )
    )


_STRICT_SUBJECT_METRICS: dict[str, tuple[str, ...]] = {
    "total_assets": ("tong tai san", "total assets"),
    "total_liabilities": ("tong no phai tra", "tong no", "total liabilities"),
    "financial_expenses": ("chi phi tai chinh", "financial expenses", "finance costs"),
    "selling_expenses": ("chi phi ban hang", "selling expenses"),
    "corporate_operating_profit": (
        "loi nhuan tu hoat dong kinh doanh",
        "loi nhuan thuan tu hoat dong kinh doanh",
        "corporate operating profit",
    ),
    "fixed_assets": ("tai san co dinh", "fixed assets"),
    "operating_revenue": ("doanh thu hoat dong", "operating revenue", "doanh thu"),
}

_STRUCTURED_CLAIM_FIELDS: dict[str, tuple[str, ...]] = {
    "pe": ("pe", "pe_ttm", "pe_ratio"),
    "pb": ("pb", "pb_ratio"),
}

_FORBIDDEN_QUALIFIERS: dict[str, tuple[str, ...]] = {
    "financial_expenses": ("chi phi tai chinh khac",),
    "operating_revenue": (
        "doanh thu khac",
        "doanh thu tai chinh",
        "doanh thu chua thuc hien",
        "doanh thu noi bo",
    ),
    "fixed_assets": (
        "hao mon",
        "khau hao",
        "nguyen gia",
        "thanh ly",
        "nhuong ban",
    ),
}

_HIERARCHY_LEAF_FORBIDDEN: dict[str, tuple[str, ...]] = {
    "cost_of_goods_sold": (
        "gia von khac",
        "gia von hang hoa da ban",
        "gia von thanh pham da ban",
        "gia von dich vu da cung cap",
    ),
}


def _hierarchy_failures(
    answer: Answer,
    obligation: AnswerObligation,
    metric_matches: dict[str, tuple[int, ...]],
) -> tuple[str, ...]:
    """Reject a child cell that only matched the requested parent label."""
    evidence_by_id = {item.evidence_id: item for item in answer.evidence}
    failures: list[str] = []
    for metric, indexes in metric_matches.items():
        for index in indexes:
            claim = answer.claims[index]
            explicit_ids = tuple(str(value) for value in claim.get("evidence_ids", ()))
            receipts = [
                evidence_by_id[evidence_id]
                for evidence_id in explicit_ids
                if evidence_id in evidence_by_id
            ]
            if not receipts and claim.get("claim_id"):
                claim_id = str(claim["claim_id"])
                receipts = [
                    receipt
                    for receipt in answer.evidence
                    if receipt.claim_scope == claim_id
                ]
            if not receipts and len(answer.evidence) == 1:
                receipts = [answer.evidence[0]]
            if not receipts and len(answer.evidence) == len(answer.claims):
                receipts = [answer.evidence[index]]
            for receipt in receipts:
                row_path = receipt.metadata.get("row_path")
                if not isinstance(row_path, (list, tuple)) or len(row_path) < 2:
                    continue
                leaf = str(row_path[-1] or "").strip(" ▪•-\t")
                leaf_subjects = (_fold(leaf),) if leaf else ()
                governed_descendant = any(
                    _claim_matches_metric(
                        {"subject": leaf},
                        leaf_subjects,
                        descendant_key,
                    )
                    for descendant_key in metric_descendant_keys(metric)
                )
                legacy_unregistered_child = any(
                    phrase in _fold(leaf)
                    for phrase in _HIERARCHY_LEAF_FORBIDDEN.get(metric, ())
                )
                if governed_descendant or legacy_unregistered_child or not leaf_subjects or not _claim_matches_metric(
                    {"subject": leaf}, leaf_subjects, metric
                ):
                    failures.append(metric)
    return tuple(dict.fromkeys(failures))


def _claim_matches_metric(claim: dict, subjects: tuple[str, ...], metric_key: str) -> bool:
    if str(claim.get("metric") or "") == metric_key:
        return True
    claim_fields = _STRUCTURED_CLAIM_FIELDS.get(metric_key, (metric_key,))
    if any(field in claim and claim.get(field) is not None for field in claim_fields):
        return True
    spec = _METRICS_BY_KEY.get(metric_key)
    if spec is None:
        return False
    aliases = _STRICT_SUBJECT_METRICS.get(metric_key) or (spec.label, *spec.aliases)
    for subject in subjects:
        if any(phrase in subject for phrase in _FORBIDDEN_QUALIFIERS.get(metric_key, ())):
            continue
        if any(_contains_phrase(subject, alias) for alias in aliases):
            return True
    return False


def _unit_failures(
    answer: Answer,
    obligation: AnswerObligation,
    metric_matches: dict[str, tuple[int, ...]],
    facet_matches: dict[str, tuple[int, ...]],
) -> tuple[str, ...]:
    failures: list[str] = []
    for metric, indexes in metric_matches.items():
        expected = getattr(_METRICS_BY_KEY.get(metric), "unit", None)
        for index in indexes:
            if _is_display_dimensionless_derived(answer.claims[index]):
                # The result has a dimensionless unit; its financial operand
                # units are checked separately against their source metrics.
                continue
            unit = answer.claims[index].get("unit")
            if expected and unit and not _unit_compatible(str(unit), expected):
                failures.append(metric)
    facets = {facet.facet_id: facet for facet in obligation.facets}
    for facet_id, indexes in facet_matches.items():
        expected = facets[facet_id].expected_unit
        for index in indexes:
            if _is_display_dimensionless_derived(answer.claims[index]):
                continue
            unit = answer.claims[index].get("unit")
            if expected and unit and not _unit_compatible(str(unit), expected):
                failures.append(facet_id)
    return tuple(dict.fromkeys(failures))


def _is_display_dimensionless_derived(claim: dict) -> bool:
    if not _is_derived(claim):
        return False
    operation = str(claim.get("operation") or "")
    if operation in {"percentage_change", "ratio"}:
        return True
    if operation != "difference":
        return False
    unit = _fold(claim.get("unit"))
    return unit in {"percentage points", "percentage point", "percentage_point", "percentage_points", "pp", "diem phan tram", "diem %"}


def _unit_compatible(actual: str, expected: str) -> bool:
    actual_folded, expected_folded = _fold(actual), _fold(expected)
    if expected_folded == "vnd":
        return any(token in actual_folded for token in ("vnd", "dong")) and not any(token in actual_folded for token in ("share", "co phieu"))
    if expected_folded == "vnd share":
        return any(token in actual_folded for token in ("share", "co phieu")) and any(
            token in actual_folded for token in ("vnd", "dong")
        )
    if expected_folded == "shares":
        return any(token in actual_folded for token in ("share", "co phieu")) and not any(token in actual_folded for token in ("vnd", "dong"))
    if expected_folded == "days":
        return any(token in actual_folded for token in ("day", "ngay"))
    return actual_folded == expected_folded


def _numeric_receipt_period(metadata: object) -> date | None:
    """Read a period that belongs to the numeric cell itself.

    ``period_end`` on a document receipt may describe the report as a whole;
    it is not sufficient to date an individual comparative cell.  Structured
    adapters expose the cell coordinate as ``cell_period`` or ``period``.
    Keep this distinction local to numeric validation so qualitative document
    observations can still use their report period.
    """

    if not isinstance(metadata, dict):
        return None
    for key in ("cell_period", "period"):
        parsed = _parse_date(metadata.get(key))
        if parsed is not None:
            return parsed
    return None


def _bound_point_observation_period(
    claim: dict[str, Any], receipts: tuple[EvidenceReceipt, ...],
) -> date | None:
    """Read a graph claim's point date only from evidence bound to that claim.

    A source observation day is not a reporting period or a validity interval.
    It can satisfy a dated relationship lookup only when the canonical graph
    claim explicitly marks a day-level point observation and cites the exact
    date evidence under its own assertion scope.
    """

    if not _is_governed_graph_claim(claim):
        return None
    if (
        claim.get("validity_status") != "point_observation"
        or claim.get("source_observed_as_of_precision") != "day"
    ):
        return None
    raw_day = str(claim.get("source_observed_as_of") or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_day):
        return None
    observed_day = _parse_date(raw_day)
    if observed_day is None:
        return None

    assertion_id = str(
        claim.get("source_observation_assertion_id") or claim.get("claim_scope") or ""
    ).strip()
    raw_observation_ids = claim.get("source_observation_evidence_ids")
    raw_claim_ids = claim.get("evidence_ids")
    if isinstance(raw_observation_ids, str):
        raw_observation_ids = (raw_observation_ids,)
    if isinstance(raw_claim_ids, str):
        raw_claim_ids = (raw_claim_ids,)
    if (
        not assertion_id
        or not isinstance(raw_observation_ids, (list, tuple, set))
        or not raw_observation_ids
        or not isinstance(raw_claim_ids, (list, tuple, set))
    ):
        return None
    observation_ids = {str(value) for value in raw_observation_ids if value}
    claim_ids = {str(value) for value in raw_claim_ids if value}
    if not observation_ids or not observation_ids.issubset(claim_ids):
        return None

    receipts_by_id: dict[str, list[EvidenceReceipt]] = {}
    for receipt in receipts:
        if receipt.evidence_id in observation_ids:
            receipts_by_id.setdefault(receipt.evidence_id, []).append(receipt)
    for evidence_id in observation_ids:
        matching = receipts_by_id.get(evidence_id, ())
        if len(matching) != 1:
            return None
        receipt = matching[0]
        metadata = receipt.metadata if isinstance(receipt.metadata, dict) else {}
        if (
            receipt.claim_scope != assertion_id
            or str(metadata.get("source_observation_assertion_id") or "") != assertion_id
            or not metadata.get("source_evidence_id")
            or not metadata.get("document_version_id")
        ):
            return None
    return observed_day


def _claim_periods(answer: Answer) -> tuple[date, ...]:
    values: list[date] = []
    for claim in answer.claims:
        parsed = _parse_claim_period(claim)
        if parsed:
            values.append(parsed)
        point_observation = _bound_point_observation_period(claim, answer.evidence)
        if point_observation is not None:
            values.append(point_observation)
        if _is_derived(claim):
            for operand in claim.get("operands") or ():
                if isinstance(operand, dict):
                    operand_period = _parse_claim_period(operand)
                    if operand_period:
                        values.append(operand_period)
    if not values:
        # Governed relationship counts are qualitative graph observations,
        # even though the adapter represents the count with ``value``.  Their
        # receipt's report period is authoritative; applying the numeric-cell
        # rule here would require a nonexistent cell_period and reject a
        # correctly dated graph edge.  Financial metric cells still require
        # their own cell/period coordinate below.
        numeric_claim = any(
            not _is_governed_graph_claim(claim)
            and (
                claim.get("metric")
            or claim.get("value") is not None
            or claim.get("value_scaled") is not None
            )
            for claim in answer.claims
        )
        for evidence in answer.evidence:
            parsed = (
                _numeric_receipt_period(evidence.metadata)
                if numeric_claim
                else _parse_date(evidence.metadata.get("period") or evidence.metadata.get("period_end"))
            )
            if parsed:
                values.append(parsed)
    return tuple(values)


def _is_governed_graph_claim(claim: dict[str, Any]) -> bool:
    """Identify a graph relation claim whose period is document-scoped.

    Graph counts use a scalar ``value`` for the number of governed edges, but
    that scalar is not a financial table cell.  Keep this predicate narrow to
    the canonical graph relation predicates so a numeric metric with an
    incidental predicate field cannot bypass the cell-period requirement.
    """

    predicate = str(
        claim.get("predicate")
        or claim.get("relation_predicate")
        or ""
    ).strip().upper()
    return predicate in {
        "HAS_ASSOCIATE",
        "HAS_SUBSIDIARY",
        "HAS_BOARD_MEMBER",
        "HAS_EXECUTIVE",
        "HAS_CHIEF_ACCOUNTANT",
        "HAS_SHAREHOLDER",
    }


def _claim_period_coordinate_conflict(claim: dict) -> bool:
    """Detect contradictory period labels before choosing a fallback date."""

    raw_period = str(claim.get("period") or "").strip()
    period_end = _parse_date(claim.get("period_end"))
    if period_end is None:
        return False
    explicit_period = _parse_date(raw_period)
    if explicit_period is not None and explicit_period != period_end:
        return True
    raw_year = claim.get("year")
    try:
        year = int(raw_year) if raw_year is not None else None
    except (TypeError, ValueError):
        year = None
    if year is None:
        return False
    if explicit_period is not None and explicit_period.year != year:
        return True
    label = raw_period.upper()
    if label in {"FY", "Y", "ANNUAL"}:
        return period_end != date(year, 12, 31)
    match = re.fullmatch(r"Q([1-4])", label)
    if match:
        month = int(match.group(1)) * 3
        quarter_end = date(year, month, {3: 31, 6: 30, 9: 30, 12: 31}[month])
        return period_end != quarter_end
    return False


def _parse_claim_period(claim: dict) -> date | None:
    period = str(claim.get("period") or "")
    year = claim.get("year")
    direct = _parse_date(period)
    if direct:
        return direct
    # Adapters commonly preserve a human period label (for example ``FY``)
    # alongside the typed period-end date.  The label alone cannot establish
    # a year, but the explicit period_end can; retain that source date for
    # period matching instead of discarding an otherwise bound observation.
    period_end = _parse_date(
        claim.get("period_end")
        or claim.get("cell_period")
        or claim.get("date")
    )
    if period_end:
        return period_end
    if year is None:
        return None
    match = re.fullmatch(r"Q([1-4])", period, re.IGNORECASE)
    if match:
        month = int(match.group(1)) * 3
        day = {3: 31, 6: 30, 9: 30, 12: 31}[month]
        return date(int(year), month, day)
    if period.upper() in {"FY", "Y", "ANNUAL"}:
        return date(int(year), 12, 31)
    return None


def _parse_date(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _period_result(
    answer: Answer,
    requested: date | None,
    requested_from: date | None = None,
    requested_to: date | None = None,
    *,
    observed_periods: tuple[date, ...] | None = None,
) -> str:
    if requested is None and (requested_from is None or requested_to is None):
        return "not_requested"
    periods = _claim_periods(answer) if observed_periods is None else observed_periods
    if not periods:
        return "unknown"
    if requested_from is not None and requested_to is not None:
        if all(requested_from <= period <= requested_to for period in periods):
            return "exact"
        if any(period > requested_to for period in periods):
            return "future"
        return "prior"
    if all(period == requested for period in periods):
        return "exact"
    if any(period > requested for period in periods):
        return "future"
    return "prior"


def _scope_result(answer: Answer, requested: str | None) -> str:
    if requested is None:
        return "not_requested"
    scopes: list[str] = []
    for claim in answer.claims:
        scope = _fold(claim.get("scope"))
        if scope:
            scopes.append("consolidated" if scope in {"consolidated", "hop nhat"} else "separate" if scope in {"separate", "standalone", "rieng le"} else scope)
    for evidence in answer.evidence:
        metadata = evidence.metadata
        raw = metadata.get("scope") or metadata.get("consolidation_scope")
        if raw is None and metadata.get("consolidated") is not None:
            raw = "consolidated" if metadata.get("consolidated") else "separate"
        scope = _fold(raw)
        if scope:
            scopes.append("consolidated" if scope in {"consolidated", "hop nhat"} else "separate" if scope in {"separate", "standalone", "rieng le"} else scope)
    if not scopes:
        return "unknown"
    return "exact" if all(scope == requested for scope in scopes) else "mismatch"


def _operation_satisfied(
    obligation: AnswerObligation,
    answer: Answer,
    metric_matches: dict[str, tuple[int, ...]],
    matched_indexes: set[int],
) -> bool:
    operation = obligation.operation
    if operation in {"lookup", "multi_lookup"}:
        return True
    if operation == "source_arbitration":
        comparison = compare_sources(_source_comparison_observations(answer))
        # A single grounded value, a duplicate publication, and a real
        # conflict are all meaningful execution outcomes.  Source
        # completeness/independence is tracked separately from whether the
        # operation was actually attempted; no priority wording is required
        # unless the user explicitly asked for source preference.
        return bool(comparison.observations)
    if operation == "period_comparison":
        periods = set(_claim_periods(answer))
        return len(periods) >= 2 or any(_is_derived(claim) for claim in answer.claims)
    if operation == "comparison":
        matched_metrics = sum(bool(matches) for matches in metric_matches.values())
        return matched_metrics >= 2 or len(matched_indexes) >= 2
    if operation in {"set_intersection", "set_difference"}:
        required = set(obligation.required_concepts)
        observed = {
            str(claim.get("concept_id") or "")
            for claim in answer.claims
            if claim.get("concept_id")
        }
        return required.issubset(observed) and any(
            _is_derived(claim) or str(claim.get("operation") or "") == operation
            for claim in answer.claims
        )
    if operation in {"difference", "percentage_change", "ratio"}:
        return any(
            str(claim.get("operation") or "") == operation
            and _is_derived(claim)
            and isinstance(claim.get("operands"), (list, tuple, dict))
            and len(claim["operands"]) >= 2
            for claim in answer.claims
        )
    if operation in {"aggregation", "sum"}:
        return any(_is_derived(claim) for claim in answer.claims) or any(
            str(evidence.metadata.get("operation") or "") == "aggregation"
            for evidence in answer.evidence
        )
    if operation == "ranking":
        return len(matched_indexes) >= 2 and any(
            term in _fold(answer.text) for term in ("lon nhat", "cao nhat", "thap nhat", "xep hang")
        )
    if operation in {"breakdown", "list"}:
        # Financial-document discovery returns typed rows in ``facts``.  One
        # validated row proves that the requested operation has an observed
        # result even when the source has not established that the full
        # roster/breakdown was disclosed.  Completeness is checked separately
        # below; conflating the two used to turn a useful dated fact into a
        # reference-only quote (and added ``operation_incomplete`` on every
        # partial observation).
        topic_ids = _FINANCIAL_DOCUMENT_TOPIC_IDS.intersection(
            {
                str(value)
                for value in (
                    *obligation.required_concepts,
                    obligation.qualitative_concept,
                )
                if value
            }
        )
        if topic_ids and any(
            index in matched_indexes
            and str(answer.claims[index].get("concept_id") or "") in topic_ids
            and _claim_has_typed_list_identity(answer.claims[index])
            for index in range(len(answer.claims))
        ):
            return True
        if operation == "breakdown" and not _completeness_satisfied(answer):
            # Two observations (e.g. the same expense in two years) are not
            # proof of a complete decomposition. Require declared components
            # or an upstream completeness receipt.
            represented_facets = {
                facet.facet_id for facet in obligation.facets
                if any(any(_contains_phrase(subject, alias) for subject in _claim_subjects(claim) for alias in facet.aliases)
                       for claim in answer.claims)
            }
            if len(represented_facets) < 2:
                return False
        if operation == "list" and answer.routing_metadata.get("complete") is True and matched_indexes:
            return True
        if len(matched_indexes) >= 2:
            return True
        quote = "\n".join(str(claim.get("quote") or "") for claim in answer.claims)
        structured_rows = sum(
            bool(line.strip()) and "---" not in line
            for line in quote.splitlines()
            if "|" in line or re.match(r"\s*(?:[-*]|\d+[.)])\s+", line)
        )
        return structured_rows >= 2
    return False


def _completeness_satisfied(answer: Answer) -> bool:
    if answer.routing_metadata.get("closed") is True:
        return True
    if answer.routing_metadata.get("complete") is True:
        return True
    return any(
        claim.get("complete") is True or claim.get("completeness_verified") is True
        for claim in answer.claims
    )


def _is_derived(claim: dict) -> bool:
    operands = claim.get("operands")
    return bool(
        claim.get("formula")
        and isinstance(operands, (dict, list, tuple))
        and len(operands) >= 2
    ) or str(claim.get("claim_type") or "") in {"derived", "calculated"}


_REASON_TEXT = {
    "metric_mismatch": "bằng chứng không khớp chỉ tiêu được hỏi",
    "facet_mismatch": "bằng chứng không khớp thành phần nghiệp vụ được hỏi",
    "concept_mismatch": "bằng chứng không khớp loại quan hệ hoặc thực thể nghiệp vụ được hỏi",
    "role_mismatch": "vai trò quan hệ của bằng chứng không khớp vai trò được hỏi",
    "missing_metrics": "còn thiếu một hoặc nhiều chỉ tiêu bắt buộc",
    "missing_facets": "còn thiếu một hoặc nhiều thành phần bắt buộc",
    "missing_concepts": "còn thiếu một hoặc nhiều tập dữ liệu quan hệ bắt buộc",
    "metric_hierarchy_mismatch": "ô được chọn là dòng con, không phải đúng dòng tổng được hỏi",
    "unit_mismatch": "đơn vị không phù hợp với loại chỉ tiêu",
    "period_mismatch": "kỳ của bằng chứng không khớp kỳ người dùng yêu cầu",
    "period_not_exact": "chưa có đúng kỳ người dùng yêu cầu",
    "scope_mismatch": "phạm vi hợp nhất/riêng lẻ không khớp",
    "scope_unverified": "chưa xác minh được phạm vi hợp nhất/riêng lẻ",
    "operation_incomplete": "chưa thực hiện đủ phép tính, so sánh hoặc tổng hợp",
    "comparison_period_unresolved": "chưa có đủ hai kỳ báo cáo để xác định mức thay đổi",
    "completeness_unverified": "chưa chứng minh được danh sách là đầy đủ",
    "source_arbitration_incomplete": "chưa có đủ nguồn độc lập đã kiểm chứng để hoàn tất đối chiếu",
    "source_comparison_missing_second_source": "mới có một nguồn đã kiểm chứng; chưa thể hoàn tất đối chiếu hai nguồn",
    "source_comparison_same_publication_duplicate": "các bằng chứng trỏ cùng một ấn phẩm; chưa có nguồn độc lập thứ hai",
    "source_comparison_same_publication_conflict": "cùng một ấn phẩm đang có các giá trị khác nhau; chưa thể xác nhận số liệu",
    "source_comparison_real_conflict": "hai nguồn độc lập ghi nhận các giá trị khác nhau; cần giữ kết quả để kiểm tra",
    "source_comparison_two_source_agreement": "hai nguồn độc lập đã kiểm chứng ghi nhận cùng giá trị",
    "source_comparison_independence_unknown": "chưa xác minh được các bằng chứng là những nguồn độc lập",
    "source_comparison_observation_incomplete": "chưa đủ trường dữ liệu nguồn để đối chiếu",
    "source_comparison_mismatched_facts": "các bằng chứng không cùng một chỉ tiêu, kỳ, phạm vi và đơn vị để đối chiếu",
    "source_preference_unresolved": "chưa xác định được vì sao nên ưu tiên một nguồn hoặc vì sao hai nguồn đồng thuận không cần ưu tiên",
    "delivery_missing_result": "bản trả lời cuối chưa hiển thị kết quả của mục tiêu này",
    "delivery_missing_formula": "bản trả lời cuối chưa hiển thị công thức của phép tính đã kiểm chứng",
    "delivery_missing_operands": "bản trả lời cuối chưa hiển thị các số đầu vào của phép tính đã kiểm chứng",
    "delivery_missing_sources": "bản trả lời cuối chưa gắn đủ nguồn với mục tiêu tương ứng",
    "delivery_missing_education": "bản trả lời cuối chưa hiển thị phần kiến thức được yêu cầu",
    "component_blocked_by_source": "chưa có bằng chứng đã kiểm chứng để cung cấp thành phần bắt buộc",
    "requirements_unresolved": "chưa xác định được đầy đủ ý nghĩa hoặc ràng buộc của yêu cầu",
    "unsupported_plan": "kế hoạch xử lý chưa hỗ trợ yêu cầu này",
    "discovery_not_run": "chưa thực hiện kiểm tra nguồn cho yêu cầu này",
    "no_evidence_found": "đã kiểm tra nguồn được phép nhưng chưa tìm thấy bằng chứng phù hợp",
    "partial_evidence_found": "mới tìm thấy một phần bằng chứng phù hợp",
    "planning_error": "không thể hoàn tất lập kế hoạch kiểm tra nguồn",
    "coverage_probe_error": "kiểm tra phạm vi nguồn gặp lỗi; chưa thể kết luận dữ liệu không có",
    "coverage_unavailable": "chưa xác nhận được phạm vi nguồn phù hợp",
    "source_probe_negative": "bộ kiểm tra nguồn chưa xác nhận được dữ liệu phù hợp",
    "financial_topic_unrecognized": "chưa xác định được chủ đề tài liệu thuộc phạm vi tìm kiếm",
    "financial_discovery_search_unavailable": "bộ tìm kiếm tài liệu chưa sẵn sàng",
    "financial_document_complete_observation": "đã tìm thấy quan sát tài liệu đầy đủ",
    "financial_document_partial_observation": "mới tìm thấy quan sát tài liệu một phần",
    "searched_but_no_support": "đã tìm kiếm tài liệu nhưng chưa có bằng chứng hỗ trợ",
    "financial_discovery_not_attempted": "chưa thực hiện tìm kiếm tài liệu",
    "missing_input_entity": "chưa xác định được doanh nghiệp cần tìm",
    "topic_concept_mismatch": "bằng chứng tài liệu không thuộc đúng chủ đề được hỏi",
    "topic_observation_support_only": "đoạn trích tài liệu chỉ là tham chiếu, chưa chứng minh trực tiếp yêu cầu",
    "topic_facts_unverified": "đoạn trích tài liệu chưa trích xuất được dữ kiện cần trả lời",
    "topic_industry_unverified": "chưa xác minh được ngành và giá trị cần cho cơ cấu dư nợ",
    "topic_industry_values_unverified": "chưa xác minh được giá trị hoặc tỷ lệ cần cho cơ cấu dư nợ",
    "topic_borrower_unverified": "chưa xác minh được tên công ty vay vốn",
    "topic_direction_unverified": "chưa xác minh được quan hệ ngân hàng cho công ty vay",
    "topic_lender_amount_unverified": "chưa xác minh được bên cho vay và số dư nợ kèm đơn vị",
    "topic_collateral_unverified": "chưa xác minh được tên tài sản hoặc dự án cùng quan hệ thế chấp",
    "named_real_estate_borrowers_unverified": "nguồn có nhắc đến doanh nghiệp bất động sản nhưng chưa xác minh được tên công ty vay vốn",
    "lender_column_unverified": "nguồn có bảng liên quan nhưng chưa xác minh được cột bên cho vay",
    "lender_debt_table_unverified": "nguồn có bảng liên quan nhưng chưa xác minh được bảng dư nợ theo bên cho vay",
    "lender_amount_columns_unverified": "chưa xác minh được cột số dư nợ và đơn vị của bên cho vay",
    "lender_amounts_unverified": "chưa xác minh được số dư nợ theo từng bên cho vay",
    "named_collateral_unverified": "nguồn có nhắc đến tài sản nhưng chưa xác minh được tên tài sản hoặc dự án thế chấp",
    "collateral_relationship_unverified": "nguồn có nhắc đến tài sản nhưng chưa xác minh được quan hệ thế chấp",
    "industry_header_unverified": "nguồn có nhắc đến cơ cấu ngành nhưng chưa xác minh được hàng và cột giá trị phù hợp",
    "industry_loan_source_anchor_unverified": "nguồn có bảng ngành nhưng chưa xác minh được đây là bảng dư nợ cho vay",
    "industry_period_binding_unverified": "chưa xác minh được cột kỳ báo cáo đúng cho cơ cấu dư nợ theo ngành",
    "industry_amount_or_percentage_unverified": "chưa xác minh được giá trị hoặc tỷ lệ cần cho cơ cấu dư nợ",
    "related_party_table_not_borrower_evidence": "bảng bên liên quan không chứng minh quan hệ ngân hàng cho doanh nghiệp vay",
    "lender_to_borrower_direction_unverified": "chưa xác minh được hướng quan hệ ngân hàng cho doanh nghiệp vay",
    "relation_facts_unverified": "chưa xác minh được các dòng dữ kiện quan hệ vay",
    "relation_wrong_direction": "bằng chứng không xác nhận quan hệ từ bên cho vay đến bên vay",
    "relation_borrower_unverified": "chưa xác minh được doanh nghiệp hoặc nhóm doanh nghiệp vay",
    "relation_lender_unverified": "chưa xác minh được bên cho vay trong từng dòng dữ kiện",
    "relation_lender_mismatch": "bên cho vay trong bằng chứng không khớp bên được hỏi",
    "relation_industry_mismatch": "ngành của doanh nghiệp vay không khớp ngành được hỏi",
    "relation_industry_unsupported": "ngành được hỏi chưa nằm trong phạm vi quan sát quan hệ vay đã hỗ trợ",
    "relation_industry_filter_unrequested": "nguồn mới cho phép quan sát một phạm vi ngành; chưa xác nhận toàn bộ doanh nghiệp vay",
    "relation_source_evidence_unverified": "từng dòng quan hệ chưa gắn được với bằng chứng nguồn riêng",
    "relation_fact_locator_unverified": "từng dòng quan hệ chưa giữ đủ mã phiên bản và vị trí nguồn",
    "relation_source_version_mismatch": "dòng quan hệ và phiên bản tài liệu nguồn không khớp",
    "relation_source_chunk_mismatch": "dòng quan hệ và vị trí đoạn nguồn không khớp",
    "relation_fact_role_unverified": "vai trò bên cho vay và bên vay chưa được xác nhận trong đúng dòng nguồn",
    "relation_lender_anchor_unverified": "chưa xác nhận được bên cho vay trong đoạn nguồn gắn với dòng dữ kiện",
    "relation_source_issuer_unverified": "chưa xác minh được doanh nghiệp phát hành nguồn quan hệ",
    "relation_source_issuer_mismatch": "doanh nghiệp phát hành nguồn không khớp dòng quan hệ đã ghi nhận",
    "relation_cross_issuer_unverified": "chưa đủ bằng chứng gắn nguồn phát hành khác với quan hệ bên cho vay và bên vay",
    "relation_period_unverified": "chưa xác minh được kỳ của từng dòng quan hệ",
    "relation_period_mismatch": "kỳ của dòng quan hệ không khớp kỳ được hỏi",
    "relation_scope_unverified": "chưa xác minh được phạm vi pháp nhân hoặc nhóm hợp nhất của quan hệ",
    "relation_group_scope_mismatch": "phạm vi nhóm hợp nhất của nguồn không khớp bằng chứng",
    "relation_industry_evidence_unverified": "chưa có bằng chứng ngành gắn với đúng nguồn của dòng quan hệ",
    "relation_industry_evidence_mismatch": "bằng chứng ngành không xác nhận ngành bất động sản trong nguồn quan hệ",
    "relation_industry_issuer_mismatch": "doanh nghiệp phát hành bằng chứng ngành không khớp nguồn của dòng quan hệ",
    "relation_industry_version_mismatch": "bằng chứng ngành không cùng phiên bản tài liệu với dòng quan hệ",
    "relation_industry_chunk_mismatch": "bằng chứng ngành không cùng vị trí nguồn với dòng quan hệ",
    "relation_industry_period_mismatch": "kỳ của bằng chứng ngành không khớp dòng quan hệ",
    "legal_borrower_unresolved": "nguồn chỉ xác nhận nhóm hợp nhất; chưa xác định được pháp nhân vay cụ thể",
    "financial_discovery_error": "kiểm tra tài liệu gặp lỗi; chưa thể kết luận dữ liệu không có",
    "education_concept_unsupported": "khái niệm kiến thức được hỏi chưa nằm trong nội dung được hỗ trợ",
    "education_concept_unresolved": "chưa xác định được khái niệm kiến thức cần trả lời",
    "education_concept_unavailable": "nội dung kiến thức hiện chưa sẵn sàng để trả lời",
    MARGIN_LENDING_INCOME_MEASURE_REASON: "chưa có chỉ tiêu thu nhập hoặc doanh thu riêng từ cho vay margin được kiểm chứng; không thể dùng dư nợ margin hoặc dòng doanh thu/lãi tổng hợp để thay thế",
    "explanation_claim_missing": "chưa có tuyên bố giải trình do chính công ty công bố phù hợp với chỉ tiêu được hỏi",
    "explanation_claim_type_mismatch": "bằng chứng giải thích không mang đúng loại tuyên bố do công ty công bố",
    "explanation_concept_mismatch": "bằng chứng giải thích không thuộc đúng loại nội dung được hỏi",
    "explanation_metric_mismatch": "bằng chứng giải thích không gắn với đúng chỉ tiêu được hỏi",
    "explanation_cause_unverified": "chưa xác minh được nguyên nhân gắn với đúng chỉ tiêu từ nguồn công ty công bố",
    "explanation_issuer_unverified": "chưa xác minh được doanh nghiệp thực sự công bố nội dung giải thích",
    "explanation_issuer_mismatch": "doanh nghiệp trong nguồn giải thích không khớp doanh nghiệp được hỏi",
    "explanation_period_unverified": "chưa xác minh được kỳ báo cáo của nội dung giải thích",
    "explanation_period_mismatch": "kỳ báo cáo của nội dung giải thích không khớp kỳ được hỏi",
    "explanation_scope_unverified": "chưa xác minh được phạm vi hợp nhất hoặc riêng lẻ của nội dung giải thích",
    "explanation_scope_mismatch": "phạm vi hợp nhất hoặc riêng lẻ của nội dung giải thích không khớp",
    "explanation_basis_unverified": "chưa xác minh được cơ sở so sánh của nội dung giải thích",
    "explanation_basis_mismatch": "cơ sở so sánh của nội dung giải thích không khớp yêu cầu hoặc nguồn",
    "explanation_quote_unverified": "chưa xác minh được đoạn trích giải thích gắn đúng với nguồn",
    "explanation_source_unverified": "chưa xác minh được nguồn công ty công bố cho nội dung giải thích",
}


def _requirement_gap_text(reasons: Iterable[str]) -> str:
    messages = {
        "unsupported_concept": "Hệ thống chưa hỗ trợ đầy đủ loại phân tích được hỏi; chưa thể dùng một chỉ tiêu đơn lẻ để thay cho kết luận đó.",
        "causal_analysis_unsupported": "Chưa có phép phân tích nguyên nhân được kiểm chứng cho yêu cầu này; các số liệu riêng lẻ chưa đủ để xác định yếu tố đóng góp chính.",
        "relationship_path_unsupported": "Hệ thống chưa hỗ trợ kiểm chứng toàn bộ chuỗi quan hệ được hỏi; bảng bên liên quan riêng lẻ chưa đủ để dựng chuỗi này.",
        "latest_period_unverified": "Chưa xác minh được dữ liệu mới nhất tại thời điểm hiện tại. Báo cáo mới nhất trong kho tài liệu chưa chắc là báo cáo mới nhất đã công bố; cần xác định kỳ báo cáo trước khi kết luận.",
        "shareholder_relation_unsupported": "Hệ thống chưa hỗ trợ kiểm chứng danh sách đầy đủ các công ty nắm giữ cổ phiếu của doanh nghiệp được hỏi. Quan hệ công ty liên kết không thể dùng thay cho danh sách cổ đông này.",
        "operation_unrecognized": "Bộ phân tích đã đề xuất một phép xử lý chưa được luồng thực thi hỗ trợ thống nhất; chưa thể tính hoặc xếp hạng theo yêu cầu.",
        "operation_not_supported_for_financial_request": "Phép xử lý được yêu cầu chưa được hỗ trợ cho các chỉ tiêu số này; hệ thống không thay nó bằng một phép tra cứu số đơn lẻ.",
        "comparison_period_unresolved": "Chưa có đủ hai kỳ báo cáo đã kiểm chứng để xác định mức thay đổi; số liệu của một kỳ không thể thay cho phép so sánh.",
        "source_comparison_missing_second_source": "Mới có một nguồn đã kiểm chứng; chưa thể hoàn tất đối chiếu hai nguồn.",
        "source_comparison_same_publication_duplicate": "Các bằng chứng trỏ cùng một ấn phẩm; chưa có nguồn độc lập thứ hai.",
        "source_comparison_same_publication_conflict": "Cùng một ấn phẩm đang có các giá trị khác nhau; chưa thể xác nhận số liệu.",
        "source_comparison_real_conflict": "Hai nguồn độc lập ghi nhận các giá trị khác nhau; cần giữ kết quả để kiểm tra.",
        "source_comparison_independence_unknown": "Chưa xác minh được các bằng chứng là những nguồn độc lập.",
        "source_comparison_observation_incomplete": "Chưa đủ trường dữ liệu nguồn để đối chiếu.",
        "source_comparison_mismatched_facts": "Các bằng chứng không cùng một chỉ tiêu, kỳ, phạm vi và đơn vị để đối chiếu.",
        "source_preference_unresolved": "Chưa xác định được vì sao nên ưu tiên một nguồn hoặc vì sao hai nguồn đồng thuận không cần ưu tiên.",
        "semantic_metric_conflict": "Chỉ tiêu do bộ phân tích chọn chưa khớp với chỉ tiêu trong câu hỏi; hệ thống đã dừng để tránh trả số của khoản khác.",
        "semantic_concept_conflict": "Các bước xử lý đang xác định đối tượng hoặc quan hệ không nhất quán; phần này được giữ lại để kiểm tra, chưa dùng dữ liệu của một quan hệ khác để trả lời.",
        "semantic_concept_unassigned": "Còn đối tượng hoặc quan hệ được hỏi chưa được phân bổ đầy đủ vào kế hoạch; kết quả chưa đáp ứng toàn bộ phạm vi yêu cầu.",
        "metric_requirement_conflict": "Các bước xử lý đang xác định chỉ tiêu không nhất quán; chưa thể sử dụng số liệu để trả lời.",
        "requirement_assignment_uncertain": "Chưa phân bổ được đầy đủ các chỉ tiêu vào từng phần so sánh và giải thích; hệ thống chưa xử lý trọn vẹn câu hỏi nhiều phần này.",
        "margin_fair_value_measure_unsupported": "Chỉ tiêu cho vay ký quỹ hiện được kiểm chứng theo giá trị ghi sổ. Chưa hỗ trợ kiểm chứng riêng giá trị hợp lý cho yêu cầu này, nên chưa thể dùng số ghi sổ để trả lời hoặc tính chênh lệch giữa hai giá trị.",
        "sale_proceeds_advances_operand_unsupported": "Ứng trước tiền bán và cho vay ký quỹ là hai khoản khác nhau. Hệ thống chưa hỗ trợ kiểm chứng riêng chỉ tiêu ứng trước tiền bán trong luồng trả lời này; không thể dùng dư nợ ký quỹ thay thế. Đây là giới hạn xử lý chỉ tiêu, chưa phải kết luận tài liệu không có số liệu.",
        MARGIN_LENDING_INCOME_MEASURE_REASON: "Chưa có chỉ tiêu thu nhập hoặc doanh thu riêng từ cho vay margin được kiểm chứng. Dư nợ margin và dòng doanh thu/lãi tổng hợp không thể dùng thay thế cho chỉ tiêu này.",
        "entity_requirement_unassigned": "Chưa xử lý đủ các doanh nghiệp được yêu cầu; cần giữ nguyên phạm vi trước khi đưa ra kết luận.",
        "period_requirement_unassigned": "Chưa xử lý đủ các kỳ báo cáo được yêu cầu; kết quả của một kỳ không thể thay cho toàn bộ khoảng so sánh.",
        "cross_metric_growth_analysis_unsupported": "Chưa thực hiện được việc so sánh tốc độ tăng của từng khoản với doanh thu và kiểm chứng phần giải thích biến động; các số tra cứu riêng lẻ chưa đủ để kết luận.",
        "entity_contribution_analysis_unsupported": "Chưa kiểm chứng đầy đủ mức đóng góp vào kết quả kinh doanh của các công ty con và công ty liên kết; danh sách hoặc giá trị khoản đầu tư chưa đủ để xếp hạng mức đóng góp.",
        "financial_requirement_unresolved": "Chưa xác định được chỉ tiêu hoặc phép xử lý phù hợp với yêu cầu; chưa thể kết luận rằng nguồn không có dữ liệu.",
        "requirements_unresolved": "Chưa xác định được đầy đủ ý nghĩa hoặc ràng buộc của yêu cầu; chưa thể kết luận rằng nguồn không có dữ liệu.",
        "unsupported_plan": "Kế hoạch xử lý hiện chưa hỗ trợ yêu cầu này; chưa thể dùng một bước tra cứu khác để thay thế.",
        "discovery_not_run": "Chưa thực hiện kiểm tra nguồn cho yêu cầu này.",
        "no_evidence_found": "Đã kiểm tra nguồn được phép nhưng chưa tìm thấy bằng chứng phù hợp; điều này không khẳng định mọi nguồn đều không có dữ liệu.",
        "partial_evidence_found": "Mới tìm thấy một phần bằng chứng phù hợp; chưa đủ để kết luận đầy đủ.",
        "planning_error": "Không thể hoàn tất lập kế hoạch kiểm tra nguồn; chưa thể kết luận dữ liệu không có.",
        "coverage_probe_error": "Kiểm tra phạm vi nguồn gặp lỗi; chưa thể kết luận dữ liệu không có.",
        "coverage_unavailable": "Chưa xác nhận được phạm vi nguồn phù hợp.",
        "source_probe_negative": "Bộ kiểm tra nguồn chưa xác nhận được dữ liệu phù hợp.",
        "financial_topic_unrecognized": "Chưa xác định được chủ đề tài liệu thuộc phạm vi tìm kiếm.",
        "financial_discovery_search_unavailable": "Bộ tìm kiếm tài liệu chưa sẵn sàng.",
        "financial_document_complete_observation": "Đã tìm thấy quan sát tài liệu đầy đủ.",
        "financial_document_partial_observation": "Mới tìm thấy quan sát tài liệu một phần; chưa đủ để kết luận đầy đủ.",
        "searched_but_no_support": "Đã tìm kiếm tài liệu nhưng chưa có bằng chứng hỗ trợ.",
        "financial_discovery_not_attempted": "Chưa thực hiện tìm kiếm tài liệu.",
        "missing_input_entity": "Chưa xác định được doanh nghiệp cần tìm.",
        "topic_concept_mismatch": "Bằng chứng tài liệu không thuộc đúng chủ đề được hỏi.",
        "topic_observation_support_only": "Đoạn trích tài liệu chỉ là tham chiếu, chưa chứng minh trực tiếp yêu cầu.",
        "topic_facts_unverified": "Đoạn trích tài liệu chưa trích xuất được dữ kiện cần trả lời.",
        "topic_industry_unverified": "Chưa xác minh được ngành và giá trị cần cho cơ cấu dư nợ.",
        "topic_industry_values_unverified": "Chưa xác minh được giá trị hoặc tỷ lệ cần cho cơ cấu dư nợ.",
        "topic_borrower_unverified": "Chưa xác minh được tên công ty vay vốn.",
        "topic_direction_unverified": "Chưa xác minh được quan hệ ngân hàng cho công ty vay.",
        "topic_lender_amount_unverified": "Chưa xác minh được bên cho vay và số dư nợ kèm đơn vị.",
        "topic_collateral_unverified": "Chưa xác minh được tên tài sản hoặc dự án cùng quan hệ thế chấp.",
        "named_real_estate_borrowers_unverified": "Nguồn có nhắc đến doanh nghiệp bất động sản nhưng chưa xác minh được tên công ty vay vốn.",
        "lender_column_unverified": "Nguồn có bảng liên quan nhưng chưa xác minh được cột bên cho vay.",
        "lender_debt_table_unverified": "Nguồn có bảng liên quan nhưng chưa xác minh được bảng dư nợ theo bên cho vay.",
        "lender_amount_columns_unverified": "Chưa xác minh được cột số dư nợ và đơn vị của bên cho vay.",
        "lender_amounts_unverified": "Chưa xác minh được số dư nợ theo từng bên cho vay.",
        "named_collateral_unverified": "Nguồn có nhắc đến tài sản nhưng chưa xác minh được tên tài sản hoặc dự án thế chấp.",
        "collateral_relationship_unverified": "Nguồn có nhắc đến tài sản nhưng chưa xác minh được quan hệ thế chấp.",
        "industry_header_unverified": "Nguồn có nhắc đến cơ cấu ngành nhưng chưa xác minh được hàng và cột giá trị phù hợp.",
        "industry_loan_source_anchor_unverified": "Nguồn có bảng ngành nhưng chưa xác minh được đây là bảng dư nợ cho vay.",
        "industry_period_binding_unverified": "Chưa xác minh được cột kỳ báo cáo đúng cho cơ cấu dư nợ theo ngành.",
        "industry_amount_or_percentage_unverified": "Chưa xác minh được giá trị hoặc tỷ lệ cần cho cơ cấu dư nợ.",
        "related_party_table_not_borrower_evidence": "Bảng bên liên quan không chứng minh quan hệ ngân hàng cho doanh nghiệp vay.",
        "lender_to_borrower_direction_unverified": "Chưa xác minh được hướng quan hệ ngân hàng cho doanh nghiệp vay.",
        "relation_facts_unverified": "Chưa xác minh được các dòng dữ kiện quan hệ vay.",
        "relation_wrong_direction": "Bằng chứng không xác nhận quan hệ từ bên cho vay đến bên vay.",
        "relation_borrower_unverified": "Chưa xác minh được doanh nghiệp hoặc nhóm doanh nghiệp vay.",
        "relation_lender_unverified": "Chưa xác minh được bên cho vay trong từng dòng dữ kiện.",
        "relation_lender_mismatch": "Bên cho vay trong bằng chứng không khớp bên được hỏi.",
        "relation_industry_mismatch": "Ngành của doanh nghiệp vay không khớp ngành được hỏi.",
        "relation_industry_unsupported": "Ngành được hỏi chưa nằm trong phạm vi quan sát quan hệ vay đã hỗ trợ.",
        "relation_industry_filter_unrequested": "Nguồn mới cho phép quan sát một phạm vi ngành; chưa xác nhận toàn bộ doanh nghiệp vay.",
        "relation_source_evidence_unverified": "Từng dòng quan hệ chưa gắn được với bằng chứng nguồn riêng.",
        "relation_fact_locator_unverified": "Từng dòng quan hệ chưa giữ đủ mã phiên bản và vị trí nguồn.",
        "relation_source_version_mismatch": "Dòng quan hệ và phiên bản tài liệu nguồn không khớp.",
        "relation_source_chunk_mismatch": "Dòng quan hệ và vị trí đoạn nguồn không khớp.",
        "relation_fact_role_unverified": "Vai trò bên cho vay và bên vay chưa được xác nhận trong đúng dòng nguồn.",
        "relation_lender_anchor_unverified": "Chưa xác nhận được bên cho vay trong đoạn nguồn gắn với dòng dữ kiện.",
        "relation_source_issuer_unverified": "Chưa xác minh được doanh nghiệp phát hành nguồn quan hệ.",
        "relation_source_issuer_mismatch": "Doanh nghiệp phát hành nguồn không khớp dòng quan hệ đã ghi nhận.",
        "relation_cross_issuer_unverified": "Chưa đủ bằng chứng gắn nguồn phát hành khác với quan hệ bên cho vay và bên vay.",
        "relation_period_unverified": "Chưa xác minh được kỳ của từng dòng quan hệ.",
        "relation_period_mismatch": "Kỳ của dòng quan hệ không khớp kỳ được hỏi.",
        "relation_scope_unverified": "Chưa xác minh được phạm vi pháp nhân hoặc nhóm hợp nhất của quan hệ.",
        "relation_group_scope_mismatch": "Phạm vi nhóm hợp nhất của nguồn không khớp bằng chứng.",
        "relation_industry_evidence_unverified": "Chưa có bằng chứng ngành gắn với đúng nguồn của dòng quan hệ.",
        "relation_industry_evidence_mismatch": "Bằng chứng ngành không xác nhận ngành bất động sản trong nguồn quan hệ.",
        "relation_industry_issuer_mismatch": "Doanh nghiệp phát hành bằng chứng ngành không khớp nguồn của dòng quan hệ.",
        "relation_industry_version_mismatch": "Bằng chứng ngành không cùng phiên bản tài liệu với dòng quan hệ.",
        "relation_industry_chunk_mismatch": "Bằng chứng ngành không cùng vị trí nguồn với dòng quan hệ.",
        "relation_industry_period_mismatch": "Kỳ của bằng chứng ngành không khớp dòng quan hệ.",
        "legal_borrower_unresolved": "Nguồn chỉ xác nhận nhóm hợp nhất; chưa xác định được pháp nhân vay cụ thể.",
        "financial_discovery_error": "Kiểm tra tài liệu gặp lỗi; chưa thể kết luận dữ liệu không có.",
        "explanation_metric_unresolved": "Chưa xác định được một chỉ tiêu duy nhất cho yêu cầu giải thích; không thể chọn một dòng nguồn thay thế.",
        "explanation_claim_missing": "Chưa có tuyên bố giải trình do chính công ty công bố phù hợp với chỉ tiêu được hỏi.",
        "explanation_claim_type_mismatch": "Bằng chứng giải thích chưa mang đúng loại tuyên bố do công ty công bố.",
        "explanation_concept_mismatch": "Bằng chứng giải thích chưa thuộc đúng loại nội dung được hỏi.",
        "explanation_metric_mismatch": "Bằng chứng giải thích chưa gắn với đúng chỉ tiêu được hỏi.",
        "explanation_cause_unverified": "Chưa xác minh được nguyên nhân gắn với đúng chỉ tiêu từ nguồn công ty công bố.",
        "explanation_issuer_unverified": "Chưa xác minh được doanh nghiệp thực sự công bố nội dung giải thích.",
        "explanation_issuer_mismatch": "Doanh nghiệp trong nguồn giải thích không khớp doanh nghiệp được hỏi.",
        "explanation_period_unverified": "Chưa xác minh được kỳ báo cáo của nội dung giải thích.",
        "explanation_period_mismatch": "Kỳ báo cáo của nội dung giải thích không khớp kỳ được hỏi.",
        "explanation_scope_unverified": "Chưa xác minh được phạm vi hợp nhất hoặc riêng lẻ của nội dung giải thích.",
        "explanation_scope_mismatch": "Phạm vi hợp nhất hoặc riêng lẻ của nội dung giải thích không khớp.",
        "explanation_basis_unverified": "Chưa xác minh được cơ sở so sánh của nội dung giải thích.",
        "explanation_basis_mismatch": "Cơ sở so sánh của nội dung giải thích không khớp yêu cầu hoặc nguồn.",
        "explanation_quote_unverified": "Chưa xác minh được đoạn trích giải thích gắn đúng với nguồn.",
        "explanation_source_unverified": "Chưa xác minh được nguồn công ty công bố cho nội dung giải thích.",
        "delivery_missing_result": "Bản trả lời cuối chưa hiển thị kết quả của mục tiêu được yêu cầu.",
        "delivery_missing_formula": "Bản trả lời cuối chưa hiển thị công thức của phép tính đã kiểm chứng.",
        "delivery_missing_operands": "Bản trả lời cuối chưa hiển thị các số đầu vào của phép tính đã kiểm chứng.",
        "delivery_missing_sources": "Bản trả lời cuối chưa gắn đủ nguồn với mục tiêu tương ứng.",
        "delivery_missing_education": "Bản trả lời cuối chưa hiển thị phần kiến thức được yêu cầu.",
        "component_blocked_by_source": "Chưa có bằng chứng đã kiểm chứng để cung cấp thành phần bắt buộc.",
        "education_concept_unsupported": "Khái niệm kiến thức được hỏi chưa nằm trong nội dung được hỗ trợ; hệ thống không tự suy đoán câu trả lời.",
        "education_concept_unresolved": "Chưa xác định được khái niệm kiến thức cần trả lời; hệ thống không tự suy đoán câu trả lời.",
        "education_concept_unavailable": "Nội dung kiến thức hiện chưa sẵn sàng để trả lời.",
    }
    return "\n".join(dict.fromkeys(messages.get(_probe_reason_key(reason),
        "Chưa thống nhất được các ràng buộc của yêu cầu để thực hiện và kiểm chứng kết quả.") for reason in reasons))


def _reason_text(reasons: Iterable[str]) -> str:
    return ", ".join(_REASON_TEXT.get(_probe_reason_key(reason), reason) for reason in dict.fromkeys(reasons))
