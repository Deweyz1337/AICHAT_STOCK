"""
Async Financial Reports Crawler
Usage: python async_crawl_reports.py
"""
import asyncio
import aiohttp
import os
import sys
import django
import time
import ssl
import certifi
import unicodedata
import re
from decimal import Decimal, InvalidOperation

# Setup Django
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from django.db import transaction
from asgiref.sync import sync_to_async
from companies.models import Company
from financials.models import FinancialReport, ReportNormDefinition, FinancialReportValue
from datetime import datetime


REPORT_TYPES = ['CSTC', 'CDKT', 'KQKD', 'LCTT']
BASE_URL = 'https://kbbuddywts.kbsec.com.vn/sas/kbsv-stock-data-store/stock/finance-info'
CTKH_URL = 'https://kbbuddywts.kbsec.com.vn/sas/kbsv-stock-data-store/stock/ctkh-info'
MAX_CONCURRENT = 30  # concurrent workers


async def fetch_report(session, ticker, report_type, term_type=2, page=1):
    """Fetch a single report type for a ticker"""
    if report_type == 'CTKH':
        # CTKH usually yearly (2? Need to check if CTKH supports termtype 1/2 distinction or implies it)
        # Based on previous code: url = ...&termtype=2... for CTKH too.
        # Let's use the passed term_type.
        # CTKH endpoint expects termType (capital T). Lowercase termtype returns 400. 
        url = f"{CTKH_URL}?page={page}&pageSize=4&type=CTKH&unit=1&termtype={term_type}&code={ticker}&termType={term_type}"
    else:
        url = f"{BASE_URL}/{ticker}?type={report_type}&termtype={term_type}&page={page}&pageSize=4&languageid=1&unit=1"
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'Accept': 'application/json, text/plain, */*',
        'Referer': 'https://kbbuddywts.kbsec.com.vn/'
    }
    
    try:
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=30)) as response:
            if response.status == 200:
                return await response.json()
            else:
                return None
    except Exception as e:
        print(f"  Error {ticker}/{report_type}: {str(e)[:50]}")
        return None


def to_int_or_none(val):
    if val is None or val == '':
        return None
    try:
        return int(val)
    except Exception:
        return None


_THOUSANDS_COMMA_RE = re.compile(r'^-?\d{1,3}(,\d{3})+(\.\d+)?$')
_THOUSANDS_DOT_RE = re.compile(r'^-?\d{1,3}(\.\d{3})+(,\d+)?$')


def to_decimal_or_none(val):
    """Parse API numeric values while preserving decimal precision."""
    if val is None or val == '':
        return None
    if isinstance(val, Decimal):
        return val
    if isinstance(val, (int, float)):
        return Decimal(str(val))
    if not isinstance(val, str):
        return None

    text = val.strip()
    if not text:
        return None
    text = text.replace(' ', '')

    # 1,234.56 (comma thousands) -> 1234.56
    if _THOUSANDS_COMMA_RE.match(text):
        text = text.replace(',', '')
    # 1.234,56 (dot thousands, comma decimal) -> 1234.56
    elif _THOUSANDS_DOT_RE.match(text):
        text = text.replace('.', '').replace(',', '.')
    # Decimal comma without dot: 12,5 -> 12.5
    elif ',' in text and '.' not in text and text.count(',') == 1:
        text = text.replace(',', '.')
    # Fallback: remove commas as grouping separators
    elif ',' in text:
        text = text.replace(',', '')

    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def to_parent_norm(val):
    if val in (None, '', 0, '0'):
        return None
    return str(val)


def normalize_text(text):
    if text is None:
        return None
    return unicodedata.normalize('NFC', text).strip()


def build_norm_defaults(item, component_name):
    return {
        'name': normalize_text(item.get('Name')),
        'name_en': normalize_text(item.get('NameEn')),
        'component_name': component_name,
        'unit': item.get('Unit'),
        'unit_en': item.get('UnitEn'),
        'css_style': item.get('CssStyle'),
        'bold': to_int_or_none(item.get('Bold')) or 0,
        'parent_norm_id': to_parent_norm(item.get('ParentReportNormID')),
        'level': to_int_or_none(item.get('Level', item.get('Levels'))),
        'display_order': to_int_or_none(item.get('DisplayOrder', item.get('OrderingComponent', item.get('RowNumber')))),
    }


