interface RangeBarProps {
    current: number | null
    min: number | null
    max: number | null
    digits?: number
    label?: string
    tone?: 'default' | 'green' | 'red'
}

export function RangeBar({ current, min, max, digits = 1, label, tone = 'default' }: RangeBarProps) {
    if (current == null || min == null || max == null || max <= min) {
        return <span className="text-[#777]">—</span>
    }

    const pct = Math.max(0, Math.min(100, ((current - min) / (max - min)) * 100))
    const toneColors = {
        default: { bg: 'from-[#2a3a4a] to-[#3a4a5a]', pin: '#ffb800' },
        green: { bg: 'from-[#1a3a2a] to-[#2a5a3a]', pin: '#4ade80' },
        red: { bg: 'from-[#3a1a1a] to-[#5a2a2a]', pin: '#f87171' },
    }
    const colors = toneColors[tone]

    return (
        <div className="flex flex-col gap-0.5" title={label}>
            <div className="flex justify-between text-[9px] text-[#888]">
                <span>{min.toFixed(digits)}</span>
                <span className="font-medium text-[#e2e2e2]">{current.toFixed(digits)}</span>
                <span>{max.toFixed(digits)}</span>
            </div>
            <div className={`relative h-2 rounded-full bg-gradient-to-r ${colors.bg}`}>
                <div
                    className="absolute top-1/2 -translate-y-1/2 w-2.5 h-2.5 rounded-full shadow-sm transition-all duration-300"
                    style={{
                        left: `calc(${pct}% - 5px)`,
                        backgroundColor: colors.pin,
                        boxShadow: `0 0 4px ${colors.pin}66`,
                    }}
                />
            </div>
        </div>
    )
}
