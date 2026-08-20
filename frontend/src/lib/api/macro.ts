import { apiClient } from './client'

export interface MacroItem {
    code: string
    label: string
    value: number | string | null
    unit: string
    period: string
    source: string
}

export interface MacroGroup {
    name: string
    items: MacroItem[]
}

export interface MacroHeatmapResponse {
    period: string
    audit_status: string
    groups: MacroGroup[]
}

export interface MacroHeatmapParams {
    period?: string
}

export async function fetchMacroHeatmap(
    params: MacroHeatmapParams = { period: 'latest_complete' }
): Promise<MacroHeatmapResponse> {
    const response = await apiClient.get<MacroHeatmapResponse>(
        '/macro/heatmap/',
        { params }
    )
    return response.data
}
