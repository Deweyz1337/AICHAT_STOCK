import { create } from 'zustand'
import type { PriceChangeFilter, MAFilter, MACDFilter, BBFilter, FilterPreset } from '../../types/stock'

export interface RangeFilter {
    min?: number
    max?: number
}

const PRESETS_STORAGE_KEY = 'screener_filter_presets'

interface FilterState {
    // Filter values (arrays for multi-select)
    exchange?: string[]

    // ICB Levels (ID-based filtering)
    icb_level1?: string  // ICB Level ID
    icb_level2?: string
    icb_level3?: string
    icb_level4?: string

    // Legacy (deprecated)
    sector__code?: string
    industry__code?: string[]

    // Range filters (min/max values)
    peFilter?: RangeFilter
    pbFilter?: RangeFilter
    roeFilter?: RangeFilter
    roaFilter?: RangeFilter
    marketCapFilter?: RangeFilter

    // New basic filters
    volumeFilter?: RangeFilter
    priceChangeFilter?: PriceChangeFilter
    freeFloatFilter?: RangeFilter

    // Technical indicators
    rsiFilter?: RangeFilter
    maFilter?: MAFilter
    macdFilter?: MACDFilter
    bbFilter?: BBFilter

    // Extended ratios
    epsFilter?: RangeFilter
    psFilter?: RangeFilter
    evEbitdaFilter?: RangeFilter
    pegFilter?: RangeFilter
    debtEquityFilter?: RangeFilter
    grossMarginFilter?: RangeFilter
    netMarginFilter?: RangeFilter
    revenueGrowthFilter?: RangeFilter
    profitGrowthFilter?: RangeFilter
    currentRatioFilter?: RangeFilter
    dividendYieldFilter?: RangeFilter

    // Presets
    presets: FilterPreset[]

    // Search and ordering
    searchTerm: string
    ordering?: string

    // Actions
    setSearchTerm: (term: string) => void
    setExchange: (exchange: string) => void
    setExchanges: (exchanges: string[]) => void

    // ICB Level Actions (now using IDs)
    setICBLevel1: (id: string | null) => void
    setICBLevel2: (id: string | null) => void
    setICBLevel3: (id: string | null) => void
    setICBLevel4: (id: string | null) => void

    // Legacy (deprecated)
    setSector: (code: string | null) => void
    setIndustry: (code: string) => void

    // Range filter actions
    setPEFilter: (filter: RangeFilter | undefined) => void
    setPBFilter: (filter: RangeFilter | undefined) => void
    setROEFilter: (filter: RangeFilter | undefined) => void
    setROAFilter: (filter: RangeFilter | undefined) => void
    setMarketCapFilter: (filter: RangeFilter | undefined) => void

    // New filter actions
    setVolumeFilter: (filter: RangeFilter | undefined) => void
    setPriceChangeFilter: (filter: PriceChangeFilter | undefined) => void
    setFreeFloatFilter: (filter: RangeFilter | undefined) => void
    setRSIFilter: (filter: RangeFilter | undefined) => void
    setMAFilter: (filter: MAFilter | undefined) => void
    setMACDFilter: (filter: MACDFilter | undefined) => void
    setBBFilter: (filter: BBFilter | undefined) => void
    setEPSFilter: (filter: RangeFilter | undefined) => void
    setPSFilter: (filter: RangeFilter | undefined) => void
    setEVEbitdaFilter: (filter: RangeFilter | undefined) => void
    setPEGFilter: (filter: RangeFilter | undefined) => void
    setDebtEquityFilter: (filter: RangeFilter | undefined) => void
    setGrossMarginFilter: (filter: RangeFilter | undefined) => void
    setNetMarginFilter: (filter: RangeFilter | undefined) => void
    setRevenueGrowthFilter: (filter: RangeFilter | undefined) => void
    setProfitGrowthFilter: (filter: RangeFilter | undefined) => void
    setCurrentRatioFilter: (filter: RangeFilter | undefined) => void
    setDividendYieldFilter: (filter: RangeFilter | undefined) => void

    // Preset actions
    savePreset: (name: string) => void
    loadPreset: (id: string) => void
    deletePreset: (id: string) => void

    setOrdering: (ordering?: string) => void
    reset: (keepSearch?: boolean) => void
    hasActiveFilters: () => boolean
    getActiveFilterCount: () => number
}

