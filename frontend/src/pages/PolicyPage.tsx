import { useState, useMemo } from "react";
import { t, useLanguageStore } from "../lib/store/languageStore";
import type { Language } from "../lib/store/languageStore";
import type { PolicyEntry, PolicyCategoryConfig } from "../lib/policyTimeline/types";
import { usePolicies, usePolicyCategories } from "../lib/hooks/usePolicies";
import { groupByYear, filterByCategory, getPolicyStatus, getStatusColor, getStatusLabel, getCategoryConfig } from "../lib/policyTimeline/helpers";
import { PolicyTimeline } from "../components/policy/PolicyTimeline";
import { ArrowLeft, Calendar, Scale, AlertTriangle, Loader2 } from "lucide-react";

// ============================================
// Policy Detail View
// ============================================
function PolicyDetailView({ policy, categories, onBack }: { policy: PolicyEntry; categories: PolicyCategoryConfig[]; onBack: () => void }) {
    const language = useLanguageStore((s) => s.language);
    const cat = getCategoryConfig(policy.category, categories);
    const status = getPolicyStatus(policy);
    const statusColor = getStatusColor(status);
    const statusLabel = getStatusLabel(status, language);

    const sections: { titleKey: string; content: string }[] = [
        { titleKey: 'policy.context', content: policy.context[language] },
        { titleKey: 'policy.keyProvisions', content: policy.key_provisions[language] },
        { titleKey: 'policy.impact', content: policy.impact[language] },
        { titleKey: 'policy.conclusion', content: policy.conclusion[language] },
    ];

    return (
        <div className="custom-scrollbar mx-auto h-full min-h-0 max-w-4xl flex-1 overflow-y-auto p-6">
            {/* Back Button */}
            <button
                onClick={onBack}
                className="inline-flex items-center gap-1.5 text-sm text-[#ffdca1] hover:text-[#ffb800] transition-colors mb-6 cursor-pointer"
            >
                <ArrowLeft className="w-4 h-4" />
                {t("policy.backToList", language)}
            </button>

            {/* Title */}
            <h1 className="text-xl sm:text-2xl font-bold text-[#f1f1f1] mb-2 leading-tight">
                {policy.title[language]}
            </h1>

            {/* Legal ref */}
            <div className="flex items-center gap-2 text-sm text-[#8f8f8f] mb-4">
                <Scale className="w-4 h-4" />
                <span className="font-mono">{policy.legal_ref}</span>
            </div>

            {/* Meta bar */}
            <div className="flex flex-wrap items-center gap-3 text-sm text-[#c0c0c0] mb-6 pb-4 border-b border-[#2a2a2a]">
                <span className="inline-flex items-center gap-1">
                    <Calendar className="w-4 h-4" />
                    {t("policy.effectiveDate", language)}: {policy.effective_date}
                    {policy.end_date && ` → ${policy.end_date}`}
                </span>
                {/* Category badge */}
                <span
                    className="inline-flex items-center px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider"
                    style={{ backgroundColor: cat?.color, color: cat?.textColor }}
                >
                    {cat?.label[language]}
                </span>
                {/* Status badge */}
                <span
                    className="inline-flex items-center px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider border"
                    style={{ borderColor: statusColor, color: statusColor, backgroundColor: `${statusColor}15` }}
                >
                    {statusLabel}
                </span>
            </div>

            {/* Summary box */}
            <div className="bg-[#111111] border border-[#2a2a2a] p-4 mb-6">
                <p className="text-xs font-bold text-[#ffb800] uppercase tracking-wide mb-1">
                    {t("policy.summary", language)}
                </p>
                <p className="text-sm text-[#d5c4ab] leading-relaxed">
                    {policy.one_liner[language]}
                </p>
            </div>

            {/* Content sections */}
            {sections.map(({ titleKey, content }) => (
                <div key={titleKey} className="mb-6">
                    <h2 className="text-base font-bold text-[#ffdca1] mb-2">
                        {t(titleKey, language)}
                    </h2>
                    <p className="text-[13px] text-[#d0d0d0] leading-relaxed">
                        {content}
                    </p>
                </div>
            ))}

            {/* Affected groups & opportunities */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 mb-6">
                <div className="bg-[#111111] border border-[#2a2a2a] p-3">
                    <p className="text-[10px] font-bold text-[#ffb800] uppercase tracking-wide mb-2">
                        {t("policy.affectedGroups", language)}
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                        {policy.affected_groups[language].map((group) => (
                            <span key={group} className="inline-block px-2 py-0.5 text-[11px] bg-[#1a1a1a] border border-[#333] text-[#c0c0c0]">
                                {group}
                            </span>
                        ))}
                    </div>
                </div>
                <div className="bg-[#111111] border border-[#2a2a2a] p-3">
                    <p className="text-[10px] font-bold text-[#00c853] uppercase tracking-wide mb-2">
                        {t("policy.opportunities", language)}
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                        {policy.opportunity_sectors[language].map((sector) => (
                            <span key={sector} className="inline-block px-2 py-0.5 text-[11px] bg-[#0a1a0a] border border-[#1a3a1a] text-[#60d080]">
                                {sector}
                            </span>
                        ))}
                    </div>
                </div>
            </div>

            {/* Impact sector tags */}
            <div className="mb-6">
                <p className="text-[10px] font-bold text-[#8f8f8f] uppercase tracking-wide mb-2">
                    {t("policy.impactSectors", language)}
                </p>
                <div className="flex flex-wrap gap-1.5">
                    {policy.impact_sectors.map((sector) => (
                        <span key={sector} className="inline-block px-2 py-0.5 text-[11px] bg-[#1a1a1a] border border-[#2a2a2a] text-[#8f8f8f]">
                            {sector}
                        </span>
                    ))}
                </div>
            </div>

            {/* Disclaimer */}
            <div className="mt-6 p-3 border border-[#3a3a1a] bg-[#1a1a0a] flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 text-[#ffb800] shrink-0 mt-0.5" />
                <p className="text-[11px] text-[#8f8f8f] leading-relaxed">
                    {t("policy.disclaimer", language)}
                </p>
            </div>
        </div>
    );
}

// ============================================
// Sidebar: Upcoming Policies + Category Filter
// ============================================
function PolicySidebar({
    selectedCategory,
    onSelectCategory,
    upcomingPolicies,
    onSelectPolicy,
    categories,
    language,
}: {
    selectedCategory: string;
    onSelectCategory: (code: string) => void;
    upcomingPolicies: PolicyEntry[];
    onSelectPolicy: (p: PolicyEntry) => void;
    categories: PolicyCategoryConfig[];
    language: Language;
}) {
    return (
        <aside className="hidden h-full min-h-0 flex-col overflow-y-auto border-l border-[#2a2a2a] bg-[#0e0e0e] md:flex md:w-[35%]">
            {/* Categories */}
            <div className="border-b border-[#2a2a2a]">
                <div className="h-[28px] bg-[#141414] px-[8px] flex items-center">
                    <span className="font-heading-md text-[11px] text-[#ffb800] uppercase tracking-wide">
                        {t("policy.policyArea", language)}
                    </span>
                </div>
                <div className="p-[8px] flex flex-wrap gap-[6px]">
                    {categories.map((area) => {
                        const isSelected = selectedCategory === area.code;
                        return (
                            <button
                                key={area.code}
                                onClick={() => onSelectCategory(area.code)}
                                className="px-[8px] py-[3px] text-[11px] font-bold border transition-colors cursor-pointer"
                                style={{
                                    backgroundColor: isSelected ? area.color : 'transparent',
                                    color: isSelected ? area.textColor : '#d5c4ab',
                                    borderColor: isSelected ? area.textColor : '#2a2a2a'
                                }}
                            >
                                {area.label[language]}
                            </button>
                        );
                    })}
                </div>
            </div>

            {/* Upcoming policies */}
            <div>
                <div className="h-[28px] bg-[#141414] px-[8px] flex items-center border-b border-[#2a2a2a]">
                    <span className="font-heading-md text-[11px] text-[#ffb800] uppercase tracking-wide">
                        {t("policy.recentArticles", language)}
                    </span>
                </div>
                <div className="flex flex-col">
                    {upcomingPolicies.length === 0 ? (
                        <div className="px-[8px] py-3 text-xs text-[#666]">—</div>
                    ) : (
                        upcomingPolicies.map((policy) => {
                            const cat = getCategoryConfig(policy.category, categories);
                            return (
                                <div
                                    key={policy.id}
                                    onClick={() => onSelectPolicy(policy)}
                                    className="flex items-start gap-2 px-[8px] py-[6px] border-b border-[#2a2a2a] hover:bg-[#1a1c1c] transition-colors cursor-pointer"
                                >
                                    <span
                                        className="shrink-0 mt-[6px] w-[4px] h-[4px] rounded-[1px]"
                                        style={{ backgroundColor: cat?.color }}
                                    />
                                    <div className="min-w-0 flex-1">
                                        <span className="font-label-md text-[12px] text-[#f1f1f1] leading-[16px] line-clamp-2">
                                            {policy.title[language]}
                                        </span>
                                        <span className="font-data-secondary text-data-secondary text-[#8f8f8f] block mt-[2px]">
                                            {policy.effective_date}
                                        </span>
                                    </div>
                                </div>
                            );
                        })
                    )}
                </div>
            </div>
        </aside>
    );
}

// ============================================
// Loading State
// ============================================
function PolicyLoadingState() {
    return (
        <main className="flex h-full min-h-0 flex-1 items-center justify-center bg-[#0a0a0a]">
            <div className="flex items-center gap-3 text-[#8f8f8f]">
                <Loader2 className="w-5 h-5 animate-spin" />
                <span className="text-sm">Loading policies...</span>
            </div>
        </main>
    );
}

// ============================================
// Error State
// ============================================
function PolicyErrorState({ message }: { message: string }) {
    return (
        <main className="flex h-full min-h-0 flex-1 items-center justify-center bg-[#0a0a0a]">
            <div className="text-center">
                <AlertTriangle className="w-8 h-8 text-[#ffb800] mx-auto mb-3" />
                <p className="text-sm text-[#c0c0c0]">{message}</p>
            </div>
        </main>
    );
}

// ============================================
// Main PolicyPage
// ============================================
export default function PolicyPage() {
    const language = useLanguageStore((state) => state.language);
    const [selectedPolicyId, setSelectedPolicyId] = useState<string | null>(null);
    const [selectedCategory, setSelectedCategory] = useState<string>('all');

    // Fetch data from API
    const { data: policies = [], isLoading: policiesLoading, error: policiesError } = usePolicies();
    const { data: categories = [], isLoading: categoriesLoading } = usePolicyCategories();

    const filteredPolicies = useMemo(() => {
        return filterByCategory(policies, selectedCategory);
    }, [policies, selectedCategory]);

    const timelineGroups = useMemo(() => {
        return groupByYear(filteredPolicies);
    }, [filteredPolicies]);

    const upcomingPolicies = useMemo(() => {
        const today = new Date().toISOString().slice(0, 10);
        return policies
            .filter((p) => p.effective_date > today)
            .sort((a, b) => a.effective_date.localeCompare(b.effective_date))
            .slice(0, 5);
    }, [policies]);

    const selectedPolicy = useMemo(() => {
        return selectedPolicyId ? policies.find((p) => p.id === selectedPolicyId) ?? null : null;
    }, [selectedPolicyId, policies]);

    // Loading state
    if (policiesLoading || categoriesLoading) {
        return <PolicyLoadingState />;
    }

    // Error state
    if (policiesError) {
        return <PolicyErrorState message={policiesError instanceof Error ? policiesError.message : 'Failed to load policies'} />;
    }

    return (
        <main className="flex min-h-0 flex-1 overflow-hidden bg-[#0a0a0a]">
            {selectedPolicy ? (
                <PolicyDetailView
                    policy={selectedPolicy}
                    categories={categories}
                    onBack={() => setSelectedPolicyId(null)}
                />
            ) : (
                <div className="flex min-h-0 flex-1 overflow-hidden bg-[#0a0a0a]">
                    {/* Timeline (65% width) */}
                    <div className="custom-scrollbar flex-1 overflow-y-auto p-4 md:w-[65%]">
                        {/* Mobile Category Filters */}
                        <div className="md:hidden flex overflow-x-auto whitespace-nowrap gap-[6px] pb-3 mb-3 border-b border-[#2a2a2a] shrink-0">
                            {categories.map((area) => {
                                const isSelected = selectedCategory === area.code;
                                return (
                                    <button
                                        key={area.code}
                                        onClick={() => setSelectedCategory(area.code)}
                                        className="px-[8px] py-[3px] text-[11px] font-bold border transition-colors cursor-pointer shrink-0"
                                        style={{
                                            backgroundColor: isSelected ? area.color : 'transparent',
                                            color: isSelected ? area.textColor : '#d5c4ab',
                                            borderColor: isSelected ? area.textColor : '#2a2a2a'
                                        }}
                                    >
                                        {area.label[language]}
                                    </button>
                                );
                            })}
                        </div>

                        {/* Policy count */}
                        <div className="mb-4 text-[11px] text-[#666] font-mono">
                            {filteredPolicies.length} {language === 'vi' ? 'chính sách' : language === 'en' ? 'policies' : '项政策'}
                            {selectedCategory !== 'all' && (
                                <button
                                    onClick={() => setSelectedCategory('all')}
                                    className="ml-2 text-[#ffdca1] hover:text-[#ffb800] cursor-pointer"
                                >
                                    ✕ {language === 'vi' ? 'Bỏ lọc' : language === 'en' ? 'Clear' : '清除'}
                                </button>
                            )}
                        </div>

                        {/* Timeline */}
                        <PolicyTimeline
                            groups={timelineGroups}
                            onSelectPolicy={(p) => setSelectedPolicyId(p.id)}
                            emptyTitle={t("policy.noPolicies", language)}
                            emptyDescription={t("policy.noPoliciesDesc", language)}
                        />
                    </div>

                    {/* Sidebar */}
                    <PolicySidebar
                        selectedCategory={selectedCategory}
                        onSelectCategory={setSelectedCategory}
                        upcomingPolicies={upcomingPolicies}
                        onSelectPolicy={(p) => setSelectedPolicyId(p.id)}
                        categories={categories}
                        language={language}
                    />
                </div>
            )}
        </main>
    );
}
