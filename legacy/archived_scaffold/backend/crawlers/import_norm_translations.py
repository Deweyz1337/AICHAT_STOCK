"""
Import norm translations from CSV files
Usage: python crawlers/import_norm_translations.py
"""
import os
import sys
import csv
import django

# Setup Django
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from financials.models import ReportNormDefinition

# Business type mapping
BUSINESS_TYPE_MAP = {
    'bank': 3,
    'securities': 2,
    'insurance': 5,
    'general': 1,
}

# Report type mapping
REPORT_TYPE_MAP = {
    'kqkd': 'KQKD',
    'lctt': 'LCTT',
    'cstc': 'CSTC',
    'cdkt': 'CDKT',
    'ctkh': 'CTKH',
}

# Unit translation mapping
UNIT_TRANSLATIONS = {
    'VND': ('RMB', 'NT'),
    'VNĐ': ('RMB', 'NT'),
    'Lần': ('倍', '倍'),
    'lần': ('倍', '倍'),
    'Vòng': ('次', '次'),
    'vòng': ('次', '次'),
    'Ngày': ('天', '天'),
    'ngày': ('天', '天'),
    '%': ('%', '%'),
    'Triệu đồng': ('百万人民币', '百萬新台幣'),
    'Tỷ đồng': ('十亿人民币', '十億新台幣'),
}

# Default component names by report type
DEFAULT_COMPONENT_NAMES = {
    'KQKD': ('Kết quả kinh doanh', '经营业绩', '經營業績'),
    'LCTT': ('Lưu chuyển tiền tệ', '现金流量表', '現金流量表'),
    'CSTC': ('Chỉ số tài chính', '财务指标', '財務指標'),
    'CDKT': ('Cân đối kế toán', '资产负债表', '資產負債表'),
    'CTKH': ('Chỉ tiêu kế hoạch', '计划指标', '計劃指標'),
}

CSV_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'data', 'report_norms')


def translate_unit(unit_vn):
    """Translate Vietnamese unit to CN/TW"""
    if not unit_vn:
        return None, None
    unit_vn = unit_vn.strip()
    if unit_vn in UNIT_TRANSLATIONS:
        return UNIT_TRANSLATIONS[unit_vn]
    return None, None


def parse_filename(filename):
    """Parse filename like 'kqkd_bank.csv' to get report_type and business_type"""
    base = filename.replace('.csv', '')
    parts = base.split('_')
    if len(parts) != 2:
        return None, None
    
    report_key, biz_key = parts
    report_type = REPORT_TYPE_MAP.get(report_key.lower())
    business_type = BUSINESS_TYPE_MAP.get(biz_key.lower())
    
    return report_type, business_type


