"""Request contract for a source-rule-bound TS05 policy assertion.

This candidate deliberately does not bind canonical IDs or Native output. Those
must come from the approved Source and Native packet before runtime integration.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime


BUSINESS_CODE = "TS05"
PREDICATE = "INVESTS_IN_PROJECT"
POLICY_TEMPORAL_CLOCK_FIELDS = (
    "known_at", "publication_at", "valid_from", "valid_to",
    "observed_as_of", "reporting_period_start", "reporting_period_end",
    "source_time_raw",
)
TS05_FIELD_EVIDENCE_PATHS = (
    "subject_id", "subject_kind", "subject_raw",
    "qualifiers.investment_role_raw",
    "object_id", "object_kind", "object_raw",
    "source_context.document_date_raw",
    "source_context.board_policy_approval_date_raw",
    "source_context.board_policy_approval_raw",
)
TS05_ASSERTION_QUERY_KEYS = frozenset({
    "name", "ticker", "document_id", "business_code", "record_type", "predicate",
    "predicate_or_record_type", "direction", "subject_name", "object_name",
    "text", "query_text", "operation", "fetch_all", "subject_entity_ids",
    "subject_scope", "object_entity_ids", "object_scope", "role_requirements",
    "obligation_id",
})
TS05_SCOPE_LIMITATION = (
    "One source-disclosed Investor role in a board-approved project-policy document; "
    "it does not establish cash contribution, licence, implementation, sole-investor status, "
    "a current status, or continuous legal validity."
)


def fold_text(value: object) -> str:
    translated = str(value or "").translate({0x0110: "D", 0x0111: "d"}).casefold()
    plain = "".join(
        char for char in unicodedata.normalize("NFD", translated)
        if unicodedata.category(char) != "Mn"
    )
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain).split())


def explicit_days(text: str) -> tuple[str, ...]:
    days: list[str] = []
    for pattern, order in (
        (r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)", (1, 2, 3)),
        (r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?!\d)", (3, 2, 1)),
    ):
        for match in re.finditer(pattern, str(text or "")):
            year, month, day = (int(match.group(index)) for index in order)
            try:
                from datetime import date

                days.append(date(year, month, day).isoformat())
            except ValueError:
                return ()
    return tuple(days)


_OUT_OF_SCOPE_MARKERS = (
    # Temporal freshness or legal validity.
    "hien tai", "hien nay", "bay gio", "den nay", "moi nhat", "current",
    "currently", "today", "latest", "now", "known as of", "published as of",
    "tinh den", "duoc biet den", "cong bo den", "thoi han phap ly",
    "valid from", "valid to", "effective from", "70 nam", "70 years",
    "nguon khac", "cong bo khac", "another source", "other source",
    "different source", "another disclosure", "compare with another source",
    # Population and uniqueness.
    "tat ca du an", "toan bo du an", "danh sach du an", "complete list",
    "all projects", "duy nhat", "doc quyen", "sole investor", "exclusive investor",
    "bao nhieu du an", "how many projects", "count projects", "liet ke du an",
    # Realized money or balances.
    "da gop", "gop tien", "gop von", "dong gop", "da dong gop", "da chuyen",
    "chuyen tien", "thanh toan", "cash", "cash contributed", "cash paid",
    "actual contribution", "actual investment", "investment amount", "carrying value",
    "gia tri ghi so", "gia tri dau tu", "so du", "balance", "bao nhieu tien",
    "how much money", "how much was invested", "amount contributed", "vnd",
    "ty dong", "billion", "373 841", "373841", "373 841 ty", "373841 billion",
    # Government approval, construction or operation.
    "giay phep", "cap phep", "phe duyet cua chinh phu", "chinh phu cap phep",
    "government licence", "government license", "permit", "approval from the government",
    "da xay dung", "dang xay dung", "da hoat dong", "dang hoat dong",
    "construction has started", "is operating", "operation has begun",
    # The signature block is not investor-role evidence.
    "nguyen viet quang", "ceo la nha dau tu", "legal representative as investor",
)


def ts05_policy_rule_details(rule: object) -> dict | None:
    """Read the source values needed to classify a TS05 rule.

    The registry entry must already be approved. This helper validates its
    closed source-rule shape; it does not authorize or create registry entries.
    """
    if not isinstance(rule, dict):
        return None
    spec = rule.get("ts05_policy_assertion_rule")
    if not isinstance(spec, dict):
        return None
    business_codes = tuple(str(value) for value in rule.get("business_codes") or ())
    fields = {
        "ticker": str(rule.get("ticker") or "").strip().upper(),
        "business_code": str(spec.get("business_code") or ""),
        "record_type": str(spec.get("record_type") or ""),
        "predicate": str(spec.get("predicate") or ""),
        "document_number": str(spec.get("document_number") or "").strip(),
        "document_day": str(spec.get("document_day") or "").strip(),
        "subject_name": str(spec.get("subject_name") or "").strip(),
        "object_name": str(spec.get("object_name") or "").strip(),
        "object_name_vi": str(spec.get("object_name_vi") or "").strip(),
        "investment_role_raw": str(spec.get("investment_role_raw") or ""),
        "investment_status": str(spec.get("investment_status") or "").strip(),
        "source_decision_sha256": str(
            spec.get("source_decision_sha256") or rule.get("source_decision_sha256") or ""
        ).lower(),
        "document_date_context": str(
            spec.get("document_date_context") or spec.get("document_day") or ""
        ).strip(),
        "board_policy_approval_date_context": str(
            spec.get("board_policy_approval_date_context")
            or spec.get("board_policy_approval_day") or ""
        ).strip(),
        "source_pdf_sha256": str(rule.get("source_sha256") or "").lower(),
        "required_evidence_phrases": tuple(
            str(value).strip() for value in spec.get("required_evidence_phrases") or ()
        ),
    }
    try:
        from datetime import date

        date.fromisoformat(fields["document_day"])
    except (TypeError, ValueError):
        return None
    if (
        fields["business_code"] != BUSINESS_CODE
        or BUSINESS_CODE not in business_codes
        or fields["record_type"] != "assertion"
        or fields["predicate"] != PREDICATE
        or not fields["ticker"]
        or not fields["document_number"]
        or not fields["subject_name"]
        or not fields["object_name"]
        or not fields["object_name_vi"]
        or fields["investment_role_raw"] != "Investor"
        or not re.fullmatch(r"[0-9a-f]{64}", fields["source_pdf_sha256"])
        or len(fields["required_evidence_phrases"]) != 3
        or any(not value for value in fields["required_evidence_phrases"])
    ):
        return None
    return fields


def ts05_runtime_policy_rule_details(rule: object) -> dict | None:
    """Require review-side values needed by the C002 assertion contract.

    Request matching may use a source-rule fixture with only public source
    identity fields. Runtime claim admission additionally requires the
    reviewed decision pin and both date contexts, so a request fixture cannot
    authorize a worker answer.
    """
    fields = ts05_policy_rule_details(rule)
    if fields is None:
        return None
    try:
        from datetime import date

        document_day = date.fromisoformat(fields["document_day"]).isoformat()
        document_context_day = date.fromisoformat(fields["document_date_context"]).isoformat()
        approval_context_day = date.fromisoformat(fields["board_policy_approval_date_context"]).isoformat()
    except (TypeError, ValueError):
        return None
    if (
        fields["investment_status"] != "board_approved_investment_policy"
        or not re.fullmatch(r"[0-9a-f]{64}", fields["source_decision_sha256"])
        or document_context_day != document_day
        or not approval_context_day
    ):
        return None
    return fields


def is_policy_assertion_question(
    text: str,
    rule: object,
    *,
    tickers: tuple[str, ...] = (),
) -> bool:
    """Match a request against exactly one approved manifest source rule."""
    details = ts05_policy_rule_details(rule)
    if details is None:
        return False
    symbols = tuple(dict.fromkeys(str(value or "").strip().upper() for value in tickers if value))
    if symbols and symbols != (details["ticker"],):
        return False
    raw = str(text or "")
    folded = fold_text(raw)
    if not folded:
        return False
    # Multiple disclosure references or a second issuer split one lookup into
    # unrelated source obligations. The bounded policy route declines it.
    document_refs = tuple(re.findall(
        r"(?i)(?<![a-z0-9])\d{3,}/20\d{2}/[a-z0-9-]+(?:/[a-z0-9-]+)*(?![a-z0-9])",
        raw,
    ))
    if document_refs != (details["document_number"],):
        return False
    if re.search(r"(?i)(?<![a-z0-9])(?:MSN|VNM)(?![a-z0-9])", raw):
        return False
    days = explicit_days(raw)
    if days != (details["document_day"],):
        return False
    expected_day = date_text(details["document_day"])
    if expected_day not in folded:
        return False
    subject = fold_text(details["subject_name"])
    project_vi = fold_text(details["object_name_vi"])
    project_en = fold_text(details["object_name"])
    if subject not in folded or "nha dau tu" not in folded or "chinh sach dau tu" not in folded:
        return False
    project_positions = [position for name in (project_vi, project_en) if (position := folded.find(name)) >= 0]
    if not project_positions or folded.find(subject) >= min(project_positions):
        return False
    if "tinh den ngay" in folded or "as of" in folded or "known as of" in folded:
        return False
    return not any(marker in folded for marker in _OUT_OF_SCOPE_MARKERS)


def date_text(iso_day: str) -> str:
    """Return the lock's numeric day form for display-identity matching."""
    try:
        from datetime import date

        value = date.fromisoformat(str(iso_day))
    except ValueError:
        return ""
    return f"{value.day:02d} {value.month:02d} {value.year:04d}"