type FilterStateSnapshot = Pick<
    FilterState,
    | 'exchange'
    | 'icb_level1'
    | 'icb_level2'
    | 'icb_level3'
    | 'icb_level4'
    | 'sector__code'
    | 'industry__code'
    | 'peFilter'
    | 'pbFilter'
    | 'roeFilter'
    | 'roaFilter'
    | 'marketCapFilter'
    | 'volumeFilter'
    | 'priceChangeFilter'
    | 'freeFloatFilter'
    | 'rsiFilter'
    | 'maFilter'
    | 'macdFilter'
    | 'bbFilter'
    | 'epsFilter'
    | 'psFilter'
    | 'evEbitdaFilter'
    | 'pegFilter'
    | 'debtEquityFilter'
    | 'grossMarginFilter'
    | 'netMarginFilter'
    | 'revenueGrowthFilter'
    | 'profitGrowthFilter'
    | 'currentRatioFilter'
    | 'dividendYieldFilter'
>

const countActiveFilters = (state: FilterStateSnapshot) => {
    const hasRange = (filter?: RangeFilter) =>
        filter != null && (filter.min != null || filter.max != null)

    let count = 0
    if (state.exchange?.length) count += 1
    if (state.icb_level1) count += 1
    if (state.icb_level2) count += 1
    if (state.icb_level3) count += 1
    if (state.icb_level4) count += 1
    if (state.sector__code) count += 1
    if (state.industry__code?.length) count += 1
    if (hasRange(state.peFilter)) count += 1
    if (hasRange(state.pbFilter)) count += 1
    if (hasRange(state.roeFilter)) count += 1
    if (hasRange(state.roaFilter)) count += 1
    if (hasRange(state.marketCapFilter)) count += 1
    if (hasRange(state.volumeFilter)) count += 1
    if (state.priceChangeFilter) count += 1
    if (hasRange(state.freeFloatFilter)) count += 1
    if (hasRange(state.rsiFilter)) count += 1
    if (state.maFilter) count += 1
    if (state.macdFilter) count += 1
    if (state.bbFilter) count += 1
    if (hasRange(state.epsFilter)) count += 1
    if (hasRange(state.psFilter)) count += 1
    if (hasRange(state.evEbitdaFilter)) count += 1
    if (hasRange(state.pegFilter)) count += 1
    if (hasRange(state.debtEquityFilter)) count += 1
    if (hasRange(state.grossMarginFilter)) count += 1
    if (hasRange(state.netMarginFilter)) count += 1
    if (hasRange(state.revenueGrowthFilter)) count += 1
    if (hasRange(state.profitGrowthFilter)) count += 1
    if (hasRange(state.currentRatioFilter)) count += 1
    if (hasRange(state.dividendYieldFilter)) count += 1

    return count
}

