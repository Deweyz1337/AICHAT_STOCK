import { useMemo } from 'react'
import {
    BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
    ResponsiveContainer, AreaChart, Area,
} from 'recharts'
import type { Language } from '../../lib/store/languageStore'
import { t } from '../../lib/store/languageStore'
import { formatCompactVND, formatChartTrillionLabel } from '../../lib/utils'

interface ImpactRow {
    symbol: string; impact: number; pct_price_change: number
}

interface FlowHistory {
    date: string; buy_value: number | null; sell_value: number | null
}

interface TopRow {
    symbol: string; net?: number; value?: number
}

interface AllocRow {
    icb_code: string; icb_name: string
    icb_change_percent: number | null; total_value: number | null
    count: number; count_pos: number; count_neg: number; count_flat: number
}

interface BreadthPoint {
    date: string; count: number; total: number; percent: number | null
}

interface MarketWatchData {
    index_impact: { top_up: ImpactRow[]; top_down: ImpactRow[] }
    foreign: { history: FlowHistory[]; top_net_buy: TopRow[]; top_net_sell: TopRow[] }
    proprietary: { history: FlowHistory[]; top_net_buy: TopRow[]; top_net_sell: TopRow[] }
    sector_allocation: AllocRow[]
    breadth_ema200: { history: BreadthPoint[] }
}

interface Props {
    data: MarketWatchData
    lang: Language
}



const tooltipStyle = {
    background: 'rgba(26,28,28,0.95)',
    border: '1px solid #2a2a2a',
    fontSize: 11,
    borderRadius: 6,
    backdropFilter: 'blur(8px)',
}

function EmptyPanel({ title, lang }: { title: string; lang: Language }) {
    return (
        <div className="bg-[#1a1c1c] border border-[#2a2a2a] rounded-md p-3">
            <h3 className="text-xs font-semibold text-[#d5c4ab] mb-2">{title}</h3>
            <div className="snapshot-empty text-xs p-3 rounded-md">{t('snap.empty', lang)}</div>
        </div>
    )
}

function ImpactPanel({ title, up, down, lang }: { title: string; up: ImpactRow[]; down: ImpactRow[]; lang: Language }) {
    return (
        <div className="bg-[#1a1c1c] border border-[#2a2a2a] rounded-md p-3">
            <h3 className="text-xs font-semibold text-[#d5c4ab] mb-2">{title}</h3>
            <div className="grid grid-cols-2 gap-3">
                <div>
                    <div className="text-[10px] text-[#4ade80] mb-1">{t('snap.watch.topImpactUp', lang)}</div>
                    {up.map(r => (
                        <div key={r.symbol} className="flex justify-between text-xs py-0.5">
                            <span className="text-[#ffb800]">{r.symbol}</span>
                            <span className="text-[#4ade80] tabular-nums">+{(r.impact * 100).toFixed(3)}%</span>
                        </div>
                    ))}
                </div>
                <div>
                    <div className="text-[10px] text-[#f87171] mb-1">{t('snap.watch.topImpactDown', lang)}</div>
                    {down.map(r => (
                        <div key={r.symbol} className="flex justify-between text-xs py-0.5">
                            <span className="text-[#ffb800]">{r.symbol}</span>
                            <span className="text-[#f87171] tabular-nums">{(r.impact * 100).toFixed(3)}%</span>
                        </div>
                    ))}
                </div>
            </div>
        </div>
    )
}

function FlowPanel({
    title, history, topBuy, topSell, lang,
}: {
    title: string
    history: FlowHistory[]
    topBuy: TopRow[]
    topSell: TopRow[]
    lang: Language
}) {
    const chartData = useMemo(() =>
        history.map(h => ({
            date: h.date.slice(5, 7),
            net: ((h.buy_value ?? 0) - (h.sell_value ?? 0)) / 1e12,
        })),
        [history],
    )

    return (
        <div className="bg-[#1a1c1c] border border-[#2a2a2a] rounded-md p-3">
            <h3 className="text-xs font-semibold text-[#d5c4ab] mb-2">{title}</h3>
            {chartData.length > 0 && (
                <ResponsiveContainer width="100%" height={100}>
                    <BarChart data={chartData} margin={{ top: 0, right: 0, left: 0, bottom: 0 }}>
                        <XAxis dataKey="date" tick={{ fontSize: 9, fill: '#888' }} />
                        <YAxis tick={{ fontSize: 9, fill: '#888' }} width={30} />
                        <Tooltip
                            contentStyle={tooltipStyle}
                            formatter={(val: number | undefined) => [formatChartTrillionLabel(val ?? 0, lang), 'Net']}
                            cursor={{ fill: 'rgba(255,184,0,0.05)' }}
                        />
                        <Bar dataKey="net" fill="#ffb800" radius={[2, 2, 0, 0]} />
                    </BarChart>
                </ResponsiveContainer>
            )}
            <div className="grid grid-cols-2 gap-2 mt-2">
                <div>
                    <div className="text-[10px] text-[#4ade80] mb-0.5">{t('snap.watch.topNetBuy', lang)}</div>
                    {topBuy.slice(0, 5).map(r => (
                        <div key={r.symbol} className="flex justify-between text-[10px] py-0.5">
                            <span className="text-[#e2e2e2]">{r.symbol}</span>
                            <span className="text-[#4ade80] tabular-nums">{formatCompactVND(r.net ?? r.value ?? null, lang)}</span>
                        </div>
                    ))}
                </div>
                <div>
                    <div className="text-[10px] text-[#f87171] mb-0.5">{t('snap.watch.topNetSell', lang)}</div>
                    {topSell.slice(0, 5).map(r => (
                        <div key={r.symbol} className="flex justify-between text-[10px] py-0.5">
                            <span className="text-[#e2e2e2]">{r.symbol}</span>
                            <span className="text-[#f87171] tabular-nums">{formatCompactVND(r.net ?? r.value ?? null, lang)}</span>
                        </div>
                    ))}
                </div>
            </div>
        </div>
    )
}

