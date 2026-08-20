interface MobileRankingListProps {
  rows: Array<{
    id: string;
    title: string;
    subtitle?: string;
    primaryMetric: string;
    secondaryMetric?: string;
    tone?: "positive" | "negative" | "neutral";
  }>;
}

const toneClass = {
  positive: "text-[#00c853]",
  negative: "text-[#ff3b30]",
  neutral: "text-[#d5c4ab]",
};

export function MobileRankingList({ rows }: MobileRankingListProps) {
  if (!rows.length) return null;

  return (
    <ul data-mobile-ranking-list role="list" className="divide-y divide-[#2a2a2a] border-b border-[#2a2a2a] md:hidden">
      {rows.map((row) => (
        <li key={row.id} role="listitem" className="px-3 py-2">
          <div className="flex items-center justify-between gap-3">
            <div className="min-w-0">
              <p className="truncate text-mobile-label font-semibold text-[#e2e2e2]">{row.title}</p>
              {row.subtitle ? (
                <p className="truncate text-mobile-data-secondary text-[#a8a8a8]">{row.subtitle}</p>
              ) : null}
            </div>
            <div className="shrink-0 text-right">
              <div className={`text-mobile-data-primary font-semibold ${toneClass[row.tone || "neutral"]}`}>
                {row.primaryMetric}
              </div>
              {row.secondaryMetric ? (
                <div className="text-mobile-data-secondary text-[#a8a8a8]">{row.secondaryMetric}</div>
              ) : null}
            </div>
          </div>
        </li>
      ))}
    </ul>
  );
}
