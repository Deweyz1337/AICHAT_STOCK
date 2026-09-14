"""Build an audit index and readable appendix from an existing deep trace run."""
from __future__ import annotations

import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output/flow_walkthrough_20260913"


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2)


def block(value):
    return "\n```json\n" + dump(value) + "\n```\n"


def main():
    sys.path.insert(0, str(ROOT / "backend"))
    from ai_chat.domain.contracts import TurnRequest
    from ai_chat.infrastructure.semantic_planner import OpenAICompatibleSemanticPlanner
    class CaptureSession:
        """Reconstruct messages using current source; never performs HTTP."""
        def __init__(self, payload):
            self.payload = payload
            self.body = None
        def post(self, _url, **kwargs):
            self.body = kwargs["json"]
            payload = self.payload
            class Response:
                status_code = 200
                def raise_for_status(self):
                    pass
                def json(self):
                    return {"choices": [{"message": {"content": json.dumps(payload)}}]}
            return Response()
    index = []
    lines = ["# Phụ lục: từng câu hỏi và toàn bộ các điểm đo đã ghi", "",
        "Bộ API gồm Q001–Q007; B001 là lượt gửi qua giao diện. Thời gian của hàm bao gồm hàm con, không cộng các hàng để tính tổng. SQL chỉ được đo trong service.run. JSONL gốc giữ đầy đủ đầu vào/đầu ra đã tuần tự hóa; bảng dưới là chỉ mục, không thay thế dữ liệu gốc.", ""]
    cases = []
    for f in sorted((OUT / "api").glob("Q*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        cases.append((d, d["snapshot"]["body"]))
    browser_case = OUT / "browser/B001.json"
    if browser_case.exists():
        d = json.loads(browser_case.read_text(encoding="utf-8"))
        cases.append((d, d["snapshot"]))
    for d, snap in cases:
        trace_file = OUT / "traces" / (d["turn_id"] + ".jsonl")
        events = [json.loads(s) for s in trace_file.read_text(encoding="utf-8").splitlines()]
        answer = snap["answer"]
        counts = Counter(e.get("method") for e in events if e["event"] == "call")
        returns = {e["call_id"]: e for e in events if e["event"] in ("return", "exception")}
        def stage(method, event="return", key="result"):
            return [e.get(key) for e in events if e.get("method", "").endswith(method) and e["event"] == event]
        parsed = stage("validate_semantic_plan", "call", "arguments")
        planner_calls = stage("OpenAICompatibleSemanticPlanner.plan", "call", "arguments")
        if planner_calls and parsed:
            observed_args = planner_calls[0]
            capture = CaptureSession(parsed[0]["payload"])
            compiler = OpenAICompatibleSemanticPlanner(base_url="http://unused.invalid", api_key="unused",
                model=parsed[0]["model"], session=capture)
            compiler.plan(TurnRequest(**observed_args["request"]), tickers=tuple(observed_args["tickers"]))
            messages = {"method": "Reconstruction from observed plan arguments using current source; no HTTP performed. Runtime timeout/max_tokens/reasoning_effort are not asserted.",
                "model": capture.body["model"], "messages": capture.body["messages"],
                "decoded_user_payload": json.loads(capture.body["messages"][1]["content"])}
            (OUT / f"{d['id']}.provider_messages.reconstructed.json").write_text(dump(messages), encoding="utf-8")
        row = {"id": d["id"], "question": d["question"], "turn_id": d["turn_id"],
            "answer_state": answer["state"], "elapsed_ms": d.get("elapsed_ms"),
            "call_count": sum(counts.values()), "sql_count": sum(e["event"] == "sql" for e in events),
            "exceptions": [e for e in events if e["event"] == "exception"], "method_counts": dict(counts),
            "planner_elapsed_ms": next((e["elapsed_ms"] for e in events if e.get("method") == "OpenAICompatibleSemanticPlanner.plan" and e["event"] == "return"), None),
            "source_count": len(snap["evidence"]), "unique_source_refs": len({e["source_ref"] for e in snap["evidence"]}),
            "semantic_payload": parsed, "normalized_obligations": stage("normalize_obligations"),
            "conversation_resolution": stage("resolve_conversation_request"),
            "route_plan": stage("AutomaticRoutePlanner.plan"), "routing": answer["routing"],
            "retrieval_requests": stage("ChatHybridSearchRepository.search_text", "call", "arguments")}
        index.append(row)
        (OUT / f"{d['id']}.trace_index.json").write_text(dump(row), encoding="utf-8")
        lines += [f"## {d['id']}. {d['question']}", "", f"Turn: `{d['turn_id']}`. Trạng thái: **{answer['state']}**. Calls: {row['call_count']}; SQL: {row['sql_count']}; evidence receipts: {row['source_count']}; nguồn khác nhau theo source_ref: {row['unique_source_refs']}.", "",
            "### Câu trả lời nguyên văn", "", answer["text"], "", "### Ngữ cảnh được giải quyết", block(row["conversation_resolution"]),
            "### JSON model đã trả, sau khi giải mã content", block(parsed),
            "### Các nghĩa vụ sau chuẩn hóa", block(row["normalized_obligations"]),
            "### Kế hoạch chọn luồng", block(row["route_plan"]),
            "### Kết quả kiểm chứng và trạng thái từng nghĩa vụ", block(answer["routing"]),
            "### Toàn bộ claims", block(answer["claims"]),
            "### Toàn bộ nguồn được công bố", block(snap["evidence"]),
            "### Các truy vấn hybrid đã gửi", block(row["retrieval_requests"]),
            "### Thứ tự tất cả lời gọi được gắn điểm đo", "", "Cột dòng trỏ vào JSONL gốc; dùng call_id/parent_call_id trong đó để khôi phục cây gọi.", "",
            "| Dòng JSONL | Độ sâu | Hàm | Kết thúc | ms gồm hàm con |", "|---:|---:|---|---|---:|"]
        for no, e in enumerate(events, 1):
            if e["event"] != "call":
                continue
            ret = returns.get(e["call_id"], {})
            link = f"[L{no}]({trace_file.as_posix()}:{no})"
            lines.append(f"| {link} | {e['depth']} | `{e['method']}` | {ret.get('event', 'missing')} | {ret.get('elapsed_ms', '')} |")
        lines += ["", "### Toàn bộ mẫu SQL trong phạm vi điểm đo", "", "Không lưu tham số SQL; không bao gồm truy vấn admission/auth/GET snapshot ngoài service.run.", ""]
        sql_out = []
        for no, e in enumerate(events, 1):
            if e["event"] == "sql":
                sql_out.append({"trace_line": no, **e})
        sql_file = OUT / f"{d['id']}.sql.json"
        sql_file.write_text(dump(sql_out), encoding="utf-8")
        lines += [f"[Mẫu SQL, thứ tự, alias và thời gian]({sql_file.as_posix()})", "",
            f"[Toàn bộ input/output gốc tại các điểm đo]({trace_file.as_posix()})", ""]
    (OUT / "trace_index.json").write_text(dump(index), encoding="utf-8")
    (OUT / "CHI_TIET_TUNG_CAU.md").write_text("\n".join(lines), encoding="utf-8")
    # Index the implementation so reviewers can inspect the exact functions.
    sources = []
    for directory in ("backend/ai_chat", "backend/ai_knowledge/application", "backend/ai_knowledge/infrastructure"):
        for f in sorted((ROOT / directory).rglob("*.py")):
            if "/tests/" in f.as_posix() or "/migrations/" in f.as_posix():
                continue
            content = f.read_text(encoding="utf-8-sig")
            try:
                tree = ast.parse(content)
            except SyntaxError:
                continue
            defs = [{"name": n.name, "line": n.lineno, "kind": type(n).__name__} for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
            sources.append({"file": f.as_posix(), "sha256": hashlib.sha256(f.read_bytes()).hexdigest(), "definitions": defs})
    (OUT / "source_index.json").write_text(dump(sources), encoding="utf-8")
    tree = ast.parse((ROOT / "backend/ai_chat/infrastructure/semantic_planner.py").read_text(encoding="utf-8-sig"))
    system_prompt = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "SYSTEM_PROMPT" for t in n.targets))
    (OUT / "SEMANTIC_SYSTEM_PROMPT.txt").write_text(system_prompt, encoding="utf-8")
    print(dump([{k: r[k] for k in ("id", "answer_state", "elapsed_ms", "planner_elapsed_ms", "call_count", "sql_count", "source_count", "unique_source_refs")} for r in index]))


if __name__ == "__main__":
    main()
