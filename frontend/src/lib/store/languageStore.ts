import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export type Language = 'vi' | 'en' | 'cn' | 'tw';
export type PayloadLanguage = 'vn' | 'en' | 'cn' | 'tw';

export interface LanguageLabels {
    countryCode: string;
    name: string;
    nativeName: string;
}

export const LANGUAGES: Record<Language, LanguageLabels> = {
    vi: { countryCode: 'vn', name: 'Vietnamese', nativeName: 'Tiếng Việt' },
    en: { countryCode: 'us', name: 'English', nativeName: 'English' },
    cn: { countryCode: 'cn', name: 'Chinese Simplified', nativeName: '中文' },
    tw: { countryCode: 'tw', name: 'Chinese Traditional', nativeName: '繁體中文' },
};

export const LANGUAGE_CODES: Language[] = ['vi', 'en', 'cn', 'tw'];

export function toPayloadLanguage(language: Language): PayloadLanguage {
    return language === 'vi' ? 'vn' : language;
}

export function getLanguageLocale(language: Language): string {
    switch (language) {
        case 'en':
            return 'en-US';
        case 'cn':
            return 'zh-CN';
        case 'tw':
            return 'zh-TW';
        case 'vi':
        default:
            return 'vi-VN';
    }
}

interface LanguageState {
    language: Language;
    setLanguage: (lang: Language) => void;
}

export const useLanguageStore = create<LanguageState>()(
    persist(
        (set) => ({
            language: 'vi',
            setLanguage: (lang) => set({ language: lang }),
        }),
        {
            name: 'language-storage',
        }
    )
);

export function getLocalizedName(
    norm: { name?: string | null; name_en?: string | null; name_cn?: string | null; name_tw?: string | null } | null | undefined,
    language: Language
): string {
    if (!norm) return '';

    switch (language) {
        case 'en':
            return norm.name_en || norm.name || '';
        case 'cn':
            return norm.name_cn || norm.name || '';
        case 'tw':
            return norm.name_tw || norm.name || '';
        case 'vi':
        default:
            return norm.name || '';
    }
}

export interface CompanyNameFields {
    name?: string | null;
    name_en?: string | null;
    name_cn?: string | null;
    name_tw?: string | null;
    names?: { vn?: string | null; en?: string | null; cn?: string | null; tw?: string | null } | null;
}

export function getCompanyDisplayName(
    company: CompanyNameFields | null | undefined,
    language: Language,
    fallback: string = ''
): string {
    if (!company) return fallback;
    const vn = company.names?.vn || company.name || '';
    const en = company.names?.en || company.name_en || '';
    const cn = company.names?.cn || company.name_cn || '';
    const tw = company.names?.tw || company.name_tw || '';

    switch (language) {
        case 'en':
            return en || vn || cn || tw || fallback;
        case 'cn':
            return cn || vn || en || tw || fallback;
        case 'tw':
            return tw || vn || en || cn || fallback;
        case 'vi':
        default:
            return vn || en || cn || tw || fallback;
    }
}

export function getLocalizedUnit(
    norm: { unit?: string | null; unit_en?: string | null; unit_cn?: string | null; unit_tw?: string | null } | null | undefined,
    language: Language
): string {
    if (!norm) return '';

    switch (language) {
        case 'en':
            return norm.unit_en || norm.unit || '';
        case 'cn':
            return norm.unit_cn || norm.unit || '';
        case 'tw':
            return norm.unit_tw || norm.unit || '';
        case 'vi':
        default:
            return norm.unit || '';
    }
}

export { t, createTranslator, formatTranslation, translations } from '../i18n/translations';
