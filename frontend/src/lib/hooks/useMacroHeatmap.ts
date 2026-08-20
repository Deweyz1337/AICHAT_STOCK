import { useQuery, useQueries } from '@tanstack/react-query'
import { fetchMacroHeatmap } from '../api/macro'
import type { MacroHeatmapParams } from '../api/macro'

export function useMacroHeatmap(params: MacroHeatmapParams = { period: 'latest_complete' }) {
    return useQuery({
        queryKey: ['macro-heatmap', params],
        queryFn: () => fetchMacroHeatmap(params),
        staleTime: 300000, // 5 minutes — macro data is slow-moving
    })
}

export function useMacroPeriods(periods: string[]) {
    return useQueries({
        queries: periods.map((period) => ({
            queryKey: ['macro-heatmap', { period }],
            queryFn: () => fetchMacroHeatmap({ period }),
            staleTime: 300000, // 5 minutes
        })),
    })
}

