import { useMemo } from 'react'
import {
    LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip,
    ReferenceLine, ResponsiveContainer, AreaChart, Area,
} from 'recharts'
import { KpiCard } from './atoms/KpiCard'
import type { BigSnapshotLiquidity, BigSnapshotValuationBand } from '../../lib/hooks/useBigSnapshot'
import type { Language } from '../../lib/store/languageStore'
import { t } from '../../lib/store/languageStore'
import { formatCompactVND, formatChartTrillionLabel } from '../../lib/utils'

interface Props {
    liquidity: BigSnapshotLiquidity
    valuation: { pe: BigSnapshotValuationBand; pb: BigSnapshotValuationBand }
    lang: Language
}



function fmtPct(v: number | null): string {
    if (v == null) return '—'
    return `${(v * 100).toFixed(2)}%`
}

function ValuationChart({
    title, band, lang,
}: {
    title: string
    band: BigSnapshotValuationBand
    lang: Language
}) {
    const data = useMemo(() =>
        band.values.map(p => ({ date: p.date, value: p.value })),
        [band.values],
    )

    if (!data.length) return <div className="snapshot-empty text-xs p-4">{t('snap.empty', lang)}</div>

    const latest = data[data.length - 1]?.value
    const latestIsAboveMean = band.average != null && latest != null && latest > band.average

    // Collect band values for right-axis labels
    const bandLines: { value: number | null; label: string; color: string; dashed: boolean }[] = [
        { value: band.plus_two_sd, label: '+2 SD', color: '#4abe80', dashed: true },
        { value: band.plus_one_sd, label: '+1 SD', color: '#4abe80', dashed: false },
        { value: band.average, label: 'Mean', color: '#a8a8a8', dashed: false },
        { value: band.minus_one_sd, label: '-1 SD', color: '#e85d5d', dashed: false },
        { value: band.minus_two_sd, label: '-2 SD', color: '#e85d5d', dashed: true },
    ]

    // Identifier for the chart type (P/E or P/B)
    const chartId = title.includes('P/E') ? 'P/E' : 'P/B'

    return (
        <div className="min-w-0 flex-1 md:min-w-[320px]">
            {/* Title */}
            <h3 className="text-xs font-semibold text-[#d5c4ab] mb-1.5">{title}</h3>

            {/* Legend */}
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 mb-2 text-[10px] text-[#999]">
                <span className="flex items-center gap-1.5">
                    <span className="inline-block w-3 h-[2px] bg-[#ffb800] rounded-full" />
                    <span className="text-[#ddd]">{chartId} - TTM</span>
                </span>
                <span className="flex items-center gap-1.5">
                    <span className="inline-block w-3 h-[2px] border-t border-dashed border-[#4abe80]" />
                    <span>+2 SD</span>
                </span>
                <span className="flex items-center gap-1.5">
                    <span className="inline-block w-3 h-[2px] bg-[#4abe80] rounded-full" />
                    <span>+1 SD</span>
                </span>
                <span className="flex items-center gap-1.5">
                    <span className="inline-block w-3 h-[2px] bg-[#a8a8a8] rounded-full" />
                    <span>Mean</span>
                </span>
                <span className="flex items-center gap-1.5">
                    <span className="inline-block w-3 h-[2px] bg-[#e85d5d] rounded-full" />
                    <span>-1 SD</span>
                </span>
                <span className="flex items-center gap-1.5">
                    <span className="inline-block w-3 h-[2px] border-t border-dashed border-[#e85d5d]" />
                    <span>-2 SD</span>
                </span>
            </div>

            {/* Chart */}
            <div className="relative">
                <ResponsiveContainer width="100%" height={240}>
                    <LineChart data={data} margin={{ top: 8, right: 60, left: 0, bottom: 5 }}>
                        <CartesianGrid
                            strokeDasharray="3 3" stroke="#1f1f1f"
                            vertical={false}
                        />
                        <XAxis
                            dataKey="date" tick={{ fontSize: 10, fill: '#666' }}
                            tickFormatter={v => {
                                if (!v) return ''
                                const [y, m] = v.split('-')
                                return `${m}/${y}`
                            }}
                            axisLine={{ stroke: '#2a2a2a' }}
                            tickLine={{ stroke: '#2a2a2a' }}
                        />
                        <YAxis
                            tick={{ fontSize: 10, fill: '#666' }}
                            width={38}
                            axisLine={false}
                            tickLine={false}
                            domain={['auto', 'auto']}
                        />
                        <Tooltip
                            contentStyle={{
                                background: 'rgba(18,18,18,0.95)',
                                border: '1px solid #333',
                                fontSize: 11,
                                borderRadius: 4,
                                padding: '6px 10px',
                                backdropFilter: 'blur(8px)',
                            }}
                            labelStyle={{ color: '#d5c4ab', fontWeight: 600, marginBottom: 2 }}
                            labelFormatter={v => v?.slice(0, 10) ?? ''}
                            formatter={(val: number | undefined) => [val?.toFixed(2) ?? '-', chartId] as any}
                            cursor={{ stroke: '#ffb800', strokeWidth: 1, strokeDasharray: '4 4' }}
                        />

                        {/* Statistical band lines */}
                        {band.plus_two_sd != null && (
                            <ReferenceLine
                                y={band.plus_two_sd}
                                stroke="#4abe80"
                                strokeDasharray="6 4"
                                strokeOpacity={0.6}
                            />
                        )}
                        {band.plus_one_sd != null && (
                            <ReferenceLine
                                y={band.plus_one_sd}
                                stroke="#4abe80"
                                strokeWidth={1.2}
                            />
                        )}
                        {band.average != null && (
                            <ReferenceLine
                                y={band.average}
                                stroke="#a8a8a8"
                                strokeWidth={1.2}
                            />
                        )}
                        {band.minus_one_sd != null && (
                            <ReferenceLine
                                y={band.minus_one_sd}
                                stroke="#e85d5d"
                                strokeWidth={1.2}
                            />
                        )}
                        {band.minus_two_sd != null && (
                            <ReferenceLine
                                y={band.minus_two_sd}
                                stroke="#e85d5d"
                                strokeDasharray="6 4"
                                strokeOpacity={0.6}
                            />
                        )}

                        {/* Main value line — amber/gold */}
                        <Line
                            type="monotone" dataKey="value" stroke="#ffb800"
                            dot={false} strokeWidth={1.5}
                            isAnimationActive={false}
                        />
                    </LineChart>
                </ResponsiveContainer>

                {/* Right-side band value labels */}
                <div className="absolute top-2 right-0 bottom-5 w-[56px] flex flex-col justify-between pointer-events-none">
                    {bandLines
                        .filter(b => b.value != null)
                        .map((b) => (
                            <span
                                key={b.label}
                                className="text-[10px] font-mono text-right leading-none"
                                style={{ color: b.color }}
                            >
                                {b.value!.toFixed(1)}
                            </span>
                        ))}
                </div>

                {/* Latest value badge */}
                {latest != null && (
                    <div
                        className="absolute right-[2px] text-[10px] font-bold font-mono px-1.5 py-0.5 rounded-sm"
                        style={{
                            bottom: '24px',
                            backgroundColor: latestIsAboveMean ? '#00c087' : '#ff4d4f',
                            color: latestIsAboveMean ? '#000' : '#fff',
                        }}
                    >
                        {latest.toFixed(1)}
                    </div>
                )}
            </div>
        </div>
    )
}

export function LiquidityValuationBlock({ liquidity, valuation, lang }: Props) {
    const liqData = useMemo(() =>
        liquidity.history.map(p => ({
            date: p.date,
            value: p.value / 1e12,
        })),
        [liquidity.history],
    )

    return (
        <section className="bg-[#121414] border border-[#2a2a2a] rounded-lg overflow-hidden">
            <h2 className="text-sm font-semibold px-4 py-2.5 border-b border-[#2a2a2a] bg-gradient-to-r from-[#1a1c1c] to-[#121414]">
                <span className="text-[#ffdca1]">💧 {t('snap.liquidityValuation', lang)}</span>
            </h2>

            {/* KPI Cards */}
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-2 p-3">
                <KpiCard label={t('snap.kpi.latestValue', lang)} value={formatCompactVND(liquidity.latest_value, lang)} />
                <KpiCard label={t('snap.kpi.ma20', lang)} value={formatCompactVND(liquidity.ma20, lang)} />
                <KpiCard label={t('snap.kpi.ma60', lang)} value={formatCompactVND(liquidity.ma60, lang)} />
                <KpiCard
                    label={t('snap.kpi.vsMa20', lang)}
                    value={fmtPct(liquidity.vs_ma20)}
                    tone={liquidity.vs_ma20 != null ? (liquidity.vs_ma20 > 0 ? 'green' : 'red') : 'default'}
                />
                <KpiCard
                    label={t('snap.kpi.foreignNet', lang)}
                    value={formatCompactVND(liquidity.foreign_net, lang)}
                    tone={liquidity.foreign_net != null ? (liquidity.foreign_net > 0 ? 'green' : 'red') : 'default'}
                />
            </div>

            {/* Liquidity Area Chart */}
            {liqData.length > 0 ? (
                <div className="px-3 pb-3">
                    <h3 className="text-xs font-semibold text-[#d5c4ab] mb-2">{t('snap.chart.dailyValue', lang)}</h3>
                    <ResponsiveContainer width="100%" height={160}>
                        <AreaChart data={liqData} margin={{ top: 5, right: 10, left: 0, bottom: 5 }}>
                            <CartesianGrid strokeDasharray="3 3" stroke="#2a2a2a" />
                            <XAxis
                                dataKey="date" tick={{ fontSize: 9, fill: '#888' }}
                                tickFormatter={v => v?.slice(5) ?? ''}
                            />
                            <YAxis tick={{ fontSize: 9, fill: '#888' }} width={35} />
                            <Tooltip
                                contentStyle={{
                                    background: 'rgba(26,28,28,0.95)',
                                    border: '1px solid #2a2a2a',
                                    fontSize: 11,
                                    borderRadius: 6,
                                    backdropFilter: 'blur(8px)',
                                }}
                                formatter={(val: number | undefined) => [formatChartTrillionLabel(val ?? 0, lang), 'Value']}
                                cursor={{ stroke: '#ffb800', strokeWidth: 1, strokeDasharray: '4 4' }}
                            />
                            <Area
                                type="monotone" dataKey="value"
                                stroke="#ffb800" fill="#ffb800" fillOpacity={0.15}
                            />
                        </AreaChart>
                    </ResponsiveContainer>
                </div>
            ) : (
                <div className="px-3 pb-3">
                    <h3 className="text-xs font-semibold text-[#d5c4ab] mb-2">{t('snap.chart.dailyValue', lang)}</h3>
                    <div className="snapshot-empty text-xs p-4 rounded-md">{t('snap.empty', lang)}</div>
                </div>
            )}

            {/* Valuation P/E + P/B */}
            <div className="flex flex-col md:flex-row gap-3 p-3 border-t border-[#2a2a2a]">
                <ValuationChart title={t('snap.chart.trailingPE', lang)} band={valuation.pe} lang={lang} />
                <ValuationChart title={t('snap.chart.pb', lang)} band={valuation.pb} lang={lang} />
            </div>
        </section>
    )
}
