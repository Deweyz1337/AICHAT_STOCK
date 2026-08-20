"""
health_refresh_scores: Manually refresh health scoring materialized views

Usage:
    python manage.py health_refresh_scores           # Only if pending changes
    python manage.py health_refresh_scores --force    # Force refresh all MVs
"""
from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = 'Refresh health scoring materialized views'

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true', help='Force refresh even without pending changes')

    def handle(self, *args, **options):
        force = options['force']
        self.stdout.write(f'Refreshing scores (force={force})...')

        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT * FROM refresh_scores(force_all := %s)", [force])
                rows = cursor.fetchall()
                for action, detail in rows:
                    self.stdout.write(f'  [{action}] {detail}')

            self.stdout.write(self.style.SUCCESS('Done'))
        except Exception as e:
            self.stderr.write(self.style.ERROR(f'Error: {e}'))
            self.stderr.write('Have you run health_scoring_pipeline.sql on the database?')
