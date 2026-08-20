"""
CLAW-Native Financial Health Scoring Pipeline.

Reads from CLAW canonical tables (equity_ratios.stock_ratios,
equity_core.stock_statements, equity_core.stock_profile), calculates
percentile rankings within ICB industry groups, and scores across
5 pillars (Profitability, Growth, Leverage, Efficiency, Valuation)
with industry-specific weights.
"""
import json
import logging
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.db import connection

from clawdata.health_metric_i18n import get_metric_i18n

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Load scoring profiles once at module import
# ---------------------------------------------------------------------------

_SCORING_PROFILES_PATH = Path(__file__).resolve().parent.parent.parent / 'data' / 'health_calculating' / 'scoring_profiles.json'

_SCORING_PROFILES: dict[str, Any] = {}
try:
    _SCORING_PROFILES = json.loads(_SCORING_PROFILES_PATH.read_text(encoding='utf-8'))
except Exception:
    logger.warning('Could not load scoring_profiles.json from %s', _SCORING_PROFILES_PATH)

PILLAR_KEYS = ('profitability', 'growth', 'leverage', 'efficiency', 'valuation')

# Default pillar weights when no industry profile is found
DEFAULT_WEIGHTS = {
    'profitability': 25,
    'growth': 20,
    'leverage': 20,
    'efficiency': 25,
    'valuation': 10,
}

# Map ratio field names to their metric "direction".
# inverse = True means lower values are better (e.g. D/E, P/E).
# Keys here match equity_ratios.stock_ratios column names.
INVERSE_METRICS = {
    'pe', 'pb', 'ps', 'ev_ebitda', 'peg',
    'debt_equity', 'borrowing_equity', 'financial_leverage',
    'cost_to_income', 'cost_of_fund',
    'npl_ratio', 'loan_deposit',
    'provision_loan_ratio', 'provision_expense_ratio',
    'receivables_days', 'inventory_days', 'cash_cycle',
}

# ICB code to scoring profile key mapping
# The scoring_profiles.json uses Vietnamese keys. We map financial schemas
# to a default profile key, then allow exact ICB code matching.
SCHEMA_TO_DEFAULT_PROFILE = {
    'banking': 'ngan_hang',
    'securities': 'dich_vu_tai_chinh',
    'insurance': 'bao_hiem',
    'corporate': 'hang_dich_vu_cong_nghiep',
}

# ICB Level 3 industry name → scoring profile key in scoring_profiles.json.
# 36 L3 sectors map onto the 19 available profiles. Keys are normalized
# (see _normalize_industry_name) so trivial spacing / casing differences match.
ICB_L3_TO_PROFILE = {
    'ngan hang': 'ngan_hang',
    'dich vu tai chinh': 'dich_vu_tai_chinh',
    'bao hiem phi nhan tho': 'bao_hiem',
    'bao hiem nhan tho': 'bao_hiem',
    'bat dong san': 'bat_dong_san',
    'xay dung va vat lieu': 'xay_dung_vat_lieu',
    'ban le': 'ban_le',
    'phan phoi thuc pham & duoc pham': 'ban_le',
    'san xuat dau khi': 'dau_khi',
    'thiet bi, dich vu va phan phoi dau khi': 'dau_khi',
    'phan mem & dich vu may tinh': 'cong_nghe_thong_tin',
    'thiet bi va phan cung': 'cong_nghe_thong_tin',
    'duoc pham': 'y_te',
    'thiet bi va dich vu y te': 'y_te',
    'vien thong di dong': 'vien_thong',
    'vien thong co dinh': 'vien_thong',
    'san xuat thuc pham': 'thuc_pham_do_uong',
    'bia va do uong': 'thuc_pham_do_uong',
    'hoa chat': 'hoa_chat',
    'khai khoang': 'tai_nguyen_co_ban',
    'kim loai': 'tai_nguyen_co_ban',
    'lam nghiep va giay': 'tai_nguyen_co_ban',
    'san xuat & phan phoi dien': 'dien_nuoc_xang_dau',
    'nuoc & khi dot': 'dien_nuoc_xang_dau',
    'hang ca nhan': 'hang_ca_nhan_gia_dung',
    'hang gia dung': 'hang_ca_nhan_gia_dung',
    'hang hoa giai tri': 'hang_ca_nhan_gia_dung',
    'thuoc la': 'hang_ca_nhan_gia_dung',
    'du lich & giai tri': 'du_lich_giai_tri',
    'truyen thong': 'truyen_thong',
    'o to va phu tung': 'o_to_phu_tung',
    'tu van & ho tro kinh doanh': 'hang_dich_vu_cong_nghiep',
    'van tai': 'van_tai',
    'hang cong nghiep': 'hang_dich_vu_cong_nghiep',
    'cong nghiep nang': 'hang_dich_vu_cong_nghiep',
    'dien tu & thiet bi dien': 'hang_dich_vu_cong_nghiep',
    'quy dau tu': 'quy_dau_tu',
}


def _normalize_industry_name(name: Any) -> str:
    """Normalize a Vietnamese industry name for dictionary matching.

    Lowercases, strips, and collapses internal whitespace. Vietnamese
    diacritics are removed so 'Ngân hàng' and 'ngan hang' both match.
    """
    import unicodedata
    raw = str(name or '').strip().lower()
    if not raw:
        return ''
    decomposed = unicodedata.normalize('NFD', raw)
    stripped = ''.join(ch for ch in decomposed if unicodedata.category(ch) != 'Mn')
    stripped = stripped.replace('đ', 'd')
    return ' '.join(stripped.split())


