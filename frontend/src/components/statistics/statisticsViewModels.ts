import type { BigOrderSummaryItem, FlowBar, ScannerRow } from '../../lib/api/statisticsMicrostructure'
import type { ConfluenceItem, MoneyFlowOverviewResponse, TopForeignItem, TopProprietaryItem } from '../../lib/api/statisticsMoneyflow'
import type { ContractInfo } from '../../lib/api/statisticsDerivatives'
import type { Tone } from './StatisticsCommon'
import { clamp } from './StatisticsCommon'

export interface ViewTag {
    label: string
    labelKey?: string
    tone?: Tone
}

export interface MicrostructureViewRow {
    symbol: string
    raw: ScannerRow
    score: number
    ofiPercentile: number
    vpinRisk: 'low' | 'medium' | 'high'
    flowTone: Tone
    tags: ViewTag[]
}

export type VpinRisk = 'low' | 'medium' | 'high'

export interface IntradayPoint {
    time: string
    vwap: number | null
    ofi: number
    cumOfi: number
    buyVol: number
    sellVol: number
    bsRatio: number | null
    whale: number
    vpin: number | null
    kyle: number | null
    vpinRisk: VpinRisk
}

/** Maps a VPIN value to a discrete risk band — shared with the scanner row builder. */
export function vpinRiskOf(vpin: number | null | undefined): VpinRisk {
    if (vpin && vpin >= 0.7) return 'high'
    if (vpin && vpin >= 0.5) return 'medium'
    return 'low'
}

export interface MoneyFlowViewRow {
    symbol: string
    foreignNet: number | null
    proprietaryValue: number | null
    proprietaryDirection: number
    pctChange: number | null
    totalValue: number | null
    confluence: ConfluenceItem | null
    score: number
    tags: ViewTag[]
}

export interface DerivativeViewRow {
    contractCode: string
    raw: ContractInfo
    score: number
    tags: ViewTag[]
}

export function buildMicrostructureRows(rows: ScannerRow[] = []): MicrostructureViewRow[] {
    const maxAbsOfi = rows.reduce((max, row) => Math.max(max, Math.abs(row.ofi || 0)), 0)

    return rows.map((row) => {
        const ofiPercentile = maxAbsOfi > 0 ? Math.round(Math.abs(row.ofi || 0) / maxAbsOfi * 100) : 0
        const flowDirection = row.ofi && row.ofi > 0 ? 1 : row.ofi && row.ofi < 0 ? -1 : 0
        let score = 50 + flowDirection * Math.min(18, ofiPercentile * 0.18)
        const tags: ViewTag[] = []

        if (row.flow_bias === 'strong_buy') {
            score += 20
            tags.push({ label: 'Strong flow +', labelKey: 'ms.tag.strongFlowPositive', tone: 'positive' })
        } else if (row.flow_bias === 'buy') {
            score += 12
            tags.push({ label: 'Flow +', labelKey: 'ms.tag.flowPositive', tone: 'positive' })
        } else if (row.flow_bias === 'strong_sell') {
            score -= 20
            tags.push({ label: 'Strong flow -', labelKey: 'ms.tag.strongFlowNegative', tone: 'negative' })
        } else if (row.flow_bias === 'sell') {
            score -= 12
            tags.push({ label: 'Flow -', labelKey: 'ms.tag.flowNegative', tone: 'negative' })
        }

        if (row.whale_bias === 'accumulation') {
            score += 12
            tags.push({ label: 'Large orders +', labelKey: 'ms.tag.largeOrdersPositive', tone: 'positive' })
        } else if (row.whale_bias === 'distribution') {
            score -= 12
            tags.push({ label: 'Large orders -', labelKey: 'ms.tag.largeOrdersNegative', tone: 'negative' })
        }

        const vpinRisk: MicrostructureViewRow['vpinRisk'] = vpinRiskOf(row.vpin)
        if (vpinRisk === 'high') {
            score -= 8
            tags.push({ label: 'High VPIN', labelKey: 'ms.tag.highVpin', tone: 'warning' })
        } else if (vpinRisk === 'medium') {
            tags.push({ label: 'VPIN watch', labelKey: 'ms.tag.vpinWatch', tone: 'warning' })
        }

        if (row.liquidity_regime === 'imbalanced' || row.liquidity_regime === 'volatile') {
            score -= 5
            tags.push({
                label: row.liquidity_regime,
                labelKey: row.liquidity_regime === 'imbalanced' ? 'ms.tag.imbalanced' : 'ms.tag.volatile',
                tone: 'warning',
            })
        }

        if (ofiPercentile >= 80) {
            tags.push({ label: 'OFI extreme', labelKey: 'ms.tag.ofiExtreme', tone: flowDirection >= 0 ? 'positive' : 'negative' })
        }

        const flowTone: Tone = score >= 55 ? 'positive' : score <= 45 ? 'negative' : 'neutral'

        return {
            symbol: row.symbol,
            raw: row,
            score: clamp(score),
            ofiPercentile,
            vpinRisk,
            flowTone,
            tags,
        }
    }).sort((a, b) => Math.abs(b.score - 50) - Math.abs(a.score - 50))
}

