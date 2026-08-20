import type { ReactNode } from 'react';

interface TechnicalChartWorkspaceProps {
    toolbar: ReactNode;
    legend: ReactNode;
    overlayLegend?: ReactNode;
    chart: ReactNode;
    panes: ReactNode;
    stats: ReactNode;
    /** Stretch to fill parent (desktop chart-only) — avoids empty black band under fixed-height charts. */
    fill?: boolean;
}

export function TechnicalChartWorkspace({
    toolbar,
    legend,
    overlayLegend,
    chart,
    panes,
    stats,
    fill = false,
}: TechnicalChartWorkspaceProps) {
    return (
        <div
            className={
                fill
                    ? 'flex h-full min-h-0 w-full min-w-0 flex-col gap-0'
                    : 'flex min-h-0 w-full min-w-0 flex-col gap-4'
            }
        >
            {toolbar ? <div className="shrink-0">{toolbar}</div> : null}
            {legend ? <div className="shrink-0">{legend}</div> : null}
            <div
                className={
                    fill
                        ? 'relative flex min-h-0 w-full min-w-0 flex-1 flex-col overflow-hidden rounded-none border border-[#2a2a2a] bg-[#0a0a0a]'
                        : 'relative w-full min-w-0 rounded-none border border-[#2a2a2a] bg-[#0a0a0a]'
                }
            >
                {overlayLegend}
                {fill ? (
                    <>
                        <div className="min-h-0 min-w-0 flex-1">{chart}</div>
                        {panes ? <div className="shrink-0 border-t border-[#2a2a2a]">{panes}</div> : null}
                    </>
                ) : (
                    <>
                        {chart}
                        {panes}
                    </>
                )}
            </div>
            {stats}
        </div>
    );
}
