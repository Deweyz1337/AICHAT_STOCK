"""Single owned Django child for P5 native-v2 process-loss boundaries."""
from __future__ import annotations

# Boundary failures must produce a bounded diagnostic and nonzero exit so the
# supervisor can reap only this owned Popen handle.
# ruff: noqa: BLE001
import argparse
import hashlib
import json
import os
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
RUNS_ROOT = ROOT / "output" / "r4_sustained_20261011_to20261012" / "p5_soak_runs"
SAFE_ENV_KEYS = frozenset({
    "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP",
    "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA",
    "DJANGO_SETTINGS_MODULE", "R4_TEST_PG_PORT", "R4_TEST_PG_DB",
})
NO_WINDOW = getattr(__import__("subprocess"), "CREATE_NO_WINDOW", 0)
UTC = timezone.utc


class ChildBoundaryError(RuntimeError):
    pass


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _checked_contained(path: Path, boundary: Path) -> Path:
    path_abs = Path(os.path.abspath(path))
    boundary_abs = Path(os.path.abspath(boundary))
    if path_abs == boundary_abs or not path_abs.is_relative_to(boundary_abs):
        raise ChildBoundaryError("child output path escaped its owned run directory")
    resolved_boundary = boundary_abs.resolve(strict=True)
    resolved_path = path_abs.resolve(strict=False)
    if resolved_path == resolved_boundary or not resolved_path.is_relative_to(resolved_boundary):
        raise ChildBoundaryError("child output path resolved outside its owned run directory")
    reparse_flag = getattr(__import__("stat"), "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    current = boundary_abs
    for part in path_abs.relative_to(boundary_abs).parts:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        stat_module = __import__("stat")
        if stat_module.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & reparse_flag:
            raise ChildBoundaryError("child output path contains a reparse point")
    return path_abs


def _write_ack(path: Path, payload: dict) -> None:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())


def _pause_at_boundary(
    *,
    stage: str,
    args,
    case,
    attempt_id: str | None,
    extra: dict,
) -> None:
    ack_path = Path(args.ack_path)
    ack_path = _checked_contained(ack_path, Path(args.child_dir))
    run_dir = Path(args.run_dir).resolve(strict=True)
    if not run_dir.is_relative_to(RUNS_ROOT.resolve(strict=True)):
        raise ChildBoundaryError("crash child run directory is outside the P5 root")
    payload = {
        "schema_version": "r4-p5-owned-child-ack/v1",
        "nonce": args.nonce,
        "run_id": case.run_id,
        "attempt_id": attempt_id,
        "stage": stage,
        "pid": os.getpid(),
        "at_utc": datetime.now(UTC).isoformat(),
        "script_sha256": _sha256_file(Path(__file__)),
        "source_spec_sha256": hashlib.sha256(args.source_spec.encode("utf-8")).hexdigest(),
        "witness": extra,
    }
    _write_ack(ack_path, payload)
    # This process is intentionally paused after a committed boundary. The
    # parent verifies PostgreSQL independently, then kills this exact Popen.
    deadline = time.monotonic() + args.pause_timeout_seconds
    while time.monotonic() < deadline:
        threading.Event().wait(0.2)
    raise ChildBoundaryError("owned child pause watchdog elapsed before parent process loss")


def _latest_attempt_witness(run_id: str, step_id: str) -> dict:
    from ai_chat.research_store.models import ResearchStepAttempt
    from ai_chat.research_store.models import ResearchUsage as UsageRecord

    attempt = ResearchStepAttempt.objects.filter(run_id=run_id, step_id=step_id).order_by("-ordinal").first()
    if attempt is None:
        raise ChildBoundaryError(f"expected durable {step_id} attempt is missing")
    return {
        "attempt_id": str(attempt.pk),
        "step_id": attempt.step_id,
        "ordinal": attempt.ordinal,
        "state": attempt.state,
        "cost_outcome": attempt.cost_outcome,
        "actual_cost": str(attempt.actual_cost) if attempt.actual_cost is not None else None,
        "actual_usage": attempt.actual_usage,
        "output_payload": attempt.output_payload,
        "usage_rows": UsageRecord.objects.filter(attempt=attempt).count(),
    }