def _resolve_profile_key(icb_l3_name: Any, financial_schema: str) -> str:
    """Resolve the scoring profile key from the ICB L3 industry name.

    Order: exact L3-name match → financial-schema default → corporate.
    """
    normalized = _normalize_industry_name(icb_l3_name)
    if normalized in ICB_L3_TO_PROFILE:
        return ICB_L3_TO_PROFILE[normalized]
    return SCHEMA_TO_DEFAULT_PROFILE.get(financial_schema, 'hang_dich_vu_cong_nghiep')


# Metrics we can actually read from stock_ratios (the wide-format table).
# Maps readable ratio field names to column names in equity_ratios.stock_ratios.
AVAILABLE_RATIO_METRICS = {
    # Profitability
    'roe', 'roa', 'eps', 'gross_margin', 'ebit_margin', 'net_margin', 'roic',
    'nim', 'ebit',
    # Growth
    'profit_growth', 'revenue_growth', 'credit_growth', 'deposit_growth', 'nii_growth',
    # Leverage
    'debt_equity', 'borrowing_equity', 'financial_leverage', 'interest_coverage',
    'current_ratio', 'cash_ratio', 'quick_ratio',
    'car', 'npl_ratio', 'coverage_ratio', 'loan_deposit',
    'provision_loan_ratio', 'provision_expense_ratio',
    # Efficiency
    'cost_to_income', 'asset_turnover', 'fa_turnover',
    'receivables_days', 'inventory_days', 'payables_days', 'cash_cycle',
    'yield_earn_asset', 'cost_of_fund', 'net_fee_margin',
    'non_interest_ratio', 'casa',
    # Valuation
    'pe', 'pb', 'ps', 'ev_ebitda', 'peg',
    # Size
    'revenue', 'net_income', 'market_cap', 'shares_out',
    'total_assets', 'total_liab', 'equity',
    'total_loans', 'total_deposits',
}

# Derived metrics that are computed from AVAILABLE_RATIO_METRICS fields
# (used by profiles with source='derived'). The scoring pipeline computes
# these on-the-fly rather than reading them from stock_ratios.
DERIVED_RATIO_METRICS = {
    'equity_to_assets',   # equity / total_assets
    'equity_to_deposits', # equity / total_deposits
    'equity_turnover',    # revenue / equity
}


# Map pillar keys to the ratio fields most relevant for scoring.
# Each list is ordered by importance. The actual weights per metric
# are divided evenly within each pillar unless the profile specifies differently.
PILLAR_METRIC_MAP = {
    'profitability': {
        'corporate': ['roe', 'roa', 'gross_margin', 'net_margin', 'eps'],
        'banking': ['nim', 'roe', 'roa', 'eps'],
        'securities': ['roe', 'roa', 'eps', 'net_margin'],
        'insurance': ['gross_margin', 'roe', 'roa', 'net_margin'],
    },
    'growth': {
        'corporate': ['revenue_growth', 'profit_growth'],
        'banking': ['profit_growth', 'credit_growth', 'deposit_growth', 'nii_growth'],
        'securities': ['revenue_growth', 'profit_growth'],
        'insurance': ['revenue_growth', 'profit_growth'],
    },
    'leverage': {
        'corporate': ['debt_equity', 'interest_coverage', 'current_ratio', 'quick_ratio'],
        'banking': ['car', 'npl_ratio', 'coverage_ratio', 'loan_deposit'],
        'securities': ['debt_equity', 'current_ratio', 'quick_ratio'],
        'insurance': ['current_ratio', 'quick_ratio', 'debt_equity'],
    },
    'efficiency': {
        'corporate': ['asset_turnover', 'fa_turnover', 'receivables_days', 'inventory_days'],
        'banking': ['cost_to_income', 'yield_earn_asset', 'cost_of_fund', 'casa'],
        'securities': ['asset_turnover', 'receivables_days'],
        'insurance': ['asset_turnover'],
    },
    'valuation': {
        'corporate': ['pe', 'pb', 'ev_ebitda'],
        'banking': ['pb', 'pe'],
        'securities': ['pb', 'pe'],
        'insurance': ['pb', 'pe'],
    },
}

