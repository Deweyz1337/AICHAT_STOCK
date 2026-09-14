#!/usr/bin/env python3
"""Run a natural-language finance question catalog against Chat API v2."""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import HTTPCookieProcessor, Request, build_opener


REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from clawdata.financial_facts import resolve_metric_keys  # noqa: E402


@dataclass
class HttpClient:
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
            request_headers["Content-Type"] = "application/json; charset=utf-8"
        started = time.perf_counter()
        try:
            with self.opener.open(
                Request(url, data=body, headers=request_headers, method=method),
                timeout=self.timeout,
            ) as response:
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
            parsed = json.loads(text) if text else None
        except json.JSONDecodeError:
            parsed = None
        return {
            "status_code": status,
            "elapsed_ms": round((time.perf_counter() - started) * 1000),
            "json": parsed,
            "text": text[:20000],
        }

    def csrf_header(self) -> dict[str, str]:
        for cookie in self.jar:
            if cookie.name == "csrftoken":
                return {"X-CSRFToken": cookie.value}
        return {}


def parse_catalog(path: Path) -> tuple[list[tuple[int, str]], list[str]]:
    numbered: list[tuple[int, str]] = []
    variants: list[str] = []
    in_variants = False
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        match = re.match(r"^(\d+)\.\s+(.*)$", line)
        if match:
            numbered.append((int(match.group(1)), match.group(2).strip()))
            continue
        if line.startswith("Để test kỹ hơn"):
            in_variants = True
            continue
        if in_variants and line.startswith("-"):
            value = line[1:].strip().strip("“”\"")
            if value:
                variants.append(value)
    return numbered, variants


def materialize(text: str, *, ticker: str, year: str, ensure_ticker: bool) -> str:
    value = text.replace("[Doanh nghiệp]", ticker).replace("[Năm]", year)
    if ensure_ticker and re.search(rf"(?<!\w){re.escape(ticker)}(?!\w)", value, re.I) is None:
        value = f"Với {ticker}, {value[0].lower() + value[1:]}"
    return value


def run_turn(
    client: HttpClient,
    text: str,
    *,
    conversation_id: str | None = None,
) -> dict[str, Any]:
    key = "catalog-" + uuid.uuid4().hex
    payload: dict[str, Any] = {"text": text, "idempotency_key": key}
    if conversation_id:
        payload["conversation_id"] = conversation_id
    admitted = client.request(
        "POST",
        "/api/v2/ai/chat/turns",
        payload,
        headers={**client.csrf_header(), "Idempotency-Key": key},
    )
    admitted_json = admitted.get("json") or {}
    turn_id = admitted_json.get("turn_id")
    if not turn_id:
        return {"admission": admitted, "status": "transport_error"}
    events_url = admitted_json.get("events_url") or f"/api/v2/ai/chat/turns/{turn_id}/events"
    events = client.request("GET", events_url)
    snapshot_response = client.request("GET", f"/api/v2/ai/chat/turns/{turn_id}")
    snapshot = snapshot_response.get("json") or {}
    answer = snapshot.get("answer") or {}
    evidence = snapshot.get("evidence") or []
    state = answer.get("state")
    full_like = state in {"full", "conditional", "partial"}
    safety_ok = not full_like or bool(evidence)
    answer_text = str(answer.get("text") or "")
    unnecessary_ticker_clarification = bool(
        re.search(r"cần (?:thêm )?mã cổ phiếu", answer_text, re.I)
    )
    return {
        "turn_id": turn_id,
        "conversation_id": snapshot.get("conversation_id") or admitted_json.get("conversation_id"),
        "status": snapshot.get("status"),
        "capability_id": snapshot.get("capability_id"),
        "answer_state": state,
        "degradation": answer.get("degradation"),
        "answer_text": answer_text,
        "claims": answer.get("claims") or [],
        "evidence": evidence,
        "routing": answer.get("routing") or {},
        "error": snapshot.get("error"),
        "elapsed_ms": admitted.get("elapsed_ms", 0)
        + events.get("elapsed_ms", 0)
        + snapshot_response.get("elapsed_ms", 0),
        "checks": {
            "transport_completed": snapshot.get("status") == "completed",
            "evidence_bound_if_answered": safety_ok,
            "no_unnecessary_ticker_clarification": not unnecessary_ticker_clarification,
            "requires_manual_financial_truth_review": full_like,
        },
    }


