from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from ai_chat.domain.research_execution import ResearchAuthority
from ai_chat.infrastructure.research_repository import ResearchRepository
from django.conf import settings


class Command(BaseCommand):
    help = "Provision an existing user in the isolated R4 owner ledger"

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, **options):
        user = get_user_model().objects.filter(username=options["username"]).first()
        if user is None:
            raise CommandError("User does not exist in the research database")
        ResearchRepository(using=getattr(settings, "RESEARCH_DATABASE_ALIAS", "default")).provision_owner(
            ResearchAuthority(f"user:{user.pk}", str(user.pk), 0, 0, True))
        self.stdout.write("Research owner provisioned")