def import_csv_file(filepath, report_type, business_type):
    """Import translations from a single CSV file"""
    stats = {'matched': 0, 'not_found': 0, 'updated': 0}
    debug_misses = []
    
    with open(filepath, 'r', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        
        for row in reader:
            name_vi = row.get('name_vi', '').strip()
            name_cn = row.get('name_cn', '').strip()
            name_tw = row.get('name_tw', '').strip()
            component_name_vi = row.get('component_name', '').strip()
            component_name_cn = row.get('component_name_cn', '').strip()
            component_name_tw = row.get('component_name_tw', '').strip()
            
            if not name_vi:
                continue
            
            # Find matching norm definition by name - try multiple strategies
            # 1. Exact match
            norms = ReportNormDefinition.objects.filter(
                report_type=report_type,
                business_type=business_type,
                name=name_vi
            )
            
            # 2. Try startswith (for names with numbering prefix)
            if not norms.exists():
                norms = ReportNormDefinition.objects.filter(
                    report_type=report_type,
                    business_type=business_type,
                    name__startswith=name_vi[:30] if len(name_vi) > 30 else name_vi
                )
            
            # 3. Try contains
            if not norms.exists():
                # Remove numbering prefix like "I. ", "1. ", "- " for matching
                clean_name = name_vi
                for prefix in ['I. ', 'II. ', 'III. ', 'IV. ', 'V. ', 'VI. ', 'VII. ', 'VIII. ', 'IX. ', 'X. ', 'XI. ', 'XII. ', 'XIII. ', '- ']:
                    if clean_name.startswith(prefix):
                        clean_name = clean_name[len(prefix):]
                        break
                for i in range(1, 30):
                    if clean_name.startswith(f'{i}. '):
                        clean_name = clean_name[len(f'{i}. '):]
                        break
                
                if len(clean_name) > 10:
                    norms = ReportNormDefinition.objects.filter(
                        report_type=report_type,
                        business_type=business_type,
                        name__icontains=clean_name[:50]
                    )
            
            if not norms.exists():
                stats['not_found'] += 1
                if len(debug_misses) < 5:
                    debug_misses.append(name_vi[:60])
                continue
            
            stats['matched'] += norms.count()
            
            # Update all matching norms
            for norm in norms:
                updated = False
                
                if name_cn and not norm.name_cn:
                    norm.name_cn = name_cn
                    updated = True
                if name_tw and not norm.name_tw:
                    norm.name_tw = name_tw
                    updated = True
                
                # Component name translations
                if component_name_cn and not norm.component_name_cn:
                    norm.component_name_cn = component_name_cn
                    updated = True
                if component_name_tw and not norm.component_name_tw:
                    norm.component_name_tw = component_name_tw
                    updated = True
                
                # Auto-translate units
                if norm.unit and not norm.unit_cn:
                    unit_cn, unit_tw = translate_unit(norm.unit)
                    if unit_cn:
                        norm.unit_cn = unit_cn
                        updated = True
                    if unit_tw:
                        norm.unit_tw = unit_tw
                        updated = True
                
                if updated:
                    norm.save()
                    stats['updated'] += 1
    
    if debug_misses:
        print(f"\n  First few not found: {debug_misses}")
    
    return stats


def apply_default_component_names():
    """Apply default component name translations for norms without them"""
    stats = {'updated': 0}
    
    for report_type, (name_vi, name_cn, name_tw) in DEFAULT_COMPONENT_NAMES.items():
        # Update norms that have the Vietnamese component name but missing translations
        updated = ReportNormDefinition.objects.filter(
            report_type=report_type,
            component_name=name_vi,
            component_name_cn__isnull=True
        ).update(component_name_cn=name_cn, component_name_tw=name_tw)
        
        stats['updated'] += updated
        
        # Also update norms with None component_name using report type defaults
        updated2 = ReportNormDefinition.objects.filter(
            report_type=report_type,
            component_name__isnull=True,
            component_name_cn__isnull=True
        ).update(component_name_cn=name_cn, component_name_tw=name_tw)
        
        stats['updated'] += updated2
    
    return stats


def apply_unit_translations():
    """Apply unit translations to all norms based on their unit field"""
    stats = {'updated': 0}
    
    for unit_vn, (unit_cn, unit_tw) in UNIT_TRANSLATIONS.items():
        updated = ReportNormDefinition.objects.filter(
            unit=unit_vn,
            unit_cn__isnull=True
        ).update(unit_cn=unit_cn, unit_tw=unit_tw)
        stats['updated'] += updated
    
    return stats


def main():
    print(f"Importing translations from: {CSV_DIR}")
    print("-" * 50)
    
    total_stats = {'matched': 0, 'not_found': 0, 'updated': 0}
    
    # Process each CSV file
    for filename in sorted(os.listdir(CSV_DIR)):
        if not filename.endswith('.csv'):
            continue
        
        filepath = os.path.join(CSV_DIR, filename)
        report_type, business_type = parse_filename(filename)
        
        if not report_type or not business_type:
            print(f"Skipping {filename}: invalid format")
            continue
        
        print(f"Processing {filename} (RT={report_type}, BT={business_type})...", end=' ')
        stats = import_csv_file(filepath, report_type, business_type)
        print(f"matched={stats['matched']}, updated={stats['updated']}, not_found={stats['not_found']}")
        
        total_stats['matched'] += stats['matched']
        total_stats['not_found'] += stats['not_found']
        total_stats['updated'] += stats['updated']
    
    print("-" * 50)
    print(f"CSV Import: matched={total_stats['matched']}, updated={total_stats['updated']}, not_found={total_stats['not_found']}")
    
    # Apply default component name translations
    print("\nApplying default component name translations...")
    comp_stats = apply_default_component_names()
    print(f"Component names updated: {comp_stats['updated']}")
    
    # Apply unit translations
    print("\nApplying unit translations...")
    unit_stats = apply_unit_translations()
    print(f"Units updated: {unit_stats['updated']}")
    
    # Summary
    print("\n" + "=" * 50)
    print("SUMMARY")
    print("=" * 50)
    print(f"Total norms with name_cn: {ReportNormDefinition.objects.filter(name_cn__isnull=False).count()}")
    print(f"Total norms with name_tw: {ReportNormDefinition.objects.filter(name_tw__isnull=False).count()}")
    print(f"Total norms with unit_cn: {ReportNormDefinition.objects.filter(unit_cn__isnull=False).count()}")
    print(f"Total norms with unit_tw: {ReportNormDefinition.objects.filter(unit_tw__isnull=False).count()}")
    print(f"Total norms with component_name_cn: {ReportNormDefinition.objects.filter(component_name_cn__isnull=False).count()}")
    print(f"Total norms with component_name_tw: {ReportNormDefinition.objects.filter(component_name_tw__isnull=False).count()}")


if __name__ == '__main__':
    main()
