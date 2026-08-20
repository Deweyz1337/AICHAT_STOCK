#!/usr/bin/env python3
"""Validate AI Chat v2 wire schemas and the five Phase-0 release manifests."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource


ROOT = Path(__file__).resolve().parents[1]
CONTRACT_DIR = ROOT / "contracts" / "ai_chat" / "v2"


def load_json(name: str) -> dict[str, Any]:
    return json.loads((CONTRACT_DIR / name).read_text(encoding="utf-8"))


def load_yaml(name: str) -> dict[str, Any]:
    value = yaml.safe_load((CONTRACT_DIR / name).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{name} must contain one mapping")
    return value


def validate_schema(instance: dict[str, Any], schema_name: str, registry: Registry) -> None:
    schema = load_json(schema_name)
    errors = sorted(
        Draft202012Validator(schema, registry=registry, format_checker=FormatChecker()).iter_errors(instance),
        key=lambda item: list(item.absolute_path),
    )
    if errors:
        details = "\n".join(
            f"  - {'/'.join(map(str, error.absolute_path)) or '<root>'}: {error.message}"
            for error in errors
        )
        raise ValueError(f"{schema_name} validation failed:\n{details}")


def require_unique(items: list[dict[str, Any]], key: str, label: str) -> set[str]:
    values = [str(item[key]) for item in items]
    if len(values) != len(set(values)):
        raise ValueError(f"{label} contains duplicate {key}")
    return set(values)


def validate_semantics(manifests: dict[str, dict[str, Any]]) -> None:
    catalog = manifests["capability_catalog.v1.json"]
    skills = manifests["skill_catalog.v1.json"]
    economics = manifests["route_economics.v1.json"]
    capacity = manifests["slo_capacity.v1.json"]
    evaluation = manifests["eval_manifest.v1.json"]
    governance = manifests["governance_matrix.v1.yaml"]

    capability_ids = require_unique(catalog["capabilities"], "capability_id", "capability catalog")
    skill_ids = require_unique(skills["skills"], "skill_id", "skill catalog")
    if catalog["skills"] != skills["skills"]:
        raise ValueError("capability_catalog skills must exactly match skill_catalog skills")
    if not skill_ids:
        raise ValueError("skill catalog must publish at least one gated descriptor")

    for skill in skills["skills"]:
        unknown = set(skill["allowed_capabilities"]) - capability_ids
        if unknown:
            raise ValueError(f"skill {skill['skill_id']} references unknown capabilities: {sorted(unknown)}")
        if catalog["approval_status"] != "approved" and skill["status"] == "enabled":
            raise ValueError(f"skill {skill['skill_id']} cannot be enabled before Phase-0 approval")

    by_capability = {item["capability_id"]: item for item in catalog["capabilities"]}
    for item in catalog["capabilities"]:
        for ref_key in ("input_schema_ref", "output_schema_ref"):
            if not (CONTRACT_DIR / item[ref_key]).is_file():
                raise ValueError(f"{item['capability_id']} references missing {ref_key}: {item[ref_key]}")
        if item["status"] == "enabled" and item["exposure"] != "internal_only" and not catalog["public_launch_allowed"]:
            raise ValueError(f"{item['capability_id']} exposure is broader than the pending catalog allows")

    economics_ids = require_unique(economics["routes"], "capability_id", "route economics")
    capacity_ids = require_unique(capacity["routes"], "capability_id", "SLO capacity")
    if economics_ids != capability_ids:
        raise ValueError("route economics must cover every capability exactly once")
    if capacity_ids != capability_ids:
        raise ValueError("SLO capacity must cover every capability exactly once")

    for route in economics["routes"]:
        descriptor = by_capability[route["capability_id"]]
        if route["limits"]["max_llm_calls"] != descriptor["max_llm_calls"]:
            raise ValueError(f"LLM budget drift for {route['capability_id']}")
        if descriptor["release_train"] == "R1" and descriptor["source_class"] in {"curated", "structured"}:
            if route["limits"]["max_llm_calls"] != 0 or route["limits"]["max_search_calls"] != 0:
                raise ValueError(f"R1 deterministic route {route['capability_id']} admits model/search calls")

    enabled_ids = {item["capability_id"] for item in catalog["capabilities"] if item["status"] == "enabled"}
    eval_ids = set(evaluation["strata"]["routes"])
    if eval_ids != enabled_ids:
        raise ValueError("eval strata routes must exactly cover enabled capabilities")

    source_classes = {item["source_class"] for item in catalog["capabilities"]}
    missing_authorities = source_classes - set(governance["data_authorities"])
    if missing_authorities:
        raise ValueError(f"governance matrix lacks source authorities: {sorted(missing_authorities)}")

    for artifact in evaluation["baseline_artifacts"]:
        if not (ROOT / artifact).is_file():
            raise ValueError(f"historical evaluation artifact does not exist: {artifact}")

    five = (catalog, economics, capacity, evaluation, governance)
    if any(item["public_launch_allowed"] for item in five):
        if not all(item["approval_status"] == "approved" for item in five):
            raise ValueError("public launch cannot be allowed until all five P0 manifests are approved")


def main() -> int:
    schema_files = sorted(CONTRACT_DIR.glob("*.schema.json"))
    registry = Registry()
    for path in schema_files:
        schema = json.loads(path.read_text(encoding="utf-8"))
        registry = registry.with_resource(schema["$id"], Resource.from_contents(schema))

    manifests = {
        "capability_catalog.v1.json": load_json("capability_catalog.v1.json"),
        "skill_catalog.v1.json": load_json("skill_catalog.v1.json"),
        "route_economics.v1.json": load_json("route_economics.v1.json"),
        "slo_capacity.v1.json": load_json("slo_capacity.v1.json"),
        "eval_manifest.v1.json": load_json("eval_manifest.v1.json"),
        "governance_matrix.v1.yaml": load_yaml("governance_matrix.v1.yaml"),
    }
    schema_map = {
        "capability_catalog.v1.json": "capability_catalog.schema.json",
        "skill_catalog.v1.json": "skill_catalog.schema.json",
        "route_economics.v1.json": "route_economics.schema.json",
        "slo_capacity.v1.json": "slo_capacity.schema.json",
        "eval_manifest.v1.json": "eval_manifest.schema.json",
        "governance_matrix.v1.yaml": "governance_matrix.schema.json",
    }
    for manifest_name, schema_name in schema_map.items():
        validate_schema(manifests[manifest_name], schema_name, registry)
    validate_semantics(manifests)
    print(f"AI Chat v2 contracts valid: {len(schema_files)} schemas, 5 P0 manifests, 1 skill catalog")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"AI Chat v2 contract validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
