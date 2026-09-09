"""Propose safe, source-backed reconciliation for company-table scope errors.

The command is deliberately read-only.  It never changes a candidate, review,
coverage row, entity, release, or source chunk.  It emits exact commands and
gate artifacts for a human/operator to apply later:

* reject only still-pending ``HAS_SUBSIDIARY`` rows proven to be associates or
  branches;
* restage the corrected source with the existing staging command when a
  predicate is missing or the coverage count needs refresh; and
* review coverage only after the projected source membership has been checked.

Accepted/rejected historical rows are reported but never included in an action.
No candidate is deleted or rewritten, and the output contains hashes/metadata,
not raw source text.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Iterable, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

EXPECTED_DB_HOST = "127.0.0.1"
EXPECTED_DB_PORT = "15434"
EXPECTED_DB_NAME = "tradingweb_knowledge_r2_evaluation_1103_20260829"
DEFAULT_CORPUS_ID = "vn-financial-reports-r2-combined-wave2-20260813-v3"
DEFAULT_TICKERS = ("HID", "VFG")
DEFAULT_OUTPUT_DIR = Path("output/ai_chat_eval/r3_company_scope_reconciliation/HID_VFG_20260909")
REVIEWER_ID = "codex-local-company-scope-reconciliation-luna-high"
ARTIFACT_SCHEMA = "ai-knowledge-graph-gate-review/v1"
RESULT_SCHEMA = "ai-knowledge-r3-company-scope-reconciliation/v1"
HAS_SUBSIDIARY = "HAS_SUBSIDIARY"
HAS_ASSOCIATE = "HAS_ASSOCIATE"
ORG_PREDICATES = (HAS_SUBSIDIARY, HAS_ASSOCIATE)

_SCOPE_TERMS = (
    "hoi dong quan tri",
    "ban tong giam doc",
    "ban dieu hanh",
    "ban giam doc",
    "cong ty con",
    "cong ty lien ket",
    "cong ty lien doanh",
    "chi nhanh",
    "van phong dai dien",
)
_FOOTNOTE_RE = re.compile(r"\s*\((?:\*+|\d+|[ivx]+)\)\s*$", re.IGNORECASE)


def fold_text(value: Any) -> str:
    from unicodedata import combining, normalize

    value = normalize("NFKD", str(value or "").casefold().replace("đ", "d"))
    value = "".join(char for char in value if not combining(char))
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def _name_key(value: Any) -> str:
    return fold_text(_FOOTNOTE_RE.sub("", str(value or "")))


def _source_content(chunk: Any) -> str:
    section_path = str(getattr(chunk, "section_path", "") or "").strip()
    content = str(getattr(chunk, "content", "") or "")
    return f"## {section_path}\n{content}" if section_path else content


def classify_company_row_scope(*, content: str, raw_line: str, candidate_name: str) -> str | None:
    """Classify an organization row from the nearest explicit source label."""

    from ai_knowledge.application.graph_staging import organization_source_scope

    return organization_source_scope(
        content=content,
        raw_line=raw_line,
        candidate_name=candidate_name,
    )


@dataclass(frozen=True)
class ProjectionRow:
    predicate: str
    name: str
    chunk_id: str
    raw_line_sha256: str
    source_chunk_content_sha256: str


def project_source_rows(chunks: Sequence[Any]) -> dict[str, list[ProjectionRow]]:
    """Run the same deterministic company-row extractor used by staging."""

    from ai_knowledge.application.graph_staging import authority_ref, extract_relation_rows

    projected: dict[str, list[ProjectionRow]] = {predicate: [] for predicate in ORG_PREDICATES}
    seen: set[tuple[str, str]] = set()
    for chunk in sorted(chunks, key=lambda item: (int(item.ordinal), str(item.chunk_id))):
        content = _source_content(chunk)
        folded_content = fold_text(content)
        if not any(term in folded_content for term in _SCOPE_TERMS):
            continue
        for row in extract_relation_rows(content):
            if row.object_type != "organization" or row.predicate not in ORG_PREDICATES:
                continue
            key = (row.predicate, authority_ref(row.object_type, row.object_name))
            if key in seen:
                continue
            seen.add(key)
            projected[row.predicate].append(
                ProjectionRow(
                    predicate=row.predicate,
                    name=row.object_name,
                    chunk_id=str(chunk.chunk_id),
                    raw_line_sha256=hashlib.sha256(row.raw_line.encode("utf-8")).hexdigest(),
                    source_chunk_content_sha256=str(chunk.content_sha256),
                )
            )
    return projected


def _candidate_scope(candidate: Any) -> str | None:
    chunk = candidate.source_chunk
    attributes = candidate.attributes if isinstance(candidate.attributes, dict) else {}
    return classify_company_row_scope(
        content=_source_content(chunk),
        raw_line=str(attributes.get("raw_line") or ""),
        candidate_name=str(candidate.object.canonical_name),
    )


def _evidence_path(output_dir: Path, prefix: str, target_id: str) -> Path:
    return output_dir / "evidence" / f"{prefix}_{target_id}.json"


def _artifact_path(output_dir: Path, prefix: str, target_id: str) -> Path:
    return output_dir / "gate_artifacts" / f"{prefix}_{target_id}.json"


def _command_python() -> str:
    return "D:/VSCode/AICHAT_STOCK/.venv/Scripts/python.exe"


def _review_artifact(*, path: Path, gate: str, target_id: str, decision: str, reason: str, evidence_path: Path, expected: int | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema": ARTIFACT_SCHEMA,
        "gate": gate,
        "target_id": target_id,
        "decision": decision,
        "passed": decision == "accepted",
        "reviewer_id": REVIEWER_ID,
        "reason": reason,
        "evidence_artifacts": [str(evidence_path.resolve())],
    }
    if expected is not None:
        payload["expected_cardinality"] = expected
    return payload


def build_reconciliation_actions(
    *,
    version: Any,
    candidates: Sequence[Any],
    coverage: Any | None,
    chunks: Sequence[Any],
    output_dir: Path,
) -> dict[str, Any]:
    """Build actions from immutable source/candidate facts, without DB writes."""

    from ai_knowledge.models import GraphReviewStatus

    projected = project_source_rows(chunks)
    by_predicate: dict[str, list[Any]] = defaultdict(list)
    for candidate in candidates:
        if str(candidate.predicate) in ORG_PREDICATES:
            by_predicate[str(candidate.predicate)].append(candidate)

    candidate_actions: list[dict[str, Any]] = []
    protected: list[dict[str, Any]] = []
    audited_exclusions: list[dict[str, Any]] = []
    scope_rows: list[dict[str, Any]] = []
    for candidate in by_predicate[HAS_SUBSIDIARY]:
        scope = _candidate_scope(candidate)
        attributes = candidate.attributes if isinstance(candidate.attributes, dict) else {}
        row = {
            "candidate_id": str(candidate.id),
            "name": str(candidate.object.canonical_name),
            "predicate": str(candidate.predicate),
            "source_chunk_id": str(candidate.source_chunk_id),
            "source_row_sha256": hashlib.sha256(str(attributes.get("raw_line") or "").encode("utf-8")).hexdigest(),
            "source_chunk_content_sha256": str(candidate.source_chunk.content_sha256),
            "scope": scope,
            "review_status": str(candidate.review_status),
            "graph_eligible": bool(candidate.graph_eligible),
        }
        scope_rows.append(row)
        if scope not in {"associate", "branch"}:
            continue
        audited_exclusions.append({
            "candidate_id": str(candidate.id),
            "name": str(candidate.object.canonical_name),
            "excluded_predicate": HAS_SUBSIDIARY,
            "source_scope": scope,
            "source_chunk_id": str(candidate.source_chunk_id),
            "source_row_sha256": row["source_row_sha256"],
            "review_status": str(candidate.review_status),
            "historical_or_terminal": str(candidate.review_status) != str(GraphReviewStatus.PENDING) or bool(candidate.graph_eligible),
        })
        if str(candidate.review_status) != str(GraphReviewStatus.PENDING) or candidate.graph_eligible:
            protected.append({**row, "protection": "terminal_or_eligible_not_touched"})
            continue
        reason = (
            f"R3 company-scope reconciliation: source row classified as {scope}, not a subsidiary; "
            f"version={version.version_id}, period_end={version.document.period_end}, "
            f"chunk={candidate.source_chunk_id}, row_sha256={row['source_row_sha256']}. "
            "Reject this pending candidate only; preserve historical reviews and accepted records."
        )
        evidence_path = _evidence_path(output_dir, "candidate_scope", str(candidate.id))
        artifact_path = _artifact_path(output_dir, "relation_reject", str(candidate.id))
        candidate_actions.append(
            {
                "action": "reject_pending_candidate",
                "candidate_id": str(candidate.id),
                "reason_code": "company_scope_mismatch",
                "reason": reason,
                "artifact": str(artifact_path.resolve()),
                "command": (
                    f"{_command_python()} backend/manage.py review_graph_candidate {candidate.id} rejected "
                    f"--reviewer {REVIEWER_ID} --reason-code company_scope_mismatch "
                    f"--reason {json.dumps(reason, ensure_ascii=False)} --artifact {json.dumps(str(artifact_path.resolve()))}"
                ),
            }
        )

    projected_names = {predicate: [_name_key(row.name) for row in projected[predicate]] for predicate in ORG_PREDICATES}
    current_names = {
        predicate: {_name_key(candidate.object.canonical_name) for candidate in by_predicate[predicate]}
        for predicate in ORG_PREDICATES
    }
    stage_required = {
        predicate: [row.name for row in projected[predicate] if _name_key(row.name) not in current_names[predicate]]
        for predicate in ORG_PREDICATES
    }
    remaining_candidate_keys = {
        _name_key(candidate.object.canonical_name)
        for candidate in by_predicate[HAS_SUBSIDIARY]
        if str(candidate.id) not in {item["candidate_id"] for item in audited_exclusions}
    }
    projected_subsidiary_keys = set(projected_names[HAS_SUBSIDIARY])
    membership_audit = {
        "current_subsidiary_candidate_count": len(by_predicate[HAS_SUBSIDIARY]),
        "audited_exclusion_count": len(audited_exclusions),
        "remaining_candidate_count": len(remaining_candidate_keys),
        "projected_source_count": len(projected_subsidiary_keys),
        "remaining_matches_projected_source": remaining_candidate_keys == projected_subsidiary_keys,
        "audited_exclusion_candidate_ids": [item["candidate_id"] for item in audited_exclusions],
    }
    needs_restage = bool(candidate_actions) or any(stage_required.values()) or (
        coverage is not None and coverage.extracted_cardinality != len(projected[HAS_SUBSIDIARY])
    )
    ticker = str(version.document.ticker)
    period_end = version.document.period_end
    coverage_action: dict[str, Any] | None = None
    if coverage is not None and needs_restage and str(coverage.review_status) == str(GraphReviewStatus.PENDING):
        reason = (
            f"R3 company-scope reconciliation: current extracted_cardinality={coverage.extracted_cardinality}; "
            f"read-only deterministic source projection={len(projected[HAS_SUBSIDIARY])}; "
            "reject stale pending coverage before restaging so membership is audited, not silently retained."
        )
        evidence_path = _evidence_path(output_dir, "coverage_scope", str(coverage.id))
        artifact_path = _artifact_path(output_dir, "coverage_reject", str(coverage.id))
        coverage_action = {
            "action": "reject_stale_pending_coverage_before_restage",
            "coverage_id": str(coverage.id),
            "reason_code": "company_scope_membership_drift",
            "reason": reason,
            "artifact": str(artifact_path.resolve()),
            "command": (
                f"{_command_python()} backend/manage.py review_graph_coverage {coverage.id} rejected "
                f"--reviewer {REVIEWER_ID} --reason-code company_scope_membership_drift "
                f"--reason {json.dumps(reason, ensure_ascii=False)} --artifact {json.dumps(str(artifact_path.resolve()))}"
            ),
        }

    restage_predicates = [predicate for predicate in ORG_PREDICATES if stage_required[predicate]]
    if coverage is not None and coverage.extracted_cardinality != len(projected[HAS_SUBSIDIARY]):
        if HAS_SUBSIDIARY not in restage_predicates:
            restage_predicates.append(HAS_SUBSIDIARY)
    restage_commands = [
        {
            "predicate": predicate,
            "projected_count": len(projected[predicate]),
            "projected_names": [row.name for row in projected[predicate]],
            "command": (
                f"{_command_python()} backend/manage.py stage_graph_candidates --corpus-id "
                f"{version.document.corpus_id} --ticker {ticker} --predicate {predicate}"
            ),
            "persist_command_for_operator_after_review": (
                f"{_command_python()} backend/manage.py stage_graph_candidates --corpus-id "
                f"{version.document.corpus_id} --ticker {ticker} --predicate {predicate} --persist"
            ),
            "scope_note": "Existing command is ticker-scoped across active versions; inspect its dry-run output before --persist.",
        }
        for predicate in restage_predicates
    ]
    coverage_acceptance: dict[str, Any] | None = None
    if coverage is not None and needs_restage:
        reason = (
            f"Proposed only after operator restage and inspection: source projection has "
            f"{len(projected[HAS_SUBSIDIARY])} subsidiary rows for {ticker} period_end={period_end}. "
            "This artifact is not an automatic approval."
        )
        evidence_path = _evidence_path(output_dir, "coverage_scope", str(coverage.id))
        artifact_path = _artifact_path(output_dir, "coverage_accept", str(coverage.id))
        coverage_acceptance = {
            "action": "proposed_coverage_acceptance_after_restage",
            "coverage_id": str(coverage.id),
            "expected_cardinality": len(projected[HAS_SUBSIDIARY]),
            "reason_code": "company_scope_membership_verified",
            "reason": reason,
            "artifact": str(artifact_path.resolve()),
            "command_after_operator_inspection": (
                f"{_command_python()} backend/manage.py review_graph_coverage {coverage.id} accepted "
                f"--reviewer {REVIEWER_ID} --reason-code company_scope_membership_verified "
                f"--reason {json.dumps(reason, ensure_ascii=False)} --artifact {json.dumps(str(artifact_path.resolve()))}"
            ),
        }

    return {
        "ticker": ticker,
        "issuer": str(version.source_metadata.get("company_name") or ""),
        "version_id": str(version.version_id),
        "period_end": period_end.isoformat() if isinstance(period_end, date) else str(period_end),
        "source_projection": {
            predicate: {
                "count": len(projected[predicate]),
                "rows": [row.__dict__ for row in projected[predicate]],
            }
            for predicate in ORG_PREDICATES
        },
        "current_coverage": None if coverage is None else {
            "coverage_id": str(coverage.id),
            "predicate": str(coverage.predicate),
            "extracted_cardinality": coverage.extracted_cardinality,
            "expected_cardinality": coverage.expected_cardinality,
            "completeness_status": str(coverage.completeness_status),
            "review_status": str(coverage.review_status),
        },
        "candidate_scope_rows": scope_rows,
        "audited_exclusions": audited_exclusions,
        "membership_audit": membership_audit,
        "protected_historical_or_terminal_rows": protected,
        "actions": {
            "candidate_rejections": candidate_actions,
            "coverage_reject_before_restage": coverage_action,
            "restage_commands": restage_commands,
            "coverage_acceptance_after_restage": coverage_acceptance,
            "already_present_predicates": {
                predicate: sorted(set(projected_names[predicate]) & current_names[predicate])
                for predicate in ORG_PREDICATES
            },
            "stage_required_names": stage_required,
        },
        "safe_to_apply_by_operator": bool(
            (candidate_actions or restage_commands)
            and membership_audit["remaining_matches_projected_source"]
            and not protected
        ),
        "apply_performed": False,
    }


def _assert_database(alias: str) -> None:
    from django.conf import settings

    database = settings.DATABASES.get(alias)
    if database is None:
        raise RuntimeError(f"missing database alias: {alias}")
    for key, expected in (("HOST", EXPECTED_DB_HOST), ("PORT", EXPECTED_DB_PORT), ("NAME", EXPECTED_DB_NAME)):
        if str(database.get(key) or "") != expected:
            raise RuntimeError(f"expected {alias}.{key}={expected}")


def load_inputs(*, alias: str, corpus_id: str, tickers: Sequence[str]) -> tuple[list[Any], list[Any], list[Any], list[Any]]:
    import django

    django.setup()
    from django.db import connections, transaction
    from ai_knowledge.models import KnowledgeChunk, KnowledgeDocumentVersion, KnowledgeRelationCandidate, KnowledgeRelationSetCoverage

    connection = connections[alias]
    with transaction.atomic(using=alias):
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
        versions = list(
            KnowledgeDocumentVersion.objects.using(alias)
            .filter(document__tenant_key="public", document__corpus_id=corpus_id, document__ticker__in=tickers, is_active=True)
            .select_related("document")
            .order_by("document__ticker", "document__period_end", "version_id")
        )
        version_ids = [version.id for version in versions]
        chunks = list(
            KnowledgeChunk.objects.using(alias)
            .filter(version_id__in=version_ids, searchable=True)
            .only("chunk_id", "version_id", "ordinal", "page_start", "page_end", "content", "content_sha256", "section_path")
            .order_by("version_id", "ordinal", "chunk_id")
        )
        candidates = list(
            KnowledgeRelationCandidate.objects.using(alias)
            .filter(corpus_id=corpus_id, source_version_id__in=version_ids, predicate__in=ORG_PREDICATES)
            .select_related("object", "source_chunk", "source_version__document")
            .order_by("source_version_id", "predicate", "object__canonical_name", "id")
        )
        subject_ids = {candidate.subject_id for candidate in candidates}
        coverages = list(
            KnowledgeRelationSetCoverage.objects.using(alias)
            .filter(corpus_id=corpus_id, subject_id__in=subject_ids, predicate__in=ORG_PREDICATES)
        )
    return versions, chunks, candidates, coverages


def _write_outputs(payload: dict[str, Any], output_dir: Path) -> None:
    if output_dir.exists() and any(output_dir.iterdir()):
        raise RuntimeError(f"output directory must be new or empty: {output_dir}")
    (output_dir / "evidence").mkdir(parents=True, exist_ok=True)
    (output_dir / "gate_artifacts").mkdir(parents=True, exist_ok=True)
    plans = payload["plans"]
    for plan in plans:
        for row in plan["candidate_scope_rows"]:
            evidence = {
                "schema": "ai-knowledge-r3-company-scope-evidence/v1",
                "ticker": plan["ticker"],
                "version_id": plan["version_id"],
                "period_end": plan["period_end"],
                "candidate_id": row["candidate_id"],
                "candidate_name": row["name"],
                "predicate": row["predicate"],
                "scope": row["scope"],
                "source_chunk_id": row["source_chunk_id"],
                "source_row_sha256": row["source_row_sha256"],
                "read_only": True,
            }
            evidence_path = _evidence_path(output_dir, "candidate_scope", row["candidate_id"])
            evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for predicate in ORG_PREDICATES:
            projection = plan["source_projection"][predicate]
            evidence = {
                "schema": "ai-knowledge-r3-company-scope-projection/v1",
                "ticker": plan["ticker"],
                "version_id": plan["version_id"],
                "period_end": plan["period_end"],
                "predicate": predicate,
                "count": projection["count"],
                "rows": projection["rows"],
                "read_only": True,
            }
            evidence_path = _evidence_path(output_dir, f"projection_{predicate.lower()}", plan["version_id"].split(":")[-1][:24])
            evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for action in plan["actions"]["candidate_rejections"]:
            evidence_path = Path(action["artifact"]).parent.parent / "evidence" / f"candidate_scope_{action['candidate_id']}.json"
            artifact = _review_artifact(
                path=Path(action["artifact"]), gate="relation", target_id=action["candidate_id"],
                decision="rejected", reason=action["reason"], evidence_path=evidence_path,
            )
            Path(action["artifact"]).write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        reject = plan["actions"]["coverage_reject_before_restage"]
        accept = plan["actions"]["coverage_acceptance_after_restage"]
        for action, decision, prefix in ((reject, "rejected", "coverage_reject"), (accept, "accepted", "coverage_accept")):
            if not action:
                continue
            evidence_path = _evidence_path(output_dir, "coverage_scope", action["coverage_id"])
            evidence_path.write_text(json.dumps({
                "schema": "ai-knowledge-r3-company-scope-coverage-evidence/v1",
                "plan_ticker": plan["ticker"], "version_id": plan["version_id"],
                "period_end": plan["period_end"], "coverage_id": action["coverage_id"],
                "projected_subsidiary_count": plan["source_projection"][HAS_SUBSIDIARY]["count"],
                "read_only": True,
            }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            artifact = _review_artifact(
                path=Path(action["artifact"]), gate="completeness", target_id=action["coverage_id"],
                decision=decision, reason=action["reason"], evidence_path=evidence_path,
                expected=action.get("expected_cardinality"),
            )
            Path(action["artifact"]).write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output_dir / "reconciliation.json").write_text(json.dumps({**payload, "apply_performed": False}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = [
        "# R3 company-scope reconciliation proposal",
        "",
        f"- Database: `{payload['database']['host']}:{payload['database']['port']}/{payload['database']['name']}`",
        f"- Corpus: `{payload['corpus_id']}`",
        f"- Scope: `{payload['scope']['ticker_count']}` tickers / `{payload['scope']['version_count']}` active versions",
        "- Read-only: `true`; apply performed: `false`",
        "",
        "Actions are proposals for operator review. Accepted/rejected historical rows are protected.",
        "",
    ]
    for plan in plans:
        lines.append(f"## {plan['ticker']} {plan['period_end']} `{plan['version_id']}`")
        lines.append("")
        lines.append(f"Projected company rows: subsidiary={plan['source_projection'][HAS_SUBSIDIARY]['count']}, associate={plan['source_projection'][HAS_ASSOCIATE]['count']}.")
        lines.append(f"Pending candidate rejections: {len(plan['actions']['candidate_rejections'])}; protected terminal/historical: {len(plan['protected_historical_or_terminal_rows'])}.")
        for action in plan["actions"]["candidate_rejections"]:
            lines.append(f"- Reject pending `{action['candidate_id']}` `{action['reason_code']}`; artifact `{action['artifact']}`")
        for command in plan["actions"]["restage_commands"]:
            lines.append(f"- Dry-run restage `{command['predicate']}` projected={command['projected_count']}; inspect before persist.")
        if plan["actions"]["coverage_reject_before_restage"]:
            lines.append(f"- Reject stale pending coverage `{plan['actions']['coverage_reject_before_restage']['coverage_id']}` before restage.")
        lines.append("")
    (output_dir / "reconciliation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--settings-module", default="config.settings_chat_r2_e2e")
    parser.add_argument("--corpus-id", default=DEFAULT_CORPUS_ID)
    parser.add_argument("--ticker", action="append", dest="tickers", default=None)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args(argv)
    os.environ["DJANGO_SETTINGS_MODULE"] = args.settings_module
    import django

    django.setup()
    from ai_knowledge.db_router import knowledge_database_alias

    alias = knowledge_database_alias()
    _assert_database(alias)
    tickers = tuple(sorted({value.upper().strip() for value in (args.tickers or DEFAULT_TICKERS) if value.strip()}))
    versions, chunks, candidates, coverages = load_inputs(alias=alias, corpus_id=args.corpus_id, tickers=tickers)
    chunks_by_version: dict[Any, list[Any]] = defaultdict(list)
    for chunk in chunks:
        chunks_by_version[chunk.version_id].append(chunk)
    candidates_by_version: dict[Any, list[Any]] = defaultdict(list)
    for candidate in candidates:
        candidates_by_version[candidate.source_version_id].append(candidate)
    coverage_by_key = {(coverage.subject_id, coverage.predicate, coverage.reporting_period_end): coverage for coverage in coverages}
    plans: list[dict[str, Any]] = []
    for version in versions:
        version_candidates = candidates_by_version.get(version.id, [])
        subject_ids = {candidate.subject_id for candidate in version_candidates}
        for subject_id in sorted(subject_ids, key=str):
            scoped_candidates = [candidate for candidate in version_candidates if candidate.subject_id == subject_id]
            coverage = next(
                (coverage for coverage in coverages if coverage.subject_id == subject_id and coverage.predicate == HAS_SUBSIDIARY and coverage.reporting_period_end == version.document.period_end),
                None,
            )
            plans.append(build_reconciliation_actions(version=version, candidates=scoped_candidates, coverage=coverage, chunks=chunks_by_version.get(version.id, []), output_dir=args.output_dir))
    payload = {
        "schema": RESULT_SCHEMA,
        "reviewer_id": REVIEWER_ID,
        "database": {"settings_module": args.settings_module, "alias": alias, "host": EXPECTED_DB_HOST, "port": EXPECTED_DB_PORT, "name": EXPECTED_DB_NAME, "read_only": True},
        "corpus_id": args.corpus_id,
        "scope": {"tickers": list(tickers), "ticker_count": len({version.document.ticker for version in versions}), "version_count": len(versions), "plan_count": len(plans)},
        "plans": plans,
        "apply_performed": False,
    }
    _write_outputs(payload, args.output_dir)
    print(json.dumps({"schema": RESULT_SCHEMA, "plan_count": len(plans), "output_dir": str(args.output_dir.resolve()), "apply_performed": False}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
