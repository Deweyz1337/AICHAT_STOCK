import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
    createAiAnalysis,
    fetchAiAnalyses,
    fetchAiCapabilities,
    fetchAiAnalysisComparison,
    fetchAiAnalysisEvents,
    fetchAiAnalysisResult,
    fetchAiAnalysisRun,
    type CreateAiAnalysisInput,
} from '../api/aiAnalysis'

export function useAiCapabilities() {
    return useQuery({
        queryKey: ['ai-capabilities'],
        queryFn: fetchAiCapabilities,
        staleTime: 30_000,
    })
}

export function useAiAnalyses(ticker: string) {
    return useQuery({
        queryKey: ['ai-analyses', ticker],
        queryFn: () => fetchAiAnalyses(ticker),
        enabled: Boolean(ticker),
        staleTime: 30_000,
    })
}

export function useAiAnalysisRun(runId?: string) {
    return useQuery({
        queryKey: ['ai-analysis-run', runId],
        queryFn: () => fetchAiAnalysisRun(runId!),
        enabled: Boolean(runId),
        refetchInterval: (query) => {
            const status = query.state.data?.status
            return status === 'queued' || status === 'running' ? 4000 : false
        },
    })
}

export function useAiAnalysisEvents(runId?: string) {
    return useQuery({
        queryKey: ['ai-analysis-events', runId],
        queryFn: () => fetchAiAnalysisEvents(runId!),
        enabled: Boolean(runId),
        refetchInterval: 4000,
    })
}

/** Poll partial or final result. Enable while queued/running/completed/failed. */
export function useAiAnalysisResult(
    runId?: string,
    enabled = false,
    options?: { pollWhileActive?: boolean },
) {
    const pollWhileActive = options?.pollWhileActive ?? false
    return useQuery({
        queryKey: ['ai-analysis-result', runId],
        queryFn: () => fetchAiAnalysisResult(runId!),
        enabled: Boolean(runId) && enabled,
        // Faster while active so new sections show soon after worker saves them.
        refetchInterval: pollWhileActive ? 2500 : false,
        // null (409) is a valid "not ready" value — keep polling.
        placeholderData: (prev) => prev,
    })
}

export function useAiAnalysisComparison(ticker: string) {
    return useQuery({
        queryKey: ['ai-analysis-comparison', ticker],
        queryFn: () => fetchAiAnalysisComparison(ticker, 5),
        enabled: Boolean(ticker),
        staleTime: 30_000,
    })
}

export function useCreateAiAnalysis() {
    const queryClient = useQueryClient()
    return useMutation({
        mutationFn: (input: CreateAiAnalysisInput) => createAiAnalysis(input),
        onSuccess: (run) => {
            queryClient.invalidateQueries({ queryKey: ['ai-analyses', run.ticker] })
            queryClient.setQueryData(['ai-analysis-run', run.id], run)
        },
    })
}
