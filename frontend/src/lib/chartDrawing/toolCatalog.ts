import type { ChartDrawingKind, ChartDrawingTool } from './drawingHistory';

export interface ChartDrawingToolItem {
    id: ChartDrawingTool;
    labelKey: string;
    iconKey: string;
    shortcut?: string;
}

export interface ChartDrawingToolGroup {
    labelKey: string;
    iconKey: string;
    tools: ChartDrawingToolItem[];
}

export const CHART_DRAWING_TOOL_GROUPS: ChartDrawingToolGroup[] = [
    {
        labelKey: 'chart.drawing.group.lines',
        iconKey: 'line-tools',
        tools: [
            { id: 'trend-line', labelKey: 'chart.drawing.tool.trendLine', iconKey: 'trend-line', shortcut: 'Alt + T' },
            { id: 'ray', labelKey: 'chart.drawing.tool.ray', iconKey: 'ray' },
            { id: 'info-line', labelKey: 'chart.drawing.tool.infoLine', iconKey: 'info-line' },
            { id: 'extended-line', labelKey: 'chart.drawing.tool.extendedLine', iconKey: 'extended-line' },
            { id: 'trend-angle', labelKey: 'chart.drawing.tool.trendAngle', iconKey: 'trend-angle' },
            { id: 'horizontal-line', labelKey: 'chart.drawing.tool.horizontalLine', iconKey: 'horizontal-line', shortcut: 'Alt + H' },
            { id: 'horizontal-ray', labelKey: 'chart.drawing.tool.horizontalRay', iconKey: 'horizontal-ray', shortcut: 'Alt + J' },
            { id: 'vertical-line', labelKey: 'chart.drawing.tool.verticalLine', iconKey: 'vertical-line', shortcut: 'Alt + V' },
            { id: 'cross-line', labelKey: 'chart.drawing.tool.crossLine', iconKey: 'cross-line', shortcut: 'Alt + C' },
        ],
    },
    {
        labelKey: 'chart.drawing.group.channels',
        iconKey: 'channel-tools',
        tools: [
            { id: 'parallel-channel', labelKey: 'chart.drawing.tool.parallelChannel', iconKey: 'parallel-channel' },
            { id: 'regression-trend', labelKey: 'chart.drawing.tool.regressionTrend', iconKey: 'regression-trend' },
            { id: 'flat-top-bottom', labelKey: 'chart.drawing.tool.flatTopBottom', iconKey: 'flat-top-bottom' },
            { id: 'disjoint-channel', labelKey: 'chart.drawing.tool.disjointChannel', iconKey: 'disjoint-channel' },
        ],
    },
    {
        labelKey: 'chart.drawing.group.fibonacci',
        iconKey: 'fib-tools',
        tools: [
            { id: 'fib-retracement', labelKey: 'chart.drawing.tool.fibRetracement', iconKey: 'fib-retracement', shortcut: 'Alt + F' },
            { id: 'trend-based-fib-extension', labelKey: 'chart.drawing.tool.trendBasedFibExtension', iconKey: 'trend-based-fib-extension' },
            { id: 'fib-channel', labelKey: 'chart.drawing.tool.fibChannel', iconKey: 'fib-channel' },
            { id: 'fib-time-zone', labelKey: 'chart.drawing.tool.fibTimeZone', iconKey: 'fib-time-zone' },
            { id: 'fib-speed-resistance-fan', labelKey: 'chart.drawing.tool.fibSpeedResistanceFan', iconKey: 'fib-speed-resistance-fan' },
            { id: 'trend-based-fib-time', labelKey: 'chart.drawing.tool.trendBasedFibTime', iconKey: 'trend-based-fib-time' },
            { id: 'fib-circles', labelKey: 'chart.drawing.tool.fibCircles', iconKey: 'fib-circles' },
            { id: 'fib-spiral', labelKey: 'chart.drawing.tool.fibSpiral', iconKey: 'fib-spiral' },
            { id: 'fib-speed-resistance-arcs', labelKey: 'chart.drawing.tool.fibSpeedResistanceArcs', iconKey: 'fib-speed-resistance-arcs' },
            { id: 'pitchfan', labelKey: 'chart.drawing.tool.pitchfan', iconKey: 'pitchfan' },
        ],
    },
    {
        labelKey: 'chart.drawing.group.forecasting',
        iconKey: 'forecast-tools',
        tools: [
            { id: 'long-position', labelKey: 'chart.drawing.tool.longPosition', iconKey: 'long-position' },
            { id: 'short-position', labelKey: 'chart.drawing.tool.shortPosition', iconKey: 'short-position' },
            { id: 'projection-forecast', labelKey: 'chart.drawing.tool.projectionForecast', iconKey: 'projection-forecast' },
            { id: 'bar-pattern', labelKey: 'chart.drawing.tool.barPattern', iconKey: 'bar-pattern' },
            { id: 'ghost-feed', labelKey: 'chart.drawing.tool.ghostFeed', iconKey: 'ghost-feed' },
            { id: 'sector', labelKey: 'chart.drawing.tool.sector', iconKey: 'sector' },
            { id: 'fib-wedge', labelKey: 'chart.drawing.tool.fibWedge', iconKey: 'fib-wedge' },
        ],
    },
    {
        labelKey: 'chart.drawing.group.annotation',
        iconKey: 'annotation-tools',
        tools: [
            { id: 'measure', labelKey: 'chart.drawing.tool.measure', iconKey: 'measure' },
            { id: 'rectangle', labelKey: 'chart.drawing.tool.rectangle', iconKey: 'rectangle' },
            { id: 'freehand', labelKey: 'chart.drawing.tool.freehand', iconKey: 'freehand' },
        ],
    },
];

export function getDrawingKindForTool(tool: ChartDrawingTool): ChartDrawingKind {
    if (tool === 'cursor' || tool === 'crosshair' || tool === 'clear-all') return 'trend-line';
    return tool;
}
