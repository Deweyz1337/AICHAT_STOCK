import { useMemo, useState } from 'react'
import { Search } from 'lucide-react'
import {
    Area,
    Bar,
    Cell,
    ComposedChart,
    Line,
    ReferenceLine,
    ResponsiveContainer,
    Tooltip as RTooltip,
    XAxis,
    YAxis,
} from 'recharts'
import { useLanguageStore, t } from '../../lib/store/languageStore'
import { useCurrencyStore } from '../../lib/store/currencyStore'
import { useFlowBars, useMicrostructureScanner } from '../../lib/hooks/useMicrostructure'
import type { BigOrderTop } from '../../lib/api/statisticsMicrostructure'
import {
    formatBillion,
    formatCompactNumber,
    formatNumber,
    formatSmallDecimal,
    ScoreBar,
    SectionTitle,
    StatisticsError,
    StatisticsLoading,
    SummaryCell,
    SummaryStrip,
    TagList,
    toneForNumber,
} from './StatisticsCommon'
import {
    buildBigOrderNet,
    buildIntradaySeries,
    buildMicrostructureRows,
    type IntradayPoint,
    type MicrostructureViewRow,
    type VpinRisk,
} from './statisticsViewModels'

const vpinTone = {
    low: 'neutral',
    medium: 'warning',
    high: 'negative',
} as const

const vpinStripColor: Record<VpinRisk, string> = {
    low: '#00c853',
    medium: '#ff9800',
    high: '#ff3b30',
}

const SYNC_ID = 'ms-intraday'

type SortKey = 'score' | 'bullish' | 'bearish' | 'vpin' | 'symbol'

const SORT_KEYS: SortKey[] = ['score', 'bullish', 'bearish', 'vpin', 'symbol']

const VPIN_RANK: Record<VpinRisk, number> = { low: 0, medium: 1, high: 2 }

/** Comparator for the symbol rail. `score` ranks by strongest signal (distance from neutral). */
function sortComparator(key: SortKey): (a: MicrostructureViewRow, b: MicrostructureViewRow) => number {
    switch (key) {
        case 'bullish':
            return (a, b) => b.score - a.score
        case 'bearish':
            return (a, b) => a.score - b.score
        case 'vpin':
            return (a, b) => VPIN_RANK[b.vpinRisk] - VPIN_RANK[a.vpinRisk] || (b.raw.vpin || 0) - (a.raw.vpin || 0)
        case 'symbol':
            return (a, b) => a.symbol.localeCompare(b.symbol)
        case 'score':
        default:
            return (a, b) => Math.abs(b.score - 50) - Math.abs(a.score - 50)
    }
}