def is_ts05_assertion_query(
    query: object,
    *,
    policy_rule: object,
    document_ids: set[str] | None = None,
) -> bool:
    """Validate the source-local query envelope after IDs arrive from Native.

    Canonical IDs are intentionally dynamic: the reviewed packet, rather than
    this request-only candidate, must supply each entity and document ID.
    """
    details = ts05_policy_rule_details(policy_rule)
    if not isinstance(query, dict) or details is None:
        return False
    if set(query) - TS05_ASSERTION_QUERY_KEYS:
        return False
    subject_ids = query.get("subject_entity_ids")
    object_ids = query.get("object_entity_ids")
    document_id = str(query.get("document_id") or "")
    subject_scope = query.get("subject_scope")
    object_scope = query.get("object_scope")
    requirements = query.get("role_requirements")
    expected_requirement = {
        "business_code": BUSINESS_CODE,
        "predicate_or_record_type": PREDICATE,
        "direction": "forward",
        "object_kind": "project",
        "required_record_fields": [
            "assertion_basis", "direction_status", "evidence_ids", "object_id", "object_kind",
            "predicate", "qualifiers", "record_type", "subject_id", "subject_kind",
        ],
        "required_field_paths": [
            "field_evidence.subject_id", "field_evidence.object_id",
            "field_evidence.qualifiers.investment_role_raw", "qualifiers.investment_role_raw",
            "field_evidence.source_context.document_date_raw",
            "field_evidence.source_context.board_policy_approval_date_raw",
            "field_evidence.source_context.board_policy_approval_raw",
        ],
        "required_qualifiers": ["investment_role_raw"],
    }
    question = str(query.get("text") or query.get("query_text") or "")
    if (
        query.get("business_code") != BUSINESS_CODE
        or query.get("record_type") != "assertion"
        or query.get("predicate") != PREDICATE
        or query.get("predicate_or_record_type") not in (None, PREDICATE)
        or str(query.get("ticker") or "").upper() != details["ticker"]
        or query.get("direction") != "forward"
        or query.get("operation") != "lookup"
        or query.get("fetch_all") is not False
        or query.get("subject_name") != details["subject_name"]
        or query.get("object_name") != details["object_name"]
        or not question
        or query.get("text") not in (None, question)
        or query.get("query_text") not in (None, question)
        or not isinstance(subject_ids, (list, tuple)) or len(subject_ids) != 1 or not subject_ids[0]
        or not isinstance(object_ids, (list, tuple)) or len(object_ids) != 1 or not object_ids[0]
        or not document_id
        or document_ids is not None and document_id not in document_ids
        or not isinstance(subject_scope, dict)
        or set(subject_scope) != {"kind", "description"}
        or subject_scope.get("kind") != "organization"
        or not str(subject_scope.get("description") or "").strip()
        or not isinstance(object_scope, dict)
        or set(object_scope) != {"kind", "description"}
        or object_scope.get("kind") != "project"
        or not str(object_scope.get("description") or "").strip()
        or not isinstance(requirements, list) or len(requirements) != 1
        or not isinstance(requirements[0], dict)
        or requirements[0] != expected_requirement
    ):
        return False
    # Disclosure date may appear in the display prompt; it must not be copied
    # into any query clock, point date, reporting period, or balance selector.
    forbidden_values = (
        "as_of", "observed_as_of", "period", "period_start", "period_end",
        "balance_type", "amount_value", "currency", "unit", "fetch_all_count",
    )
    if any(query.get(key) not in (None, "", False) for key in forbidden_values):
        return False
    forbidden_qualifiers = query.get("qualifiers")
    if isinstance(forbidden_qualifiers, dict) and "investment_status" in forbidden_qualifiers:
        return False
    return True


