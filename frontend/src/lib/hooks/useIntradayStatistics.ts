import { useQuery } from '@tanstack/react-query'
import { fetchIntradayStatistics } from '../api/statistics'
import type { IntradayStatisticsParams } from '../api/statistics'

export function useIntradayStatistics(params: IntradayStatisticsParams = {}) {
    return useQuery({
        queryKey: ['intraday-statistics', params],
        queryFn: () => fetchIntradayStatistics(params),
        staleTime: 30000, // 30s cache — intraday data changes during trading hours
    })
}
