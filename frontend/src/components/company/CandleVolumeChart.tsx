import { useEffect, useRef, useCallback, useState } from 'react';
import type { PointerEvent } from 'react';
import { createChart, ColorType, CrosshairMode, CandlestickSeries, HistogramSeries, LineSeries } from 'lightweight-charts';
import type { CandlestickData, HistogramData, ISeriesApi, IChartApi, Logical } from 'lightweight-charts';
import type { DailyCandle } from '../../lib/hooks/useDailyCandles';
import { useLanguageStore, t } from '../../lib/store/languageStore';
import type { IndicatorSeries } from '../../lib/indicators/types';
import {
    addDrawingToHistory,
    clearDrawingHistory,
    createDrawingHistory,
    deleteSelectedDrawing,
    moveSelectedDrawing,
    redoDrawingHistory,
    selectDrawing,
    undoDrawingHistory,
    updateDrawingPoint,
} from '../../lib/chartDrawing/drawingHistory';
import type { ChartDrawing, ChartDrawingAction, ChartDrawingPoint, ChartDrawingTool } from '../../lib/chartDrawing/drawingHistory';
import { getDrawingKindForTool } from '../../lib/chartDrawing/toolCatalog';
import { getMeasureStats, getPositionStats } from '../../lib/chartDrawing/metrics';

type LogicalRange = { from: number; to: number };
export type { ChartDrawingAction, ChartDrawingTool } from '../../lib/chartDrawing/drawingHistory';

type ScreenPoint = { x: number; y: number };

interface CandleVolumeChartProps {
    data: DailyCandle[];
    height?: number;
    className?: string;
    priceFormatter?: (price: number) => string;
    overlaySeries?: IndicatorSeries[];
    hasMore?: boolean;
    isLoadingMore?: boolean;
    onLoadMore?: () => void;
    onVisibleLogicalRangeChange?: (range: LogicalRange | null) => void;
    onHoverCandle?: (candle: {
        time: string | number;
        open: number;
        high: number;
        low: number;
        close: number;
        volume?: number;
    } | null) => void;
    resetKey?: string | number;
    drawingTool?: ChartDrawingTool;
    drawingAction?: { id: number; type: ChartDrawingAction } | null;
    onDrawingToolConsumed?: () => void;
    isMobileViewport?: boolean;
    /** When true, chart fills parent height (ResizeObserver); `height` is only a fallback. */
    fillParent?: boolean;
}

