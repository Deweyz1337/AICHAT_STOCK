import { useEffect, useMemo, useRef, useState } from 'react'
import {
    CandlestickSeries,
    ColorType,
    type CustomData,
    type CustomSeriesOptions,
    type DeepPartial,
    createChart,
    type IChartApi,
    type ISeriesApi,
    type MouseEventParams,
    type Time,
    type UTCTimestamp,
    type WhitespaceData,
} from 'lightweight-charts'
import { FootprintPaneView } from '../../lib/charts/footprint/FootprintSeries'
import type {
    FootprintCell,
    FootprintMode,
    FootprintResponse,
    FootprintSeriesData,
    FootprintSeriesOptions,
} from '../../lib/charts/footprint/footprintTypes'
import { useFootprint } from '../../lib/hooks/useFootprint'
import { useViewportMode } from '../../lib/hooks/useViewportMode'
import FootprintProfilePanel from './FootprintProfilePanel'
import FootprintToolbar from './FootprintToolbar'

type FootprintCustomData = CustomData<Time> & FootprintSeriesData
type FootprintCustomOptions = CustomSeriesOptions & FootprintSeriesOptions
type FootprintCustomSeries = ISeriesApi<
    'Custom',
    Time,
    FootprintCustomData | WhitespaceData<Time> | { time: Time },
    FootprintCustomOptions,
    DeepPartial<FootprintCustomOptions>
>
type CandleSeries = ISeriesApi<'Candlestick'>

interface FootprintTooltip {
    x: number
    y: number
    bar: FootprintSeriesData
    cell: FootprintCell | null
    price: number | null
}

