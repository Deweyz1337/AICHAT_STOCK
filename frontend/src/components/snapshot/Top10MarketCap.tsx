import { RangeBar } from './atoms/RangeBar'
import { EmptySection } from './atoms/EmptySection'
import type { BigSnapshotTop10Row } from '../../lib/hooks/useBigSnapshot'
import type { Language } from '../../lib/store/languageStore'
import { t } from '../../lib/store/languageStore'
import { formatCompactVND } from '../../lib/utils'
import { SnapshotScrollTable, snapshotStickyCellClass, snapshotStickyHeaderClass } from './atoms/SnapshotScrollTable'

interface Props {
    data: BigSnapshotTop10Row[]
    lang: Language
}

function fmtPct(v: number | null): string {
    if (v == null) return '—'
    return `${(v * 100).toFixed(1)}%`
}

export function Top10MarketCap({ data, lang }: Props) {
    if (!data.length) {
        return <EmptySection title={`🏢 ${t('snap.top10MarketCap', lang)}`} message={t('snap.empty', lang)} />
    }

    return (
        <section className="bg-[#121414] border border-[#2a2a2a] rounded-lg overflow-hidden">
            <h2 className="text-sm font-semibold px-4 py-2.5 border-b border-[#2a2a2a] bg-gradient-to-r from-[#1a1c1c] to-[#121414]">
                <span className="text-[#ffdca1]">🏢 {t('snap.top10MarketCap', lang)}</span>
            </h2>
            <SnapshotScrollTable minWidth={900}>
                <table data-desktop-snapshot-table className="w-full text-xs">
                    <thead>
                        <tr className="text-[#888] border-b border-[#2a2a2a]">
                            <th data-snapshot-sticky-cell className={`text-left px-2 py-2 ${snapshotStickyHeaderClass}`}>{t('snap.col.symbol', lang)}</th>
                            <th className="text-right px-2 py-2">{t('snap.col.mcap', lang)}</th>
                            <th className="text-right px-2 py-2">{t('snap.col.weight', lang)}</th>
                            <th className="text-right px-2 py-2">{t('snap.col.price', lang)}</th>
                            <th className="text-center px-2 py-2 min-w-[100px]">{t('snap.col.range1y', lang)}</th>
                            <th className="text-center px-2 py-2 min-w-[90px]">{t('snap.col.pe5y', lang)}</th>
                            <th className="text-center px-2 py-2 min-w-[90px]">{t('snap.col.pb5y', lang)}</th>
                            <th className="text-right px-2 py-2">FR%</th>
                            <th className="text-right px-2 py-2">FF%</th>
                        </tr>
                    </thead>
                    <tbody>
                        {data.map((r, i) => (
                            <tr key={r.symbol} className={`border-b border-[#1a1c1c] hover:bg-[#1a1c1c]/60 transition-colors ${i % 2 === 0 ? '' : 'bg-[#0f1111]'}`}>
                                <td data-snapshot-sticky-cell className={`px-2 py-2 ${snapshotStickyCellClass}`}>
                                    <div className="flex items-center gap-1.5">
                                        <span className="w-5 text-[10px] text-[#888]">#{r.rank}</span>
                                        <span className="font-medium text-[#ffb800]">{r.symbol}</span>
                                    </div>
                                    <div className="text-[10px] text-[#888] truncate max-w-[100px]">{r.name}</div>
                                </td>
                                <td className="text-right px-2 py-2 tabular-nums text-[#e2e2e2]">{formatCompactVND(r.market_cap, lang)}</td>
                                <td className="text-right px-2 py-2 tabular-nums text-[#d5c4ab]">{fmtPct(r.sector_weight)}</td>
                                <td className="text-right px-2 py-2 tabular-nums text-[#e2e2e2]">
                                    {r.price != null ? r.price.toFixed(1) : '—'}
                                </td>
                                <td className="px-2 py-2">
                                    <RangeBar current={r.price} min={r.price_low_1y} max={r.price_high_1y} digits={1} />
                                </td>
                                <td className="px-2 py-2">
                                    <RangeBar current={r.pe} min={r.pe_range?.min ?? null} max={r.pe_range?.max ?? null} digits={1} />
                                </td>
                                <td className="px-2 py-2">
                                    <RangeBar current={r.pb} min={r.pb_range?.min ?? null} max={r.pb_range?.max ?? null} digits={1} />
                                </td>
                                <td className="text-right px-2 py-2 tabular-nums text-[#d5c4ab]">{fmtPct(r.foreign_room_pct)}</td>
                                <td className="text-right px-2 py-2 tabular-nums text-[#d5c4ab]">{fmtPct(r.free_float_pct)}</td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </SnapshotScrollTable>
        </section>
    )
}
