import { useState } from 'react'
import { ChevronDown, ChevronRight } from 'lucide-react'
import { RangeBar } from './atoms/RangeBar'
import { EmptySection } from './atoms/EmptySection'
import type { BigSnapshotSectorDetail } from '../../lib/hooks/useBigSnapshot'
import type { Language } from '../../lib/store/languageStore'
import { t } from '../../lib/store/languageStore'
import { formatCompactVND } from '../../lib/utils'
import { SnapshotScrollTable, snapshotStickyCellClass, snapshotStickyHeaderClass } from './atoms/SnapshotScrollTable'

interface Props {
    details: BigSnapshotSectorDetail[]
    lang: Language
}

function fmtMetric(v: number | null, kind: string): string {
    if (v == null) return '-'
    if (kind === 'pct') return `${(v * 100).toFixed(1)}%`
    return v.toFixed(2)
}

function fmtPct(v: number | null, digits = 1): string {
    if (v == null) return '-'
    return `${(v * 100).toFixed(digits)}%`
}

function getSectorTitle(d: BigSnapshotSectorDetail, lang: Language): string {
    switch (lang) {
        case 'en': return d.title_en || d.title
        case 'cn': return d.title_cn || d.title
        case 'tw': return d.title_tw || d.title
        default: return d.title
    }
}

function getMetricLabel(col: string, fallback: string, lang: Language): string {
    return t(`snap.metric.${col}`, lang) || fallback
}

