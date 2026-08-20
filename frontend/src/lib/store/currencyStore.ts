import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { fetchExchangeRates, type Currency, type ExchangeRate } from '../api/currency';

export type { Currency };

export interface CurrencyLabels {
    symbol: string;
    displayCode: string;
    name: string;
    nativeName: string;
    rateSource: string;
}

export const CURRENCIES: Record<Currency, CurrencyLabels> = {
    VND: { symbol: '₫', displayCode: 'VND', name: 'Vietnamese Dong', nativeName: 'VNĐ', rateSource: 'canonical' },
    RMB: { symbol: '¥', displayCode: 'CNY/RMB', name: 'Chinese Yuan', nativeName: '人民币', rateSource: 'ExchangeRate API CNY -> stored RMB' },
    TWD: { symbol: 'NT$', displayCode: 'TWD', name: 'New Taiwan Dollar', nativeName: '新臺幣', rateSource: 'ExchangeRate API TWD' },
    USD: { symbol: '$', displayCode: 'USD', name: 'US Dollar', nativeName: 'USD', rateSource: 'ExchangeRate API USD' },
};

let exchangeRateLoadPromise: Promise<void> | null = null;

interface CurrencyState {
    currency: Currency;
    rates: Record<string, number>;
    isLoading: boolean;
    lastUpdated: string | null;
    setCurrency: (currency: Currency) => void;
    loadRates: () => Promise<void>;
    convert: (amountVND: number) => number;
    unconvert: (foreignAmount: number) => number;
    formatCurrency: (amountVND: number, showSymbol?: boolean) => string;
}

export const useCurrencyStore = create<CurrencyState>()(
    persist(
        (set, get) => ({
            currency: 'VND',
            rates: { VND: 1 },
            isLoading: false,
            lastUpdated: null,

            setCurrency: (currency) => {
                const { rates } = get();
                if (currency !== 'VND' && !rates[currency]) {
                    set({ currency: 'VND' });
                    return;
                }
                set({ currency });
            },

            loadRates: async () => {
                if (exchangeRateLoadPromise) return exchangeRateLoadPromise;
                set({ isLoading: true });
                exchangeRateLoadPromise = (async () => {
                    const data = await fetchExchangeRates();
                    const rates: Record<string, number> = { VND: 1 };
                    data.forEach((rate: ExchangeRate) => {
                        rates[rate.currency] = parseFloat(rate.rate);
                    });
                    const currentCurrency = get().currency;
                    set({
                        currency: currentCurrency === 'VND' || rates[currentCurrency] ? currentCurrency : 'VND',
                        rates,
                        isLoading: false,
                        lastUpdated: new Date().toISOString(),
                    });
                })()
                    .catch((error) => {
                        console.error('Failed to load exchange rates:', error);
                        set({ currency: 'VND', rates: { VND: 1 }, isLoading: false });
                    })
                    .finally(() => {
                        exchangeRateLoadPromise = null;
                    });
                return exchangeRateLoadPromise;
            },

            convert: (amountVND: number) => {
                const { currency, rates } = get();
                if (currency === 'VND') return amountVND;
                const rate = rates[currency];
                if (!rate) return amountVND;
                return amountVND * rate;
            },

            unconvert: (foreignAmount: number) => {
                const { currency, rates } = get();
                if (currency === 'VND') return foreignAmount;
                const rate = rates[currency];
                if (!rate) return foreignAmount;
                return foreignAmount / rate;
            },

            formatCurrency: (amountVND: number, showSymbol = true) => {
                const { currency, convert } = get();
                const converted = convert(amountVND);
                const currencyInfo = CURRENCIES[currency];

                let formatted: string;
                if (currency === 'VND') {
                    formatted = new Intl.NumberFormat('vi-VN').format(converted);
                } else if (currency === 'RMB') {
                    formatted = new Intl.NumberFormat('zh-CN', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                    }).format(converted);
                } else if (currency === 'TWD') {
                    formatted = new Intl.NumberFormat('zh-TW', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                    }).format(converted);
                } else {
                    formatted = new Intl.NumberFormat('en-US', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                    }).format(converted);
                }

                return showSymbol ? `${currencyInfo.symbol}${formatted}` : formatted;
            },
        }),
        {
            name: 'currency-storage',
            partialize: (state) => ({ currency: state.currency }),
        }
    )
);
