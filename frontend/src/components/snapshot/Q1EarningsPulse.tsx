import type { Language } from '../../lib/store/languageStore'
import { t } from '../../lib/store/languageStore'
import { formatCompactVND } from '../../lib/utils'
import { SnapshotScrollTable, snapshotStickyCellClass, snapshotStickyHeaderClass } from './atoms/SnapshotScrollTable'

interface EarningsData {
    reported_count: number
    total_revenue: number
    total_net_income: number
    revenue_yoy: number | null
    profit_yoy: number | null
    positive_count: number
    negative_count: number
    loss_count: number
    turnaround_count: number
    profit_to_loss_count: number
    sectors: {
        sector: string; sector_en?: string; sector_cn?: string; sector_tw?: string
        count: number; net_income: number
        profit_yoy: number | null; positive_ratio: number | null
    }[]
    top_pos: { symbol: string; name: string; profit_yoy: number | null; net_income: number | null }[]
    top_neg: { symbol: string; name: string; profit_yoy: number | null; net_income: number | null }[]
}

interface VN30Row {
    symbol: string; name: string
    revenue: number | null; net_income: number | null
    profit_yoy: number | null; revenue_yoy: number | null
    market_cap: number | null
}

interface Props {
    earnings: EarningsData
    vn30: VN30Row[]
    quarter: { year: number; period: number } | null
    lang: Language
}


function fmtPct(v: number | null): string {
    if (v == null) return '—'
    return `${(v * 100).toFixed(1)}%`
}

function yoyColor(v: number | null): string {
    if (v == null) return 'text-[#888]'
    return v > 0 ? 'text-[#4ade80]' : v < 0 ? 'text-[#f87171]' : 'text-[#888]'
}

function getSectorName(s: { sector: string; sector_en?: string; sector_cn?: string; sector_tw?: string }, lang: Language): string {
    switch (lang) {
        case 'en': return s.sector_en || s.sector
        case 'cn': return s.sector_cn || s.sector
        case 'tw': return s.sector_tw || s.sector
        default:   return s.sector
    }
}

