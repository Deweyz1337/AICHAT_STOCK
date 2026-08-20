import type { ReactNode } from 'react'
import { AlertTriangle } from 'lucide-react'
import { getLanguageLocale, type Language } from '../../lib/store/languageStore'
import { useCurrencyStore, CURRENCIES } from '../../lib/store/currencyStore'
import type { Currency } from '../../lib/api/currency'

export type Tone = 'positive' | 'negative' | 'warning' | 'neutral' | 'accent'

const toneText: Record<Tone, string> = {
    positive: 'text-[#00c853]',
    negative: 'text-[#ff3b30]',
    warning: 'text-[#ff9800]',
    neutral: 'text-[#d5c4ab]',
    accent: 'text-[#ffb800]',
}

const toneBg: Record<Tone, string> = {
    positive: 'bg-[#00c853]/12 border-[#00c853]/35',
    negative: 'bg-[#ff3b30]/12 border-[#ff3b30]/35',
    warning: 'bg-[#ff9800]/12 border-[#ff9800]/35',
    neutral: 'bg-[#1a1c1c] border-[#2a2a2a]',
    accent: 'bg-[#ffb800]/12 border-[#ffb800]/35',
}

export function toneForNumber(value: number | null | undefined): Tone {
    if (value === null || value === undefined || value === 0) return 'neutral'
    return value > 0 ? 'positive' : 'negative'
}

export function clamp(value: number, min = 0, max = 100): number {
    return Math.max(min, Math.min(max, value))
}

export function formatNumber(value: number | null | undefined, language: Language, digits = 0): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '-'
    return value.toLocaleString(getLanguageLocale(language), {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
    })
}

export function formatSignedNumber(value: number | null | undefined, language: Language, digits = 0): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '-'
    const prefix = value > 0 ? '+' : ''
    return `${prefix}${formatNumber(value, language, digits)}`
}

/**
 * Formats small-magnitude coefficients (e.g. Kyle's lambda) so tiny values stay
 * visible instead of rounding to "0.0000". Keeps `sig` significant figures for
 * sub-unit values while capping decimals at `maxDigits`; values >= 1 fall back
 * to the standard fixed-decimal formatter.
 */
export function formatSmallDecimal(value: number | null | undefined, language: Language, sig = 3, maxDigits = 8): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '-'
    const abs = Math.abs(value)
    if (abs === 0) return formatNumber(0, language, 2)
    if (abs >= 1) return formatNumber(value, language, 2)
    // First significant digit sits at 10^magnitude (magnitude is negative here).
    const magnitude = Math.floor(Math.log10(abs))
    const digits = Math.min(maxDigits, Math.max(sig, -magnitude + sig - 1))
    return formatNumber(value, language, digits)
}

export function formatPercent(value: number | null | undefined, language: Language, digits = 2): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '-'
    return `${formatSignedNumber(value, language, digits)}%`
}

/**
 * Compact formatting for plain counts (share volume, OFI) — NOT money, so no
 * currency symbol or conversion. Language-aware suffix (K / tr / 万...).
 * Uses the absolute value for scale selection so negatives format correctly.
 */
export function formatCompactNumber(value: number | null | undefined, language: Language, signed = false): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '-'
    const abs = Math.abs(value)
    let divisor = 1
    let suffix = ''
    let digits = 0
    if (language === 'cn' || language === 'tw') {
        const yi = language === 'tw' ? '億' : '亿'
        const wan = language === 'tw' ? '萬' : '万'
        if (abs >= 1e8) { divisor = 1e8; suffix = yi; digits = 2 }
        else if (abs >= 1e4) { divisor = 1e4; suffix = wan; digits = 1 }
    } else if (language === 'vi') {
        if (abs >= 1e9) { divisor = 1e9; suffix = ' tỷ'; digits = 2 }
        else if (abs >= 1e6) { divisor = 1e6; suffix = ' tr'; digits = 1 }
        else if (abs >= 1e3) { divisor = 1e3; suffix = 'K'; digits = 1 }
    } else {
        if (abs >= 1e9) { divisor = 1e9; suffix = 'B'; digits = 2 }
        else if (abs >= 1e6) { divisor = 1e6; suffix = 'M'; digits = 2 }
        else if (abs >= 1e3) { divisor = 1e3; suffix = 'K'; digits = 1 }
    }
    const scaled = value / divisor
    const rendered = signed ? formatSignedNumber(scaled, language, digits) : formatNumber(scaled, language, digits)
    return `${rendered}${suffix}`
}



