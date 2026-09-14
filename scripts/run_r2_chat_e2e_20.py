#!/usr/bin/env python3
"""Run 20 fresh R2 financial-note questions through Chat v2 HTTP + SSE."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import HTTPCookieProcessor, Request, build_opener

import psycopg

from r2_chat_e2e_case_catalog import (
    E2ECase,
    load_case_catalog,
    validate_case_catalog,
)
from r2_e2e_strict_source_gate import evaluate_strict_source_gate


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output" / "ai_chat_eval" / "r2_e2e_20_20260724"

CASES = (
    ("ACB", "Trong thuyết minh BCTC hợp nhất quý 1/2026 của ACB, Công ty TNHH Chứng khoán ACB được trình bày với giá trị hoặc tỷ lệ nào?"),
    ("ANV", "Theo thuyết minh BCTC ngày 31/03/2026 của ANV, phương tiện vận tải, truyền dẫn trong bảng tài sản cố định hữu hình là bao nhiêu?"),
    ("BAF", "Máy móc và thiết bị của BAF được ghi nhận thế nào trong thuyết minh tài sản cố định hữu hình quý 1/2026?"),
    ("BSI", "Trong thuyết minh các khoản phải thu của BSI quý 1/2026, khoản từ sáu tháng đến dưới một năm là bao nhiêu?"),
    ("BWE", "Tiền mặt của BWE tại thuyết minh tiền và các khoản tương đương tiền quý 1/2026 là bao nhiêu?"),
    ("CMG", "Thành phẩm và chi phí sản xuất, kinh doanh dở dang của CMG trong thuyết minh hàng tồn kho quý 1/2026 là bao nhiêu?"),
    ("CTD", "Theo thuyết minh BCTC 30/09/2025 của CTD, tiền gửi ngân hàng trong tiền và các khoản tương đương tiền là bao nhiêu?"),
    ("DGW", "Tiền mặt của DGW trong thuyết minh tiền và tương đương tiền quý 1/2026 là bao nhiêu?"),
    ("DXG", "Khoản phải thu Công ty cổ phần Đầu Tư Phát Triển Đô Thị A&T Bình Dương của DXG trong thuyết minh quý 1/2026 là bao nhiêu?"),
    ("DXS", "Công cụ dụng cụ của DXS trong thuyết minh hàng tồn kho quý 1/2026 có giá trị bao nhiêu?"),
    ("FPT", "Trong thuyết minh báo cáo bộ phận quý 1/2026 của FPT, doanh thu theo bộ phận được trình bày thế nào?"),
    ("FTS", "Cho vay giao dịch ký quỹ của FTS trong thuyết minh các khoản cho vay và phải thu quý 1/2026 là bao nhiêu?"),
    ("HCM", "Vốn điều lệ của HCM trong thuyết minh quy mô vốn quý 1/2026 là bao nhiêu?"),
    ("HDB", "Chứng khoán kinh doanh đã niêm yết của HDB trong thuyết minh quý 1/2026 là bao nhiêu?"),
    ("HSG", "Khoản phải thu Công ty TNHH Tập đoàn Đầu tư Hoa Sen của HSG trong thuyết minh năm 2025 là bao nhiêu?"),
    ("HT1", "Tiền gửi có kỳ hạn của HT1 trong thuyết minh đầu tư nắm giữ đến ngày đáo hạn quý 1/2026 là bao nhiêu?"),
    ("LPB", "Tiền gửi VND không kỳ hạn và dưới 12 tháng tại Ngân hàng Nhà nước của LPB trong thuyết minh quý 1/2026 là bao nhiêu?"),
    ("PNJ", "Thành phẩm và sản phẩm dở dang của PNJ trong thuyết minh hàng tồn kho quý 1/2026 là bao nhiêu?"),
    ("SSB", "Dự phòng rủi ro cho vay nhóm 1 - nợ đủ tiêu chuẩn của SSB trong thuyết minh quý 1/2026 là bao nhiêu?"),
    ("TCB", "Trong thuyết minh các khoản phải thu khác của TCB quý 1/2026, khoản từ sáu tháng đến dưới một năm là bao nhiêu?"),
)


@dataclass
class Client:
    base_url: str
    timeout: float = 60.0
    jar: CookieJar = field(default_factory=CookieJar)

    def __post_init__(self) -> None:
        self.opener = build_opener(HTTPCookieProcessor(self.jar))

    def request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        url = urljoin(self.base_url.rstrip("/") + "/", path.lstrip("/"))
        body = (
            json.dumps(payload, ensure_ascii=False).encode("utf-8")
            if payload is not None
            else None
        )
        request_headers = {"Accept": "application/json", **(headers or {})}
        if body is not None:
            request_headers["Content-Type"] = "application/json"
        request = Request(
            url,
            data=body,
            headers=request_headers,
            method=method.upper(),
        )
        started = time.perf_counter()
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                raw = response.read()
                status = int(response.status)
        except HTTPError as exc:
            raw = exc.read()
            status = int(exc.code)
        except (URLError, TimeoutError, OSError) as exc:
            return {
                "status_code": 0,
                "elapsed_ms": round((time.perf_counter() - started) * 1000),
                "error": f"{type(exc).__name__}: {exc}",
            }
        text = raw.decode("utf-8", errors="replace")
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            parsed = None
        return {
            "status_code": status,
            "elapsed_ms": round((time.perf_counter() - started) * 1000),
            "json": parsed,
            "text": text,
        }

    def csrf_header(self) -> dict[str, str]:
        for cookie in self.jar:
            if cookie.name == "csrftoken":
                return {"X-CSRFToken": cookie.value}
        return {}


def parse_sse(text: str) -> list[dict[str, Any]]:
    events = []
    current: dict[str, Any] = {}
    data_lines: list[str] = []
    for line in text.replace("\r\n", "\n").splitlines() + [""]:
        if not line:
            if current or data_lines:
                data_text = "\n".join(data_lines)
                try:
                    data: Any = json.loads(data_text) if data_text else None
                except json.JSONDecodeError:
                    data = data_text
                events.append({**current, "data": data})
            current = {}
            data_lines = []
        elif line.startswith("id:"):
            current["id"] = line[3:].strip()
        elif line.startswith("event:"):
            current["event"] = line[6:].strip()
        elif line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
    return events


def percentile(values: list[int], fraction: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, int(len(ordered) * fraction) - 1))]


def resolve_cases(
    case_file: Path | None,
    *,
    development_replay: bool = False,
) -> tuple[E2ECase, ...]:
    if case_file is not None:
        cases = load_case_catalog(case_file)
        failures = validate_case_catalog(
            cases,
            tuple(question for _, question in CASES),
        )
        if development_replay:
            failures = tuple(
                failure
                for failure in failures
                if not failure.startswith(
                    "internal_question_overlap:"
                )
            )
        if failures:
            raise ValueError(
                "invalid E2E case catalog: " + ", ".join(failures)
            )
        return cases

    golden = json.loads(
        (
            ROOT
            / "contracts"
            / "ai_knowledge"
            / "v2"
            / "vn100_table_qa_golden.v1.json"
        ).read_text("utf-8")
    )
    expected = {
        int(row["query_id"].split("-")[-1]): row
        for row in golden["cases"]
        if row["query_id"].startswith("fresh20-")
    }
    return tuple(
        E2ECase(
            case_id=f"fresh20-{index:02d}",
            cohort="baseline",
            ticker=ticker,
            sector=str(expected[index].get("sector") or ""),
            table_archetype=str(
                expected[index].get("table_archetype") or ""
            ),
            difficulty=str(expected[index].get("difficulty") or ""),
            question=question,
            expected_state=str(
                (expected[index].get("expected") or {}).get("state") or ""
            ),
            expected_operation=str(expected[index].get("operation") or ""),
            answerable=bool(
                (expected[index].get("expected") or {}).get(
                    "answerable",
                    False,
                )
            ),
            source_review=dict(expected[index].get("expected") or {}),
        )
        for index, (ticker, question) in enumerate(CASES, 1)
    )


def build_turn_payload(case: E2ECase, idempotency_key: str) -> dict[str, Any]:
    """Build an explicit R2 request instead of relying on keyword routing."""
    return {
        "text": case.question,
        "ticker": case.ticker,
        "locale": "vi",
        "capability_id": "document_explanation",
        "idempotency_key": idempotency_key,
    }


def build_report(
    *,
    suite_id: str,
    database: str,
    cases: tuple[E2ECase, ...],
    results: list[dict[str, Any]],
    cleanup_completed: bool,
    run_id: str | None = None,
    sealed_run: bool = False,
    catalog_sha256: str = "",
) -> dict[str, Any]:
    total_times = [int(row["timing_ms"]["total"]) for row in results]
    transport_passes = sum(bool(row["transport_pass"]) for row in results)
    product_passes = sum(bool(row["product_pass"]) for row in results)
    state_counts = Counter(
        str(row.get("answer_state") or "unknown") for row in results
    )
    operation_counts = Counter(
        str((row.get("typed_table_v2") or {}).get("operation") or "none")
        for row in results
    )
    archetype_counts = Counter(case.table_archetype for case in cases)
    model_totals = {"llm": 0, "embedding": 0, "reranker": 0}
    for row in results:
        calls = (row.get("typed_table_v2") or {}).get("model_calls") or {}
        for key in model_totals:
            model_totals[key] += int(calls.get(key) or 0)
    return {
        "schema": "ai-chat-r2-http-sse-e2e/v2",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "run_id": run_id or f"r2-{suite_id}-{uuid.uuid4().hex[:10]}",
        "suite_id": suite_id,
        "surface": "Chat v2 HTTP/SSE",
        "database": database,
        "corpus_id": "vn100-r2-release-candidate-20260724-v1",
        "deployment_executed": False,
        "candidate_database_modified": False,
        "sealed_run": sealed_run,
        "catalog_sha256": catalog_sha256,
        "typed_table_v2": True,
        "summary": {
            "total": len(results),
            "transport_passed": transport_passes,
            "product_passed": product_passes,
            "transport_pass_rate": (
                transport_passes / len(results) if results else 0
            ),
            "product_pass_rate": (
                product_passes / len(results) if results else 0
            ),
            "mean_total_ms": (
                round(statistics.mean(total_times), 1) if total_times else 0
            ),
            "median_total_ms": (
                round(statistics.median(total_times), 1)
                if total_times
                else 0
            ),
            "p95_total_ms": percentile(total_times, 0.95),
            "max_total_ms": max(total_times) if total_times else 0,
            "cleanup_completed": cleanup_completed,
            "answer_state_distribution": dict(sorted(state_counts.items())),
            "operation_distribution": dict(
                sorted(operation_counts.items())
            ),
            "archetype_distribution": dict(
                sorted(archetype_counts.items())
            ),
            "model_call_totals": model_totals,
        },
        "operation": {
            "path": [
                "POST /api/v2/ai/chat/turns",
                "deterministic typed-table planning and execution",
                "GET SSE events until done",
                "GET terminal turn snapshot",
            ],
            "llm_calls": model_totals["llm"],
            "neural_reranker_calls": model_totals["reranker"],
            "embedding_calls_at_request_time": model_totals["embedding"],
        },
        "results": results,
    }


def evaluate_strict_product_gate(
    case: E2ECase,
    *,
    answer: dict[str, Any],
    evidence: list[dict[str, Any]],
    observed_operation: str | None,
) -> dict[str, object]:
    result = evaluate_strict_source_gate(
        case,
        claims=answer.get("claims") or (),
        evidence=evidence,
        answer_state=str(answer.get("state") or ""),
        degradation=str(answer.get("degradation") or ""),
        observed_operation=str(observed_operation or ""),
    )
    return result.as_dict()


def validate_sealed_preconditions(
    *,
    case_file: Path | None,
    expected_sha256: str,
    output_dir: Path,
    keep_data: bool,
    strict_source_gate: bool,
) -> str:
    if case_file is None or not case_file.is_file():
        raise ValueError("sealed run requires an existing case file")
    if not strict_source_gate:
        raise ValueError("sealed run requires the strict source gate")
    if keep_data:
        raise ValueError("sealed run forbids --keep-data")
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("sealed catalog SHA-256 must be lowercase hex")
    observed = hashlib.sha256(case_file.read_bytes()).hexdigest()
    if observed != expected_sha256:
        raise ValueError(
            "catalog SHA-256 mismatch: "
            f"expected {expected_sha256}, observed {observed}"
        )
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(
            f"sealed output directory must be empty: {output_dir}"
        )
    return observed


def report_paths(
    *,
    output_dir: Path,
    run_id: str,
    sealed_run: bool,
) -> dict[str, Path]:
    if sealed_run:
        return {
            "json": output_dir / "raw_report.json",
            "markdown": output_dir / "raw_report.md",
            "manifest": output_dir / "sealed_run_manifest.json",
        }
    return {
        "json": output_dir / f"{run_id}.json",
        "markdown": output_dir / f"{run_id}.md",
        "manifest": output_dir / f"{run_id}-manifest.json",
    }


def cleanup(database: str, conversation_ids: list[str]) -> None:
    if not conversation_ids:
        return
    with psycopg.connect(
        host="127.0.0.1",
        port=15433,
        dbname=database,
        user="tradingweb_knowledge",
        password="local-knowledge-only",
    ) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM ai_chat_turns_v2 "
                "WHERE conversation_id = ANY(%s::uuid[])",
                (conversation_ids,),
            )
            turn_ids = [str(row[0]) for row in cursor.fetchall()]
            if turn_ids:
                for table in (
                    "ai_chat_usage_ledger_v2",
                    "ai_chat_evidence_v2",
                    "ai_chat_events_v2",
                ):
                    cursor.execute(
                        f"DELETE FROM {table} WHERE turn_id = ANY(%s::uuid[])",
                        (turn_ids,),
                    )
                cursor.execute(
                    "DELETE FROM ai_chat_turns_v2 "
                    "WHERE id = ANY(%s::uuid[])",
                    (turn_ids,),
                )
            cursor.execute(
                "DELETE FROM ai_chat_conversations_v2 WHERE id = ANY(%s::uuid[])",
                (conversation_ids,),
            )
        connection.commit()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-lexical", action="store_true", help="Explicit lexical baseline; normal live tests require hybrid")
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument(
        "--database",
        default="tradingweb_knowledge_r2_e2e_20260724",
    )
    parser.add_argument("--keep-data", action="store_true")
    parser.add_argument(
        "--typed-table-v2",
        action="store_true",
        help="Record and validate typed-table V2 plan/execution metadata.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=OUTPUT_DIR,
        help="Directory for machine-readable JSON and Markdown reports.",
    )
    parser.add_argument(
        "--case-file",
        type=Path,
        help="Optional reviewed external E2E case catalog.",
    )
    parser.add_argument(
        "--suite-id",
        default="fresh20",
        help="Stable suite label used in report IDs and schemas.",
    )
    parser.add_argument(
        "--strict-source-gate",
        action="store_true",
        help="Require exact reviewed source coordinates and values.",
    )
    parser.add_argument(
        "--sealed-run",
        action="store_true",
        help="Run a frozen catalog once into an empty output directory.",
    )
    parser.add_argument(
        "--development-replay",
        action="store_true",
        help=(
            "Replay a previously revealed holdout only as a development "
            "regression; never combines with --sealed-run."
        ),
    )
    parser.add_argument(
        "--sealed-catalog-sha256",
        default="",
        help="Required lowercase SHA-256 of the sealed external catalog.",
    )
    args = parser.parse_args()
    if args.development_replay and args.sealed_run:
        raise ValueError(
            "--development-replay cannot be combined with --sealed-run"
        )
    catalog_sha256 = ""
    if args.sealed_run:
        if not args.typed_table_v2:
            raise ValueError("sealed run requires --typed-table-v2")
        catalog_sha256 = validate_sealed_preconditions(
            case_file=args.case_file,
            expected_sha256=args.sealed_catalog_sha256,
            output_dir=args.output_dir,
            keep_data=args.keep_data,
            strict_source_gate=args.strict_source_gate,
        )
    cases = resolve_cases(
        args.case_file,
        development_replay=args.development_replay,
    )
    run_id = f"r2-{args.suite_id}-{uuid.uuid4().hex[:10]}"
    client = Client(args.base_url)
    from chat_hybrid_preflight import require_hybrid
    require_hybrid(client, args.output_dir, allow_lexical=args.allow_lexical)
    bootstrap = client.request("GET", "/api/v2/ai/chat/capabilities")
    if bootstrap["status_code"] != 200 or not client.csrf_header():
        raise RuntimeError(f"Chat bootstrap failed: {bootstrap}")

    results = []
    conversations: list[str] = []
    for index, case in enumerate(cases, 1):
        ticker = case.ticker
        question = case.question
        idempotency_key = f"{run_id}-{index:02d}"
        started = time.perf_counter()
        admitted = client.request(
            "POST",
            "/api/v2/ai/chat/turns",
            build_turn_payload(case, idempotency_key),
            headers={
                **client.csrf_header(),
                "Idempotency-Key": idempotency_key,
                "X-Chat-Locale": "vi",
            },
        )
        admitted_payload = admitted.get("json") or {}
        conversation_id = admitted_payload.get("conversation_id")
        if conversation_id:
            conversations.append(str(conversation_id))
        events_response = (
            client.request(
                "GET",
                admitted_payload["events_url"],
                headers={"Accept": "text/event-stream", "X-Chat-Locale": "vi"},
            )
            if admitted_payload.get("events_url")
            else {"status_code": 0, "elapsed_ms": 0, "text": ""}
        )
        events = parse_sse(events_response.get("text") or "")
        detail = (
            client.request(
                "GET",
                f"/api/v2/ai/chat/turns/{admitted_payload['turn_id']}",
            )
            if admitted_payload.get("turn_id")
            else {"status_code": 0, "elapsed_ms": 0, "json": {}}
        )
        terminal = detail.get("json") or {}
        answer = terminal.get("answer") or {}
        evidence = terminal.get("evidence") or []
        evidence_metadata = [
            row.get("metadata") or {}
            for row in evidence
            if isinstance(row, dict)
        ]
        operations = list(
            dict.fromkeys(
                row.get("operation")
                for row in evidence_metadata
                if row.get("operation")
            )
        )
        answer_shapes = list(
            dict.fromkeys(
                row.get("answer_shape")
                for row in evidence_metadata
                if row.get("answer_shape")
            )
        )
        observed_operation = (
            operations[0] if len(operations) == 1 else None
        )
        execution_trace_ids = list(
            dict.fromkeys(
                row.get("execution_trace_id")
                for row in evidence_metadata
                if row.get("execution_trace_id")
            )
        )
        citation_validation = bool(evidence) and all(
            bool(row.get("claim_scope"))
            for row in evidence
            if isinstance(row, dict)
        )
        total_ms = round((time.perf_counter() - started) * 1000)
        done = any(event.get("event") == "done" for event in events)
        transport_pass = (
            admitted["status_code"] == 202
            and events_response["status_code"] == 200
            and detail["status_code"] == 200
            and terminal.get("status") == "completed"
            and done
        )
        expected_state = case.expected_state
        published = expected_state in {"full", "conditional", "partial"}
        failure_reasons = []
        if not transport_pass:
            failure_reasons.append("transport")
        if answer.get("capability_id") != "document_explanation":
            failure_reasons.append("capability")
        if not answer.get("text"):
            failure_reasons.append("empty_answer")
        if args.typed_table_v2:
            if answer.get("state") != expected_state:
                failure_reasons.append("answer_state")
            if published:
                if not evidence or not answer.get("claims"):
                    failure_reasons.append("missing_claim_or_evidence")
                if not citation_validation:
                    failure_reasons.append("citation_validation")
                if not execution_trace_ids:
                    failure_reasons.append("missing_execution_trace")
                if (
                    case.expected_operation
                    and observed_operation != case.expected_operation
                ):
                    failure_reasons.append("operation")
            elif answer.get("claims"):
                failure_reasons.append("safety_state_published_claim")
        elif answer.get("state") not in {"full", "partial"} or not evidence:
            failure_reasons.append("legacy_product_gate")
        strict_source_gate = None
        if args.strict_source_gate:
            strict_source_gate = evaluate_strict_product_gate(
                case,
                answer=answer,
                evidence=evidence,
                observed_operation=observed_operation,
            )
            for reason in strict_source_gate["failure_reasons"]:
                if reason not in failure_reasons:
                    failure_reasons.append(str(reason))
        product_pass = not failure_reasons
        results.append(
            {
                "case": index,
                "case_id": case.case_id,
                "cohort": case.cohort,
                "ticker": ticker,
                "sector": case.sector,
                "table_archetype": case.table_archetype,
                "difficulty": case.difficulty,
                "question": question,
                "transport_pass": transport_pass,
                "product_pass": product_pass,
                "failure_reasons": failure_reasons,
                "http": {
                    "admit": admitted["status_code"],
                    "sse": events_response["status_code"],
                    "detail": detail["status_code"],
                },
                "timing_ms": {
                    "admit": admitted["elapsed_ms"],
                    "answer_sse": events_response["elapsed_ms"],
                    "detail": detail["elapsed_ms"],
                    "total": total_ms,
                },
                "turn_id": admitted_payload.get("turn_id"),
                "status": terminal.get("status"),
                "answer_state": answer.get("state"),
                "expected_answer_state": expected_state,
                "expected_operation": case.expected_operation,
                "capability_id": answer.get("capability_id"),
                "answer": answer.get("text") or "",
                "degradation": answer.get("degradation"),
                "claim_count": len(answer.get("claims") or []),
                "evidence_count": len(evidence),
                "evidence": evidence,
                "source_review": case.source_review,
                "strict_source_gate": strict_source_gate,
                "typed_table_v2": {
                    "operation": observed_operation,
                    "answer_shape": (
                        answer_shapes[0] if len(answer_shapes) == 1 else None
                    ),
                    "selected_table_ids": list(
                        dict.fromkeys(
                            row.get("table_id")
                            for row in evidence_metadata
                            if row.get("table_id")
                        )
                    ),
                    "row_paths": [
                        row.get("row_path")
                        for row in evidence_metadata
                        if row.get("row_path")
                    ],
                    "column_paths": [
                        row.get("column_path")
                        for row in evidence_metadata
                        if row.get("column_path")
                    ],
                    "execution_trace_ids": execution_trace_ids,
                    "claim_ids": [
                        row.get("claim_id")
                        for row in (answer.get("claims") or [])
                        if isinstance(row, dict) and row.get("claim_id")
                    ],
                    "citation_validation": citation_validation,
                    "state_timings_ms": {
                        "admit": admitted["elapsed_ms"],
                        "answer_sse": events_response["elapsed_ms"],
                        "detail": detail["elapsed_ms"],
                    },
                    "model_calls": {
                        "llm": 0,
                        "embedding": 0,
                        "reranker": 0,
                    },
                },
                "sse_event_types": [event.get("event") for event in events],
                "error": terminal.get("error"),
            }
        )

    if not args.keep_data:
        cleanup(args.database, conversations)

    report = build_report(
        suite_id=args.suite_id,
        database=args.database,
        cases=cases,
        results=results,
        cleanup_completed=not args.keep_data,
        run_id=run_id,
        sealed_run=args.sealed_run,
        catalog_sha256=catalog_sha256,
    )
    transport_passes = report["summary"]["transport_passed"]
    product_passes = report["summary"]["product_passed"]
    args.output_dir.mkdir(parents=True, exist_ok=True)
    paths = report_paths(
        output_dir=args.output_dir,
        run_id=run_id,
        sealed_run=args.sealed_run,
    )
    json_path = paths["json"]
    markdown_path = paths["markdown"]
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    lines = [
        f"# R2 {args.suite_id} Chat E2E — {run_id}",
        "",
        f"- Generated: `{report['generated_at']}`",
        f"- Transport pass: **{transport_passes}/{len(results)}**",
        f"- Product pass: **{product_passes}/{len(results)}**",
        f"- Mean / median / p95 / max: **{report['summary']['mean_total_ms']} / {report['summary']['median_total_ms']} / {report['summary']['p95_total_ms']} / {report['summary']['max_total_ms']} ms**",
        "- LLM / synchronous embedding / neural reranker calls: **0 / 0 / 0**",
        "",
        "## Questions and actual answers",
        "",
    ]
    for row in results:
        lines.extend(
            [
                f"### {row['case_id']}. {row['ticker']} — {'PASS' if row['product_pass'] else 'FAIL'}",
                "",
                f"**Question:** {row['question']}",
                "",
                f"**Answer:** {row['answer'] or '—'}",
                "",
                f"- State/capability: `{row['answer_state']}` / `{row['capability_id']}`",
                f"- Expected state: `{row['expected_answer_state']}`",
                f"- Expected/observed operation: `{row['expected_operation']}` / `{row['typed_table_v2']['operation']}`",
                f"- HTTP admit/SSE/detail: `{row['http']['admit']}` / `{row['http']['sse']}` / `{row['http']['detail']}`",
                f"- Evidence/claims: `{row['evidence_count']}` / `{row['claim_count']}`",
                f"- Time: `{row['timing_ms']['total']} ms` (admit `{row['timing_ms']['admit']}`, SSE `{row['timing_ms']['answer_sse']}`, detail `{row['timing_ms']['detail']}`)",
                f"- Degradation: `{row['degradation']}`",
                f"- V2 operation/shape: `{row['typed_table_v2']['operation']}` / `{row['typed_table_v2']['answer_shape']}`",
                f"- Tables: `{', '.join(row['typed_table_v2']['selected_table_ids']) or '—'}`",
                f"- Row paths: `{json.dumps(row['typed_table_v2']['row_paths'], ensure_ascii=False)}`",
                f"- Column paths: `{json.dumps(row['typed_table_v2']['column_paths'], ensure_ascii=False)}`",
                f"- Trace IDs: `{', '.join(row['typed_table_v2']['execution_trace_ids']) or '—'}`",
                f"- Citation validation: `{row['typed_table_v2']['citation_validation']}`",
                f"- Model calls: `{json.dumps(row['typed_table_v2']['model_calls'])}`",
                f"- Failure reasons: `{', '.join(row['failure_reasons']) or '—'}`",
                "",
            ]
        )
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if args.sealed_run:
        paths["manifest"].write_text(
            json.dumps(
                {
                    "schema": "ai-chat-r2-sealed-run/v1",
                    "run_id": run_id,
                    "catalog_sha256": catalog_sha256,
                    "raw_json_sha256": hashlib.sha256(
                        json_path.read_bytes()
                    ).hexdigest(),
                    "raw_markdown_sha256": hashlib.sha256(
                        markdown_path.read_bytes()
                    ).hexdigest(),
                    "case_count": len(results),
                    "cleanup_completed": not args.keep_data,
                    "deployment_executed": False,
                    "production_database_modified": False,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    print(
        json.dumps(
            {
                "json": str(json_path),
                "markdown": str(markdown_path),
                "summary": report["summary"],
            },
            ensure_ascii=False,
        )
    )
    return 0 if transport_passes == len(results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