export default function MicrostructureTab() {
    const language = useLanguageStore((state) => state.language)
    void useCurrencyStore((state) => state.currency)
    const { data, isLoading, isError, error } = useMicrostructureScanner()
    const [symbolFilter, setSymbolFilter] = useState('')
    const [riskFilter, setRiskFilter] = useState<'all' | 'highVpin' | 'strongFlow'>('all')
    const [sortKey, setSortKey] = useState<SortKey>('score')
    const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null)

    const rows = useMemo(() => buildMicrostructureRows(data?.scanner_rows || []), [data?.scanner_rows])

    const filteredRows = useMemo(() => {
        const term = symbolFilter.trim().toUpperCase()
        const next = rows.filter((row) => {
            if (term && !row.symbol.toUpperCase().includes(term)) return false
            if (riskFilter === 'highVpin' && row.vpinRisk !== 'high') return false
            if (riskFilter === 'strongFlow' && Math.abs(row.score - 50) < 18) return false
            return true
        })
        return [...next].sort(sortComparator(sortKey))
    }, [riskFilter, rows, sortKey, symbolFilter])

    const selectedRow = filteredRows.find((row) => row.symbol === selectedSymbol) || filteredRows[0] || null
    const highVpinCount = rows.filter((row) => row.vpinRisk === 'high').length
    const positiveCount = rows.filter((row) => row.score >= 60).length
    const negativeCount = rows.filter((row) => row.score <= 40).length
    const bigOrderNet = buildBigOrderNet(data?.bigorder_summary || [])

    if (isLoading) return <StatisticsLoading label={t('ms.loadingData', language)} />
    if (isError) return <StatisticsError error={error} />

    return (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
            <SummaryStrip>
                <SummaryCell label={t('ms.session', language)} value={data?.date || '-'} tone="accent" sub={`${rows.length} ${t('ms.symbols', language)}`} />
                <SummaryCell
                    label={t('ms.flowBreadth', language)}
                    value={`${positiveCount} / ${negativeCount}`}
                    tone={positiveCount >= negativeCount ? 'positive' : 'negative'}
                    sub={t('ms.flowBreadthSub', language)}
                />
                <SummaryCell
                    label={t('ms.vpinWatch', language)}
                    value={highVpinCount}
                    tone={highVpinCount > 0 ? 'warning' : 'neutral'}
                    sub={t('ms.vpinWatchSub', language)}
                />
                <SummaryCell
                    label={t('ms.largeOrderNet', language)}
                    value={formatBillion(bigOrderNet, language, true)}
                    tone={toneForNumber(bigOrderNet)}
                    sub={t('ms.largeOrderNetSub', language)}
                />
            </SummaryStrip>

            <div className="grid min-h-0 flex-1 grid-cols-1 xl:grid-cols-[260px_minmax(0,1fr)]">
                <SymbolRail
                    rows={filteredRows}
                    selectedSymbol={selectedRow?.symbol || null}
                    onSelect={setSelectedSymbol}
                    symbolFilter={symbolFilter}
                    onFilterChange={setSymbolFilter}
                    riskFilter={riskFilter}
                    onRiskChange={setRiskFilter}
                    sortKey={sortKey}
                    onSortChange={setSortKey}
                />
                <IntradayPanel
                    row={selectedRow}
                    date={data?.date || undefined}
                    bigOrders={data?.bigorder_top || []}
                />
            </div>
        </div>
    )
}