def bulk_upsert_norms(report_type, business_type, norm_payload_by_id):
    """Upsert norm definitions in batch and return resolved norm map + created count."""
    if not norm_payload_by_id:
        return {}, 0

    norm_ids = list(norm_payload_by_id.keys())
    existing_ids = set(
        ReportNormDefinition.objects.filter(
            business_type=business_type,
            report_type=report_type,
            report_norm_id__in=norm_ids,
        ).values_list('report_norm_id', flat=True)
    )

    norm_objects = [
        ReportNormDefinition(
            business_type=business_type,
            report_type=report_type,
            report_norm_id=norm_id,
            **defaults,
        )
        for norm_id, defaults in norm_payload_by_id.items()
    ]
    ReportNormDefinition.objects.bulk_create(
        norm_objects,
        ignore_conflicts=True,
        batch_size=1000,
    )

    norm_map = {
        norm.report_norm_id: norm
        for norm in ReportNormDefinition.objects.filter(
            business_type=business_type,
            report_type=report_type,
            report_norm_id__in=norm_ids,
        )
    }
    created_count = len(set(norm_ids) - existing_ids)
    return norm_map, created_count


def bulk_replace_report_values(report, norm_map, value_payload_by_id):
    """Replace all values of a report using a single delete + bulk insert."""
    FinancialReportValue.objects.filter(report=report).delete()
    if not value_payload_by_id:
        return 0

    value_objects = [
        FinancialReportValue(
            report=report,
            norm=norm_map.get(norm_id),
            report_norm_id=norm_id,
            value=value,
            is_derived=False,
        )
        for norm_id, value in value_payload_by_id.items()
    ]
    FinancialReportValue.objects.bulk_create(value_objects, batch_size=2000)
    return len(value_objects)


def save_financial_data(company, report_type, api_response, latest_only=False):
    """Save financial data to database (sync, called from async context)"""
    stats = {'reports': 0, 'norms': 0, 'values': 0}
    
    heads = api_response.get('Head', [])
    content = api_response.get('Content', {})

    # CTKH may return either a list (special format) or a grouped dict (same as other reports)
    if report_type == 'CTKH' and isinstance(content, list):
        return save_ctkh_data(company, report_type, api_response, latest_only=latest_only)
    if not isinstance(content, dict):
        return stats
    if latest_only and heads:
        heads = heads[:1]
    
    for idx, head in enumerate(heads):
        business_type = head.get('BusinessType')
        year = head.get('YearPeriod')
        period = head.get('TermCode', head.get('TermName', ''))
        # API returns: 1=Year, 2=Q1, 3=Q2, 4=Q3, 5=Q4
        # We normalize to: 1=Year, 2=Quarter (all quarters)
        raw_term_type = head.get('ReportTermID', 1)
        term_type = 1 if raw_term_type == 1 else 2
        value_key = f'Value{idx + 1}'
        
        report_date = None
        report_date_str = head.get('ReportDate')
        if report_date_str:
            try:
                report_date = datetime.fromisoformat(report_date_str.replace('Z', '+00:00')).date()
            except Exception:
                report_date = None
        
        if not all([year, period]):
            continue
        
        report_defaults = {
            'business_type': business_type,
            'united': head.get('United'),
            'audited_status': head.get('AuditedStatus'),
            'unit': head.get('Unit', 1),
            'period_begin': head.get('PeriodBegin'),
            'period_end': head.get('PeriodEnd'),
            'report_date': report_date,
        }

        with transaction.atomic():
            # Check if this report already exists
            report = FinancialReport.objects.filter(
                company=company,
                report_type=report_type,
                year=year,
                period=period,
                term_type=term_type
            ).first()

            if report:
                # Update attributes if needed but SKIP rewriting all 150+ norms/values
                # if the report already has values.
                requires_update = False
                for k, v in report_defaults.items():
                    if getattr(report, k) != v:
                        setattr(report, k, v)
                        requires_update = True
                if requires_update:
                    report.save(update_fields=list(report_defaults.keys()) + ['updated_at'])
                
                # If we already have values for this report, skip re-saving all values.
                # Just checking if any values exist is a safe proxy for "already crawled".
                if FinancialReportValue.objects.filter(report=report).exists():
                    continue
            else:
                report = FinancialReport.objects.create(
                    company=company,
                    report_type=report_type,
                    year=year,
                    period=period,
                    term_type=term_type,
                    **report_defaults
                )
                stats['reports'] += 1

            norm_payload_by_id = {}
            value_payload_by_id = {}
            for component_name, items in content.items():
                if not isinstance(items, list):
                    continue

                for item in items:
                    norm_id = item.get('ReportNormID')
                    if not norm_id:
                        continue
                    norm_id = str(norm_id)
                    norm_payload_by_id[norm_id] = build_norm_defaults(item, component_name)
                    value_payload_by_id[norm_id] = to_decimal_or_none(item.get(value_key))

            norm_map, created_norm_count = bulk_upsert_norms(
                report_type=report_type,
                business_type=business_type,
                norm_payload_by_id=norm_payload_by_id,
            )
            stats['norms'] += created_norm_count
            stats['values'] += bulk_replace_report_values(report, norm_map, value_payload_by_id)
    
    return stats


