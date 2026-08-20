import { memo, useCallback, useEffect, useMemo, useState } from 'react'
import {
    Area,
    ComposedChart,
    Line,
    Bar,
    Cell,
    ReferenceArea,
    ReferenceLine,
    ResponsiveContainer,
    Tooltip as RTooltip,
    XAxis,
    YAxis,
} from 'recharts'
import * as Accordion from '@radix-ui/react-accordion'
import { ChevronDown, ChevronLeft, ChevronRight } from 'lucide-react'
import { useLanguageStore, t, type Language } from '../../lib/store/languageStore'
import {
    useFactorICHeatmap,
    useFactorICDecay,
    useFactorStockRanking,
    useFactorICDailySeries,
} from '../../lib/hooks/useFactorIC'
import { useIsMobile } from '../../lib/hooks/useIsMobile'
import type {
    FactorComboLeg,
    FactorICHeatmapFactor,
    FactorICDecayPoint,
    FactorStockRankRow,
    FactorRankingMode,
} from '../../lib/api/statisticsFactorIC'
import {
    Badge,
    SectionTitle,
    StatisticsError,
    StatisticsLoading,
    SummaryCell,
    SummaryStrip,
} from './StatisticsCommon'
import { MobileRankingList } from './MobileRankingList'
import {
    FACTOR_CATEGORIES,
    getCategoryLabel,
    type CategoryKey,
    type FactorCategory,
} from '../../lib/factorCategories'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function icColor(val: number | null | undefined): string {
    if (val == null) return '#333'
    const abs = Math.abs(val)
    if (abs < 0.01) return '#2a2a2a'
    if (val > 0) {
        if (abs > 0.06) return '#1b5e20'
        if (abs > 0.03) return '#2e7d32'
        return '#388e3c55'
    }
    if (abs > 0.06) return '#b71c1c'
    if (abs > 0.03) return '#c62828'
    return '#d32f2f55'
}

function statusBadgeTone(status: string | null): 'positive' | 'negative' | 'warning' | 'accent' | 'neutral' {
    if (!status) return 'neutral'
    switch (status) {
        case 'STRONG': return 'positive'
        case 'STABLE': return 'accent'
        case 'WARNING': return 'warning'
        case 'CRITICAL_DECAY': return 'negative'
        case 'DIRECTION_FLIP': return 'negative'
        case 'insufficient_history': return 'neutral'
        default: return 'neutral'
    }
}

function statusLabel(status: string | null | undefined, language: Language): string {
    if (!status) return '-'
    return t(`fic.status.${status}`, language) || status
}

function formatSmallDecimal(val: number | null | undefined, digits = 4): string {
    if (val == null || isNaN(val)) return '-'
    return val.toFixed(digits)
}

// Date range presets for IC time-series Quick Filter
type DateRange = '1M' | '6M' | '1Y' | '2Y' | '5Y' | 'Max'
const DATE_RANGES: DateRange[] = ['1M', '6M', '1Y', '2Y', '5Y', 'Max']
const VALID_FACTOR_IC_HORIZONS = [0, 1, 2, 3, 5, 10, 20, 60]

function isValidFactorIcHorizon(horizon: number): boolean {
    return VALID_FACTOR_IC_HORIZONS.includes(horizon)
}

function getStartDateForRange(range: DateRange): string | undefined {
    if (range === 'Max') return undefined
    const now = new Date()
    switch (range) {
        case '1M': now.setMonth(now.getMonth() - 1); break
        case '6M': now.setMonth(now.getMonth() - 6); break
        case '1Y': now.setFullYear(now.getFullYear() - 1); break
        case '2Y': now.setFullYear(now.getFullYear() - 2); break
        case '5Y': now.setFullYear(now.getFullYear() - 5); break
    }
    return now.toISOString().slice(0, 10)
}

// Find the best horizon for a factor (highest |IC-IR|)
function getBestHorizon(f: FactorICHeatmapFactor): number {
    let bestH = 20
    let bestIR = 0
    for (const [h, ir] of Object.entries(f.ic_ir_by_horizon)) {
        const horizon = parseInt(h, 10)
        if (!isValidFactorIcHorizon(horizon)) continue
        if (ir != null && Math.abs(ir) > Math.abs(bestIR)) {
            bestIR = ir
            bestH = horizon
        }
    }
    return bestH
}

// ---------------------------------------------------------------------------
// Category group data (computed from heatmap)
// ---------------------------------------------------------------------------

interface CategoryGroup {
    cat: FactorCategory
    factors: FactorICHeatmapFactor[]
    avgIR: number
    bestFactor: string
}

