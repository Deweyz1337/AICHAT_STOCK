import { type ClassValue, clsx } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
    return twMerge(clsx(inputs))
}

export type FormatLocale = 'vi' | 'en' | 'cn' | 'tw';

const LOCALE_MAP: Record<FormatLocale, string> = {
    vi: 'vi-VN', en: 'en-US', cn: 'zh-CN', tw: 'zh-TW',
};

export const formatNumber = (value: number, decimals: number = 2, allowZero: boolean = false, locale: FormatLocale = 'vi') => {
    if (value === 0 && !allowZero) return '-';
    return value.toLocaleString(LOCALE_MAP[locale] || 'vi-VN', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
};

export const formatMarketCap = (value: number) => {
    if (value === 0) return '-';
    const trillion = value / 1000000000000;
    if (trillion >= 1) return `${trillion.toFixed(2)}T`;
    const billion = value / 1000000000;
    return `${billion.toFixed(0)}B`;
};

export const formatVolume = (value: number, locale: FormatLocale = 'vi') => {
    if (value === 0) return '-';

    if (locale === 'cn' || locale === 'tw') {
        // Chinese: 亿股 (100M), 万股 (10K)
        const yi = locale === 'tw' ? '億股' : '亿股';
        const wan = locale === 'tw' ? '萬股' : '万股';
        if (value >= 100_000_000) return `${(value / 100_000_000).toFixed(2)}${yi}`;
        if (value >= 10_000) return `${(value / 10_000).toFixed(1)}${wan}`;
        return value.toLocaleString(LOCALE_MAP[locale]);
    }

    if (locale === 'en') {
        if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`;
        if (value >= 1_000) return `${(value / 1_000).toFixed(0)}K`;
        return value.toLocaleString('en-US');
    }

    // Vietnamese (default): tr CP (triệu CP), ng CP (nghìn CP)
    if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(2)} tr CP`;
    if (value >= 1_000) return `${(value / 1_000).toFixed(1)} ng CP`;
    return `${value.toLocaleString('vi-VN')} CP`;
};

/**
 * Compact VND currency formatter with locale-aware units.
 * For values already in VND (not converted). E.g. market_cap, trade_value, net_income.
 */
export const formatCompactVND = (v: number | null, locale: FormatLocale = 'vi'): string => {
    if (v == null) return '—';
    const abs = Math.abs(v);

    if (locale === 'cn' || locale === 'tw') {
        const yi = locale === 'tw' ? '億' : '亿';
        const wan = locale === 'tw' ? '萬億' : '万亿';
        if (abs >= 1e12) return `${(v / 1e12).toFixed(1)}${wan}`;
        if (abs >= 1e8)  return `${(v / 1e8).toFixed(1)}${yi}`;
        if (abs >= 1e4)  return `${(v / 1e4).toFixed(0)}${locale === 'tw' ? '萬' : '万'}`;
        return v.toLocaleString(LOCALE_MAP[locale]);
    }

    if (locale === 'en') {
        if (abs >= 1e12) return `${(v / 1e12).toFixed(1)}T`;
        if (abs >= 1e9)  return `${(v / 1e9).toFixed(0)}B`;
        if (abs >= 1e6)  return `${(v / 1e6).toFixed(0)}M`;
        return v.toLocaleString('en-US');
    }

    // Vietnamese
    if (abs >= 1e12) return `${(v / 1e12).toFixed(1)} nghìn tỷ`;
    if (abs >= 1e9)  return `${(v / 1e9).toFixed(0)} tỷ`;
    if (abs >= 1e6)  return `${(v / 1e6).toFixed(0)} triệu`;
    return v.toLocaleString('vi-VN');
};

/**
 * Chart tooltip formatter for VND trillion values (input already divided by 1e12).
 */
export const formatChartTrillionLabel = (v: number, locale: FormatLocale = 'vi'): string => {
    if (locale === 'cn' || locale === 'tw') return `${v.toFixed(2)}${locale === 'tw' ? '萬億' : '万亿'}`;
    if (locale === 'en') return `${v.toFixed(2)}T`;
    return `${v.toFixed(2)} nghìn tỷ`;
};

export const exchangeColors: Record<string, string> = {
    'HOSE': 'bg-blue-100 text-blue-700 border-blue-200 dark:bg-blue-500/20 dark:text-blue-400 dark:border-blue-500/30',
    'HNX': 'bg-amber-100 text-amber-700 border-amber-200 dark:bg-amber-500/20 dark:text-amber-400 dark:border-amber-500/30',
    'UPCOM': 'bg-slate-100 text-slate-700 border-slate-200 dark:bg-slate-500/20 dark:text-slate-300 dark:border-slate-500/30',
};
