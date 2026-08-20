import assert from 'node:assert';
import { formatBarTime } from '../src/components/statistics/statisticsViewModels';

// Naive timestamp (already session-local) — sliced as-is, no shift.
assert.strictEqual(formatBarTime('2026-06-02T09:15:00'), '09:15', 'naive ISO');
assert.strictEqual(formatBarTime('2026-06-02 09:15:00'), '09:15', 'naive space-separated');

// UTC timestamps — shifted to Vietnam time (UTC+7).
assert.strictEqual(formatBarTime('2026-06-02T02:15:00+00:00'), '09:15', 'UTC offset → VN');
assert.strictEqual(formatBarTime('2026-06-02T02:15:00Z'), '09:15', 'UTC Z → VN');

// Day-boundary wrap when shifting forward.
assert.strictEqual(formatBarTime('2026-06-02T20:00:00Z'), '03:00', 'UTC night → next-day VN morning');

// Non-UTC explicit offset — converted to the real instant then to VN.
// 09:15+07:00 is already VN, so it stays 09:15.
assert.strictEqual(formatBarTime('2026-06-02T09:15:00+07:00'), '09:15', 'explicit +07:00');

// Empty / nullish.
assert.strictEqual(formatBarTime(''), '', 'empty');
assert.strictEqual(formatBarTime(null), '', 'null');
assert.strictEqual(formatBarTime(undefined), '', 'undefined');

console.log('formatBarTime timezone tests passed');
