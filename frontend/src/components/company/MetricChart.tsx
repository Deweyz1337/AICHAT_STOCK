import {
  Bar, BarChart, Cell, CartesianGrid, Legend, Line, LineChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';
import type { MetricDef } from '../../lib/screener/metricCatalog';
import { formatMetricValue, unitDisplayScale } from '../../lib/screener/metricCatalog';

const UP = '#22c55e';      // good / positive
const DOWN = '#ef4444';    // bad / negative
const NEUTRAL = '#3b82f6'; // default company color
const INDUSTRY = '#9ca3af'; // dashed industry overlay

function statusColor(value: number | null, def: MetricDef): string {
  const th = def.thresholds;
  if (value == null || !th) return NEUTRAL;
  if (th.dir === 'high') {
    if (th.bad != null && value < th.bad) return DOWN;
    if (th.good != null && value >= th.good) return UP;
  } else {
    if (th.bad != null && value > th.bad) return DOWN;
    if (th.good != null && value <= th.good) return UP;
  }
  return NEUTRAL;
}

// Axis ticks must use the same locale rescale as the tooltip (e.g. zh-* shows
// tyVND in 亿 = value×10) so the axis and tooltip never disagree.
function fmtAxis(unit: MetricDef['unit'], v: number, locale: string): string {
  const val = v * unitDisplayScale(unit, locale);
  if (unit === 'tyVND' || unit === 'trieuCP') {
    if (Math.abs(val) >= 1000) return `${(val / 1000).toFixed(0)}k`;
    return `${val}`;
  }
  if (unit === 'pct') return `${val}%`;
  if (unit === 'lan') return `${val}x`;
  return `${val}`;
}

interface TooltipRow {
  name?: string;
  value?: number | null;
  color?: string;
  dataKey?: string | number;
}

interface Props {
  def: MetricDef;
  years: number[];
  company: (number | null)[];
  industry: (number | null)[] | null;
  showIndustry: boolean;
  ticker: string;
  industryLabel: string;
  locale: string;
  translate?: (key: string) => string;
}

export function MetricChart({ def, years, company, industry, showIndustry, ticker, industryLabel, locale, translate }: Props) {
  const data = years.map((year, i) => ({
    year,
    company: company[i],
    industry: industry ? industry[i] : null,
  }));
  const includeIndustry = def.compareIndustry && showIndustry && !!industry;
  // Always show the full year (e.g. 2020), never a 2-digit abbreviation.
  const tickFmt = (y: number) => String(y);
  // Color the company series by its latest value's threshold status (lines + dots).
  const latest = [...company].reverse().find((v) => v != null) ?? null;
  const companyColor = statusColor(latest, def);

  const renderTooltip = ({ active, payload, label }: {
    active?: boolean;
    payload?: readonly TooltipRow[];
    label?: number | string;
  }) => {
    if (!active || !payload || payload.length === 0) return null;
    return (
      <div style={{ background: '#141414', border: '1px solid #2a2a2a', fontSize: 12, padding: '6px 8px', borderRadius: 4 }}>
        <div style={{ color: '#9ca3af', marginBottom: 2 }}>{label}</div>
        {payload.map((row) => {
          const name = row.dataKey === 'industry' ? industryLabel : ticker;
          return (
            <div key={row.dataKey} style={{ color: row.color }}>
              {name}: {formatMetricValue(row.value ?? null, def, locale, translate)}
            </div>
          );
        })}
      </div>
    );
  };

  return (
    <ResponsiveContainer width="100%" height={220}>
      {def.chart === 'bar' ? (
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 4, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#2a2a2a" vertical={false} />
          <XAxis dataKey="year" tickFormatter={tickFmt} tick={{ fontSize: 10, fill: '#9ca3af' }} angle={-45} textAnchor="end" height={42} />
          <YAxis tickFormatter={(v) => fmtAxis(def.unit, v, locale)} tick={{ fontSize: 10, fill: '#9ca3af' }} width={48} />
          <Tooltip content={renderTooltip} cursor={{ fill: 'rgba(255,255,255,0.04)' }} />
          <Bar dataKey="company" name={ticker} isAnimationActive={false}>
            {data.map((d, i) => (
              <Cell key={i} fill={statusColor(d.company ?? null, def)} />
            ))}
          </Bar>
        </BarChart>
      ) : (
        <LineChart data={data} margin={{ top: 8, right: 8, bottom: 4, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#2a2a2a" vertical={false} />
          <XAxis dataKey="year" tickFormatter={tickFmt} tick={{ fontSize: 10, fill: '#9ca3af' }} angle={-45} textAnchor="end" height={42} />
          <YAxis tickFormatter={(v) => fmtAxis(def.unit, v, locale)} tick={{ fontSize: 10, fill: '#9ca3af' }} width={48} />
          <Tooltip content={renderTooltip} />
          {includeIndustry && (
            <Legend wrapperStyle={{ fontSize: 11 }} iconSize={10} />
          )}
          <Line type="monotone" dataKey="company" name={ticker} stroke={companyColor} strokeWidth={2} dot={{ r: 2, fill: companyColor }} isAnimationActive={false} connectNulls />
          {includeIndustry && (
            <Line type="monotone" dataKey="industry" name={industryLabel} stroke={INDUSTRY} strokeWidth={1.5} strokeDasharray="4 3" dot={false} isAnimationActive={false} connectNulls />
          )}
        </LineChart>
      )}
    </ResponsiveContainer>
  );
}
