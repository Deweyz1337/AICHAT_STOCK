"""Internal live worker shares the durable queue/fencing implementation."""
from django.conf import settings
from django.core.management.base import CommandError
from django.utils import timezone
from ai_chat.application.research.live import live_services, requirements_for
from ai_chat.domain.research_contracts import ResearchRequest
from .research_fixture_worker import Command as FixtureCommand


class Command(FixtureCommand):
    help = "Run bounded internal R4 jobs using approved real sources and a dedicated provider configuration"

    def validate_mode(self):
        if getattr(settings, "RESEARCH_SOURCE_ONLY_MODE", False):
            raise CommandError("Source-only R4 settings cannot dispatch or recover model jobs")
        if not settings.RESEARCH_ENABLED or not getattr(settings, "RESEARCH_LIVE_MODE", False) or settings.RESEARCH_FIXTURE_MODE:
            raise CommandError("Explicit live R4 settings are required")

    def services(self, repository, authority, run):
        pipeline, _ = live_services(repository, authority, settings=settings)
        return pipeline, requirements_for(ResearchRequest.from_dict(run.request_payload))

    def contract_failure(self, repository, run, authority, exc):
        # Lease/cancellation/epoch recovery owns these races. Every other
        # terminal error closes this attempt set; unknown economics stay held.
        if exc.code not in {"stale_lease", "authorization_changed", "deadline_exceeded", "cancelled"}:
            reason = "source_forbidden" if exc.code == "source_forbidden" else "dependency_error"
            repository.terminate(str(run.pk), authority, state="failed", reason_code=reason, now=timezone.now())
            repository.settle(str(run.pk), authority)
        self.stdout.write(f"{run.pk}: {exc.code}")