export default function FootprintTab() {
    const containerRef = useRef<HTMLDivElement | null>(null)
    const chartRef = useRef<IChartApi | null>(null)
    const candleSeriesRef = useRef<CandleSeries | null>(null)
    const footprintSeriesRef = useRef<FootprintCustomSeries | null>(null)
    const [symbol, setSymbol] = useState('FPT')
    const [mode, setMode] = useState<FootprintMode>('1d')
    const [showText, setShowText] = useState(true)
    const [mobilePane, setMobilePane] = useState<'chart' | 'profile'>('chart')
    const [tooltip, setTooltip] = useState<FootprintTooltip | null>(null)
    const [tapDetail, setTapDetail] = useState<FootprintTooltip | null>(null)
    const { isMobile } = useViewportMode()
    const sessions = mode === '15m' ? 3 : 7

    const params = symbol.trim()
        ? {
              symbol: symbol.trim().toUpperCase(),
              mode,
              sessions,
          }
        : null
    const { data, isLoading, isError, error } = useFootprint(params)
    const footprintData = useMemo(() => transformFootprintData(data), [data])

    useEffect(() => {
        const container = containerRef.current
        if (!container) return

        const chart = createChart(container, {
            height: container.clientHeight || 560,
            layout: {
                background: { type: ColorType.Solid, color: '#0a0a0a' },
                textColor: '#d5c4ab',
            },
            grid: {
                vertLines: { color: 'rgba(148, 163, 184, 0.16)' },
                horzLines: { color: 'rgba(148, 163, 184, 0.16)' },
            },
            rightPriceScale: {
                borderColor: '#2a2a2a',
                minimumWidth: 58,
            },
            timeScale: {
                borderColor: '#2a2a2a',
                timeVisible: true,
                secondsVisible: false,
            },
        })

        const candleSeries = chart.addSeries(CandlestickSeries, {
            upColor: 'rgba(0, 200, 83, 0.04)',
            downColor: 'rgba(255, 59, 48, 0.04)',
            wickUpColor: 'rgba(213, 196, 171, 0.22)',
            wickDownColor: 'rgba(213, 196, 171, 0.22)',
            borderUpColor: 'rgba(0, 200, 83, 0.08)',
            borderDownColor: 'rgba(255, 59, 48, 0.08)',
        })

        const footprintSeries = chart.addCustomSeries(new FootprintPaneView())
        candleSeriesRef.current = candleSeries
        footprintSeriesRef.current = footprintSeries
        chartRef.current = chart

        const resize = () => {
            const w = container.clientWidth
            const h = container.clientHeight
            if (w > 0 && h > 0) {
                chart.applyOptions({ width: w, height: h })
            }
        }
        // Double-rAF: wait until flex/grid has settled height before first paint size.
        resize()
        requestAnimationFrame(() => requestAnimationFrame(resize))
        const observer = new ResizeObserver(resize)
        observer.observe(container)
        chart.timeScale().fitContent()

        return () => {
            observer.disconnect()
            chart.remove()
            chartRef.current = null
            candleSeriesRef.current = null
            footprintSeriesRef.current = null
        }
    }, [])

    useEffect(() => {
        const chart = chartRef.current
        if (!chart) return

        const handleCrosshairMove = (param: MouseEventParams<Time>) => {
            const point = param.point
            const series = footprintSeriesRef.current
            if (isMobile || !point || !series) {
                setTooltip(null)
                return
            }

            const nextTooltip = buildFootprintTooltip(param, series)
            if (!nextTooltip) {
                setTooltip(null)
                return
            }

            setTooltip(nextTooltip)
        }

        const handleClick = (param: MouseEventParams<Time>) => {
            if (!isMobile) return
            const series = footprintSeriesRef.current
            const nextTooltip = series ? buildFootprintTooltip(param, series) : null
            setTapDetail((current) => (
                current && nextTooltip && current.bar.time === nextTooltip.bar.time && current.cell?.price === nextTooltip.cell?.price
                    ? null
                    : nextTooltip
            ))
        }

        chart.subscribeCrosshairMove(handleCrosshairMove)
        chart.subscribeClick(handleClick)
        return () => {
            chart.unsubscribeCrosshairMove(handleCrosshairMove)
            chart.unsubscribeClick(handleClick)
        }
    }, [isMobile])

    useEffect(() => {
        candleSeriesRef.current?.setData(
            footprintData.map((bar) => ({
                time: bar.time,
                open: bar.open,
                high: bar.high,
                low: bar.low,
                close: bar.close,
            }))
        )
        footprintSeriesRef.current?.setData(footprintData as FootprintCustomData[])
        if (footprintData.length > 0) {
            chartRef.current?.timeScale().fitContent()
        }
    }, [footprintData])

    useEffect(() => {
        footprintSeriesRef.current?.applyOptions({ showCellText: showText })
    }, [showText])

    const emptyMessage =
        !isLoading && !isError && data && data.bars.length === 0
            ? 'No matched-trade footprint data for this symbol.'
            : null

    return (
        <div data-footprint-tab className="flex min-h-0 flex-1 flex-col bg-[#0a0a0a]">
            <FootprintToolbar
                symbol={symbol}
                mode={mode}
                showText={showText}
                onSymbolChange={setSymbol}
                onModeChange={setMode}
                onShowTextChange={setShowText}
            />
            {isMobile && (
                <div className="flex shrink-0 gap-1 border-b border-[#2a2a2a] bg-[#0c0f0f] px-2 py-2">
                    {(['chart', 'profile'] as const).map((pane) => (
                        <button
                            key={pane}
                            type="button"
                            onClick={() => setMobilePane(pane)}
                            className={`h-8 flex-1 border px-3 text-xs font-semibold ${
                                mobilePane === pane
                                    ? 'border-[#ffb800] bg-[#ffb800] text-[#0a0a0a]'
                                    : 'border-[#2a2a2a] bg-[#111111] text-[#d5c4ab]'
                            }`}
                        >
                            {pane === 'chart' ? 'Biểu đồ' : 'Profile'}
                        </button>
                    ))}
                </div>
            )}
            <div className="flex min-h-0 flex-1 flex-col md:flex-row">
                <div
                    data-footprint-chart-pane
                    className={`relative h-full min-h-0 min-w-0 flex-1 ${isMobile && mobilePane !== 'chart' ? 'hidden' : ''}`}
                >
                    <div
                        ref={containerRef}
                        className="absolute inset-0 h-full w-full"
                        role="button"
                        tabIndex={0}
                        aria-expanded={Boolean(tapDetail)}
                    />
                    {tooltip && <FootprintHoverTooltip tooltip={tooltip} />}
                    {tapDetail && <FootprintTapDetail tooltip={tapDetail} onClose={() => setTapDetail(null)} />}
                    {(isLoading || isError || emptyMessage || !params) && (
                        <div className="pointer-events-none absolute inset-0 flex items-center justify-center bg-[#0a0a0a]/55 px-4 text-center text-xs">
                            {isLoading && <span className="text-[#d5c4ab]">Loading footprint data...</span>}
                            {isError && <span className="text-[#ff3b30]">{error instanceof Error ? error.message : 'Unable to load footprint data.'}</span>}
                            {emptyMessage && <span className="text-[#888]">{emptyMessage}</span>}
                            {!params && <span className="text-[#888]">Enter a symbol to load footprint data.</span>}
                        </div>
                    )}
                </div>
                <div
                    data-footprint-profile-pane
                    className={`min-h-0 ${isMobile && mobilePane !== 'profile' ? 'hidden' : 'flex min-h-[40%] flex-1'} md:flex md:h-full md:min-h-0 md:w-[260px] md:flex-none md:flex-col`}
                >
                    <FootprintProfilePanel
                        profile={data?.session_profile || null}
                        className="h-full w-full border-l-0 md:border-l"
                    />
                </div>
            </div>
        </div>
    )
}

