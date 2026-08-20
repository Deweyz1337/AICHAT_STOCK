import { useQuery } from '@tanstack/react-query'
import {
    fetchMoneyFlowDates,
    fetchMoneyFlowForeign,
    fetchMoneyFlowOverview,
    fetchMoneyFlowProprietary,
    fetchMoneyFlowSectorDetail,
    fetchMoneyFlowSectors,
} from '../api/statisticsMoneyflow'

export function useMoneyFlowOverview(date?: string) {
    return useQuery({
        queryKey: ['moneyflow-overview', date],
        queryFn: () => fetchMoneyFlowOverview(date),
        staleTime: 30000,
    })
}

export function useMoneyFlowDates() {
    return useQuery({
        queryKey: ['moneyflow-dates'],
        queryFn: fetchMoneyFlowDates,
        staleTime: 60000,
    })
}

export function useMoneyFlowSectors(date?: string) {
    return useQuery({
        queryKey: ['moneyflow-sectors', date],
        queryFn: () => fetchMoneyFlowSectors(date),
        staleTime: 30000,
    })
}

export function useMoneyFlowSectorDetail(icbCode: string | null, date?: string) {
    return useQuery({
        queryKey: ['moneyflow-sector-detail', date, icbCode],
        queryFn: () => fetchMoneyFlowSectorDetail(icbCode!, date),
        enabled: !!icbCode,
        staleTime: 30000,
    })
}

export function useMoneyFlowForeign(date?: string) {
    return useQuery({
        queryKey: ['moneyflow-foreign', date],
        queryFn: () => fetchMoneyFlowForeign(date),
        staleTime: 30000,
    })
}

export function useMoneyFlowProprietary(date?: string) {
    return useQuery({
        queryKey: ['moneyflow-proprietary', date],
        queryFn: () => fetchMoneyFlowProprietary(date),
        staleTime: 30000,
    })
}
