"""
Detailed analysis: which ticker is missing which norm, in which report_type, which period.
Output: per-ticker detail of missing norm names by report_type + year + period.
CTKH = yearly only.
"""
import os, sys, json, csv, unicodedata
from collections import defaultdict
from itertools import product
from datetime import datetime

# Setup Django environment dynamically based on script location
current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(os.path.dirname(current_dir))
backend_dir = os.path.join(project_root, 'backend')
sys.path.insert(0, backend_dir)

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()

from django.db.models import Count
from companies.models import Company
from financials.models import FinancialReport, ReportNormDefinition, FinancialReportValue

HEALTH_CONFIG_PATH = os.path.join(project_root, 'docs', 'health_scoring', 'final_financial_health_scoring_config_vn.json')
SCORING_PROFILES_PATH = os.path.join(project_root, 'docs', 'health_scoring', 'scoring_profiles.json')

def norm_str(s):
    """Normalize unicode to NFC and strip whitespace for comparison."""
    return unicodedata.normalize('NFC', s).strip()

with open(HEALTH_CONFIG_PATH, 'r', encoding='utf-8') as f:
    health_config = json.load(f)
with open(SCORING_PROFILES_PATH, 'r', encoding='utf-8') as f:
    scoring_profiles = json.load(f)

industry_mapping = health_config.get('industry_mapping', {})
form_metrics = {}
for form_name, form_data in health_config.get('forms', {}).items():
    form_metrics[form_name] = set(form_data.get('metrics', []))

profile_form = {}
for profile_key, profile_data in scoring_profiles.items():
    if profile_key.startswith('_'):
        continue
    profile_form[profile_key] = profile_data.get('form', 'cong_ty_co_phan')

# Build metric -> list of (report_type, report_norm_id, business_type)
all_required_metrics = set()
for fm in form_metrics.values():
    all_required_metrics.update(fm)

# Step 1: Try exact match
matched_norms = ReportNormDefinition.objects.filter(name__in=all_required_metrics)
metric_norm_map = defaultdict(set)
norm_id_to_metric = defaultdict(set)
for norm in matched_norms:
    metric_norm_map[norm.name].add((norm.report_type, norm.report_norm_id, norm.business_type))
    norm_id_to_metric[norm.report_norm_id].add(norm.name)

# Step 2: For unmatched metrics, try normalized unicode matching
unmatched = all_required_metrics - set(metric_norm_map.keys())
if unmatched:
    print(f"Unmatched after exact match: {len(unmatched)}")
    # Build normalized lookup from all DB norms
    all_db_norms = ReportNormDefinition.objects.all()
    db_norm_by_normalized = defaultdict(list)
    for norm in all_db_norms:
        db_norm_by_normalized[norm_str(norm.name)].append(norm)
    
    for metric_name in list(unmatched):
        normalized_config = norm_str(metric_name)
        if normalized_config in db_norm_by_normalized:
            for norm in db_norm_by_normalized[normalized_config]:
                metric_norm_map[metric_name].add((norm.report_type, norm.report_norm_id, norm.business_type))
                norm_id_to_metric[norm.report_norm_id].add(metric_name)
            unmatched.discard(metric_name)
            print(f"  Matched via normalization: '{metric_name}' -> {len(db_norm_by_normalized[normalized_config])} norms")

    # Step 3: Manual fallback for known problematic norm IDs
    MANUAL_NORM_IDS = {
        # "Tăng trưởng lợi nhuận trước thuế" -> ids 3337, 3613, 3670, 3705
        3337: 'Tăng trưởng lợi nhuận trước thuế',
        3613: 'Tăng trưởng lợi nhuận trước thuế',
        3670: 'Tăng trưởng lợi nhuận trước thuế',
        3705: 'Tăng trưởng lợi nhuận trước thuế',
        # "Tăng trưởng lợi nhuận sau thuế của CĐ ngân hàng mẹ" -> id 3671
        3671: 'Tăng trưởng lợi nhuận sau thuế của CĐ ngân hàng mẹ',
        # "Vốn chủ sở hữu/Tổng vốn huy động" -> id 3684
        3684: 'Vốn chủ sở hữu/Tổng vốn huy động',
    }
    for norm_id, config_metric in MANUAL_NORM_IDS.items():
        if config_metric in unmatched:
            try:
                norm = ReportNormDefinition.objects.get(report_norm_id=norm_id)
                metric_norm_map[config_metric].add((norm.report_type, norm.report_norm_id, norm.business_type))
                norm_id_to_metric[norm.report_norm_id].add(config_metric)
            except ReportNormDefinition.DoesNotExist:
                print(f"  WARNING: norm_id {norm_id} not found in DB")
    
    # Remove from unmatched if now matched
    for config_metric in list(unmatched):
        if metric_norm_map.get(config_metric):
            unmatched.discard(config_metric)
            print(f"  Matched via manual ID: '{config_metric}'")

    if unmatched:
        print(f"Still unmatched after all attempts: {unmatched}")
    else:
        print("All metrics matched!")