function buildCategoryGroups(heatmapFactors: FactorICHeatmapFactor[]): CategoryGroup[] {
    const factorMap = new Map(heatmapFactors.map(f => [f.factor, f]))
    return FACTOR_CATEGORIES.map(cat => {
        const factors = cat.factors
            .map(name => factorMap.get(name))
            .filter((f): f is FactorICHeatmapFactor => f != null)
        // Sort by max |IC-IR| descending within group
        factors.sort((a, b) => {
            const maxA = Math.max(...Object.values(a.ic_ir_by_horizon).map(v => Math.abs(v ?? 0)))
            const maxB = Math.max(...Object.values(b.ic_ir_by_horizon).map(v => Math.abs(v ?? 0)))
            return maxB - maxA
        })
        // Compute average |IC-IR| for group header
        const allIRs = factors.flatMap(f =>
            Object.values(f.ic_ir_by_horizon).filter((v): v is number => v != null).map(v => Math.abs(v))
        )
        const avgIR = allIRs.length ? allIRs.reduce((a, b) => a + b, 0) / allIRs.length : 0
        const bestFactor = factors[0]?.factor || '-'
        return { cat, factors, avgIR, bestFactor }
    })
        .filter(g => g.factors.length > 0)
        .sort((a, b) => b.avgIR - a.avgIR)
}

// ---------------------------------------------------------------------------
// Main component
// ---------------------------------------------------------------------------