export function Q1EarningsPulse({ earnings, vn30, quarter, lang }: Props) {
    const e = earnings
    const qLabel = quarter ? `Q${quarter.period}/${quarter.year}` : 'Q1'

    return (
        <section className="bg-[#121414] border border-[#2a2a2a] rounded-lg overflow-hidden">
            <h2 className="text-sm font-semibold px-4 py-2.5 border-b border-[#2a2a2a] bg-gradient-to-r from-[#1a1c1c] to-[#121414]">
                <span className="text-[#ffdca1]">📈 {qLabel} {t('snap.earningsPulse', lang)}</span>
            </h2>

            {/* KPI Grid */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 p-3 text-xs">
                <div className="bg-[#1a1c1c]/80 backdrop-blur-sm border border-[#2a2a2a] rounded-md p-3 border-l-2 border-l-[#ffdca1]">
                    <div className="text-[10px] uppercase tracking-wider text-[#888]">{t('snap.earn.reported', lang)}</div>
                    <div className="text-lg font-bold text-[#ffdca1] mt-0.5">{e.reported_count}</div>
                </div>
                <div className="bg-[#1a1c1c]/80 backdrop-blur-sm border border-[#2a2a2a] rounded-md p-3 border-l-2 border-l-[#4ade80]">
                    <div className="text-[10px] uppercase tracking-wider text-[#888]">{t('snap.earn.revenueYoY', lang)}</div>
                    <div className={`text-lg font-bold mt-0.5 ${yoyColor(e.revenue_yoy)}`}>{fmtPct(e.revenue_yoy)}</div>
                </div>
                <div className="bg-[#1a1c1c]/80 backdrop-blur-sm border border-[#2a2a2a] rounded-md p-3 border-l-2 border-l-[#60a5fa]">
                    <div className="text-[10px] uppercase tracking-wider text-[#888]">{t('snap.earn.profitYoY', lang)}</div>
                    <div className={`text-lg font-bold mt-0.5 ${yoyColor(e.profit_yoy)}`}>{fmtPct(e.profit_yoy)}</div>
                </div>
                <div className="bg-[#1a1c1c]/80 backdrop-blur-sm border border-[#2a2a2a] rounded-md p-3 border-l-2 border-l-[#a78bfa]">
                    <div className="text-[10px] uppercase tracking-wider text-[#888]">{t('snap.earn.posNeg', lang)}</div>
                    <div className="text-lg font-bold mt-0.5">
                        <span className="text-[#4ade80]">{e.positive_count}</span>
                        <span className="text-[#555]"> / </span>
                        <span className="text-[#f87171]">{e.negative_count}</span>
                    </div>
                </div>
            </div>

            {/* Sector Breadth */}
            {e.sectors.length > 0 && (
                <div className="px-3 pb-2">
                    <h3 className="text-xs font-semibold text-[#d5c4ab] mb-1">{t('snap.earn.bySector', lang)}</h3>
                    <SnapshotScrollTable minWidth={560}>
                        <table className="w-full text-xs">
                            <thead>
                                <tr className="text-[#888] border-b border-[#2a2a2a]">
                                    <th data-snapshot-sticky-cell className={`text-left px-2 py-1.5 ${snapshotStickyHeaderClass}`}>{t('snap.col.sector', lang)}</th>
                                    <th className="text-right px-2 py-1.5">{t('snap.earn.count', lang)}</th>
                                    <th className="text-right px-2 py-1.5">{t('snap.earn.netIncome', lang)}</th>
                                    <th className="text-right px-2 py-1.5">{t('snap.earn.profitYoY', lang)}</th>
                                    <th className="text-right px-2 py-1.5">{t('snap.earn.positive', lang)}</th>
                                </tr>
                            </thead>
                            <tbody>
                                {e.sectors.map((s, i) => (
                                    <tr key={s.sector} className={`border-b border-[#1a1c1c] hover:bg-[#1a1c1c]/60 transition-colors ${i % 2 === 0 ? '' : 'bg-[#0f1111]'}`}>
                                        <td data-snapshot-sticky-cell className={`px-2 py-1.5 text-[#e2e2e2] whitespace-nowrap ${snapshotStickyCellClass}`}>{getSectorName(s, lang)}</td>
                                        <td className="text-right px-2 py-1.5 text-[#d5c4ab]">{s.count}</td>
                                        <td className="text-right px-2 py-1.5 tabular-nums text-[#d5c4ab]">{formatCompactVND(s.net_income, lang)}</td>
                                        <td className={`text-right px-2 py-1.5 tabular-nums ${yoyColor(s.profit_yoy)}`}>
                                            {fmtPct(s.profit_yoy)}
                                        </td>
                                        <td className="text-right px-2 py-1.5 tabular-nums text-[#d5c4ab]">
                                            {s.positive_ratio != null ? `${(s.positive_ratio * 100).toFixed(0)}%` : '—'}
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </SnapshotScrollTable>
                </div>
            )}

            {/* Top Winners / Losers */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 p-3 border-t border-[#2a2a2a]">
                {[
                    { title: `🏆 ${t('snap.earn.topWinners', lang)}`, data: e.top_pos, tone: 'text-[#4ade80]' },
                    { title: `📉 ${t('snap.earn.topLosers', lang)}`, data: e.top_neg, tone: 'text-[#f87171]' },
                ].map(({ title, data, tone }) => (
                    <div key={title}>
                        <h3 className="text-xs font-semibold text-[#d5c4ab] mb-1">{title}</h3>
                        <table className="w-full text-xs">
                            <tbody>
                                {data.map((r, i) => (
                                    <tr key={r.symbol} className={`border-b border-[#1a1c1c] ${i % 2 === 0 ? '' : 'bg-[#0f1111]'}`}>
                                        <td className="px-1 py-1 font-medium text-[#ffb800]">{r.symbol}</td>
                                        <td className="px-1 py-1 text-[#888] truncate max-w-[100px] hidden sm:table-cell">{r.name}</td>
                                        <td className={`text-right px-1 py-1 tabular-nums ${tone}`}>
                                            {fmtPct(r.profit_yoy)}
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                ))}
            </div>

            {/* VN30 Earnings Table */}
            {vn30.length > 0 && (
                <div className="p-3 border-t border-[#2a2a2a]">
                    <h3 className="text-xs font-semibold text-[#d5c4ab] mb-1">VN30 Earnings</h3>
                    <SnapshotScrollTable minWidth={720}>
                        <table className="w-full text-xs">
                            <thead>
                                <tr className="text-[#888] border-b border-[#2a2a2a]">
                                    <th data-snapshot-sticky-cell className={`text-left px-2 py-1.5 ${snapshotStickyHeaderClass}`}>{t('snap.col.symbol', lang)}</th>
                                    <th className="text-left px-2 py-1.5">{t('snap.col.name', lang)}</th>
                                    <th className="text-right px-2 py-1.5">Revenue</th>
                                    <th className="text-right px-2 py-1.5">{t('snap.earn.netIncome', lang)}</th>
                                    <th className="text-right px-2 py-1.5">{t('snap.earn.profitYoY', lang)}</th>
                                    <th className="text-right px-2 py-1.5">{t('snap.earn.revenueYoY', lang)}</th>
                                </tr>
                            </thead>
                            <tbody>
                                {vn30.map((r, i) => (
                                    <tr key={r.symbol} className={`border-b border-[#1a1c1c] hover:bg-[#1a1c1c]/60 transition-colors ${i % 2 === 0 ? '' : 'bg-[#0f1111]'}`}>
                                        <td data-snapshot-sticky-cell className={`px-2 py-1.5 font-medium text-[#ffb800] ${snapshotStickyCellClass}`}>{r.symbol}</td>
                                        <td className="px-2 py-1.5 text-[#d5c4ab] truncate max-w-[120px]">{r.name}</td>
                                        <td className="text-right px-2 py-1.5 tabular-nums text-[#e2e2e2]">{formatCompactVND(r.revenue, lang)}</td>
                                        <td className="text-right px-2 py-1.5 tabular-nums text-[#e2e2e2]">{formatCompactVND(r.net_income, lang)}</td>
                                        <td className={`text-right px-2 py-1.5 tabular-nums ${yoyColor(r.profit_yoy)}`}>
                                            {fmtPct(r.profit_yoy)}
                                        </td>
                                        <td className={`text-right px-2 py-1.5 tabular-nums ${yoyColor(r.revenue_yoy)}`}>
                                            {fmtPct(r.revenue_yoy)}
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </SnapshotScrollTable>
                </div>
            )}
        </section>
    )
}