# Map the Vietnamese metric descriptions used in scoring_profiles.json to the
# ratio field codes available in equity_ratios.stock_ratios. Keys are normalized
# via _normalize_industry_name (diacritics removed, whitespace collapsed) so the
# verbose JSON labels match regardless of spacing. Metrics whose underlying field
# is not in AVAILABLE_RATIO_METRICS are intentionally absent and get skipped.
PROFILE_METRIC_TO_FIELD = {
    # Profitability
    'roe binh quan 4 quy gan nhat': 'roe',
    'ty suat loi nhuan tren von chu so huu binh quan (roea)': 'roe',
    'roa binh quan 4 quy gan nhat': 'roa',
    'thu nhap tren moi co phan cua 4 quy gan nhat (eps)': 'eps',
    'ty suat loi nhuan gop bien': 'gross_margin',
    'ty le lai ebitda': 'ebit_margin',
    'ty suat sinh loi tren doanh thu thuan': 'net_margin',
    'ty le thu nhap lai thuan (nim)': 'nim',
    'gia von hang ban/doanh thu thuan': 'gross_margin',
    # Growth
    'tang truong doanh thu thuan': 'revenue_growth',
    'tang truong loi nhuan sau thue cua cd cong ty me': 'profit_growth',
    'tang truong loi nhuan sau thue cua cd ngan hang me': 'profit_growth',
    'tang truong loi nhuan gop': 'profit_growth',
    'tang truong du no cho vay': 'credit_growth',
    'tang truong huy dong von khach hang': 'deposit_growth',
    'tang truong thu nhap lai thuan': 'nii_growth',
    'tang truong von chu so huu': 'revenue_growth',
    'tang truong tong tai san': 'revenue_growth',
    # Leverage / financial safety
    'ty so no tren von chu so huu': 'debt_equity',
    'ty so no tren tong tai san': 'debt_equity',
    'ty so no vay tren tong tai san': 'borrowing_equity',
    'kha nang thanh toan lai vay': 'interest_coverage',
    'ty so thanh toan hien hanh (ngan han)': 'current_ratio',
    'ty so thanh toan nhanh': 'quick_ratio',
    'ty so thanh toan bang tien mat': 'cash_ratio',
    'von chu so huu/tong tai san co': 'car',
    'du phong rui ro tin dung/tong du no': 'provision_loan_ratio',
    'du no cho vay khach hang/tong von huy dong (ldr)': 'loan_deposit',
    # Efficiency
    'ty le chi phi hoat dong/tong thu nhap hdkd truoc du phong (cir)': 'cost_to_income',
    'tai san co sinh lai/tong tai san co': 'yield_earn_asset',
    'ty suat sinh loi cua tai san co sinh lai (yoea)': 'yield_earn_asset',
    'ty le chi phi hinh thanh tai san co sinh lai (cof)': 'cost_of_fund',
    'vong quay tong tai san (hieu suat su dung toan bo tai san)': 'asset_turnover',
    'vong quay tai san co dinh (hieu suat su dung tai san co dinh)': 'fa_turnover',
    'vong quay hang ton kho': 'inventory_days',
    'thoi gian ton kho binh quan': 'inventory_days',
    'vong quay phai thu khach hang': 'receivables_days',
    'thoi gian thu tien khach hang binh quan': 'receivables_days',
    # Valuation
    'chi so gia thi truong tren gia tri so sach (p/b)': 'pb',
    'chi so gia thi truong tren thu nhap (p/e)': 'pe',
    'chi so gia thi truong tren doanh thu thuan (p/s)': 'ps',
    'gia tri doanh nghiep tren loi nhuan truoc thue, khau hao va lai vay (ev/ebitda)': 'ev_ebitda',
}


def _extract_pillar_metrics(profile: dict[str, Any]) -> dict[str, list[str]]:
    """Extract per-pillar field codes from a scoring profile.

    Reads the verbose Vietnamese metric descriptions from the profile JSON,
    maps each to a ratio field code via PROFILE_METRIC_TO_FIELD, and keeps only
    fields present in AVAILABLE_RATIO_METRICS. Order is preserved and duplicates
    removed. Pillars that map to no available field are returned empty so the
    caller can fall back to PILLAR_METRIC_MAP.
    """
    result: dict[str, list[str]] = {}
    pillars = profile.get('pillars', {}) if profile else {}
    for pillar in PILLAR_KEYS:
        fields: list[str] = []
        seen: set[str] = set()
        for desc in pillars.get(pillar, {}).get('metrics', []):
            key = _normalize_industry_name(desc)
            field = PROFILE_METRIC_TO_FIELD.get(key)
            if field and field in AVAILABLE_RATIO_METRICS and field not in seen:
                fields.append(field)
                seen.add(field)
        result[pillar] = fields
    return result


# Confidence thresholds
MIN_PILLARS_HIGH = 4
MIN_PILLARS_MEDIUM = 3
MIN_AVG_METRICS_HIGH = 0.6
MIN_AVG_METRICS_MEDIUM = 0.4


@dataclass
class MetricScore:
    """Score result for a single metric."""
    metric_name: str
    field_name: str
    current_value: float | None
    previous_value: float | None
    percentile: float | None  # 0-100
    score: float | None  # 0.5-5.0
    previous_score: float | None
    weight: float
    is_inverse: bool


@dataclass
class PillarResult:
    """Aggregated score for a pillar."""
    pillar: str
    score: float | None
    previous_score: float | None
    weight: int
    metric_count: int
    metrics_available: int
    metrics: list[MetricScore] = field(default_factory=list)


@dataclass
class HealthScoreResult:
    """Complete health score for a ticker."""
    ticker: str
    year: int
    period: str
    financial_schema: str
    industry_name: str | None
    icb_code: str | None
    health_score: float | None
    previous_health_score: float | None
    confidence_level: str  # HIGH, MEDIUM, LOW
    pillar_count: int
    avg_metric_coverage: float
    pillars: dict[str, PillarResult]
    industry_rank: int | None
    industry_total: int | None
    previous_year: int | None = None
    previous_period: str | None = None
    profile_key: str | None = None
    industry_name_en: str | None = None
    industry_name_cn: str | None = None
    industry_name_tw: str | None = None


def _detect_financial_schema(icb_code: Any, icb_code_l3: Any = None) -> str:
    """Detect financial schema from ICB codes."""
    code = str(icb_code or '')
    code_l3 = str(icb_code_l3 or '')
    if code_l3.startswith('835') or code.startswith('835'):
        return 'banking'
    if code_l3.startswith('877') or code.startswith('877'):
        return 'securities'
    if code_l3.startswith(('853', '857')) or code.startswith(('853', '857')):
        return 'insurance'
    return 'corporate'


def _get_profile(profile_key: str) -> dict[str, Any]:
    """Return the scoring profile object for a profile key (empty dict if absent)."""
    return _SCORING_PROFILES.get(profile_key) or {}


