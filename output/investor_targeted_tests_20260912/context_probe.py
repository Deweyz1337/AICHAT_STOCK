"""Offline context ablation. No DB, network, LLM, or production-file changes.

A/B execute the current repository method extracted via AST, with a fake queryset.
C is an oracle-assisted state transport prototype; it is NOT a parser evaluation.
"""
from __future__ import annotations

import ast
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
SOURCE = ROOT / "backend/ai_chat/infrastructure/repository.py"
D2 = ROOT / "output/investor_precision_50_20260912"
sys.path.insert(0, str(ROOT / "backend"))


class Query:
    def __init__(self, rows):
        self.rows = rows

    def filter(self, **kwargs):
        def matches(row):
            for key, value in kwargs.items():
                if key.endswith("__lt"):
                    if not getattr(row, key[:-4]) < value:
                        return False
                elif getattr(row, key) != value:
                    return False
            return True
        return Query([r for r in self.rows if matches(r)])

    def exclude(self, **kwargs):
        return Query([r for r in self.rows if not all(getattr(r, k) == v for k, v in kwargs.items())])

    def prefetch_related(self, *args):
        return self

    def order_by(self, key):
        return Query(sorted(self.rows, key=lambda r: getattr(r, key.lstrip("-")), reverse=key.startswith("-")))

    def __getitem__(self, key):
        return self.rows[key]


MODEL = SimpleNamespace(Status=SimpleNamespace(COMPLETED="completed"), objects=Query([]))


def load_method(drop_state_filter=False):
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "ChatTurnRepository")
    method = deepcopy(next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "conversation_context"))
    if drop_state_filter:
        loop = next(n for n in ast.walk(method) if isinstance(n, ast.For) and isinstance(n.target, ast.Name) and n.target.id == "item")
        removed = [n for n in loop.body if isinstance(n, ast.If) and "answer_state" in ast.unparse(n.test)]
        assert len(removed) == 1
        loop.body = [n for n in loop.body if n not in removed]
    module = ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[]))
    namespace = {"ChatTurn": MODEL}
    exec(compile(module, str(SOURCE), "exec"), namespace)
    return namespace["conversation_context"]


CURRENT = load_method()
FILTER_ONLY = load_method(True)


def intent_context_prototype(turn):
    """Only query intent is eligible; answer claims are never a source of slots."""
    previous = (MODEL.objects.filter(conversation_id=turn.conversation_id,
        tenant_key=turn.tenant_key, principal_id=turn.principal_id, status="completed")
        .exclude(id=turn.id).filter(created_at__lt=turn.created_at)
        .prefetch_related("evidence").order_by("-created_at")[:8])
    for item in previous:
        intent = (item.request_payload or {}).get("intent_context")
        if isinstance(intent, dict) and intent:
            return {"ticker": intent.get("entity"), "intent_context": deepcopy(intent),
                    "source_turn_id": item.id}
    return {}


def row(qid, number):
    saved = json.loads((D2 / f"{qid}.json").read_text(encoding="utf-8"))
    snapshot = saved["snapshot"]["body"]
    # get_or_create writes these fields, before resolving any ticker from text.
    payload = {k: saved["request"].get(k) for k in ("capability_id", "ticker", "known_as_of", "locale")}
    receipts = [SimpleNamespace(**receipt, accepted=True) for receipt in snapshot["evidence"]]
    return SimpleNamespace(id=snapshot["turn_id"], qid=qid, input_text=saved["question"],
        conversation_id=snapshot["conversation_id"], tenant_key="offline", principal_id="offline",
        status=snapshot["status"], created_at=number, request_payload=payload,
        capability=snapshot["capability_id"], answer_payload=snapshot["answer"],
        evidence=SimpleNamespace(all=lambda: receipts))


