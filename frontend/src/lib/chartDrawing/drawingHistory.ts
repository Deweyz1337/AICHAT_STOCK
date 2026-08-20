export type ChartDrawingPoint = { logical: number; price: number };

export type ChartDrawingKind =
    | 'trend-line'
    | 'ray'
    | 'info-line'
    | 'extended-line'
    | 'trend-angle'
    | 'horizontal-line'
    | 'horizontal-ray'
    | 'vertical-line'
    | 'cross-line'
    | 'parallel-channel'
    | 'regression-trend'
    | 'flat-top-bottom'
    | 'disjoint-channel'
    | 'fib-retracement'
    | 'trend-based-fib-extension'
    | 'fib-channel'
    | 'fib-time-zone'
    | 'fib-speed-resistance-fan'
    | 'trend-based-fib-time'
    | 'fib-circles'
    | 'fib-spiral'
    | 'fib-speed-resistance-arcs'
    | 'fib-wedge'
    | 'pitchfan'
    | 'long-position'
    | 'short-position'
    | 'projection-forecast'
    | 'bar-pattern'
    | 'ghost-feed'
    | 'sector'
    | 'rectangle'
    | 'measure'
    | 'freehand';

export type ChartDrawingTool =
    | 'cursor'
    | 'crosshair'
    | ChartDrawingKind
    | 'clear-all';

export type ChartDrawingAction = 'undo' | 'redo' | 'delete-selected' | 'clear-all';

export type ChartDrawing =
    | { id: string; kind: Exclude<ChartDrawingKind, 'freehand'>; points: ChartDrawingPoint[] }
    | { id: string; kind: 'freehand'; points: ChartDrawingPoint[] };

type DrawingSnapshot = {
    drawings: ChartDrawing[];
    selectedDrawingId: string | null;
};

export type DrawingHistoryState = DrawingSnapshot & {
    undoStack: DrawingSnapshot[];
    redoStack: DrawingSnapshot[];
};

function snapshot(state: DrawingHistoryState): DrawingSnapshot {
    return {
        drawings: state.drawings,
        selectedDrawingId: state.selectedDrawingId,
    };
}

function commitHistory(
    state: DrawingHistoryState,
    drawings: ChartDrawing[],
    selectedDrawingId: string | null,
): DrawingHistoryState {
    return {
        drawings,
        selectedDrawingId,
        undoStack: [...state.undoStack, snapshot(state)],
        redoStack: [],
    };
}

export function createDrawingHistory(): DrawingHistoryState {
    return {
        drawings: [],
        selectedDrawingId: null,
        undoStack: [],
        redoStack: [],
    };
}

export function addDrawingToHistory(state: DrawingHistoryState, drawing: ChartDrawing): DrawingHistoryState {
    return commitHistory(state, [...state.drawings, drawing], drawing.id);
}

export function selectDrawing(state: DrawingHistoryState, drawingId: string | null): DrawingHistoryState {
    return {
        ...state,
        selectedDrawingId: state.drawings.some((drawing) => drawing.id === drawingId) ? drawingId : null,
    };
}

export function deleteSelectedDrawing(state: DrawingHistoryState): DrawingHistoryState {
    if (!state.selectedDrawingId) return state;
    const nextDrawings = state.drawings.filter((drawing) => drawing.id !== state.selectedDrawingId);
    return commitHistory(state, nextDrawings, null);
}

export function moveSelectedDrawing(state: DrawingHistoryState, delta: ChartDrawingPoint): DrawingHistoryState {
    if (!state.selectedDrawingId) return state;
    if (delta.logical === 0 && delta.price === 0) return state;
    const nextDrawings = state.drawings.map((drawing) => {
        if (drawing.id !== state.selectedDrawingId) return drawing;
        return {
            ...drawing,
            points: drawing.points.map((point) => ({
                logical: point.logical + delta.logical,
                price: point.price + delta.price,
            })),
        };
    });
    return commitHistory(state, nextDrawings, state.selectedDrawingId);
}

export function updateDrawingPoint(
    state: DrawingHistoryState,
    drawingId: string,
    pointIndex: number,
    point: ChartDrawingPoint,
): DrawingHistoryState {
    const target = state.drawings.find((drawing) => drawing.id === drawingId);
    if (!target || pointIndex < 0 || pointIndex >= target.points.length) return state;
    const nextDrawings = state.drawings.map((drawing) => {
        if (drawing.id !== drawingId) return drawing;
        return {
            ...drawing,
            points: drawing.points.map((current, index) => index === pointIndex ? point : current),
        };
    });
    return commitHistory(state, nextDrawings, drawingId);
}

export function clearDrawingHistory(state: DrawingHistoryState): DrawingHistoryState {
    if (state.drawings.length === 0) return state;
    return commitHistory(state, [], null);
}

export function undoDrawingHistory(state: DrawingHistoryState): DrawingHistoryState {
    const previous = state.undoStack.at(-1);
    if (!previous) return state;
    return {
        drawings: previous.drawings,
        selectedDrawingId: previous.selectedDrawingId,
        undoStack: state.undoStack.slice(0, -1),
        redoStack: [snapshot(state), ...state.redoStack],
    };
}

export function redoDrawingHistory(state: DrawingHistoryState): DrawingHistoryState {
    const next = state.redoStack[0];
    if (!next) return state;
    return {
        drawings: next.drawings,
        selectedDrawingId: next.selectedDrawingId,
        undoStack: [...state.undoStack, snapshot(state)],
        redoStack: state.redoStack.slice(1),
    };
}