function SymbolRail({
    rows,
    selectedSymbol,
    onSelect,
    symbolFilter,
    onFilterChange,
    riskFilter,
    onRiskChange,
    sortKey,
    onSortChange,
}: {
    rows: MicrostructureViewRow[]
    selectedSymbol: string | null
    onSelect: (symbol: string) => void
    symbolFilter: string
    onFilterChange: (value: string) => void
    riskFilter: 'all' | 'highVpin' | 'strongFlow'
    onRiskChange: (value: 'all' | 'highVpin' | 'strongFlow') => void
    sortKey: SortKey
    onSortChange: (value: SortKey) => void
}) {
    const language = useLanguageStore((state) => state.language)
    return (
        <div className="flex h-full min-h-0 flex-col border-r border-[#2a2a2a] bg-[#0a0a0a]">
            <SectionTitle title={t('ms.scannerTitle', language)} subtitle={t('ms.scannerSub', language)} />
            <div className="flex items-center gap-1 border-b border-[#2a2a2a] bg-[#111111] px-2 py-1.5">
                <button onClick={() => onRiskChange('all')} className={filterButtonClass(riskFilter === 'all')}>
                    {t('ms.filterAll', language)}
                </button>
                <button onClick={() => onRiskChange('strongFlow')} className={filterButtonClass(riskFilter === 'strongFlow')}>
                    {t('ms.filterStrongFlow', language)}
                </button>
                <button onClick={() => onRiskChange('highVpin')} className={filterButtonClass(riskFilter === 'highVpin')}>
                    {t('ms.filterHighVpin', language)}
                </button>
            </div>
            <div className="flex items-center gap-1.5 border-b border-[#2a2a2a] bg-[#111111] px-2 py-1.5">
                <span className="text-[10px] uppercase tracking-wide text-[#888]">{t('ms.sortLabel', language)}</span>
                <select
                    value={sortKey}
                    onChange={(event) => onSortChange(event.target.value as SortKey)}
                    className="h-[24px] flex-1 border border-[#2a2a2a] bg-[#0a0a0a] px-1.5 text-[10px] font-semibold text-[#d5c4ab] outline-none focus:border-[#ffb800]"
                >
                    {SORT_KEYS.map((key) => (
                        <option key={key} value={key} className="bg-[#0a0a0a]">
                            {t(`ms.sort.${key}`, language)}
                        </option>
                    ))}
                </select>
            </div>
            <div className="flex items-center border-b border-[#2a2a2a] bg-[#0a0a0a] px-2 py-1.5">
                <Search className="mr-1.5 h-3 w-3 text-[#888]" />
                <input
                    value={symbolFilter}
                    onChange={(event) => onFilterChange(event.target.value.toUpperCase())}
                    placeholder={t('ms.searchSymbol', language)}
                    className="w-full bg-transparent text-xs text-[#e2e2e2] outline-none placeholder:text-[#666]"
                />
            </div>
            <div className="min-h-0 flex-1 overflow-auto">
                {rows.length === 0 ? (
                    <div className="py-8 text-center text-xs text-[#888]">{t('ms.noData', language)}</div>
                ) : (
                    rows.map((row) => (
                        <button
                            key={row.symbol}
                            onClick={() => onSelect(row.symbol)}
                            aria-expanded={selectedSymbol === row.symbol}
                            className={`flex w-full flex-col gap-1 border-b border-[#1a1a1a] px-2 py-2 text-left transition-colors hover:bg-[#1a1c1c] ${
                                selectedSymbol === row.symbol ? 'bg-[#ffb800]/8' : ''
                            }`}
                        >
                            <div className="flex items-center justify-between">
                                <span className="font-bold text-[#e2e2e2]">{row.symbol}</span>
                                <ScoreBar score={row.score} />
                            </div>
                            <TagList
                                tags={row.tags.map((tag) => ({
                                    ...tag,
                                    label: tag.labelKey ? t(tag.labelKey, language) : tag.label,
                                }))}
                                max={2}
                            />
                            {selectedSymbol === row.symbol && (
                                <div className="mt-1 grid grid-cols-2 gap-1 border-t border-[#2a2a2a] pt-1 text-[10px] md:hidden">
                                    <span className="text-[#888]">{t('ms.metricOfi', language)}</span>
                                    <span className="text-right font-mono text-[#e2e2e2]">{formatCompactNumber(row.raw.ofi, language, true)}</span>
                                    <span className="text-[#888]">{t('ms.metricVpin', language)}</span>
                                    <span className="text-right font-mono text-[#e2e2e2]">{formatNumber(row.raw.vpin, language, 3)}</span>
                                    <span className="text-[#888]">{t('ms.metricKyle', language)}</span>
                                    <span className="text-right font-mono text-[#e2e2e2]">{formatSmallDecimal(row.raw.kyle_lambda, language)}</span>
                                </div>
                            )}
                        </button>
                    ))
                )}
            </div>
        </div>
    )
}

