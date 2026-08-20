import { useMemo, useState } from 'react';
import { useFundamentalAnalysis } from '../../lib/hooks/useFundamentalAnalysis';
import { METRIC_CATALOG, PILLAR_ORDER, type Pillar, type MetricDef } from '../../lib/screener/metricCatalog';
import { FundamentalChartCard } from './FundamentalChartCard';
import { t, useLanguageStore, getLocalizedName } from '../../lib/store/languageStore';

interface Props {
  ticker: string;
}

export function FundamentalTab({ ticker }: Props) {
  const language = useLanguageStore((state) => state.language);
  const [showIndustry, setShowIndustry] = useState(true);
  const { data, isLoading, error } = useFundamentalAnalysis({ ticker });

  // metrics actually present in payload, in catalog order, grouped by pillar.
  // Also enforce schemaScope: a metric only renders if its scope is 'all' or
  // matches the payload schema ('corporate' | 'banking').
  const byPillar = useMemo(() => {
    const groups: Record<Pillar, MetricDef[]> = { market: [], business: [], operations: [] };
    if (!data) return groups;
    for (const def of METRIC_CATALOG) {
      if (def.schemaScope !== 'all' && def.schemaScope !== data.schema) continue;
      if (data.metrics[def.key]) groups[def.pillar].push(def);
    }
    return groups;
  }, [data]);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-16">
        <div className="h-5 w-5 animate-spin rounded-full border-2 border-primary border-t-transparent" />
      </div>
    );
  }
  if (error || !data || data.years.length === 0) {
    return <div className="py-16 text-center text-sm text-on-surface-variant">{t('fund.empty', language)}</div>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-bold text-on-surface">
          {t('fund.title', language)}
          {data.industry?.l3_name && (
            <span className="ml-2 text-xs font-normal text-on-surface-variant">· {getLocalizedName({
              name: data.industry.l3_name,
              name_en: data.industry.l3_name_en,
              name_cn: data.industry.l3_name_cn,
              name_tw: data.industry.l3_name_tw,
            }, language)}</span>
          )}
        </h2>
        <label className="flex items-center gap-2 text-xs text-on-surface-variant">
          <input type="checkbox" checked={showIndustry} onChange={(e) => setShowIndustry(e.target.checked)} className="h-4 w-4 accent-[#ffb800]" />
          {t('fund.showIndustry', language)}
        </label>
      </div>

      {PILLAR_ORDER.map((pillar) => {
        const defs = byPillar[pillar];
        if (defs.length === 0) return null;
        return (
          <section key={pillar}>
            <h3 className="mb-2 border-l-2 border-[#ffb800] pl-2 text-sm font-semibold text-on-surface">
              {t(`fund.pillar.${pillar}`, language)}
            </h3>
            <div className="grid grid-cols-2 gap-3 max-lg:grid-cols-1">
              {defs.map((def, i) => (
                <FundamentalChartCard
                  key={def.key}
                  index={i + 1}
                  def={def}
                  series={data.metrics[def.key]}
                  years={data.years}
                  showIndustry={showIndustry}
                  language={language}
                  ticker={ticker}
                />
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}