function BreadthPanel({ history, lang }: { history: BreadthPoint[]; lang: Language }) {
    const data = useMemo(() =>
        history.map(p => ({
            date: p.date.slice(5),
            pct: p.percent != null ? p.percent * 100 : null,
        })),
        [history],
    )

    if (!data.length) return <EmptyPanel title={`📏 ${t('snap.watch.breadth', lang)}`} lang={lang} />

    return (
        <div className="bg-[#1a1c1c] border border-[#2a2a2a] rounded-md p-3">
            <h3 className="text-xs font-semibold text-[#d5c4ab] mb-2">
                📏 {t('snap.watch.breadth', lang)}
            </h3>
            <ResponsiveContainer width="100%" height={120}>
                <AreaChart data={data} margin={{ top: 5, right: 5, left: 0, bottom: 5 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#2a2a2a" />
                    <XAxis dataKey="date" tick={{ fontSize: 8, fill: '#888' }} />
                    <YAxis tick={{ fontSize: 9, fill: '#888' }} width={30} domain={[0, 100]} />
                    <Tooltip
                        contentStyle={tooltipStyle}
                        formatter={(val: number | undefined) => [`${(val ?? 0).toFixed(1)}%`, 'Above EMA200']}
                    />
                    <Area type="monotone" dataKey="pct" stroke="#4ade80" fill="#4ade80" fillOpacity={0.15} />
                </AreaChart>
            </ResponsiveContainer>
        </div>
    )
}

function AllocationPanel({ rows, lang }: { rows: AllocRow[]; lang: Language }) {
    if (!rows.length) return <EmptyPanel title={`🗂️ ${t('snap.watch.sectorAlloc', lang)}`} lang={lang} />

    return (
        <div className="bg-[#1a1c1c] border border-[#2a2a2a] rounded-md p-3">
            <h3 className="text-xs font-semibold text-[#d5c4ab] mb-2">🗂️ {t('snap.watch.sectorAlloc', lang)}</h3>
            <div className="overflow-x-auto max-h-[200px] overflow-y-auto">
                <table className="w-full text-[10px]">
                    <thead>
                        <tr className="text-[#888]">
                            <th className="text-left px-1 py-0.5">{t('snap.col.sector', lang)}</th>
                            <th className="text-right px-1 py-0.5">{t('snap.watch.chgPct', lang)}</th>
                            <th className="text-right px-1 py-0.5 hidden sm:table-cell">{t('snap.watch.value', lang)}</th>
                            <th className="text-center px-1 py-0.5">↑/↓/→</th>
                        </tr>
                    </thead>
                    <tbody>
                        {rows.map((r, i) => (
                            <tr key={r.icb_code} className={`border-b border-[#222] ${i % 2 === 0 ? '' : 'bg-[#161818]'}`}>
                                <td className="px-1 py-0.5 text-[#e2e2e2] truncate max-w-[100px]">{r.icb_name}</td>
                                <td className={`text-right px-1 py-0.5 tabular-nums ${
                                    (r.icb_change_percent ?? 0) > 0 ? 'text-[#4ade80]' :
                                    (r.icb_change_percent ?? 0) < 0 ? 'text-[#f87171]' : 'text-[#888]'
                                }`}>
                                    {r.icb_change_percent != null ? `${(r.icb_change_percent * 100).toFixed(2)}%` : '—'}
                                </td>
                                <td className="text-right px-1 py-0.5 tabular-nums text-[#d5c4ab] hidden sm:table-cell">
                                    {formatCompactVND(r.total_value, lang)}
                                </td>
                                <td className="text-center px-1 py-0.5 tabular-nums">
                                    <span className="text-[#4ade80]">{r.count_pos}</span>
                                    <span className="text-[#666]">/</span>
                                    <span className="text-[#f87171]">{r.count_neg}</span>
                                    <span className="text-[#666]">/</span>
                                    <span className="text-[#888]">{r.count_flat}</span>
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>
        </div>
    )
}

export function MarketWatchBlock({ data, lang }: Props) {
    return (
        <section className="bg-[#121414] border border-[#2a2a2a] rounded-lg overflow-hidden">
            <h2 className="text-sm font-semibold px-4 py-2.5 border-b border-[#2a2a2a] bg-gradient-to-r from-[#1a1c1c] to-[#121414]">
                <span className="text-[#ffdca1]">👁️ {t('snap.marketWatch', lang)}</span>
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3 p-3">
                <ImpactPanel
                    title={`🎯 ${t('snap.watch.indexImpact', lang)}`}
                    up={data.index_impact.top_up}
                    down={data.index_impact.top_down}
                    lang={lang}
                />
                <FlowPanel
                    title={`🌍 ${t('snap.watch.foreignFlow', lang)}`}
                    history={data.foreign.history}
                    topBuy={data.foreign.top_net_buy}
                    topSell={data.foreign.top_net_sell}
                    lang={lang}
                />
                <FlowPanel
                    title={`🏦 ${t('snap.watch.propFlow', lang)}`}
                    history={data.proprietary.history}
                    topBuy={data.proprietary.top_net_buy}
                    topSell={data.proprietary.top_net_sell}
                    lang={lang}
                />
                <BreadthPanel history={data.breadth_ema200.history} lang={lang} />
                <AllocationPanel rows={data.sector_allocation} lang={lang} />
            </div>
        </section>
    )
}