function IntradayPanel({
    row,
    date,
    bigOrders,
}: {
    row: MicrostructureViewRow | null
    date?: string
    bigOrders: BigOrderTop[]
}) {
    const language = useLanguageStore((state) => state.language)
    void useCurrencyStore((state) => state.currency)
    const { data, isLoading } = useFlowBars(row?.symbol || null, date)
    const series = useMemo(() => buildIntradaySeries(data?.bars || []), [data?.bars])

    if (!row) {
        return (
            <div className="flex min-h-0 flex-1 flex-col bg-[#0d0d0d]">
                <SectionTitle title={t('ms.detail', language)} subtitle={t('ms.selectSymbol', language)} />
                <div className="flex flex-1 items-center justify-center py-12 text-center text-xs text-[#888]">
                    {t('ms.noData', language)}
                </div>
            </div>
        )
    }

    const symbolOrders = bigOrders.filter((order) => order.symbol === row.symbol)
    const displayOrders = symbolOrders.length ? symbolOrders : bigOrders.slice(0, 6)

    return (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-[#0d0d0d]">
            <SectionTitle title={row.symbol} subtitle={`${t('ms.sessionDetail', language)} - ${date || '-'}`} />

            <div className="grid shrink-0 grid-cols-3 gap-2 p-3 text-xs xl:grid-cols-6">
                <Metric label={t('ms.metricOfi', language)} value={formatCompactNumber(row.raw.ofi, language, true)} tone={toneForNumber(row.raw.ofi)} />
                <Metric label={t('ms.metricBuySell', language)} value={formatNumber(row.raw.buy_sell_ratio, language, 2)} />
                <Metric label={t('ms.metricVpin', language)} value={formatNumber(row.raw.vpin, language, 3)} tone={vpinTone[row.vpinRisk]} />
                <Metric label={t('ms.metricKyle', language)} value={formatSmallDecimal(row.raw.kyle_lambda, language)} />
                <Metric label={t('ms.metricTrades', language)} value={formatNumber(row.raw.trade_count, language, 0)} />
                <Metric label={t('ms.metricCoverage', language)} value={formatNumber((row.raw.coverage_ratio || 0) * 100, language, 1) + '%'} />
            </div>

            <div className="min-h-0 flex-1 overflow-y-auto">
                {isLoading ? (
                    <div className="mx-3 h-[120px] border border-[#2a2a2a] bg-[#0a0a0a]" />
                ) : series.length === 0 ? (
                    <div className="mx-3 flex h-[120px] items-center justify-center border border-[#2a2a2a] text-xs text-[#888]">
                        {t('ms.noBars', language)}
                    </div>
                ) : (
                    <div className="px-3 pb-3">
                        <PricePane data={series} />
                        <CumOfiPane data={series} />
                        <VolumePane data={series} />
                        <WhalePane data={series} />
                        <VpinPane data={series} />
                    </div>
                )}

                <div className="mx-3 mb-3 border border-[#2a2a2a]">
                    <SectionTitle
                        title={symbolOrders.length ? t('ms.bigOrdersSymbol', language) : t('ms.bigOrdersLatest', language)}
                        subtitle={symbolOrders.length ? undefined : t('ms.bigOrdersNoSymbol', language)}
                    />
                    <div className="divide-y divide-[#1a1a1a]">
                        {displayOrders.slice(0, 8).map((order, index) => (
                            <div key={`${order.symbol}-${order.time}-${index}`} className="grid grid-cols-[52px_48px_1fr_70px] gap-2 px-2 py-1.5 text-[11px]">
                                <span className="font-bold text-[#e2e2e2]">{order.symbol}</span>
                                <span className={order.side === 'b' ? 'text-[#00c853]' : 'text-[#ff3b30]'}>
                                    {order.side === 'b' ? t('ms.buy', language) : t('ms.sell', language)}
                                </span>
                                <span className="truncate text-[#d5c4ab]">{order.trade_type || '-'}</span>
                                <span className="text-right font-mono text-[#e2e2e2]">{formatBillion(order.value, language)}</span>
                            </div>
                        ))}
                    </div>
                </div>
            </div>
        </div>
    )
}

const PANE_HEIGHT = 120
const tooltipStyle = { backgroundColor: '#1a1c1c', border: '1px solid #2a2a2a', fontSize: 10 }
const sharedXAxis = { tick: { fontSize: 9, fill: '#d5c4ab' }, axisLine: false, tickLine: false } as const
const sharedYAxis = { tick: { fontSize: 9, fill: '#d5c4ab' }, axisLine: false, tickLine: false, width: 44 } as const

type RawValue = number | string | undefined
const asNum = (v: RawValue): number | null => (typeof v === 'number' ? v : null)

function PaneFrame({ title, subtitle, children }: { title: string; subtitle?: string; children: React.ReactNode }) {
    return (
        <div className="mt-2 border border-[#2a2a2a] first:mt-0">
            <SectionTitle title={title} subtitle={subtitle} />
            <div className="p-2">{children}</div>
        </div>
    )
}

function PricePane({ data }: { data: IntradayPoint[] }) {
    const language = useLanguageStore((state) => state.language)
    return (
        <PaneFrame title={t('ms.panePrice', language)} subtitle={t('ms.panePriceSub', language)}>
            <ResponsiveContainer width="100%" height={PANE_HEIGHT}>
                <ComposedChart syncId={SYNC_ID} data={data} margin={{ top: 5, right: 8, bottom: 0, left: 0 }}>
                    <XAxis dataKey="time" {...sharedXAxis} />
                    <YAxis {...sharedYAxis} domain={['auto', 'auto']} tickFormatter={(v) => formatNumber(v, language, 0)} />
                    <RTooltip contentStyle={tooltipStyle} formatter={(v: RawValue) => formatNumber(asNum(v), language, 1)} />
                    <Area dataKey="vwap" name={t('ms.seriesVwap', language)} stroke="#ffb800" fill="#ffb800" fillOpacity={0.12} strokeWidth={2} dot={false} connectNulls />
                </ComposedChart>
            </ResponsiveContainer>
        </PaneFrame>
    )
}

function CumOfiPane({ data }: { data: IntradayPoint[] }) {
    const language = useLanguageStore((state) => state.language)
    return (
        <PaneFrame title={t('ms.paneCumOfi', language)} subtitle={t('ms.paneCumOfiSub', language)}>
            <ResponsiveContainer width="100%" height={PANE_HEIGHT}>
                <ComposedChart syncId={SYNC_ID} data={data} margin={{ top: 5, right: 8, bottom: 0, left: 0 }}>
                    <XAxis dataKey="time" {...sharedXAxis} />
                    <YAxis {...sharedYAxis} tickFormatter={(v) => formatCompactNumber(v, language)} />
                    <RTooltip contentStyle={tooltipStyle} formatter={(v: RawValue) => formatCompactNumber(asNum(v), language, true)} />
                    <ReferenceLine y={0} stroke="#2a2a2a" />
                    <Bar dataKey="ofi" name={t('ms.seriesOfi', language)} radius={[1, 1, 0, 0]}>
                        {data.map((entry, index) => (
                            <Cell key={index} fill={entry.ofi >= 0 ? '#00c853' : '#ff3b30'} fillOpacity={0.35} />
                        ))}
                    </Bar>
                    <Area dataKey="cumOfi" name={t('ms.seriesCumOfi', language)} stroke="#ffb800" fill="#ffb800" fillOpacity={0.15} strokeWidth={2} dot={false} />
                </ComposedChart>
            </ResponsiveContainer>
        </PaneFrame>
    )
}

function VolumePane({ data }: { data: IntradayPoint[] }) {
    const language = useLanguageStore((state) => state.language)
    return (
        <PaneFrame title={t('ms.paneVolume', language)} subtitle={t('ms.paneVolumeSub', language)}>
            <ResponsiveContainer width="100%" height={PANE_HEIGHT}>
                <ComposedChart syncId={SYNC_ID} data={data} margin={{ top: 5, right: 8, bottom: 0, left: 0 }}>
                    <XAxis dataKey="time" {...sharedXAxis} />
                    <YAxis yAxisId="left" {...sharedYAxis} tickFormatter={(v) => formatCompactNumber(Math.abs(v), language)} />
                    <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 9, fill: '#d5c4ab' }} axisLine={false} tickLine={false} width={32} tickFormatter={(v) => formatNumber(v, language, 1)} />
                    <RTooltip contentStyle={tooltipStyle} formatter={(v: RawValue, name) => name === t('ms.seriesBsRatio', language) ? formatNumber(asNum(v), language, 2) : formatCompactNumber(Math.abs(asNum(v) ?? 0), language)} />
                    <ReferenceLine yAxisId="left" y={0} stroke="#2a2a2a" />
                    <Bar yAxisId="left" dataKey="buyVol" name={t('ms.seriesBuy', language)} stackId="vol" fill="#00c853" fillOpacity={0.7} />
                    <Bar yAxisId="left" dataKey="sellVol" name={t('ms.seriesSell', language)} stackId="vol" fill="#ff3b30" fillOpacity={0.7} />
                    <Line yAxisId="right" dataKey="bsRatio" name={t('ms.seriesBsRatio', language)} stroke="#ffb800" dot={false} strokeWidth={1.5} connectNulls />
                </ComposedChart>
            </ResponsiveContainer>
        </PaneFrame>
    )
}

