import { useState } from 'react'
import { RangeBar } from './atoms/RangeBar'
import { MiniSparkline } from './atoms/MiniSparkline'
import { EmptySection } from './atoms/EmptySection'
import type { BigSnapshotSectorRow } from '../../lib/hooks/useBigSnapshot'
import type { Language } from '../../lib/store/languageStore'
import { t } from '../../lib/store/languageStore'
import { formatCompactVND } from '../../lib/utils'
import { SnapshotScrollTable, snapshotStickyCellClass, snapshotStickyHeaderClass } from './atoms/SnapshotScrollTable'

interface Props {
    sectors: BigSnapshotSectorRow[]
    lang: Language
}

function fmtPct(v: number | null, digits = 2): string {
    if (v == null) return '-'
    return `${(v * 100).toFixed(digits)}%`
}

function chgColor(v: number | null): string {
    if (v == null) return 'text-[#888]'
    return v > 0 ? 'text-[#4ade80]' : v < 0 ? 'text-[#f87171]' : 'text-[#888]'
}

function getSectorName(s: BigSnapshotSectorRow, lang: Language): string {
    switch (lang) {
        case 'en': return s.icb_name_en || s.icb_name
        case 'cn': return s.icb_name_cn || s.icb_name
        case 'tw': return s.icb_name_tw || s.icb_name
        default: return s.icb_name
    }
}

function SparkCell({ points }: { points: number[] }) {
    if (!points || points.length < 2) return <span className="text-[#666]">-</span>
    return (
        <MiniSparkline
            points={points}
            width={56}
            height={18}
            tone={points[points.length - 1] >= points[0] ? 'green' : 'red'}
        />
    )
}

type SortKey =
    | 'icb_name' | 'market_cap' | 'weight'
    | 'change_1d' | 'change_1w' | 'change_1m' | 'change_6m'
    | 'change_ytd' | 'change_1y' | 'change_2y' | 'change_5y'
    | 'stock_count'

