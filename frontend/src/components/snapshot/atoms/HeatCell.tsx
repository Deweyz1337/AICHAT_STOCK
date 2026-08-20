type HeatMode = 'positive' | 'pmi' | 'inverse' | 'inverse_cpi_yoy' | 'inverse_rate' | 'inverse_fx_mom'
type HeatFormat = 'pct_point' | 'number' | 'usd_bn' | 'vnd'

interface HeatCellProps {
    value: number | null
    mode: HeatMode
    format: HeatFormat
    classValue?: number | null
}

function heatClass(value: number | null, mode: HeatMode): string {
    if (value == null) return 'bg-[#1a1c1c] text-[#777]'
    const v = value
    if (mode === 'pmi') {
        if (v >= 52) return 'bg-[#123d2a] text-[#7ef0aa]'
        if (v >= 50) return 'bg-[#24351f] text-[#d6e88a]'
        if (v >= 48) return 'bg-[#3a3018] text-[#ffd37a]'
        return 'bg-[#3b1d1d] text-[#ff9a9a]'
    }
    const inverse = mode === 'inverse' || mode === 'inverse_cpi_yoy' || mode === 'inverse_rate' || mode === 'inverse_fx_mom'
    const score = inverse ? -v : v
    if (score >= 0.05) return 'bg-[#123d2a] text-[#7ef0aa]'
    if (score >= 0.01) return 'bg-[#24351f] text-[#d6e88a]'
    if (score > -0.01) return 'bg-[#252525] text-[#d5c4ab]'
    if (score > -0.05) return 'bg-[#3a3018] text-[#ffd37a]'
    return 'bg-[#3b1d1d] text-[#ff9a9a]'
}

function formatValue(value: number | null, format: HeatFormat): string {
    if (value == null) return '-'
    if (format === 'pct_point') return `${(value * 100).toFixed(1)}%`
    if (format === 'usd_bn') return `$${(value / 1e9).toFixed(1)}B`
    if (format === 'vnd') return value.toLocaleString('en-US', { maximumFractionDigits: 0 })
    return value.toFixed(1)
}

export function HeatCell({ value, mode, format, classValue }: HeatCellProps) {
    return (
        <td className={`px-2 py-1 text-right tabular-nums ${heatClass(classValue ?? value, mode)}`}>
            {formatValue(value, format)}
        </td>
    )
}