def _get_profile_weights(profile_key: str) -> dict[str, int]:
    """Get pillar weights from a scoring profile by its key.

    Accepts either a Vietnamese profile key ('ngan_hang') or an English
    financial schema name ('banking') — schema names are translated via
    SCHEMA_TO_DEFAULT_PROFILE before lookup.
    """
    if profile_key not in _SCORING_PROFILES:
        profile_key = SCHEMA_TO_DEFAULT_PROFILE.get(profile_key, profile_key)
    profile = _SCORING_PROFILES.get(profile_key)
    if not profile or 'pillars' not in profile:
        return dict(DEFAULT_WEIGHTS)
    weights = {}
    for pillar in PILLAR_KEYS:
        pillar_data = profile['pillars'].get(pillar, {})
        weights[pillar] = pillar_data.get('weight', DEFAULT_WEIGHTS.get(pillar, 20))
    return weights


def _percentile_to_score(percentile: float | None) -> float | None:
    """Convert a 0-100 percentile to a 0.5-5.0 score.

    The mapping is linear:
        percentile 0   -> score 0.5
        percentile 100 -> score 5.0
    """
    if percentile is None:
        return None
    clamped = max(0.0, min(100.0, percentile))
    return round(0.5 + (clamped / 100.0) * 4.5, 4)


def _compute_percentile(value: float, peer_values: list[float], is_inverse: bool) -> float | None:
    """Compute percentile rank of value within peer_values.

    For inverse metrics (lower is better), we flip the ranking.
    Returns a float 0-100, or None if no valid peers.
    """
    if not peer_values:
        return None
    n = len(peer_values)
    if n == 1:
        return 50.0  # only one peer → median

    if is_inverse:
        # For inverse metrics, count how many peers have values >= this value
        # (higher value = worse, so more peers >= you = better rank)
        count_below_or_equal = sum(1 for v in peer_values if v >= value)
    else:
        count_below_or_equal = sum(1 for v in peer_values if v <= value)

    # Percentile rank (exclusive of self for tie-breaking)
    percentile = ((count_below_or_equal - 1) / (n - 1)) * 100.0 if n > 1 else 50.0
    return round(max(0.0, min(100.0, percentile)), 4)


