import type { BigSnapshotIndex } from '../../lib/hooks/useBigSnapshot'
import type { Language } from '../../lib/store/languageStore'
import { t } from '../../lib/store/languageStore'
import { EmptySection } from './atoms/EmptySection'
import { SnapshotScrollTable, snapshotStickyCellClass, snapshotStickyHeaderClass } from './atoms/SnapshotScrollTable'

interface Props {
    indexes: BigSnapshotIndex[]
    lang: Language
}

function pct(v: number | null): string {
    if (v == null) return '—'
    return `${(v * 100).toFixed(2)}%`
}

function cellColor(v: number | null): string {
    if (v == null) return 'text-[#888]'
    return v > 0 ? 'text-[#4ade80]' : v < 0 ? 'text-[#f87171]' : 'text-[#888]'
}

export function MarketIndexReturns({ indexes, lang }: Props) {
    if (!indexes.length) {
        return <EmptySection title={`📊 ${t('snap.indexReturns', lang)}`} message={t('snap.empty', lang)} />
    }

    const monthKeys = indexes
        .flatMap(idx => Object.keys(idx.monthly || {}))
        .filter((v, i, arr) => arr.indexOf(v) === i)
        .sort()

    return (
        <section className="bg-[#121414] border border-[#2a2a2a] rounded-lg overflow-hidden">
            <h2 className="text-sm font-semibold px-4 py-2.5 border-b border-[#2a2a2a] bg-gradient-to-r from-[#1a1c1c] to-[#121414]">
                <span className="text-[#ffdca1]">📊 {t('snap.indexReturns', lang)}</span>
            </h2>
            <SnapshotScrollTable minWidth={620}>
                <table className="w-full text-xs">
                    <thead>
                        <tr className="text-[#888] border-b border-[#2a2a2a]">
                            <th data-snapshot-sticky-cell className={`text-left px-3 py-2 ${snapshotStickyHeaderClass}`}>{t('snap.col.index', lang)}</th>
                            <th className="text-right px-2 py-2">{t('snap.col.level', lang)}</th>
                            <th className="text-right px-2 py-2">{t('snap.col.1d', lang)}</th>
                            {monthKeys.map(k => (
                                <th key={k} className="text-right px-2 py-2 whitespace-nowrap">{k}</th>
                            ))}
                            <th className="text-right px-2 py-2">{t('snap.col.ytd', lang)}</th>
                            <th className="text-right px-3 py-2">2025</th>
                        </tr>
                    </thead>
                    <tbody>
                        {indexes.map((idx, i) => (
                            <tr key={idx.code} className={`border-b border-[#1a1c1c] hover:bg-[#1a1c1c]/60 transition-colors ${i % 2 === 0 ? '' : 'bg-[#0f1111]'}`}>
                                <td data-snapshot-sticky-cell className={`px-3 py-2 font-medium text-[#e2e2e2] whitespace-nowrap ${snapshotStickyCellClass}`}>
                                    {idx.label}
                                </td>
                                <td className="text-right px-2 py-2 tabular-nums text-[#e2e2e2] font-medium">
                                    {idx.latest_value != null ? idx.latest_value.toLocaleString('en', { maximumFractionDigits: 1 }) : '—'}
                                </td>
                                <td className={`text-right px-2 py-2 tabular-nums font-medium ${cellColor(idx.change_1d)}`}>
                                    {pct(idx.change_1d)}
                                </td>
                                {monthKeys.map(k => {
                                    const val = idx.monthly?.[k] ?? null
                                    return (
                                        <td key={k} className={`text-right px-2 py-2 tabular-nums ${cellColor(val)}`}>
                                            {pct(val)}
                                        </td>
                                    )
                                })}
                                <td className={`text-right px-2 py-2 tabular-nums font-medium ${cellColor(idx.ytd)}`}>
                                    {pct(idx.ytd)}
                                </td>
                                <td className={`text-right px-3 py-2 tabular-nums ${cellColor(idx.year_2025)}`}>
                                    {pct(idx.year_2025)}
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </SnapshotScrollTable>
        </section>
    )
}
