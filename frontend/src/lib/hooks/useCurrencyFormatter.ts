import { useCallback } from 'react';
import { useCurrencyStore, CURRENCIES } from '../store/currencyStore';
import type { Currency } from '../api/currency';

type NormalizedLocale = 'vi' | 'en' | 'cn' | 'tw';

function normalizeLocale(locale: string): NormalizedLocale {
    const lang = (locale || 'vi').toLowerCase();
    if (lang.startsWith('zh-tw') || lang.startsWith('zh-hant') || lang === 'tw') return 'tw';
    if (lang.startsWith('zh') || lang === 'cn') return 'cn';
    if (lang.startsWith('en')) return 'en';
    return 'vi';
}

interface CompactUnit {
    threshold: number;
    divisor: number;
    suffix: string;
    decimals: number;
}

function getCompactUnits(locale: string, currency: Currency, decimals: {
    vndTrillionDecimals: number;
    vndBillionDecimals: number;
    fxBillionDecimals: number;
    fxMillionDecimals: number;
}): CompactUnit[] {
    const lang = normalizeLocale(locale);

    if (lang === 'cn' || lang === 'tw') {
        return [
            {
                threshold: 1_000_000_000_000,
                divisor: 1_000_000_000_000,
                suffix: lang === 'tw' ? '萬億' : '万亿',
                decimals: currency === 'VND' ? decimals.vndTrillionDecimals : decimals.fxBillionDecimals,
            },
            {
                threshold: 100_000_000,
                divisor: 100_000_000,
                suffix: lang === 'tw' ? '億' : '亿',
                decimals: currency === 'VND' ? decimals.vndBillionDecimals : decimals.fxBillionDecimals,
            },
            {
                threshold: 10_000,
                divisor: 10_000,
                suffix: lang === 'tw' ? '萬' : '万',
                decimals: decimals.fxMillionDecimals,
            },
        ];
    }

    if (lang === 'en') {
        return [
            { threshold: 1_000_000_000_000, divisor: 1_000_000_000_000, suffix: 'T', decimals: currency === 'VND' ? decimals.vndTrillionDecimals : decimals.fxBillionDecimals },
            { threshold: 1_000_000_000, divisor: 1_000_000_000, suffix: 'B', decimals: currency === 'VND' ? decimals.vndBillionDecimals : decimals.fxBillionDecimals },
            { threshold: 1_000_000, divisor: 1_000_000, suffix: 'M', decimals: decimals.fxMillionDecimals },
        ];
    }

    return [
        { threshold: 1_000_000_000_000, divisor: 1_000_000_000_000, suffix: ' nghìn tỷ', decimals: decimals.vndTrillionDecimals },
        { threshold: 1_000_000_000, divisor: 1_000_000_000, suffix: ' tỷ', decimals: currency === 'VND' ? decimals.vndBillionDecimals : decimals.fxBillionDecimals },
        { threshold: 1_000_000, divisor: 1_000_000, suffix: ' triệu', decimals: decimals.fxMillionDecimals },
    ];
}

function formatCompactCurrencyValue(
    value: number,
    locale: string,
    currency: Currency,
    numberFormatter: (value: number, decimals?: number, allowZero?: boolean) => string,
    decimals: {
        vndTrillionDecimals: number;
        vndBillionDecimals: number;
        fxBillionDecimals: number;
        fxMillionDecimals: number;
    },
): string {
    const units = getCompactUnits(locale, currency, decimals);
    const unit = units.find((item) => value >= item.threshold) || units[units.length - 1];
    return `${numberFormatter(value / unit.divisor, unit.decimals, true)}${unit.suffix}`;
}

export interface AmountFormatOptions {
    decimalsVND?: number;
    decimalsFX?: number;
    withSymbol?: boolean;
    symbolSpacer?: string;
}

export interface ConvertedFormatOptions {
    decimals?: number;
    withSymbol?: boolean;
    symbolSpacer?: string;
}

