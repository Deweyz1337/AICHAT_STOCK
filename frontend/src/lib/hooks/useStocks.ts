import { useQuery } from '@tanstack/react-query'
import { fetchStocks, fetchSectors } from '../api/stocks'
import { useFilterStore } from '../store/filterStore'
import type { FilterParams } from '../../types/stock'

interface UseStocksOptions {
    params?: FilterParams
    useStoreFilters?: boolean
}

export function useStocks(options: UseStocksOptions = {}) {
    const filters = useFilterStore()
    const { params: explicitParams, useStoreFilters = true } = options

    // Convert frontend filters to backend API parameters
    const buildAPIParams = (): FilterParams => {
        const params: FilterParams = {}

        // Exchange (multi-select array -> use __in filter for multiple)
        if (filters.exchange?.length) {
            if (filters.exchange.length === 1) {
                params.exchange = filters.exchange[0]
            } else {
                params.exchange__in = filters.exchange.join(',')
            }
        }

        // Sector (single select)
        if (filters.sector__code) {
            params.sector__code = filters.sector__code
        }

        // Industry (multi-select array -> use __in filter)
        if (filters.industry__code?.length) {
            if (filters.industry__code.length === 1) {
                params.industry__code = filters.industry__code[0]
            } else {
                params.industry__code__in = filters.industry__code.join(',')
            }
        }

        // ICB Level filters (ID-based)
        if (filters.icb_level1) {
            params.icb_level1 = filters.icb_level1
        }
        if (filters.icb_level2) {
            params.icb_level2 = filters.icb_level2
        }
        if (filters.icb_level3) {
            params.icb_level3 = filters.icb_level3
        }
        if (filters.icb_level4) {
            params.icb_level4 = filters.icb_level4
        }
        // Range filters - P/E
        if (filters.peFilter) {
            if (filters.peFilter.min !== undefined) {
                params.pe_ratio_min = filters.peFilter.min
            }
            if (filters.peFilter.max !== undefined) {
                params.pe_ratio_max = filters.peFilter.max
            }
        }

        // Range filters - P/B
        if (filters.pbFilter) {
            if (filters.pbFilter.min !== undefined) {
                params.pb_ratio_min = filters.pbFilter.min
            }
            if (filters.pbFilter.max !== undefined) {
                params.pb_ratio_max = filters.pbFilter.max
            }
        }

        // Range filters - ROE
        if (filters.roeFilter) {
            if (filters.roeFilter.min !== undefined) {
                params.roe_min = filters.roeFilter.min
            }
            if (filters.roeFilter.max !== undefined) {
                params.roe_max = filters.roeFilter.max
            }
        }

        // Range filters - ROA
        if (filters.roaFilter) {
            if (filters.roaFilter.min !== undefined) {
                params.roa_min = filters.roaFilter.min
            }
            if (filters.roaFilter.max !== undefined) {
                params.roa_max = filters.roaFilter.max
            }
        }

        // Range filters - Market Cap
        if (filters.marketCapFilter) {
            if (filters.marketCapFilter.min !== undefined) {
                params.market_cap_min = filters.marketCapFilter.min
            }
            if (filters.marketCapFilter.max !== undefined) {
                params.market_cap_max = filters.marketCapFilter.max
            }
        }

        // Ordering
        if (filters.ordering) {
            params.ordering = filters.ordering
        }

        if (filters.searchTerm.trim()) {
            params.search = filters.searchTerm.trim()
        }

        return params
    }

    const params = {
        ...(useStoreFilters ? buildAPIParams() : {}),
        ...(explicitParams || {}),
    }

    return useQuery({
        queryKey: ['stocks', params],
        queryFn: () => fetchStocks(params),
        staleTime: 5 * 60 * 1000, // 5 minutes — data updates EOD or per session
    })
}

export function useSectors() {
    return useQuery({
        queryKey: ['sectors'],
        queryFn: fetchSectors,
        staleTime: 30 * 60 * 1000, // 30 minutes — sectors rarely change
    })
}