export default function FactorICTab() {
    const language = useLanguageStore((state) => state.language)
    const isMobile = useIsMobile()
    const { data: heatmapData, isLoading, isError, error } = useFactorICHeatmap()
    const [rankingDate, setRankingDate] = useState<string | undefined>(undefined)
    const [rankingMode, setRankingMode] = useState<FactorRankingMode>('composite')
    const [rankingHorizon, setRankingHorizon] = useState<number>(20)
    const [rankingFactor, setRankingFactor] = useState<string | null>(null)
    const [comboLegs, setComboLegs] = useState<FactorComboLeg[]>([
        { factor: 'CF150', weight: 0.4 },
        { factor: 'Fund201', weight: 0.3 },
        { factor: 'GTJA172', weight: 0.3 },
    ])
    const [selectedFactor, setSelectedFactor] = useState<string | null>(null)
    const [selectedHorizon, setSelectedHorizon] = useState<number>(20)
    const [activeCategory, setActiveCategory] = useState<CategoryKey | 'all'>('all')
    const [dateRange, setDateRange] = useState<DateRange>('1Y')
    const { data: decayData } = useFactorICDecay(selectedFactor)
    const startDate = useMemo(() => getStartDateForRange(dateRange), [dateRange])
    const { data: dailySeriesData } = useFactorICDailySeries(selectedFactor, selectedHorizon, startDate)
    const displayHorizons = useMemo(() => {
        return (heatmapData?.horizons ?? []).filter(isValidFactorIcHorizon)
    }, [heatmapData?.horizons])
    const sortedFactorNames = useMemo(() => {
        return (heatmapData?.factors ?? [])
            .map(f => f.factor)
            .sort((a, b) => a.localeCompare(b))
    }, [heatmapData?.factors])
    const effectiveRankingFactor = rankingFactor ?? sortedFactorNames[0] ?? null
    const { data: rankingData } = useFactorStockRanking(
        rankingDate,
        20,
        rankingMode,
        rankingHorizon,
        rankingMode === 'single' ? effectiveRankingFactor : null,
        rankingMode === 'custom' ? comboLegs : undefined,
    )

    // Ranking date navigation
    const availableDates = useMemo(() => rankingData?.available_dates ?? [], [rankingData?.available_dates])
    const currentRankDate = rankingData?.date ?? null
    const currentDateIdx = currentRankDate ? availableDates.indexOf(currentRankDate) : -1
    const canGoPrev = currentDateIdx >= 0 && currentDateIdx < availableDates.length - 1
    const canGoNext = currentDateIdx > 0
    const goRankingPrev = useCallback(() => {
        if (canGoPrev) setRankingDate(availableDates[currentDateIdx + 1])
    }, [canGoPrev, availableDates, currentDateIdx])
    const goRankingNext = useCallback(() => {
        if (canGoNext) setRankingDate(availableDates[currentDateIdx - 1])
    }, [canGoNext, availableDates, currentDateIdx])

    // Group factors by category
    const categoryGroups = useMemo(() => {
        if (!heatmapData?.factors) return []
        return buildCategoryGroups(heatmapData.factors)
    }, [heatmapData])

    // Determine default open categories: top 3 by avg IC-IR (top 1 on mobile)
    const defaultOpenKeys = useMemo(() => {
        const count = isMobile ? 1 : 3
        return categoryGroups.slice(0, count).map(g => g.cat.key)
    }, [categoryGroups, isMobile])

    // Accordion open state — initialized via useEffect (proper pattern)
    const [openKeys, setOpenKeys] = useState<string[]>([])
    const [hasInitialized, setHasInitialized] = useState(false)

    useEffect(() => {
        if (!hasInitialized && defaultOpenKeys.length > 0) {
            setOpenKeys(defaultOpenKeys)
            setHasInitialized(true)
        }
    }, [hasInitialized, defaultOpenKeys])

    useEffect(() => {
        if (!displayHorizons.length) return
        if (!displayHorizons.includes(rankingHorizon)) setRankingHorizon(20)
        if (!displayHorizons.includes(selectedHorizon)) setSelectedHorizon(20)
    }, [displayHorizons, rankingHorizon, selectedHorizon])

    // When clicking a factor, also determine its best horizon
    const handleSelectFactor = useCallback((factorName: string) => {
        setSelectedFactor(factorName)
        const f = heatmapData?.factors.find(ff => ff.factor === factorName)
        if (f) setSelectedHorizon(getBestHorizon(f))
    }, [heatmapData?.factors])

    const stats = useMemo(() => {
        if (!heatmapData?.factors) return { active: 0, strong: 0, warning: 0, bestHorizon: '-' }
        const factors = heatmapData.factors
        const active = factors.length
        let strong = 0
        let warning = 0
        for (const f of factors) {
            const irs = Object.values(f.ic_ir_by_horizon).filter(v => v != null) as number[]
            if (irs.some(ir => Math.abs(ir) >= 0.1)) strong++
            const statuses = Object.values(f.status_by_horizon)
            if (statuses.some(s => s === 'WARNING' || s === 'DIRECTION_FLIP')) warning++
        }
        return { active, strong, warning, bestHorizon: 'P20' }
    }, [heatmapData])

    // Filtered groups based on activeCategory
    const visibleGroups = useMemo(() => {
        if (activeCategory === 'all') return categoryGroups
        return categoryGroups.filter(g => g.cat.key === activeCategory)
    }, [categoryGroups, activeCategory])

    if (isLoading) return <StatisticsLoading label={t('fic.loading', language)} />
    if (isError) return <StatisticsError error={error} />
    if (!heatmapData?.factors?.length) {
        return (
            <div className="flex h-full items-center justify-center text-xs text-[#888]">
                {t('fic.noData', language)}
            </div>
        )
    }

    return (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
            <SummaryStrip>
                <SummaryCell
                    label={t('fic.factorsActive', language)}
                    value={String(stats.active)}
                    tone="accent"
                    sub={`${stats.active} ${t('fic.totalFactors', language)}`}
                />
                <SummaryCell label={t('fic.factorsStrong', language)} value={String(stats.strong)} tone="positive" />
                <SummaryCell label={t('fic.factorsWarning', language)} value={String(stats.warning)} tone={stats.warning > 0 ? 'warning' : 'neutral'} />
                <SummaryCell label={t('fic.bestHorizon', language)} value={stats.bestHorizon} tone="accent" />
            </SummaryStrip>

            {/* Data Freshness Strip */}
            {(heatmapData.last_ic_date || heatmapData.last_ranking_date || heatmapData.computed_at) && (
                <div className="flex items-center gap-4 border-b border-[#2a2a2a] bg-[#0a0a0a] px-3 py-1.5 text-[10px] text-[#666] shrink-0">
                    {heatmapData.last_ic_date && (
                        <span>📊 IC {t('fic.dataUpTo', language)}: <span className="text-[#999]">{heatmapData.last_ic_date}</span></span>
                    )}
                    {heatmapData.last_ranking_date && (
                        <span>🏆 {t('fic.rankingLabel', language)}: <span className="text-[#999]">{heatmapData.last_ranking_date}</span></span>
                    )}
                    {heatmapData.computed_at && (
                        <span>🕐 {t('fic.computedAt', language)}: <span className="text-[#999]">{heatmapData.computed_at.slice(0, 16).replace('T', ' ')}</span></span>
                    )}
                </div>
            )}

            {/* Category Filter Chips */}
            <div className="flex items-center gap-1.5 overflow-x-auto border-b border-[#2a2a2a] bg-[#0d0d0d] px-3 py-2 shrink-0">
                <button
                    className={`fic-chip ${activeCategory === 'all' ? 'fic-chip--active' : ''}`}
                    onClick={() => setActiveCategory('all')}
                >
                    {t('fic.allCategories', language)}
                </button>
                {FACTOR_CATEGORIES.map(cat => (
                    <button
                        key={cat.key}
                        className={`fic-chip ${activeCategory === cat.key ? 'fic-chip--active' : ''}`}
                        onClick={() => setActiveCategory(cat.key)}
                    >
                        <span>{cat.icon}</span>
                        <span>{getCategoryLabel(cat, language)}</span>
                    </button>
                ))}
            </div>

            <div className="grid min-h-0 flex-1 grid-cols-1 xl:grid-cols-[minmax(0,1fr)_420px]">
                {/* Left Panel: Accordion Groups + Stock Ranking */}
                <div className="min-w-0 overflow-auto border-r border-[#2a2a2a]">
                    <Accordion.Root
                        type="multiple"
                        value={openKeys}
                        onValueChange={setOpenKeys}
                    >
                        {visibleGroups.map(({ cat, factors, avgIR, bestFactor }) => (
                            <CategoryAccordionItem
                                key={cat.key}
                                cat={cat}
                                factors={factors}
                                horizons={displayHorizons}
                                avgIR={avgIR}
                                bestFactor={bestFactor}
                                selectedFactor={selectedFactor}
                                onSelectFactor={handleSelectFactor}
                                language={language}
                            />
                        ))}
                    </Accordion.Root>

                    <div className="flex items-center gap-1.5 border-b border-[#2a2a2a] bg-[#0d0d0d] px-3 py-2">
                        {(['composite', 'single', 'custom'] as FactorRankingMode[]).map(mode => (
                            <button
                                key={mode}
                                className={`fic-chip ${rankingMode === mode ? 'fic-chip--active' : ''}`}
                                onClick={() => setRankingMode(mode)}
                            >
                                {t(`fic.rankMode.${mode}`, language)}
                            </button>
                        ))}
                    </div>

                    <div className="flex items-center gap-1.5 border-b border-[#2a2a2a] bg-[#0a0a0a] px-3 py-1.5">
                        <span className="mr-1 whitespace-nowrap text-[10px] font-semibold uppercase text-[#888]">{t('fic.horizon', language)}</span>
                        {displayHorizons.map(h => (
                            <button
                                key={h}
                                className={`fic-range-btn ${rankingHorizon === h ? 'fic-range-btn--active' : ''}`}
                                onClick={() => setRankingHorizon(h)}
                            >
                                P{h}
                            </button>
                        ))}
                    </div>

                    {rankingMode === 'single' && (
                        <div className="flex items-center gap-1.5 overflow-x-auto border-b border-[#2a2a2a] bg-[#0a0a0a] px-3 py-1.5">
                            {sortedFactorNames.map(factorName => (
                                <button
                                    key={factorName}
                                    className={`fic-range-btn ${effectiveRankingFactor === factorName ? 'fic-range-btn--active' : ''}`}
                                    onClick={() => setRankingFactor(factorName)}
                                >
                                    {factorName}
                                </button>
                            ))}
                        </div>
                    )}

                    {rankingMode === 'custom' && (
                        <div className="border-b border-[#2a2a2a] bg-[#0a0a0a] px-3 py-2">
                            <div className="flex flex-wrap items-center gap-2">
                                {comboLegs.map((leg, idx) => (
                                    <div key={`${leg.factor}-${idx}`} className="flex items-center gap-1">
                                        <select
                                            className="rounded border border-[#333] bg-[#151515] px-1 py-1 text-xs text-[#ddd]"
                                            value={leg.factor}
                                            onChange={event => {
                                                const next = [...comboLegs]
                                                next[idx] = { ...leg, factor: event.target.value }
                                                setComboLegs(next)
                                            }}
                                        >
                                            {sortedFactorNames.map(factorName => (
                                                <option key={factorName} value={factorName}>{factorName}</option>
                                            ))}
                                        </select>
                                        <input
                                            className="w-16 rounded border border-[#333] bg-[#151515] px-1 py-1 text-right text-xs text-[#ddd]"
                                            type="number"
                                            min="0"
                                            max="1"
                                            step="0.05"
                                            value={leg.weight}
                                            onChange={event => {
                                                const next = [...comboLegs]
                                                next[idx] = { ...leg, weight: Number(event.target.value) }
                                                setComboLegs(next)
                                            }}
                                        />
                                        <button
                                            className="fic-nav-btn"
                                            onClick={() => setComboLegs(comboLegs.filter((_, i) => i !== idx))}
                                        >
                                            x
                                        </button>
                                    </div>
                                ))}
                                <button
                                    className="fic-chip"
                                    onClick={() => setComboLegs([...comboLegs, { factor: sortedFactorNames[0] ?? 'CF150', weight: 0.1 }])}
                                >
                                    +
                                </button>
                            </div>
                        </div>
                    )}

                    <SectionTitle
                        title={t('fic.ranking', language)}
                        subtitle={t('fic.rankingSub', language)}
                        right={
                            <div className="flex items-center gap-1">
                                {rankingData?.warnings?.length ? (
                                    <span
                                        className="inline-flex h-[18px] items-center rounded border border-[#ff9800]/35 bg-[#ff9800]/12 px-1.5 text-[10px] font-semibold text-[#ff9800]"
                                        title={rankingData.warnings.join('\n')}
                                    >
                                        {t('fic.warnShort', language)} {rankingData.warnings.length}
                                    </span>
                                ) : null}
                                {rankingData?.excluded_factors?.length ? (
                                    <span
                                        className="inline-flex h-[18px] items-center rounded border border-[#ff3b30]/35 bg-[#ff3b30]/12 px-1.5 text-[10px] font-semibold text-[#ff3b30]"
                                        title={rankingData.excluded_factors.join(', ')}
                                    >
                                        {t('fic.excludedShort', language)} {rankingData.excluded_factors.length}
                                    </span>
                                ) : null}
                                <button
                                    className="fic-nav-btn"
                                    onClick={goRankingPrev}
                                    disabled={!canGoPrev}
                                    title={t('fic.prevDay', language)}
                                >
                                    <ChevronLeft className="h-3.5 w-3.5" />
                                </button>
                                <span className="text-[10px] font-mono text-[#d5c4ab] min-w-[72px] text-center">
                                    {currentRankDate ?? '—'}
                                </span>
                                <button
                                    className="fic-nav-btn"
                                    onClick={goRankingNext}
                                    disabled={!canGoNext}
                                    title={t('fic.nextDay', language)}
                                >
                                    <ChevronRight className="h-3.5 w-3.5" />
                                </button>
                            </div>
                        }
                    />
                    <StockRankingTable rows={rankingData?.rows || []} language={language} />
                </div>

                {/* Right Panel: IC Time-Series + Decay Curve */}
                <div className="overflow-auto bg-[#111111]">
                    {/* Daily IC Time-Series */}
                    <SectionTitle
                        title={`${t('fic.dailyIc', language)}${selectedFactor ? ` — ${selectedFactor} (P${selectedHorizon})` : ''}`}
                        subtitle={selectedFactor ? t('fic.dailyIcSub', language) : t('fic.clickFactor', language)}
                        right={
                            selectedFactor ? (
                                <div className="flex items-center gap-0.5">
                                    {DATE_RANGES.map(r => (
                                        <button
                                            key={r}
                                            className={`fic-range-btn ${dateRange === r ? 'fic-range-btn--active' : ''}`}
                                            onClick={() => setDateRange(r)}
                                        >
                                            {r}
                                        </button>
                                    ))}
                                </div>
                            ) : undefined
                        }
                    />
                    {selectedFactor && displayHorizons.length > 0 && (
                        <div className="flex items-center gap-1.5 px-3 py-1.5 border-b border-[#2a2a2a] bg-[#0a0a0a] overflow-x-auto shrink-0">
                            <span className="text-[10px] text-[#888] font-semibold uppercase mr-1 whitespace-nowrap">{t('fic.horizon', language)}:</span>
                            {displayHorizons.map(h => (
                                <button
                                    key={h}
                                    className={`fic-range-btn ${selectedHorizon === h ? 'fic-range-btn--active' : ''}`}
                                    onClick={() => setSelectedHorizon(h)}
                                >
                                    P{h}
                                </button>
                            ))}
                        </div>
                    )}
                    {dailySeriesData ? (
                        <DailyICChart data={dailySeriesData.data} language={language} />
                    ) : (
                        <div className="flex h-[300px] items-center justify-center text-xs text-[#888]">
                            {t('fic.clickFactor', language)}
                        </div>
                    )}

                    {/* Decay Curve */}
                    <SectionTitle
                        title={`${t('fic.decayCurve', language)}${selectedFactor ? ` — ${selectedFactor}` : ''}`}
                        subtitle={selectedFactor ? t('fic.decayCurveSub', language) : t('fic.clickFactor', language)}
                    />
                    {decayData ? (
                        <DecayCurveChart points={decayData.points} language={language} />
                    ) : (
                        <div className="flex h-[220px] items-center justify-center text-xs text-[#888]">
                            {t('fic.clickFactor', language)}
                        </div>
                    )}
                </div>
            </div>
        </div>
    )
}


