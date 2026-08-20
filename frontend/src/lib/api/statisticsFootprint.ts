import { apiClient } from './client'
import type {
    FootprintMode,
    FootprintResponse,
} from '../charts/footprint/footprintTypes'

export interface FootprintParams {
    symbol: string
    mode?: FootprintMode
    sessions?: number
}

export async function fetchFootprint(
    params: FootprintParams
): Promise<FootprintResponse> {
    const response = await apiClient.get<FootprintResponse>(
        '/statistics/footprint/',
        { params }
    )
    return response.data
}
