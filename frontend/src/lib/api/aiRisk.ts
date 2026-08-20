import { apiClient } from './client'

export interface AiDisclaimerState {
    version: string
    accepted: boolean
}

export async function fetchAiDisclaimer(): Promise<AiDisclaimerState> {
    const { data } = await apiClient.get<AiDisclaimerState>('/ai/disclaimer/')
    return data
}

export async function acceptAiDisclaimer(): Promise<AiDisclaimerState> {
    const { data } = await apiClient.post<AiDisclaimerState>('/ai/disclaimer/accept/', {})
    return data
}

