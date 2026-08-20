import type { Language } from '../store/languageStore';
import type { PolicyEntry, PolicyTimelineYearGroup, PolicyCategoryConfig, PolicyStatus } from './types';

// ============================================
// i18n helper — compact 4-language record
// ============================================
export function L(vi: string, en: string, cn: string, tw: string): Record<Language, string> {
    return { vi, en, cn, tw };
}

export function LA(vi: string[], en: string[], cn: string[], tw: string[]): Record<Language, string[]> {
    return { vi, en, cn, tw };
}

// Note: POLICY_CATEGORIES is now fetched from API via usePolicyCategories() hook.

// ============================================
// Status Logic
// ============================================
export function getPolicyStatus(entry: PolicyEntry): PolicyStatus {
    const today = new Date().toISOString().slice(0, 10);
    if (entry.end_date && entry.end_date < today) return 'expired';
    if (entry.effective_date > today) return 'upcoming';
    if (entry.end_date) return 'seasonal';
    return 'active';
}

export function getStatusLabel(status: PolicyStatus, lang: Language): string {
    const labels: Record<PolicyStatus, Record<Language, string>> = {
        active: L('Đã hiệu lực', 'Active', '已生效', '已生效'),
        upcoming: L('Sắp hiệu lực', 'Upcoming', '即将生效', '即將生效'),
        expired: L('Hết hiệu lực', 'Expired', '已失效', '已失效'),
        seasonal: L('Có thời hạn', 'Seasonal', '限期有效', '限期有效'),
    };
    return labels[status][lang];
}

export function getStatusColor(status: PolicyStatus): string {
    switch (status) {
        case 'active': return '#00c853';
        case 'upcoming': return '#ffb800';
        case 'expired': return '#666666';
        case 'seasonal': return '#60d0d0';
    }
}

// ============================================
// Grouping & Filtering
// ============================================
export function groupByYear(entries: PolicyEntry[]): PolicyTimelineYearGroup[] {
    const map = new Map<number, PolicyEntry[]>();
    for (const entry of entries) {
        const year = parseInt(entry.effective_date.slice(0, 4), 10);
        if (!map.has(year)) map.set(year, []);
        map.get(year)!.push(entry);
    }
    // Sort years descending, entries within each year descending by date
    return Array.from(map.entries())
        .sort(([a], [b]) => b - a)
        .map(([year, items]) => ({
            year,
            entries: items.sort((a, b) => b.effective_date.localeCompare(a.effective_date)),
        }));
}

export function filterByCategory(entries: PolicyEntry[], category: string): PolicyEntry[] {
    if (category === 'all') return entries;
    return entries.filter((e) => e.category === category);
}

export function getCategoryConfig(code: string, categories: PolicyCategoryConfig[]): PolicyCategoryConfig | undefined {
    return categories.find((c) => c.code === code);
}
