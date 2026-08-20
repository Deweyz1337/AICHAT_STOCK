import type { FootprintMode } from '../../lib/charts/footprint/footprintTypes'

interface FootprintToolbarProps {
    symbol: string
    mode: FootprintMode
    showText: boolean
    onSymbolChange: (value: string) => void
    onModeChange: (value: FootprintMode) => void
    onShowTextChange: (value: boolean) => void
}

export default function FootprintToolbar({
    symbol,
    mode,
    showText,
    onSymbolChange,
    onModeChange,
    onShowTextChange,
}: FootprintToolbarProps) {
    return (
        <div className="flex min-h-[38px] shrink-0 flex-wrap items-center gap-2 border-b border-[#2a2a2a] bg-[#111111] px-3 py-1.5 text-xs text-[#d5c4ab]">
            <label className="flex items-center gap-1.5">
                <span className="text-[10px] uppercase text-[#888]">Symbol</span>
                <input
                    value={symbol}
                    onChange={(event) => onSymbolChange(event.target.value.toUpperCase())}
                    className="h-[24px] w-20 border border-[#2a2a2a] bg-[#0a0a0a] px-2 font-mono text-xs font-bold text-[#e2e2e2] outline-none transition-colors placeholder:text-[#666] focus:border-[#ffb800]"
                    placeholder="FPT"
                />
            </label>

            <label className="flex items-center gap-1.5">
                <span className="text-[10px] uppercase text-[#888]">Mode</span>
                <select
                    value={mode}
                    onChange={(event) => onModeChange(event.target.value as FootprintMode)}
                    className="h-[24px] border border-[#2a2a2a] bg-[#0a0a0a] px-2 text-xs text-[#e2e2e2] outline-none transition-colors focus:border-[#ffb800]"
                >
                    <option value="1d">1D</option>
                    <option value="15m">15m</option>
                </select>
            </label>

            <label className="ml-auto flex h-[24px] items-center gap-1.5 border border-[#2a2a2a] bg-[#0a0a0a] px-2 text-[10px] uppercase text-[#d5c4ab]">
                <input
                    type="checkbox"
                    checked={showText}
                    onChange={(event) => onShowTextChange(event.target.checked)}
                    className="h-3 w-3 accent-[#ffb800]"
                />
                Cell text
            </label>
        </div>
    )
}
