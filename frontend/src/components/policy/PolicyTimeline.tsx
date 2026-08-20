import type { PolicyEntry, PolicyTimelineYearGroup, PolicyCategoryConfig } from '../../lib/policyTimeline/types';
import { getCategoryConfig, getPolicyStatus, getStatusColor, getStatusLabel } from '../../lib/policyTimeline/helpers';
import { useLanguageStore } from '../../lib/store/languageStore';
import { usePolicyCategories } from '../../lib/hooks/usePolicies';

// ============================================
// PolicyTimeline — vertical timeline grouped by year
// Adapted from CompanyTimeline pattern
// ============================================

interface PolicyTimelineProps {
    groups: PolicyTimelineYearGroup[];
    onSelectPolicy: (policy: PolicyEntry) => void;
    emptyTitle: string;
    emptyDescription: string;
}

function PolicyTimelineCard({ entry, categories, onSelect }: { entry: PolicyEntry; categories: PolicyCategoryConfig[]; onSelect: () => void }) {
    const language = useLanguageStore((s) => s.language);
    const cat = getCategoryConfig(entry.category, categories);
    const status = getPolicyStatus(entry);
    const statusColor = getStatusColor(status);
    const statusLabel = getStatusLabel(status, language);

    return (
        <article
            onClick={onSelect}
            className="group cursor-pointer border-b border-[#2a2a2a] py-3 last:border-b-0 transition-colors duration-100 hover:bg-[#1a1c1c] px-3"
        >
            {/* Row 1: date + title + badges */}
            <div className="flex items-start gap-3">
                {/* Date column */}
                <div className="shrink-0 w-[90px] font-mono text-xs font-bold text-[#d5c4ab] pt-[2px]">
                    {entry.effective_date}
                </div>

                {/* Content column */}
                <div className="min-w-0 flex-1">
                    {/* Title line */}
                    <div className="flex flex-wrap items-center gap-2">
                        <span
                            className="shrink-0 h-2.5 w-2.5 rounded-full"
                            style={{ backgroundColor: cat?.color }}
                        />
                        <span className="text-sm font-bold text-[#f1f1f1] group-hover:text-[#ffdca1] transition-colors truncate">
                            {entry.title[language]}
                        </span>
                        {/* Category badge */}
                        <span
                            className="inline-block px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider shrink-0"
                            style={{ backgroundColor: cat?.color, color: cat?.textColor }}
                        >
                            {cat?.label[language]}
                        </span>
                        {/* Status badge */}
                        <span
                            className="inline-block px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider shrink-0 border"
                            style={{ borderColor: statusColor, color: statusColor, backgroundColor: `${statusColor}15` }}
                        >
                            {statusLabel}
                        </span>
                    </div>

                    {/* Legal ref */}
                    <div className="mt-1 text-[11px] font-mono text-[#8f8f8f]">
                        {entry.legal_ref}
                    </div>

                    {/* One liner */}
                    <p className="mt-1 text-xs text-[#c0c0c0] line-clamp-2 leading-[18px]">
                        {entry.one_liner[language]}
                    </p>

                    {/* Sector tags */}
                    <div className="flex flex-wrap gap-1 mt-2">
                        {entry.impact_sectors.slice(0, 4).map((sector) => (
                            <span
                                key={sector}
                                className="inline-block px-[5px] py-[1px] text-[9px] bg-[#1a1a1a] border border-[#2a2a2a] text-[#8f8f8f] leading-[13px]"
                            >
                                {sector}
                            </span>
                        ))}
                    </div>
                </div>

                {/* Arrow indicator */}
                <div className="shrink-0 pt-1 text-[#444] group-hover:text-[#ffdca1] transition-colors">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                        <polyline points="9 18 15 12 9 6" />
                    </svg>
                </div>
            </div>
        </article>
    );
}

function TimelineYearGroup({ group, categories, onSelectPolicy }: { group: PolicyTimelineYearGroup; categories: PolicyCategoryConfig[]; onSelectPolicy: (p: PolicyEntry) => void }) {
    return (
        <section className="grid grid-cols-[72px_minmax(0,1fr)] gap-4">
            {/* Year label */}
            <div className="pt-3 font-mono text-lg font-bold text-[#ffb800]">{group.year}</div>

            {/* Timeline line + cards */}
            <div className="relative border-l border-[#3a3a3a] pl-4">
                {/* Year dot */}
                <div className="absolute left-[-5px] top-4 h-2.5 w-2.5 rounded-full bg-[#ffb800]" />

                {/* Cards container */}
                <div className="border border-[#2a2a2a] bg-[#111111]">
                    {group.entries.map((entry) => (
                        <PolicyTimelineCard
                            key={entry.id}
                            entry={entry}
                            categories={categories}
                            onSelect={() => onSelectPolicy(entry)}
                        />
                    ))}
                </div>

                {/* Entry count */}
                <div className="mt-1 text-[10px] text-[#555] font-mono pl-1">
                    {group.entries.length} {group.entries.length === 1 ? 'policy' : 'policies'}
                </div>
            </div>
        </section>
    );
}

export function PolicyTimeline({ groups, onSelectPolicy, emptyTitle, emptyDescription }: PolicyTimelineProps) {
    const { data: categories = [] } = usePolicyCategories();

    if (groups.length === 0) {
        return (
            <div className="border border-[#2a2a2a] bg-[#111111] p-8 text-center">
                <div className="text-base font-bold text-[#f1f1f1]">{emptyTitle}</div>
                <p className="mt-2 text-sm text-[#8f8f8f]">{emptyDescription}</p>
            </div>
        );
    }

    return (
        <div className="space-y-6">
            {groups.map((group) => (
                <TimelineYearGroup
                    key={group.year}
                    group={group}
                    categories={categories}
                    onSelectPolicy={onSelectPolicy}
                />
            ))}
        </div>
    );
}
