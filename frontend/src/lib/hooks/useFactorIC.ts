import { useQuery } from '@tanstack/react-query'
import {
    fetchFactorICHeatmap,
    fetchFactorICSummary,
    fetchFactorICDecay,
    fetchFactorStockRanking,
    fetchFactorICDailySeries,
} from '../api/statisticsFactorIC'
import type { FactorComboLeg, FactorRankingMode } from '../api/statisticsFactorIC'

export function useFactorICSummary(horizon?: number, family?: string) {
    return useQuery({
        queryKey: ['factor-ic-summary', horizon, family],
        queryFn: () => fetchFactorICSummary(horizon, family),
        staleTime: 5 * 60 * 1000, // 5 min — offline data
    })
}

export function useFactorICHeatmap() {
    return useQuery({
        queryKey: ['factor-ic-heatmap'],
        queryFn: () => fetchFactorICHeatmap(),
        staleTime: 5 * 60 * 1000,
    })
}

export function useFactorICDecay(factor: string | null) {
    return useQuery({
        queryKey: ['factor-ic-decay', factor],
        queryFn: () => fetchFactorICDecay(factor!),
        enabled: !!factor,
        staleTime: 5 * 60 * 1000,
    })
}

export function useFactorStockRanking(
    date?: string,
    limit?: number,
    mode: FactorRankingMode = 'composite',
    horizon = 20,
    factor?: string | null,
    combo?: FactorComboLeg[],
) {
    return useQuery({
        queryKey: ['factor-stock-ranking', date, limit, mode, horizon, factor, combo],
        queryFn: () => fetchFactorStockRanking(date, limit, mode, horizon, factor, combo),
        staleTime: 5 * 60 * 1000,
    })
}

export function useFactorICDailySeries(
    factor: string | null,
    horizon: number,
    startDate?: string,
) {
    return useQuery({
        queryKey: ['factor-ic-daily-series', factor, horizon, startDate],
        queryFn: () => fetchFactorICDailySeries(factor!, horizon, startDate),
        enabled: !!factor,
        staleTime: 5 * 60 * 1000,
    })
}
