import { useQuery } from '@tanstack/react-query'
import {
    fetchDerivativesOverview,
    fetchVolumeProfile,
} from '../api/statisticsDerivatives'

export function useDerivativesOverview(date?: string) {
    return useQuery({
        queryKey: ['derivatives-overview', date],
        queryFn: () => fetchDerivativesOverview(date),
        staleTime: 30000,
    })
}

export function useVolumeProfile(contract: string | null, date?: string) {
    return useQuery({
        queryKey: ['volume-profile', contract, date],
        queryFn: () => fetchVolumeProfile(contract!, date),
        enabled: !!contract,
        staleTime: 60000,
    })
}