/**
 * Formats a bar timestamp to "HH:MM" in Vietnam session time (UTC+7, no DST).
 *
 * Backend serializes `bar_start` via datetime.isoformat(), which yields either:
 *   - a naive string ("2026-06-02T09:15:00") already in session-local time, or
 *   - a tz-aware string ("2026-06-02T02:15:00+00:00" / "...Z") in UTC.
 * Naive strings are sliced as-is; tz-aware strings are shifted to UTC+7 so the
 * displayed time matches the actual trading session rather than the raw UTC clock.
 */
export function formatBarTime(value: string | null | undefined): string {
    if (!value) return ''
    const normalized = value.includes('T') ? value : value.replace(' ', 'T')
    const hasTimezone = /(?:Z|[+-]\d{2}:\d{2})$/.test(normalized)
    if (hasTimezone) {
        const ms = Date.parse(normalized)
        if (!Number.isNaN(ms)) {
            // UTC+7 has no daylight saving, so a fixed offset is exact.
            const vn = new Date(ms + 7 * 60 * 60 * 1000)
            const hh = String(vn.getUTCHours()).padStart(2, '0')
            const mm = String(vn.getUTCMinutes()).padStart(2, '0')
            return `${hh}:${mm}`
        }
    }
    return normalized.split('T')[1]?.slice(0, 5) || normalized.slice(0, 5)
}

/**
 * Builds the synced intraday timeseries for a single symbol from flow bars.
 * Sell volume is returned negative so buy/sell can stack around a zero baseline,
 * and OFI is accumulated into `cumOfi` to show net pressure building through the session.
 */
export function buildIntradaySeries(bars: FlowBar[] = []): IntradayPoint[] {
    let cumOfi = 0
    return bars.map((bar) => {
        const ofi = bar.ofi || 0
        cumOfi += ofi
        return {
            time: formatBarTime(bar.bar_start),
            vwap: bar.vwap,
            ofi,
            cumOfi,
            buyVol: bar.buy_vol || 0,
            sellVol: -(bar.sell_vol || 0),
            bsRatio: bar.buy_sell_ratio,
            whale: bar.whale_score || 0,
            vpin: bar.vpin,
            kyle: bar.kyle_lambda,
            vpinRisk: vpinRiskOf(bar.vpin),
        }
    })
}

export function buildBigOrderNet(summary: BigOrderSummaryItem[] = []): number {
    return summary.reduce((net, item) => {
        const value = item.total_value || 0
        if (item.side === 'b') return net + value
        if (item.side === 's') return net - value
        return net
    }, 0)
}