export function formatBillion(value: number | null | undefined, language: Language, signed = false): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '-'
    const { currency, convert } = useCurrencyStore.getState()
    const converted = convert(value)
    const { divisor, suffix, digits } = getCompactUnit(converted, currency, language, 'billion')
    const scaled = converted / divisor
    const rendered = signed ? formatSignedNumber(scaled, language, digits) : formatNumber(scaled, language, digits)
    const prefix = currency !== 'VND' ? CURRENCIES[currency].symbol : ''
    return `${prefix}${rendered}${suffix}`
}

export function formatMillion(value: number | null | undefined, language: Language, signed = false): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '-'
    const { currency, convert } = useCurrencyStore.getState()
    const converted = convert(value)
    const { divisor, suffix, digits } = getCompactUnit(converted, currency, language, 'million')
    const scaled = converted / divisor
    const rendered = signed ? formatSignedNumber(scaled, language, digits) : formatNumber(scaled, language, digits)
    const prefix = currency !== 'VND' ? CURRENCIES[currency].symbol : ''
    return `${prefix}${rendered}${suffix}`
}

/**
 * Returns the compact unit (divisor, suffix, digits) based on:
 * - currency: determines the numeric scale (VND is large, USD is small)
 * - language: determines the suffix label
 * - hint: 'billion' or 'million' — which scale tier the caller prefers
 *
 * For VND: uses tỷ (10⁹) / 亿 (10⁸) / B (10⁹) based on language
 * For USD/RMB/TWD: uses auto-scale based on absolute value size
 */
function getCompactUnit(
    absValue: number,
    currency: Currency,
    language: Language,
    hint: 'billion' | 'million',
): { divisor: number; suffix: string; digits: number } {
    const abs = Math.abs(absValue)

    if (currency === 'VND') {
        // VND scale: large numbers, use language-specific suffix
        if (hint === 'million') {
            return getVndMillionUnit(language)
        }
        return getVndBillionUnit(language)
    }

    // Foreign currencies — auto-scale, language-aware suffix
    if (language === 'cn' || language === 'tw') {
        // Chinese number system: 万 (10⁴), 亿 (10⁸)
        const yi = language === 'tw' ? '億' : '亿'
        const wan = language === 'tw' ? '萬' : '万'
        if (abs >= 1e8) return { divisor: 1e8, suffix: yi, digits: 2 }
        if (abs >= 1e4) return { divisor: 1e4, suffix: wan, digits: 1 }
        return { divisor: 1, suffix: '', digits: 0 }
    }
    if (language === 'vi') {
        if (abs >= 1e9) return { divisor: 1e9, suffix: ' tỷ', digits: 2 }
        if (abs >= 1e6) return { divisor: 1e6, suffix: ' tr', digits: 1 }
        if (abs >= 1e3) return { divisor: 1e3, suffix: 'K', digits: 1 }
        return { divisor: 1, suffix: '', digits: 0 }
    }
    // English (default)
    if (abs >= 1e9) return { divisor: 1e9, suffix: 'B', digits: 2 }
    if (abs >= 1e6) return { divisor: 1e6, suffix: 'M', digits: 2 }
    if (abs >= 1e3) return { divisor: 1e3, suffix: 'K', digits: 1 }
    return { divisor: 1, suffix: '', digits: 0 }
}

/** VND billion-tier suffix by language */
function getVndBillionUnit(language: Language): { divisor: number; suffix: string; digits: number } {
    switch (language) {
        case 'en': return { divisor: 1e9, suffix: 'B', digits: 1 }
        case 'cn': return { divisor: 1e8, suffix: '亿', digits: 1 }
        case 'tw': return { divisor: 1e8, suffix: '億', digits: 1 }
        case 'vi':
        default:   return { divisor: 1e9, suffix: ' tỷ', digits: 1 }
    }
}

/** VND million-tier suffix by language */
function getVndMillionUnit(language: Language): { divisor: number; suffix: string; digits: number } {
    switch (language) {
        case 'en': return { divisor: 1e6, suffix: 'M', digits: 1 }
        case 'cn': return { divisor: 1e4, suffix: '万', digits: 0 }
        case 'tw': return { divisor: 1e4, suffix: '萬', digits: 0 }
        case 'vi':
        default:   return { divisor: 1e6, suffix: ' tr', digits: 1 }
    }
}

