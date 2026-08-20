import assert from 'node:assert/strict';
import {
    addDrawingToHistory,
    clearDrawingHistory,
    createDrawingHistory,
    deleteSelectedDrawing,
    redoDrawingHistory,
    selectDrawing,
    moveSelectedDrawing,
    undoDrawingHistory,
    updateDrawingPoint,
} from '../src/lib/chartDrawing/drawingHistory';
import type { ChartDrawing } from '../src/lib/chartDrawing/drawingHistory';
import { CHART_DRAWING_TOOL_GROUPS, getDrawingKindForTool } from '../src/lib/chartDrawing/toolCatalog';
import { getMeasureStats, getPositionStats } from '../src/lib/chartDrawing/metrics';

const line: ChartDrawing = {
    id: 'line-1',
    kind: 'trend-line',
    points: [{ logical: 10, price: 20 }, { logical: 80, price: 100 }],
};

const horizontal: ChartDrawing = {
    id: 'h-1',
    kind: 'horizontal-line',
    points: [{ logical: 0, price: 40 }],
};

let state = createDrawingHistory();
state = addDrawingToHistory(state, line);
state = addDrawingToHistory(state, horizontal);

assert.equal(state.drawings.length, 2);
assert.equal(state.selectedDrawingId, 'h-1');
assert.equal(state.undoStack.length, 2);

state = selectDrawing(state, 'line-1');
state = deleteSelectedDrawing(state);

assert.deepEqual(state.drawings.map((drawing) => drawing.id), ['h-1']);
assert.equal(state.selectedDrawingId, null);

state = undoDrawingHistory(state);
assert.deepEqual(state.drawings.map((drawing) => drawing.id), ['line-1', 'h-1']);
assert.equal(state.selectedDrawingId, 'line-1');

state = moveSelectedDrawing(state, { logical: 5, price: -10 });
assert.deepEqual(state.drawings[0].points, [{ logical: 15, price: 10 }, { logical: 85, price: 90 }]);
assert.equal(state.undoStack.length, 3);

state = undoDrawingHistory(state);
assert.deepEqual(state.drawings[0].points, [{ logical: 10, price: 20 }, { logical: 80, price: 100 }]);

state = redoDrawingHistory(state);
assert.deepEqual(state.drawings[0].points, [{ logical: 15, price: 10 }, { logical: 85, price: 90 }]);

state = deleteSelectedDrawing(state);
assert.deepEqual(state.drawings.map((drawing) => drawing.id), ['h-1']);

state = clearDrawingHistory(state);
assert.equal(state.drawings.length, 0);
assert.equal(state.undoStack.length, 5);

state = undoDrawingHistory(state);
assert.deepEqual(state.drawings.map((drawing) => drawing.id), ['h-1']);

const endpointState = addDrawingToHistory(createDrawingHistory(), line);
const endpointMoved = updateDrawingPoint(endpointState, 'line-1', 1, { logical: 95, price: 110 });
assert.deepEqual(endpointMoved.drawings[0].points, [{ logical: 10, price: 20 }, { logical: 95, price: 110 }]);
assert.equal(endpointMoved.selectedDrawingId, 'line-1');
assert.equal(endpointMoved.undoStack.length, 2);
assert.deepEqual(undoDrawingHistory(endpointMoved).drawings[0].points, line.points);

assert.deepEqual(
    CHART_DRAWING_TOOL_GROUPS.map((group) => group.labelKey),
    [
        'chart.drawing.group.lines',
        'chart.drawing.group.channels',
        'chart.drawing.group.fibonacci',
        'chart.drawing.group.forecasting',
        'chart.drawing.group.annotation',
    ],
);
assert.equal(CHART_DRAWING_TOOL_GROUPS.find((group) => group.labelKey === 'chart.drawing.group.fibonacci')?.tools.length, 10);
assert.equal(CHART_DRAWING_TOOL_GROUPS.find((group) => group.labelKey === 'chart.drawing.group.forecasting')?.tools.length, 7);
assert.equal(getDrawingKindForTool('fib-retracement'), 'fib-retracement');
assert.equal(getDrawingKindForTool('long-position'), 'long-position');
assert.ok(CHART_DRAWING_TOOL_GROUPS.every((group) => group.iconKey));
assert.ok(CHART_DRAWING_TOOL_GROUPS.flatMap((group) => group.tools).every((tool) => tool.iconKey));
assert.deepEqual(getMeasureStats({ logical: 10, price: 100 }, { logical: 15, price: 112 }), {
    bars: 5,
    priceDelta: 12,
    percentDelta: 12,
});
assert.deepEqual(getPositionStats({ logical: 10, price: 100 }, { logical: 20, price: 120 }, 'long-position'), {
    entry: 100,
    target: 120,
    stop: 90,
    riskReward: 2,
});

console.log('drawingHistory behavior ok');