Q3 = {"kind": "duration", "start": "2025-07-01", "end": "2025-09-30", "basis": "standalone_quarter"}
YTD9 = {"kind": "duration", "start": "2025-01-01", "end": "2025-09-30", "basis": "year_to_date"}
BAL = {"kind": "instant", "end": "2025-12-31"}
# Manually adjudicated solely from the user's exact questions. This oracle is
# explicit because storing correct state is a different issue from extracting it.
INTENTS = {
    "Q41": {"entity": "DGW", "metric": "net_revenue", "period": Q3, "scope": "consolidated"},
    "Q42": {"entity": "DGW", "metric": "net_revenue", "period": YTD9, "scope": "consolidated"},
    "Q43": {"entity": "PNJ", "metric": "net_revenue", "period": YTD9, "scope": "consolidated"},
    "Q44": {"entity": "PNJ", "metric": "net_revenue", "period": YTD9, "scope": "standalone"},
    "Q45": {"entity": "PNJ", "metric": "net_revenue", "period": YTD9, "scope": "standalone", "presentation": {"display_unit": "million_VND", "show_original_value_and_unit": True}},
    "Q48_1": {"entity": "VCB", "metric": "total_assets", "period": BAL, "scope": "consolidated"},
    "Q48_2": {"entity": "BID", "metric": "total_assets", "period": BAL, "scope": "consolidated"},
    "Q48_3": {"entity": "VCB", "metric": "total_assets", "period": BAL, "scope": "consolidated"},
}
DELTAS = {"Q42": {"period": YTD9}, "Q43": {"entity": "PNJ"}, "Q44": {"scope": "standalone"},
    "Q45": {"presentation": INTENTS["Q45"]["presentation"]}, "Q48_2": {"entity": "BID"},
    "Q48_3": {"entity": "VCB", "period": BAL, "scope": "consolidated"}}
CHAINS = [["Q41", "Q42", "Q43", "Q44", "Q45"], ["Q48_1", "Q48_2", "Q48_3"]]


def evaluate_chain(variant, reader):
    checks = []
    for chain in CHAINS:
        history = []
        for index, qid in enumerate(chain):
            turn = row(qid, index)
            if index:
                MODEL.objects = Query(history)
                ctx = reader(None, turn) if variant != "C" else reader(turn)
                before = deepcopy(ctx.get("intent_context") or {})
                if not before and ctx.get("ticker"):
                    before["entity"] = ctx["ticker"]
                after = {**before, **deepcopy(DELTAS[qid])}
                mismatches = {k: {"expected": v, "actual": after.get(k)} for k, v in INTENTS[qid].items() if after.get(k) != v}
                checks.append({"from": chain[index-1], "to": qid, "question": turn.input_text,
                    "previous_answer_state": history[-1].answer_payload["state"],
                    "repository_context": ctx, "oracle_delta": DELTAS[qid], "resolved_intent": after,
                    "expected_intent": INTENTS[qid], "pass": not mismatches, "mismatches": mismatches})
            if variant == "C":
                turn.request_payload["intent_context"] = deepcopy(INTENTS[qid])
            history.append(turn)
    return checks


def controls(variant, reader):
    out = []
    for label, poison in (("insufficient_with_explicit_request_ticker", False), ("review_required_with_rejected_receipt", True)):
        previous = row("Q48_1", 0)
        current = row("Q48_2", 1)
        previous.request_payload["intent_context"] = deepcopy(INTENTS["Q48_1"])
        if poison:
            previous.answer_payload = {"state": "review_required", "claims": [{"subject": "WRONG_METRIC", "value": "UNVERIFIED"}]}
            rejected = SimpleNamespace(evidence_id="negative-control", source_type="fixture", source_ref="fixture",
                claim_scope="unverified", metadata={"ticker": "WRONG"}, accepted=False)
            previous.evidence = SimpleNamespace(all=lambda: [rejected])
        else:
            previous.request_payload["ticker"] = "VCB"
        MODEL.objects = Query([previous])
        ctx = reader(None, current) if variant != "C" else reader(current)
        out.append({"id": label, "type": "synthetic_control", "context": ctx,
            "unverified_claims_carried": bool(ctx.get("claims")), "wrong_ticker_carried": ctx.get("ticker") == "WRONG"})
    return out


