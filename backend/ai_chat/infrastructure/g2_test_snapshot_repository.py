"""Flag-gated repository for the isolated, inactive G2 UI test snapshot."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import unicodedata
import subprocess
import sys
import tempfile
from typing import Any

from django.conf import settings

from ai_chat.domain.contracts import Answer, AuthorizationContext, EvidenceReceipt, Obligation
from ai_chat.application.routing import EntityResolver
from ai_chat.infrastructure.graph import DjangoRelationshipKnowledgeRepository
from ai_knowledge.db_router import knowledge_database_alias
from ai_knowledge.models import KnowledgeDocumentVersion


_CORPUS_ID = "g2-bounded-chat-test-20261005"
_TEST_TICKERS = {"VSH", "FPT"}
_CODE_BY_PREDICATE = {
    "HAS_BOARD_MEMBER": "QT01",
    "HAS_EXECUTIVE": "QT02",
    "HAS_CHIEF_ACCOUNTANT": "QT05",
}
_SOURCE_DAY = "2025-12-31"


def _snapshot_database_alias() -> str:
    """Keep staged G2 test snapshots separate from the live R2 knowledge DB."""

    return str(
        getattr(settings, "AI_CHAT_G2_UI_TEST_DATABASE_ALIAS", knowledge_database_alias())
    )


def _explicit_day(text: str) -> str | None:
    text = str(text or "")
    for pattern, order in (
        (r"(?<!\d)(20\d{2})-(\d{2})-(\d{2})(?!\d)", (1, 2, 3)),
        (r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?!\d)", (3, 2, 1)),
    ):
        match = re.search(pattern, text)
        if not match:
            continue
        try:
            return date(*(int(match.group(i)) for i in order)).isoformat()
        except ValueError:
            return None
    return None


def _is_current_request(text: str) -> bool:
    raw = str(text or "").casefold().translate({0x0110: "d", 0x0111: "d"})
    folded = "".join(
        char for char in unicodedata.normalize("NFD", raw)
        if unicodedata.category(char) != "Mn"
    )
    return any(marker in folded for marker in (
        "hien nay", "hien tai", "bay gio", "moi nhat",
        "current", "currently", "today", "now",
    ))


def _qt01_temporal_request(text: str) -> bool:
    if _explicit_day(text) or _is_current_request(text):
        return True
    translated = str(text or "").casefold().translate({0x0110: "d", 0x0111: "d"})
    folded = "".join(
        char for char in unicodedata.normalize("NFD", translated)
        if unicodedata.category(char) != "Mn"
    )
    return any(marker in folded for marker in (
        "ke tu", "tu ngay", "tu nam", "den ngay", "den nam", "trong giai doan",
        "nhiem ky", "lien tuc", "con giu chuc", "duoc bo nhiem", "appointment",
        "tenure", "between ", "since ", "until ",
    ))


def _business_code(obligation: Obligation) -> str | None:
    predicates = set(obligation.relation_predicates)
    if len(predicates) != 1:
        return None
    return _CODE_BY_PREDICATE.get(next(iter(predicates)))


def _qt01_role_specific_request(text: str) -> bool:
    translated = str(text or "").casefold().translate({0x0110: "d", 0x0111: "d"})
    folded = "".join(
        char for char in unicodedata.normalize("NFD", translated)
        if unicodedata.category(char) != "Mn"
    )
    return any(marker in folded for marker in (
        "chu tich", "vice chairman", "chairman", "chairperson", "pho chu tich",
        "doc lap", "independent director", "general director", "tong giam doc",
    ))


def _qt01_count_request(text: str) -> bool:
    translated = str(text or "").casefold().translate({0x0110: "d", 0x0111: "d"})
    folded = "".join(
        char for char in unicodedata.normalize("NFD", translated)
        if unicodedata.category(char) != "Mn"
    )
    return re.search(r"\b(?:bao nhieu|so luong|how many|number of|count|total)\b", folded) is not None


def _qt02_raw_role_filter(text: str, code: str) -> str | None:
    if code != "QT02":
        return None
    translated = str(text or "").casefold().translate({0x0110: "d", 0x0111: "d"})
    folded = "".join(
        char for char in unicodedata.normalize("NFD", translated)
        if unicodedata.category(char) != "Mn"
    )
    deputy_terms = (
        "pho tong giam doc", "pho tgd", "pho ceo", "deputy general director", "deputy ceo",
    )
    has_deputy = any(term in folded for term in deputy_terms)
    # Remove longer deputy phrases before testing general-director markers;
    # otherwise "Phó Tổng giám đốc" also contains "Tổng giám đốc" and gets
    # treated as an ambiguous request for both roles.
    general_text = folded
    for term in deputy_terms:
        general_text = general_text.replace(term, " ")
    has_general = any(term in general_text for term in (
        "tong giam doc", "tgd", "ceo", "chief executive", "general director",
    ))
    if has_deputy and has_general:
        return None
    if has_deputy:
        return "Deputy General Director"
    if has_general:
        return "General Director"
    return None


def _missing(reason: str, text: str) -> Answer:
    return Answer(
        state="insufficient",
        capability_id="relationship_graph",
        text=text,
        degradation=reason,
        routing_metadata={
            "g2_test_snapshot": True,
            "coverage_status": "unknown",
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "complete_source_coverage": False,
        },
    )


class G2TestSnapshotRelationshipRepository:
    """Read one staged DB snapshot and invoke its pinned B35 query out of process."""

    def __init__(self, fallback=None):
        self.fallback = fallback or DjangoRelationshipKnowledgeRepository()
        self.corpus_id = _CORPUS_ID

    def staged_test_tickers(self) -> set[str]:
        alias = _snapshot_database_alias()
        versions = KnowledgeDocumentVersion.objects.using(alias).filter(
            document__tenant_key="public",
            document__corpus_id=self.corpus_id,
            lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
            is_active=False,
            mechanical_acceptance="pending",
            retrieval_acceptance="pending",
            answer_acceptance="pending",
        ).values_list("document__ticker", flat=True)
        # The importer validates the namespace and snapshot envelope. Avoid
        # fetching the large embedded canonical/review payload just to resolve
        # a ticker; _snapshot() revalidates the envelope before any answer.
        return {str(ticker).upper() for ticker in versions if ticker}

    @staticmethod
    def _supported(obligation: Obligation, ticker: str | None) -> bool:
        code = _business_code(obligation)
        selected = str(ticker or "").upper()
        return bool(code and selected in _TEST_TICKERS and (code == "QT01" or selected == "VSH"))

    @staticmethod
    def _obligation_tickers(obligation: Obligation, ticker: str | None = None) -> tuple[str, ...]:
        selected = tuple(dict.fromkeys(str(value).upper() for value in obligation.entities if value))
        if not selected and ticker:
            selected = (str(ticker).upper(),)
        return selected

    def probe_coverage(self, obligation: Obligation, *, tenant_key: str = "public") -> bool | None:
        # The application resolver already binds explicit/staged issuers into
        # the obligation. Prefer that governed result; text-only resolution is
        # a fallback and must use the same narrow staged ticker universe.
        code = _business_code(obligation)
        predicates = set(obligation.relation_predicates)
        ticker_candidates = self._obligation_tickers(obligation)
        if not ticker_candidates:
            ticker_candidates = tuple(dict.fromkeys(
                str(value).upper()
                for value in EntityResolver(
                    self.staged_test_tickers,
                    preserve_uncovered=True,
                ).resolve_tickers(obligation.query_text)
            ))
        eligible_tickers = set()
        for predicate in predicates:
            code_for_predicate = _CODE_BY_PREDICATE.get(predicate)
            if code_for_predicate == "QT01":
                eligible_tickers.update({"VSH", "FPT"})
            elif code_for_predicate in {"QT02", "QT05"}:
                eligible_tickers.add("VSH")
        if predicates.intersection(_CODE_BY_PREDICATE) and any(value in eligible_tickers for value in ticker_candidates):
            # Route date/current variants into this fail-closed adapter; they
            # must not fall through to an unrelated active graph release.
            return True
        return self.fallback.probe_coverage(obligation, tenant_key=tenant_key)

    def _version(self, tenant_key: str, ticker: str, code: str):
        if tenant_key != "public" or ticker.upper() not in _TEST_TICKERS:
            return None
        if code != "QT01" and ticker.upper() != "VSH":
            return None
        report_type = "g2_test_snapshot_qt01" if code == "QT01" else "g2_test_snapshot"
        alias = _snapshot_database_alias()
        return (
            KnowledgeDocumentVersion.objects.using(alias)
            .select_related("document")
            .filter(
                document__tenant_key="public",
                document__corpus_id=_CORPUS_ID,
                document__ticker=ticker.upper(),
                document__period_end=date(2025, 12, 31),
                document__report_type=report_type,
                document__consolidated=False,
                lifecycle=KnowledgeDocumentVersion.Lifecycle.STAGED,
                is_active=False,
                mechanical_acceptance="pending",
                retrieval_acceptance="pending",
                answer_acceptance="pending",
            )
            .order_by("-created_at")
            .first()
        )

    @staticmethod
    def _snapshot(version) -> dict[str, Any] | None:
        metadata = version.source_metadata if isinstance(version.source_metadata, dict) else {}
        snapshot = metadata.get("g2_ui_snapshot")
        if not isinstance(snapshot, dict) or snapshot.get("schema") != "g2-ui-chat-snapshot/v1":
            return None
        if version.lifecycle != KnowledgeDocumentVersion.Lifecycle.STAGED or version.is_active:
            return None
        if version.mechanical_acceptance != "pending" or version.retrieval_acceptance != "pending" or version.answer_acceptance != "pending":
            return None
        return snapshot

    def answer(self, text: str, *, ticker: str, auth: AuthorizationContext, obligation: Obligation) -> Answer | None:
        code = _business_code(obligation)
        eligible = {"VSH", "FPT"} if code == "QT01" else {"VSH"} if code in {"QT02", "QT05"} else set()
        obligation_tickers = self._obligation_tickers(obligation, ticker)
        matching_tickers = tuple(value for value in obligation_tickers if value in eligible)
        if code and matching_tickers and len(set(matching_tickers)) > 1:
            return _missing("g2_multi_issuer_unsupported", "Bản nguồn thử chỉ hỗ trợ một tổ chức trong mỗi lượt hỏi.")
        if not self._supported(obligation, ticker):
            if set(obligation.relation_predicates).intersection(_CODE_BY_PREDICATE) and any(
                value in {"VSH", "FPT"} for value in obligation_tickers
            ):
                return _missing("g2_query_scope_unsupported", "Bản nguồn thử không hỗ trợ ghép các loại quan hệ trong cùng một câu hỏi.")
            return self.fallback.answer(text, ticker=ticker, auth=auth, obligation=obligation)

        if matching_tickers and str(ticker).upper() not in matching_tickers:
            return _missing("g2_source_ticker_mismatch", "Không thể ghép các tổ chức trong câu hỏi với một nguồn đã duyệt duy nhất.")
        if code is None:
            return self.fallback.answer(text, ticker=ticker, auth=auth, obligation=obligation)
        version = self._version(auth.tenant_key, ticker, code)
        snapshot = self._snapshot(version) if version is not None else None
        if snapshot is None:
            return _missing("g2_test_snapshot_unavailable", "Chưa có bản nguồn thử nghiệm đã nạp trong kho dữ liệu.")

        if obligation.operation not in ({"lookup", "list", "complete_set"} if code == "QT01" else {"lookup", "complete_set"}):
            return _missing("g2_test_operation_unsupported", "Bản nguồn thử không hỗ trợ phép đếm, so sánh, giao hoặc loại trừ quan hệ.")
        if code == "QT01" and _qt01_temporal_request(text):
            return _missing("qt01_membership_time_unsupported", "Nguồn QT01 chỉ hỗ trợ truy vấn bảng đã công bố; không xác định chức vụ tại ngày, nhiệm kỳ hoặc hiện tại.")
        if code == "QT01" and _qt01_role_specific_request(text):
            return _missing("qt01_role_specific_filter_unsupported", "Bản thử chỉ hỗ trợ các vai trò được ghi trong toàn bộ bảng nguồn đã duyệt.")
        if code == "QT01" and _qt01_count_request(text):
            return _missing("qt01_count_unsupported", "Bản nguồn thử chỉ hỗ trợ các dòng được ghi trong bảng; không xác nhận số lượng hoặc tính đầy đủ của danh sách.")
        if code in {"QT02", "QT05"} and _qt01_count_request(text):
            return _missing(
                "g2_role_count_unsupported",
                "Nguồn thử ghi nhận từng chức danh, nhưng chưa đủ căn cứ xác nhận số lượng chức danh.",
            )
        if code in {"QT02", "QT05"} and _is_current_request(text):
            return _missing("source_observation_not_current", "Nguồn thử chỉ ghi nhận chức danh tại ngày 31/12/2025; không xác nhận chức danh hiện tại.")
        requested_day = _explicit_day(text) if code in {"QT02", "QT05"} else None
        if code in {"QT02", "QT05"} and requested_day != _SOURCE_DAY:
            return _missing("source_observation_date_unavailable", "Bản nguồn thử chỉ có quan sát tại ngày 31/12/2025; không thể kết luận cho ngày khác hoặc khi chưa nêu ngày.")

        request_payload = {
            "snapshot": snapshot,
            "business_code": code,
            "observed_as_of": requested_day,
            "query_text": str(text),
            "source_role_filter": _qt02_raw_role_filter(text, code) or "",
        }
        worker_path = Path(__file__).with_name("g2_ui_snapshot_native_worker.py")
        try:
            with tempfile.TemporaryDirectory(prefix="g2-ui-request-") as temp_name:
                request_path = Path(temp_name) / "request.json"
                request_path.write_text(json.dumps(request_payload, ensure_ascii=False), encoding="utf-8")
                completed = subprocess.run(
                    [sys.executable, "-X", "utf8", "-B", str(worker_path), str(request_path)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=float(getattr(settings, "AI_CHAT_G2_UI_TEST_WORKER_TIMEOUT_SEC", 45)),
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            output = json.loads((completed.stdout or "{}").splitlines()[-1]) if completed.stdout.strip() else {}
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError):
            return _missing("g2_native_worker_unavailable", "Không thể xác minh bản nguồn thử qua bộ truy vấn đã khóa.")
        if completed.returncode != 0 or output.get("status") != "PASS":
            return _missing("g2_native_review_refused", "Bản nguồn thử chưa vượt qua kiểm tra review/native; không có kết quả được trả.")

        native_answer = output.get("answer")
        if not isinstance(native_answer, dict):
            return _missing("g2_native_answer_invalid", "Bộ truy vấn nguồn không trả về câu trả lời hợp lệ.")
        raw_evidence = native_answer.get("evidence") or []
        evidence_by_scope_and_source_id: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for item in raw_evidence:
            if not isinstance(item, dict) or not item.get("evidence_id"):
                continue
            metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
            claim_scope = str(item.get("claim_scope") or "")
            relation_id = str(metadata.get("relation_id") or "")
            if claim_scope and relation_id and claim_scope != relation_id:
                return _missing("g2_native_evidence_scope_invalid", "Một dẫn chứng có hai phạm vi bản ghi không khớp nhau.")
            scope = claim_scope or relation_id
            key = (scope, str(item["evidence_id"]))
            evidence_by_scope_and_source_id.setdefault(key, []).append(item)
        scoped_claims: list[dict[str, Any]] = []
        scoped_receipts: list[EvidenceReceipt] = []
        for raw_claim in native_answer.get("claims", []):
            if not isinstance(raw_claim, dict):
                continue
            claim = dict(raw_claim)
            assertion_id = str(claim.get("source_observation_assertion_id") or "").strip()
            source_ids = claim.get("evidence_ids") or ()
            if isinstance(source_ids, str):
                source_ids = (source_ids,)
            if not assertion_id or not isinstance(source_ids, (list, tuple)) or not source_ids:
                return _missing("g2_native_claim_provenance_invalid", "Một khẳng định nguồn thiếu liên kết bản ghi hoặc dẫn chứng.")
            remapped: list[str] = []
            source_to_scoped: dict[str, str] = {}
            for raw_id in dict.fromkeys(str(value) for value in source_ids if value):
                candidates = evidence_by_scope_and_source_id.get((assertion_id, raw_id), [])
                if len(candidates) != 1:
                    return _missing("g2_native_claim_evidence_missing", "Không tìm thấy dẫn chứng nguồn gắn với một khẳng định.")
                item = candidates[0]
                scoped_id = "g2-source-" + hashlib.sha256(
                    f"{assertion_id}\0{raw_id}".encode("utf-8")
                ).hexdigest()
                source_to_scoped[raw_id] = scoped_id
                remapped.append(scoped_id)
                original_metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
                metadata = dict(original_metadata)
                metadata.setdefault("source_relation_id", metadata.get("relation_id"))
                metadata.setdefault("source_claim_scope", item.get("claim_scope"))
                metadata["source_evidence_id"] = raw_id
                metadata["source_observation_assertion_id"] = assertion_id
                metadata["evidence_id"] = scoped_id
                scoped_receipts.append(EvidenceReceipt(
                    evidence_id=scoped_id,
                    source_type="reviewed_source_evidence",
                    source_ref=str(metadata.get("document_version_id") or ""),
                    claim_scope=assertion_id,
                    metadata=metadata,
                ))
            claim["claim_scope"] = assertion_id
            claim["evidence_ids"] = remapped
            for key in ("source_observation_evidence_ids", "source_evidence_ids"):
                raw_refs = claim.get(key)
                if isinstance(raw_refs, str):
                    raw_refs = (raw_refs,)
                if isinstance(raw_refs, (list, tuple)):
                    if any(str(value) not in source_to_scoped for value in raw_refs if value):
                        return _missing("g2_native_observation_evidence_invalid", "Liên kết dẫn chứng quan sát không khớp các dẫn chứng của khẳng định.")
                    claim[key] = [source_to_scoped[str(value)] for value in raw_refs if str(value) in source_to_scoped]
            object_name = str(claim.get("object_name") or "").strip()
            if object_name and str(claim.get("predicate") or "").upper() in {
                "HAS_BOARD_MEMBER", "HAS_EXECUTIVE", "HAS_CHIEF_ACCOUNTANT",
            }:
                claim["members"] = [object_name]
            scoped_claims.append(claim)
        evidence = tuple(scoped_receipts)
        routing = dict(native_answer.get("routing_metadata") or {})
        routing.update({
            "g2_test_snapshot": True,
            "test_corpus_id": _CORPUS_ID,
            "snapshot_lifecycle": "staged",
            "is_active": False,
            "source_authority_status": "NOT_VERIFIED",
            "factual_authority_verified": False,
            "complete_source_coverage": False,
            "human_approval_id": snapshot.get("human_approval_id"),
            "b35_entrypoint_sha256": output.get("entrypoint_sha256"),
            "native_database_used": output.get("native_database_used"),
            "chat_storage_database_read": True,
            "b35_native_query_text": output.get("native_query_text"),
            "source_role_filter": output.get("source_role_filter"),
            "test_business_code": code,
            "test_source_document_id": snapshot.get("manifest", {}).get("queries", [{}])[0].get("document_id"),
        })
        if code in {"QT02", "QT05"}:
            routing.update({
                "source_observed_as_of": requested_day,
                "source_observed_as_of_precision": "day",
                "source_time_basis": "point_observation",
            })
        elif code == "QT01":
            routing.update({
                "coverage_status": "partial",
                "source_table_scope_only": True,
                "complete_source_coverage": False,
            })
        answer_state = str(native_answer.get("state") or "partial")
        degradation = native_answer.get("degradation")
        if code == "QT01":
            answer_state = "partial"
            degradation = "g2_selected_source_table_only"
        return Answer(
            state=answer_state,
            text=str(native_answer.get("text") or ""),
            capability_id="relationship_graph",
            claims=tuple(scoped_claims),
            evidence=evidence,
            degradation=degradation,
            routing_metadata=routing,
        )
