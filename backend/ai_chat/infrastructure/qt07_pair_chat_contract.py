"""Exact data-driven contract for the one reviewed QT07 two-source result."""

from __future__ import annotations

from datetime import date
import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Mapping


def _json_sha(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _fold(value: object) -> str:
    text = str(value or "").translate({0x0110: "D", 0x0111: "d"}).casefold()
    text = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")
    return " ".join(re.findall(r"[a-z0-9]+", text))


def _has_phrase(text: str, phrase: object) -> bool:
    folded_text = _fold(text)
    folded_phrase = _fold(phrase)
    if not folded_text or not folded_phrase:
        return False
    return f" {folded_phrase} " in f" {folded_text} "


def _record_date_tokens(text: str) -> tuple[str, ...]:
    raw = str(text or "")
    tokens: list[str] = []
    patterns = (
        (r"(?<!\d)(20\d{2})-(\d{1,2})-(\d{1,2})(?!\d)", "ymd"),
        (r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?!\d)", "dmy"),
        (r"(?<!\w)(\d{1,2})\s+thang\s+(\d{1,2})\s+nam\s+(20\d{2})(?!\d)", "word"),
    )
    folded = _fold(raw)
    for pattern, order in patterns:
        source = folded if order == "word" else raw
        for match in re.finditer(pattern, source, flags=re.IGNORECASE):
            try:
                if order == "ymd":
                    value = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
                else:
                    value = date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
            except ValueError:
                return ("!invalid!",)
            tokens.append(value.isoformat())
    return tuple(tokens)


def rule_details(manifest: Mapping[str, Any], manifest_rule: Mapping[str, Any]) -> dict[str, Any] | None:
    """Resolve the QT07 rules only when both external contracts match their pins."""
    pair = manifest.get("source_pair_rule")
    question = manifest.get("user_question_contract")
    queries = manifest.get("queries")
    artifacts = manifest.get("artifacts")
    if (
        manifest_rule.get("g2_qt07_pair_chat") is not True
        or tuple(manifest_rule.get("business_codes") or ()) != ("QT07",)
        or manifest.get("business_codes") != ["QT07"]
        or not isinstance(pair, dict)
        or not isinstance(question, dict)
        or not isinstance(queries, list) or len(queries) != 1 or not isinstance(queries[0], dict)
        or not isinstance(artifacts, dict)
        or pair.get("schema") != "g2-qt07-reviewed-two-document-pair-binding/v1"
        or pair.get("mode") != "reviewed_two_document_role_pair"
        or pair.get("business_code") != "QT07"
        or pair.get("record_type") != "derived_result"
        or pair.get("predicate") != "CONCURRENT_ROLES"
        or pair.get("rule_id") != "CONCURRENT_ROLES"
        or pair.get("rule_version") != "1.2.0"
        or _json_sha(pair) != str(manifest_rule.get("source_pair_rule_sha256") or "").lower()
        or _json_sha(question) != str(manifest_rule.get("user_question_contract_sha256") or "").lower()
        or pair.get("canonical_sha256") != (artifacts.get("canonical") or {}).get("sha256")
        or pair.get("query_template_sha256") != (artifacts.get("query_template") or {}).get("sha256")
    ):
        return None
    source_docs = pair.get("source_documents")
    doc_ids = pair.get("source_document_ids")
    role_rows = pair.get("role_assertions")
    leaves = pair.get("evidence_leaf_bindings")
    if (
        not isinstance(source_docs, list) or len(source_docs) != 2
        or not isinstance(doc_ids, list) or len(doc_ids) != 2 or len(set(doc_ids)) != 2
        or [item.get("id") for item in source_docs if isinstance(item, dict)] != doc_ids
        or not isinstance(role_rows, list) or len(role_rows) != 2
        or not isinstance(leaves, list) or len(leaves) != 12
        or len({str(item.get("evidence_id") or "") for item in leaves if isinstance(item, dict)}) != 12
        or pair.get("selected_input_assertion_ids") != [item.get("assertion_id") for item in role_rows]
        or manifest.get("selected_record_ids") != pair.get("selected_input_assertion_ids")
        or manifest.get("selected_query_result_ids") != [pair.get("selected_derived_result_id")]
        or pair.get("selected_derived_result_sha256") is None
    ):
        return None
    query = queries[0]
    if (
        query.get("business_code") != "QT07"
        or query.get("record_type") != "derived_result"
        or query.get("predicate") != "CONCURRENT_ROLES"
        or query.get("source_role_pair_mode") != pair.get("mode")
        or query.get("source_document_ids") != doc_ids
        or query.get("qt07_pair_identity_profile_id") != pair.get("pair_identity_profile_id")
        or query.get("qt07_pair_identity_profile_ref") != pair.get("pair_identity_profile_ref")
        or query.get("as_of") != pair.get("point_day")
        or query.get("ticker") is not None
        or query.get("operation") != "lookup"
        or query.get("fetch_all") is not False
        or manifest.get("native_ticker") is not None
        or manifest.get("source_ticker") is not None
        or len(set(str(x.get("source_document_id") or "") for x in role_rows)) != 2
        or len(set(str(x.get("subject_id") or "") for x in role_rows)) != 2
        or len(set(str(x.get("object_id") or "") for x in role_rows)) != 2
    ):
        return None
    return {
        "manifest_rule": dict(manifest_rule),
        "pair": pair,
        "question": question,
        "query": query,
        "source_docs": source_docs,
        "doc_ids": tuple(str(value) for value in doc_ids),
        "roles": role_rows,
        "leaves": {str(item["evidence_id"]): item for item in leaves},
        "result_id": str(pair["selected_derived_result_id"]),
        "result_sha256": str(pair["selected_derived_result_sha256"]).lower(),
        "point_day": str(pair["point_day"]),
        "input_ids": tuple(str(value) for value in pair["selected_input_assertion_ids"]),
        "evidence_ids": tuple(str(item["evidence_id"]) for item in leaves),
        "manifest_filename": str(manifest_rule.get("filename") or ""),
        "manifest_sha256": str(manifest_rule.get("sha256") or "").lower(),
        "ui_partition_ticker": str(manifest_rule.get("ticker") or "").upper(),
        "canonical_sha256": str(pair["canonical_sha256"]).lower(),
    }


def load_manifest_for_rule(manifest_rule: Mapping[str, Any]) -> dict[str, Any] | None:
    """Load the external manifest only from its exact allowlisted path and digest."""
    path = manifest_rule.get("manifest_path")
    expected_name = str(manifest_rule.get("filename") or "")
    expected_sha = str(manifest_rule.get("sha256") or "").lower()
    if not path or not expected_name or not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
        return None
    try:
        source = Path(str(path))
        if source.name.casefold() != expected_name.casefold():
            return None
        raw = source.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected_sha:
            return None
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _load_pinned_native_pair_claim(manifest_rule: Mapping[str, Any]) -> dict[str, Any] | None:
    """Load the accepted Native claim through the exact manifest artifact pin."""
    manifest = load_manifest_for_rule(manifest_rule)
    details = rule_details(manifest, manifest_rule) if isinstance(manifest, dict) else None
    artifacts = manifest.get("artifacts") if isinstance(manifest, dict) else None
    artifact = artifacts.get("native_actual_answers") if isinstance(artifacts, dict) else None
    expected_sha = str(artifact.get("sha256") or "").lower() if isinstance(artifact, dict) else ""
    if (
        details is None or not isinstance(artifact, dict)
        or not re.fullmatch(r"[0-9a-f]{64}", expected_sha)
        or not artifact.get("path")
    ):
        return None
    path = Path(str(artifact["path"]))
    if not path.is_absolute():
        return None
    try:
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected_sha:
            return None
        export = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if (
        not isinstance(export, dict)
        or export.get("status") != "PASS"
        or export.get("database_used") is not False
        or export.get("factual_authority_verified") is not False
        or export.get("complete_source_coverage") is not False
    ):
        return None
    answers = export.get("answers")
    query_name = str(details["query"].get("name") or "")
    if not query_name or not isinstance(answers, dict) or set(answers) != {query_name}:
        return None
    answer_record = answers.get(query_name)
    answer = answer_record.get("answer") if isinstance(answer_record, dict) else None
    claims = answer.get("claims") if isinstance(answer, dict) else None
    if not isinstance(claims, list) or len(claims) != 1 or not isinstance(claims[0], dict):
        return None
    return claims[0]


def is_source_pair_intent(
    text: object, manifest: Mapping[str, Any], manifest_rule: Mapping[str, Any],
    *, requested_tickers: tuple[str, ...] = (),
) -> bool:
    """Route likely pair questions to QT07 so strict scope checks can refuse them."""
    details = rule_details(manifest, manifest_rule)
    if details is None:
        return False
    question = details["question"]
    symbols = tuple(dict.fromkeys(str(value).strip().upper() for value in requested_tickers if value))
    if symbols and symbols != (str(manifest.get("ticker") or "").upper(),):
        return False
    if not _has_phrase(text, question.get("issuer_name")):
        return False
    folded = _fold(text)
    executive_terms = question.get("executive_role_terms")
    board_terms = question.get("board_role_terms")
    concurrency_terms = question.get("concurrency_terms")
    return bool(
        isinstance(executive_terms, list) and any(_has_phrase(folded, term) for term in executive_terms)
        and isinstance(board_terms, list) and any(_has_phrase(folded, term) for term in board_terms)
        and isinstance(concurrency_terms, list) and any(_has_phrase(folded, term) for term in concurrency_terms)
    )


def is_source_pair_question(
    text: object,
    manifest: Mapping[str, Any],
    manifest_rule: Mapping[str, Any],
    *,
    operation: str = "lookup",
    fetch_all: bool = False,
    requested_tickers: tuple[str, ...] = (),
) -> bool:
    details = rule_details(manifest, manifest_rule)
    if details is None or operation != "lookup" or fetch_all:
        return False
    question = details["question"]
    query = details["query"]
    symbols = tuple(dict.fromkeys(str(value).strip().upper() for value in requested_tickers if value))
    if symbols and (symbols != (str(manifest.get("ticker") or "").upper(),)):
        return False
    if not _has_phrase(text, question.get("issuer_name")) or not _has_phrase(text, question.get("person_name")):
        return False
    required_docs = question.get("required_document_mentions")
    if not question.get("must_name_both_source_documents") or not isinstance(required_docs, list) or len(required_docs) != 2:
        return False
    if [str(item.get("source_document_id") or "") for item in required_docs if isinstance(item, dict)] != list(details["doc_ids"]):
        return False
    for item in required_docs:
        terms = item.get("terms_any_of") if isinstance(item, dict) else None
        if not isinstance(terms, list) or not any(_has_phrase(text, term) for term in terms):
            return False
    role_pair = question.get("role_pair")
    if not question.get("must_contain_both_role_terms") or not isinstance(role_pair, list) or len(role_pair) != 2:
        return False
    contract_roles = {str(item.get("role_key") or ""): item for item in role_pair if isinstance(item, dict)}
    if len(contract_roles) != 2:
        return False
    for role in contract_roles.values():
        terms = role.get("terms_any_of") or role.get("role_terms") or role.get("terms")
        if not isinstance(terms, list) or not any(_has_phrase(text, term) for term in terms):
            # The accepted manifest stores role terms by role key at the top level.
            terms = question.get("executive_role_terms" if role.get("role_key") == "executive" else "board_role_terms")
            if not isinstance(terms, list) or not any(_has_phrase(text, term) for term in terms):
                return False
    concurrency = question.get("concurrency_terms")
    if not isinstance(concurrency, list) or not any(_has_phrase(text, term) for term in concurrency):
        return False
    expected_day = details["point_day"]
    try:
        date.fromisoformat(expected_day)
    except ValueError:
        return False
    required_forms = question.get("required_point_date_forms")
    if not isinstance(required_forms, list) or not any(_has_phrase(text, value) for value in required_forms):
        return False
    found_dates = _record_date_tokens(str(text or ""))
    if not found_dates or "!invalid!" in found_dates or set(found_dates) != {expected_day}:
        return False
    years = set(re.findall(r"(?<!\d)20\d{2}(?!\d)", str(text or "")))
    if years != {expected_day[:4]}:
        return False
    folded = _fold(text)
    generic_refusals = (
        "hien tai", "hien nay", "bay gio", "dang giu", "con giu", "den nay", "moi nhat",
        "current", "currently", "today", "latest", "now", "history", "lich su", "qua trinh",
        "toan bo", "danh sach day du", "danh sach", "full list", "complete roster", "entire roster",
        "bao nhieu", "how many", "count", "knowledge cutoff", "known as of", "published as of",
        "duoc biet den", "cong bo den", "tinh den ngay", "lien tuc", "continuous tenure",
        "continuous service", "thoi diem bat dau", "ngay bat dau", "tu khi nao", "from when",
        "ke tu", "tu ngay", "den ngay", "between", "since", "until",
    )
    forbidden = tuple(str(value).casefold() for value in question.get("forbidden_scope", ()) if value)
    if any(_has_phrase(folded, marker) for marker in generic_refusals) or any(_has_phrase(folded, marker) for marker in forbidden):
        return False
    return query.get("operation") == "lookup" and query.get("fetch_all") is False


def query_matches_source_pair(query: Mapping[str, Any], manifest: Mapping[str, Any], manifest_rule: Mapping[str, Any]) -> bool:
    details = rule_details(manifest, manifest_rule)
    if details is None:
        return False
    fields = manifest.get("native_query_template_fields")
    return bool(
        isinstance(fields, list)
        and set(query) == set(fields)
        and dict(query) == details["query"]
        and query.get("source_document_ids") == list(details["doc_ids"])
        and query.get("as_of") == details["point_day"]
        and query.get("ticker") is None
        and query.get("operation") == "lookup"
        and query.get("fetch_all") is False
    )


def _canonical_json_sha(value: Mapping[str, Any]) -> str:
    return _json_sha(value)


def canonical_packet_supports_pair(
    canonical: Mapping[str, Any], manifest: Mapping[str, Any], manifest_rule: Mapping[str, Any],
) -> bool:
    details = rule_details(manifest, manifest_rule)
    if details is None:
        return False
    pair = details["pair"]
    docs = canonical.get("documents")
    assertions = canonical.get("assertions")
    evidences = canonical.get("evidences")
    derived = canonical.get("derived_results")
    coverages = canonical.get("coverage")
    if not all(isinstance(value, list) for value in (docs, assertions, evidences, derived, coverages)):
        return False
    if [str(item.get("id") or "") for item in docs if isinstance(item, dict)] != list(details["doc_ids"]):
        return False
    if len(docs) != 2:
        return False
    documents_by_id = {str(item.get("id") or ""): item for item in docs if isinstance(item, dict)}
    for expected in details["source_docs"]:
        actual = documents_by_id.get(str(expected.get("id") or ""))
        if not isinstance(actual, dict) or any(actual.get(key) != expected.get(key) for key in (
            "id", "source_version_id", "source_sha256", "ticker", "source_uri", "publication_status", "is_active",
        )):
            return False
        if actual.get("ticker") is not None or actual.get("publication_status") != "report_only" or actual.get("is_active") is not False:
            return False
    if len(assertions) != 2:
        return False
    assertion_by_id = {str(item.get("id") or ""): item for item in assertions if isinstance(item, dict)}
    if set(assertion_by_id) != set(details["input_ids"]):
        return False
    for expected in details["roles"]:
        actual = assertion_by_id.get(str(expected.get("assertion_id") or ""))
        if not isinstance(actual, dict) or any(actual.get(key) != expected.get(source_key) for key, source_key in (
            ("id", "assertion_id"), ("predicate", "predicate"),
            ("subject_id", "subject_id"), ("object_id", "object_id"),
            ("qualifiers", "qualifiers"), ("temporal", "temporal"), ("evidence_ids", "evidence_ids"),
        )):
            return False
    if len(derived) != 1:
        return False
    result = derived[0]
    if not isinstance(result, dict) or str(result.get("id") or "") != details["result_id"]:
        return False
    if _canonical_json_sha(result) != details["result_sha256"]:
        return False
    if (
        result.get("record_type") != "derived_result"
        or result.get("origin") != "derived"
        or result.get("rule_id") != pair.get("rule_id")
        or result.get("rule_version") != pair.get("rule_version")
        or result.get("related_predicate_codes") != ["QT07"]
        or result.get("input_record_ids") != list(details["input_ids"])
        or result.get("source_assertion_ids") not in (None, list(details["input_ids"]))
        or result.get("source_document_ids") not in (None, list(details["doc_ids"]))
        or result.get("source_version_ids") not in (None, [str(item.get("source_version_id") or "") for item in details["source_docs"]])
        or result.get("coverage_ids") != pair.get("coverage_ids")
        or result.get("evidence_ids") != pair.get("derived_evidence_ids")
        or result.get("temporal_intersection") != pair.get("temporal_intersection")
        or pair.get("point_day") != (result.get("temporal_intersection") or {}).get("valid_from")
        or result.get("result_status") != "partial"
        or result.get("review_status") != "not_reviewed"
        or result.get("reporting_scope") != "unknown"
        or result.get("temporal") != {
            "date_precision": "unknown", "known_at": None, "observed_as_of": None,
            "observed_as_of_precision": "unknown", "publication_at": None,
            "reporting_period_end": None, "reporting_period_start": None,
            "source_time_raw": None, "valid_from": None, "valid_from_precision": "unknown",
            "valid_to": None, "valid_to_precision": "unknown", "validity_status": "unknown",
        }
    ):
        return False
    role_sets = result.get("role_sets")
    if not isinstance(role_sets, list) or len(role_sets) != 2:
        return False
    people = set()
    role_keys = set()
    for role in details["roles"]:
        found = [item for item in role_sets if isinstance(item, dict) and item.get("role_key") == role.get("role_key")]
        if len(found) != 1:
            return False
        entry = found[0]
        if (
            entry.get("input_record_ids") != [role.get("assertion_id")]
            or entry.get("output_entity_ids") != [role.get("subject_id")]
            or not entry.get("person_id")
        ):
            return False
        people.add(str(entry.get("person_id")))
        role_keys.add(str(entry.get("role_key")))
    if len(people) != 1 or len(role_keys) != 2:
        return False
    if set(str(value) for value in result.get("output_entity_ids", ())) != {str(item.get("subject_id")) for item in details["roles"]}:
        return False
    expected_evidence = set(details["evidence_ids"])
    evidence_by_id = {str(item.get("id") or ""): item for item in evidences if isinstance(item, dict)}
    if (
        len(evidence_by_id) != len(evidences)
        or not expected_evidence.issubset(evidence_by_id)
        or any(
            evidence_by_id[evidence_id].get("source_document_id") not in details["doc_ids"]
            for evidence_id in set(evidence_by_id) - expected_evidence
        )
    ):
        return False
    version_by_doc = {str(item.get("id")): str(item.get("source_version_id") or "") for item in details["source_docs"]}
    for evidence_id, leaf in details["leaves"].items():
        item = evidence_by_id.get(evidence_id)
        if not isinstance(item, dict):
            return False
        if (
            item.get("source_document_id") != leaf.get("source_document_id")
            or leaf.get("source_document_id") not in version_by_doc
            or (leaf.get("source_version_id") not in (None, version_by_doc[leaf.get("source_document_id")]))
            or item.get("source_chunk_id") != leaf.get("source_chunk_id")
            or item.get("page_start") != leaf.get("page_start") or item.get("page_end") != leaf.get("page_end")
            or item.get("physical_page_start") != leaf.get("physical_page_start")
            or item.get("physical_page_end") != leaf.get("physical_page_end")
            or item.get("line_start") != leaf.get("line_start") or item.get("line_end") != leaf.get("line_end")
            or item.get("page_number_scheme") != leaf.get("page_number_scheme")
            or hashlib.sha256(str(item.get("excerpt_raw") or "").encode("utf-8")).hexdigest() != leaf.get("excerpt_sha256")
        ):
            return False
    for expected in details["roles"]:
        actual = assertion_by_id[str(expected["assertion_id"])]
        document_id = str(expected.get("source_document_id") or "")
        document = documents_by_id.get(document_id)
        role_evidence_ids = tuple(str(value) for value in expected.get("evidence_ids", ()) if value)
        source_record_ids = tuple(str(value) for value in actual.get("source_record_ids", ()) if value)
        role_evidence = [evidence_by_id.get(value) for value in role_evidence_ids]
        role_chunks = {str(item.get("source_chunk_id") or "") for item in role_evidence if isinstance(item, dict)}
        if (
            not isinstance(document, dict)
            or str(document.get("source_version_id") or "") != str(expected.get("source_version_id") or "")
            or tuple(str(value) for value in actual.get("evidence_ids", ()) if value) != role_evidence_ids
            or len(role_evidence) != len(role_evidence_ids)
            or any(not isinstance(item, dict) or item.get("source_document_id") != document_id for item in role_evidence)
            or str(expected.get("source_version_id") or "") not in source_record_ids
            or not role_chunks.issubset(set(source_record_ids))
        ):
            return False
    coverage_by_id = {str(item.get("id") or ""): item for item in coverages if isinstance(item, dict)}
    if set(coverage_by_id) != set(str(value) for value in pair.get("coverage_ids", ())):
        return False
    coverage_documents: set[str] = set()
    for coverage in coverage_by_id.values():
        source_document_ids = coverage.get("source_document_ids")
        source_document_id = (
            str(source_document_ids[0])
            if isinstance(source_document_ids, list) and len(source_document_ids) == 1
            else ""
        )
        coverage_temporal = coverage.get("temporal")
        if (
            coverage.get("record_type") != "coverage"
            or coverage.get("status") != "partial_evidence"
            or coverage.get("content_status") != "unresolved"
            or coverage.get("complete_source_coverage") is True
            or source_document_id not in details["doc_ids"]
            or source_document_id in coverage_documents
            or not isinstance(coverage_temporal, dict)
            or any(coverage_temporal.get(key) is not None for key in (
                "known_at", "observed_as_of", "publication_at", "reporting_period_start",
                "reporting_period_end", "source_time_raw", "valid_from", "valid_to",
            ))
        ):
            return False
        coverage_documents.add(source_document_id)
    if coverage_documents != set(details["doc_ids"]):
        return False
    return True


def _execution_active_id(source_scoped_id: str, receipt: Any) -> str | None:
    metadata = receipt.metadata if isinstance(getattr(receipt, "metadata", None), dict) else {}
    source_ref = metadata.get("g2_source_scoped_evidence_id")
    if source_ref is None:
        source_ref = receipt.evidence_id if receipt.evidence_id == source_scoped_id else None
    if source_ref != source_scoped_id:
        return None
    steps = metadata.get("g2_execution_step_ids")
    step = metadata.get("g2_execution_step_id")
    if receipt.evidence_id == source_scoped_id:
        return source_scoped_id if steps in (None, [], ()) and step in (None, "") else None
    if not isinstance(steps, (list, tuple)) or not 1 <= len(steps) <= 2 or step != steps[-1] or len(set(steps)) != len(steps):
        return None
    active = source_scoped_id
    for current in steps:
        if not isinstance(current, str) or not current:
            return None
        active = "execution:" + hashlib.sha256(f"{current}|{active}".encode("utf-8")).hexdigest()[:40]
    return active


def _expected_bound_pair_claim(
    native_claim: Mapping[str, Any], *, details: Mapping[str, Any],
    manifest_rule: Mapping[str, Any], manifest_sha256: str,
    active_evidence_ids: list[str], canonical_evidence_by_id: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Rebuild only the adapter-owned envelope around an exact Native claim.

    Every other Native claim field remains part of the closed Source-derived
    projection and is compared with JSON semantic equality at the final gate.
    """
    binding = {
        "manifest_filename": details["manifest_filename"],
        "manifest_sha256": str(manifest_sha256).lower(),
        "canonical_sha256": details["canonical_sha256"],
        "source_pair_rule": dict(details["pair"]),
        "user_question_contract": dict(details["question"]),
        "source_documents": [dict(item) for item in details["source_docs"]],
        "evidence_leaf_bindings": [
            {
                **dict(details["leaves"][source_id]),
                "printed_page_label": canonical_evidence_by_id[source_id].get("printed_page_label"),
                "section_path": canonical_evidence_by_id[source_id].get("section_path"),
                "source_locator_raw": canonical_evidence_by_id[source_id].get("source_locator_raw"),
            }
            for source_id in details["evidence_ids"]
        ],
    }
    claim = dict(native_claim)
    claim.update({
        "business_code": "QT07",
        "concept_id": "g2_qt07_concurrent_roles",
        "canonical_record_id": details["result_id"],
        "source_derived_result_id": details["result_id"],
        "claim_scope": details["result_id"],
        "evidence_ids": list(active_evidence_ids),
        "source_lineage_evidence_ids": list(details["evidence_ids"]),
        "source_version_ids": [str(item.get("source_version_id") or "") for item in details["source_docs"]],
        "g2_test_snapshot": True,
        "test_business_code": "QT07",
        "ui_partition_ticker": str(manifest_rule.get("ticker") or "").upper(),
        "native_source_ticker": None,
        "ticker": None,
        "test_manifest_sha256": str(manifest_sha256).lower(),
        "source_authority_status": "NOT_VERIFIED",
        "factual_authority_verified": False,
        "human_direct_fact_approval": False,
        "complete_source_coverage": False,
        "coverage_status": "partial",
        "source_known_as_of": None,
        "source_publication_at": None,
        "publication_at": None,
        "observed_as_of": None,
        "source_observed_as_of": None,
        "period": None,
        "as_of": None,
        "valid_from": None,
        "valid_to": None,
        "validity_status": "unknown",
        "temporal_validity_known": False,
        "g2_qt07_pair_binding": binding,
    })
    return claim


def bind_native_pair_answer(
    native_answer: Mapping[str, Any], canonical: Mapping[str, Any],
    manifest: Mapping[str, Any], manifest_rule: Mapping[str, Any],
    *, manifest_sha256: str,
) -> dict[str, Any]:
    """Bind one accepted QT07 Native result and its 12 leaves to both source docs."""
    details = rule_details(manifest, manifest_rule)
    if details is None or not canonical_packet_supports_pair(canonical, manifest, manifest_rule):
        raise ValueError("qt07_canonical_pair_scope_invalid")
    raw_claims = native_answer.get("claims")
    raw_receipts = native_answer.get("evidence")
    if not isinstance(raw_claims, (list, tuple)) or len(raw_claims) != 1 or not isinstance(raw_claims[0], dict):
        raise ValueError("qt07_native_claim_scope_invalid")
    if not isinstance(raw_receipts, (list, tuple)) or len(raw_receipts) != 12:
        raise ValueError("qt07_native_evidence_scope_invalid")
    pinned_native_claim = _load_pinned_native_pair_claim(manifest_rule)
    if pinned_native_claim is None or _json_sha(raw_claims[0]) != _json_sha(pinned_native_claim):
        raise ValueError("qt07_native_claim_artifact_mismatch")
    claim = dict(raw_claims[0])
    result = canonical["derived_results"][0]
    role_ids = {str(item.get("assertion_id") or "") for item in details["roles"]}
    issuer_ids = {str(item.get("subject_id") or "") for item in details["roles"]}
    person_ids = {str(item.get("object_id") or "") for item in details["roles"]}
    expected_role_rows = {
        (str(item.get("role_key") or ""), str(item.get("assertion_id") or ""), str(item.get("source_document_id") or ""))
        for item in details["roles"]
    }
    actual_role_rows = {
        (str(item.get("role_key") or ""), str(item.get("source_assertion_id") or ""), str(item.get("source_document_id") or ""))
        for item in claim.get("source_role_pair", ()) if isinstance(item, dict)
    }
    if (
        claim.get("canonical_derived_result") != result
        or claim.get("canonical_record_id") != details["result_id"]
        or claim.get("record_type") != "derived_result"
        or claim.get("predicate") != "CONCURRENT_ROLES"
        or claim.get("rule_id") != "CONCURRENT_ROLES"
        or claim.get("rule_version") != "1.2.0"
        or claim.get("result_status") != "partial"
        or claim.get("intersection_point_date") != details["point_day"]
        or claim.get("source_assertion_ids") != list(details["input_ids"])
        or claim.get("source_document_ids") != list(details["doc_ids"])
        or claim.get("source_issuer_entity_ids") is None
        or set(str(value) for value in claim.get("source_issuer_entity_ids", ())) != issuer_ids
        or claim.get("source_person_entity_ids") is None
        or set(str(value) for value in claim.get("source_person_entity_ids", ())) != person_ids
        or len(expected_role_rows) != 2 or actual_role_rows != expected_role_rows
        or claim.get("source_authority_status") != "NOT_VERIFIED"
        or claim.get("factual_authority_verified") is not False
        or claim.get("complete_source_coverage") is not False
        or claim.get("coverage_status") != "partial"
        or claim.get("ceo_original_start_known") is not False
        or claim.get("observed_as_of") is not None
        or claim.get("publication_at") is not None
        or claim.get("source_known_as_of") is not None
        or claim.get("valid_from") is not None or claim.get("valid_to") is not None
        or claim.get("temporal") != result.get("temporal")
        or claim.get("temporal_intersection") != result.get("temporal_intersection")
    ):
        raise ValueError("qt07_native_claim_binding_mismatch")
    evidence_by_id = {str(item.get("id") or ""): item for item in canonical.get("evidences", ()) if isinstance(item, dict)}
    documents_by_id = {str(item.get("id") or ""): item for item in details["source_docs"]}
    raw_by_id: dict[str, dict[str, Any]] = {}
    for raw in raw_receipts:
        if not isinstance(raw, dict):
            raise ValueError("qt07_native_evidence_invalid")
        source_id = str(raw.get("evidence_id") or "")
        if not source_id or source_id in raw_by_id or raw.get("claim_scope") != details["result_id"]:
            raise ValueError("qt07_native_evidence_scope_invalid")
        raw_by_id[source_id] = raw
    if set(raw_by_id) != set(details["evidence_ids"]):
        raise ValueError("qt07_native_evidence_ids_mismatch")

    active_ids: list[str] = []
    output_receipts: list[dict[str, Any]] = []
    for source_id in details["evidence_ids"]:
        leaf = details["leaves"][source_id]
        canonical_evidence = evidence_by_id.get(source_id)
        raw = raw_by_id[source_id]
        raw_metadata = raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {}
        document = documents_by_id.get(str(leaf.get("source_document_id") or ""))
        if not isinstance(canonical_evidence, dict) or not isinstance(document, dict):
            raise ValueError("qt07_native_evidence_source_missing")
        raw_page_start = raw_metadata.get("page_start")
        raw_page_end = raw_metadata.get("page_end")
        if raw_page_start is None and raw_metadata.get("page_number_scheme") == "pdf_physical_1_based":
            raw_page_start = raw_metadata.get("physical_page_start")
        if raw_page_end is None and raw_metadata.get("page_number_scheme") == "pdf_physical_1_based":
            raw_page_end = raw_metadata.get("physical_page_end")
        if (
            raw_metadata.get("source_document_id") != leaf.get("source_document_id")
            or raw_metadata.get("source_version_id") != document.get("source_version_id")
            or raw_metadata.get("source_chunk_id") != leaf.get("source_chunk_id")
            or raw_page_start != leaf.get("page_start")
            or raw_page_end != leaf.get("page_end")
            or raw_metadata.get("physical_page_start") != leaf.get("physical_page_start")
            or raw_metadata.get("physical_page_end") != leaf.get("physical_page_end")
            or raw_metadata.get("line_start") != leaf.get("line_start")
            or raw_metadata.get("line_end") != leaf.get("line_end")
            or raw_metadata.get("page_number_scheme") != leaf.get("page_number_scheme")
            or hashlib.sha256(str(raw_metadata.get("excerpt_raw") or "").encode("utf-8")).hexdigest() != leaf.get("excerpt_sha256")
            or raw_metadata.get("excerpt_raw") != canonical_evidence.get("excerpt_raw")
        ):
            raise ValueError("qt07_native_evidence_leaf_mismatch")
        active_id = "g2-source-" + hashlib.sha256(f"{details['result_id']}\0{source_id}".encode("utf-8")).hexdigest()
        active_ids.append(active_id)
        metadata = dict(raw_metadata)
        metadata.update({
            "g2_test_snapshot": True,
            "test_business_code": "QT07",
            "test_manifest_sha256": str(manifest_sha256).lower(),
            "source_evidence_id": source_id,
            "source_document_id": str(leaf["source_document_id"]),
            "source_version_id": str(document["source_version_id"]),
            "document_version_id": str(document["source_version_id"]),
            "source_chunk_id": str(leaf["source_chunk_id"]),
            # B35 receipts expose the physical page fields; this selected QT07
            # contract declares the same coordinates with the canonical page
            # aliases because its scheme is explicitly physical-page based.
            "page_start": raw_page_start,
            "page_end": raw_page_end,
            "excerpt_raw": str(canonical_evidence.get("excerpt_raw") or ""),
            "printed_page_label": canonical_evidence.get("printed_page_label"),
            "section_path": canonical_evidence.get("section_path"),
            "source_locator_raw": canonical_evidence.get("source_locator_raw"),
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "source_known_as_of": None,
            "source_publication_at": None,
            "publication_at": None,
            "observed_as_of": None,
            "source_observed_as_of": None,
            "valid_from": None,
            "valid_to": None,
            "human_direct_fact_approval": False,
            "complete_source_coverage": False,
            "coverage_status": "partial",
            "g2_source_scoped_evidence_id": active_id,
        })
        output_receipts.append({
            "evidence_id": active_id,
            "source_type": "reviewed_source_evidence",
            "source_ref": f"{leaf['source_document_id']}:{leaf['source_chunk_id']}:{leaf['line_start']}",
            "claim_scope": details["result_id"],
            "metadata": metadata,
        })

    claim = _expected_bound_pair_claim(
        claim, details=details, manifest_rule=manifest_rule,
        manifest_sha256=manifest_sha256, active_evidence_ids=active_ids,
        canonical_evidence_by_id=evidence_by_id,
    )
    binding = claim["g2_qt07_pair_binding"]
    from ai_chat.domain.contracts import EvidenceReceipt
    receipts = tuple(EvidenceReceipt(
        evidence_id=str(item["evidence_id"]), source_type=str(item["source_type"]),
        source_ref=str(item.get("source_ref") or ""), claim_scope=str(item["claim_scope"]),
        metadata=dict(item.get("metadata") or {}),
    ) for item in output_receipts)
    if not claim_and_receipts_match(claim, receipts, binding, manifest_rule):
        raise ValueError("qt07_final_evidence_binding_mismatch")
    return {"claim": claim, "evidence": output_receipts, "claim_scope": details["result_id"]}


def _load_pinned_pair_canonical(manifest_rule: Mapping[str, Any]):
    """Read the canonical packet through its allowlisted manifest and raw SHA pin."""
    manifest = load_manifest_for_rule(manifest_rule)
    if manifest is None:
        return None
    details = rule_details(manifest, manifest_rule)
    artifacts = manifest.get("artifacts")
    artifact = artifacts.get("canonical") if isinstance(artifacts, dict) else None
    if (
        details is None or not isinstance(artifact, dict)
        or str(artifact.get("sha256") or "").lower() != details["canonical_sha256"]
        or not artifact.get("path")
    ):
        return None
    path = Path(str(artifact["path"]))
    if not path.is_absolute():
        return None
    try:
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != details["canonical_sha256"]:
            return None
        canonical = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if (
        not isinstance(canonical, dict)
        or not canonical_packet_supports_pair(canonical, manifest, manifest_rule)
    ):
        return None
    evidence_by_id = {
        str(item.get("id") or ""): item
        for item in canonical.get("evidences", ())
        if isinstance(item, dict)
    }
    if set(details["evidence_ids"]) - set(evidence_by_id):
        return None
    return details, evidence_by_id


def claim_and_receipts_match(
    claim: Mapping[str, Any], receipts: tuple[Any, ...], binding: Mapping[str, Any], manifest_rule: Mapping[str, Any],
) -> bool:
    pair = binding.get("source_pair_rule")
    question = binding.get("user_question_contract")
    if (
        manifest_rule.get("g2_qt07_pair_chat") is not True
        or _json_sha(pair) != str(manifest_rule.get("source_pair_rule_sha256") or "").lower()
        or _json_sha(question) != str(manifest_rule.get("user_question_contract_sha256") or "").lower()
        or str(binding.get("manifest_sha256") or "").lower() != str(manifest_rule.get("sha256") or "").lower()
        or str(binding.get("canonical_sha256") or "").lower() != str(pair.get("canonical_sha256") or "").lower()
        or claim.get("g2_test_snapshot") is not True
        or claim.get("test_business_code") != "QT07"
        or claim.get("ui_partition_ticker") != manifest_rule.get("ticker")
        or claim.get("native_source_ticker") is not None
        or claim.get("ticker") is not None
        or claim.get("record_type") != "derived_result"
        or claim.get("predicate") != "CONCURRENT_ROLES"
        or claim.get("rule_id") != pair.get("rule_id")
        or claim.get("rule_version") != pair.get("rule_version")
        or claim.get("canonical_record_id") != pair.get("selected_derived_result_id")
        or claim.get("source_derived_result_id") != pair.get("selected_derived_result_id")
        or claim.get("claim_scope") != pair.get("selected_derived_result_id")
        or _json_sha(claim.get("canonical_derived_result")) != pair.get("selected_derived_result_sha256")
        or _json_sha(claim.get("input_record_ids")) != _json_sha(pair.get("selected_input_assertion_ids"))
        or _json_sha(claim.get("source_assertion_ids")) != _json_sha(pair.get("selected_input_assertion_ids"))
        or _json_sha(claim.get("source_document_ids")) != _json_sha(pair.get("source_document_ids"))
        or _json_sha(claim.get("source_version_ids")) != _json_sha([str(item.get("source_version_id") or "") for item in pair.get("source_documents", ())])
        or len(set(claim.get("source_person_entity_ids") or ())) != 2
        or len(set(claim.get("source_issuer_entity_ids") or ())) != 2
        or _json_sha(claim.get("source_lineage_evidence_ids")) != _json_sha(pair.get("derived_evidence_ids"))
        or claim.get("evidence_ids") is None
        or claim.get("source_authority_status") != "NOT_VERIFIED"
        or claim.get("factual_authority_verified") is not False
        or claim.get("human_direct_fact_approval") is not False
        or claim.get("complete_source_coverage") is not False
        or claim.get("coverage_status") != "partial"
        or claim.get("result_status") != "partial"
        or claim.get("source_known_as_of") is not None
        or claim.get("source_publication_at") is not None
        or claim.get("publication_at") is not None
        or claim.get("observed_as_of") is not None
        or claim.get("source_observed_as_of") is not None
        or claim.get("period") is not None
        or claim.get("as_of") is not None
        or claim.get("valid_from") is not None
        or claim.get("valid_to") is not None
        or claim.get("validity_status") != "unknown"
        or claim.get("temporal_validity_known") is not False
        or claim.get("intersection_point_date") != pair.get("point_day")
        or claim.get("complete_source_coverage") is not False
        or not isinstance(receipts, tuple)
        or len(receipts) != 12
    ):
        return False
    pinned = _load_pinned_pair_canonical(manifest_rule)
    if pinned is None:
        return False
    pinned_details, canonical_evidence_by_id = pinned
    pinned_native_claim = _load_pinned_native_pair_claim(manifest_rule)
    if pinned_native_claim is None:
        return False
    receipt_by_source_id: dict[str, Any] = {}
    for receipt in receipts:
        metadata = receipt.metadata if isinstance(getattr(receipt, "metadata", None), dict) else {}
        source_id = str(metadata.get("source_evidence_id") or "")
        if not source_id or source_id in receipt_by_source_id:
            return False
        receipt_by_source_id[source_id] = receipt
    if set(receipt_by_source_id) != set(pinned_details["evidence_ids"]):
        return False
    expected_active_ids = [receipt_by_source_id[source_id].evidence_id for source_id in pinned_details["evidence_ids"]]
    expected_claim = _expected_bound_pair_claim(
        pinned_native_claim, details=pinned_details, manifest_rule=manifest_rule,
        manifest_sha256=str(manifest_rule.get("sha256") or ""),
        active_evidence_ids=expected_active_ids,
        canonical_evidence_by_id=canonical_evidence_by_id,
    )
    if "obligation_id" in claim:
        obligation_id = claim.get("obligation_id")
        if not isinstance(obligation_id, str) or not obligation_id.strip():
            return False
        # This generic annotation is introduced only by the deterministic
        # execution-plan binder; the query/obligation validators still decide
        # whether it belongs to the current request.
        expected_claim["obligation_id"] = obligation_id
    # The common verifier adds this generic workflow marker after the Native
    # adapter has bound its Source projection. It is not a Source fact.
    if "verification_status" in claim:
        if claim.get("verification_status") != "verified":
            return False
        expected_claim["verification_status"] = "verified"
    # The final Chat claim is exactly the accepted Native claim plus this
    # adapter's declared envelope. This closes every named role, issuer/person
    # identity, temporal, coverage, and arbitrary extra-field mutation rather
    # than checking only IDs or selected scalar attributes.
    if _json_sha(claim) != _json_sha(expected_claim):
        return False
    leaves = {str(item.get("evidence_id")): item for item in pair.get("evidence_leaf_bindings", ()) if isinstance(item, dict)}
    contexts = {
        str(item.get("evidence_id") or ""): item
        for item in binding.get("evidence_leaf_bindings", ())
        if isinstance(item, dict)
    }
    if (
        len(leaves) != 12 or set(contexts) != set(leaves)
        or set(str(value) for value in claim.get("evidence_ids", ())) != {str(r.evidence_id) for r in receipts}
    ):
        return False
    docs = {str(item.get("id")): item for item in pair.get("source_documents", ()) if isinstance(item, dict)}
    seen: set[str] = set()
    for receipt in receipts:
        metadata = receipt.metadata if isinstance(getattr(receipt, "metadata", None), dict) else {}
        source_id = str(metadata.get("source_evidence_id") or "")
        leaf = leaves.get(source_id)
        context = contexts.get(source_id)
        doc = docs.get(str(leaf.get("source_document_id") or "")) if leaf else None
        canonical_evidence = canonical_evidence_by_id.get(source_id)
        active_source = "g2-source-" + hashlib.sha256(f"{pair.get('selected_derived_result_id')}\0{source_id}".encode("utf-8")).hexdigest() if source_id else ""
        expected_context = (
            {
                **dict(leaf),
                "printed_page_label": canonical_evidence.get("printed_page_label"),
                "section_path": canonical_evidence.get("section_path"),
                "source_locator_raw": canonical_evidence.get("source_locator_raw"),
            }
            if isinstance(leaf, dict) and isinstance(canonical_evidence, dict)
            else None
        )
        receipt_clocks = (
            "source_known_as_of", "source_publication_at", "publication_at",
            "observed_as_of", "source_observed_as_of", "valid_from", "valid_to",
        )
        if (
            not leaf or not isinstance(doc, dict) or source_id in seen
            or not isinstance(canonical_evidence, dict)
            or not isinstance(context, dict) or _json_sha(context) != _json_sha(expected_context)
            or _execution_active_id(active_source, receipt) != receipt.evidence_id
            or receipt.source_type != "reviewed_source_evidence"
            or receipt.claim_scope != pair.get("selected_derived_result_id")
            or metadata.get("g2_test_snapshot") is not True
            or metadata.get("test_business_code") != "QT07"
            or str(metadata.get("test_manifest_sha256") or "").lower() != str(manifest_rule.get("sha256") or "").lower()
            or metadata.get("source_evidence_id") != source_id
            or metadata.get("source_document_id") != leaf.get("source_document_id")
            or str(metadata.get("source_version_id") or metadata.get("document_version_id") or "") != str(doc.get("source_version_id") or "")
            or metadata.get("source_chunk_id") != leaf.get("source_chunk_id")
            or metadata.get("page_start") != leaf.get("page_start") or metadata.get("page_end") != leaf.get("page_end")
            or metadata.get("physical_page_start") != leaf.get("physical_page_start")
            or metadata.get("physical_page_end") != leaf.get("physical_page_end")
            or metadata.get("line_start") != leaf.get("line_start") or metadata.get("line_end") != leaf.get("line_end")
            or metadata.get("page_number_scheme") != leaf.get("page_number_scheme")
            or hashlib.sha256(str(metadata.get("excerpt_raw") or "").encode("utf-8")).hexdigest() != leaf.get("excerpt_sha256")
            or metadata.get("printed_page_label") != canonical_evidence.get("printed_page_label")
            or metadata.get("source_locator_raw") != canonical_evidence.get("source_locator_raw")
            or metadata.get("section_path") != canonical_evidence.get("section_path")
            or any(key not in metadata or metadata.get(key) is not None for key in receipt_clocks)
            or metadata.get("source_authority_status") != "NOT_VERIFIED"
            or metadata.get("factual_authority_verified") is not False
            or metadata.get("human_direct_fact_approval") is not False
            or metadata.get("complete_source_coverage") is not False
            or metadata.get("coverage_status") != "partial"
        ):
            return False
        seen.add(source_id)
    return seen == set(leaves)
