import type { CSSProperties, ReactNode } from 'react'

interface SnapshotScrollTableProps {
    children: ReactNode
    minWidth: number
    className?: string
}

export const snapshotStickyHeaderClass =
    'sticky left-0 z-40 min-w-[112px] bg-[#121414] shadow-[10px_0_16px_-12px_rgba(255,184,0,0.75)]'

export const snapshotStickyCellClass =
    'sticky left-0 z-30 min-w-[112px] bg-[#101111] shadow-[10px_0_16px_-12px_rgba(255,184,0,0.65)]'

export function SnapshotScrollTable({ children, minWidth, className = '' }: SnapshotScrollTableProps) {
    const style = { '--snapshot-table-min-width': `${minWidth}px` } as CSSProperties

    return (
        <div
            data-snapshot-scroll-table
            className={`isolate overflow-x-auto overscroll-x-contain ${className}`}
            style={style}
        >
            <div className="min-w-[var(--snapshot-table-min-width)]">
                {children}
            </div>
        </div>
    )
}
