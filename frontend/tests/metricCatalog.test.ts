import assert from 'node:assert';
import { METRIC_CATALOG, METRIC_BY_KEY, PILLAR_ORDER } from '../src/lib/screener/metricCatalog';

// keys are unique
const keys = METRIC_CATALOG.map((m) => m.key);
assert.strictEqual(new Set(keys).size, keys.length, 'metric keys must be unique');

// every metric has label + note keys + valid pillar/chart
for (const m of METRIC_CATALOG) {
  assert.ok(m.labelKey && m.noteKey, `${m.key} missing i18n keys`);
  assert.ok(PILLAR_ORDER.includes(m.pillar), `${m.key} invalid pillar`);
  assert.ok(['bar', 'line'].includes(m.chart), `${m.key} invalid chart`);
}

// lookup map agrees with array
assert.strictEqual(METRIC_BY_KEY['roe'].pillar, 'business');
assert.strictEqual(METRIC_BY_KEY['market_cap'].chart, 'bar');

console.log('metricCatalog tests passed');
