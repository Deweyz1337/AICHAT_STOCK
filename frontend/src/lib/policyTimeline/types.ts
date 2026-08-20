import type { Language } from '../store/languageStore';

export type PolicyCategory =
    | 'tax_fiscal'
    | 'banking_capital'
    | 'land_realestate'
    | 'institution_biz'
    | 'energy_infra'
    | 'labor_insurance'
    | 'investment_public';

export type PolicyStatus = 'active' | 'upcoming' | 'expired' | 'seasonal';

export interface PolicyEntry {
    id: string;
    legal_ref: string;
    title: Record<Language, string>;
    one_liner: Record<Language, string>;
    effective_date: string;           // YYYY-MM-DD
    end_date?: string;                // YYYY-MM-DD for seasonal policies
    category: PolicyCategory;
    source_url: string;
    extra_sources?: { label: string; url: string }[];
    impact_sectors: string[];
    affected_groups: Record<Language, string[]>;
    opportunity_sectors: Record<Language, string[]>;
    context: Record<Language, string>;
    key_provisions: Record<Language, string>;
    impact: Record<Language, string>;
    conclusion: Record<Language, string>;
}

export interface PolicyTimelineYearGroup {
    year: number;
    entries: PolicyEntry[];
}

export interface PolicyCategoryConfig {
    code: PolicyCategory | 'all';
    label: Record<Language, string>;
    color: string;
    textColor: string;
}
