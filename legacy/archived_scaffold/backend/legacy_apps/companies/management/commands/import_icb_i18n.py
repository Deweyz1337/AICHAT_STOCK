import csv
import os
from django.core.management.base import BaseCommand
from django.db import transaction
from companies.models import ICBLevel1, ICBLevel2, ICBLevel3, ICBLevel4, ICBLevel5


class Command(BaseCommand):
    help = "Import ICB i18n (CN/TW) names from data/icb/icb_i18n/*.csv"

    def handle(self, *args, **options):
        base_path = os.path.join(
            os.path.dirname(__file__),
            '..', '..', '..', '..',
            'data', 'icb', 'icb_i18n'
        )
        base_path = os.path.abspath(base_path)

        files = [
            ('icb_l1_i18n.csv', ICBLevel1),
            ('icb_l2_i18n.csv', ICBLevel2),
            ('icb_l3_i18n.csv', ICBLevel3),
            ('icb_l4_i18n.csv', ICBLevel4),
            ('icb_l5_i18n.csv', ICBLevel5),
        ]

        stats = {}
        missing_samples = {}

        with transaction.atomic():
            for filename, model in files:
                path = os.path.join(base_path, filename)
                if not os.path.exists(path):
                    self.stdout.write(self.style.WARNING(f"Missing file: {path}"))
                    continue

                updated = 0
                skipped = 0
                missing = 0
                missing_names = []

                with open(path, 'r', encoding='utf-8-sig', newline='') as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        name_vi = (row.get('icb_vi') or '').strip()
                        name_cn = (row.get('icb_cn') or '').strip()
                        name_tw = (row.get('icb_tw') or '').strip()

                        if not name_vi:
                            continue

                        try:
                            obj = model.objects.get(name=name_vi)
                        except model.DoesNotExist:
                            missing += 1
                            if len(missing_names) < 10:
                                missing_names.append(name_vi)
                            continue

                        changed = False
                        if name_cn and obj.name_cn != name_cn:
                            obj.name_cn = name_cn
                            changed = True
                        if name_tw and obj.name_tw != name_tw:
                            obj.name_tw = name_tw
                            changed = True

                        if changed:
                            obj.save(update_fields=['name_cn', 'name_tw'])
                            updated += 1
                        else:
                            skipped += 1

                stats[filename] = {
                    'updated': updated,
                    'skipped': skipped,
                    'missing': missing,
                }
                if missing_names:
                    missing_samples[filename] = missing_names

        self.stdout.write(self.style.SUCCESS("ICB i18n import complete."))
        for filename, s in stats.items():
            self.stdout.write(
                f"{filename}: updated={s['updated']} skipped={s['skipped']} missing={s['missing']}"
            )

        if missing_samples:
            self.stdout.write(self.style.WARNING("\nSample missing names:"))
            for filename, names in missing_samples.items():
                self.stdout.write(f"  {filename}: {', '.join(names)}")
