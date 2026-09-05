from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from ai_chat.application.routing import AutomaticRoutePlanner, CoverageResolver  # noqa: E402
from ai_chat.domain.contracts import TurnRequest  # noqa: E402


def evaluate(path: Path) -> dict:
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    planner = AutomaticRoutePlanner(CoverageResolver(
        document_probe=lambda _obligation: True,
        relationship_probe=lambda _obligation: True,
    ))
    conversations: dict[str, dict] = {}
    route_counts: Counter[str] = Counter()
    operation_counts: Counter[str] = Counter()
    missing_graph: list[dict] = []
    for row in rows:
        conversation_id = str(row.get("conversation_id") or "")
        context = conversations.get(conversation_id, {}) if conversation_id else {}
        entities = tuple(row.get("entities") or ())
        request = TurnRequest(
            text=row["question"],
            idempotency_key=row["id"],
            conversation_id=conversation_id or None,
            ticker=entities[0] if entities else None,
            context=context,
        )
        decision = planner.plan(request, has_ticker=bool(entities or context.get("ticker")))
        routes = tuple(dict.fromkeys(step.route_id for step in decision.execution_plan.steps))
        route_counts.update(routes)
        operation_counts.update(
            obligation.operation for obligation in decision.execution_plan.obligations
        )
        expects_graph = row["expected_route"] in {"R3", "R2_R3_FUSION"}
        if expects_graph and "R3" not in routes:
            missing_graph.append({
                "id": row["id"],
                "expected_route": row["expected_route"],
                "operation": row["operation"],
                "question": row["question"],
                "actual_routes": routes,
            })
        if conversation_id and "R3" in routes:
            predicates = tuple(dict.fromkeys(
                predicate
                for obligation in decision.execution_plan.obligations
                for predicate in obligation.relation_predicates
            ))
            if predicates:
                conversations[conversation_id] = {
                    "ticker": entities[0] if entities else context.get("ticker"),
                    "capability_id": "relationship_graph",
                    "claims": [{"predicate": predicate} for predicate in predicates],
                }
    return {
        "schema": "ai-chat-r3-router-catalog-evaluation/v1",
        "catalog": str(path),
        "total": len(rows),
        "expected_graph": sum(
            row["expected_route"] in {"R3", "R2_R3_FUSION"} for row in rows
        ),
        "graph_candidate_present": sum(
            row["expected_route"] in {"R3", "R2_R3_FUSION"} for row in rows
        ) - len(missing_graph),
        "missing_graph_count": len(missing_graph),
        "route_counts": dict(sorted(route_counts.items())),
        "operation_counts": dict(sorted(operation_counts.items())),
        "missing_graph": missing_graph,
        "note": (
            "This evaluates obligation compilation and candidate routing with simulated exact "
            "R2/R3 coverage. It does not claim that a real graph release or source gate passed."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--catalog",
        type=Path,
        default=ROOT / "evaluation" / "question_catalogs" / "r3_graph_readiness_240_vi.jsonl",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    payload = evaluate(args.catalog.resolve())
    rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=True, indent=2))
    return 1 if payload["missing_graph_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
