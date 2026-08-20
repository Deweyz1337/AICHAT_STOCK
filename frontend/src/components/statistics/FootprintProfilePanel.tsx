import type { FootprintCell, FootprintProfile } from '../../lib/charts/footprint/footprintTypes'

interface FootprintProfilePanelProps {
    profile: FootprintProfile | null
    className?: string
}

export default function FootprintProfilePanel({ profile, className = '' }: FootprintProfilePanelProps) {
    const panelClassName = `flex h-full min-h-0 w-full shrink-0 flex-col bg-[#0d0d0d] ${className}`

    if (!profile) {
        return (
            <aside className={panelClassName}>
                <PanelHeader />
                <div className="flex flex-1 items-center justify-center px-4 text-center text-xs text-[#888]">
                    No session profile available.
                </div>
            </aside>
        )
    }

    const rows = [...profile.profile].sort((a, b) => b.price - a.price)
    const maxTotal = rows.reduce((max, row) => Math.max(max, row.total), 1)

    return (
        <aside className={panelClassName}>
            <PanelHeader />

            <div className="grid grid-cols-2 gap-px border-b border-[#2a2a2a] bg-[#2a2a2a] text-xs">
                <Metric label="POC" value={formatPrice(profile.poc_price)} tone="accent" />
                <Metric label="VAH / VAL" value={`${formatPrice(profile.vah)} / ${formatPrice(profile.val)}`} />
                <Metric label="Buy" value={formatVolume(profile.buy_volume)} tone="positive" />
                <Metric label="Sell" value={formatVolume(profile.sell_volume)} tone="negative" />
                <Metric label="Delta" value={formatSigned(profile.delta)} tone={profile.delta > 0 ? 'positive' : profile.delta < 0 ? 'negative' : 'neutral'} />
                <Metric label="Volume" value={formatVolume(profile.total_volume)} />
            </div>

            <div className="grid grid-cols-[58px_minmax(0,1fr)_44px] border-b border-[#2a2a2a] bg-[#111111] px-2 py-1 text-[10px] uppercase text-[#888]">
                <span>Price</span>
                <span>Profile</span>
                <span className="text-right">Delta</span>
            </div>

            <div className="min-h-0 flex-1 overflow-auto">
                {rows.length === 0 ? (
                    <div className="flex h-full items-center justify-center px-4 text-center text-xs text-[#888]">
                        No price levels in profile.
                    </div>
                ) : (
                    rows.map((row) => (
                        <ProfileRow key={row.price} row={row} maxTotal={maxTotal} isPoc={profile.poc_price === row.price} />
                    ))
                )}
            </div>
        </aside>
    )
}

function PanelHeader() {
    return (
        <div className="border-b border-[#2a2a2a] bg-[#111111] px-3 py-2">
            <div className="text-xs font-semibold text-[#ffb800]">Session profile</div>
            <div className="mt-0.5 text-[10px] text-[#888]">Price-volume distribution</div>
        </div>
    )
}

function Metric({
    label,
    value,
    tone = 'neutral',
}: {
    label: string
    value: string
    tone?: 'positive' | 'negative' | 'neutral' | 'accent'
}) {
    return (
        <div className="bg-[#0d0d0d] px-2 py-1.5">
            <div className="text-[10px] uppercase text-[#888]">{label}</div>
            <div className={`mt-0.5 truncate font-mono text-[11px] font-bold ${toneClass(tone)}`}>{value}</div>
        </div>
    )
}

function ProfileRow({ row, maxTotal, isPoc }: { row: FootprintCell; maxTotal: number; isPoc: boolean }) {
    const width = `${Math.max(3, (row.total / maxTotal) * 100)}%`

    return (
        <div className={`grid grid-cols-[58px_minmax(0,1fr)_44px] items-center gap-1 border-b border-[#1a1a1a] px-2 py-1 text-[11px] ${isPoc ? 'bg-[#ffb800]/12' : ''}`}>
            <div className={`font-mono ${isPoc ? 'font-bold text-[#ffb800]' : 'text-[#d5c4ab]'}`}>{formatPrice(row.price)}</div>
            <div className="min-w-0">
                <div className="relative h-[12px] bg-[#1a1c1c]">
                    <div
                        className={`absolute inset-y-0 left-0 ${row.delta >= 0 ? 'bg-[#00c853]/45' : 'bg-[#ff3b30]/45'}`}
                        style={{ width }}
                    />
                    {isPoc && <div className="absolute inset-y-0 left-0 w-[2px] bg-[#ffb800]" />}
                </div>
                <div className="mt-0.5 flex justify-between font-mono text-[10px] text-[#888]">
                    <span>{formatVolume(row.sell)}</span>
                    <span>{formatVolume(row.buy)}</span>
                </div>
            </div>
            <div className={`text-right font-mono ${row.delta > 0 ? 'text-[#00c853]' : row.delta < 0 ? 'text-[#ff3b30]' : 'text-[#888]'}`}>
                {formatSigned(row.delta)}
            </div>
        </div>
    )
}

function toneClass(tone: 'positive' | 'negative' | 'neutral' | 'accent'): string {
    if (tone === 'positive') return 'text-[#00c853]'
    if (tone === 'negative') return 'text-[#ff3b30]'
    if (tone === 'accent') return 'text-[#ffb800]'
    return 'text-[#e2e2e2]'
}

function formatPrice(value: number | null | undefined): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '-'
    return value.toLocaleString('en-US', { maximumFractionDigits: 2 })
}

function formatVolume(value: number | null | undefined): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '-'
    if (Math.abs(value) >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`
    if (Math.abs(value) >= 1_000) return `${Math.round(value / 1_000)}K`
    return String(Math.round(value))
}

function formatSigned(value: number | null | undefined): string {
    if (value === null || value === undefined || Number.isNaN(value)) return '-'
    return `${value > 0 ? '+' : ''}${formatVolume(value)}`
}