def canonical_assertion_matches_query(
    assertion: object,
    query: object,
    *,
    policy_rule: object,
    selected_record_ids: tuple[str, ...] | list[str],
    document_ids: set[str],
) -> bool:
    """Bind the selected canonical assertion to the dynamic source IDs.

    This function checks only the closed assertion contract. It does not
    authorize the Source packet, evidence, review bundle, or Native output.
    """
    details = ts05_runtime_policy_rule_details(policy_rule)
    if (
        not isinstance(assertion, dict) or details is None
        or not is_ts05_assertion_query(query, policy_rule=policy_rule, document_ids=document_ids)
    ):
        return False
    selected = tuple(str(value) for value in selected_record_ids if value)
    subject_ids = tuple(str(value) for value in query.get("subject_entity_ids", ()))
    object_ids = tuple(str(value) for value in query.get("object_entity_ids", ()))
    qualifiers = assertion.get("qualifiers")
    temporal = assertion.get("temporal")
    evidence_ids = assertion.get("evidence_ids")
    return bool(
        len(selected) == 1
        and str(assertion.get("id") or "") == selected[0]
        and assertion.get("record_type") == "assertion"
        and assertion.get("assertion_basis") == "source_disclosed"
        and assertion.get("predicate") == details["predicate"]
        and assertion.get("subject_kind") == "organization"
        and str(assertion.get("subject_id") or "") == subject_ids[0]
        and assertion.get("object_kind") == "project"
        and str(assertion.get("object_id") or "") == object_ids[0]
        and subject_ids[0] != object_ids[0]
        and isinstance(qualifiers, dict)
        and qualifiers == {"investment_role_raw": "Investor"}
        and "investment_status" not in qualifiers
        and explicit_null_temporal_clocks(temporal)
        and isinstance(evidence_ids, (list, tuple))
        and bool(evidence_ids)
        and len(tuple(str(value) for value in evidence_ids if value)) == len(evidence_ids)
        and assertion.get("measures") == {}
    )


