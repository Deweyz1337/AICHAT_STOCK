from __future__ import annotations

import json

from celery import current_app
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from ai_chat.runtime import runtime_status, validate_runtime_config


class Command(BaseCommand):
    help = "Validate Chat v2 configuration and probe its database/cache/broker dependencies."

    def add_arguments(self, parser):
        parser.add_argument(
            "--require-worker",
            action="store_true",
            help="Require at least one responsive Celery worker on the configured broker.",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            help="Print a machine-readable status payload.",
        )

    def handle(self, *args, **options):
        config_errors = validate_runtime_config(settings)
        status = runtime_status()
        worker_names: list[str] = []
        queue_workers: list[str] = []
        configured_queue = str(getattr(settings, "AI_CHAT_CELERY_QUEUE", "")).strip()
        worker_required = bool(options["require_worker"] or status["worker_required"])
        if worker_required and status["broker"]["ok"]:
            try:
                inspector = current_app.control.inspect(timeout=1)
                responses = inspector.ping() or {}
                worker_names = sorted(str(name) for name in responses)
                active_queues = inspector.active_queues() or {}
                for worker_name, queues in active_queues.items():
                    names = {
                        str(queue.get("name"))
                        for queue in (queues or [])
                        if isinstance(queue, dict)
                    }
                    if configured_queue in names:
                        queue_workers.append(str(worker_name))
            except Exception as exc:  # pragma: no cover - broker-specific
                status["worker_probe_error"] = type(exc).__name__
        worker_ok = bool(worker_names) and bool(queue_workers) if worker_required else True
        status["workers"] = {
            "ok": worker_ok,
            "names": worker_names,
            "queue": configured_queue,
            "queue_workers": sorted(queue_workers),
        }
        status["ready"] = bool(status["ready"] and not config_errors and status["workers"]["ok"])
        payload = {"config_errors": config_errors, **status}
        if options["json"]:
            self.stdout.write(json.dumps(payload, sort_keys=True))
        else:
            self.stdout.write(f"chat_runtime_ready={payload['ready']}")
            self.stdout.write(f"database_ok={payload['database']['ok']} cache_ok={payload['cache']['ok']} broker_ok={payload['broker']['ok']}")
            self.stdout.write(f"workers={','.join(worker_names) if worker_names else 'none'}")
            for error in config_errors:
                self.stderr.write(f"config_error={error}")
        if not payload["ready"]:
            raise CommandError("Chat runtime is not ready; see the dependency/configuration details above.")
