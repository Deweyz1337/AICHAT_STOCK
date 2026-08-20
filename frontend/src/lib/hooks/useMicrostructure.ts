import { useQuery } from '@tanstack/react-query'
import {
    fetchMicrostructureScanner,
    fetchFlowBars,
} from '../api/statisticsMicrostructure'
import type { MicrostructureScannerParams } from '../api/statisticsMicrostructure'

export function useMicrostructureScanner(params: MicrostructureScannerParams = {}) {
    return useQuery({
        queryKey: ['microstructure-scanner', params],
        queryFn: () => fetchMicrostructureScanner(params),
        staleTime: 30000,
    })
}

export function useFlowBars(symbol: string | null, date?: string) {
    return useQuery({
        queryKey: ['flow-bars', symbol, date],
        queryFn: () => fetchFlowBars(symbol!, date),
        enabled: !!symbol,
        staleTime: 60000,
    })
}