def explicit_null_temporal_clocks(temporal: object) -> bool:
    """Require all modeled clocks to exist and be explicitly null."""
    return isinstance(temporal, dict) and all(
        key in temporal and temporal[key] is None
        for key in POLICY_TEMPORAL_CLOCK_FIELDS
    )


def canonical_packet_supports_ts05(
    canonical: object,
    query: object,
    *,
    policy_rule: object,
    selected_record_ids: tuple[str, ...] | list[str],
) -> bool:
    """Require one source-local assertion plus its exact first-page support."""
    details = ts05_policy_rule_details(policy_rule)
    if not isinstance(canonical, dict) or not isinstance(query, dict) or details is None:
        return False
    documents = canonical.get("documents")
    if not isinstance(documents, list) or len(documents) != 1 or not isinstance(documents[0], dict):
        return False
    document_id = str(query.get("document_id") or "")
    document = documents[0]
    document_ids = {str(document.get("id") or "")}
    if (
        not document_id or document_ids != {document_id}
        or str(document.get("source_sha256") or "").lower() != details["source_pdf_sha256"]
        or str(document.get("source_version_id") or "")
        != f"public-pdf-sha256-{details['source_pdf_sha256']}"
        or document.get("publication_status") != "report_only"
        or not str(document.get("source_uri") or "").lower().startswith("https://")
        or not explicit_null_temporal_clocks(document.get("temporal"))
    ):
        return False
    selected = tuple(str(value) for value in selected_record_ids if value)
    assertions = [
        item for item in canonical.get("assertions", ())
        if isinstance(item, dict) and str(item.get("id") or "") in set(selected)
    ]
    if (
        len(assertions) != 1 or len(selected) != 1
        or not canonical_assertion_matches_query(
            assertions[0], query, policy_rule=policy_rule, selected_record_ids=selected,
            document_ids=document_ids,
        )
    ):
        return False
    assertion = assertions[0]
    entities = {
        str(item.get("id") or ""): item
        for item in canonical.get("entities", ())
        if isinstance(item, dict) and item.get("id")
    }
    subject = entities.get(str(assertion.get("subject_id") or ""))
    target = entities.get(str(assertion.get("object_id") or ""))
    if (
        not isinstance(subject, dict) or not isinstance(target, dict)
        or str(subject.get("display_name") or subject.get("name_raw") or "").strip() != details["subject_name"]
        or str(target.get("display_name") or target.get("name_raw") or "").strip() != details["object_name"]
        or subject.get("entity_kind") != "organization"
        or target.get("entity_kind") != "project"
        or subject.get("identity_status") != "source_scoped"
        or target.get("identity_status") != "source_scoped"
        or any(
            document_id not in tuple(str(value) for value in item.get("source_document_ids", ()) if value)
            for item in (subject, target)
        )
    ):
        return False
    evidence_rows = canonical.get("evidences")
    if not isinstance(evidence_rows, list):
        return False
    evidence_by_id = {
        str(item.get("id") or ""): item for item in evidence_rows
        if isinstance(item, dict) and item.get("id")
    }
    assertion_evidence_ids = tuple(str(value) for value in assertion.get("evidence_ids", ()) if value)
    field_evidence = assertion.get("field_evidence")
    if not isinstance(field_evidence, dict):
        return False
    path_ids = {}
    for path in TS05_FIELD_EVIDENCE_PATHS:
        refs = field_evidence.get(path)
        if not isinstance(refs, (list, tuple)) or len(refs) != 1 or not refs[0]:
            return False
        path_ids[path] = str(refs[0])
    investor_id = path_ids["qualifiers.investment_role_raw"]
    project_id = path_ids["object_id"]
    doc_date_id = path_ids["source_context.document_date_raw"]
    approval_date_id = path_ids["source_context.board_policy_approval_date_raw"]
    approval_context_id = path_ids["source_context.board_policy_approval_raw"]
    if (
        any(path_ids[path] != investor_id for path in ("subject_id", "subject_kind", "subject_raw"))
        or any(path_ids[path] != project_id for path in ("object_id", "object_kind", "object_raw"))
        or len({investor_id, project_id, doc_date_id, approval_date_id, approval_context_id}) != 5
        or not {investor_id, project_id, doc_date_id, approval_date_id, approval_context_id}.issubset(assertion_evidence_ids)
    ):
        return False
    assertion_evidence = [evidence_by_id.get(value) for value in assertion_evidence_ids]
    if (
        not assertion_evidence_ids or len(assertion_evidence_ids) != len(set(assertion_evidence_ids))
        or any(
            not isinstance(item, dict)
            or str(item.get("source_document_id") or "") != document_id
            or item.get("record_type") != "evidence"
            or item.get("content_status") != "source_observed"
            or item.get("publication_status") != "report_only"
            or (item.get("physical_page_start", item.get("page_start")) != 1)
            or (item.get("physical_page_end", item.get("page_end")) != 1)
            for item in assertion_evidence
        )
    ):
        return False
    excerpts = tuple(fold_text(item.get("excerpt_raw") or "") for item in assertion_evidence)
    if not all(
        any(fold_text(required_phrase) in excerpt for excerpt in excerpts)
        for required_phrase in details["required_evidence_phrases"]
    ):
        return False
    by_id = {evidence_id: evidence_by_id.get(evidence_id) for evidence_id in set(path_ids.values())}
    excerpt_by_path = {
        path: fold_text((by_id.get(evidence_id) or {}).get("excerpt_raw") or "")
        for path, evidence_id in path_ids.items()
    }
    from datetime import date

    document_day = date.fromisoformat(details["document_day"])
    approval_day = date.fromisoformat(details["board_policy_approval_date_context"])
    expected_document_forms = (
        fold_text(f"{document_day:%B} {document_day.day:02d} {document_day.year}"),
        fold_text(f"{document_day.day:02d}/{document_day.month:02d}/{document_day.year}"),
    )
    expected_approval_forms = (
        fold_text(f"{approval_day.day:02d}/{approval_day.month:02d}/{approval_day.year}"),
        fold_text(f"{approval_day:%B} {approval_day.day:02d} {approval_day.year}"),
    )
    return bool(
        fold_text(details["subject_name"]) in excerpt_by_path["qualifiers.investment_role_raw"]
        and "investor" in excerpt_by_path["qualifiers.investment_role_raw"]
        and fold_text(details["object_name"]) in excerpt_by_path["object_id"]
        and any(form in excerpt_by_path["source_context.document_date_raw"] for form in expected_document_forms)
        and any(form in excerpt_by_path["source_context.board_policy_approval_date_raw"] for form in expected_approval_forms)
        and "board of directors" in excerpt_by_path["source_context.board_policy_approval_date_raw"]
        and "resolution" in excerpt_by_path["source_context.board_policy_approval_date_raw"]
        and "approving the investment policy" in excerpt_by_path["source_context.board_policy_approval_raw"]
        and fold_text(details["object_name"]) in excerpt_by_path["source_context.board_policy_approval_raw"]
    )