function WhalePane({ data }: { data: IntradayPoint[] }) {
    const language = useLanguageStore((state) => state.language)
    return (
        <PaneFrame title={t('ms.paneWhale', language)} subtitle={t('ms.paneWhaleSub', language)}>
            <ResponsiveContainer width="100%" height={PANE_HEIGHT}>
                <ComposedChart syncId={SYNC_ID} data={data} margin={{ top: 5, right: 8, bottom: 0, left: 0 }}>
                    <XAxis dataKey="time" {...sharedXAxis} />
                    <YAxis {...sharedYAxis} tickFormatter={(v) => formatNumber(v, language, 2)} />
                    <RTooltip contentStyle={tooltipStyle} formatter={(v: RawValue) => formatNumber(asNum(v), language, 2)} />
                    <ReferenceLine y={0} stroke="#2a2a2a" />
                    <Bar dataKey="whale" name={t('ms.seriesWhale', language)} radius={[1, 1, 0, 0]}>
                        {data.map((entry, index) => (
                            <Cell key={index} fill={entry.whale >= 0 ? '#00c853' : '#ff3b30'} fillOpacity={0.72} />
                        ))}
                    </Bar>
                </ComposedChart>
            </ResponsiveContainer>
        </PaneFrame>
    )
}

function VpinPane({ data }: { data: IntradayPoint[] }) {
    const language = useLanguageStore((state) => state.language)
    return (
        <PaneFrame title={t('ms.paneVpin', language)} subtitle={t('ms.paneVpinSub', language)}>
            <ResponsiveContainer width="100%" height={PANE_HEIGHT}>
                <ComposedChart syncId={SYNC_ID} data={data} margin={{ top: 5, right: 8, bottom: 0, left: 0 }}>
                    <XAxis dataKey="time" {...sharedXAxis} />
                    <YAxis yAxisId="left" {...sharedYAxis} domain={[0, 1]} tickFormatter={(v) => formatNumber(v, language, 1)} />
                    <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 9, fill: '#7aa2f7' }} axisLine={false} tickLine={false} width={56} domain={['auto', 'auto']} tickFormatter={(v) => formatSmallDecimal(v, language)} />
                    <RTooltip contentStyle={tooltipStyle} formatter={(v: RawValue, name) => name === t('ms.metricKyle', language) ? formatSmallDecimal(asNum(v), language) : formatNumber(asNum(v), language, 3)} />
                    <Bar yAxisId="left" dataKey="vpin" name={t('ms.metricVpin', language)} radius={[1, 1, 0, 0]}>
                        {data.map((entry, index) => (
                            <Cell key={index} fill={vpinStripColor[entry.vpinRisk]} fillOpacity={0.75} />
                        ))}
                    </Bar>
                    <Line yAxisId="right" dataKey="kyle" name={t('ms.metricKyle', language)} stroke="#7aa2f7" dot={false} strokeWidth={1.5} connectNulls />
                </ComposedChart>
            </ResponsiveContainer>
        </PaneFrame>
    )
}

function Metric({ label, value, tone = 'neutral' }: { label: string; value: string; tone?: 'positive' | 'negative' | 'warning' | 'neutral' | 'accent' }) {
    return (
        <div className="border border-[#2a2a2a] bg-[#0a0a0a] px-2 py-1.5">
            <div className="text-[10px] text-[#888]">{label}</div>
            <div className={`mt-0.5 font-mono font-bold ${
                tone === 'positive' ? 'text-[#00c853]' :
                tone === 'negative' ? 'text-[#ff3b30]' :
                tone === 'warning' ? 'text-[#ff9800]' :
                tone === 'accent' ? 'text-[#ffb800]' : 'text-[#e2e2e2]'
            }`}>
                {value}
            </div>
        </div>
    )
}

function filterButtonClass(active: boolean): string {
    return `h-[24px] flex-1 border px-2 text-[10px] font-semibold transition-colors ${
        active
            ? 'border-[#ffb800] bg-[#ffb800]/15 text-[#ffb800]'
            : 'border-[#2a2a2a] text-[#d5c4ab] hover:border-[#555]'
    }`
}
