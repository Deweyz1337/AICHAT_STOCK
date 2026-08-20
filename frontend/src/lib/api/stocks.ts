import { apiClient } from './client'
import type { StocksResponse, FilterParams } from '../../types/stock'

export async function fetchStocks(params: FilterParams = {}): Promise<StocksResponse> {
    const response = await apiClient.get<StocksResponse>('/stocks/overview/', {
        params,
    })
    return response.data
}

export async function fetchSectors() {
    const response = await apiClient.get('/sectors/')
    return response.data
}
