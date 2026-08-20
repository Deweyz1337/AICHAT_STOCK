interface MobileStatisticsTabsProps {
  tabs: Array<{ id: string; label: string }>;
  activeTab: string;
  onChange: (id: string) => void;
}

export function MobileStatisticsTabs({ tabs, activeTab, onChange }: MobileStatisticsTabsProps) {
  return (
    <div data-mobile-statistics-tabs className="border-b border-[#2a2a2a] bg-[#111111] px-2 py-2 md:hidden">
      <div
        className="flex gap-1 overflow-x-auto"
        role="tablist"
        aria-label="Statistics sections"
      >
        {tabs.map((tab) => {
          const isActive = tab.id === activeTab;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={isActive}
              onClick={() => onChange(tab.id)}
              className={`mobile-touch-target shrink-0 rounded-full border px-2 text-mobile-tab font-semibold transition-colors ${
                isActive
                  ? "border-[#ffb800] bg-[#ffb800] text-[#0a0a0a]"
                  : "border-[#2a2a2a] bg-[#141616] text-[#d5c4ab] active:border-[#ffb800] active:text-[#ffb800]"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}
