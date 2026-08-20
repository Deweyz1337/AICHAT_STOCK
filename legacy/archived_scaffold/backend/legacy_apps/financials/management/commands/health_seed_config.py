"""
health_seed_config: Load scoring_profiles.json → populate config tables

Usage:
    python manage.py health_seed_config
    python manage.py health_seed_config --clear  (wipe + re-seed)
"""
import json
from pathlib import Path
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from companies.models import ICBLevel2
from financials.models import (
    IndustryProfileMapping,
    MetricPillarMapping,
    InverseMetric,
    IndustryWeight,
)
from financials.scoring_profiles_data import SCORING_PROFILES


INVERSE_METRICS = [
    'Tỷ số Nợ trên Vốn chủ sở hữu',
    'Tỷ số Nợ trên Tổng tài sản',
    'Tỷ số Nợ vay trên Tổng tài sản',
    'Thời gian thu tiền khách hàng bình quân',
    'Thời gian tồn kho bình quân',
    'Chỉ số giá thị trường trên thu nhập (P/E)',
    'Chỉ số giá thị trường trên giá trị sổ sách (P/B)',
    'Giá trị doanh nghiệp trên lợi nhuận trước thuế, khấu hao và lãi vay (EV/EBITDA)',
    'Chỉ số giá thị trường trên doanh thu thuần (P/S)',
    'Giá vốn hàng bán/Doanh thu thuần',
    'Chi phí bán hàng/Doanh thu thuần',
    'Chi phí lãi vay/Doanh thu thuần',
    'Hàng tồn kho/Tài sản ngắn hạn',
    'Tỷ lệ chi phí hoạt động/Tổng thu nhập HĐKD trước dự phòng (CIR)',
    'Tỷ lệ chi phí hình thành Tài sản Có sinh lãi (COF)',
    'Dự phòng rủi ro tín dụng/Tổng dư nợ',
    'Dư nợ cho vay khách hàng/Tổng vốn huy động (LDR)',
]


class Command(BaseCommand):
    help = 'Load SCORING_PROFILES into config tables'

    def add_arguments(self, parser):
        parser.add_argument('--clear', action='store_true', help='Wipe config tables before seeding')

    def handle(self, *args, **options):
        if options['clear']:
            self.stdout.write('Clearing existing config...')
            IndustryProfileMapping.objects.all().delete()
            MetricPillarMapping.objects.all().delete()
            InverseMetric.objects.all().delete()
            IndustryWeight.objects.all().delete()

        with transaction.atomic():
            self._seed_inverse_metrics()
            self._seed_profiles(SCORING_PROFILES)

        self.stdout.write(self.style.SUCCESS('Config seeded successfully'))

    def _seed_inverse_metrics(self):
        created = 0
        for name in INVERSE_METRICS:
            _, is_new = InverseMetric.objects.get_or_create(metric_name=name)
            if is_new:
                created += 1
        self.stdout.write(f'  Inverse metrics: {created} created, {len(INVERSE_METRICS) - created} existed')

    def _seed_profiles(self, profiles):
        profile_count = 0
        mapping_count = 0
        weight_count = 0

        for profile_name, profile_data in profiles.items():
            if profile_name.startswith('_'):
                continue

            pillars = profile_data.get('pillars', {})
            if not pillars:
                continue

            profile_count += 1

            # Seed metric → pillar mapping
            for pillar_name, pillar_data in pillars.items():
                metrics = pillar_data.get('metrics', [])
                n = len(metrics)
                if n == 0:
                    continue

                # Equal weight within pillar (1.0 / number of metrics)
                per_metric_weight = Decimal('1.0') / Decimal(str(n))

                for metric_name in metrics:
                    _, is_new = MetricPillarMapping.objects.get_or_create(
                        profile_name=profile_name,
                        metric_name=metric_name,
                        pillar=pillar_name,
                        defaults={'weight': round(per_metric_weight, 3)},
                    )
                    if is_new:
                        mapping_count += 1

            # Seed industry weights (need ICBLevel2 mapping)
            self._seed_industry_mapping_and_weights(profile_name, pillars)
            weight_count += 1

        self.stdout.write(f'  Profiles: {profile_count}')
        self.stdout.write(f'  Metric-pillar mappings: {mapping_count} created')
        self.stdout.write(f'  Industry weight configs: {weight_count}')

    def _seed_industry_mapping_and_weights(self, profile_name, pillars):
        """Try to map profile_name to existing ICBLevel2 entries"""
        # Find ICBLevel2 by matching name patterns
        icb_entries = self._find_icb_for_profile(profile_name)

        weights = {
            'profitability_weight': pillars.get('profitability', {}).get('weight', 20),
            'growth_weight': pillars.get('growth', {}).get('weight', 20),
            'leverage_weight': pillars.get('leverage', {}).get('weight', 20),
            'efficiency_weight': pillars.get('efficiency', {}).get('weight', 20),
            'valuation_weight': pillars.get('valuation', {}).get('weight', 20),
        }

        for icb in icb_entries:
            IndustryProfileMapping.objects.update_or_create(
                icb_level2=icb,
                defaults={'profile_name': profile_name},
            )
            IndustryWeight.objects.update_or_create(
                icb_level2=icb,
                defaults=weights,
            )

        if not icb_entries:
            self.stdout.write(
                self.style.WARNING(f'    No ICBLevel2 match for profile: {profile_name}')
            )

    def _find_icb_for_profile(self, profile_name):
        """Map profile name → ICBLevel2 entries by name similarity"""
        PROFILE_TO_ICB = {
            'ngan_hang': ['Ngân hàng'],
            'bao_hiem': ['Bảo hiểm'],
            'dich_vu_tai_chinh': ['Dịch vụ tài chính'],
            'bat_dong_san': ['Bất động sản'],
            'xay_dung_vat_lieu': ['Xây dựng', 'Vật liệu xây dựng'],
            'hang_dich_vu_cong_nghiep': ['Hàng & Dịch vụ Công nghiệp', 'Hàng và Dịch vụ Công nghiệp'],
            'thuc_pham_do_uong': ['Thực phẩm', 'Đồ uống'],
            'dien_nuoc_xang_dau': ['Điện', 'Nước', 'Xăng dầu', 'Tiện ích'],
            'tai_nguyen_co_ban': ['Tài nguyên', 'Khoáng sản'],
            'hang_ca_nhan_gia_dung': ['Hàng cá nhân', 'Gia dụng'],
            'hoa_chat': ['Hóa chất'],
            'y_te': ['Y tế'],
            'du_lich_giai_tri': ['Du lịch', 'Giải trí'],
            'truyen_thong': ['Truyền thông'],
            'cong_nghe_thong_tin': ['Công nghệ'],
            'dau_khi': ['Dầu khí', 'Dầu & Khí'],
            'ban_le': ['Bán lẻ'],
            'vien_thong': ['Viễn thông'],
            'o_to_phu_tung': ['Ô tô và phụ tùng', 'Ô tô', 'Phụ tùng'],
        }

        search_terms = PROFILE_TO_ICB.get(profile_name, [])
        results = []
        for term in search_terms:
            matches = ICBLevel2.objects.filter(name__icontains=term)
            results.extend(list(matches))
        return list(set(results))
