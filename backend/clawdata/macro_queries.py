from dataclasses import dataclass
import re
from typing import Any

from django.db import connection


MACRO_GROUPS = [
    {
        'name': 'Growth',
        'fields': [
            ('yoy_real_gdp_total', 'Real GDP YoY', '%'),
            ('yoy_iip_all', 'IIP YoY', '%'),
            ('pmi', 'PMI', 'index'),
        ],
    },
    {
        'name': 'Prices',
        'fields': [
            ('cpi_all', 'CPI', 'index'),
            ('cpi_mom', 'CPI MoM', '%'),
            ('cpi_yoy', 'CPI YoY', '%'),
            ('cpi_core_yoy', 'Core CPI YoY', '%'),
        ],
    },
    {
        'name': 'Trade And Demand',
        'fields': [
            ('yoy_rt_total', 'Retail Sales YoY', '%'),
            ('yoy_exp_total', 'Exports YoY', '%'),
            ('yoy_imp_total', 'Imports YoY', '%'),
            ('yoy_int_visitors', 'International Visitors YoY', '%'),
        ],
    },
    {
        'name': 'Investment And Credit',
        'fields': [
            ('yoy_fdi_disbursement', 'FDI Disbursement YoY', '%'),
            ('public_invest_cap_yoy', 'Public Investment YoY', '%'),
            ('social_investment_yoy', 'Social Investment YoY', '%'),
            ('credit_outstanding', 'Credit Outstanding', 'level'),
            ('m2', 'M2', 'level'),
        ],
    },
    {
        'name': 'Rates',
        'fields': [
            ('term_on', 'O/N Term', '%'),
            ('fx_ban_vnd_usd_vcb', 'USD Sell Rate VCB', 'VND/USD'),
            ('fx_ban_vnd_usd_free_market', 'USD Sell Rate Free Market', 'VND/USD'),
        ],
    },
]

MIN_LATEST_COMPLETE_FIELDS = 12
FACT_FIELD_METRICS = {
    'fx_ban_vnd_usd_vcb',
    'fx_ban_vnd_usd_free_market',
}


@dataclass(frozen=True)
class MacroHeatmapParams:
    period: str = 'latest_complete'

    @classmethod
    def from_query(cls, query: dict[str, Any]) -> 'MacroHeatmapParams':
        period = str(query.get('period') or 'latest_complete').strip()
        if re.fullmatch(r'\d{4}-\d{2}', period):
            period = f'{period}-01'
        elif period != 'latest_complete' and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', period):
            raise ValueError('period must be latest_complete, YYYY-MM, or YYYY-MM-DD')
        return cls(period=period or 'latest_complete')


def fetch_macro_heatmap(params: MacroHeatmapParams) -> dict[str, Any]:
    row = _fetch_summary_row(params.period)
    if not row:
        return {'period': None, 'audit_status': 'audit_required', 'groups': []}

    period = _period_to_string(row.get('period_start'))
    return {
        'period': period,
        'audit_status': 'audit_required',
        'groups': [
            {
                'name': group['name'],
                'items': [
                    {
                        'code': field,
                        'label': label,
                        'value': _number_to_float(row.get(field)),
                        'unit': unit,
                        'period': period,
                        'source': (
                            'core_macro.macro_observation_fact'
                            if field in FACT_FIELD_METRICS
                            else 'core_macro.macro_summary_monthly'
                        ),
                    }
                    for field, label, unit in group['fields']
                    if row.get(field) is not None
                ],
            }
            for group in MACRO_GROUPS
        ],
    }


def _fetch_summary_row(period: str) -> dict[str, Any] | None:
    fields = [
        field
        for group in MACRO_GROUPS
        for field, _, _ in group['fields']
        if field not in FACT_FIELD_METRICS
    ]
    columns_sql = ', '.join(['period_start', *fields, 'updated_at'])

    if period != 'latest_complete':
        sql = f"""
            SELECT {columns_sql}
            FROM core_macro.macro_summary_monthly
            WHERE period_start = %s
            LIMIT 1
        """
        params = [period]
    else:
        populated_score = ' + '.join([f'CASE WHEN {field} IS NULL THEN 0 ELSE 1 END' for field in fields])
        sql = f"""
            SELECT {columns_sql}
            FROM core_macro.macro_summary_monthly
            WHERE ({populated_score}) >= %s
            ORDER BY period_start DESC
            LIMIT 1
        """
        params = [MIN_LATEST_COMPLETE_FIELDS]

    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '20s'")
        cursor.execute(sql, params)
        row = cursor.fetchone()
        if not row:
            return None
        columns = [col[0] for col in cursor.description]
    result = dict(zip(columns, row))
    result.update(_fetch_fact_metric_values(result['period_start']))
    return result


def _fetch_fact_metric_values(period_start: Any) -> dict[str, Any]:
    if not FACT_FIELD_METRICS:
        return {}

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT metric_code, value
            FROM core_macro.macro_observation_fact
            WHERE period_start = %s
              AND metric_code = ANY(%s)
              AND value IS NOT NULL
            """,
            [period_start, list(FACT_FIELD_METRICS)],
        )
        return {metric_code: value for metric_code, value in cursor.fetchall()}


def _period_to_string(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, 'strftime'):
        return value.strftime('%Y-%m')
    return str(value)


def _number_to_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)