// ---------------------------------------------------------------------------
// Category Accordion Item (Radix)
// ---------------------------------------------------------------------------

const CategoryAccordionItem = memo(function CategoryAccordionItem({
    cat,
    factors,
    horizons,
    avgIR,
    bestFactor,
    selectedFactor,
    onSelectFactor,
    language,
}: {
    cat: FactorCategory
    factors: FactorICHeatmapFactor[]
    horizons: number[]
    avgIR: number
    bestFactor: string
    selectedFactor: string | null
    onSelectFactor: (f: string) => void
    language: Language
}) {
    return (
        <Accordion.Item value={cat.key}>
            <Accordion.Trigger className="fic-accordion-header w-full">
                <span className="fic-cat-icon">{cat.icon}</span>
                <span className="fic-cat-name">{getCategoryLabel(cat, language)}</span>
                <span className="fic-cat-count">({factors.length})</span>
                <span className="fic-cat-metric" style={{ color: avgIR >= 0.1 ? '#00c853' : avgIR >= 0.05 ? '#ffb800' : '#888' }}>
                    {t('fic.icIrAvg', language)}: {avgIR.toFixed(3)}
                </span>
                <Badge tone="accent">{bestFactor}</Badge>
                <ChevronDown className="fic-chevron h-3.5 w-3.5" />
            </Accordion.Trigger>
            <Accordion.Content className="overflow-hidden">
                <ICHeatmapGroup
                    factors={factors}
                    horizons={horizons}
                    selectedFactor={selectedFactor}
                    onSelectFactor={onSelectFactor}
                    language={language}
                />
            </Accordion.Content>
        </Accordion.Item>
    )
})