def _pause_after_model_entry(*, args, case, extra: dict) -> None:
    from ai_chat.tests_research_prepared_soak import invocation_count

    model_entry_count = invocation_count(Path(args.journal_path), case.run_id)
    if model_entry_count != 1 or extra.get("model_entry_count") != 1:
        raise ChildBoundaryError("dispatch-loss boundary lacks exactly one fsynced model-entry marker")
    attempt = _latest_attempt_witness(case.run_id, "finalize")
    _pause_at_boundary(
        stage="after_dispatch_after_model_entry",
        args=args,
        case=case,
        attempt_id=attempt["attempt_id"],
        extra={**extra, "model_entry_count": model_entry_count, "attempt": attempt},
    )


def _run(args) -> int:
    unexpected = sorted(set(os.environ) - SAFE_ENV_KEYS)
    if unexpected:
        raise ChildBoundaryError(f"child received non-allowlisted environment keys: {unexpected}")
    if os.environ.get("DJANGO_SETTINGS_MODULE") != "config.settings_research_test":
        raise ChildBoundaryError("child settings identity must be config.settings_research_test")
    try:
        port = int(os.environ["R4_TEST_PG_PORT"])
    except (KeyError, ValueError) as exc:
        raise ChildBoundaryError("child lacks the explicit owned PostgreSQL port") from exc
    if not 1024 <= port <= 65535 or os.environ.get("R4_TEST_PG_DB") != "r4_isolated":
        raise ChildBoundaryError("child database binding does not identify the owned R4 profile")
    if not uuid.UUID(args.nonce):
        raise ChildBoundaryError("child nonce must be a canonical UUID")

    sys.path.insert(0, str(BACKEND))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_research_test")
    import django

    django.setup()

    from ai_chat.application.research.prepared_pipeline import PreparedResearchPipeline
    from ai_chat.infrastructure.research_prepared_repository import (
        ResearchPreparedRepository,
    )
    from ai_chat.research_store.models import (
        ChatResearchRun,
        PublishedResearchArtifact,
        ResearchEvent,
        ResearchOwner,
        ResearchSettlement,
        ResearchStepAttempt,
    )
    from ai_chat.tests_research_prepared_soak import (
        JournaledSelectionDouble,
        SyntheticSourceSpec,
        isolated_profile,
        reopen_synthetic_case,
        utc_now,
    )

    source_spec = SyntheticSourceSpec.from_dict(json.loads(args.source_spec))
    child_dir = Path(args.child_dir).resolve(strict=True)
    run_dir = Path(args.run_dir).resolve(strict=True)
    if not child_dir.is_relative_to(run_dir) or not run_dir.is_relative_to(RUNS_ROOT.resolve(strict=True)):
        raise ChildBoundaryError("child or run directory escaped its owned UUID root")
    ack_path = _checked_contained(Path(args.ack_path), child_dir)
    if ack_path.exists():
        raise ChildBoundaryError("parent-created ACK path must not already exist")

    with isolated_profile():
        run = ChatResearchRun.objects.get(pk=args.run_id)
        case = reopen_synthetic_case(args.run_id, source_spec)
        owner_row = ResearchOwner.objects.get(
            tenant_id=case.authority.tenant_id,
            principal_id=case.authority.principal_id,
        )
        if run.owner_id != owner_row.pk or run.request_payload["preparation_id"] != case.snapshot.preparation_id:
            raise ChildBoundaryError("child case identity differs from the stored native run")
        repository = ResearchPreparedRepository(test_double_allowed=True)
        pipeline = PreparedResearchPipeline(
            repository,
            case.preparations,
            case.source,
            JournaledSelectionDouble(
                journal_path=Path(args.journal_path),
                run_id=case.run_id,
                pause_after_model_entry=(
                    lambda extra: _pause_after_model_entry(
                        args=args, case=case, extra=extra,
                    )
                ) if args.phase == "after_dispatch" else None,
            ),
            test_double_allowed=True,
        )

        if args.phase == "after_confirmed":
            original_resolve = repository.resolve_prepared_attempt

            def resolve_then_pause(*call_args, **kwargs):
                result = original_resolve(*call_args, **kwargs)
                attempt_id = str(call_args[2])
                attempt = ResearchStepAttempt.objects.get(pk=attempt_id)
                if attempt.step_id == "finalize":
                    witness = _latest_attempt_witness(case.run_id, "finalize")
                    if witness["cost_outcome"] != "confirmed" or witness["usage_rows"] != 1 or witness["output_payload"] is None:
                        raise ChildBoundaryError("confirmed receipt boundary lacks durable usage and output")
                    checkpoint = __import__(
                        "ai_chat.research_store.models", fromlist=["ResearchCheckpoint"]
                    ).ResearchCheckpoint.objects.filter(run_id=case.run_id).order_by("-sequence").first()
                    if checkpoint is None or "finalize" in checkpoint.payload["completed_step_ids"]:
                        raise ChildBoundaryError("confirmed receipt pause occurred after final checkpoint")
                    _pause_at_boundary(
                        stage="after_confirmed",
                        args=args,
                        case=case,
                        attempt_id=attempt_id,
                        extra={
                            "attempt": witness,
                            "checkpoint_sequence": checkpoint.sequence,
                            "checkpoint_completed_step_ids": checkpoint.payload["completed_step_ids"],
                        },
                    )
                return result

            repository.resolve_prepared_attempt = resolve_then_pause

        elif args.phase == "after_publish":
            original_publish = repository.publish_prepared

            def publish_then_pause(*call_args, **kwargs):
                artifact_id = original_publish(*call_args, **kwargs)
                artifact = PublishedResearchArtifact.objects.get(pk=artifact_id)
                run_row = ChatResearchRun.objects.get(pk=case.run_id)
                completed_events = ResearchEvent.objects.filter(run_id=case.run_id, event_type="completed").count()
                settlement = ResearchSettlement.objects.filter(reservation__run_id=case.run_id).first()
                if run_row.state != "completed" or completed_events != 1 or settlement is None:
                    raise ChildBoundaryError("publication pause lacks artifact, event or atomic settlement")
                _pause_at_boundary(
                    stage="after_publish",
                    args=args,
                    case=case,
                    attempt_id=None,
                    extra={
                        "artifact_id": str(artifact.pk),
                        "artifact_hash": artifact.content_hash,
                        "completed_events": completed_events,
                        "settlement_id": str(settlement.pk),
                        "settlement_charge": str(settlement.confirmed_charge),
                    },
                )
                return artifact_id

            repository.publish_prepared = publish_then_pause

        pipeline.execute(case.run_id, case.authority, clock=utc_now)
        # Reaching this point means the parent failed to kill the child at the
        # durable boundary; retain an explicit nonzero result rather than call
        # process survival a successful fault test.
        raise ChildBoundaryError("pipeline completed without the required process-loss boundary")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--phase", choices=("after_dispatch", "after_confirmed", "after_publish"), required=True)
    parser.add_argument("--nonce", required=True)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--child-dir", required=True)
    parser.add_argument("--ack-path", required=True)
    parser.add_argument("--journal-path", required=True)
    parser.add_argument("--source-spec", required=True)
    parser.add_argument("--pause-timeout-seconds", type=int, default=3600)
    args = parser.parse_args()
    if not 30 <= args.pause_timeout_seconds <= 7200:
        parser.error("pause timeout must be between 30 and 7200 seconds")
    try:
        return _run(args)
    except BaseException as exc:
        print(json.dumps({"child_error": type(exc).__name__, "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
