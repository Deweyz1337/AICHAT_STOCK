import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { useLanguageStore, t, getLocalizedName } from '../../lib/store/languageStore'
import type { Language } from '../../lib/store/languageStore'
import { useCurrencyStore } from '../../lib/store/currencyStore'
import {
    useMoneyFlowDates,
    useMoneyFlowForeign,
    useMoneyFlowProprietary,
    useMoneyFlowSectorDetail,
    useMoneyFlowSectors,
} from '../../lib/hooks/useMoneyflow'
import type {
    MoneyFlowSectorRow,
    MoneyFlowStockRow,
    MoneyFlowTopResponse,
    MoneyFlowTopRow,
} from '../../lib/api/statisticsMoneyflow'
import {
    Badge,
    DetailPanel,
    SectionTitle,
    StatisticsError,
    StatisticsLoading,
    SummaryCell,
    SummaryStrip,
    formatBillion,
    formatNumber,
    formatPercent,
    toneForNumber,
} from './StatisticsCommon'
import { MobileRankingList } from './MobileRankingList'

type MoneyFlowSubTab = 'sectors' | 'foreign' | 'proprietary'

export default function MoneyFlowTab() {
    const { data: datesData, isLoading: isDatesLoading, isError: isDatesError, error: datesError } = useMoneyFlowDates()
    const [selectedDate, setSelectedDate] = useState('')
    const [activeTab, setActiveTab] = useState<MoneyFlowSubTab>('sectors')
    const language = useLanguageStore((state) => state.language)
    void useCurrencyStore((state) => state.currency) // trigger re-render on currency change

    useEffect(() => {
        if (!selectedDate && datesData?.latest_date) {
            setSelectedDate(datesData.latest_date)
        }
    }, [datesData?.latest_date, selectedDate])

    if (isDatesLoading) return <StatisticsLoading />
    if (isDatesError) return <StatisticsError error={datesError} />

    const latestDate = datesData?.latest_date || ''
    const queryDate = selectedDate || latestDate || undefined

    return (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-[#0a0a0a]">
            <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-[#2a2a2a] bg-[#111111] px-3 py-2 text-xs">
                <div className="flex items-center gap-1.5">
                    <span className="text-[10px] uppercase text-[#888]">{t('mf.date', language)}</span>
                    <input
                        type="date"
                        value={selectedDate}
                        onChange={(event) => setSelectedDate(event.target.value)}
                        className="h-[26px] border border-[#2a2a2a] bg-[#0a0a0a] px-2 font-mono text-xs text-[#e2e2e2] outline-none focus:border-[#ffb800]"
                    />
                    <button
                        onClick={() => setSelectedDate(latestDate)}
                        className="h-[26px] border border-[#2a2a2a] px-2 text-[10px] uppercase text-[#d5c4ab] hover:border-[#ffb800] hover:text-[#ffb800]"
                    >
                        {t('mf.latest', language)}
                    </button>
                </div>
                <div className="flex items-center gap-1">
                    {([
                        ['sectors', t('mf.tabSectors', language)],
                        ['foreign', t('mf.tabForeign', language)],
                        ['proprietary', t('mf.tabProprietary', language)],
                    ] as const).map(([key, label]) => (
                        <button key={key} onClick={() => setActiveTab(key as MoneyFlowSubTab)} className={tabButtonClass(activeTab === key)}>
                            {label}
                        </button>
                    ))}
                </div>
                <div className="ml-auto text-[11px] text-[#ffb800]">
                    {t('mf.disclaimer', language)}
                </div>
            </div>

            <div className="min-h-0 flex-1">
                {activeTab === 'sectors' && <SectorFlowView date={queryDate} />}
                {activeTab === 'foreign' && <TopFlowView kind="foreign" date={queryDate} />}
                {activeTab === 'proprietary' && <TopFlowView kind="proprietary" date={queryDate} />}
            </div>
        </div>
    )
}

function SectorFlowView({ date }: { date?: string }) {
    const language = useLanguageStore((state) => state.language)
    void useCurrencyStore((state) => state.currency)
    const { data, isLoading, isError, error } = useMoneyFlowSectors(date)
    const [selectedIcb, setSelectedIcb] = useState<string | null>(null)

    useEffect(() => {
        if (!selectedIcb && data?.rows?.[0]?.icb_code) {
            setSelectedIcb(data.rows[0].icb_code)
        }
    }, [data?.rows, selectedIcb])

    const selectedSector = data?.rows.find((row) => row.icb_code === selectedIcb) || data?.rows[0] || null
    const detail = useMoneyFlowSectorDetail(selectedSector?.icb_code || null, date)

    if (isLoading) return <StatisticsLoading label={t('mf.loadingSectors', language)} />
    if (isError) return <StatisticsError error={error} />

    const totalValue = sumRows(data?.rows || [], 'total_value')
    const foreignNet = sumRows(data?.rows || [], 'foreign_net')
    const mobileRows = (data?.rows || []).map((row) => {
        const tone = toneForNumber(row.foreign_net)
        return {
            id: row.icb_code || row.industry_name,
            title: pickIndustryName(row, language),
            subtitle: `${row.symbol_count} ${t('mf.symbolCount', language)} · ${t('mf.totalValue', language)} ${formatBillion(row.total_value, language)}`,
            primaryMetric: `${directionMarker(row.foreign_net)} ${formatBillion(row.foreign_net, language, true)}`,
            secondaryMetric: formatRatioPercent(row.weighted_pct_change, language, 2),
            tone: tone === 'positive' || tone === 'negative' ? tone : 'neutral',
        } as const
    })

    return (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
            <SummaryStrip>
                <SummaryCell label={t('mf.tradingDate', language)} value={data?.date || '-'} tone="accent" sub={`${data?.rows.length || 0} ${t('mf.icbL3sectors', language)}`} />
                <SummaryCell label={t('mf.marketScope', language)} value={data?.market_scope || 'HOSE'} sub={t('mf.sectorAggregateOnly', language)} />
                <SummaryCell label={t('mf.tradingValue', language)} value={formatBillion(totalValue, language)} sub={t('mf.sectorTotalValue', language)} />
                <SummaryCell label={t('mf.foreignNet', language)} value={formatBillion(foreignNet, language, true)} tone={toneForNumber(foreignNet)} sub={t('mf.buyMinusSell', language)} />
            </SummaryStrip>

            <div className="grid min-h-0 flex-1 overflow-hidden grid-cols-1 xl:grid-cols-[minmax(0,1fr)_520px]">
                <div className="flex min-h-0 min-w-0 flex-col border-r border-[#2a2a2a]">
                    <SectionTitle
                        title={t('mf.sectorFlow', language)}
                        subtitle={`${data?.note || 'HOSE sector aggregate by ICB L3'} ${t('mf.sectorNote', language)}`}
                    />
                    <MobileRankingList rows={mobileRows} />
                    <div className="hidden min-h-0 flex-1 overflow-auto md:block">
                        <table className="w-full border-collapse text-xs">
                            <thead className="sticky top-0 z-10 bg-[#1a1c1c] text-[#d5c4ab]">
                                <tr className="border-b border-[#2a2a2a]">
                                    <th className="px-2 py-2 text-left">{t('mf.sector', language)}</th>
                                    <th className="px-2 py-2 text-right">{t('mf.change', language)}</th>
                                    <th className="px-2 py-2 text-right">{t('mf.totalValue', language)}</th>
                                    <th className="px-2 py-2 text-right">{t('mf.foreignNet', language)}</th>
                                    <th className="px-2 py-2 text-left">{t('mf.flow', language)}</th>
                                </tr>
                            </thead>
                            <tbody>
                                {(data?.rows || []).map((row) => (
                                    <tr
                                        key={row.icb_code || row.industry_name}
                                        onClick={() => setSelectedIcb(row.icb_code)}
                                        className={`cursor-pointer border-b border-[#1f1f1f] hover:bg-[#1a1c1c] ${selectedSector?.icb_code === row.icb_code ? 'bg-[#ffb800]/10' : ''}`}
                                    >
                                        <td className="px-2 py-2 font-bold text-[#e2e2e2]">
                                            <div>{pickIndustryName(row, language)}</div>
                                            <div className="text-[10px] font-normal text-[#888]">{row.symbol_count} {t('mf.symbolCount', language)}</div>
                                        </td>
                                        <td className="px-2 py-2 text-right font-mono" style={{ color: flowColor(row.weighted_pct_change) }}>
                                            {formatRatioPercent(row.weighted_pct_change, language, 2)}
                                        </td>
                                        <td className="px-2 py-2 text-right font-mono text-[#e2e2e2]">{formatBillion(row.total_value, language)}</td>
                                        <td className="px-2 py-2 text-right font-mono" style={{ color: flowColor(row.foreign_net) }}>
                                            {formatBillion(row.foreign_net, language, true)}
                                        </td>
                                        <td className="min-w-[210px] px-2 py-2">
                                            <DirectionStack row={row} />
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                </div>
                <SectorDetailPanel sector={selectedSector} rows={detail.data?.rows || []} isLoading={detail.isLoading} />
            </div>
        </div>
    )
}

function SectorDetailPanel({
    sector,
    rows,
    isLoading,
}: {
    sector: MoneyFlowSectorRow | null
    rows: MoneyFlowStockRow[]
    isLoading: boolean
}) {
    const language = useLanguageStore((state) => state.language)
    void useCurrencyStore((state) => state.currency)
    const selectedIndustryName = sector ? pickIndustryName(sector, language) : null
    return (
        <DetailPanel title={selectedIndustryName || t('mf.sectorDetail', language)} subtitle={t('mf.sectorDetailSub', language)}>
            {isLoading ? (
                <StatisticsLoading label={t('mf.loadingDetail', language)} />
            ) : (
                <div className="max-h-full min-h-0 overflow-auto border border-[#2a2a2a]">
                    <table className="w-full border-collapse text-xs">
                        <thead className="sticky top-0 bg-[#1a1c1c] text-[#d5c4ab]">
                            <tr className="border-b border-[#2a2a2a]">
                                <th className="px-2 py-2 text-left">{t('mf.ticker', language)}</th>
                                <th className="px-2 py-2 text-right">%</th>
                                <th className="px-2 py-2 text-right">{t('mf.value', language)}</th>
                                <th className="px-2 py-2 text-right">{t('mf.foreignNetShort', language)}</th>
                            </tr>
                        </thead>
                        <tbody>
                            {rows.map((row) => (
                                <tr key={row.symbol} className="border-b border-[#1f1f1f]">
                                    <td className="px-2 py-2">
                                        <div className="font-bold text-[#e2e2e2]">{row.symbol}</div>
                                        <div className="max-w-[190px] truncate text-[10px] text-[#888]">{pickCompanyName(row, language)}</div>
                                    </td>
                                    <td className="px-2 py-2 text-right font-mono" style={{ color: flowColor(row.pct_change) }}>
                                        {formatRatioPercent(row.pct_change, language, 2)}
                                    </td>
                                    <td className="px-2 py-2 text-right font-mono text-[#e2e2e2]">{formatBillion(row.total_value, language)}</td>
                                    <td className="px-2 py-2 text-right font-mono" style={{ color: flowColor(row.foreign_net) }}>
                                        {formatBillion(row.foreign_net, language, true)}
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            )}
        </DetailPanel>
    )
}

function TopFlowView({ kind, date }: { kind: 'foreign' | 'proprietary'; date?: string }) {
    const foreignQuery = useMoneyFlowForeign(kind === 'foreign' ? date : undefined)
    const proprietaryQuery = useMoneyFlowProprietary(kind === 'proprietary' ? date : undefined)
    const query = kind === 'foreign' ? foreignQuery : proprietaryQuery
    const data = query.data
    const language = useLanguageStore((state) => state.language)
    void useCurrencyStore((state) => state.currency)

    if (query.isLoading) return <StatisticsLoading label={t(kind === 'foreign' ? 'mf.loadingForeign' : 'mf.loadingProprietary', language)} />
    if (query.isError) return <StatisticsError error={query.error} />

    return (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
            <SummaryStrip>
                <SummaryCell label={t('mf.tradingDate', language)} value={data?.date || '-'} tone="accent" sub={`scope: ${data?.market_scope || 'ALL'}`} />
                <SummaryCell label={t('mf.buyValue', language)} value={formatBillion(data?.summary.total_buy, language)} tone="positive" sub={formatVolumeLine(data?.summary.total_buy_volume, language)} />
                <SummaryCell label={t('mf.sellValue', language)} value={formatBillion(data?.summary.total_sell, language)} tone="negative" sub={formatVolumeLine(data?.summary.total_sell_volume, language)} />
                <SummaryCell label={t('mf.netValue', language)} value={formatBillion(data?.summary.net, language, true)} tone={toneForNumber(data?.summary.net)} sub={kind === 'foreign' ? `${data?.summary.net_buy_count || 0}/${data?.summary.total_stocks || 0} ${t('mf.netBuySymbols', language)}` : t('mf.buyMinusSell', language)} />
            </SummaryStrip>
            {data?.note && <div className="border-b border-[#2a2a2a] bg-[#1a1200] px-3 py-1.5 text-[11px] text-[#ffb800]">{data.note}</div>}
            <div className="grid min-h-0 flex-1 grid-cols-1 xl:grid-cols-2">
                <TopFlowList title={t('mf.topNetBuy', language)} rows={data?.top_buy || []} side="buy" response={data} />
                <TopFlowList title={t('mf.topNetSell', language)} rows={data?.top_sell || []} side="sell" response={data} />
            </div>
        </div>
    )
}

function TopFlowList({
    title,
    rows,
    side,
    response,
}: {
    title: string
    rows: MoneyFlowTopRow[]
    side: 'buy' | 'sell'
    response: MoneyFlowTopResponse | undefined
}) {
    const language = useLanguageStore((state) => state.language)
    void useCurrencyStore((state) => state.currency)
    const maxAbs = Math.max(1, ...rows.map((row) => Math.abs(row.net_value || 0)))
    const color = side === 'buy' ? '#27d34d' : '#ff2d2d'
    const mobileRows = rows.map((row, index) => ({
        id: `${row.symbol}-${index}`,
        title: `#${index + 1} ${row.symbol}`,
        subtitle: pickCompanyName(row, language),
        primaryMetric: `${directionMarker(row.net_value)} ${formatBillion(row.net_value, language, true)}`,
        secondaryMetric: formatRatioPercent(row.pct_change, language, 2),
        tone: side === 'buy' ? 'positive' : 'negative',
    } as const))

    return (
        <div className="min-w-0 border-r border-[#2a2a2a]">
            <SectionTitle title={title} subtitle={`${response?.market_scope || 'ALL'} - ${t('mf.topByValue', language)}`} />
            <MobileRankingList rows={mobileRows} />
            <div className="hidden space-y-2 p-4 md:block">
                {rows.map((row, index) => {
                    const width = `${Math.max(4, (Math.abs(row.net_value || 0) / maxAbs) * 100)}%`
                    return (
                        <div key={`${row.symbol}-${index}`} className="grid grid-cols-[52px_minmax(0,1fr)_92px] items-center gap-2 text-xs">
                            <div className="text-right font-mono text-[#d5c4ab]">{formatBillion(row.net_value, language, true)}</div>
                            <div className="min-w-0">
                                <div className="flex items-center gap-2">
                                    <div className="h-[16px] rounded-sm" style={{ width, backgroundColor: color }} />
                                    <div className="font-bold text-[#e2e2e2]">{row.symbol}</div>
                                </div>
                                <div className="truncate pl-1 text-[10px] text-[#888]">{pickCompanyName(row, language)}</div>
                            </div>
                            <div className="text-right">
                                <Badge tone={toneForNumber(row.pct_change)}>{formatRatioPercent(row.pct_change, language, 2)}</Badge>
                            </div>
                        </div>
                    )
                })}
            </div>
        </div>
    )
}

function DirectionStack({ row }: { row: MoneyFlowSectorRow }) {
    const language = useLanguageStore((state) => state.language)
    void useCurrencyStore((state) => state.currency)
    const [tooltipPoint, setTooltipPoint] = useState<{ x: number; y: number } | null>(null)
    const [expandedId, setExpandedId] = useState<string | null>(null)
    const up = Math.max(0, row.up_value || 0)
    const flat = Math.max(0, row.flat_value || 0)
    const down = Math.max(0, row.down_value || 0)
    const total = Math.max(1, up + flat + down)
    const segments = [
        { key: 'up', label: t('mf.up', language), value: up, color: '#2bd84d' },
        { key: 'flat', label: t('mf.flat', language), value: flat, color: '#ffb800' },
        { key: 'down', label: t('mf.down', language), value: down, color: '#ff2d2d' },
    ]
    const rowId = row.icb_code || row.industry_name
    const isExpanded = expandedId === rowId

    return (
        <div
            onMouseMove={(event) => setTooltipPoint({ x: event.clientX, y: event.clientY })}
            onMouseLeave={() => setTooltipPoint(null)}
            onClick={() => setExpandedId(isExpanded ? null : rowId)}
            role="button"
            tabIndex={0}
            aria-expanded={isExpanded}
        >
            <div className="flex h-[14px] w-full overflow-hidden rounded-sm bg-[#2a2a2a]">
                {segments.map((segment) => {
                    const width = `${(segment.value / total) * 100}%`
                    return (
                        <div
                            key={segment.key}
                            className="h-full cursor-help"
                            style={{ width, backgroundColor: segment.color }}
                        />
                    )
                })}
            </div>
            {tooltipPoint &&
                createPortal(
                    <DirectionStackTooltip
                        point={tooltipPoint}
                        segments={segments}
                        total={total}
                        language={language}
                    />,
                    document.body
                )}
            {isExpanded && (
                <div className="mt-2 space-y-1 border border-[#2a2a2a] bg-[#0d0d0d] p-2 text-[10px] md:hidden">
                    {segments.map((segment) => (
                        <div key={segment.key} className="grid grid-cols-[72px_1fr_48px] items-center gap-2">
                            <span className="flex items-center gap-1.5 font-bold text-[#e2e2e2]">
                                <span className="h-2 w-2 rounded-sm" style={{ backgroundColor: segment.color }} />
                                {segment.label}
                            </span>
                            <span className="text-right font-mono text-[#d5c4ab]">{formatBillion(segment.value, language)}</span>
                            <span className="text-right font-mono text-[#888]">{formatNumber((segment.value / total) * 100, language, 1)}%</span>
                        </div>
                    ))}
                </div>
            )}
        </div>
    )
}

function DirectionStackTooltip({
    point,
    segments,
    total,
    language,
}: {
    point: { x: number; y: number }
    segments: { key: string; label: string; value: number; color: string }[]
    total: number
    language: ReturnType<typeof useLanguageStore.getState>['language']
}) {
    const width = 230
    const height = 86
    const left = Math.min(Math.max(8, point.x - width / 2), window.innerWidth - width - 8)
    const top = point.y > height + 18 ? point.y - height - 12 : point.y + 16

    return (
        <div
            className="pointer-events-none fixed z-[9999] min-w-[230px] border border-[#3a3a3a] bg-[#101010]/95 px-2 py-1.5 text-[10px] shadow-[0_10px_24px_rgba(0,0,0,0.45)]"
            style={{ left, top }}
        >
            <div className="mb-1 grid grid-cols-[72px_72px_56px] gap-2 border-b border-[#2a2a2a] pb-1 text-[9px] uppercase text-[#888]">
                <span>{t('mf.group', language)}</span>
                <span className="text-right">{t('mf.tooltipValue', language)}</span>
                <span className="text-right">{t('mf.weight', language)}</span>
            </div>
            {segments.map((segment) => (
                <div key={segment.key} className="grid grid-cols-[72px_72px_56px] items-center gap-2 leading-5">
                    <span className="flex items-center gap-1.5 font-bold text-[#e2e2e2]">
                        <span className="h-2 w-2 rounded-sm" style={{ backgroundColor: segment.color }} />
                        {segment.label}
                    </span>
                    <span className="text-right font-mono text-[#d5c4ab]">{formatBillion(segment.value, language)}</span>
                    <span className="text-right font-mono text-[#888]">
                        {formatNumber((segment.value / total) * 100, language, 1)}%
                    </span>
                </div>
            ))}
        </div>
    )
}

function tabButtonClass(active: boolean): string {
    return `h-[26px] border px-3 text-[10px] font-bold uppercase ${
        active
            ? 'border-[#ffb800] bg-[#ffb800] text-[#0a0a0a]'
            : 'border-[#2a2a2a] bg-[#0a0a0a] text-[#d5c4ab] hover:border-[#ffb800]'
    }`
}

function sumRows(rows: MoneyFlowSectorRow[], key: 'total_value' | 'foreign_net'): number {
    return rows.reduce((total, row) => total + (row[key] || 0), 0)
}

function flowColor(value: number | null | undefined): string {
    if (!value) return '#d5c4ab'
    return value > 0 ? '#00c853' : '#ff3b30'
}

function directionMarker(value: number | null | undefined): string {
    if (!value) return '→'
    return value > 0 ? '↑' : '↓'
}

function formatRatioPercent(
    value: number | null | undefined,
    language: ReturnType<typeof useLanguageStore.getState>['language'],
    digits = 2
): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '-'
    return formatPercent(value * 100, language, digits)
}

function formatVolumeLine(value: number | null | undefined, language: ReturnType<typeof useLanguageStore.getState>['language']): string {
    if (value === null || value === undefined) return 'volume: -'
    return `volume: ${formatNumber(value, language, 0)}`
}

// --- i18n helpers for data-driven names ---

function pickIndustryName(row: MoneyFlowSectorRow, language: Language): string {
    return getLocalizedName({
        name: row.industry_name,
        name_en: row.industry_name_en,
        name_cn: row.industry_name_cn,
        name_tw: row.industry_name_tw,
    }, language) || row.industry_name
}

function pickCompanyName(row: { company_name: string | null; company_name_en?: string | null; company_name_cn?: string | null; company_name_tw?: string | null }, language: Language): string {
    return getLocalizedName({
        name: row.company_name,
        name_en: row.company_name_en,
        name_cn: row.company_name_cn,
        name_tw: row.company_name_tw,
    }, language) || row.company_name || '-'
}