// ---------------------------------------------------------------------------
// IC Heatmap Group (within an accordion)
// ---------------------------------------------------------------------------

const ICHeatmapGroup = memo(function ICHeatmapGroup({
    factors,
    horizons,
    selectedFactor,
    onSelectFactor,
    language,
}: {
    factors: FactorICHeatmapFactor[]
    horizons: number[]
    selectedFactor: string | null
    onSelectFactor: (f: string) => void
    language: Language
}) {
    return (
        <div className="overflow-auto">
            <table className="w-full border-collapse text-xs">
                <thead className="sticky top-0 z-10 bg-[#1a1c1c]">
                    <tr className="border-b border-[#2a2a2a] text-[#d5c4ab]">
                        <th className="px-2 py-1.5 text-left whitespace-nowrap">{t('fic.factor', language)}</th>
                        {horizons.map(h => (
                            <th key={h} className="px-1.5 py-1.5 text-center whitespace-nowrap">P{h}</th>
                        ))}
                        <th className="px-2 py-1.5 text-center whitespace-nowrap">{t('fic.icIr', language)}</th>
                        <th className="px-2 py-1.5 text-left whitespace-nowrap">{t('fic.status', language)}</th>
                    </tr>
                </thead>
                <tbody>
                    {factors.map(f => {
                        const maxIcIr = horizons.reduce((best, h) => {
                            const v = f.ic_ir_by_horizon[String(h)]
                            return (v != null && Math.abs(v) > Math.abs(best)) ? v : best
                        }, 0)
                        const bestH = horizons.find(h => f.ic_ir_by_horizon[String(h)] === maxIcIr) ?? 20
                        const maxStatus = f.status_by_horizon[String(bestH)]
                        const isFlip = maxStatus === 'DIRECTION_FLIP'

                        return (
                            <tr
                                key={f.factor}
                                onClick={() => onSelectFactor(f.factor)}
                                className={`cursor-pointer border-b border-[#1a1a1a] transition-colors hover:bg-[#1a1c1c] ${
                                    selectedFactor === f.factor ? 'bg-[#ffb800]/8' : ''
                                }`}
                            >
                                <td className="px-2 py-1 font-bold text-[#e2e2e2] whitespace-nowrap">{f.factor}</td>
                                {horizons.map(h => {
                                    const val = f.ic_by_horizon[String(h)]
                                    return (
                                        <td
                                            key={h}
                                            className="px-1 py-1 text-center font-mono"
                                            style={{ backgroundColor: icColor(val) }}
                                        >
                                            <span className="text-[10px]">{formatSmallDecimal(val, 3)}</span>
                                        </td>
                                    )
                                })}
                                <td className="px-2 py-1 text-center font-mono font-bold" style={{ color: maxIcIr >= 0 ? '#00c853' : '#ff3b30' }}>
                                    {formatSmallDecimal(maxIcIr, 3)}
                                </td>
                                <td className="px-2 py-1">
                                    {isFlip ? (
                                        <span className="fic-flip-warning" title={t('fic.flipWarning', language)}>
                                            <span className="fic-flip-icon">⚠️</span>
                                            <span className="text-[10px]">{t('fic.status.DIRECTION_FLIP.short', language)}</span>
                                        </span>
                                    ) : (
                                        <Badge tone={statusBadgeTone(maxStatus ?? null)}>{statusLabel(maxStatus, language)}</Badge>
                                    )}
                                </td>
                            </tr>
                        )
                    })}
                </tbody>
            </table>
        </div>
    )
})


