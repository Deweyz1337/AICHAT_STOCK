interface MiniSparklineProps {
    points: number[]
    width?: number
    height?: number
    tone?: 'green' | 'red' | 'amber' | 'neutral'
}

export function MiniSparkline({ points, width = 80, height = 24, tone = 'neutral' }: MiniSparklineProps) {
    if (!points.length) return null

    const min = Math.min(...points)
    const max = Math.max(...points)
    const range = max - min || 1

    const pts = points.map((v, i) => {
        const x = (i / Math.max(1, points.length - 1)) * width
        const y = height - ((v - min) / range) * (height - 2) - 1
        return `${x.toFixed(1)},${y.toFixed(1)}`
    }).join(' ')

    const toneColors = {
        green: '#4ade80',
        red: '#f87171',
        amber: '#ffb800',
        neutral: '#888',
    }

    return (
        <svg width={width} height={height} className="inline-block">
            <polyline
                points={pts}
                fill="none"
                stroke={toneColors[tone]}
                strokeWidth="1.5"
                strokeLinejoin="round"
            />
        </svg>
    )
}
