import { useEffect, useRef } from 'react';
import { ColorType, createChart, HistogramSeries, LineSeries } from 'lightweight-charts';
import type { IChartApi, ISeriesApi } from 'lightweight-charts';
import type { IndicatorPane } from '../../../lib/indicators/types';

type LogicalRange = { from: number; to: number };

interface IndicatorPaneChartProps {
    pane: IndicatorPane;
    height?: number;
    visibleRange?: LogicalRange | null;
}

export function IndicatorPaneChart({ pane, height = 128, visibleRange }: IndicatorPaneChartProps) {
    const containerRef = useRef<HTMLDivElement | null>(null);
    const chartRef = useRef<IChartApi | null>(null);
    const seriesRefs = useRef<Map<string, ISeriesApi<'Line'> | ISeriesApi<'Histogram'>>>(new Map());

    useEffect(() => {
        const container = containerRef.current;
        if (!container) return;

        const chart = createChart(container, {
            height,
            layout: {
                background: { type: ColorType.Solid, color: 'transparent' },
                textColor: '#cbd5e1',
            },
            grid: {
                vertLines: { color: 'rgba(148, 163, 184, 0.12)' },
                horzLines: { color: 'rgba(148, 163, 184, 0.12)' },
            },
            timeScale: {
                borderColor: 'rgba(148, 163, 184, 0.25)',
                timeVisible: true,
                secondsVisible: false,
            },
            rightPriceScale: {
                borderColor: 'rgba(148, 163, 184, 0.25)',
                minimumWidth: 48,
            },
            handleScroll: false,
            handleScale: false,
        });

        chartRef.current = chart;
        const refs = seriesRefs.current;

        const resize = () => chart.applyOptions({ width: container.clientWidth });
        resize();
        const observer = new ResizeObserver(resize);
        observer.observe(container);

        return () => {
            observer.disconnect();
            refs.clear();
            chart.remove();
            chartRef.current = null;
        };
    }, [height]);

    useEffect(() => {
        const chart = chartRef.current;
        if (!chart) return;
        const refs = seriesRefs.current;
        const activeIds = new Set(pane.series.map((series) => series.id));

        for (const [id, seriesRef] of refs) {
            if (!activeIds.has(id)) {
                chart.removeSeries(seriesRef);
                refs.delete(id);
            }
        }

        for (const series of pane.series) {
            let seriesRef = refs.get(series.id);
            if (!seriesRef) {
                seriesRef = series.type === 'histogram'
                    ? chart.addSeries(HistogramSeries, {
                        color: series.color,
                        priceLineVisible: false,
                        lastValueVisible: false,
                    })
                    : chart.addSeries(LineSeries, {
                        color: series.color,
                        lineWidth: 2,
                        priceLineVisible: false,
                        lastValueVisible: false,
                        crosshairMarkerVisible: false,
                    });
                refs.set(series.id, seriesRef);
            }
            if (series.type === 'histogram') {
                (seriesRef as ISeriesApi<'Histogram'>).setData(series.data);
            } else {
                (seriesRef as ISeriesApi<'Line'>).setData(series.data);
            }
        }
    }, [pane]);

    useEffect(() => {
        if (!chartRef.current || !visibleRange) return;
        chartRef.current.timeScale().setVisibleLogicalRange(visibleRange);
    }, [visibleRange]);

    return (
        <div className="border-t border-[#2a2a2a] bg-[#0a0a0a]">
            <div className="flex h-8 items-center border-b border-[#2a2a2a] px-3 text-xs font-semibold text-[#d5c4ab]">
                {pane.label}
            </div>
            <div ref={containerRef} />
        </div>
    );
}