// ---------------------------------------------------------------------------
// Daily IC Time-Series Chart
// ---------------------------------------------------------------------------

interface DailyICChartPoint {
    date: string
    rank_ic: number | null
    rolling_ir: number | null
}

const DailyICChart = memo(function DailyICChart({
    data,
    language,
}: {
    data: { dates: string[]; rank_ic: (number | null)[]; rolling_ic_ir_60d: (number | null)[] }
    language: Language
}) {
    const chartData = useMemo(() => {
        const points: DailyICChartPoint[] = []
        for (let i = 0; i < data.dates.length; i++) {
            points.push({
                date: data.dates[i],
                rank_ic: data.rank_ic[i],
                rolling_ir: data.rolling_ic_ir_60d[i],
            })
        }
        return points
    }, [data])

    // Detect regime-flip zones for background bands
    // A "flip zone" is consecutive points where rolling_ir < 0
    const flipZones = useMemo(() => {
        const zones: { start: string; end: string }[] = []
        let inFlipZone = false
        let zoneStart = ''
        for (const pt of chartData) {
            if (pt.rolling_ir != null && pt.rolling_ir < 0) {
                if (!inFlipZone) {
                    inFlipZone = true
                    zoneStart = pt.date
                }
            } else if (inFlipZone) {
                inFlipZone = false
                zones.push({ start: zoneStart, end: pt.date })
            }
        }
        if (inFlipZone && chartData.length > 0) {
            zones.push({ start: zoneStart, end: chartData[chartData.length - 1].date })
        }
        return zones
    }, [chartData])

    if (!chartData.length) {
        return <div className="flex h-[300px] items-center justify-center text-xs text-[#888]">{t('fic.noDailyData', language)}</div>
    }

    // Show tick every ~20% of the data
    const tickInterval = Math.max(1, Math.floor(chartData.length / 6))

    return (
        <div className="p-3">
            <ResponsiveContainer width="100%" height={300}>
                <ComposedChart data={chartData} margin={{ top: 5, right: 15, bottom: 0, left: 0 }}>
                    <XAxis
                        dataKey="date"
                        tick={{ fontSize: 9, fill: '#888' }}
                        axisLine={false}
                        tickLine={false}
                        interval={tickInterval}
                        tickFormatter={(d: string) => d.slice(5)} // MM-DD
                    />
                    <YAxis
                        yAxisId="ic"
                        tick={{ fontSize: 9, fill: '#d5c4ab' }}
                        axisLine={false}
                        tickLine={false}
                        domain={[-0.3, 0.3]}
                        tickFormatter={(v: number) => v.toFixed(2)}
                    />
                    <YAxis
                        yAxisId="ir"
                        orientation="right"
                        tick={{ fontSize: 9, fill: '#ff9800' }}
                        axisLine={false}
                        tickLine={false}
                        domain={[-0.5, 0.5]}
                        tickFormatter={(v: number) => v.toFixed(1)}
                    />
                    <RTooltip
                        contentStyle={{ backgroundColor: '#1a1c1c', border: '1px solid #2a2a2a', fontSize: 10 }}
                        labelStyle={{ color: '#d5c4ab' }}
                        formatter={((value: number | null, name: string) => {
                            if (value == null) return ['-', name]
                            const label = name === 'rank_ic' ? t('fic.rankIc', language) : t('fic.rollingIcIr', language)
                            return [value.toFixed(4), label]
                        }) as any}
                    />
                    <ReferenceLine yAxisId="ic" y={0} stroke="#2a2a2a" />
                    <ReferenceLine yAxisId="ir" y={0.1} stroke="#00c853" strokeDasharray="3 3" strokeOpacity={0.4} />
                    <ReferenceLine yAxisId="ir" y={-0.1} stroke="#ff3b30" strokeDasharray="3 3" strokeOpacity={0.4} />

                    {/* Regime flip zones — orange/brown background band */}
                    {flipZones.map((zone, i) => (
                        <ReferenceArea
                            key={i}
                            yAxisId="ic"
                            x1={zone.start}
                            x2={zone.end}
                            fill="#ff9800"
                            fillOpacity={0.06}
                            strokeOpacity={0}
                        />
                    ))}

                    {/* Daily IC area chart */}
                    <Area
                        yAxisId="ic"
                        type="monotone"
                        dataKey="rank_ic"
                        stroke="#4caf50"
                        strokeWidth={0.5}
                        fill="#4caf50"
                        fillOpacity={0.08}
                        dot={false}
                        activeDot={{ r: 2, fill: '#ffb800' }}
                    />

                    {/* Rolling 60d IC-IR line */}
                    <Line
                        yAxisId="ir"
                        type="monotone"
                        dataKey="rolling_ir"
                        stroke="#ff9800"
                        strokeWidth={1.5}
                        dot={false}
                        activeDot={{ r: 3, fill: '#ff9800' }}
                    />
                </ComposedChart>
            </ResponsiveContainer>
        </div>
    )
})


