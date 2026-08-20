import { useQuery } from '@tanstack/react-query'
import { fetchFootprint } from '../api/statisticsFootprint'
import type { FootprintParams } from '../api/statisticsFootprint'

export function useFootprint(params: FootprintParams | null) {
    return useQuery({
        queryKey: [
            'footprint',
            params?.symbol,
            params?.mode,
            params?.sessions,
        ],
        queryFn: () => fetchFootprint(params!),
        enabled: !!params?.symbol,
        staleTime: 30000,
    })
}
