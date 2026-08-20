"""
Import policy data from JSON fixture into database.

Usage:
    python manage.py import_policies
    python manage.py import_policies --fixture path/to/policies.json
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from policies.models import PolicyCategory, Policy


class Command(BaseCommand):
    help = 'Import policy categories and policies from JSON fixture'

    def add_arguments(self, parser):
        parser.add_argument(
            '--fixture',
            type=str,
            default=None,
            help='Path to policies.json fixture (default: policies/fixtures/policies.json)',
        )

    def handle(self, *args, **options):
        fixture_path = options['fixture']
        if fixture_path is None:
            fixture_path = Path(__file__).resolve().parent.parent.parent / 'fixtures' / 'policies.json'
        else:
            fixture_path = Path(fixture_path)

        if not fixture_path.exists():
            self.stderr.write(self.style.ERROR(f'Fixture not found: {fixture_path}'))
            self.stderr.write(self.style.NOTICE(
                'Run the export script first:\n'
                '  node --import tsx frontend/scripts/export-policies.mjs'
            ))
            return

        with open(fixture_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        categories = data.get('categories', [])
        policies = data.get('policies', [])

        self.stdout.write(f'Loading {len(categories)} categories and {len(policies)} policies...')

        with transaction.atomic():
            # Upsert categories
            cat_created = 0
            cat_updated = 0
            for cat in categories:
                _, created = PolicyCategory.objects.update_or_create(
                    code=cat['code'],
                    defaults={
                        'label': cat['label'],
                        'color': cat['color'],
                        'text_color': cat['text_color'],
                        'sort_order': cat.get('sort_order', 0),
                    },
                )
                if created:
                    cat_created += 1
                else:
                    cat_updated += 1

            # Upsert policies
            pol_created = 0
            pol_updated = 0
            for pol in policies:
                # Do not force-republish drafts on re-import: only set is_published
                # when the fixture explicitly includes the key. On create without key,
                # model default True applies (public).
                defaults = {
                    'legal_ref': pol['legal_ref'],
                    'category_id': pol['category_code'],
                    'effective_date': pol['effective_date'],
                    'end_date': pol.get('end_date'),
                    'source_url': pol['source_url'],
                    'extra_sources': pol.get('extra_sources', []),
                    'impact_sectors': pol.get('impact_sectors', []),
                    'title': pol['title'],
                    'one_liner': pol['one_liner'],
                    'context': pol['context'],
                    'key_provisions': pol['key_provisions'],
                    'impact': pol['impact'],
                    'conclusion': pol['conclusion'],
                    'affected_groups': pol.get('affected_groups', {}),
                    'opportunity_sectors': pol.get('opportunity_sectors', {}),
                }
                if 'is_published' in pol:
                    defaults['is_published'] = bool(pol['is_published'])
                _, created = Policy.objects.update_or_create(
                    id=pol['id'],
                    defaults=defaults,
                )
                if created:
                    pol_created += 1
                else:
                    pol_updated += 1

        self.stdout.write(self.style.SUCCESS(
            f'Categories: {cat_created} created, {cat_updated} updated\n'
            f'Policies:   {pol_created} created, {pol_updated} updated'
        ))