// ---------------------------------------------------------------------------
// Decay Curve Chart
// ---------------------------------------------------------------------------

const DecayCurveChart = memo(function DecayCurveChart({ points, language }: { points: FactorICDecayPoint[]; language: Language }) {
    const chartData = useMemo(() =>
        points.map(p => ({
            lag: `P${p.lag}`,
            rank_ic: p.rank_ic_mean ?? 0,
        })),
    [points])

    if (!chartData.length) {
        return <div className="flex h-[220px] items-center justify-center text-xs text-[#888]">{t('fic.noDecayData', language)}</div>
    }

    return (
        <div className="p-3">
            <ResponsiveContainer width="100%" height={220}>
                <ComposedChart data={chartData} margin={{ top: 5, right: 15, bottom: 0, left: 0 }}>
                    <XAxis dataKey="lag" tick={{ fontSize: 10, fill: '#d5c4ab' }} axisLine={false} tickLine={false} />
                    <YAxis tick={{ fontSize: 10, fill: '#d5c4ab' }} axisLine={false} tickLine={false} />
                    <RTooltip contentStyle={{ backgroundColor: '#1a1c1c', border: '1px solid #2a2a2a', fontSize: 10 }} />
                    <ReferenceLine y={0} stroke="#2a2a2a" />
                    <Bar dataKey="rank_ic" name={t('fic.rankIc', language)} radius={[3, 3, 0, 0]}>
                        {chartData.map((entry, index) => (
                            <Cell key={index} fill={entry.rank_ic >= 0 ? '#00c853' : '#ff3b30'} fillOpacity={0.7} />
                        ))}
                    </Bar>
                    <Line dataKey="rank_ic" stroke="#ffb800" dot={{ fill: '#ffb800', r: 3 }} strokeWidth={2} />
                </ComposedChart>
            </ResponsiveContainer>
        </div>
    )
})