def _decimal_to_float(value: Any) -> float | None:
    """Convert Decimal/numeric to float, return None for nulls."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def fetch_company_icb(ticker: str) -> dict[str, Any] | None:
    """Fetch ICB code and industry info for a ticker from stock_profile.

    Returns both the L4 (exact icb_code) and L3 codes plus the L3 industry
    name with i18n labels (used for peer grouping and profile resolution).
    """
    sql = """
        SELECT sp.icb_code, sp.icb_code_l3,
               icb.icb_name AS l4_name,
               l3.icb_name AS l3_name,
               i18n.name_vi, i18n.name_en, i18n.name_zh_cn, i18n.name_zh_tw
        FROM equity_core.stock_profile sp
        LEFT JOIN equity_core.icb_industry icb ON icb.icb_code = sp.icb_code
        LEFT JOIN equity_core.icb_industry l3 ON l3.icb_code = sp.icb_code_l3
        LEFT JOIN tradingweb_ref.icb_i18n i18n
          ON i18n.icb_code = sp.icb_code_l3
         AND i18n.is_active = true
        WHERE sp.symbol = %s
        LIMIT 1
    """
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute(sql, [ticker])
        row = cursor.fetchone()
    if not row:
        return None
    l3_name = row[4] or row[3]  # prefer i18n name_vi, fall back to icb_industry l3 name
    return {
        'icb_code': row[0],
        'icb_code_l3': row[1],
        'icb_name': row[2],            # L4 name (legacy)
        'icb_l3_name': l3_name,
        'icb_l3_name_en': row[5],
        'icb_l3_name_cn': row[6],
        'icb_l3_name_tw': row[7],
    }


def fetch_latest_ratios(
    ticker: str,
    frequency: str = 'quarter',
    limit: int = 2,
) -> list[dict[str, Any]]:
    """Fetch the latest ratio rows for a ticker from stock_ratios.

    Returns up to `limit` rows (most recent first) so we can compute
    current and previous period scores.
    """
    columns = ', '.join(sorted(AVAILABLE_RATIO_METRICS))
    sql = f"""
        SELECT DISTINCT ON (symbol, year, period)
            symbol, year, period, frequency, {columns}
        FROM equity_ratios.stock_ratios
        WHERE symbol = %s AND frequency = %s
        ORDER BY symbol, year DESC, period DESC
        LIMIT %s
    """
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        cursor.execute(sql, [ticker, frequency, limit])
        col_names = [col[0] for col in cursor.description]
        rows = [dict(zip(col_names, row)) for row in cursor.fetchall()]
    return rows


def fetch_peer_ratios(
    icb_code_l3: str,
    year: int,
    period: int,
    frequency: str = 'quarter',
    metrics: list[str] | None = None,
) -> dict[str, list[float]]:
    """Fetch ratio values for all peers in the same ICB L3 industry group.

    Peers are grouped at ICB Level 3 (broader than the exact L4 icb_code) so
    percentile rankings have a larger, more stable peer set.
    Returns {metric_name: [list of float values]} for the specified period.
    Only includes non-null values.
    """
    if not metrics:
        metrics = sorted(AVAILABLE_RATIO_METRICS)

    # Validate metric names against allowed set
    safe_metrics = [m for m in metrics if m in AVAILABLE_RATIO_METRICS]
    if not safe_metrics:
        return {}

    columns = ', '.join(f'r.{m}' for m in safe_metrics)

    sql = f"""
        SELECT {columns}
        FROM equity_ratios.stock_ratios r
        INNER JOIN equity_core.stock_profile sp ON sp.symbol = r.symbol
        WHERE sp.icb_code_l3 = %s
          AND r.year = %s
          AND r.period = %s
          AND r.frequency = %s
    """
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        cursor.execute(sql, [icb_code_l3, year, period, frequency])
        col_names = [col[0] for col in cursor.description]
        rows = cursor.fetchall()

    result: dict[str, list[float]] = {m: [] for m in safe_metrics}
    for row in rows:
        row_dict = dict(zip(col_names, row))
        for m in safe_metrics:
            val = _decimal_to_float(row_dict.get(m))
            if val is not None:
                result[m].append(val)
    return result


def _resolve_pillar_metrics(profile: dict[str, Any], financial_schema: str) -> dict[str, list[str]]:
    """Build the per-pillar metric field list for a profile.

    Prefer the profile's metric list (mapped to available ratio fields);
    fall back to the hardcoded schema map for any pillar that maps to nothing.
    """
    profile_pillar_metrics = _extract_pillar_metrics(profile)
    pillar_metrics: dict[str, list[str]] = {}
    for pillar in PILLAR_KEYS:
        metrics = profile_pillar_metrics.get(pillar) or []
        if not metrics:
            schema_metrics = PILLAR_METRIC_MAP.get(pillar, {})
            metrics = schema_metrics.get(financial_schema, schema_metrics.get('corporate', []))
        pillar_metrics[pillar] = metrics
    return pillar_metrics


def _score_pillars(
    current_row: dict[str, Any],
    previous_row: dict[str, Any] | None,
    pillar_metrics: dict[str, list[str]],
    weights: dict[str, int],
    peer_data: dict[str, list[float]],
) -> tuple[dict[str, PillarResult], int, float]:
    """Score all pillars for one company at one period.

    Pure scoring core shared by the single-company path and the industry
    ranking path. Returns (pillar_results, scored_pillars, total_coverage).
    """
    pillar_results: dict[str, PillarResult] = {}
    scored_pillars = 0
    total_coverage = 0.0

    for pillar in PILLAR_KEYS:
        metrics = pillar_metrics[pillar]
        metric_count = len(metrics)
        if metric_count == 0:
            pillar_results[pillar] = PillarResult(
                pillar=pillar,
                score=None,
                previous_score=None,
                weight=weights.get(pillar, 20),
                metric_count=0,
                metrics_available=0,
            )
            continue

        metric_weight = 1.0 / metric_count
        metric_scores: list[MetricScore] = []
        weighted_score_sum = 0.0
        weighted_prev_sum = 0.0
        total_weight = 0.0
        total_prev_weight = 0.0
        metrics_available = 0

        for metric_field in metrics:
            is_inverse = metric_field in INVERSE_METRICS
            current_value = _decimal_to_float(current_row.get(metric_field))
            previous_value = _decimal_to_float(previous_row.get(metric_field)) if previous_row else None

            peer_values = peer_data.get(metric_field, [])
            percentile = None
            score = None
            if current_value is not None and len(peer_values) > 0:
                percentile = _compute_percentile(current_value, peer_values, is_inverse)
                score = _percentile_to_score(percentile)
                weighted_score_sum += score * metric_weight
                total_weight += metric_weight
                metrics_available += 1

            prev_score = None
            if previous_value is not None and len(peer_values) > 0:
                prev_percentile = _compute_percentile(previous_value, peer_values, is_inverse)
                prev_score = _percentile_to_score(prev_percentile)
                weighted_prev_sum += prev_score * metric_weight
                total_prev_weight += metric_weight

            metric_scores.append(MetricScore(
                metric_name=metric_field,
                field_name=metric_field,
                current_value=current_value,
                previous_value=previous_value,
                percentile=percentile,
                score=score,
                previous_score=prev_score,
                weight=round(metric_weight, 6),
                is_inverse=is_inverse,
            ))

        pillar_score = None
        if total_weight > 0:
            pillar_score = round(weighted_score_sum / total_weight, 4)
            scored_pillars += 1

        pillar_prev_score = None
        if total_prev_weight > 0:
            pillar_prev_score = round(weighted_prev_sum / total_prev_weight, 4)

        coverage = metrics_available / metric_count if metric_count > 0 else 0
        total_coverage += coverage

        pillar_results[pillar] = PillarResult(
            pillar=pillar,
            score=pillar_score,
            previous_score=pillar_prev_score,
            weight=weights.get(pillar, 20),
            metric_count=metric_count,
            metrics_available=metrics_available,
            metrics=metric_scores,
        )

    return pillar_results, scored_pillars, total_coverage


def _overall_score(pillar_results: dict[str, PillarResult]) -> tuple[float | None, float | None]:
    """Weighted average of pillar scores → (health_score, prev_health_score)."""
    health_score = None
    prev_health_score = None
    weight_sum = 0
    score_sum = 0.0
    prev_weight_sum = 0
    prev_score_sum = 0.0
    for pillar in PILLAR_KEYS:
        pr = pillar_results[pillar]
        if pr.score is not None:
            score_sum += pr.score * pr.weight
            weight_sum += pr.weight
        if pr.previous_score is not None:
            prev_score_sum += pr.previous_score * pr.weight
            prev_weight_sum += pr.weight
    if weight_sum > 0:
        health_score = round(max(0.5, min(5.0, score_sum / weight_sum)), 2)
    if prev_weight_sum > 0:
        prev_health_score = round(max(0.5, min(5.0, prev_score_sum / prev_weight_sum)), 2)
    return health_score, prev_health_score


def calculate_health_score(
    ticker: str,
    period_type: str = 'quarterly',
    year: int | None = None,
    period: str | None = None,
) -> HealthScoreResult | None:
    """Calculate the complete health score for a ticker.

    Args:
        ticker: Stock ticker symbol (e.g. 'VCB', 'FPT')
        period_type: 'quarterly' or 'yearly'
        year: Specific year (optional, defaults to latest)
        period: Specific period e.g. 'Q1' (optional, defaults to latest)

    Returns:
        HealthScoreResult or None if ticker not found
    """
    ticker = ticker.upper()

    # 1. Get company ICB info
    icb_info = fetch_company_icb(ticker)
    if not icb_info:
        return None

    icb_code = str(icb_info.get('icb_code') or '')
    icb_code_l3 = icb_info.get('icb_code_l3')
    icb_l3_name = icb_info.get('icb_l3_name')
    financial_schema = _detect_financial_schema(icb_code, icb_code_l3)

    # 2. Resolve industry profile (ICB L3 → profile key) and pillar weights
    profile_key = _resolve_profile_key(icb_l3_name, financial_schema)
    profile = _get_profile(profile_key)
    weights = _get_profile_weights(profile_key)

    # 3. Fetch ratio history for this ticker. We need enough rows to locate the
    # year-over-year comparison period (same period, previous year), so fetch a
    # window of recent periods rather than just the latest two.
    frequency = 'annual' if period_type == 'yearly' else 'quarter'
    all_rows = fetch_latest_ratios(ticker, frequency=frequency, limit=60)

    if not all_rows:
        return None

    # Select current period
    current_row = all_rows[0]
    cur_year = int(current_row['year'])
    cur_period = int(current_row['period'])

    # If specific year/period requested, find the matching row
    if year is not None:
        target_period_num = None
        if period and period.upper().startswith('Q'):
            try:
                target_period_num = int(period[1:])
            except ValueError:
                pass

        matched = None
        for row in all_rows:
            row_year = int(row['year'])
            row_period = int(row['period'])
            if row_year == year:
                if target_period_num is None or row_period == target_period_num:
                    matched = row
                    break

        if not matched:
            return None

        current_row = matched
        cur_year = int(matched['year'])
        cur_period = int(matched['period'])

    # Year-over-year previous: same period, previous year (loại bỏ tính mùa vụ).
    # For annual frequency this naturally resolves to the prior year.
    previous_row = None
    for row in all_rows:
        if int(row['year']) == cur_year - 1 and int(row['period']) == cur_period:
            previous_row = row
            break


    # 4. Determine which metrics to use per pillar (profile-driven, with fallback)
    pillar_metrics = _resolve_pillar_metrics(profile, financial_schema)
    all_needed_metrics = set()
    for metrics in pillar_metrics.values():
        all_needed_metrics.update(metrics)

    # 5. Fetch peer data for percentile calculation (grouped at ICB L3)
    peer_data = fetch_peer_ratios(
        icb_code_l3=icb_code_l3,
        year=cur_year,
        period=cur_period,
        frequency=frequency,
        metrics=sorted(all_needed_metrics),
    )

    # 6-7. Score pillars + overall health score (shared core)
    pillar_results, scored_pillars, total_coverage = _score_pillars(
        current_row, previous_row, pillar_metrics, weights, peer_data,
    )
    health_score, prev_health_score = _overall_score(pillar_results)

    # 8. Confidence level
    avg_coverage = total_coverage / len(PILLAR_KEYS) if PILLAR_KEYS else 0
    if scored_pillars >= MIN_PILLARS_HIGH and avg_coverage >= MIN_AVG_METRICS_HIGH:
        confidence = 'HIGH'
    elif scored_pillars >= MIN_PILLARS_MEDIUM and avg_coverage >= MIN_AVG_METRICS_MEDIUM:
        confidence = 'MEDIUM'
    else:
        confidence = 'LOW'

    # 9. Industry rank (within ICB L3 peer group, ranked by health_score)
    industry_rank, industry_total = _calculate_industry_rank(
        ticker, icb_code_l3, cur_year, cur_period, frequency, financial_schema, profile_key,
    )

    period_str = f'Q{cur_period}' if frequency == 'quarter' else 'Y'

    # Previous period label (from the actual previous ratio row)
    prev_year_val = int(previous_row['year']) if previous_row else None
    prev_period_val = None
    if previous_row is not None:
        prev_p = int(previous_row['period'])
        prev_period_val = f'Q{prev_p}' if frequency == 'quarter' else 'Y'

    return HealthScoreResult(
        ticker=ticker,
        year=cur_year,
        period=period_str,
        financial_schema=financial_schema,
        industry_name=icb_l3_name,
        icb_code=icb_code,
        health_score=health_score,
        previous_health_score=prev_health_score,
        confidence_level=confidence,
        pillar_count=scored_pillars,
        avg_metric_coverage=round(avg_coverage, 4),
        pillars=pillar_results,
        industry_rank=industry_rank,
        industry_total=industry_total,
        previous_year=prev_year_val,
        previous_period=prev_period_val,
        profile_key=profile_key,
        industry_name_en=icb_info.get('icb_l3_name_en'),
        industry_name_cn=icb_info.get('icb_l3_name_cn'),
        industry_name_tw=icb_info.get('icb_l3_name_tw'),
    )


def _fetch_industry_ratio_rows(
    icb_code_l3: str,
    year: int,
    period: int,
    frequency: str,
) -> list[dict[str, Any]]:
    """Fetch ratio rows (all available metrics) for every peer in an ICB L3 group
    at a specific period, joined with company display names.
    """
    columns = ', '.join(f'r.{m}' for m in sorted(AVAILABLE_RATIO_METRICS))
    sql = f"""
        SELECT r.symbol,
               sp.organ_short_name, sp.organ_name,
               {columns}
        FROM equity_ratios.stock_ratios r
        INNER JOIN equity_core.stock_profile sp ON sp.symbol = r.symbol
        WHERE sp.icb_code_l3 = %s
          AND r.year = %s
          AND r.period = %s
          AND r.frequency = %s
    """
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")
        cursor.execute(sql, [icb_code_l3, year, period, frequency])
        col_names = [col[0] for col in cursor.description]
        return [dict(zip(col_names, row)) for row in cursor.fetchall()]


def calculate_industry_ranking(
    icb_code_l3: str,
    year: int,
    period: int,
    frequency: str,
    profile_key: str,
    financial_schema: str,
    peer_data: dict[str, list[float]] | None = None,
) -> list[dict[str, Any]]:
    """Rank every company in an ICB L3 group by its health_score at one period.

    Returns a list (highest score first) of:
        {rank, ticker, name, health_score}
    Companies with no computable score are placed last (health_score=None).
    Uses the shared _score_pillars core — does NOT call calculate_health_score
    or _calculate_industry_rank (avoids recursion).
    """
    profile = _get_profile(profile_key)
    pillar_metrics = _resolve_pillar_metrics(profile, financial_schema)
    weights = _get_profile_weights(profile_key)

    needed: set[str] = set()
    for metrics in pillar_metrics.values():
        needed.update(metrics)

    if peer_data is None:
        peer_data = fetch_peer_ratios(
            icb_code_l3=icb_code_l3,
            year=year,
            period=period,
            frequency=frequency,
            metrics=sorted(needed),
        )

    rows = _fetch_industry_ratio_rows(icb_code_l3, year, period, frequency)

    scored: list[dict[str, Any]] = []
    for row in rows:
        pillar_results, _, _ = _score_pillars(row, None, pillar_metrics, weights, peer_data)
        health_score, _ = _overall_score(pillar_results)
        scored.append({
            'ticker': row['symbol'],
            'name': row.get('organ_short_name') or row.get('organ_name') or row['symbol'],
            'health_score': health_score,
        })

    # Sort: scored companies (desc by score) first, None scores last
    scored.sort(key=lambda x: (x['health_score'] is None, -(x['health_score'] or 0)))
    for idx, item in enumerate(scored, 1):
        item['rank'] = idx
    return scored


def _calculate_industry_rank(
    ticker: str,
    icb_code_l3: str,
    year: int,
    period: int,
    frequency: str,
    financial_schema: str,
    profile_key: str,
) -> tuple[int | None, int | None]:
    """Return (rank, total) for a ticker within its ICB L3 group, ranked by the
    same health_score shown on the card. Derives from calculate_industry_ranking
    so the card rank and the popup ranking stay consistent.
    """
    ranking = calculate_industry_ranking(
        icb_code_l3, year, period, frequency, profile_key, financial_schema,
    )
    if not ranking:
        return None, None
    total = len(ranking)
    for item in ranking:
        if item['ticker'] == ticker:
            return item['rank'], total
    return None, total



def fetch_available_periods(
    ticker: str,
    period_type: str = 'quarterly',
) -> list[dict[str, Any]]:
    """Fetch available periods that have ratio data for a ticker.

    Returns list of {year, period} dicts, sorted most recent first.
    """
    frequency = 'annual' if period_type == 'yearly' else 'quarter'
    sql = """
        SELECT DISTINCT year, period
        FROM equity_ratios.stock_ratios
        WHERE symbol = %s AND frequency = %s
        ORDER BY year DESC, period DESC
        LIMIT 20
    """
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute(sql, [ticker.upper(), frequency])
        rows = cursor.fetchall()

    results = []
    for row in rows:
        yr = int(row[0])
        per = int(row[1])
        period_str = f'Q{per}' if frequency == 'quarter' else 'Y'
        results.append({'year': yr, 'period': period_str})
    return results


def build_industry_ranking_response(
    ticker: str,
    period_type: str = 'quarterly',
    year: int | None = None,
    period: str | None = None,
) -> dict[str, Any] | None:
    """Build the industry-ranking payload for the ranking popup.

    Ranks every company in the ticker's ICB L3 group by health_score at the
    resolved period, attaches i18n company + industry names, and marks the
    current ticker. Returns None if the ticker has no ICB/ratio data.
    """
    ticker = ticker.upper()
    icb_info = fetch_company_icb(ticker)
    if not icb_info:
        return None
    icb_code = str(icb_info.get('icb_code') or '')
    icb_code_l3 = icb_info.get('icb_code_l3')
    if not icb_code_l3:
        return None
    icb_l3_name = icb_info.get('icb_l3_name')
    financial_schema = _detect_financial_schema(icb_code, icb_code_l3)
    profile_key = _resolve_profile_key(icb_l3_name, financial_schema)

    frequency = 'annual' if period_type == 'yearly' else 'quarter'

    # Resolve the target period: explicit (year/period) or latest available.
    all_rows = fetch_latest_ratios(ticker, frequency=frequency, limit=60)
    if not all_rows:
        return None
    target = all_rows[0]
    if year is not None:
        target_period_num = None
        if period and period.upper().startswith('Q'):
            try:
                target_period_num = int(period[1:])
            except ValueError:
                pass
        match = None
        for row in all_rows:
            if int(row['year']) == year and (target_period_num is None or int(row['period']) == target_period_num):
                match = row
                break
        if match is None:
            return None
        target = match
    tgt_year = int(target['year'])
    tgt_period = int(target['period'])

    ranking = calculate_industry_ranking(
        icb_code_l3, tgt_year, tgt_period, frequency, profile_key, financial_schema,
    )

    # Attach i18n company names in one batch.
    names_by_symbol = _fetch_company_names([item['ticker'] for item in ranking])
    ranking_payload = []
    for item in ranking:
        sym = item['ticker']
        names = names_by_symbol.get(sym, {})
        ranking_payload.append({
            'rank': item['rank'],
            'ticker': sym,
            'name': item['name'],
            'names': {
                'vn': names.get('vi') or item['name'],
                'en': names.get('en'),
                'cn': names.get('cn'),
                'tw': names.get('tw'),
            },
            'health_score': item['health_score'],
            'is_current': sym == ticker,
        })

    period_str = f'Q{tgt_period}' if frequency == 'quarter' else 'Y'
    return {
        'industry': {
            'id': icb_code_l3,
            'name': icb_l3_name,
            'name_en': icb_info.get('icb_l3_name_en'),
            'name_cn': icb_info.get('icb_l3_name_cn'),
            'name_tw': icb_info.get('icb_l3_name_tw'),
        },
        'period': {'year': tgt_year, 'period': period_str},
        'ranking': ranking_payload,
    }


def _fetch_company_names(symbols: list[str]) -> dict[str, dict[str, str]]:
    """Batch-fetch i18n company display names for a list of symbols."""
    if not symbols:
        return {}
    placeholders = ', '.join(['%s'] * len(symbols))
    sql = f"""
        SELECT sp.symbol,
               COALESCE(ci.name_vi, sp.organ_short_name, sp.organ_name) AS name_vi,
               ci.name_en, ci.name_zh_cn, ci.name_zh_tw
        FROM equity_core.stock_profile sp
        LEFT JOIN tradingweb_ref.company_i18n ci
          ON ci.ticker = sp.symbol
         AND ci.is_active = true
        WHERE sp.symbol IN ({placeholders})
    """
    out: dict[str, dict[str, str]] = {}
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET statement_timeout TO '10s'")
            cursor.execute(sql, symbols)
            for row in cursor.fetchall():
                out[row[0]] = {
                    'vi': row[1],
                    'en': row[2],
                    'cn': row[3],
                    'tw': row[4],
                }
    except Exception:
        logger.warning('Could not fetch company names for ranking', exc_info=True)
    return out



def build_health_score_response(result: HealthScoreResult) -> dict[str, Any]:
    """Convert HealthScoreResult to the API response shape expected by frontend.

    This matches the HealthScoreData interface in HealthScoreCard.tsx.
    """
    current_pillars = {}
    previous_pillars = {}
    pillar_details = {}
    pillar_weights = {}

    for pillar in PILLAR_KEYS:
        pr = result.pillars.get(pillar)
        if not pr:
            current_pillars[pillar] = None
            previous_pillars[pillar] = None
            continue

        current_pillars[pillar] = pr.score
        previous_pillars[pillar] = pr.previous_score
        pillar_weights[pillar] = pr.weight

        metrics_payload = []
        for ms in pr.metrics:
            delta_value = None
            if ms.current_value is not None and ms.previous_value is not None:
                delta_value = round(ms.current_value - ms.previous_value, 6)
            delta_score = None
            if ms.score is not None and ms.previous_score is not None:
                delta_score = round(ms.score - ms.previous_score, 4)
            i18n = get_metric_i18n(ms.field_name)
            metrics_payload.append({
                'report_norm_id': ms.field_name,
                'metric_name': i18n.get('vi') or ms.metric_name,
                'metric_name_en': i18n.get('en') or ms.metric_name,
                'metric_name_cn': i18n.get('cn'),
                'metric_name_tw': i18n.get('tw'),
                'weight': ms.weight,
                'current_value': ms.current_value,
                'current_score': ms.score,
                'current_percentile_adj': ms.percentile,
                'previous_value': ms.previous_value,
                'previous_score': ms.previous_score,
                'previous_percentile_adj': None,
                'delta_value': delta_value,
                'delta_score': delta_score,
            })

        delta_vs_previous = None
        if pr.score is not None and pr.previous_score is not None:
            delta_vs_previous = round(pr.score - pr.previous_score, 4)

        pillar_details[pillar] = {
            'score': pr.score,
            'delta_vs_previous': delta_vs_previous,
            'metrics': metrics_payload,
        }

    # Build previous snapshot (using the actual previous period from the result)
    prev_score = result.previous_health_score
    prev_year = result.previous_year
    prev_period = result.previous_period

    previous_snapshot = None
    if any(v is not None for v in previous_pillars.values()):
        previous_snapshot = {
            'year': prev_year,
            'period': prev_period,
            'health_score': prev_score,
            'confidence_level': None,
            'pillar_count': None,
            'avg_metric_coverage': None,
            'pillars': previous_pillars,
        }

    delta_vs_previous = None
    if result.health_score is not None and prev_score is not None:
        delta_vs_previous = round(result.health_score - prev_score, 2)

    industry_rank = None
    if result.industry_rank is not None and result.industry_total is not None:
        industry_rank = {
            'rank': result.industry_rank,
            'total': result.industry_total,
        }

    return {
        'available': result.health_score is not None,
        'industry': {
            'id': result.icb_code,
            'name': result.industry_name,
            'name_en': result.industry_name_en or result.industry_name,
            'name_cn': result.industry_name_cn,
            'name_tw': result.industry_name_tw,
        },
        'current': {
            'year': result.year,
            'period': result.period,
            'health_score': result.health_score,
            'confidence_level': result.confidence_level,
            'pillar_count': result.pillar_count,
            'avg_metric_coverage': result.avg_metric_coverage,
            'pillars': current_pillars,
        },
        'previous': previous_snapshot,
        'delta_vs_previous': delta_vs_previous,
        'industry_rank': industry_rank,
        'pillar_details': pillar_details,
        'pillar_weights': pillar_weights,
    }
