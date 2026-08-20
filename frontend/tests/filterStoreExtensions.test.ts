import assert from 'node:assert/strict';

const storage = new Map<string, string>();

Object.defineProperty(globalThis, 'localStorage', {
    value: {
        getItem: (key: string) => storage.get(key) ?? null,
        setItem: (key: string, value: string) => storage.set(key, value),
        removeItem: (key: string) => storage.delete(key),
        clear: () => storage.clear(),
    },
    configurable: true,
});

Object.defineProperty(globalThis, 'crypto', {
    value: {
        randomUUID: () => 'preset-1',
    },
    configurable: true,
});

const { useFilterStore } = await import('../src/lib/store/filterStore');

const store = useFilterStore.getState();
store.reset();

store.setVolumeFilter({ min: 1000000 });
store.setPriceChangeFilter({ period: '1m', min: -5, max: 10 });
store.setFreeFloatFilter({ min: 20, max: 80 });
store.setRSIFilter({ min: 30, max: 70 });
store.setMAFilter({ type: 'SMA_20', direction: 'above' });
store.setMACDFilter({ signal: 'bullish' });
store.setBBFilter({ position: 'between' });
store.setPSFilter({ min: 1 });
store.setDividendYieldFilter({ max: 6 });

let state = useFilterStore.getState();
assert.deepEqual(state.volumeFilter, { min: 1000000 });
assert.deepEqual(state.priceChangeFilter, { period: '1m', min: -5, max: 10 });
assert.equal(state.getActiveFilterCount(), 9);
assert.equal(state.hasActiveFilters(), true);

state.savePreset('Momentum');
state = useFilterStore.getState();
assert.equal(state.presets.length, 1);
assert.equal(state.presets[0].name, 'Momentum');
assert.ok(storage.get('screener_filter_presets')?.includes('Momentum'));

state.reset();
assert.equal(useFilterStore.getState().hasActiveFilters(), false);

useFilterStore.getState().loadPreset('preset-1');
state = useFilterStore.getState();
assert.deepEqual(state.priceChangeFilter, { period: '1m', min: -5, max: 10 });
assert.deepEqual(state.bbFilter, { position: 'between' });

state.deletePreset('preset-1');
assert.equal(useFilterStore.getState().presets.length, 0);

console.log('filter store extension coverage ok');
