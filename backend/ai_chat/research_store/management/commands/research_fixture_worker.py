"""One bounded pass of the isolated synthetic worker; never starts R3 services."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
import time
import os
from uuid import UUID
from dataclasses import replace

from ai_chat.application.research.local_fixture import fixture_services
from ai_chat.domain.research_contracts import ResearchContractError
from ai_chat.infrastructure.research_repository import ResearchRepository
from ai_chat.research_store.models import ChatResearchRun


class Command(BaseCommand):
    help = "Run one bounded pass of synthetic R4 jobs in the standalone research profile"

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=16)
        parser.add_argument("--watch", action="store_true", help="Repeat bounded passes every second")
        parser.add_argument("--redis-port", type=int, help="Explicit dedicated loopback Redis port")
        parser.add_argument("--queue-namespace", default="r4:local")

    def handle(self, *args, **options):
        self.validate_mode()
        if not 1 <= options["limit"] <= 128:
            raise CommandError("Limit must be 1..128")
        transport = None
        if options["redis_port"]:
            if not 1024 <= options["redis_port"] <= 65535:
                raise CommandError("Redis port must be 1024..65535")
            from redis import Redis
            from ai_chat.infrastructure.research_transport import RedisResearchTransport
            client = Redis(host="127.0.0.1", port=options["redis_port"], decode_responses=True,
                           socket_timeout=2, socket_connect_timeout=2)
            transport = RedisResearchTransport(client, namespace=options["queue_namespace"])
        if options["watch"]:
            try:
                while True:
                    self.run_pass(options["limit"], transport)
                    time.sleep(1)
            except KeyboardInterrupt:
                return
            finally:
                if transport:
                    transport.client.close()
        else:
            try:
                self.run_pass(options["limit"], transport)
            finally:
                if transport:
                    transport.client.close()

    def run_pass(self, limit, transport=None):
        repository = ResearchRepository(using=getattr(settings, "RESEARCH_DATABASE_ALIAS", "default"))
        repository.recover(now=timezone.now())
        if transport is not None:
            repository.dispatch_outbox(transport, now=timezone.now(), limit=limit)
            for _ in range(limit):
                entry = transport.receive(f"fixture-worker:{os.getpid()}")
                if entry is None:
                    break
                entry_id, fields = entry
                try:
                    run_id = UUID(fields.get("run_id", ""))
                except (ValueError, TypeError):
                    transport.acknowledge(entry_id)
                    continue
                run = ChatResearchRun.objects.using(repository.using).filter(pk=run_id).select_related("owner").first()
                if run is not None:
                    self.execute_run(repository, run)
                transport.acknowledge(entry_id)
            return
        runs = ChatResearchRun.objects.using(repository.using).filter(state="queued", cancel_requested=False).select_related("owner").order_by("created_at")[:limit]
        for run in runs:
            self.execute_run(repository, run)

    def execute_run(self, repository, run):
        if run.state in {"completed", "cancelled", "failed", "expired"}:
            return
        authority = repository._authority(run.owner)
        if authority.tenant_id.startswith("user:"):
            from django.contrib.auth import get_user_model
            user = get_user_model().objects.filter(pk=authority.principal_id).first()
            if user is None or not user.is_active:
                current = replace(authority, authorization_epoch=authority.authorization_epoch + 1, allowed=False)
                repository.provision_owner(current)
                repository.terminate(str(run.pk), current, state="failed", reason_code="authorization_changed", now=timezone.now())
                repository.settle(str(run.pk), current)
                return
        try:
            pipeline, requirements = self.services(repository, authority, run)
            artifact_id = pipeline.execute(str(run.pk), authority, requirements, clock=timezone.now)
            self.stdout.write(f"{run.pk}: {'completed' if artifact_id else 'already claimed'}")
        except ResearchContractError as exc:
            # Recovery, not a stale worker, owns terminalization after a
            # cancelled/replaced/expired lease. Keep unknown cost held.
            self.contract_failure(repository, run, authority, exc)

    def validate_mode(self):
        if not settings.RESEARCH_ENABLED or not settings.RESEARCH_FIXTURE_MODE or getattr(settings, "RESEARCH_LIVE_MODE", False):
            raise CommandError("Explicit fixture settings are required")

    def services(self, repository, authority, run):
        pipeline, _, requirements = fixture_services(repository, authority, now=timezone.now())
        return pipeline, requirements

    def contract_failure(self, repository, run, authority, exc):
        self.stdout.write(f"{run.pk}: {exc.code}")
