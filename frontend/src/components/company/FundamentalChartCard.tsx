import { MetricChart } from './MetricChart';
import type { MetricDef } from '../../lib/screener/metricCatalog';
import { formatMetricValue } from '../../lib/screener/metricCatalog';
import type { MetricSeries } from '../../lib/hooks/useFundamentalAnalysis';
import { t, type Language } from '../../lib/store/languageStore';

const LOCALE_BY_LANG: Record<Language, string> = {
  vi: 'vi-VN', en: 'en-US', cn: 'zh-CN', tw: 'zh-TW',
};

interface Props {
  index: number;
  def: MetricDef;
  series: MetricSeries;
  years: number[];
  showIndustry: boolean;
  language: Language;
  ticker: string;
}

export function FundamentalChartCard({ index, def, series, years, showIndustry, language, ticker }: Props) {
  const title = t(def.labelKey, language) || def.key;
  const note = t(def.noteKey, language) || '';
  const locale = LOCALE_BY_LANG[language] ?? 'vi-VN';
  const translate = (key: string) => t(key, language);

  return (
    <div className="rounded-lg border border-grid-line bg-surface-dim p-3">
      <div className="mb-2 text-sm font-semibold text-on-surface">
        {index}. {title}
      </div>
      <MetricChart
        def={def}
        years={years}
        company={series.company}
        industry={series.industry}
        showIndustry={showIndustry}
        ticker={ticker}
        industryLabel={t('fund.industryLabel', language) || 'Ngành'}
        locale={locale}
        translate={translate}
      />
      <div className="mt-2 text-xs text-on-surface">
        {t('fund.latest', language) || 'Mới nhất'}: <span className="font-semibold text-[#ffb800]">{formatMetricValue(series.latest, def, locale, translate)}</span>
        {series.cagr != null && (
          <span className="text-on-surface-variant">
            {' · '}{t('fund.cagr', language) || 'CAGR'}: {series.cagr.toFixed(1)}%
          </span>
        )}
      </div>
      {note && <div className="mt-1 text-[11px] leading-snug text-on-surface-variant">{note}</div>}
    </div>
  );
}