def save_ctkh_data(company, report_type, api_response, latest_only=False):
    """Save CTKH data - Content is LIST with Value1-4 mapping to Head[0-3]"""
    stats = {'reports': 0, 'norms': 0, 'values': 0}
    
    heads = api_response.get('Head', [])
    content = api_response.get('Content', [])
    
    if not heads or not content:
        return stats
    if latest_only and heads:
        heads = heads[:1]
    
    for idx, head in enumerate(heads):
        business_type = head.get('BusinessType')
        year = head.get('YearPeriod')
        period = head.get('TermCode', head.get('TermName', ''))
        raw_term_type = head.get('ReportTermID', 1)
        term_type = 1 if raw_term_type == 1 else 2
        
        if not year:
            continue
        
        value_key = f'Value{idx + 1}'
        
        report_defaults = {
            'business_type': business_type,
            'unit': 1,
        }

        with transaction.atomic():
            # Check if this report already exists
            report = FinancialReport.objects.filter(
                company=company,
                report_type=report_type,
                year=year,
                period=period,
                term_type=term_type
            ).first()

            if report:
                # Update attributes if needed
                requires_update = False
                for k, v in report_defaults.items():
                    if getattr(report, k) != v:
                        setattr(report, k, v)
                        requires_update = True
                if requires_update:
                    report.save(update_fields=list(report_defaults.keys()) + ['updated_at'])
                
                # Skip re-saving all CTKH values if they already exist
                if FinancialReportValue.objects.filter(report=report).exists():
                    continue
            else:
                report = FinancialReport.objects.create(
                    company=company,
                    report_type=report_type,
                    year=year,
                    period=period,
                    term_type=term_type,
                    **report_defaults
                )
                stats['reports'] += 1

            norm_payload_by_id = {}
            value_payload_by_id = {}
            for item in content:
                norm_id = item.get('ReportNormID')
                if not norm_id:
                    continue
                norm_id = str(norm_id)
                norm_payload_by_id[norm_id] = build_norm_defaults(item, 'CTKH')
                value_payload_by_id[norm_id] = to_decimal_or_none(item.get(value_key))

            norm_map, created_norm_count = bulk_upsert_norms(
                report_type=report_type,
                business_type=business_type,
                norm_payload_by_id=norm_payload_by_id,
            )
            stats['norms'] += created_norm_count
            stats['values'] += bulk_replace_report_values(report, norm_map, value_payload_by_id)
    
    return stats

async def crawl_company(session, semaphore, ticker, report_types, term_type=2, latest_only=False):
    """Crawl all report types for a company"""
    async with semaphore:
        # Use sync_to_async for Django ORM
        get_company = sync_to_async(lambda: Company.objects.filter(ticker=ticker).first(), thread_sensitive=True)
        company = await get_company()
        
        if not company:
            print(f"[{ticker}] Not found")
            return
        
        term_str = "Yearly" if term_type == 1 else "Quarterly"
        total_reports = 0
        
        for report_type in report_types:
            page = 1
            max_pages = 1 if latest_only else 10
            while page <= max_pages:
                data = await fetch_report(session, ticker, report_type, term_type, page)
                
                if not data or not data.get('Head'):
                    break
                
                # Wrap save function with sync_to_async
                save_data = sync_to_async(save_financial_data, thread_sensitive=True)
                stats = await save_data(company, report_type, data, latest_only=latest_only)
                total_reports += stats['reports']
                
                if len(data['Head']) < 4:
                    break
                
                page += 1
                await asyncio.sleep(0.1)  # Small delay between pages
        
        print(f"[{ticker}] ({term_str}) - {total_reports} reports")