function buildFootprintTooltip(
    param: MouseEventParams<Time>,
    series: FootprintCustomSeries
): FootprintTooltip | null {
    const point = param.point
    if (!point) return null

    const bar = param.seriesData.get(series) as FootprintCustomData | undefined
    if (!bar || !('cells' in bar)) return null

    const priceAtCursor = series.coordinateToPrice(point.y)
    const price = typeof priceAtCursor === 'number' ? priceAtCursor : null
    return {
        x: point.x,
        y: point.y,
        bar,
        cell: findHoveredCell(bar, price),
        price,
    }
}

function FootprintHoverTooltip({ tooltip }: { tooltip: FootprintTooltip }) {
    const { bar, cell } = tooltip
    const left = Math.min(Math.max(tooltip.x + 14, 8), window.innerWidth - 260)
    const top = Math.max(tooltip.y + 14, 8)

    return (
        <div
            className="pointer-events-none absolute z-20 min-w-[210px] border border-[#3a3a3a] bg-[#101010]/95 px-3 py-2 font-mono text-[11px] text-[#d5c4ab] shadow-[0_10px_30px_rgba(0,0,0,0.45)]"
            style={{ left, top }}
        >
            <div className="mb-1 flex items-center justify-between gap-3 border-b border-[#2a2a2a] pb-1">
                <span className="font-bold text-[#ffb800]">{formatTooltipTime(bar.time)}</span>
                <span className={bar.delta >= 0 ? 'text-[#00c853]' : 'text-[#ff3b30]'}>
                    {signedCompactVolume(bar.delta)}
                </span>
            </div>
            {cell ? (
                <>
                    <TooltipRow label="Price" value={formatPrice(cell.price)} accent={bar.pocPrice === cell.price ? 'POC' : undefined} />
                    <TooltipRow label="Buy" value={compactVolume(cell.buy)} valueClassName="text-[#00c853]" />
                    <TooltipRow label="Sell" value={compactVolume(cell.sell)} valueClassName="text-[#ff3b30]" />
                    <TooltipRow label="Total" value={compactVolume(cell.total)} />
                    <TooltipRow
                        label="Delta"
                        value={signedCompactVolume(cell.delta)}
                        valueClassName={cell.delta >= 0 ? 'text-[#00c853]' : 'text-[#ff3b30]'}
                    />
                    <TooltipRow label="Imbalance" value={cell.imbalance} />
                </>
            ) : (
                <>
                    <TooltipRow label="OHLC" value={`${formatPrice(bar.open)} / ${formatPrice(bar.high)} / ${formatPrice(bar.low)} / ${formatPrice(bar.close)}`} />
                    <TooltipRow label="Buy" value={compactVolume(bar.buyVolume)} valueClassName="text-[#00c853]" />
                    <TooltipRow label="Sell" value={compactVolume(bar.sellVolume)} valueClassName="text-[#ff3b30]" />
                    <TooltipRow label="Total" value={compactVolume(bar.totalVolume)} />
                    <TooltipRow label="POC" value={bar.pocPrice === null ? '-' : formatPrice(bar.pocPrice)} />
                </>
            )}
        </div>
    )
}

function FootprintTapDetail({ tooltip, onClose }: { tooltip: FootprintTooltip; onClose: () => void }) {
    return (
        <div className="absolute inset-x-2 bottom-2 z-30 border border-[#3a3a3a] bg-[#101010]/95 px-3 py-2 font-mono text-[11px] text-[#d5c4ab] shadow-[0_10px_30px_rgba(0,0,0,0.45)] md:hidden">
            <div className="mb-1 flex items-center justify-between gap-3 border-b border-[#2a2a2a] pb-1">
                <span className="font-bold text-[#ffb800]">Tap detail</span>
                <button type="button" onClick={onClose} className="text-[#d5c4ab]" aria-label="Close footprint detail">
                    Close
                </button>
            </div>
            <FootprintTooltipContent tooltip={tooltip} />
        </div>
    )
}

