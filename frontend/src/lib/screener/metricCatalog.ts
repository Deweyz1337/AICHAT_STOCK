export type Pillar = 'market' | 'business' | 'operations';
export type ChartKind = 'bar' | 'line';
export type Unit = 'tyVND' | 'pct' | 'lan' | 'ngay' | 'VND_CP' | 'trieuCP';
export type SchemaScope = 'all' | 'corporate' | 'banking';

export interface ThresholdDef {
  good?: number;
  bad?: number;
  dir: 'high' | 'low'; // 'high' = higher is better, 'low' = lower is better
}

export interface MetricDef {
  key: string;
  pillar: Pillar;
  chart: ChartKind;
  unit: Unit;
  decimals: number;
  compareIndustry: boolean;
  schemaScope: SchemaScope;
  thresholds?: ThresholdDef;
  labelKey: string; // i18n key for panel title
  noteKey: string;  // i18n key for threshold explanation line
}

// Order = display order within each pillar.
export const METRIC_CATALOG: MetricDef[] = [
  // --- market ---
  { key: 'market_cap', pillar: 'market', chart: 'bar', unit: 'tyVND', decimals: 0, compareIndustry: false, schemaScope: 'all', labelKey: 'fund.market_cap', noteKey: 'fund.market_cap.note' },
  { key: 'pe', pillar: 'market', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: true, schemaScope: 'all', labelKey: 'fund.pe', noteKey: 'fund.pe.note' },
  { key: 'pb', pillar: 'market', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: true, schemaScope: 'all', labelKey: 'fund.pb', noteKey: 'fund.pb.note' },
  { key: 'ev_ebitda', pillar: 'market', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: true, schemaScope: 'corporate', labelKey: 'fund.ev_ebitda', noteKey: 'fund.ev_ebitda.note' },
  { key: 'peg', pillar: 'market', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: false, schemaScope: 'corporate', labelKey: 'fund.peg', noteKey: 'fund.peg.note' },
  { key: 'eps', pillar: 'market', chart: 'bar', unit: 'VND_CP', decimals: 0, compareIndustry: false, schemaScope: 'all', labelKey: 'fund.eps', noteKey: 'fund.eps.note' },
  { key: 'dividend_yield', pillar: 'market', chart: 'bar', unit: 'pct', decimals: 2, compareIndustry: false, schemaScope: 'all', thresholds: { good: 5, dir: 'high' }, labelKey: 'fund.dividend_yield', noteKey: 'fund.dividend_yield.note' },
  // --- business ---
  { key: 'revenue', pillar: 'business', chart: 'bar', unit: 'tyVND', decimals: 0, compareIndustry: false, schemaScope: 'all', labelKey: 'fund.revenue', noteKey: 'fund.revenue.note' },
  { key: 'net_income', pillar: 'business', chart: 'bar', unit: 'tyVND', decimals: 0, compareIndustry: false, schemaScope: 'all', labelKey: 'fund.net_income', noteKey: 'fund.net_income.note' },
  { key: 'fcf', pillar: 'business', chart: 'bar', unit: 'tyVND', decimals: 0, compareIndustry: false, schemaScope: 'corporate', labelKey: 'fund.fcf', noteKey: 'fund.fcf.note' },
  { key: 'revenue_growth', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'corporate', labelKey: 'fund.revenue_growth', noteKey: 'fund.revenue_growth.note' },
  { key: 'gross_margin', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'corporate', thresholds: { good: 30, dir: 'high' }, labelKey: 'fund.gross_margin', noteKey: 'fund.gross_margin.note' },
  { key: 'ebit_margin', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'corporate', labelKey: 'fund.ebit_margin', noteKey: 'fund.ebit_margin.note' },
  { key: 'net_margin', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'corporate', labelKey: 'fund.net_margin', noteKey: 'fund.net_margin.note' },
  { key: 'roe', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'all', thresholds: { good: 20, bad: 10, dir: 'high' }, labelKey: 'fund.roe', noteKey: 'fund.roe.note' },
  { key: 'roa', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'all', labelKey: 'fund.roa', noteKey: 'fund.roa.note' },
  { key: 'roic', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'corporate', labelKey: 'fund.roic', noteKey: 'fund.roic.note' },
  { key: 'interest_coverage', pillar: 'business', chart: 'line', unit: 'lan', decimals: 1, compareIndustry: false, schemaScope: 'corporate', thresholds: { good: 5, bad: 2, dir: 'high' }, labelKey: 'fund.interest_coverage', noteKey: 'fund.interest_coverage.note' },
  { key: 'debt_equity', pillar: 'business', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: true, schemaScope: 'corporate', thresholds: { good: 0.5, bad: 2, dir: 'low' }, labelKey: 'fund.debt_equity', noteKey: 'fund.debt_equity.note' },
  { key: 'financial_leverage', pillar: 'business', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: false, schemaScope: 'corporate', labelKey: 'fund.financial_leverage', noteKey: 'fund.financial_leverage.note' },
  { key: 'current_ratio', pillar: 'business', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: true, schemaScope: 'corporate', thresholds: { good: 1.5, bad: 1, dir: 'high' }, labelKey: 'fund.current_ratio', noteKey: 'fund.current_ratio.note' },
  { key: 'quick_ratio', pillar: 'business', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: false, schemaScope: 'corporate', labelKey: 'fund.quick_ratio', noteKey: 'fund.quick_ratio.note' },
  { key: 'equity', pillar: 'business', chart: 'bar', unit: 'tyVND', decimals: 0, compareIndustry: false, schemaScope: 'all', labelKey: 'fund.equity', noteKey: 'fund.equity.note' },
  { key: 'shares_out', pillar: 'business', chart: 'bar', unit: 'trieuCP', decimals: 0, compareIndustry: false, schemaScope: 'all', labelKey: 'fund.shares_out', noteKey: 'fund.shares_out.note' },
  { key: 'dividend_per_share', pillar: 'business', chart: 'bar', unit: 'VND_CP', decimals: 0, compareIndustry: false, schemaScope: 'all', labelKey: 'fund.dividend_per_share', noteKey: 'fund.dividend_per_share.note' },
  { key: 'payout_ratio', pillar: 'business', chart: 'bar', unit: 'pct', decimals: 1, compareIndustry: false, schemaScope: 'all', thresholds: { bad: 100, dir: 'low' }, labelKey: 'fund.payout_ratio', noteKey: 'fund.payout_ratio.note' },
  // --- operations ---
  { key: 'receivables_days', pillar: 'operations', chart: 'line', unit: 'ngay', decimals: 0, compareIndustry: true, schemaScope: 'corporate', thresholds: { good: 60, bad: 120, dir: 'low' }, labelKey: 'fund.receivables_days', noteKey: 'fund.receivables_days.note' },
  { key: 'inventory_days', pillar: 'operations', chart: 'line', unit: 'ngay', decimals: 0, compareIndustry: true, schemaScope: 'corporate', thresholds: { good: 60, bad: 180, dir: 'low' }, labelKey: 'fund.inventory_days', noteKey: 'fund.inventory_days.note' },
  { key: 'payables_days', pillar: 'operations', chart: 'line', unit: 'ngay', decimals: 0, compareIndustry: false, schemaScope: 'corporate', labelKey: 'fund.payables_days', noteKey: 'fund.payables_days.note' },
  { key: 'cash_cycle', pillar: 'operations', chart: 'line', unit: 'ngay', decimals: 0, compareIndustry: false, schemaScope: 'corporate', labelKey: 'fund.cash_cycle', noteKey: 'fund.cash_cycle.note' },
  { key: 'asset_turnover', pillar: 'operations', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: true, schemaScope: 'corporate', thresholds: { good: 1, bad: 0.3, dir: 'high' }, labelKey: 'fund.asset_turnover', noteKey: 'fund.asset_turnover.note' },
  { key: 'fa_turnover', pillar: 'operations', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: false, schemaScope: 'corporate', labelKey: 'fund.fa_turnover', noteKey: 'fund.fa_turnover.note' },
  // --- banking (replaces margin/ops bucket for L3=8350) ---
  { key: 'nim', pillar: 'business', chart: 'line', unit: 'pct', decimals: 2, compareIndustry: true, schemaScope: 'banking', labelKey: 'fund.nim', noteKey: 'fund.nim.note' },
  { key: 'npl_ratio', pillar: 'business', chart: 'line', unit: 'pct', decimals: 2, compareIndustry: true, schemaScope: 'banking', thresholds: { bad: 3, dir: 'low' }, labelKey: 'fund.npl_ratio', noteKey: 'fund.npl_ratio.note' },
  { key: 'casa', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'banking', labelKey: 'fund.casa', noteKey: 'fund.casa.note' },
  { key: 'cost_to_income', pillar: 'business', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'banking', thresholds: { good: 40, bad: 60, dir: 'low' }, labelKey: 'fund.cost_to_income', noteKey: 'fund.cost_to_income.note' },
  { key: 'loan_deposit', pillar: 'business', chart: 'line', unit: 'lan', decimals: 2, compareIndustry: true, schemaScope: 'banking', labelKey: 'fund.loan_deposit', noteKey: 'fund.loan_deposit.note' },
  { key: 'credit_growth', pillar: 'operations', chart: 'line', unit: 'pct', decimals: 1, compareIndustry: true, schemaScope: 'banking', labelKey: 'fund.credit_growth', noteKey: 'fund.credit_growth.note' },
  { key: 'car', pillar: 'business', chart: 'line', unit: 'pct', decimals: 2, compareIndustry: false, schemaScope: 'banking', labelKey: 'fund.car', noteKey: 'fund.car.note' },
];

