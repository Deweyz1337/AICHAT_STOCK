"""Shared guard for live Chat evaluations (unit tests use isolated doubles)."""
import json


def require_hybrid(client, output_dir, *, allow_lexical=False):
    response = client.request("GET", "/ready/")
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "retrieval_readiness.json").write_text(
        json.dumps(response, ensure_ascii=False, indent=2), encoding="utf-8")
    status = response.get("json") or {}
    retrieval = status.get("retrieval") or {}
    if response.get("status_code") != 200 or (not allow_lexical and (
        retrieval.get("mode") != "hybrid" or not retrieval.get("ok")
    )):
        raise RuntimeError("Live evaluation requires healthy hybrid retrieval; see retrieval_readiness.json")