# For each required metric, figure out which report_type(s) it belongs to
metric_report_types = defaultdict(set)
for metric_name, norm_set in metric_norm_map.items():
    for rt, nid, bt in norm_set:
        metric_report_types[metric_name].add(rt)

companies = Company.objects.filter(is_active=True).select_related('icb_level1').order_by('ticker')
print(f"Total active companies: {companies.count()}")

REPORT_TYPES = ['CSTC', 'CDKT', 'KQKD', 'LCTT', 'CTKH']

def get_expected_periods(report_type, term_type, start_year, end_year=2025):
    """Return expected (year, period) tuples for a report_type + term_type range."""
    periods = []
    if term_type == 1:  # Yearly
        for y in range(start_year, end_year + 1):
            periods.append((y, 'Năm'))
    elif term_type == 2:  # Quarterly
        if report_type == 'CTKH':
            return []  # CTKH has no quarterly
        for y in range(start_year, end_year + 1):
            for q in ['Q1', 'Q2', 'Q3', 'Q4']:
                periods.append((y, q))
    return periods


def analyze_company_detail(company, start_year):
    """For each report in DB, check which required norms are missing."""
    icb_name = company.icb_level1.name if company.icb_level1 else None
    profile_key = industry_mapping.get(icb_name) if icb_name else None
    form_name = profile_form.get(profile_key, 'cong_ty_co_phan') if profile_key else 'cong_ty_co_phan'
    required = form_metrics.get(form_name, set())
    if not required:
        return []

    # Get all reports for this company
    reports = FinancialReport.objects.filter(
        company=company,
        year__gte=start_year,
    ).select_related('company').order_by('report_type', 'term_type', '-year', '-period')

    if not reports.exists():
        return [{
            'ticker': company.ticker,
            'icb': icb_name or '',
            'form': form_name,
            'report_type': 'ALL',
            'term_type': '',
            'year': '',
            'period': '',
            'missing_count': len(required),
            'missing_norms': '** KHÔNG CÓ BẤT KỲ REPORT NÀO **',
        }]

    results = []
    for report in reports:
        rt = report.report_type
        
        # Get norm_ids that have non-null values in this specific report
        existing_norm_ids = set(
            FinancialReportValue.objects.filter(
                report=report,
                value__isnull=False
            ).values_list('report_norm_id', flat=True)
        )

        # Determine which required metrics should exist in this report_type
        # A metric belongs to this report_type if any of its norm definitions match
        missing_in_report = []
        for metric_name in required:
            norm_info = metric_norm_map.get(metric_name, set())
            if not norm_info:
                # Metric not in DB norms at all - only flag once per company, not per report
                continue

            # Check if this metric is relevant to this report_type
            relevant_norms = [(nrt, nid, bt) for nrt, nid, bt in norm_info if nrt == rt]
            if not relevant_norms:
                continue  # This metric doesn't belong to this report_type

            # Check if any of the relevant norm_ids exist
            found = any(nid in existing_norm_ids for _, nid, _ in relevant_norms)
            if not found:
                missing_in_report.append(metric_name)

        if missing_in_report:
            term_label = 'Năm' if report.term_type == 1 else 'Quý'
            results.append({
                'ticker': company.ticker,
                'icb': icb_name or '',
                'form': form_name,
                'report_type': rt,
                'term_type': term_label,
                'year': report.year,
                'period': report.period,
                'missing_count': len(missing_in_report),
                'missing_norms': ', '.join(sorted(missing_in_report)),
            })

    # Also check for metrics not in DB norms at all
    not_in_db = [m for m in required if not metric_norm_map.get(m)]
    if not_in_db:
        results.append({
            'ticker': company.ticker,
            'icb': icb_name or '',
            'form': form_name,
            'report_type': 'N/A',
            'term_type': 'N/A',
            'year': 'N/A',
            'period': 'N/A',
            'missing_count': len(not_in_db),
            'missing_norms': ', '.join(sorted(not_in_db)),
        })

    # Check for completely missing reports (expected but not found at all)
    existing_report_keys = set()
    for report in reports:
        existing_report_keys.add((report.report_type, report.term_type, report.year, report.period))

    # Check missing yearly reports by year
    for rt in REPORT_TYPES:
        for y in range(start_year, 2026):
            # Check if any yearly report exists for this rt+year
            has_yearly = any(
                rk for rk in existing_report_keys 
                if rk[0] == rt and rk[1] == 1 and rk[2] == y
            )
            if not has_yearly:
                results.append({
                    'ticker': company.ticker,
                    'icb': icb_name or '',
                    'form': form_name,
                    'report_type': rt,
                    'term_type': 'Năm',
                    'year': y,
                    'period': '(không có report)',
                    'missing_count': 0,
                    'missing_norms': '** TOÀN BỘ REPORT THIẾU **',
                })

    # Check missing quarterly reports (skip CTKH)
    for rt in ['CSTC', 'CDKT', 'KQKD', 'LCTT']:
        for y in range(start_year, 2026):
            for q in ['Q1', 'Q2', 'Q3', 'Q4']:
                has_q = any(
                    rk for rk in existing_report_keys
                    if rk[0] == rt and rk[1] == 2 and rk[2] == y and rk[3] == q
                )
                if not has_q:
                    results.append({
                        'ticker': company.ticker,
                        'icb': icb_name or '',
                        'form': form_name,
                        'report_type': rt,
                        'term_type': 'Quý',
                        'year': y,
                        'period': q + ' (không có report)',
                        'missing_count': 0,
                        'missing_norms': '** TOÀN BỘ REPORT THIẾU **',
                    })

    return results