function SectorBlock({ detail, lang }: { detail: BigSnapshotSectorDetail; lang: Language }) {
    const [open, setOpen] = useState(false)

    return (
        <div className="border border-[#2a2a2a] rounded-md overflow-hidden">
            <button
                className="w-full flex items-center gap-2 px-3 py-2.5 text-left hover:bg-[#1a1c1c]/50 transition-colors"
                onClick={() => setOpen(!open)}
            >
                {open ? (
                    <ChevronDown className="w-3.5 h-3.5 text-[#888] shrink-0" />
                ) : (
                    <ChevronRight className="w-3.5 h-3.5 text-[#888] shrink-0" />
                )}
                <span className="text-xs font-semibold text-[#ffdca1]">{getSectorTitle(detail, lang)}</span>
                <span className="text-[10px] text-[#666]">({detail.companies.length} {t('snap.unit.stocks', lang)})</span>
            </button>
            {open && (
                <SnapshotScrollTable minWidth={960}>
                    <table className="w-full text-xs">
                        <thead>
                            <tr className="text-[#888] border-b border-[#2a2a2a]">
                                <th data-snapshot-sticky-cell className={`text-left px-2 py-1.5 ${snapshotStickyHeaderClass}`}>{t('snap.col.symbol', lang)}</th>
                                <th className="text-right px-2 py-1.5">{t('snap.col.mcap', lang)}</th>
                                <th className="text-right px-2 py-1.5">{t('snap.col.wt', lang)}</th>
                                <th className="text-right px-2 py-1.5">{t('snap.col.price', lang)}</th>
                                <th className="text-center px-2 py-1.5 min-w-[96px]">{t('snap.col.range1y', lang)}</th>
                                <th className="text-center px-2 py-1.5 min-w-[80px]">{t('snap.col.pe5y', lang)}</th>
                                <th className="text-center px-2 py-1.5 min-w-[80px]">{t('snap.col.pb5y', lang)}</th>
                                <th className="text-right px-2 py-1.5">FR%</th>
                                <th className="text-right px-2 py-1.5">FF%</th>
                                {detail.metrics.map(m => (
                                    <th key={m.col} className="text-right px-2 py-1.5 whitespace-nowrap">{getMetricLabel(m.col, m.label, lang)}</th>
                                ))}
                            </tr>
                        </thead>
                        <tbody>
                            {detail.companies.map((c, i) => (
                                <tr key={c.symbol} className={`border-b border-[#1a1c1c] hover:bg-[#1a1c1c]/60 transition-colors ${i % 2 === 0 ? '' : 'bg-[#0f1111]'}`}>
                                    <td data-snapshot-sticky-cell className={`px-2 py-1.5 ${snapshotStickyCellClass}`}>
                                        <span className="font-medium text-[#ffb800]">{c.symbol}</span>
                                        <span className="text-[10px] text-[#666] ml-1 hidden sm:inline">{c.name}</span>
                                    </td>
                                    <td className="text-right px-2 py-1.5 tabular-nums text-[#d5c4ab]">{formatCompactVND(c.market_cap, lang)}</td>
                                    <td className="text-right px-2 py-1.5 tabular-nums text-[#888]">
                                        {fmtPct(c.sector_weight)}
                                    </td>
                                    <td className="text-right px-2 py-1.5 tabular-nums text-[#e2e2e2]">
                                        {c.price != null ? c.price.toFixed(1) : '-'}
                                    </td>
                                    <td className="px-2 py-1.5">
                                        <RangeBar current={c.price} min={c.price_low_1y} max={c.price_high_1y} digits={1} />
                                    </td>
                                    <td className="px-2 py-1.5">
                                        <RangeBar current={c.pe} min={c.pe_range?.min ?? null} max={c.pe_range?.max ?? null} digits={1} />
                                    </td>
                                    <td className="px-2 py-1.5">
                                        <RangeBar current={c.pb} min={c.pb_range?.min ?? null} max={c.pb_range?.max ?? null} digits={1} />
                                    </td>
                                    <td className="text-right px-2 py-1.5 tabular-nums text-[#d5c4ab]">
                                        {fmtPct(c.foreign_room_pct)}
                                    </td>
                                    <td className="text-right px-2 py-1.5 tabular-nums text-[#d5c4ab]">
                                        {fmtPct(c.free_float_pct)}
                                    </td>
                                    {detail.metrics.map(m => (
                                        <td key={m.col} className="text-right px-2 py-1.5 tabular-nums text-[#d5c4ab]">
                                            {fmtMetric(c.metrics?.[m.col], m.kind)}
                                        </td>
                                    ))}
                                </tr>
                            ))}
                            {detail.benchmark && (
                                <tr className="bg-[#1a1a0f] border-t border-[#3a3a2a]">
                                    <td data-snapshot-sticky-cell className={`px-2 py-1.5 ${snapshotStickyCellClass}`}>
                                        <span className="font-semibold text-[#ffdca1] text-[10px] uppercase tracking-wide">{t('snap.benchmark', lang)}</span>
                                    </td>
                                    <td className="text-right px-2 py-1.5 text-[#888]">-</td>
                                    <td className="text-right px-2 py-1.5 text-[#888]">-</td>
                                    <td className="text-right px-2 py-1.5 text-[#888]">-</td>
                                    <td className="text-right px-2 py-1.5 text-[#888]">-</td>
                                    <td className="text-right px-2 py-1.5 tabular-nums text-[#ffdca1] font-medium">
                                        {detail.benchmark.pe != null ? detail.benchmark.pe.toFixed(1) : '-'}
                                    </td>
                                    <td className="text-right px-2 py-1.5 tabular-nums text-[#ffdca1] font-medium">
                                        {detail.benchmark.pb != null ? detail.benchmark.pb.toFixed(1) : '-'}
                                    </td>
                                    <td className="text-right px-2 py-1.5 text-[#888]">-</td>
                                    <td className="text-right px-2 py-1.5 text-[#888]">-</td>
                                    {detail.metrics.map(m => (
                                        <td key={m.col} className="text-right px-2 py-1.5 tabular-nums text-[#ffdca1] font-medium">
                                            {fmtMetric(detail.benchmark!.metrics?.[m.col], m.kind)}
                                        </td>
                                    ))}
                                </tr>
                            )}
                        </tbody>
                    </table>
                </SnapshotScrollTable>
            )}
        </div>
    )
}

export function SectorDetailBlock({ details, lang }: Props) {
    if (!details.length) {
        return <EmptySection title={t('snap.sectorDetails', lang)} message={t('snap.empty', lang)} />
    }

    return (
        <section className="bg-[#121414] border border-[#2a2a2a] rounded-lg overflow-hidden">
            <h2 className="text-sm font-semibold px-4 py-2.5 border-b border-[#2a2a2a] bg-gradient-to-r from-[#1a1c1c] to-[#121414]">
                <span className="text-[#ffdca1]">{t('snap.sectorDetails', lang)}</span>
            </h2>
            <div className="p-2 space-y-1">
                {details.map(d => (
                    <SectorBlock key={d.icb_code} detail={d} lang={lang} />
                ))}
            </div>
        </section>
    )
}