// ---------------------------------------------------------------------------
// Stock Ranking Table
// ---------------------------------------------------------------------------

const StockRankingTable = memo(function StockRankingTable({ rows, language }: { rows: FactorStockRankRow[]; language: Language }) {
    if (!rows.length) {
        return <div className="flex h-[200px] items-center justify-center text-xs text-[#888]">{t('fic.noRankingData', language)}</div>
    }

    const mobileRows = rows.map(row => {
        const score = row.ic_score ?? 0
        const direction = score > 0 ? '↑' : score < 0 ? '↓' : '→'
        const tone = score > 0 ? 'positive' : score < 0 ? 'negative' : 'neutral'
        return {
            id: row.symbol,
            title: `#${row.rank} ${row.symbol}`,
            subtitle: `${t('fic.topFactors', language)}: ${(row.top_factors || '').split('|').slice(0, 3).join(' · ') || '-'}`,
            primaryMetric: `${direction} ${formatSmallDecimal(row.ic_score, 4)}`,
            secondaryMetric: `Q${row.quintile}`,
            tone,
        } as const
    })

    return (
        <>
        <MobileRankingList rows={mobileRows} />
        <div className="hidden overflow-auto md:block">
            <table className="w-full border-collapse text-xs">
                <thead className="sticky top-0 z-10 bg-[#1a1c1c]">
                    <tr className="border-b border-[#2a2a2a] text-[#d5c4ab]">
                        <th className="px-2 py-1.5 text-right">{t('fic.rank', language)}</th>
                        <th className="px-2 py-1.5 text-left">{t('fic.symbol', language)}</th>
                        <th className="px-2 py-1.5 text-right">{t('fic.score', language)}</th>
                        <th className="px-2 py-1.5 text-center">{t('fic.quintile', language)}</th>
                        <th className="px-2 py-1.5 text-left">{t('fic.topFactors', language)}</th>
                    </tr>
                </thead>
                <tbody>
                    {rows.map(row => {
                        const quintileColor = row.quintile === 5 ? '#1b5e20' :
                                             row.quintile === 4 ? '#2e7d32' :
                                             row.quintile === 3 ? '#444' :
                                             row.quintile === 2 ? '#c62828' : '#b71c1c'
                        return (
                            <tr key={row.symbol} className="border-b border-[#1a1a1a] hover:bg-[#1a1c1c]">
                                <td className="px-2 py-1 text-right font-mono text-[#888]">{row.rank}</td>
                                <td className="px-2 py-1 font-bold text-[#e2e2e2]">{row.symbol}</td>
                                <td className="px-2 py-1 text-right font-mono" style={{ color: (row.ic_score ?? 0) >= 0 ? '#00c853' : '#ff3b30' }}>
                                    {formatSmallDecimal(row.ic_score, 4)}
                                </td>
                                <td className="px-2 py-1 text-center">
                                    <span
                                        className="inline-block rounded px-1.5 py-0.5 text-[10px] font-bold"
                                        style={{ backgroundColor: quintileColor, color: '#fff' }}
                                    >
                                        Q{row.quintile}
                                    </span>
                                </td>
                                <td className="px-2 py-1 text-[10px] text-[#888] font-mono">
                                    {(row.top_factors || '').split('|').slice(0, 3).join(' · ')}
                                </td>
                            </tr>
                        )
                    })}
                </tbody>
            </table>
        </div>
        </>
    )
})
