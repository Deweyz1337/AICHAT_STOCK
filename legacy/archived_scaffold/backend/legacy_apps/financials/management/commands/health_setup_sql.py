"""
health_setup_sql: Execute health scoring SQL pipeline on the database

Usage:
    python manage.py health_setup_sql           # Run both SQL files
    python manage.py health_setup_sql --down     # Rollback (drop objects)
"""
from pathlib import Path
from django.core.management.base import BaseCommand
from django.db import connection

SQL_DIR = Path(__file__).resolve().parent.parent.parent / 'sql'


class Command(BaseCommand):
    help = 'Execute health scoring SQL pipeline files'

    def add_arguments(self, parser):
        parser.add_argument('--down', action='store_true', help='Run rollback instead')

    def handle(self, *args, **options):
        if options['down']:
            files = ['health_scoring_pipeline_down.sql']
        else:
            files = [
                'derived_metrics_engine.sql',
                'health_scoring_pipeline.sql',
            ]

        for filename in files:
            path = SQL_DIR / filename
            if not path.exists():
                self.stderr.write(self.style.ERROR(f'Not found: {path}'))
                continue

            sql = path.read_text(encoding='utf-8')
            self.stdout.write(f'Executing {filename}...')

            try:
                with connection.cursor() as cursor:
                    cursor.execute(sql)
                self.stdout.write(self.style.SUCCESS(f'  ✓ {filename}'))
            except Exception as e:
                self.stderr.write(self.style.ERROR(f'  ✗ {filename}: {e}'))
                return

        self.stdout.write(self.style.SUCCESS('All SQL applied'))