# Run for both time ranges
for label, start_year in [("2023", 2023), ("2024", 2024)]:
    print(f"\nAnalyzing {label}-present...")
    
    all_results = []
    count = 0
    total = companies.count()
    
    for company in companies:
        count += 1
        if count % 100 == 0:
            print(f"  {count}/{total}...")
        detail = analyze_company_detail(company, start_year)
        all_results.extend(detail)
    
    # Write to CSV
    csv_file = os.path.join(r'D:\VSCode\VNEngine', f'missing_norms_detail_{label}.csv')
    with open(csv_file, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=[
            'ticker', 'icb', 'form', 'report_type', 'term_type', 
            'year', 'period', 'missing_count', 'missing_norms'
        ])
        writer.writeheader()
        writer.writerows(all_results)
    
    # Stats
    # Count only rows with actual missing norms (not missing reports)
    norm_missing_rows = [r for r in all_results if r.get('missing_norms') != '** TOÀN BỘ REPORT THIẾU **']
    report_missing_rows = [r for r in all_results if r.get('missing_norms') == '** TOÀN BỘ REPORT THIẾU **']
    
    print(f"  Total rows: {len(all_results)}")
    print(f"  Reports with missing norms: {len(norm_missing_rows)}")
    print(f"  Completely missing reports: {len(report_missing_rows)}")
    print(f"  Written to: {csv_file}")
    
    # Also write JSON
    json_file = os.path.join(r'D:\VSCode\VNEngine', f'missing_norms_detail_{label}.json')
    with open(json_file, 'w', encoding='utf-8') as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)
    print(f"  JSON: {json_file}")

print("\nDone!")