async def _refresh_health_scores(skip_refresh=False):
    """Run optional refresh scoring MVs after crawl."""
    from django.db import connection

    if skip_refresh:
        print("\n--- Health Scoring: Refresh skipped (--skip-refresh/--skip-health) ---")
        return

    def _do_refresh():
        try:
            with connection.cursor() as cursor:
                # Refresh all materialized views
                print("\n--- Health Scoring: Refresh materialized views ---")
                cursor.execute("SELECT * FROM refresh_scores(force_all := TRUE)")
                for row in cursor.fetchall():
                    print(f"  [{row[0]}] {row[1]}")
        except Exception as e:
            print(f"  [WARN] Health scoring refresh skipped: {e}")

    refresh = sync_to_async(_do_refresh, thread_sensitive=True)
    await refresh()


async def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--tickers', type=str, help='Comma-separated list of tickers to crawl')
    parser.add_argument('--type', type=str, help='Specific report type to crawl (e.g. LCTT, KQKD, CDKT, CSTC, CTKH)')
    parser.add_argument('--term', type=int, choices=[0, 1, 2], default=0, help='Term type: 0=Both (default), 1=Yearly, 2=Quarterly')
    parser.add_argument('--latest', action='store_true', help='Only crawl the most recent period per report type/term')
    parser.add_argument('--from-ticker', type=str, help='Start crawling from this ticker (inclusive) in ticker order')
    parser.add_argument('--skip-refresh', action='store_true', help='Skip refresh_scores() materialized view refresh after crawl')
    parser.add_argument('--skip-health', action='store_true', help='Skip refresh after crawl')
    args = parser.parse_args()

    skip_refresh = args.skip_health or args.skip_refresh
    
    report_types_to_crawl = []
    if args.type:
        report_types_to_crawl = [args.type.upper()]
    else:
        report_types_to_crawl = REPORT_TYPES + ['CTKH']
    
    if args.tickers:
        # Crawl specific tickers
        tickers = [t.strip().upper() for t in args.tickers.split(',')]
        print(f"Async crawling {len(tickers)} specific tickers...")
    else:
        # Get all companies
        from_ticker = args.from_ticker.upper() if args.from_ticker else None
        def load_companies():
            qs = Company.objects.filter(is_active=True)
            if from_ticker:
                qs = qs.filter(ticker__gte=from_ticker)
            return list(qs.order_by('ticker'))
        get_companies = sync_to_async(load_companies, thread_sensitive=True)
        companies = await get_companies()
        tickers = [c.ticker for c in companies]
        start_msg = f"from {from_ticker} onward" if from_ticker else "for all active companies"
        print(f"Async crawling financial reports {start_msg} ({len(tickers)} companies)...")
    
    # Determine which term types to crawl
    term_types = [args.term] if args.term in (1, 2) else [1, 2]
    
    print(f"Report types: {', '.join(report_types_to_crawl)}")
    print(f"Term types: {', '.join(['Yearly (1)' if t==1 else 'Quarterly (2)' for t in term_types])}")
    print(f"Latest only: {'Yes' if args.latest else 'No'}")
    print(f"Health refresh: {'Skip' if skip_refresh else 'Run'}")
    print(f"Concurrent requests: {MAX_CONCURRENT}")
    print("-" * 50)
    
    overall_start = time.time()
    semaphore = asyncio.Semaphore(MAX_CONCURRENT)
    
    # Use certifi certificates for proper SSL verification on all platforms
    ssl_context = ssl.create_default_context(cafile=certifi.where())
    connector = aiohttp.TCPConnector(ssl=ssl_context)
    async with aiohttp.ClientSession(connector=connector) as session:
        for term in term_types:
            term_start = time.time()
            print(f"--- Crawling term {term} ({'Yearly' if term==1 else 'Quarterly'}) ---")
            tasks = [crawl_company(session, semaphore, ticker, report_types_to_crawl, term, latest_only=args.latest) for ticker in tickers]
            await asyncio.gather(*tasks)
            term_elapsed = time.time() - term_start
            print(f"--- Term {term} done in {term_elapsed:.1f}s ({term_elapsed/60:.1f} minutes) ---")
    
    elapsed = time.time() - overall_start
    print("-" * 50)
    print(f"Completed all terms in {elapsed:.1f}s ({elapsed/60:.1f} minutes)")
    print(f"  Speed: {len(tickers)/elapsed*60:.0f} companies/minute (across all terms)")
    
    # Optional post-crawl health scoring steps
    await _refresh_health_scores(skip_refresh=skip_refresh)

if __name__ == '__main__':
    asyncio.run(main())
