import json
import os

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from companies.models import ICBLevel2
from financials.models import IndustryProfileMapping, IndustryWeight, MetricPillarMapping


def profile_business_type(profile_name: str) -> int:
    """Map scoring profile -> business_type."""
    if profile_name == "ngan_hang":
        return 3
    if profile_name == "dich_vu_tai_chinh":
        return 2
    if profile_name == "bao_hiem":
        return 5
    return 1


# Canonical ICB Level 2 ids used by companies table.
# This prevents accidental creation of duplicate ICBLevel2 rows by near-identical names.
ICB_LEVEL2_PROFILE_BY_ID = {
    1: "hang_ca_nhan_gia_dung",
    2: "hoa_chat",
    3: "tai_nguyen_co_ban",
    4: "thuc_pham_do_uong",
    5: "dich_vu_tai_chinh",
    6: "bat_dong_san",
    7: "ngan_hang",
    8: "vien_thong",
    9: "bao_hiem",
    10: "hang_dich_vu_cong_nghiep",
    11: "xay_dung_vat_lieu",
    12: "truyen_thong",
    13: "ban_le",
    14: "y_te",
    15: "dien_nuoc_xang_dau",
    16: "du_lich_giai_tri",
    17: "dau_khi",
    18: "cong_nghe_thong_tin",
    19: "o_to_phu_tung",
}


class Command(BaseCommand):
    help = "Import scoring profiles and metric mappings from JSON to DB"

    def handle(self, *args, **kwargs):
        json_path = os.path.join(
            settings.BASE_DIR, "..", "docs", "health_scoring", "scoring_profiles.json"
        )

        if not os.path.exists(json_path):
            self.stdout.write(self.style.ERROR(f"File not found: {json_path}"))
            return

        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        with transaction.atomic():
            # 1) Reset config tables
            MetricPillarMapping.objects.all().delete()
            IndustryProfileMapping.objects.all().delete()
            IndustryWeight.objects.all().delete()

            # 2) Import metric -> pillar mapping by profile
            metric_rows = 0
            for profile_name, profile_data in data.items():
                if profile_name.startswith("_"):
                    continue

                self.stdout.write(f"Processing profile: {profile_name}")
                b_type = profile_business_type(profile_name)

                for pillar_key, pillar_info in profile_data.get("pillars", {}).items():
                    metrics = pillar_info.get("metrics", [])
                    per_metric_weight = (1.0 / len(metrics)) if metrics else 0.0
                    for metric_name in metrics:
                        MetricPillarMapping.objects.create(
                            profile_name=profile_name,
                            metric_name=metric_name,
                            pillar=pillar_key,
                            weight=per_metric_weight,
                            business_type=b_type,
                        )
                        metric_rows += 1

            # 3) Import industry profile + industry weights by canonical ICB Level 2 ids
            mapped_count = 0
            missing_icb_ids = []
            for icb_level2_id, profile_name in ICB_LEVEL2_PROFILE_BY_ID.items():
                icb_instance = ICBLevel2.objects.filter(id=icb_level2_id).first()
                if not icb_instance:
                    missing_icb_ids.append(icb_level2_id)
                    continue

                IndustryProfileMapping.objects.update_or_create(
                    icb_level2=icb_instance,
                    defaults={"profile_name": profile_name},
                )

                profile_data = data.get(profile_name)
                if profile_data:
                    pillars = profile_data.get("pillars", {})
                    IndustryWeight.objects.update_or_create(
                        icb_level2=icb_instance,
                        defaults={
                            "profitability_weight": pillars.get("profitability", {}).get("weight", 20),
                            "growth_weight": pillars.get("growth", {}).get("weight", 20),
                            "leverage_weight": pillars.get("leverage", {}).get("weight", 20),
                            "efficiency_weight": pillars.get("efficiency", {}).get("weight", 20),
                            "valuation_weight": pillars.get("valuation", {}).get("weight", 20),
                        },
                    )
                mapped_count += 1

            self.stdout.write(
                self.style.SUCCESS(
                    f"Imported metric mappings: {metric_rows}, industry mappings: {mapped_count}"
                )
            )
            if missing_icb_ids:
                self.stdout.write(
                    self.style.WARNING(
                        f"Missing ICB Level 2 ids (skipped): {missing_icb_ids}"
                    )
                )
