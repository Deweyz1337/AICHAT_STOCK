import { ArrowDown, ArrowUp } from "lucide-react";
import { t, useLanguageStore } from "../../lib/store/languageStore";
import { MobileSheet } from "../ui/mobile/MobileSheet";

const SORT_OPTIONS = [
  { labelKey: "screener.ticker", ordering: "ticker" },
  { labelKey: "screener.1day", ordering: "change_1d" },
  { labelKey: "screener.5day", ordering: "change_5d" },
  { labelKey: "screener.marketCap", ordering: "market_cap" },
  { labelKey: "screener.turnoverRate", ordering: "turnover_rate" },
];

interface MobileSortSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  ordering: string;
  onSortChange: (ordering: string) => void;
}

export function MobileSortSheet({ open, onOpenChange, ordering, onSortChange }: MobileSortSheetProps) {
  const language = useLanguageStore((state) => state.language);
  const selectedOrdering = ordering.replace(/^-/, "");
  const isDesc = ordering.startsWith("-");

  const selectOrdering = (nextOrdering: string) => {
    const resolvedOrdering = selectedOrdering === nextOrdering && !isDesc ? `-${nextOrdering}` : nextOrdering;
    onSortChange(resolvedOrdering);
    onOpenChange(false);
  };

  return (
    <MobileSheet
      open={open}
      onOpenChange={onOpenChange}
      title={t("ms.sortLabel", language)}
      snapPoints={["45%", "70%"]}
    >
      <div className="space-y-2">
        {SORT_OPTIONS.map((option) => {
          const selected = selectedOrdering === option.ordering;
          return (
            <button
              key={option.ordering}
              type="button"
              onClick={() => selectOrdering(option.ordering)}
              className={`mobile-touch-target flex w-full items-center justify-between border px-3 text-left text-sm font-semibold transition-colors ${
                selected
                  ? "border-[#ffb800] bg-[#181510] text-[#ffb800]"
                  : "border-[#2a2a2a] bg-[#0c0f0f] text-[#e2e2e2] active:bg-[#1a1c1c]"
              }`}
            >
              <span>{t(option.labelKey, language)}</span>
              {selected ? (
                isDesc ? <ArrowDown className="h-4 w-4" /> : <ArrowUp className="h-4 w-4" />
              ) : null}
            </button>
          );
        })}
      </div>
    </MobileSheet>
  );
}