function FootprintTooltipContent({ tooltip }: { tooltip: FootprintTooltip }) {
    const { bar, cell } = tooltip

    return (
        <>
            <div className="mb-1 flex items-center justify-between gap-3 border-b border-[#2a2a2a] pb-1">
                <span className="font-bold text-[#ffb800]">{formatTooltipTime(bar.time)}</span>
                <span className={bar.delta >= 0 ? 'text-[#00c853]' : 'text-[#ff3b30]'}>
                    {signedCompactVolume(bar.delta)}
                </span>
            </div>
            {cell ? (
                <>
                    <TooltipRow label="Price" value={formatPrice(cell.price)} accent={bar.pocPrice === cell.price ? 'POC' : undefined} />
                    <TooltipRow label="Buy" value={compactVolume(cell.buy)} valueClassName="text-[#00c853]" />
                    <TooltipRow label="Sell" value={compactVolume(cell.sell)} valueClassName="text-[#ff3b30]" />
                    <TooltipRow label="Total" value={compactVolume(cell.total)} />
                    <TooltipRow
                        label="Delta"
                        value={signedCompactVolume(cell.delta)}
                        valueClassName={cell.delta >= 0 ? 'text-[#00c853]' : 'text-[#ff3b30]'}
                    />
                    <TooltipRow label="Imbalance" value={cell.imbalance} />
                </>
            ) : (
                <>
                    <TooltipRow label="OHLC" value={`${formatPrice(bar.open)} / ${formatPrice(bar.high)} / ${formatPrice(bar.low)} / ${formatPrice(bar.close)}`} />
                    <TooltipRow label="Buy" value={compactVolume(bar.buyVolume)} valueClassName="text-[#00c853]" />
                    <TooltipRow label="Sell" value={compactVolume(bar.sellVolume)} valueClassName="text-[#ff3b30]" />
                    <TooltipRow label="Total" value={compactVolume(bar.totalVolume)} />
                    <TooltipRow label="POC" value={bar.pocPrice === null ? '-' : formatPrice(bar.pocPrice)} />
                </>
            )}
        </>
    )
}

function TooltipRow({
    label,
    value,
    accent,
    valueClassName = 'text-[#e2e2e2]',
}: {
    label: string
    value: string
    accent?: string
    valueClassName?: string
}) {
    return (
        <div className="flex items-center justify-between gap-4 leading-5">
            <span className="text-[#888]">{label}</span>
            <span className={valueClassName}>
                {value}
                {accent && <span className="ml-1 text-[#ffb800]">{accent}</span>}
            </span>
        </div>
    )
}

function findHoveredCell(bar: FootprintSeriesData, price: number | null): FootprintCell | null {
    if (price === null || bar.cells.length === 0) return null
    const priceStep = Math.max(1, bar.priceStep || 1)
    const roundedPrice = Math.round(price / priceStep) * priceStep
    let bestCell: FootprintCell | null = null
    let bestDistance = Number.POSITIVE_INFINITY

    for (const cell of bar.cells) {
        const distance = Math.abs(cell.price - roundedPrice)
        if (distance < bestDistance) {
            bestDistance = distance
            bestCell = cell
        }
    }

    return bestCell && bestDistance <= priceStep / 2 ? bestCell : null
}

function transformFootprintData(response: FootprintResponse | undefined): FootprintSeriesData[] {
    if (!response) return []
    const priceStep = response.price_step || 1

    return response.bars.map((bar) => ({
        time: toVietnamTimestamp(bar.time),
        open: bar.open,
        high: bar.high,
        low: bar.low,
        close: bar.close,
        buyVolume: bar.buy_volume,
        sellVolume: bar.sell_volume,
        totalVolume: bar.total_volume,
        delta: bar.delta,
        pocPrice: bar.poc_price,
        priceStep,
        cells: bar.cells,
    }))
}

function formatTooltipTime(time: Time): string {
    if (typeof time === 'number') {
        const date = new Date(time * 1000)
        return `${pad2(date.getUTCMonth() + 1)}/${pad2(date.getUTCDate())} ${pad2(date.getUTCHours())}:${pad2(date.getUTCMinutes())}`
    }

    if (typeof time === 'string') return time
    return `${time.year}-${pad2(time.month)}-${pad2(time.day)}`
}

function pad2(value: number): string {
    return String(value).padStart(2, '0')
}

function formatPrice(value: number): string {
    return new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 }).format(value)
}

function compactVolume(value: number): string {
    const abs = Math.abs(value)
    if (abs >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`
    if (abs >= 1_000) return `${(value / 1_000).toFixed(1)}K`
    return new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 }).format(value)
}

function signedCompactVolume(value: number): string {
    const sign = value > 0 ? '+' : ''
    return `${sign}${compactVolume(value)}`
}

function toVietnamTimestamp(value: string): UTCTimestamp {
    const hasTimezone = /(?:Z|[+-]\d{2}:\d{2})$/.test(value)
    if (hasTimezone) {
        // The chart reads time back via getUTC* and expects VN wall-clock baked
        // into the UTC fields (same convention as the naive branch below). A real
        // tz-aware instant is in UTC, so shift it by +7h (UTC+7, no DST) first.
        const ms = new Date(value).getTime()
        return Math.floor((ms + 7 * 60 * 60 * 1000) / 1000) as UTCTimestamp
    }

    const match = value.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?/)
    if (!match) {
        return Math.floor(new Date(value).getTime() / 1000) as UTCTimestamp
    }

    const [, year, month, day, hour, minute, second = '0'] = match
    return Math.floor(
        Date.UTC(
            Number(year),
            Number(month) - 1,
            Number(day),
            Number(hour),
            Number(minute),
            Number(second)
        ) / 1000
    ) as UTCTimestamp
}
