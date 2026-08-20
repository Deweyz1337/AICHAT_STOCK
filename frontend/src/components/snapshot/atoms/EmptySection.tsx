interface EmptySectionProps {
    title: string
    message: string
}

export function EmptySection({ title, message }: EmptySectionProps) {
    return (
        <section className="snapshot-panel rounded-lg overflow-hidden">
            <h2 className="snapshot-panel-header text-sm font-semibold px-4 py-2.5">
                <span className="snapshot-title">{title}</span>
            </h2>
            <div className="snapshot-empty p-4 text-xs">
                {message}
            </div>
        </section>
    )
}