export const useFilterStore = create<FilterState>((set, get) => ({
    // Initial state
    searchTerm: '',
    presets: _loadPresets(),

    // Actions
    setSearchTerm: (searchTerm) => set({ searchTerm }),

    setExchange: (exchange) => set((state) => {
        const current = state.exchange || []
        const updated = current.includes(exchange)
            ? current.filter(e => e !== exchange)
            : [...current, exchange]
        return { exchange: updated.length > 0 ? updated : undefined }
    }),

    setExchanges: (exchanges) => set({
        exchange: exchanges.length > 0 ? exchanges : undefined
    }),

    // ICB Level setters - when higher level changes, clear lower levels
    setICBLevel1: (id) => set({
        icb_level1: id || undefined,
        icb_level2: undefined,
        icb_level3: undefined,
        icb_level4: undefined,
    }),

    setICBLevel2: (id) => set({
        icb_level2: id || undefined,
        icb_level3: undefined,
        icb_level4: undefined,
    }),

    setICBLevel3: (id) => set({
        icb_level3: id || undefined,
        icb_level4: undefined,
    }),

    setICBLevel4: (id) => set({
        icb_level4: id || undefined,
    }),

    // Legacy setters (deprecated - use ICB levels instead)
    setSector: (sector__code) => set({ sector__code: sector__code || undefined, industry__code: undefined }),

    setIndustry: (code) => set((state) => {
        const current = state.industry__code || []
        const updated = current.includes(code)
            ? current.filter(c => c !== code)
            : [...current, code]
        return { industry__code: updated.length > 0 ? updated : undefined }
    }),

    // Range filter setters
    setPEFilter: (peFilter) => set({ peFilter }),
    setPBFilter: (pbFilter) => set({ pbFilter }),
    setROEFilter: (roeFilter) => set({ roeFilter }),
    setROAFilter: (roaFilter) => set({ roaFilter }),
    setMarketCapFilter: (marketCapFilter) => set({ marketCapFilter }),

    // New filter setters
    setVolumeFilter: (volumeFilter) => set({ volumeFilter }),
    setPriceChangeFilter: (priceChangeFilter) => set({ priceChangeFilter }),
    setFreeFloatFilter: (freeFloatFilter) => set({ freeFloatFilter }),
    setRSIFilter: (rsiFilter) => set({ rsiFilter }),
    setMAFilter: (maFilter) => set({ maFilter }),
    setMACDFilter: (macdFilter) => set({ macdFilter }),
    setBBFilter: (bbFilter) => set({ bbFilter }),
    setEPSFilter: (epsFilter) => set({ epsFilter }),
    setPSFilter: (psFilter) => set({ psFilter }),
    setEVEbitdaFilter: (evEbitdaFilter) => set({ evEbitdaFilter }),
    setPEGFilter: (pegFilter) => set({ pegFilter }),
    setDebtEquityFilter: (debtEquityFilter) => set({ debtEquityFilter }),
    setGrossMarginFilter: (grossMarginFilter) => set({ grossMarginFilter }),
    setNetMarginFilter: (netMarginFilter) => set({ netMarginFilter }),
    setRevenueGrowthFilter: (revenueGrowthFilter) => set({ revenueGrowthFilter }),
    setProfitGrowthFilter: (profitGrowthFilter) => set({ profitGrowthFilter }),
    setCurrentRatioFilter: (currentRatioFilter) => set({ currentRatioFilter }),
    setDividendYieldFilter: (dividendYieldFilter) => set({ dividendYieldFilter }),

    // Preset actions
    savePreset: (name) => set((state) => {
        const snapshot: Record<string, unknown> = {}
        if (state.exchange) snapshot.exchange = state.exchange
        if (state.icb_level1) snapshot.icb_level1 = state.icb_level1
        if (state.icb_level2) snapshot.icb_level2 = state.icb_level2
        if (state.icb_level3) snapshot.icb_level3 = state.icb_level3
        if (state.icb_level4) snapshot.icb_level4 = state.icb_level4
        if (state.peFilter) snapshot.peFilter = state.peFilter
        if (state.pbFilter) snapshot.pbFilter = state.pbFilter
        if (state.roeFilter) snapshot.roeFilter = state.roeFilter
        if (state.roaFilter) snapshot.roaFilter = state.roaFilter
        if (state.marketCapFilter) snapshot.marketCapFilter = state.marketCapFilter
        if (state.volumeFilter) snapshot.volumeFilter = state.volumeFilter
        if (state.priceChangeFilter) snapshot.priceChangeFilter = state.priceChangeFilter
        if (state.freeFloatFilter) snapshot.freeFloatFilter = state.freeFloatFilter
        if (state.rsiFilter) snapshot.rsiFilter = state.rsiFilter
        if (state.maFilter) snapshot.maFilter = state.maFilter
        if (state.macdFilter) snapshot.macdFilter = state.macdFilter
        if (state.bbFilter) snapshot.bbFilter = state.bbFilter
        if (state.epsFilter) snapshot.epsFilter = state.epsFilter
        if (state.psFilter) snapshot.psFilter = state.psFilter
        if (state.evEbitdaFilter) snapshot.evEbitdaFilter = state.evEbitdaFilter
        if (state.pegFilter) snapshot.pegFilter = state.pegFilter
        if (state.debtEquityFilter) snapshot.debtEquityFilter = state.debtEquityFilter
        if (state.grossMarginFilter) snapshot.grossMarginFilter = state.grossMarginFilter
        if (state.netMarginFilter) snapshot.netMarginFilter = state.netMarginFilter
        if (state.revenueGrowthFilter) snapshot.revenueGrowthFilter = state.revenueGrowthFilter
        if (state.profitGrowthFilter) snapshot.profitGrowthFilter = state.profitGrowthFilter
        if (state.currentRatioFilter) snapshot.currentRatioFilter = state.currentRatioFilter
        if (state.dividendYieldFilter) snapshot.dividendYieldFilter = state.dividendYieldFilter

        const preset: FilterPreset = {
            id: crypto.randomUUID(),
            name,
            filters: snapshot,
            createdAt: Date.now(),
        }
        const updatedPresets = [...state.presets, preset]
        _savePresets(updatedPresets)
        return { presets: updatedPresets }
    }),

    loadPreset: (id) => set((state) => {
        const preset = state.presets.find(p => p.id === id)
        if (!preset) return {}
        const filters = preset.filters as Record<string, unknown>
        return {
            exchange: filters.exchange as string[] | undefined,
            icb_level1: filters.icb_level1 as string | undefined,
            icb_level2: filters.icb_level2 as string | undefined,
            icb_level3: filters.icb_level3 as string | undefined,
            icb_level4: filters.icb_level4 as string | undefined,
            peFilter: filters.peFilter as RangeFilter | undefined,
            pbFilter: filters.pbFilter as RangeFilter | undefined,
            roeFilter: filters.roeFilter as RangeFilter | undefined,
            roaFilter: filters.roaFilter as RangeFilter | undefined,
            marketCapFilter: filters.marketCapFilter as RangeFilter | undefined,
            volumeFilter: filters.volumeFilter as RangeFilter | undefined,
            priceChangeFilter: filters.priceChangeFilter as PriceChangeFilter | undefined,
            freeFloatFilter: filters.freeFloatFilter as RangeFilter | undefined,
            rsiFilter: filters.rsiFilter as RangeFilter | undefined,
            maFilter: filters.maFilter as MAFilter | undefined,
            macdFilter: filters.macdFilter as MACDFilter | undefined,
            bbFilter: filters.bbFilter as BBFilter | undefined,
            epsFilter: filters.epsFilter as RangeFilter | undefined,
            psFilter: filters.psFilter as RangeFilter | undefined,
            evEbitdaFilter: filters.evEbitdaFilter as RangeFilter | undefined,
            pegFilter: filters.pegFilter as RangeFilter | undefined,
            debtEquityFilter: filters.debtEquityFilter as RangeFilter | undefined,
            grossMarginFilter: filters.grossMarginFilter as RangeFilter | undefined,
            netMarginFilter: filters.netMarginFilter as RangeFilter | undefined,
            revenueGrowthFilter: filters.revenueGrowthFilter as RangeFilter | undefined,
            profitGrowthFilter: filters.profitGrowthFilter as RangeFilter | undefined,
            currentRatioFilter: filters.currentRatioFilter as RangeFilter | undefined,
            dividendYieldFilter: filters.dividendYieldFilter as RangeFilter | undefined,
        }
    }),

    deletePreset: (id) => set((state) => {
        const updatedPresets = state.presets.filter(p => p.id !== id)
        _savePresets(updatedPresets)
        return { presets: updatedPresets }
    }),

    setOrdering: (ordering) => set({ ordering }),

    reset: (keepSearch?: boolean) => set((state) => ({
        searchTerm: keepSearch ? state.searchTerm : '',
        exchange: undefined,
        icb_level1: undefined,
        icb_level2: undefined,
        icb_level3: undefined,
        icb_level4: undefined,
        sector__code: undefined,
        industry__code: undefined,
        peFilter: undefined,
        pbFilter: undefined,
        roeFilter: undefined,
        roaFilter: undefined,
        marketCapFilter: undefined,
        volumeFilter: undefined,
        priceChangeFilter: undefined,
        freeFloatFilter: undefined,
        rsiFilter: undefined,
        maFilter: undefined,
        macdFilter: undefined,
        bbFilter: undefined,
        epsFilter: undefined,
        psFilter: undefined,
        evEbitdaFilter: undefined,
        pegFilter: undefined,
        debtEquityFilter: undefined,
        grossMarginFilter: undefined,
        netMarginFilter: undefined,
        revenueGrowthFilter: undefined,
        profitGrowthFilter: undefined,
        currentRatioFilter: undefined,
        dividendYieldFilter: undefined,
        ordering: undefined,
    })),

    hasActiveFilters: () => countActiveFilters(get()) > 0,
    getActiveFilterCount: () => countActiveFilters(get()),
}))

// --- localStorage helpers for presets ---

function _loadPresets(): FilterPreset[] {
    try {
        const raw = localStorage.getItem(PRESETS_STORAGE_KEY)
        if (!raw) return []
        return JSON.parse(raw) as FilterPreset[]
    } catch {
        return []
    }
}

function _savePresets(presets: FilterPreset[]): void {
    try {
        localStorage.setItem(PRESETS_STORAGE_KEY, JSON.stringify(presets))
    } catch {
        // Silently fail if localStorage is full or unavailable
    }
}