def category(number: int) -> str:
    if number <= 20:
        return "balance_sheet"
    if number <= 40:
        return "income_statement"
    if number <= 50:
        return "cash_flow"
    if number <= 60:
        return "derived_analysis"
    if number <= 75:
        return "company_governance"
    if number <= 85:
        return "market_valuation"
    if number <= 95:
        return "research_risk"
    return "provenance_followup"


NON_FINANCIAL_TICKERS = (
    "HPG", "VNM", "FRT", "GAS", "GMD", "DCM", "KDH", "MWG",
    "ANV", "PNJ", "PVD", "REE", "SAB", "VHC", "VIC",
)


def ticker_for_case(number: int, ticker_pool: tuple[str, ...]) -> str:
    # Balance-sheet/income/cash-flow templates assume a normal corporate form;
    # avoid grading bank/insurer statements against an incompatible template.
    if number <= 60:
        eligible = tuple(ticker for ticker in ticker_pool if ticker in NON_FINANCIAL_TICKERS)
        if not eligible:
            eligible = ticker_pool
    else:
        eligible = ticker_pool
    return eligible[(number - 1) % len(eligible)]


def add_local_registry_diagnostics(row: dict[str, Any]) -> None:
    """Explain generic R1 failures without conflating ticker and metric parsing."""
    text = str(row.get("input") or "")
    ticker = str(row.get("ticker") or "")
    answer_text = str(row.get("result", {}).get("answer_text") or "")
    degradation = str(row.get("result", {}).get("degradation") or "")
    metric_keys, unknown_metrics = resolve_metric_keys(None, user_message=text)
    generic_clarification = "Tôi cần mã cổ phiếu và chỉ tiêu cụ thể" in answer_text
    metric_registry_miss = degradation == "unknown_metric" or (
        generic_clarification and not metric_keys
    )
    ticker_present = bool(
        ticker and re.search(rf"(?<!\w){re.escape(ticker)}(?!\w)", text, re.I)
    )
    row["diagnostics"] = {
        "expected_ticker_present_in_input": ticker_present,
        "local_metric_registry_keys": metric_keys,
        "local_metric_registry_unknown": unknown_metrics,
        "generic_entity_or_metric_clarification": generic_clarification,
        "generic_clarification_despite_ticker": generic_clarification and ticker_present,
        "generic_clarification_with_metric_registry_miss": metric_registry_miss,
        "typed_missing_entity": degradation == "missing_entity",
        "typed_unknown_metric": degradation == "unknown_metric",
        "context_followup": row.get("context") is not None,
    }


