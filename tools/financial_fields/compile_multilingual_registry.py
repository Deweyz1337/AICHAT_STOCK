"""Compile the detailed fiintrade_verified_translation_bridge JSON into a flat multilingual verified_field_registry JSON.
"""

from __future__ import annotations

import json
from pathlib import Path


def main() -> int:
    tool_dir = Path(__file__).resolve().parent
    repo_root = Path(__file__).resolve().parents[2]
    bridge_path = tool_dir / "fiintrade_verified_translation_bridge.json"
    registry_path = repo_root / "backend" / "clawdata" / "verified_field_registry.json"

    if not bridge_path.exists():
        print(f"Error: Bridge file not found at {bridge_path}")
        return 1

    print(f"Reading bridge from {bridge_path}")
    bridge = json.loads(bridge_path.read_text(encoding="utf-8"))

    registry = {}
    for field in bridge.get("fields", []):
        code = str(field.get("field_code", "")).lower()
        if not code:
            continue

        labels = field.get("labels", {})
        # Map the multilingual labels
        registry[code] = {
            "vi": labels.get("vi"),
            "en": labels.get("en"),
            "zh_cn": labels.get("zh_cn"),
            "zh_tw": labels.get("zh_tw"),
        }

    # Add mappings for ratio column names
    column_to_code = {
        'revenue': 'rev',
        'net_income': 'isa22',
        'roe': 'ryq12',
        'roa': 'ryq14',
        'profit_growth': 'ryq39',
        'pe': 'ryd21',
        'pb': 'ryd25',
        'bvps': 'ryd7',
        'eps': 'ryd14',
        'market_cap': 'ryd11',
        'shares_out': 'ryd3',
        'nim': 'ryq44',
        'cost_to_income': 'ryq48',
        'non_interest_ratio': 'ryq47',
        'casa': 'casa',
        'credit_growth': 'rtq50',
        'deposit_growth': 'rtq51',
        'nii_growth': 'ryq67',
        'npl_ratio': 'ryq58',
        'coverage_ratio': 'ryq59',
        'loan_deposit': 'ryq57',
        'provision_loan_ratio': 'ryq60',
        'provision_expense_ratio': 'ryq61',
        'car': 'nob151',
        'yield_earn_asset': 'ryq45',
        'cost_of_fund': 'ryq46',
        'net_fee_margin': 'ryq56',
        'total_loans': 'nob66',
        'total_deposits': 'nob65',
        'current_ratio': 'ryq3',
        'cash_ratio': 'ryq1',
        'quick_ratio': 'ryq2',
        'debt_equity': 'ryq10',
        'borrowing_equity': 'ryq6',
        'financial_leverage': 'ryq71',
        'interest_coverage': 'ryq77',
        'gross_margin': 'ryq25',
        'ebit_margin': 'ryq27',
        'net_margin': 'ryq29',
        'roic': 'ryq76',
        'ebit': 'rqq72',
        'revenue_growth': 'ryq34',
        'asset_turnover': 'ryq31',
        'fa_turnover': 'ryq91',
        'receivables_days': 'ryq16',
        'inventory_days': 'ryq18',
        'payables_days': 'ryq20',
        'ps': 'ryd26',
        'ev_ebitda': 'ryd30',
        'peg': 'ryd28',
        'cash_cycle': 'cashcycle',
        'total_assets': 'bsa53',
        'total_liab': 'bsa54',
        'equity': 'bsa78',
        'cf_lending_out': 'cfa21',
        'cf_lending_in': 'cfa22',
    }

    for col, code in column_to_code.items():
        if code in registry:
            registry[col] = registry[code]

    # Remove any None or empty values to keep the JSON compact
    for code in list(registry.keys()):
        registry[code] = {k: v for k, v in registry[code].items() if v is not None and v != ""}

    print(f"Writing registry with {len(registry)} fields to {registry_path}")
    registry_path.write_text(
        json.dumps(registry, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print("Success")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