export function scoreTone(score: number): Tone {
    if (score >= 65) return 'positive'
    if (score <= 35) return 'negative'
    if (score >= 58 || score <= 42) return 'warning'
    return 'neutral'
}

export function StatisticsLoading({ label = 'Loading data...' }: { label?: string }) {
    return (
        <div className="flex flex-col items-center justify-center h-48 gap-3">
            <div className="animate-spin h-6 w-6 border-2 border-[#ffb800] border-t-transparent rounded-full" />
            <p className="text-xs text-[#d5c4ab]">{label}</p>
        </div>
    )
}

export function StatisticsError({ error, fallback = 'Unable to load data' }: { error: unknown; fallback?: string }) {
    return (
        <div className="flex flex-col items-center justify-center h-48">
            <AlertTriangle className="w-8 h-8 text-red-500 mb-2" />
            <p className="text-xs text-red-400">{error instanceof Error ? error.message : fallback}</p>
        </div>
    )
}

export function SummaryStrip({ children }: { children: ReactNode }) {
    return (
        <div className="grid grid-cols-2 xl:grid-cols-4 border-b border-[#2a2a2a] bg-[#111111] shrink-0">
            {children}
        </div>
    )
}

export function SummaryCell({
    label,
    value,
    sub,
    tone = 'neutral',
}: {
    label: string
    value: ReactNode
    sub?: ReactNode
    tone?: Tone
}) {
    return (
        <div className="min-h-[58px] border-r border-b xl:border-b-0 border-[#2a2a2a] px-3 py-2">
            <div className="text-[10px] uppercase text-[#888]">{label}</div>
            <div className={`mt-1 text-base font-bold font-mono ${toneText[tone]}`}>{value}</div>
            {sub !== undefined && <div className="mt-0.5 text-[10px] text-[#d5c4ab] truncate">{sub}</div>}
        </div>
    )
}

export function SectionTitle({
    title,
    subtitle,
    right,
}: {
    title: string
    subtitle?: string
    right?: ReactNode
}) {
    return (
        <div className="flex items-center gap-3 px-3 py-2 bg-[#111111] border-b border-[#2a2a2a]">
            <div className="min-w-0">
                <div className="text-xs font-semibold text-[#ffb800]">{title}</div>
                {subtitle && <div className="text-[10px] text-[#888] mt-0.5 truncate">{subtitle}</div>}
            </div>
            {right && <div className="ml-auto shrink-0">{right}</div>}
        </div>
    )
}

export function Badge({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) {
    return (
        <span className={`inline-flex items-center h-[18px] px-1.5 border rounded text-[10px] font-semibold ${toneBg[tone]} ${toneText[tone]}`}>
            {children}
        </span>
    )
}

export function TagList({ tags, max = 3 }: { tags: { label: string; tone?: Tone }[]; max?: number }) {
    if (!tags.length) return <span className="text-[#666]">-</span>
    return (
        <div className="flex items-center gap-1 overflow-hidden">
            {tags.slice(0, max).map((tag) => (
                <Badge key={tag.label} tone={tag.tone || 'neutral'}>{tag.label}</Badge>
            ))}
            {tags.length > max && <span className="text-[10px] text-[#888]">+{tags.length - max}</span>}
        </div>
    )
}

export function ScoreBar({ score }: { score: number }) {
    const tone = scoreTone(score)
    const fill = tone === 'positive' ? '#00c853' : tone === 'negative' ? '#ff3b30' : tone === 'warning' ? '#ff9800' : '#888'
    return (
        <div className="flex items-center gap-2">
            <span className={`w-8 text-right font-mono font-bold ${toneText[tone]}`}>{Math.round(score)}</span>
            <div className="h-[4px] w-16 bg-[#2a2a2a] overflow-hidden">
                <div className="h-full" style={{ width: `${clamp(score)}%`, backgroundColor: fill }} />
            </div>
        </div>
    )
}

export function DetailPanel({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
    return (
        <div className="border-l border-[#2a2a2a] bg-[#0d0d0d] min-w-0">
            <SectionTitle title={title} subtitle={subtitle} />
            <div className="p-3">{children}</div>
        </div>
    )
}
