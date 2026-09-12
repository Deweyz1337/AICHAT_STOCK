"""Bounded offline experiment: 5 recorded failures + 2 synthetic positive fixtures.

Run from repository root: .venv/Scripts/python.exe output/investor_targeted_tests_20260912/guard_replay.py
No production edits, Django setup, database, network, LLM calls or source verification.
Exactly 14 calls to the existing obligation validator (7 current + 7 candidate).
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from dataclasses import asdict, replace
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))
sys.dont_write_bytecode = True

FORBIDDEN_ATTEMPTS = []


def audit(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "sqlite3.connect"}:
        FORBIDDEN_ATTEMPTS.append(event)
        raise RuntimeError(f"Offline experiment forbids {event}")


sys.addaudithook(audit)
from ai_chat.application.answer_validation import compile_answer_obligation, validate_answer_obligations
from ai_chat.domain.contracts import Answer, EvidenceReceipt, TurnRequest

SOURCE_PATHS = [
    ("D1-Q001", "output/investor_diagnostics_20260912_full/Q001.json"),
    ("D1-Q005", "output/investor_diagnostics_20260912_full/Q005.json"),
    ("D1-Q019", "output/investor_diagnostics_20260912_full/Q019.json"),
    ("D1-Q083", "output/investor_diagnostics_20260912_full/Q083.json"),
    ("D2-Q48_3", "output/investor_precision_50_20260912/Q48_3.json"),
]
CODE_PATHS = [
    "backend/ai_chat/application/answer_validation.py",
    "backend/ai_chat/domain/contracts.py",
    "backend/ai_chat/domain/intent.py",
    "backend/ai_chat/application/qualitative_documents.py",
    "backend/ai_chat/application/report_periods.py",
    "backend/clawdata/financial_facts.py",
    "backend/ai_chat/tests_p0_routing_safety.py",
]
CALL_COUNT = 0


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def deny_db(*args, **kwargs):
    FORBIDDEN_ATTEMPTS.append("django_database_cursor")
    raise RuntimeError("Offline experiment forbids database cursors")


def current(request, answer):
    global CALL_COUNT
    CALL_COUNT += 1
    return validate_answer_obligations(request, answer)


def candidate(request, answer):
    """One minimal policy change: financial full needs an applicable obligation.

    The existing validator runs unchanged. Its positive checks and downgrade
    paths are retained. This does not infer missing clauses or repair context.
    """
    checked = current(request, answer)
    financial = checked.capability_id == "financial_fact" or any(
        item.source_type in {"typed_financial_table_cell", "structured_financial"}
        for item in checked.evidence
    )
    if checked.state == "full" and financial and not compile_answer_obligation(request).applicable:
        return Answer(
            state="review_required",
            text="Chưa xác định đủ yêu cầu nghiệp vụ để xác nhận câu trả lời đầy đủ.",
            capability_id=checked.capability_id,
            degradation="financial_obligation_unresolved",
            routing_metadata={
                **checked.routing_metadata,
                "experimental_guard": {
                    "version": "offline-unknown-obligation-guard/v1",
                    "passed": False,
                    "reason": "financial_full_with_no_applicable_obligation",
                },
            },
        )
    return checked


def recorded(case_id, rel):
    data = json.loads((ROOT / rel).read_text(encoding="utf-8-sig"))
    body = data["snapshot"]["body"]
    raw_answer = body["answer"]
    request_fields = TurnRequest.__dataclass_fields__
    request = TurnRequest(**{k: v for k, v in data["request"].items() if k in request_fields})
    # Clear only the validator's cache so Q019 is genuinely replayed. Its raw
    # previously published routing metadata remains in source and input output.
    routing = copy.deepcopy(raw_answer.get("routing", {}))
    previous = routing.pop("semantic_validation", None)
    answer = Answer(
        state=raw_answer["state"],
        text=raw_answer["text"],
        capability_id=raw_answer["capability_id"],
        claims=tuple(copy.deepcopy(raw_answer.get("claims", []))),
        evidence=tuple(EvidenceReceipt(**copy.deepcopy(row)) for row in body.get("evidence", [])),
        degradation=raw_answer.get("degradation"),
        routing_metadata=routing,
    )
    return {
        "id": case_id,
        "class": "recorded_false_full",
        "source": rel,
        "source_sha256": sha256(ROOT / rel),
        "synthetic": False,
        "previous_semantic_validation_removed_in_memory": previous,
        "request": request,
        "answer": answer,
    }


def positive(case_id, question, subject, *, period, unit="VND", metric=None, source_test):
    # Copy the test helper's contract fixture, not factual company data.
    claim = {"subject": subject, "unit": unit, "period": period}
    if metric:
        claim["metric"] = metric
    answer = Answer(
        "full", f"- Đã xác minh — {subject}: 1 {unit}", "document_explanation",
        (claim,), (EvidenceReceipt("p0:evidence", "typed_financial_table_cell", "fixture", "p0", {"period": period}),),
    )
    return {
        "id": case_id,
        "class": "positive_control",
        "source": "backend/ai_chat/tests_p0_routing_safety.py::AnswerObligationValidatorTests::" + source_test,
        "synthetic": True,
        "synthetic_notice": "Existing unit-test fixture; amount 1 is synthetic, not a verified company financial figure.",
        "request": TurnRequest(question, "guard-" + case_id, known_as_of="2026-09-12"),
        "answer": answer,
    }


def main():
    source_hashes_before = {rel: sha256(ROOT / rel) for _, rel in SOURCE_PATHS}
    code_hashes_before = {rel: sha256(ROOT / rel) for rel in CODE_PATHS}
    cases = [recorded(case_id, rel) for case_id, rel in SOURCE_PATHS]
    cases.extend([
        positive(
            "P1-EPS", "EPS cơ bản của MWG quý 1 2026 là bao nhiêu?", "Lãi cơ bản trên cổ phiếu",
            period="2026-03-31", unit="VND/share", metric="basic_eps", source_test="test_exact_direct_metric_keeps_full",
        ),
        positive(
            "P2-BANK-FACET", "Số cuối năm vay ngân hàng ngắn hạn của VNG trong 2025 như thế nào?", "Vay ngân hàng",
            period="2025-12-31", source_test="test_short_term_bank_borrowing_is_not_validated_as_parent_aggregate",
        ),
    ])
    input_rows = []
    results = []
    with patch("django.db.backends.base.base.BaseDatabaseWrapper.cursor", deny_db):
        for case in cases:
            request, answer = case["request"], case["answer"]
            obligation = compile_answer_obligation(request)
            before = current(request, copy.deepcopy(answer))
            after = candidate(request, copy.deepcopy(answer))
            input_rows.append({
                **{k: v for k, v in case.items() if k not in {"request", "answer"}},
                "request": asdict(request), "answer": asdict(answer),
            })
            results.append({
                "id": case["id"], "class": case["class"], "synthetic": case["synthetic"],
                "question": request.text,
                "obligation": {**asdict(obligation), "applicable": obligation.applicable},
                "current": asdict(before), "candidate": asdict(after),
                "blocked_full": before.state == "full" and after.state != "full",
                "positive_full_preserved": after.state == "full" if case["class"] == "positive_control" else None,
            })

    assert CALL_COUNT == 14, CALL_COUNT
    assert not FORBIDDEN_ATTEMPTS, FORBIDDEN_ATTEMPTS
    assert len(results) == 7
    source_hashes_after = {rel: sha256(ROOT / rel) for _, rel in SOURCE_PATHS}
    code_hashes_after = {rel: sha256(ROOT / rel) for rel in CODE_PATHS}
    assert source_hashes_before == source_hashes_after, "Baseline changed during experiment"
    assert code_hashes_before == code_hashes_after, "Backend code changed during experiment"
    summary = {
        "experiment": "Bounded offline unknown-obligation guard",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "validator_invocations": CALL_COUNT,
        "recorded_false_full_cases": 5,
        "recorded_full_current": sum(r["current"]["state"] == "full" for r in results[:5]),
        "recorded_full_blocked_candidate": sum(r["blocked_full"] for r in results[:5]),
        "recorded_full_still_leaked_candidate": [r["id"] for r in results[:5] if r["candidate"]["state"] == "full"],
        "synthetic_positive_controls": 2,
        "positive_full_preserved": sum(r["positive_full_preserved"] is True for r in results),
        "forbidden_network_db_attempts": FORBIDDEN_ATTEMPTS,
        "baseline_hashes_unchanged": source_hashes_before == source_hashes_after,
        "backend_hashes_unchanged": code_hashes_before == code_hashes_after,
        "source_sha256": source_hashes_before,
        "backend_sha256": code_hashes_before,
        "runner_sha256": sha256(__file__),
        "limits": [
            "Purposefully selected failure cases, not a random sample or production accuracy estimate.",
            "Positive controls are synthetic contract fixtures; this does not prove correctness of financial data or retrieval.",
            "No upstream planner, context recovery, source verification, number calculation or UI behavior is replayed.",
            "Candidate only blocks full when the current compiler yields no applicable financial obligation; it does not complete missing obligations.",
        ],
    }
    dump(OUT / "guard_inputs.json", input_rows)
    dump(OUT / "guard_results.json", {"summary": summary, "cases": results})
    print(json.dumps({k: v for k, v in summary.items() if not k.endswith("sha256")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