export function CandleVolumeChart({
    data,
    height = 420,
    className = '',
    priceFormatter,
    overlaySeries = [],
    hasMore = false,
    isLoadingMore = false,
    onLoadMore,
    onVisibleLogicalRangeChange,
    onHoverCandle,
    resetKey,
    drawingTool = 'cursor',
    drawingAction,
    onDrawingToolConsumed,
    isMobileViewport = false,
    fillParent = false,
}: CandleVolumeChartProps) {
    const language = useLanguageStore(state => state.language);
    const containerRef = useRef<HTMLDivElement | null>(null);
    const chartRef = useRef<IChartApi | null>(null);
    const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
    const volumeSeriesRef = useRef<ISeriesApi<'Histogram'> | null>(null);
    // State mirrors of the chart/series APIs, used during render so we don't
    // read refs from render-called functions (lint rule react-hooks/refs).
    const [chartApi, setChartApi] = useState<IChartApi | null>(null);
    const [candleSeriesApi, setCandleSeriesApi] = useState<ISeriesApi<'Candlestick'> | null>(null);
    const overlaySeriesRefs = useRef<Map<string, ISeriesApi<'Line'>>>(new Map());
    const dinoTimeRef = useRef<string | null>(null);
    const dinoImgRef = useRef<HTMLImageElement | null>(null);
    const [dinoPos, setDinoPos] = useState<{ left: number; top: number } | null>(null);
    const [dinoSize, setDinoSize] = useState<{ width: number; height: number } | null>(null);
    const [drawingHistory, setDrawingHistory] = useState(createDrawingHistory);
    const [draftDrawing, setDraftDrawing] = useState<ChartDrawing | null>(null);
    const [firstDrawingPoint, setFirstDrawingPoint] = useState<ChartDrawingPoint | null>(null);
    const [touchInspectText, setTouchInspectText] = useState('');
    const [, setDrawingViewportVersion] = useState(0);
    const drawingHistoryRef = useRef(drawingHistory);
    const dragDrawingRef = useRef<{
        drawingId: string;
        pointerId: number;
        origin: ChartDrawingPoint;
        totalDelta: ChartDrawingPoint;
        startState: typeof drawingHistory;
    } | null>(null);
    const dragPointRef = useRef<{
        drawingId: string;
        pointIndex: number;
        pointerId: number;
        startState: typeof drawingHistory;
    } | null>(null);

    // Refs to access latest values without causing re-render
    const hasMoreRef = useRef(hasMore);
    const isLoadingMoreRef = useRef(isLoadingMore);
    const onLoadMoreRef = useRef(onLoadMore);
    const onVisibleLogicalRangeChangeRef = useRef(onVisibleLogicalRangeChange);
    const onHoverCandleRef = useRef(onHoverCandle);
    const loadingMoreRef = useRef(false);
    const prevResetKeyRef = useRef<typeof resetKey>(resetKey);
    const resetPendingRef = useRef(false);
    const priceFormatterRef = useRef(priceFormatter);

    // Update refs when props change
    useEffect(() => {
        hasMoreRef.current = hasMore;
    }, [hasMore]);
    useEffect(() => {
        isLoadingMoreRef.current = isLoadingMore;
    }, [isLoadingMore]);

    // Track previous data length to calculate offset when prepending
    const [prevDataLength, setPrevDataLength] = useState(0);
    useEffect(() => {
        onLoadMoreRef.current = onLoadMore;
    }, [onLoadMore]);
    useEffect(() => {
        onVisibleLogicalRangeChangeRef.current = onVisibleLogicalRangeChange;
    }, [onVisibleLogicalRangeChange]);
    useEffect(() => {
        onHoverCandleRef.current = onHoverCandle;
    }, [onHoverCandle]);
    useEffect(() => {
        priceFormatterRef.current = priceFormatter;
    }, [priceFormatter]);
    useEffect(() => {
        drawingHistoryRef.current = drawingHistory;
    }, [drawingHistory]);
    useEffect(() => {
        if (resetKey !== prevResetKeyRef.current) {
            prevResetKeyRef.current = resetKey;
            setPrevDataLength(0);
            resetPendingRef.current = true;
            setDrawingHistory(createDrawingHistory());
            setDraftDrawing(null);
            setFirstDrawingPoint(null);
        }
    }, [resetKey]);

    useEffect(() => {
        if (drawingTool !== 'clear-all') return;
        setDrawingHistory((current) => clearDrawingHistory(current));
        setDraftDrawing(null);
        setFirstDrawingPoint(null);
        onDrawingToolConsumed?.();
    }, [drawingTool, onDrawingToolConsumed]);

    useEffect(() => {
        if (!drawingAction) return;
        setDraftDrawing(null);
        setFirstDrawingPoint(null);
        setDrawingHistory((current) => {
            if (drawingAction.type === 'undo') return undoDrawingHistory(current);
            if (drawingAction.type === 'redo') return redoDrawingHistory(current);
            if (drawingAction.type === 'delete-selected') return deleteSelectedDrawing(current);
            return clearDrawingHistory(current);
        });
    }, [drawingAction]);

    useEffect(() => {
        const handleKeyDown = (event: KeyboardEvent) => {
            const target = event.target as HTMLElement | null;
            if (target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)) return;

            if (event.key === 'Escape') {
                setDraftDrawing(null);
                setFirstDrawingPoint(null);
                return;
            }

            if ((event.key === 'Delete' || event.key === 'Backspace')) {
                setDrawingHistory((current) => deleteSelectedDrawing(current));
                return;
            }

            if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'z') {
                event.preventDefault();
                setDrawingHistory((current) => event.shiftKey ? redoDrawingHistory(current) : undoDrawingHistory(current));
                return;
            }

            if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'y') {
                event.preventDefault();
                setDrawingHistory((current) => redoDrawingHistory(current));
            }
        };

        window.addEventListener('keydown', handleKeyDown);
        return () => window.removeEventListener('keydown', handleKeyDown);
    }, []);

    const getScreenPoint = useCallback((event: PointerEvent<SVGElement>): ScreenPoint => {
        const svg = event.currentTarget instanceof SVGSVGElement
            ? event.currentTarget
            : event.currentTarget.ownerSVGElement;
        const rect = (svg || event.currentTarget).getBoundingClientRect();
        return { x: event.clientX - rect.left, y: event.clientY - rect.top };
    }, []);

    const screenToDrawingPoint = useCallback((point: ScreenPoint): ChartDrawingPoint | null => {
        const chart = chartRef.current;
        const candleSeries = candleSeriesRef.current;
        if (!chart || !candleSeries) return null;
        const logical = chart.timeScale().coordinateToLogical(point.x);
        const price = candleSeries.coordinateToPrice(point.y);
        if (logical === null || price === null) return null;
        return { logical, price };
    }, []);

    const getPointerPoint = useCallback((event: PointerEvent<SVGElement>): ChartDrawingPoint | null => {
        return screenToDrawingPoint(getScreenPoint(event));
    }, [getScreenPoint, screenToDrawingPoint]);

    const drawingPointToScreen = useCallback((point: ChartDrawingPoint): ScreenPoint | null => {
        if (!chartApi || !candleSeriesApi) return null;
        const x = chartApi.timeScale().logicalToCoordinate(point.logical as Logical);
        const y = candleSeriesApi.priceToCoordinate(point.price);
        if (x === null || y === null) return null;
        return { x, y };
    }, [chartApi, candleSeriesApi]);

    const addDrawing = useCallback((drawing: ChartDrawing) => {
        setDrawingHistory((current) => addDrawingToHistory(current, drawing));
        setDraftDrawing(null);
        setFirstDrawingPoint(null);
        onDrawingToolConsumed?.();
    }, [onDrawingToolConsumed]);

    const getTwoPointKind = useCallback((tool: ChartDrawingTool): ChartDrawing['kind'] => getDrawingKindForTool(tool), []);

    const handleDrawingPointerDown = useCallback((event: PointerEvent<SVGSVGElement>) => {
        if (event.target === event.currentTarget && drawingTool === 'cursor') {
            setDrawingHistory((current) => selectDrawing(current, null));
            return;
        }
        if (drawingTool === 'cursor' || drawingTool === 'crosshair' || drawingTool === 'clear-all') return;
        event.preventDefault();
        const point = getPointerPoint(event);
        if (!point) return;
        const id = `${Date.now()}-${Math.random().toString(16).slice(2)}`;

        if (drawingTool === 'horizontal-line') {
            addDrawing({ id, kind: 'horizontal-line', points: [point] });
            return;
        }
        if (drawingTool === 'vertical-line') {
            addDrawing({ id, kind: 'vertical-line', points: [point] });
            return;
        }
        if (drawingTool === 'cross-line') {
            addDrawing({ id, kind: 'cross-line', points: [point] });
            return;
        }
        if (drawingTool === 'freehand') {
            const drawing: ChartDrawing = { id, kind: 'freehand', points: [point] };
            setDraftDrawing(drawing);
            event.currentTarget.setPointerCapture(event.pointerId);
            return;
        }

        if (!firstDrawingPoint) {
            setFirstDrawingPoint(point);
            setDraftDrawing({
                id,
                kind: getTwoPointKind(drawingTool),
                points: [point, point],
            } as ChartDrawing);
            return;
        }

        addDrawing({
            id,
            kind: getTwoPointKind(drawingTool),
            points: [firstDrawingPoint, point],
        } as ChartDrawing);
    }, [addDrawing, drawingTool, firstDrawingPoint, getPointerPoint, getTwoPointKind]);

    const handleDrawingPointerMove = useCallback((event: PointerEvent<SVGSVGElement>) => {
        if (dragPointRef.current) {
            const drag = dragPointRef.current;
            const point = getPointerPoint(event);
            if (!point) return;
            setDrawingHistory({
                ...drag.startState,
                drawings: drag.startState.drawings.map((drawing) => {
                    if (drawing.id !== drag.drawingId) return drawing;
                    return {
                        ...drawing,
                        points: drawing.points.map((current, index) => index === drag.pointIndex ? point : current),
                    };
                }),
                selectedDrawingId: drag.drawingId,
            });
            return;
        }
        if (dragDrawingRef.current) {
            const drag = dragDrawingRef.current;
            const point = getPointerPoint(event);
            if (!point) return;
            const totalDelta = { logical: point.logical - drag.origin.logical, price: point.price - drag.origin.price };
            dragDrawingRef.current = { ...drag, totalDelta };
            setDrawingHistory({
                ...drag.startState,
                drawings: drag.startState.drawings.map((drawing) => {
                    if (drawing.id !== drag.drawingId) return drawing;
                    return {
                        ...drawing,
                        points: drawing.points.map((p) => ({
                            logical: p.logical + totalDelta.logical,
                            price: p.price + totalDelta.price,
                        })),
                    };
                }),
                selectedDrawingId: drag.drawingId,
            });
            return;
        }
        if (!draftDrawing) return;
        const point = getPointerPoint(event);
        if (!point) return;
        if (draftDrawing.kind === 'freehand') {
            setDraftDrawing({ ...draftDrawing, points: [...draftDrawing.points, point] });
            return;
        }
        if (draftDrawing.points.length === 2) {
            setDraftDrawing({ ...draftDrawing, points: [draftDrawing.points[0], point] });
        }
    }, [draftDrawing, getPointerPoint]);

    const handleDrawingPointerUp = useCallback((event: PointerEvent<SVGSVGElement>) => {
        if (dragPointRef.current) {
            const drag = dragPointRef.current;
            if (event.currentTarget.hasPointerCapture(drag.pointerId)) {
                event.currentTarget.releasePointerCapture(drag.pointerId);
            }
            const point = getPointerPoint(event);
            dragPointRef.current = null;
            if (point) {
                setDrawingHistory(updateDrawingPoint(drag.startState, drag.drawingId, drag.pointIndex, point));
            }
            return;
        }
        if (dragDrawingRef.current) {
            const drag = dragDrawingRef.current;
            if (event.currentTarget.hasPointerCapture(drag.pointerId)) {
                event.currentTarget.releasePointerCapture(drag.pointerId);
            }
            dragDrawingRef.current = null;
            setDrawingHistory(moveSelectedDrawing(drag.startState, drag.totalDelta));
            return;
        }
        if (!draftDrawing || draftDrawing.kind !== 'freehand') return;
        event.currentTarget.releasePointerCapture(event.pointerId);
        if (draftDrawing.points.length > 1) addDrawing(draftDrawing);
        else setDraftDrawing(null);
    }, [addDrawing, draftDrawing, getPointerPoint]);

    const lineExtension = (a: ScreenPoint, b: ScreenPoint, mode: 'ray' | 'extended') => {
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const length = Math.hypot(dx, dy) || 1;
        const scale = 4000 / length;
        if (mode === 'ray') return { a, b: { x: b.x + dx * scale, y: b.y + dy * scale } };
        return {
            a: { x: a.x - dx * scale, y: a.y - dy * scale },
            b: { x: b.x + dx * scale, y: b.y + dy * scale },
        };
    };

    const renderHandles = (drawing: ChartDrawing, stroke: string, selected: boolean, isDraftDrawing = false) => {
        if (!selected || drawing.kind === 'freehand') return null;
        return drawing.points.map((point, index) => {
            const screen = drawingPointToScreen(point);
            if (!screen) return null;
            return (
                <circle
                    key={`${drawing.id}-handle-${index}`}
                    cx={screen.x}
                    cy={screen.y}
                    r="5"
                    fill="#0b0b0b"
                    stroke={stroke}
                    strokeWidth="1.5"
                    className="pointer-events-auto"
                    onPointerDown={(event) => {
                        if (isDraftDrawing) return;
                        event.stopPropagation();
                        event.preventDefault();
                        const svg = event.currentTarget.ownerSVGElement;
                        svg?.setPointerCapture(event.pointerId);
                        dragPointRef.current = {
                            drawingId: drawing.id,
                            pointIndex: index,
                            pointerId: event.pointerId,
                            startState: selectDrawing(drawingHistoryRef.current, drawing.id),
                        };
                        setDrawingHistory((current) => selectDrawing(current, drawing.id));
                    }}
                />
            );
        });
    };

    const renderDrawing = (drawing: ChartDrawing, isDraft = false) => {
        const measureLabels = {
            longPosition: t('chart.measure.longPosition', language),
            shortPosition: t('chart.measure.shortPosition', language),
            target: t('chart.measure.target', language),
            stop: t('chart.measure.stop', language),
            riskReward: t('chart.measure.riskReward', language),
            bars: t('chart.measure.bars', language),
            change: t('chart.measure.change', language),
            range: t('chart.measure.range', language),
        };
        const isSelected = !isDraft && drawingHistory.selectedDrawingId === drawing.id;
        const stroke = isDraft ? '#facc15' : isSelected ? '#ffb800' : '#d4d4d4';
        const commonProps = isDraft ? {
            className: 'pointer-events-none',
        } : {
            className: 'pointer-events-auto',
            onPointerDown: (event: PointerEvent<SVGElement>) => {
                event.stopPropagation();
                event.preventDefault();
                setDrawingHistory((current) => selectDrawing(current, drawing.id));
                if (drawingTool !== 'cursor') return;
                const svg = event.currentTarget.ownerSVGElement;
                svg?.setPointerCapture(event.pointerId);
                const origin = getPointerPoint(event);
                if (!origin) return;
                dragDrawingRef.current = {
                    drawingId: drawing.id,
                    pointerId: event.pointerId,
                    origin,
                    totalDelta: { logical: 0, price: 0 },
                    startState: selectDrawing(drawingHistoryRef.current, drawing.id),
                };
            },
        };

        if (['trend-line', 'ray', 'info-line', 'extended-line', 'trend-angle', 'horizontal-ray', 'measure'].includes(drawing.kind)) {
            const [aModel, bModel] = drawing.points;
            if (!aModel || !bModel) return null;
            const a = drawingPointToScreen(aModel);
            const b = drawingPointToScreen(bModel);
            if (!a || !b) return null;
            const line = drawing.kind === 'ray' || drawing.kind === 'horizontal-ray'
                ? lineExtension(a, drawing.kind === 'horizontal-ray' ? { ...b, y: a.y } : b, 'ray')
                : drawing.kind === 'extended-line'
                    ? lineExtension(a, b, 'extended')
                    : { a, b };
            const endPoint = drawing.kind === 'horizontal-ray' ? { ...line.b, y: a.y } : line.b;
            const angle = Math.atan2(b.y - a.y, b.x - a.x) * 180 / Math.PI;
            return (
                <g key={drawing.id} {...commonProps}>
                    <line x1={line.a.x} y1={line.a.y} x2={endPoint.x} y2={endPoint.y} stroke="transparent" strokeWidth="14" strokeLinecap="round" />
                    <line x1={line.a.x} y1={line.a.y} x2={endPoint.x} y2={endPoint.y} stroke={drawing.kind === 'measure' ? '#60a5fa' : stroke} strokeWidth="1.5" strokeDasharray={drawing.kind === 'measure' || drawing.kind === 'info-line' ? '4 3' : undefined} />
                    {drawing.kind === 'trend-angle' && (
                        <text x={b.x + 8} y={b.y - 8} fill={stroke} fontSize="11">{Math.round(angle)} deg</text>
                    )}
                    {(drawing.kind === 'info-line' || drawing.kind === 'measure') && (() => {
                        const stats = drawing.kind === 'measure' ? getMeasureStats(aModel, bModel) : null;
                        const label = stats
                            ? `${stats.priceDelta >= 0 ? '+' : ''}${stats.priceDelta.toFixed(2)} (${stats.percentDelta >= 0 ? '+' : ''}${stats.percentDelta.toFixed(2)}%) · ${stats.bars} ${measureLabels.bars}`
                            : `${Math.round(Math.hypot(b.x - a.x, b.y - a.y))} px`;
                        const x = (a.x + b.x) / 2 + 8;
                        const y = (a.y + b.y) / 2 - 10;
                        return (
                            <g>
                                <rect x={x - 5} y={y - 14} width={Math.max(112, label.length * 6.2)} height="20" rx="2" fill="rgba(17,17,17,0.92)" stroke="rgba(96,165,250,0.7)" />
                                <text x={x} y={y} fill={drawing.kind === 'measure' ? '#93c5fd' : stroke} fontSize="11">{label}</text>
                            </g>
                        );
                    })()}
                    {renderHandles(drawing, stroke, isSelected || isDraft, isDraft)}
                </g>
            );
        }
        if (drawing.kind === 'horizontal-line') {
            const [aModel] = drawing.points;
            const a = aModel ? drawingPointToScreen(aModel) : null;
            if (!a) return null;
            return (
                <g key={drawing.id} {...commonProps}>
                    <line x1="0" y1={a.y} x2="100%" y2={a.y} stroke="transparent" strokeWidth="14" strokeLinecap="round" />
                    <line x1="0" y1={a.y} x2="100%" y2={a.y} stroke={stroke} strokeWidth="1.2" strokeDasharray="6 4" />
                    {renderHandles(drawing, stroke, isSelected || isDraft, isDraft)}
                </g>
            );
        }
        if (drawing.kind === 'vertical-line') {
            const [aModel] = drawing.points;
            const a = aModel ? drawingPointToScreen(aModel) : null;
            if (!a) return null;
            return (
                <g key={drawing.id} {...commonProps}>
                    <line x1={a.x} y1="0" x2={a.x} y2="100%" stroke="transparent" strokeWidth="14" strokeLinecap="round" />
                    <line x1={a.x} y1="0" x2={a.x} y2="100%" stroke={stroke} strokeWidth="1.2" strokeDasharray="6 4" />
                    {renderHandles(drawing, stroke, isSelected || isDraft, isDraft)}
                </g>
            );
        }
        if (drawing.kind === 'cross-line') {
            const [aModel] = drawing.points;
            const a = aModel ? drawingPointToScreen(aModel) : null;
            if (!a) return null;
            return (
                <g key={drawing.id} {...commonProps}>
                    <line x1="0" y1={a.y} x2="100%" y2={a.y} stroke="transparent" strokeWidth="14" strokeLinecap="round" />
                    <line x1={a.x} y1="0" x2={a.x} y2="100%" stroke="transparent" strokeWidth="14" strokeLinecap="round" />
                    <line x1="0" y1={a.y} x2="100%" y2={a.y} stroke={stroke} strokeWidth="1.2" strokeDasharray="6 4" />
                    <line x1={a.x} y1="0" x2={a.x} y2="100%" stroke={stroke} strokeWidth="1.2" strokeDasharray="6 4" />
                    {renderHandles(drawing, stroke, isSelected || isDraft, isDraft)}
                </g>
            );
        }
        if (['parallel-channel', 'regression-trend', 'flat-top-bottom', 'disjoint-channel', 'fib-channel'].includes(drawing.kind)) {
            const [aModel, bModel] = drawing.points;
            if (!aModel || !bModel) return null;
            const a = drawingPointToScreen(aModel);
            const b = drawingPointToScreen(bModel);
            if (!a || !b) return null;
            const offset = drawing.kind === 'flat-top-bottom' ? 0 : 42;
            const dash = drawing.kind === 'regression-trend' || drawing.kind === 'disjoint-channel' ? '5 4' : undefined;
            return (
                <g key={drawing.id} {...commonProps}>
                    <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="transparent" strokeWidth="14" strokeLinecap="round" />
                    <line x1={a.x} y1={a.y + offset} x2={b.x} y2={b.y + offset} stroke="transparent" strokeWidth="14" strokeLinecap="round" />
                    <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={stroke} strokeWidth="1.5" strokeDasharray={dash} />
                    <line x1={a.x} y1={a.y + offset} x2={b.x} y2={b.y + offset} stroke={stroke} strokeWidth="1.5" strokeDasharray={dash} />
                    {drawing.kind === 'fib-channel' && [0.382, 0.618].map((ratio) => (
                        <line key={ratio} x1={a.x} y1={a.y + offset * ratio} x2={b.x} y2={b.y + offset * ratio} stroke={stroke} strokeWidth="1" opacity="0.55" />
                    ))}
                    <polygon points={`${a.x},${a.y} ${b.x},${b.y} ${b.x},${b.y + offset} ${a.x},${a.y + offset}`} fill="rgba(250,204,21,0.06)" />
                    {renderHandles(drawing, stroke, isSelected || isDraft, isDraft)}
                </g>
            );
        }
        if (['fib-retracement', 'trend-based-fib-extension', 'fib-time-zone', 'trend-based-fib-time', 'fib-speed-resistance-fan', 'pitchfan', 'fib-circles', 'fib-spiral', 'fib-speed-resistance-arcs', 'fib-wedge'].includes(drawing.kind)) {
            const [aModel, bModel] = drawing.points;
            if (!aModel || !bModel) return null;
            const a = drawingPointToScreen(aModel);
            const b = drawingPointToScreen(bModel);
            if (!a || !b) return null;
            const levels = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
            const dx = b.x - a.x;
            const dy = b.y - a.y;
            const radius = Math.max(18, Math.hypot(dx, dy));

            if (drawing.kind === 'fib-circles' || drawing.kind === 'fib-spiral' || drawing.kind === 'fib-speed-resistance-arcs') {
                return (
                    <g key={drawing.id} {...commonProps}>
                        {levels.slice(1).map((ratio) => (
                            <circle key={ratio} cx={a.x} cy={a.y} r={radius * ratio} fill="none" stroke={stroke} strokeWidth="1" opacity={0.4 + ratio * 0.35} />
                        ))}
                        <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={stroke} strokeWidth="1.2" />
                        {renderHandles(drawing, stroke, isSelected || isDraft, isDraft)}
                    </g>
                );
            }

            if (drawing.kind === 'fib-speed-resistance-fan' || drawing.kind === 'pitchfan' || drawing.kind === 'fib-wedge') {
                return (
                    <g key={drawing.id} {...commonProps}>
                        {levels.slice(2, 6).map((ratio) => (
                            <line key={ratio} x1={a.x} y1={a.y} x2={b.x} y2={a.y + dy * ratio} stroke={stroke} strokeWidth="1" opacity="0.75" />
                        ))}
                        <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={stroke} strokeWidth="1.5" />
                        {renderHandles(drawing, stroke, isSelected || isDraft, isDraft)}
                    </g>
                );
            }

            return (
                <g key={drawing.id} {...commonProps}>
                    {levels.map((ratio) => {
                        const y = a.y + dy * ratio;
                        const x = a.x + dx * ratio;
                        const isTimeTool = drawing.kind === 'fib-time-zone' || drawing.kind === 'trend-based-fib-time';
                        return isTimeTool ? (
                            <line key={ratio} x1={x} y1="0" x2={x} y2="100%" stroke={stroke} strokeWidth="1" opacity="0.55" />
                        ) : (
                            <g key={ratio}>
                                <line x1={Math.min(a.x, b.x)} y1={y} x2={Math.max(a.x, b.x)} y2={y} stroke={stroke} strokeWidth="1" opacity="0.65" />
                                <text x={Math.max(a.x, b.x) + 4} y={y - 3} fill={stroke} fontSize="10">{ratio}</text>
                            </g>
                        );
                    })}
                    <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={stroke} strokeWidth="1.3" />
                    {renderHandles(drawing, stroke, isSelected || isDraft, isDraft)}
                </g>
            );
        }
        if (drawing.kind === 'long-position' || drawing.kind === 'short-position') {
            const [aModel, bModel] = drawing.points;
            if (!aModel || !bModel) return null;
            const a = drawingPointToScreen(aModel);
            const b = drawingPointToScreen(bModel);
            if (!a || !b) return null;
            const stats = getPositionStats(aModel, bModel, drawing.kind);
            const stopScreen = drawingPointToScreen({ logical: aModel.logical, price: stats.stop });
            if (!stopScreen) return null;
            const right = Math.max(a.x, b.x);
            const left = Math.min(a.x, b.x);
            const width = Math.max(80, right - left);
            const entryY = a.y;
            const targetY = b.y;
            const stopY = stopScreen.y;
            const profitY = Math.min(entryY, targetY);
            const profitHeight = Math.max(4, Math.abs(targetY - entryY));
            const riskY = Math.min(entryY, stopY);
            const riskHeight = Math.max(4, Math.abs(stopY - entryY));
            const rewardPct = stats.entry === 0 ? 0 : ((stats.target - stats.entry) / stats.entry) * 100;
            const riskPct = stats.entry === 0 ? 0 : ((stats.stop - stats.entry) / stats.entry) * 100;
            return (
                <g key={drawing.id} {...commonProps}>
                    <rect x={left} y={profitY} width={width} height={profitHeight} fill="rgba(34,197,94,0.18)" stroke="rgba(34,197,94,0.75)" strokeWidth="1" />
                    <rect x={left} y={riskY} width={width} height={riskHeight} fill="rgba(239,68,68,0.18)" stroke="rgba(239,68,68,0.75)" strokeWidth="1" />
                    <line x1={left} y1={entryY} x2={left + width} y2={entryY} stroke="#facc15" strokeWidth="1.4" />
                    <line x1={left} y1={targetY} x2={left + width} y2={targetY} stroke="#22c55e" strokeWidth="1.2" strokeDasharray="4 3" />
                    <line x1={left} y1={stopY} x2={left + width} y2={stopY} stroke="#ef4444" strokeWidth="1.2" strokeDasharray="4 3" />
                    <rect x={left + 6} y={Math.min(profitY, riskY) + 6} width="154" height="58" rx="2" fill="rgba(17,17,17,0.92)" stroke="rgba(250,204,21,0.65)" />
                    <text x={left + 12} y={Math.min(profitY, riskY) + 21} fill="#f1f1f1" fontSize="11">{drawing.kind === 'long-position' ? measureLabels.longPosition : measureLabels.shortPosition}</text>
                    <text x={left + 12} y={Math.min(profitY, riskY) + 37} fill="#22c55e" fontSize="10">{measureLabels.target} {stats.target.toFixed(2)} ({rewardPct >= 0 ? '+' : ''}{rewardPct.toFixed(2)}%)</text>
                    <text x={left + 12} y={Math.min(profitY, riskY) + 51} fill="#ef4444" fontSize="10">{measureLabels.stop} {stats.stop.toFixed(2)} ({riskPct >= 0 ? '+' : ''}{riskPct.toFixed(2)}%) {measureLabels.riskReward} {stats.riskReward.toFixed(2)}</text>
                    {renderHandles(drawing, stroke, isSelected || isDraft, isDraft)}
                </g>
            );
        }
        if (['projection-forecast', 'bar-pattern', 'ghost-feed', 'sector'].includes(drawing.kind)) {
            const [aModel, bModel] = drawing.points;
            if (!aModel || !bModel) return null;
            const a = drawingPointToScreen(aModel);
            const b = drawingPointToScreen(bModel);
            if (!a || !b) return null;
            const x = Math.min(a.x, b.x);
            const y = Math.min(a.y, b.y);
            const width = Math.max(16, Math.abs(b.x - a.x));
            const heightBox = Math.max(20, Math.abs(b.y - a.y));
            const fill = drawing.kind === 'sector' ? 'rgba(96,165,250,0.12)' : 'rgba(34,197,94,0.14)';
            const label = drawing.kind.replace(/-/g, ' ');
            return (
                <g key={drawing.id} {...commonProps}>
                    <rect x={x - 6} y={y - 6} width={width + 12} height={heightBox + 12} fill="transparent" />
                    <rect x={x} y={y} width={width} height={heightBox} fill={fill} stroke={stroke} strokeWidth="1.3" strokeDasharray={drawing.kind === 'ghost-feed' ? '5 4' : undefined} />
                    <line x1={x} y1={a.y} x2={x + width} y2={a.y} stroke={stroke} strokeWidth="1" opacity="0.8" />
                    <text x={x + 6} y={y + 14} fill={stroke} fontSize="10">{label}</text>
                    {renderHandles(drawing, stroke, isSelected || isDraft, isDraft)}
                </g>
            );
        }
        if (drawing.kind === 'rectangle') {
            const [aModel, bModel] = drawing.points;
            if (!aModel || !bModel) return null;
            const a = drawingPointToScreen(aModel);
            const b = drawingPointToScreen(bModel);
            if (!a || !b) return null;
            return (
                <g key={drawing.id} {...commonProps}>
                    <rect x={Math.min(a.x, b.x) - 6} y={Math.min(a.y, b.y) - 6} width={Math.abs(b.x - a.x) + 12} height={Math.abs(b.y - a.y) + 12} fill="transparent" />
                    <rect x={Math.min(a.x, b.x)} y={Math.min(a.y, b.y)} width={Math.abs(b.x - a.x)} height={Math.abs(b.y - a.y)} fill="rgba(250,204,21,0.08)" stroke={stroke} strokeWidth="1.3" />
                    {renderHandles(drawing, stroke, isSelected || isDraft, isDraft)}
                </g>
            );
        }
        const path = drawing.points
            .map((p, idx) => {
                const screen = drawingPointToScreen(p);
                if (!screen) return null;
                return `${idx === 0 ? 'M' : 'L'} ${screen.x} ${screen.y}`;
            })
            .filter(Boolean)
            .join(' ');
        if (!path) return null;
        return (
            <g key={drawing.id} {...commonProps}>
                <path d={path} fill="none" stroke="transparent" strokeWidth="14" strokeLinecap="round" strokeLinejoin="round" />
                <path d={path} fill="none" stroke={stroke} strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
            </g>
        );
    };

    // Scroll handler for loading more
    const handleLogicalRangeChange = useCallback((range: LogicalRange | null) => {
        onVisibleLogicalRangeChangeRef.current?.(range);
        setDrawingViewportVersion((version) => version + 1);
        if (!range) return;
        if (!hasMoreRef.current || isLoadingMoreRef.current || loadingMoreRef.current) return;
        // When user scrolls near left edge (from < 5), load more data
        if (range.from < 5) {
            loadingMoreRef.current = true;
            onLoadMoreRef.current?.();
            // Reset flag after a short delay
            setTimeout(() => {
                loadingMoreRef.current = false;
            }, 500);
        }
    }, []);

    // Create chart only once (or when height changes)
    useEffect(() => {
        const container = containerRef.current;
        if (!container) return;

        // Clean up previous chart if any
        if (chartRef.current) {
            chartRef.current.remove();
        }

        const chart = createChart(container, {
            height,
            layout: {
                background: { type: ColorType.Solid, color: 'transparent' },
                textColor: '#cbd5e1',
            },
            grid: {
                vertLines: { color: 'rgba(148, 163, 184, 0.2)' },
                horzLines: { color: 'rgba(148, 163, 184, 0.2)' },
            },
            crosshair: {
                mode: CrosshairMode.Normal,
            },
            timeScale: {
                borderColor: 'rgba(148, 163, 184, 0.4)',
                timeVisible: true,
                secondsVisible: false,
            },
            rightPriceScale: {
                borderColor: 'rgba(148, 163, 184, 0.4)',
                autoScale: true,
                entireTextOnly: true,
                // Shrink the width of the right scale to give more space to the chart
                minimumWidth: 48,
            },
            handleScroll: {
                mouseWheel: true,
                pressedMouseMove: true,
                vertTouchDrag: false,
            },
            handleScale: {
                mouseWheel: true,
                pinch: true,
                axisPressedMouseMove: {
                    time: true,
                    price: true,
                },
            },
        });
        const overlayRefs = overlaySeriesRefs.current;

        const candleSeries = chart.addSeries(CandlestickSeries, {
            upColor: '#16a34a',
            downColor: '#ef4444',
            wickUpColor: '#16a34a',
            wickDownColor: '#ef4444',
            borderVisible: false,
            ...(priceFormatterRef.current
                ? { priceFormat: { type: 'custom', formatter: priceFormatterRef.current } }
                : {}),
        });

        const volumeSeries = chart.addSeries(HistogramSeries, {
            priceScaleId: '',
            color: '#60a5fa',
            priceFormat: {
                type: 'custom',
                minMove: 1,
                formatter: (price: number) => {
                    // Remove `.00` by truncating
                    return Math.floor(price).toString();
                },
            },
        });
        volumeSeries.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });

        chartRef.current = chart;
        candleSeriesRef.current = candleSeries;
        volumeSeriesRef.current = volumeSeries;
        // Mirror chart/candle APIs into state so render-time helpers
        // (drawingPointToScreen) can read them without touching refs.
        setChartApi(chart);
        setCandleSeriesApi(candleSeries);

        // Responsive resize (width always; height when fillParent)
        const resize = () => {
            if (!container || !chartRef.current) return;
            const nextWidth = container.clientWidth;
            const nextHeight = fillParent
                ? Math.max(120, container.clientHeight)
                : height;
            chartRef.current.applyOptions({
                width: nextWidth,
                height: nextHeight,
            });
            if (dinoTimeRef.current) {
                const x = chartRef.current.timeScale().timeToCoordinate(dinoTimeRef.current);
                const y = volumeSeriesRef.current?.priceToCoordinate(0) ?? null;
                if (x !== null && y !== null) {
                    setDinoPos({ left: x, top: y });
                }
            }
        };
        resize();
        const observer = new ResizeObserver(resize);
        observer.observe(container);

        // Subscribe to scroll events for infinite loading and crosshair hover
        const timeScale = chart.timeScale();
        timeScale.subscribeVisibleLogicalRangeChange(handleLogicalRangeChange);

        const handleCrosshairMove = (param: { time?: unknown; seriesData: Map<unknown, unknown> }) => {
            if (!onHoverCandleRef.current) return;
            if (!param || param.time === undefined) {
                onHoverCandleRef.current(null);
                return;
            }
            const candlePoint = param.seriesData.get(candleSeries) as { open: number; high: number; low: number; close: number } | undefined;
            const volumePoint = param.seriesData.get(volumeSeries) as { value: number } | undefined;
            if (!candlePoint) {
                onHoverCandleRef.current(null);
                return;
            }
            onHoverCandleRef.current({
                time: param.time as string | number,
                open: Number(candlePoint.open),
                high: Number(candlePoint.high),
                low: Number(candlePoint.low),
                close: Number(candlePoint.close),
                volume: volumePoint ? Number(volumePoint.value) : undefined,
            });
        };
        chart.subscribeCrosshairMove(handleCrosshairMove);

        return () => {
            observer.disconnect();
            timeScale.unsubscribeVisibleLogicalRangeChange(handleLogicalRangeChange);
            chart.unsubscribeCrosshairMove(handleCrosshairMove);
            overlayRefs.clear();
            chart.remove();
            chartRef.current = null;
            candleSeriesRef.current = null;
            volumeSeriesRef.current = null;
            setChartApi(null);
            setCandleSeriesApi(null);
        };
    }, [height, fillParent, handleLogicalRangeChange]);

    useEffect(() => {
        const chart = chartRef.current;
        if (!chart) return;

        const refs = overlaySeriesRefs.current;
        const activeIds = new Set(overlaySeries.map((series) => series.id));

        for (const [id, seriesRef] of refs) {
            if (!activeIds.has(id)) {
                chart.removeSeries(seriesRef);
                refs.delete(id);
            }
        }

        for (const series of overlaySeries) {
            let seriesRef = refs.get(series.id);
            if (!seriesRef) {
                seriesRef = chart.addSeries(LineSeries, {
                    color: series.color,
                    lineWidth: 2,
                    priceLineVisible: false,
                    lastValueVisible: false,
                    crosshairMarkerVisible: false,
                    ...(priceFormatterRef.current
                        ? { priceFormat: { type: 'custom' as const, formatter: priceFormatterRef.current } }
                        : {}),
                });
                refs.set(series.id, seriesRef);
            } else {
                seriesRef.applyOptions({ color: series.color });
            }
            seriesRef.setData(series.data);
        }
    }, [overlaySeries]);

    useEffect(() => {
        if (!candleSeriesRef.current) return;
        if (!priceFormatter) return;
        candleSeriesRef.current.applyOptions({
            priceFormat: { type: 'custom', formatter: priceFormatter },
        });
    }, [priceFormatter]);


    // Update data without recreating chart - preserve scroll position when loading more
    useEffect(() => {
        if (!candleSeriesRef.current || !volumeSeriesRef.current || !chartRef.current) return;
        if (data.length === 0) return;

        const showDino = !hasMoreRef.current && data.length > 0;
        const dinoTime = showDino ? data[0].date : null;
        dinoTimeRef.current = dinoTime;

        const timeScale = chartRef.current.timeScale();
        const currentRange = timeScale.getVisibleLogicalRange();
        const prevLength = prevDataLength;
        const newLength = data.length;

        // Calculate how many new candles were prepended
        const prependedCount = prevLength > 0 ? newLength - prevLength : 0;

        const candleData: CandlestickData[] = data.map((d, idx) => {
            const isDino = showDino && idx === 0;
            const transparent = 'rgba(0,0,0,0)';
            return {
                time: d.date,
                open: Number(d.open),
                high: Number(d.high),
                low: Number(d.low),
                close: Number(d.close),
                color: isDino ? transparent : undefined,
                borderColor: isDino ? transparent : undefined,
                wickColor: isDino ? transparent : undefined,
            };
        });

        const volumeData: HistogramData[] = data.map((d, idx) => {
            const isDino = showDino && idx === 0;
            return {
                time: d.date,
                value: Number(isDino ? 0 : d.volume || 0),
                color: isDino
                    ? 'rgba(0,0,0,0)'
                    : d.close >= d.open
                        ? 'rgba(22, 163, 74, 0.55)'
                        : 'rgba(239, 68, 68, 0.55)',
            };
        });

        candleSeriesRef.current.setData(candleData);
        volumeSeriesRef.current.setData(volumeData);

        // Update reference for next comparison
        setPrevDataLength(newLength);

        if (showDino && dinoTime) {
            const x = timeScale.timeToCoordinate(dinoTime);
            const y = volumeSeriesRef.current?.priceToCoordinate(0) ?? null;
            if (x !== null && y !== null) {
                setDinoPos({ left: x, top: y });
            } else {
                setDinoPos(null);
            }
        } else {
            setDinoPos(null);
        }

        if (resetPendingRef.current) {
            resetPendingRef.current = false;
            timeScale.fitContent();
            return;
        }

        // If we had a visible range AND new data was prepended, shift the range
        if (currentRange && currentRange.from !== null && currentRange.to !== null && prependedCount > 0) {
            // Shift the visible range by the number of prepended candles
            requestAnimationFrame(() => {
                timeScale.setVisibleLogicalRange({
                    from: currentRange.from + prependedCount,
                    to: currentRange.to + prependedCount,
                });
            });
        } else if (prevLength === 0) {
            // First load - zoom in to latest candles instead of showing everything
            const targetVisible = isMobileViewport ? 15 : 40;

            if (newLength > targetVisible) {
                timeScale.setVisibleLogicalRange({
                    from: newLength - targetVisible,
                    to: newLength + 2, // adding small padding to the right
                });
            } else {
                timeScale.fitContent();
            }
        }
    }, [data, hasMore, isMobileViewport, prevDataLength]);

    // Track if user is at the left edge (for showing dino)
    const [isAtLeftEdge, setIsAtLeftEdge] = useState(false);

    useEffect(() => {
        if (!chartRef.current) return;
        const timeScale = chartRef.current.timeScale();

        const updateDinoPosition = () => {
            if (!chartRef.current || hasMoreRef.current || data.length === 0 || !dinoTimeRef.current) {
                setDinoPos(null);
                return;
            }
            const x = chartRef.current.timeScale().timeToCoordinate(dinoTimeRef.current);
            const y = volumeSeriesRef.current?.priceToCoordinate(0) ?? null;
            if (x === null || y === null) {
                setDinoPos(null);
                return;
            }
            setDinoPos({ left: x, top: y });
        };

        const getLeftPaddingBars = () => {
            const barSpacing = timeScale.options().barSpacing ?? 6;
            const widthPx = dinoSize?.width ?? 80;
            const paddingPx = widthPx / 2 + 50; // half width + extra gutter
            return Math.max(2, Math.ceil(paddingPx / barSpacing));
        };

        const checkLeftEdge = (range: { from: number; to: number } | null) => {
            if (!range) return;
            const leftPaddingBars = getLeftPaddingBars();

            // Check if at left edge
            const atEdge = range.from < -leftPaddingBars + 2;
            setIsAtLeftEdge(atEdge);

            // Prevent scrolling past left edge when no more data
            if (!hasMoreRef.current && range.from < -leftPaddingBars) {
                // Clamp with left padding so the dinosaur candle is fully visible
                const windowSize = range.to - range.from;
                requestAnimationFrame(() => {
                    timeScale.setVisibleLogicalRange({
                        from: -leftPaddingBars,
                        to: -leftPaddingBars + windowSize,
                    });
                });
            }

            updateDinoPosition();
        };

        timeScale.subscribeVisibleLogicalRangeChange(checkLeftEdge);
        updateDinoPosition();
        const currentRange = timeScale.getVisibleLogicalRange();
        if (currentRange) {
            checkLeftEdge(currentRange);
        }
        return () => {
            timeScale.unsubscribeVisibleLogicalRangeChange(checkLeftEdge);
        };
    }, [data.length, hasMore, dinoSize]); // Re-subscribe when data changes

    const handleTouchInspect = useCallback((event: PointerEvent<HTMLDivElement>) => {
        if (event.pointerType === 'mouse') return;
        if (drawingTool !== 'cursor' && drawingTool !== 'crosshair') return;
        const chart = chartRef.current;
        if (!chart || data.length === 0) return;

        const rect = event.currentTarget.getBoundingClientRect();
        const x = event.clientX - rect.left;
        const logical = chart.timeScale().coordinateToLogical(x);
        if (logical === null) return;

        const index = Math.max(0, Math.min(data.length - 1, Math.round(Number(logical))));
        const candle = data[index];
        if (!candle) return;

        const inspectText = `${candle.date} O ${candle.open} H ${candle.high} L ${candle.low} C ${candle.close}`;
        setTouchInspectText(inspectText);
        onHoverCandleRef.current?.({
            time: candle.date,
            open: Number(candle.open),
            high: Number(candle.high),
            low: Number(candle.low),
            close: Number(candle.close),
            volume: candle.volume ? Number(candle.volume) : undefined,
        });
    }, [data, drawingTool]);

    return (
        <div
            className={`relative w-full min-w-0 ${fillParent ? "h-full min-h-0" : ""}`}
            onPointerDown={handleTouchInspect}
        >
            <div
                ref={containerRef}
                className={`w-full min-w-0 ${fillParent ? "h-full" : ""} ${className ?? ""}`}
            />
            <div className="sr-only" aria-live="polite">{touchInspectText}</div>
            <svg
                className={`absolute inset-0 z-10 h-full w-full ${drawingTool === 'crosshair' ? 'pointer-events-none' : drawingTool === 'cursor' ? 'cursor-default' : 'cursor-crosshair'}`}
                onPointerDown={handleDrawingPointerDown}
                onPointerMove={handleDrawingPointerMove}
                onPointerUp={handleDrawingPointerUp}
                onPointerCancel={handleDrawingPointerUp}
            >
                {drawingHistory.drawings.map((drawing) => renderDrawing(drawing))}
                {draftDrawing ? renderDrawing(draftDrawing, true) : null}
            </svg>
            {isLoadingMore && (
                <div className="absolute top-2 left-2 flex items-center gap-2 bg-background/80 backdrop-blur-sm px-3 py-1.5 rounded-lg border border-border/50 text-sm text-muted-foreground">
                    <div className="w-4 h-4 border-2 border-primary border-t-transparent rounded-full animate-spin" />
                    {t('action.loadingMore', language) || 'Loading more...'}
                </div>
            )}
            {!hasMore && data.length > 0 && isAtLeftEdge && !isLoadingMore && dinoPos !== null && (
                <div
                    className="absolute pointer-events-none"
                    style={{
                        left: `${dinoPos.left - 45}px`,
                        top: `${dinoPos.top}px`,
                        transform: 'translate(-50%, -100%)',
                    }}
                >
                    <img
                        ref={dinoImgRef}
                        src="/dino-end.png"
                        alt={t('action.noMoreData', language) || 'No more data'}
                        className="h-32 w-auto"
                        onLoad={(e) => {
                            const rect = e.currentTarget.getBoundingClientRect();
                            setDinoSize({ width: rect.width, height: rect.height });
                        }}
                    />
                </div>
            )}
        </div>
    );
}