export const METRIC_BY_KEY: Record<string, MetricDef> = Object.fromEntries(
  METRIC_CATALOG.map((m) => [m.key, m]),
);

export const PILLAR_ORDER: Pillar[] = ['market', 'business', 'operations'];

// Suffix appended to a formatted value, per unit (Vietnamese fallback).
export const UNIT_SUFFIX: Record<Unit, string> = {
  tyVND: ' tỷ', pct: '%', lan: 'x', ngay: ' ngày', VND_CP: ' đ/cp', trieuCP: ' tr CP',
};

// Resolve the localized unit suffix for a metric. Returns the Vietnamese
// fallback when no translator is provided (keeps non-UI callers working).
export function unitSuffix(
  unit: Unit,
  translate?: (key: string) => string,
): string {
  if (!translate) return UNIT_SUFFIX[unit];
  return translate(`fund.unit.${unit}`) || UNIT_SUFFIX[unit];
}

// Locale-dependent display rescale. The backend emits `tyVND` values already
// expressed in tỷ (10^9). Chinese reads large amounts in 亿 (10^8), so for
// zh-* we multiply by 10 and relabel to 亿/億 — mirroring the unit handling in
// CompanyDetail. Returns the factor to multiply the raw value by before
// formatting. All other units/locales are unscaled (factor 1).
export function unitDisplayScale(unit: Unit, locale: string): number {
  if (unit === 'tyVND' && locale.startsWith('zh')) return 10;
  return 1;
}

// Format a metric value with its unit and decimals. Returns '—' for null.
// Pass `translate` (e.g. (k) => t(k, language)) to localize the unit suffix.
export function formatMetricValue(
  value: number | null,
  def: MetricDef,
  locale = 'vi-VN',
  translate?: (key: string) => string,
): string {
  if (value == null || Number.isNaN(value)) return '—';
  const scaled = value * unitDisplayScale(def.unit, locale);
  const num = scaled.toLocaleString(locale, { maximumFractionDigits: def.decimals });
  return `${num}${unitSuffix(def.unit, translate)}`;
}
