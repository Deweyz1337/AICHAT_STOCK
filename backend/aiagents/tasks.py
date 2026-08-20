import logging

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from aiagents.costing import refresh_run_cost
from aiagents.models import AnalysisResult, AnalysisRun
from aiagents.phase_events import emit_phase_event
from aiagents.runtime import run_tradingagents_analysis


logger = logging.getLogger(__name__)


def run_tradingagents_for_run(run: AnalysisRun) -> dict:
    return run_tradingagents_analysis(run)


def _terminal_run_result(run_id: str) -> dict | None:
    status = AnalysisRun.objects.filter(id=run_id).values_list("status", flat=True).first()
    if status in {
        AnalysisRun.Status.COMPLETED,
        AnalysisRun.Status.FAILED,
        AnalysisRun.Status.CANCELLED,
    }:
        return {"status": status}
    return None


def _mark_provider_capacity_exhausted(run_id: str) -> dict:
    """Finish a non-terminal run when Celery can no longer retry capacity."""

    with transaction.atomic():
        run = AnalysisRun.objects.select_for_update().get(id=run_id)
        if run.status in {
            AnalysisRun.Status.COMPLETED,
            AnalysisRun.Status.FAILED,
            AnalysisRun.Status.CANCELLED,
        }:
            return {"status": run.status}
        run.status = AnalysisRun.Status.FAILED
        run.error_code = "LLM_CAPACITY_EXHAUSTED"
        run.error_message = "AI capacity remained unavailable after all retry attempts."
        run.completed_at = timezone.now()
        run.save(update_fields=["status", "error_code", "error_message", "completed_at", "updated_at"])
        emit_phase_event(
            run,
            "run.failed",
            message=run.error_message,
            payload={"error_code": run.error_code},
        )
        return {"status": run.status, "error_code": run.error_code}


def _execute_analysis_task(self, run_id: str):
    with transaction.atomic():
        run = AnalysisRun.objects.select_for_update().get(id=run_id)
        if run.status in {
            AnalysisRun.Status.COMPLETED,
            AnalysisRun.Status.FAILED,
            AnalysisRun.Status.CANCELLED,
        }:
            return {"status": run.status}
        run.status = AnalysisRun.Status.RUNNING
        run.task_id = getattr(self.request, "id", "") or run.task_id
        run.started_at = run.started_at or timezone.now()
        run.save(update_fields=["status", "task_id", "started_at", "updated_at"])
        emit_phase_event(run, "run.running")

    try:
        payload = run_tradingagents_for_run(run)
        with transaction.atomic():
            run = AnalysisRun.objects.select_for_update().get(id=run_id)
            AnalysisResult.objects.update_or_create(
                analysis_run=run,
                defaults={
                    "final_decision": payload["final_decision"],
                    "decision_label": payload["decision_label"],
                    # Decimal mapped from low|medium|high (see confidence_score_from_label).
                    "confidence": payload.get("confidence"),
                    "summary_markdown": payload["summary_markdown"],
                    "full_report_markdown": payload["full_report_markdown"],
                    "report_sections": payload.get("report_sections", {}),
                    "final_state": payload["final_state"],
                    "data_sources": payload["data_sources"],
                },
            )
            run.status = AnalysisRun.Status.COMPLETED
            run.data_sources = payload["data_sources"]
            run.completed_at = timezone.now()
            run.save(update_fields=["status", "data_sources", "completed_at", "updated_at"])
            refresh_run_cost(run)
            emit_phase_event(run, "run.completed")
        return {"status": AnalysisRun.Status.COMPLETED}
    except Exception as exc:
        logger.exception("AI analysis failed", extra={"analysis_run_id": run_id})
        with transaction.atomic():
            run = AnalysisRun.objects.select_for_update().get(id=run_id)
            run.status = AnalysisRun.Status.FAILED
            run.error_code = "INTERNAL_ERROR"
            run.error_message = "Unable to complete AI analysis."
            run.completed_at = timezone.now()
            run.save(update_fields=["status", "error_code", "error_message", "completed_at", "updated_at"])
            emit_phase_event(
                run,
                "run.failed",
                message=run.error_message,
                payload={"error_code": run.error_code},
            )
        raise exc


@shared_task(
    bind=True,
    soft_time_limit=getattr(settings, "AI_TASK_SOFT_TIME_LIMIT", 900),
    time_limit=getattr(settings, "AI_TASK_TIME_LIMIT", 960),
    max_retries=getattr(settings, "AI_LLM_CAPACITY_RETRY_MAX", 40),
)
def run_analysis_task(self, run_id: str):
    """Run one AnalysisRun while holding the TradingAgents provider pool."""

    from aiagents.provider_capacity import (
        ProviderCapacityBusy,
        ProviderCapacityUnavailable,
        acquire_provider_capacity,
        release_provider_capacity,
    )

    lease = None
    try:
        lease = acquire_provider_capacity("tradingagents")
    except (ProviderCapacityBusy, ProviderCapacityUnavailable) as exc:
        terminal_result = _terminal_run_result(run_id)
        if terminal_result is not None:
            return terminal_result

        retries = int(getattr(self.request, "retries", 0) or 0)
        configured_max = getattr(self, "max_retries", None)
        max_retries = int(
            configured_max
            if configured_max is not None
            else getattr(settings, "AI_LLM_CAPACITY_RETRY_MAX", 40)
        )
        if retries >= max_retries:
            logger.error(
                "Trading Agents provider capacity retries exhausted",
                extra={"analysis_run_id": run_id, "retries": retries},
            )
            exhausted_result = _mark_provider_capacity_exhausted(run_id)
            if exhausted_result["status"] != AnalysisRun.Status.FAILED:
                return exhausted_result
            raise

        logger.info(
            "Trading Agents waiting for provider capacity",
            extra={"analysis_run_id": run_id, "retries": retries, "reason": str(exc)},
        )
        raise self.retry(
            exc=exc,
            countdown=int(getattr(settings, "AI_LLM_CAPACITY_RETRY_DELAY_SEC", 15)),
        )

    try:
        return _execute_analysis_task(self, run_id)
    finally:
        release_provider_capacity(lease)
