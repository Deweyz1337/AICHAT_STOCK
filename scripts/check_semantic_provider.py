"""Bounded provider check: three synthetic queries, no corpus or chat history."""
import argparse
import json
import sys
import time
from pathlib import Path

from dotenv import dotenv_values

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from ai_chat.domain.contracts import TurnRequest
from ai_chat.infrastructure.semantic_planner import OpenAICompatibleSemanticPlanner

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--env-file", required=True, type=Path)
parser.add_argument("--output", required=True, type=Path)
args = parser.parse_args()
config = dotenv_values(args.env_file)
prefix = "AI_CHAT_SEMANTIC_PLANNER_"
base_url = config.get(prefix + "BASE_URL")
if base_url != "https://api.b.ai/v1":
    raise SystemExit("Unexpected provider endpoint; no request sent")
key = config.get(prefix + "API_KEY")
if not key:
    raise SystemExit("Missing API key; no request sent")
planner = OpenAICompatibleSemanticPlanner(
    base_url=base_url, api_key=key, model="glm-5.3-flash",
    timeout_sec=30, max_output_tokens=2048, reasoning_effort="low",
)
results = []
for query in ("Hội đồng quản trị FPT tại 31/12/2025 gồm những ai?",
              "Doanh thu FRT năm 2025 là bao nhiêu?",
              "So sánh công ty con của FPT và FRT tại 31/03/2026."):
    started = time.monotonic()
    row = {"query": query}
    try:
        result = planner.plan(TurnRequest(text=query, idempotency_key="synthetic-provider-check"),
                              tickers=tuple(t for t in ("FPT", "FRT") if t in query))
        row.update(status="ok", confidence=result.confidence, usage=result.usage,
                   kinds=[o.kind for o in result.obligations])
    except Exception as exc:
        row.update(status="error", error_type=type(exc).__name__)
    row["seconds"] = round(time.monotonic() - started, 3)
    results.append(row)
    print(json.dumps(row, ensure_ascii=True), flush=True)
args.output.write_text(json.dumps({"model": "glm-5.3-flash", "synthetic_only": True,
    "results": results}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