export function buildMoneyFlowRows(data: MoneyFlowOverviewResponse | undefined): MoneyFlowViewRow[] {
    if (!data) return []
    const map = new Map<string, MoneyFlowViewRow>()

    function ensure(symbol: string): MoneyFlowViewRow {
        const existing = map.get(symbol)
        if (existing) return existing
        const next: MoneyFlowViewRow = {
            symbol,
            foreignNet: null,
            proprietaryValue: null,
            proprietaryDirection: 0,
            pctChange: null,
            totalValue: null,
            confluence: null,
            score: 50,
            tags: [],
        }
        map.set(symbol, next)
        return next
    }

    function applyForeign(item: TopForeignItem) {
        const row = ensure(item.symbol)
        row.foreignNet = item.net
        row.pctChange = item.pct_change
        row.totalValue = item.total_value
        if ((item.net || 0) > 0) row.tags.push({ label: 'Foreign buy', tone: 'positive' })
        if ((item.net || 0) < 0) row.tags.push({ label: 'Foreign sell', tone: 'negative' })
    }

    data.top_foreign_buy?.forEach(applyForeign)
    data.top_foreign_sell?.forEach(applyForeign)

    function applyProprietary(item: TopProprietaryItem, direction: number) {
        const row = ensure(item.symbol)
        row.proprietaryValue = item.value
        row.proprietaryDirection = direction
        row.tags.push({ label: direction > 0 ? 'Prop buy' : 'Prop sell', tone: direction > 0 ? 'positive' : 'negative' })
    }

    data.top_proprietary_buy?.forEach((item) => applyProprietary(item, 1))
    data.top_proprietary_sell?.forEach((item) => applyProprietary(item, -1))

    data.confluence?.forEach((item) => {
        const row = ensure(item.symbol)
        row.confluence = item
        row.foreignNet = row.foreignNet ?? item.foreign_net
        row.pctChange = row.pctChange ?? item.pct_change
        if (item.whale_direction > 0) row.tags.push({ label: 'Large orders +', tone: 'positive' })
        if (item.whale_direction < 0) row.tags.push({ label: 'Large orders -', tone: 'negative' })
        row.tags.push({
            label: `Confluence ${item.confluence_count > 0 ? '+' : ''}${item.confluence_count}`,
            tone: item.confluence_count > 0 ? 'positive' : 'negative',
        })
    })

    return Array.from(map.values()).map((row) => {
        let score = 50
        if ((row.foreignNet || 0) > 0) score += 12
        if ((row.foreignNet || 0) < 0) score -= 12
        score += row.proprietaryDirection * 10
        if (row.confluence) {
            score += row.confluence.confluence_count * 10
        }
        return {
            ...row,
            score: clamp(score),
            tags: dedupeTags(row.tags),
        }
    }).sort((a, b) => Math.abs(b.score - 50) - Math.abs(a.score - 50))
}

export function buildDerivativeRows(contracts: ContractInfo[] = []): DerivativeViewRow[] {
    return contracts.map((contract) => {
        let score = 50
        const tags: ViewTag[] = []
        if ((contract.change || 0) > 0) {
            score += 10
            tags.push({ label: 'Price +', tone: 'positive' })
        }
        if ((contract.change || 0) < 0) {
            score -= 10
            tags.push({ label: 'Price -', tone: 'negative' })
        }
        if ((contract.foreign_net || 0) > 0) {
            score += 10
            tags.push({ label: 'Foreign long', tone: 'positive' })
        }
        if ((contract.foreign_net || 0) < 0) {
            score -= 10
            tags.push({ label: 'Foreign short', tone: 'negative' })
        }
        if ((contract.open_interest || 0) > 0) {
            tags.push({ label: 'OI active', tone: 'accent' })
        }
        return {
            contractCode: contract.contract_code,
            raw: contract,
            score: clamp(score),
            tags,
        }
    })
}

function dedupeTags(tags: ViewTag[]): ViewTag[] {
    const seen = new Set<string>()
    return tags.filter((tag) => {
        if (seen.has(tag.label)) return false
        seen.add(tag.label)
        return true
    })
}
