interface KpiCardProps {
    label: string
    value: string | number | null
    hint?: string
    tone?: 'default' | 'green' | 'red'
}

export function KpiCard({ label, value, hint, tone = 'default' }: KpiCardProps) {
    const toneColors = {
        default: { text: 'text-[#ffdca1]', border: 'border-l-[#ffdca1]' },
        green: { text: 'text-[#4ade80]', border: 'border-l-[#4ade80]' },
        red: { text: 'text-[#f87171]', border: 'border-l-[#f87171]' },
    }
    const colors = toneColors[tone]

    return (
        <div className={`bg-[#1a1c1c]/80 backdrop-blur-sm border border-[#2a2a2a] border-l-2 ${colors.border} rounded-md p-3 flex flex-col gap-1`}>
            <span className="text-[10px] uppercase tracking-wider text-[#888]">{label}</span>
            <span className={`text-lg font-semibold tabular-nums ${colors.text}`}>
                {value ?? '—'}
            </span>
            {hint && <span className="text-[10px] text-[#666]">{hint}</span>}
        </div>
    )
}