export interface MarketCapFormatOptions {
    withSymbol?: boolean;
    symbolSpacer?: string;
    vndTrillionDecimals?: number;
    vndBillionDecimals?: number;
    fxBillionDecimals?: number;
    fxMillionDecimals?: number;
    useMaxDecimals?: boolean;
}

export interface CurrencyFormatter {
    currency: Currency;
    symbol: string;
    nativeName: string;
    convert: (amountVND: number) => number;
    unconvert: (foreignAmount: number) => number;
    formatNumber: (value: number, decimals?: number, allowZero?: boolean) => string;
    formatNumberMax: (value: number, maxDecimals?: number, allowZero?: boolean) => string;
    formatFromVND: (valueVND: number, options?: AmountFormatOptions) => string;
    formatConverted: (value: number, options?: ConvertedFormatOptions) => string;
    formatMarketCapFromVND: (valueVND: number, options?: MarketCapFormatOptions) => string;
}

export function useCurrencyFormatter(locale: string): CurrencyFormatter {
    const currency = useCurrencyStore(state => state.currency);
    const convert = useCurrencyStore(state => state.convert);
    const unconvert = useCurrencyStore(state => state.unconvert);
    const symbol = CURRENCIES[currency].symbol;
    const nativeName = CURRENCIES[currency].nativeName;

    const formatNumber = useCallback((value: number, decimals: number = 2, allowZero: boolean = false) => {
        if (value === 0 && !allowZero) return '-';
        return value.toLocaleString(locale, {
            minimumFractionDigits: decimals,
            maximumFractionDigits: decimals,
        });
    }, [locale]);

    const formatNumberMax = useCallback((value: number, maxDecimals: number = 2, allowZero: boolean = false) => {
        if (value === 0 && !allowZero) return '-';
        return value.toLocaleString(locale, {
            maximumFractionDigits: maxDecimals,
        });
    }, [locale]);

    const formatFromVND = useCallback((valueVND: number, options: AmountFormatOptions = {}) => {
        if (valueVND === 0) return '-';
        const {
            decimalsVND = 0,
            decimalsFX = 2,
            withSymbol = false,
            symbolSpacer = '',
        } = options;
        const converted = convert(valueVND);
        const decimals = currency === 'VND' ? decimalsVND : decimalsFX;
        const formatted = formatNumber(converted, decimals, true);
        if (!withSymbol) return formatted;
        return `${symbol}${symbolSpacer}${formatted}`.trim();
    }, [convert, currency, formatNumber, symbol]);

    const formatConverted = useCallback((value: number, options: ConvertedFormatOptions = {}) => {
        if (value === 0) return '-';
        const {
            decimals = 2,
            withSymbol = false,
            symbolSpacer = '',
        } = options;
        const formatted = formatNumber(value, decimals, true);
        if (!withSymbol) return formatted;
        return `${symbol}${symbolSpacer}${formatted}`.trim();
    }, [formatNumber, symbol]);

    const formatMarketCapFromVND = useCallback((valueVND: number, options: MarketCapFormatOptions = {}) => {
        if (valueVND === 0) return '-';
        const {
            withSymbol = false,
            symbolSpacer = ' ',
            vndTrillionDecimals = 2,
            vndBillionDecimals = 0,
            fxBillionDecimals = 2,
            fxMillionDecimals = 2,
            useMaxDecimals = false,
        } = options;
        const numberFormatter = useMaxDecimals ? formatNumberMax : formatNumber;
        const converted = convert(valueVND);
        const formatted = formatCompactCurrencyValue(
            converted,
            locale,
            currency,
            numberFormatter,
            { vndTrillionDecimals, vndBillionDecimals, fxBillionDecimals, fxMillionDecimals },
        );

        if (!withSymbol) return formatted;
        return `${symbol}${symbolSpacer}${formatted}`.trim();
    }, [convert, currency, formatNumber, formatNumberMax, symbol, locale]);

    return {
        currency,
        symbol,
        nativeName,
        convert,
        unconvert,
        formatNumber,
        formatNumberMax,
        formatFromVND,
        formatConverted,
        formatMarketCapFromVND,
    };
}