def review_metadata_is_policy_only(value: object) -> bool:
    """Accept the approved policy label only in review-side metadata."""
    return isinstance(value, dict) and value.get("investment_status") == "board_approved_investment_policy"


def is_aware_iso_timestamp(value: object) -> bool:
    """Accept a full timezone-aware ISO timestamp without normalizing it."""
    try:
        parsed = datetime.fromisoformat(str(value or ""))
    except (TypeError, ValueError):
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def native_ts05_policy_claim_matches(
    claim: object,
    assertion: object,
    query: object,
    *,
    policy_rule: object,
    document_id: str,
    source_version_id: str,
) -> bool:
    """Validate a Native C002 policy assertion against reviewed Source IDs.

    This checks the code-approved response contract only. A passing result is
    not Native execution or acceptance; the worker must still be exercised
    with the approved Native packet before a real claim can be accepted.
    """
    fields = ts05_runtime_policy_rule_details(policy_rule)
    if not isinstance(claim, dict) or not isinstance(assertion, dict) or fields is None:
        return False
    assertion_id = str(assertion.get("id") or "")
    ids = claim.get("evidence_ids")
    expected_ids = tuple(str(value) for value in assertion.get("evidence_ids", ()) if value)
    review_metadata = claim.get("review_metadata")
    expected_review_metadata = {
        "investment_status": fields["investment_status"],
        "actual_cash_investment_proved": False,
        "source_decision_sha256": fields["source_decision_sha256"],
        "document_date_context": fields["document_date_context"],
        "board_policy_approval_date_context": fields["board_policy_approval_date_context"],
    }
    temporal = claim.get("temporal")
    review_snapshot_as_of = claim.get("review_snapshot_as_of")
    if not is_aware_iso_timestamp(review_snapshot_as_of):
        return False
    return bool(
        is_ts05_assertion_query(query, policy_rule=policy_rule, document_ids={document_id})
        and assertion_id
        and claim.get("canonical_record_id") == assertion_id
        and claim.get("record_type") == "assertion"
        and claim.get("business_code") == BUSINESS_CODE
        and claim.get("predicate") == PREDICATE
        and claim.get("direction") == "forward"
        and claim.get("direction_status") == "explicit"
        and claim.get("subject_id") == assertion.get("subject_id")
        and claim.get("subject_kind") == "organization"
        and claim.get("subject_name") == fields["subject_name"]
        and claim.get("object_id") == assertion.get("object_id")
        and claim.get("object_kind") == "project"
        and claim.get("object_name") == fields["object_name"]
        and claim.get("source_document_id") == document_id
        and claim.get("source_version_id") == source_version_id
        and claim.get("qualifiers") == {"investment_role_raw": "Investor"}
        and claim.get("investment_role_raw") == "Investor"
        and "investment_status" not in (claim.get("qualifiers") or {})
        and isinstance(ids, (list, tuple))
        and len(ids) == len(expected_ids) == 5
        and len(set(str(value) for value in ids)) == 5
        and set(str(value) for value in ids) == set(expected_ids)
        and explicit_null_temporal_clocks(temporal)
        and claim.get("observed_as_of") is None
        and claim.get("as_of") is None
        and claim.get("period") is None
        and claim.get("source_observed_as_of") is None
        and claim.get("source_known_as_of") is None
        and claim.get("source_publication_at") is None
        and claim.get("valid_from") is None
        and claim.get("valid_to") is None
        and claim.get("source_scope_mode") == "board_approved_policy_disclosure"
        and claim.get("source_time_basis") == "policy_document_context_only"
        and claim.get("investment_status") == fields["investment_status"]
        and claim.get("actual_cash_investment_proved") is False
        and claim.get("document_date_context") == fields["document_date_context"]
        and claim.get("board_policy_approval_date_context") == fields["board_policy_approval_date_context"]
        and isinstance(review_metadata, dict)
        and set(review_metadata) == set(expected_review_metadata)
        and review_metadata == expected_review_metadata
        and claim.get("coverage_status") == "partial"
        and claim.get("complete_source_coverage") is False
        and claim.get("factual_authority_verified") is False
        and claim.get("source_authority_status") == "NOT_VERIFIED"
        and claim.get("scope_limitation") == TS05_SCOPE_LIMITATION
        and claim.get("amounts") in ([], None)
        and claim.get("balance_type") in (None, "")
        and claim.get("as_of_precision") in (None, "")
        and not any(claim.get(key) not in (None, "", [], {}) for key in (
            "metric", "value", "value_scaled", "amount", "amount_value", "numeric_value",
            "investment_amount", "currency", "unit",
        ))
    )