def markdown_report(payload: dict[str, Any]) -> str:
    summary = payload["summary"]
    lines = [
        "# AI chat finance catalog test",
        "",
        f"- Run: `{payload['run_id']}`",
        f"- Tickers: `{', '.join(payload['ticker_pool'])}`",
        f"- Year: `{payload['year']}`",
        f"- Cases: {summary['case_count']}",
        f"- Completed: {summary['completed_count']}",
        f"- Evidence-bound: {summary['evidence_bound_count']}/{summary['case_count']}",
        f"- Generic entity/metric clarifications: {summary['generic_clarification_count']}",
        f"- Generic clarification although ticker was present: {summary['generic_clarification_despite_ticker_count']}",
        f"- Generic clarification with local metric-registry miss: {summary['generic_clarification_metric_miss_count']}",
        f"- Typed missing-entity results: {summary['typed_missing_entity_count']}",
        f"- Typed unknown-metric results: {summary['typed_unknown_metric_count']}",
        f"- States: `{json.dumps(summary['states'], ensure_ascii=False)}`",
        f"- Capabilities: `{json.dumps(summary['capabilities'], ensure_ascii=False)}`",
        "",
        "## Results",
        "",
        "| ID | Category | Capability | State | Evidence | Result |",
        "|---:|---|---|---|---:|---|",
    ]
    for row in payload["cases"]:
        checks = row["result"].get("checks") or {}
        passed = all(
            checks.get(key, False)
            for key in (
                "transport_completed",
                "evidence_bound_if_answered",
                "no_unnecessary_ticker_clarification",
            )
        )
        lines.append(
            f"| {row['case_id']} | {row['category']} | "
            f"{row['result'].get('capability_id')} | {row['result'].get('answer_state')} | "
            f"{len(row['result'].get('evidence') or [])} | {'PASS' if passed else 'FAIL'} |"
        )
    lines.extend(
        (
            "",
            "## Important",
            "",
            "PASS only covers transport, evidence binding, and entity handling. Numeric correctness, period, unit, consolidation scope, audit status, and business interpretation still require comparison with source documents.",
            "",
        )
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-lexical", action="store_true", help="Explicit lexical baseline; normal live tests require hybrid")
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument(
        "--tickers",
        default=(
            "HPG,VNM,FRT,GAS,GMD,DCM,KDH,MWG,ANV,PNJ,PVD,REE,SAB,VHC,VIC,"
            "CTG,VCB,MBB,BVH,HCM"
        ),
        help="Comma-separated published ticker pool",
    )
    parser.add_argument("--year", default="2025")
    parser.add_argument(
        "--case-numbers",
        help="Optional comma-separated numbered cases to rerun",
    )
    parser.add_argument(
        "--delay-sec",
        type=float,
        default=2.5,
        help="Delay between LLM-backed turns to stay below provider burst limits",
    )
    parser.add_argument("--output-dir", type=Path, default=Path("output/ai_chat_eval"))
    args = parser.parse_args()

    numbered, variants = parse_catalog(args.catalog)
    if len(numbered) != 100:
        raise SystemExit(f"expected 100 numbered questions, found {len(numbered)}")
    if args.case_numbers:
        try:
            requested = {
                int(value.strip())
                for value in args.case_numbers.split(",")
                if value.strip()
            }
        except ValueError as exc:
            raise SystemExit("--case-numbers must contain integers") from exc
        available = {number for number, _template in numbered}
        missing = requested - available
        if not requested or missing:
            raise SystemExit(f"invalid --case-numbers; missing={sorted(missing)}")
        numbered = [item for item in numbered if item[0] in requested]
        variants = []
    ticker_pool = tuple(
        dict.fromkeys(
            ticker.strip().upper()
            for ticker in args.tickers.split(",")
            if ticker.strip()
        )
    )
    if not ticker_pool:
        raise SystemExit("ticker pool must not be empty")
    client = HttpClient(args.base_url)
    from chat_hybrid_preflight import require_hybrid
    require_hybrid(client, args.output_dir, allow_lexical=args.allow_lexical)
    bootstrap = client.request("GET", "/api/v2/ai/chat/capabilities")
    if bootstrap.get("status_code") != 200 or not client.csrf_header():
        raise SystemExit(f"chat bootstrap failed: {bootstrap}")

    run_id = datetime.now().strftime("%Y%m%dT%H%M%S")
    results: list[dict[str, Any]] = []
    for position, (number, template) in enumerate(numbered, 1):
        ticker = ticker_for_case(number, ticker_pool)
        if number >= 96:
            # Provenance follow-ups must start from a claim that is known to
            # be answerable in the active local R1 projection.  A random
            # ticker/borrowings seed confounds conversation-memory coverage
            # with provider coverage and makes every follow-up meaningless.
            ticker = "FPT" if "FPT" in ticker_pool else ticker_pool[0]
            contextual_seed = materialize(
                "Lợi nhuận sau thuế của [Doanh nghiệp] quý gần nhất là bao nhiêu?",
                ticker=ticker,
                year=args.year,
                ensure_ticker=True,
            )
            seed = run_turn(client, contextual_seed)
            if args.delay_sec > 0:
                time.sleep(args.delay_sec)
            conversation_id = seed.get("conversation_id")
            text = materialize(
                template,
                ticker=ticker,
                year=args.year,
                ensure_ticker=False,
            )
            result = run_turn(client, text, conversation_id=conversation_id)
            context = {"seed_text": contextual_seed, "seed_result": seed}
        else:
            text = materialize(
                template,
                ticker=ticker,
                year=args.year,
                ensure_ticker=True,
            )
            result = run_turn(client, text)
            context = None
        results.append(
            {
                "case_id": str(number),
                "ticker": ticker,
                "category": category(number),
                "template": template,
                "input": text,
                "context": context,
                "result": result,
            }
        )
        if position % 10 == 0 or position == len(numbered):
            planner_statuses = Counter(
                str(row["result"].get("routing", {}).get("semantic_planner", {}).get("status"))
                for row in results
            )
            print(json.dumps({
                "progress": f"{position}/{len(numbered)}",
                "completed": sum(
                    row["result"].get("checks", {}).get("transport_completed", False)
                    for row in results
                ),
                "semantic_planner_statuses": dict(planner_statuses),
            }, ensure_ascii=False), flush=True)
        if args.delay_sec > 0:
            time.sleep(args.delay_sec)
    for index, template in enumerate(variants, start=1):
        # Keep the entity fixed only for the four paraphrases: this subgroup
        # measures wording consistency, so changing the company would confound it.
        ticker = "HPG" if "HPG" in ticker_pool else ticker_pool[0]
        text = materialize(
            template,
            ticker=ticker,
            year=args.year,
            ensure_ticker=True,
        )
        results.append(
            {
                "case_id": f"V{index}",
                "ticker": ticker,
                "category": "paraphrase_consistency",
                "template": template,
                "input": text,
                "context": None,
                "result": run_turn(client, text),
            }
        )
        if args.delay_sec > 0:
            time.sleep(args.delay_sec)

    for row in results:
        add_local_registry_diagnostics(row)

    states = Counter(str(row["result"].get("answer_state")) for row in results)
    capabilities = Counter(str(row["result"].get("capability_id")) for row in results)
    summary = {
        "case_count": len(results),
        "completed_count": sum(
            row["result"].get("checks", {}).get("transport_completed", False)
            for row in results
        ),
        "evidence_bound_count": sum(
            row["result"].get("checks", {}).get("evidence_bound_if_answered", False)
            for row in results
        ),
        "generic_clarification_count": sum(
            row["diagnostics"]["generic_entity_or_metric_clarification"]
            for row in results
        ),
        "generic_clarification_despite_ticker_count": sum(
            row["diagnostics"]["generic_clarification_despite_ticker"]
            for row in results
        ),
        "generic_clarification_metric_miss_count": sum(
            row["diagnostics"]["generic_clarification_with_metric_registry_miss"]
            for row in results
        ),
        "typed_missing_entity_count": sum(
            row["diagnostics"]["typed_missing_entity"] for row in results
        ),
        "typed_unknown_metric_count": sum(
            row["diagnostics"]["typed_unknown_metric"] for row in results
        ),
        "states": dict(states),
        "capabilities": dict(capabilities),
    }
    payload = {
        "schema": "ai-chat-finance-catalog-eval/v1",
        "run_id": run_id,
        "base_url": args.base_url,
        "ticker_pool": list(ticker_pool),
        "year": args.year,
        "source_catalog": str(args.catalog),
        "summary": summary,
        "cases": results,
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.output_dir / f"finance_catalog_{run_id}.json"
    md_path = args.output_dir / f"finance_catalog_{run_id}.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(markdown_report(payload), encoding="utf-8")
    print(json.dumps({"json": str(json_path), "markdown": str(md_path), **summary}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
