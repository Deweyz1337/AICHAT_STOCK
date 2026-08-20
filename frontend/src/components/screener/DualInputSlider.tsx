import { useCallback, useEffect, useRef, useState } from 'react'
import { Slider } from '../ui/ui/slider'

interface DualInputSliderProps {
    min: number
    max: number
    step: number
    value: [number, number]
    onChange: (value: [number, number]) => void
    formatDisplay?: (value: number) => string
    parseInput?: (text: string) => number
    label?: string
    unit?: string
    compact?: boolean
}

const defaultFormat = (value: number): string =>
    new Intl.NumberFormat('vi-VN').format(value)

const defaultParse = (text: string): number => {
    const cleaned = text.replace(/[^\d.-]/g, '')
    const parsed = Number(cleaned)
    return Number.isFinite(parsed) ? parsed : 0
}

export function DualInputSlider({
    min,
    max,
    step,
    value,
    onChange,
    formatDisplay = defaultFormat,
    parseInput = defaultParse,
    label,
    unit,
    compact = false,
}: DualInputSliderProps) {
    const [minText, setMinText] = useState(formatDisplay(value[0]))
    const [maxText, setMaxText] = useState(formatDisplay(value[1]))
    const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)

    useEffect(() => {
        setMinText(formatDisplay(value[0]))
        setMaxText(formatDisplay(value[1]))
    }, [value, formatDisplay])

    const clamp = useCallback(
        (input: number) => Math.min(max, Math.max(min, input)),
        [min, max],
    )

    const commitTextValue = (side: 'min' | 'max', text: string) => {
        if (debounceRef.current) clearTimeout(debounceRef.current)
        debounceRef.current = setTimeout(() => {
            const parsed = clamp(parseInput(text))
            if (side === 'min') {
                onChange([parsed, Math.max(parsed, value[1])])
                return
            }
            onChange([value[0], Math.max(parsed, value[0])])
        }, 500)
    }

    useEffect(() => {
        return () => {
            if (debounceRef.current) clearTimeout(debounceRef.current)
        }
    }, [])

    return (
        <div className={compact ? 'space-y-1.5' : 'space-y-2'}>
            {label && (
                <label className="flex items-center justify-between gap-2 text-[10px] font-semibold uppercase tracking-wide text-[#d5c4ab]">
                    <span className="truncate">{label}</span>
                    {unit && <span className="shrink-0 text-on-surface-variant/70">({unit})</span>}
                </label>
            )}
            <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-1.5">
                <input
                    type="text"
                    value={minText}
                    onChange={(event) => {
                        setMinText(event.target.value)
                        commitTextValue('min', event.target.value)
                    }}
                    className="min-w-0 rounded border border-grid-line bg-[#070909] px-2 py-1.5 text-[11px] font-mono text-on-surface outline-none transition-colors focus:border-[#ffb800]"
                    aria-label={`${label ?? 'Range'} minimum`}
                />
                <span className="text-[10px] text-on-surface-variant">-</span>
                <input
                    type="text"
                    value={maxText}
                    onChange={(event) => {
                        setMaxText(event.target.value)
                        commitTextValue('max', event.target.value)
                    }}
                    className="min-w-0 rounded border border-grid-line bg-[#070909] px-2 py-1.5 text-[11px] font-mono text-on-surface outline-none transition-colors focus:border-[#ffb800]"
                    aria-label={`${label ?? 'Range'} maximum`}
                />
            </div>
            <Slider
                min={min}
                max={max}
                step={step}
                value={value}
                onValueChange={(nextValue) => {
                    if (nextValue.length >= 2) onChange([nextValue[0], nextValue[1]])
                }}
                className="w-full py-1 [&_[data-slot=slider-track]]:h-1 [&_[data-slot=slider-track]]:bg-[#242424] [&_[data-slot=slider-range]]:bg-[#ffb800] [&_[data-slot=slider-thumb]]:h-3 [&_[data-slot=slider-thumb]]:w-3 [&_[data-slot=slider-thumb]]:border-[#ffb800] [&_[data-slot=slider-thumb]]:bg-[#0b0d0d]"
            />
        </div>
    )
}