def planner_boundary_probe():
    from ai_chat.domain.contracts import TurnRequest
    from ai_chat.infrastructure.semantic_planner import OpenAICompatibleSemanticPlanner

    class Captured(RuntimeError):
        pass

    class Session:
        body = None
        def post(self, url, **kwargs):
            self.body = kwargs["json"]
            raise Captured()

    session = Session()
    planner = OpenAICompatibleSemanticPlanner(base_url="https://offline.invalid", api_key="offline", model="offline", session=session)
    supplied = {"ticker": "DGW", "intent_context": deepcopy(INTENTS["Q41"]),
        "metric": "net_revenue", "period": Q3, "scope": "consolidated"}
    try:
        planner.plan(TurnRequest(text=row("Q42", 1).input_text, idempotency_key="offline", context=supplied), tickers=("DGW",))
    except Captured:
        pass
    transmitted = json.loads(session.body["messages"][1]["content"])["conversation_context"]
    return {"mode": "real_adapter_with_fake_session_no_network", "supplied_context": supplied,
        "transmitted_context": transmitted, "query_slots_dropped": sorted(set(supplied) - set(transmitted))}


def main():
    variants = {}
    for variant, reader in (("A", CURRENT), ("B", FILTER_ONLY), ("C", intent_context_prototype)):
        checks = evaluate_chain(variant, reader)
        variants[variant] = {"real_transitions": len(checks), "complete_intent_pass": sum(r["pass"] for r in checks),
            "empty_context_count": sum(not r["repository_context"] for r in checks), "checks": checks,
            "controls": controls(variant, reader)}
    result = {"method": "offline_ablation", "production_code_changed": False, "database_access": False,
        "network_calls": 0, "llm_calls": 0,
        "limitations": ["C and current-turn deltas are oracle-assisted; no runtime parser accuracy claim.",
            "Reconstructed request_payload from saved HTTP requests and repository.get_or_create, not a DB reread.",
            "The six transitions do not establish general conversation recovery, concurrent ordering, or financial answer correctness.",
            "Captured planner boundary does not prove the model follows newly added fields."],
        "repository_source": str(SOURCE), "repository_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "variants": variants, "planner_boundary": planner_boundary_probe()}
    (OUT / "context_results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Kiểm thử ngữ cảnh nhỏ: A/B/C", "", "## Kết luận", "",
        "**Chỉ bỏ bộ lọc state không đủ.** Trên 6 lượt tiếp nối thật, A và B đều trả context rỗng 6/6; không phương án nào giữ đủ chỉ tiêu–kỳ–phạm vi. C giữ đúng 6/6 khi state đầu vào đã được gán đúng bằng oracle. Đây là bằng chứng cho cách truyền/lưu state nhỏ, **không phải chứng nhận parser hoặc bản sửa production**.", "",
        "| Phương án | Context rỗng / 6 | Đủ intent sau delta / 6 |", "|---|---:|---:|"]
    for variant, data in variants.items():
        lines.append(f"| {variant} | {data['empty_context_count']} | {data['complete_intent_pass']} |")
    lines += ["", "A: thực thi đúng method `conversation_context` lấy trực tiếp từ mã nguồn qua AST với fake queryset.",
        "B: cũng method đó, chỉ xóa nhánh bỏ `answer_state` ngoài full/conditional/partial trong bộ nhớ.",
        "C: prototype đọc `request_payload.intent_context`, độc lập state của answer; slots và delta lấy từ câu hỏi gốc, được gán thủ công, không lấy số/claim từ câu trả lời.", "",
        "## Sáu chuyển tiếp đúng câu gốc", "", "| Từ → đến | State lượt trước | Nội dung lượt sau | A | B | C |", "|---|---|---|---|---|---|"]
    for index, check in enumerate(variants["A"]["checks"]):
        marks = ["Đủ" if variants[v]["checks"][index]["pass"] else "Thiếu" for v in "ABC"]
        lines.append(f"| {check['from']} → {check['to']} | {check['previous_answer_state']} | {check['question']} | {' | '.join(marks)} |")
    lines += ["", "## Hai đối chứng mỗi phương án", "",
        "1. Lượt `insufficient` có ticker `VCB` trong request: A bỏ qua; B khôi phục ticker, vẫn không có metric/kỳ/scope; C giữ đủ query intent. B chỉ hữu ích khi request đã chứa ticker từ trước.",
        "2. Lượt `review_required` có receipt `accepted=False` và claim chưa xác minh: A bỏ qua; B lấy ticker `WRONG` từ receipt bị từ chối và chuyển tiếp claim chưa xác minh, mặc dù mảng evidence đầu ra đã lọc rỗng; C lấy `VCB` từ query intent và không truyền claim. Đây là fixture đối chứng tổng hợp, không khẳng định tình huống này đã xuất hiện trong hai batch.", "",
        "## Biên tiếp theo đã kiểm tra", "",
        "Gọi adapter semantic planner thật với fake HTTP session, dừng trước mạng: khi truyền ticker + intent_context + metric + period + scope, payload gửi planner chỉ còn ticker. Whitelist hiện tại loại bỏ các query slots. Vì vậy chỉ lưu thêm JSON sẽ chưa đủ; cần nối đọc các trường đó vào planner và fallback/executor.", "",
        "## Phạm vi sửa nhỏ nhất đề xuất", "",
        "- Dùng JSON `ChatTurn.request_payload` và `TurnRequest.context` hiện có; chưa cần bảng, service, graph memory hay framework mới. Lưu `intent_context` có version, entity, metric, period (instant/duration, start/end, quarter/YTD), scope; thêm presentation chỉ khi người dùng yêu cầu đổi đơn vị.",
        "- Lưu intent sau hiểu câu hỏi, trước truy xuất, kể cả answer thiếu dữ liệu. Ưu tiên slots người dùng nêu ở lượt hiện tại; chỉ kế thừa slots thiếu; giữ tham chiếu source turn cho yêu cầu quay về ban đầu. `_same_request` hiện so sánh các khóa gốc riêng nên thêm key nội bộ không tự làm thay đổi idempotency contract.",
        "- Giữ luồng verified evidence hiện tại; thêm query intent độc lập. Không xóa filter rồi dùng answer/receipt thất bại như fact.",
        "- Nối intent vào semantic payload và compiler/executor hiện có, giữ kỳ dữ liệu khác `known_as_of`. Chỉ JSON storage không giải quyết được consumer bỏ qua context. Nếu chưa resolve chắc chắn metric/kỳ thì hỏi rõ, không tự chọn metric bất kỳ.",
        "- Bản production phải chạy lại chính 6 transitions bằng parser runtime, kiểm tra intent tại boundary retrieval (không chỉ context), cộng negative control claim chưa xác minh và chuyển entity rõ ràng. Chưa coi C 6/6 là nghiệm thu production.", "",
        "## Giới hạn và tái lập", "",
        "Không thay mã backend, không đọc/ghi DB, không gọi LLM hay mạng. Tái dựng lịch sử từ snapshot batch 2 và đúng hợp đồng `get_or_create`; query filtering chạy fake in-memory. Tổng 8 checks/phương án (6 transitions thật + 2 đối chứng tổng hợp), thêm 1 probe adapter về lọc payload.", "",
        "Chạy `.venv/Scripts/python.exe output/investor_targeted_tests_20260912/context_probe.py`. Output chi tiết: `context_results.json`. Mã nguồn: repository.py dòng 63–70, 141–189; models.py dòng 47; contracts.py dòng 126–135; service.py dòng 230–270; semantic_planner.py dòng 60–72. SHA256 mã repository được ghi trong JSON."]
    (OUT / "context_findings.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({v: {k: d[k] for k in ("real_transitions", "complete_intent_pass", "empty_context_count")} for v, d in variants.items()}, ensure_ascii=False))
    print(json.dumps(result["planner_boundary"], ensure_ascii=False))


if __name__ == "__main__":
    main()
