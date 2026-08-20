import { apiClient } from './client'

export type AiRunStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'

export interface AiAnalysisRun {
    id: string
    status: AiRunStatus
    ticker: string
    market: 'VN'
    model_profile_key: string
    model_tier: 'low' | 'premium'
    analysis_date: string
    estimated_cost_usd: string | null
    error_code: string
    error_message: string
    created_at: string
    updated_at: string
    poll_url: string
}

export interface AiAnalysisEvent {
    id: number
    event_type: string
    message: string
    progress: number
    payload: {
        phase?: string
        title_key?: string
        section_key?: string
        summary?: string
        [key: string]: unknown
    }
    created_at: string
}

export interface AiAnalysisResult {
    run: AiAnalysisRun
    final_decision: string
    decision_label: string
    confidence: string | null
    summary_markdown: string
    full_report_markdown: string
    report_sections?: Record<string, string>
    data_sources: Record<string, unknown>
    created_at: string
    /** True when run is still running/failed but sections were saved mid-job. */
    is_partial?: boolean
    run_status?: AiRunStatus
}

export interface AiAnalysisComparisonItem {
    analysis_run_id: string
    ticker: string
    analysis_date: string
    decision_label: string
    summary_markdown: string
    report_sections: Record<string, string>
    data_sources: Record<string, unknown>
    estimated_cost_usd: string | null
    created_at: string
}

export interface CreateAiAnalysisInput {
    ticker: string
    market?: 'VN'
    analysis_date?: string
    analysts?: Array<'market' | 'news' | 'fundamentals'>
    model_profile_key?: string
}

export interface AiModelProfileOption {
    key: string
    name: string
    tier: 'low' | 'premium'
    graph_variant?: string
    has_multi_agent_debate?: boolean
    max_debate_rounds?: number
    max_risk_discuss_rounds?: number
    news_sources?: string[]
    feature_keys?: string[]
    expected_duration_hint_sec?: number
    daily_run_limit?: number
    monthly_run_limit?: number
}

export interface AiModelAccess {
    tier: 'low' | 'premium'
    profile_key: string
    profile_name: string
    can_use_premium: boolean
    entitlement_expires_at: string | null
    downgrade_reason?: string | null
    available_profiles: AiModelProfileOption[]
}

export interface AiCapabilities {
    authenticated: boolean
    tenant_key_type: 'user' | 'guest'
    model_access: AiModelAccess
}

export async function createAiAnalysis(input: CreateAiAnalysisInput): Promise<AiAnalysisRun> {
    const payload: CreateAiAnalysisInput = {
        ticker: input.ticker,
        market: 'VN',
    }
    if (input.analysis_date) payload.analysis_date = input.analysis_date
    if (input.analysts) payload.analysts = input.analysts
    if (input.model_profile_key) payload.model_profile_key = input.model_profile_key
    const { data } = await apiClient.post<AiAnalysisRun>('/ai/analyses/', payload)
    return data
}

export async function fetchAiAnalyses(ticker: string): Promise<AiAnalysisRun[]> {
    const { data } = await apiClient.get<AiAnalysisRun[]>('/ai/analyses/', { params: { ticker } })
    return data
}

export async function fetchAiAnalysisRun(runId: string): Promise<AiAnalysisRun> {
    const { data } = await apiClient.get<AiAnalysisRun>(`/ai/analyses/${runId}/`)
    return data
}

export async function fetchAiAnalysisEvents(runId: string): Promise<AiAnalysisEvent[]> {
    const { data } = await apiClient.get<AiAnalysisEvent[]>(`/ai/analyses/${runId}/events/`)
    return data
}

export async function fetchAiAnalysisResult(runId: string): Promise<AiAnalysisResult | null> {
    try {
        const { data } = await apiClient.get<AiAnalysisResult>(`/ai/analyses/${runId}/result/`)
        return data
    } catch (err: unknown) {
        const status = (err as { response?: { status?: number } })?.response?.status
        // 409 = no partial/final sections yet while still queued/running.
        if (status === 409) return null
        throw err
    }
}

export async function fetchAiAnalysisComparison(ticker: string, limit = 5): Promise<AiAnalysisComparisonItem[]> {
    const { data } = await apiClient.get<AiAnalysisComparisonItem[]>('/ai/analyses/compare/', {
        params: { ticker, limit },
    })
    return data
}

export async function fetchAiCapabilities(): Promise<AiCapabilities> {
    const { data } = await apiClient.get<AiCapabilities>('/ai/capabilities/')
    return data
}