export function ICBL3SectorTable({ sectors, lang }: Props) {
    const [sortKey, setSortKey] = useState<SortKey>('market_cap')
    const [sortAsc, setSortAsc] = useState(false)

    if (!sectors.length) {
        return <EmptySection title={`🏭 ${t('snap.icbSectors', lang)}`} message={t('snap.empty', lang)} />
    }

    const sorted = [...sectors].sort((a, b) => {
        const av = a[sortKey] ?? -Infinity
        const bv = b[sortKey] ?? -Infinity
        return sortAsc ? (av > bv ? 1 : -1) : (av < bv ? 1 : -1)
    })

    const toggleSort = (key: SortKey) => {
        if (sortKey === key) setSortAsc(!sortAsc)
        else { setSortKey(key); setSortAsc(false) }
    }

    const sortIcon = (key: SortKey) =>
        sortKey === key ? (sortAsc ? ' ↑' : ' ↓') : ''

    return (
        <section className="bg-[#121414] border border-[#2a2a2a] rounded-lg overflow-hidden">
            <h2 className="text-sm font-semibold px-4 py-2.5 border-b border-[#2a2a2a] bg-gradient-to-r from-[#1a1c1c] to-[#121414]">
                <span className="text-[#ffdca1]">🏭 {t('snap.icbSectors', lang)}</span>
            </h2>
            <SnapshotScrollTable minWidth={1280}>
                <table className="w-full text-xs">
                    <thead>
                        <tr className="text-[#888] border-b border-[#2a2a2a]">
                            <th data-snapshot-sticky-cell className={`text-left px-3 py-2 cursor-pointer min-w-[140px] ${snapshotStickyHeaderClass}`} onClick={() => toggleSort('icb_name')}>
                                {t('snap.col.sector', lang)}{sortIcon('icb_name')}
                            </th>
                            <th className="text-center px-1 py-2">{t('snap.col.trend', lang)}</th>
                            <th className="text-right px-2 py-2 cursor-pointer" onClick={() => toggleSort('market_cap')}>
                                {t('snap.col.mcap', lang)}{sortIcon('market_cap')}
                            </th>
                            <th className="text-right px-2 py-2 cursor-pointer" onClick={() => toggleSort('weight')}>
                                {t('snap.col.weight', lang)}{sortIcon('weight')}
                            </th>
                            <th className="text-right px-2 py-2 cursor-pointer" onClick={() => toggleSort('change_1d')}>
                                {t('snap.col.1d', lang)}{sortIcon('change_1d')}
                            </th>
                            <th className="text-right px-2 py-2 cursor-pointer" onClick={() => toggleSort('change_1w')}>
                                {t('snap.col.1w', lang)}{sortIcon('change_1w')}
                            </th>
                            <th className="text-right px-2 py-2 cursor-pointer" onClick={() => toggleSort('change_1m')}>
                                {t('snap.col.1m', lang)}{sortIcon('change_1m')}
                            </th>
                            <th className="text-right px-2 py-2 cursor-pointer" onClick={() => toggleSort('change_6m')}>
                                {t('snap.col.6m', lang)}{sortIcon('change_6m')}
                            </th>
                            <th className="text-right px-2 py-2 cursor-pointer" onClick={() => toggleSort('change_ytd')}>
                                {t('snap.col.ytd', lang)}{sortIcon('change_ytd')}
                            </th>
                            <th className="text-right px-2 py-2 cursor-pointer" onClick={() => toggleSort('change_1y')}>
                                {t('snap.col.1y', lang)}{sortIcon('change_1y')}
                            </th>
                            <th className="text-right px-2 py-2 cursor-pointer" onClick={() => toggleSort('change_2y')}>
                                {t('snap.col.2y', lang)}{sortIcon('change_2y')}
                            </th>
                            <th className="text-right px-2 py-2 cursor-pointer" onClick={() => toggleSort('change_5y')}>
                                {t('snap.col.5y', lang)}{sortIcon('change_5y')}
                            </th>
                            <th className="text-right px-2 py-2 cursor-pointer" onClick={() => toggleSort('stock_count')}>
                                {t('snap.col.stocks', lang)}{sortIcon('stock_count')}
                            </th>
                            <th className="text-right px-2 py-2 whitespace-nowrap">{t('snap.col.foreignNet', lang)}</th>
                            <th className="text-center px-2 py-2 min-w-[90px]">{t('snap.col.pe5y', lang)}</th>
                            <th className="text-center px-2 py-2 min-w-[90px]">{t('snap.col.pb5y', lang)}</th>
                            <th className="text-center px-2 py-2 min-w-[90px]">{t('snap.col.roe5y', lang)}</th>
                        </tr>
                    </thead>
                    <tbody>
                        {sorted.map((s, i) => (
                            <tr key={s.icb_code} className={`border-b border-[#1a1c1c] hover:bg-[#1a1c1c]/60 transition-colors ${i % 2 === 0 ? '' : 'bg-[#0f1111]'}`}>
                                <td data-snapshot-sticky-cell className={`px-3 py-2 text-[#e2e2e2] font-medium whitespace-nowrap ${snapshotStickyCellClass}`}>
                                    {getSectorName(s, lang)}
                                    <span className="text-[10px] text-[#555] ml-1">({s.icb_code})</span>
                                </td>
                                <td className="px-1 py-2 text-center">
                                    <SparkCell points={s.sparkline} />
                                </td>
                                <td className="text-right px-2 py-2 tabular-nums text-[#d5c4ab]">{formatCompactVND(s.market_cap, lang)}</td>
                                <td className="text-right px-2 py-2 tabular-nums text-[#d5c4ab]">{fmtPct(s.weight, 1)}</td>
                                <td className={`text-right px-2 py-2 tabular-nums ${chgColor(s.change_1d)}`}>{fmtPct(s.change_1d)}</td>
                                <td className={`text-right px-2 py-2 tabular-nums ${chgColor(s.change_1w)}`}>{fmtPct(s.change_1w)}</td>
                                <td className={`text-right px-2 py-2 tabular-nums ${chgColor(s.change_1m)}`}>{fmtPct(s.change_1m)}</td>
                                <td className={`text-right px-2 py-2 tabular-nums ${chgColor(s.change_6m)}`}>{fmtPct(s.change_6m)}</td>
                                <td className={`text-right px-2 py-2 tabular-nums ${chgColor(s.change_ytd)}`}>{fmtPct(s.change_ytd)}</td>
                                <td className={`text-right px-2 py-2 tabular-nums ${chgColor(s.change_1y)}`}>{fmtPct(s.change_1y)}</td>
                                <td className={`text-right px-2 py-2 tabular-nums ${chgColor(s.change_2y)}`}>{fmtPct(s.change_2y)}</td>
                                <td className={`text-right px-2 py-2 tabular-nums ${chgColor(s.change_5y)}`}>{fmtPct(s.change_5y)}</td>
                                <td className="text-right px-2 py-2 tabular-nums text-[#888]">{s.stock_count ?? '-'}</td>
                                <td className={`text-right px-2 py-2 tabular-nums ${chgColor(s.foreign_net)}`}>
                                    {formatCompactVND(s.foreign_net, lang)}
                                </td>
                                <td className="px-2 py-2">
                                    <RangeBar current={s.pe.current} min={s.pe.min} max={s.pe.max} digits={1} />
                                </td>
                                <td className="px-2 py-2">
                                    <RangeBar current={s.pb.current} min={s.pb.min} max={s.pb.max} digits={1} />
                                </td>
                                <td className="px-2 py-2">
                                    <RangeBar current={s.roe.current} min={s.roe.min} max={s.roe.max} digits={2} tone="green" />
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </SnapshotScrollTable>
        </section>
    )
}
