"""One-shot migration: scoring_profiles.json v1 (string metrics) -> v2 (object metrics).

v2 metric object: {field, source, inverse, description}
  source: ratios | derived | statement | event
Run locally (no DB). Reads + writes data/health_calculating/scoring_profiles.json.
"""
import json, unicodedata, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'data' / 'health_calculating' / 'scoring_profiles.json'

def norm(name):
    raw = str(name or '').strip().lower()
    d = unicodedata.normalize('NFD', raw)
    s = ''.join(c for c in d if unicodedata.category(c) != 'Mn').replace('đ', 'd')
    return ' '.join(s.split())

# description(normalized) -> (field, source)
DESC = {
    'roe binh quan 4 quy gan nhat': ('roe', 'ratios'),
    'ty suat loi nhuan tren von chu so huu binh quan (roea)': ('roe', 'ratios'),
    'roa binh quan 4 quy gan nhat': ('roa', 'ratios'),
    'thu nhap tren moi co phan cua 4 quy gan nhat (eps)': ('eps', 'ratios'),
    'ty suat loi nhuan gop bien': ('gross_margin', 'ratios'),
    'ty le lai ebitda': ('ebit_margin', 'ratios'),
    'ty suat sinh loi tren doanh thu thuan': ('net_margin', 'ratios'),
    'ty le thu nhap lai thuan (nim)': ('nim', 'ratios'),
    'gia von hang ban/doanh thu thuan': ('gross_margin', 'ratios'),
    'tang truong doanh thu thuan': ('revenue_growth', 'ratios'),
    'tang truong loi nhuan sau thue cua cd cong ty me': ('profit_growth', 'ratios'),
    'tang truong loi nhuan sau thue cua cd ngan hang me': ('profit_growth', 'ratios'),
    'tang truong loi nhuan gop': ('profit_growth', 'ratios'),
    'tang truong du no cho vay': ('credit_growth', 'ratios'),
    'tang truong huy dong von khach hang': ('deposit_growth', 'ratios'),
    'tang truong thu nhap lai thuan': ('nii_growth', 'ratios'),
    'tang truong von chu so huu': ('revenue_growth', 'ratios'),
    'tang truong tong tai san': ('revenue_growth', 'ratios'),
    'ty so no tren von chu so huu': ('debt_equity', 'ratios'),
    'ty so no tren tong tai san': ('debt_equity', 'ratios'),
    'ty so no vay tren tong tai san': ('borrowing_equity', 'ratios'),
    'kha nang thanh toan lai vay': ('interest_coverage', 'ratios'),
    'ty so thanh toan hien hanh (ngan han)': ('current_ratio', 'ratios'),
    'ty so thanh toan nhanh': ('quick_ratio', 'ratios'),
    'ty so thanh toan bang tien mat': ('cash_ratio', 'ratios'),
    'von chu so huu/tong tai san co': ('car', 'ratios'),
    'du phong rui ro tin dung/tong du no': ('provision_loan_ratio', 'ratios'),
    'du no cho vay khach hang/tong von huy dong (ldr)': ('loan_deposit', 'ratios'),
    'ty le chi phi hoat dong/tong thu nhap hdkd truoc du phong (cir)': ('cost_to_income', 'ratios'),
    'tai san co sinh lai/tong tai san co': ('yield_earn_asset', 'ratios'),
    'ty suat sinh loi cua tai san co sinh lai (yoea)': ('yield_earn_asset', 'ratios'),
    'ty le chi phi hinh thanh tai san co sinh lai (cof)': ('cost_of_fund', 'ratios'),
    'vong quay tong tai san (hieu suat su dung toan bo tai san)': ('asset_turnover', 'ratios'),
    'vong quay tai san co dinh (hieu suat su dung tai san co dinh)': ('fa_turnover', 'ratios'),
    'vong quay hang ton kho': ('inventory_days', 'ratios'),
    'thoi gian ton kho binh quan': ('inventory_days', 'ratios'),
    'vong quay phai thu khach hang': ('receivables_days', 'ratios'),
    'thoi gian thu tien khach hang binh quan': ('receivables_days', 'ratios'),
    'chi so gia thi truong tren gia tri so sach (p/b)': ('pb', 'ratios'),
    'chi so gia thi truong tren thu nhap (p/e)': ('pe', 'ratios'),
    'chi so gia thi truong tren doanh thu thuan (p/s)': ('ps', 'ratios'),
    'gia tri doanh nghiep tren loi nhuan truoc thue, khau hao va lai vay (ev/ebitda)': ('ev_ebitda', 'ratios'),
    # --- previously NO_MAP: now wired ---
    'ty suat co tuc': ('dividend_yield', 'event'),
    'dong tien tu hdkd tren tong tai san': ('cfo_to_assets', 'statement'),
    'ty so von chu so huu tren tong tai san': ('equity_to_assets', 'derived'),
    'kha nang thanh toan no tu dong tien hdkd': ('cfo_to_debt', 'statement'),
    'ty so dong tien hdkd tren doanh thu thuan': ('cfo_to_revenue', 'statement'),
    'tien/tai san ngan han': ('cash_ratio', 'ratios'),
    'vong quay von chu so huu': ('equity_turnover', 'derived'),
    'von chu so huu/tong von huy dong': ('equity_to_deposits', 'derived'),
    'hang ton kho/tai san ngan han': ('inventory_to_current', 'statement'),
}

INVERSE = {
    'pe', 'pb', 'ps', 'ev_ebitda', 'peg', 'debt_equity', 'borrowing_equity',
    'financial_leverage', 'cost_to_income', 'cost_of_fund', 'npl_ratio',
    'loan_deposit', 'provision_loan_ratio', 'provision_expense_ratio',
    'receivables_days', 'inventory_days', 'cash_cycle',
}

data = json.loads(SRC.read_text(encoding='utf-8'))
unmapped = set()
PILLARS = ('profitability', 'growth', 'leverage', 'efficiency', 'valuation')

for key, prof in data.items():
    if key.startswith('_'):
        continue
    for pillar in PILLARS:
        pd = prof.get('pillars', {}).get(pillar)
        if not pd:
            continue
        new_metrics = []
        seen = set()
        for desc in pd.get('metrics', []):
            if not isinstance(desc, str):
                new_metrics.append(desc); continue  # already v2
            n = norm(desc)
            if n not in DESC:
                unmapped.add(desc); continue
            field, source = DESC[n]
            if field in seen:
                continue  # dedup by field, preserve v1 behavior
            seen.add(field)
            new_metrics.append({
                'field': field,
                'source': source,
                'inverse': field in INVERSE,
                'description': ' '.join(desc.split()),
            })
        pd['metrics'] = new_metrics

data.setdefault('_meta', {})['schema_version'] = 2

if unmapped:
    print('UNMAPPED (NOT migrated):', file=sys.stderr)
    for u in sorted(unmapped):
        print('  ', u, file=sys.stderr)
    sys.exit('Refusing to write: unmapped descriptions exist')

SRC.write_text(json.dumps(data, ensure_ascii=False, indent=4) + '\n', encoding='utf-8')
print('OK: migrated to v2. Profiles:', len([k for k in data if not k.startswith('_')]))
