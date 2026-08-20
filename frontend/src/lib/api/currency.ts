import { apiClient } from './client';

export type Currency = 'VND' | 'RMB' | 'TWD' | 'USD';

export interface ExchangeRate {
    currency: Currency;
    rate: string;
    updated_at: string;
}

export async function fetchExchangeRates(): Promise<ExchangeRate[]> {
    const response = await apiClient.get<ExchangeRate[]>('/core/exchange-rates/');
    return response.data;
}
