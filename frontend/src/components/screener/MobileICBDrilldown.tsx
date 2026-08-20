import { useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { buildApiUrl } from "../../lib/api/base";
import { t, useLanguageStore } from "../../lib/store/languageStore";

interface ICBLevel {
  id: number | string;
  name: string;
  name_en?: string;
  name_cn?: string;
  name_tw?: string;
  names?: { vn?: string | null; en?: string | null; cn?: string | null; tw?: string | null } | null;
}

export interface MobileICBValue {
  icb_level1?: string;
  icb_level2?: string;
  icb_level3?: string;
  icb_level4?: string;
}

interface MobileICBDrilldownProps {
  value: MobileICBValue;
  onChange: (value: MobileICBValue) => void;
}

function normalizeResponse(data: unknown): ICBLevel[] {
  if (Array.isArray(data)) return data as ICBLevel[];
  if (data && typeof data === "object" && "results" in data && Array.isArray((data as { results?: unknown }).results)) {
    return (data as { results: ICBLevel[] }).results;
  }
  return [];
}

function getLocalizedName(item: ICBLevel, language: string): string {
  if (language === "en") return item.names?.en || item.name_en || item.name;
  if (language === "cn") return item.names?.cn || item.name_cn || item.name;
  if (language === "tw") return item.names?.tw || item.name_tw || item.name;
  return item.names?.vn || item.name;
}

async function fetchIcbLevel(level: 1 | 2 | 3 | 4, parent?: string): Promise<ICBLevel[]> {
  const path = `/icb-level${level}/`;
  const parentParam = level === 1 ? "" : `?icb_level${level - 1}=${parent}`;
  const response = await fetch(`${buildApiUrl(path)}${parentParam}`);
  if (!response.ok) throw new Error(`ICB level ${level} failed`);
  return normalizeResponse(await response.json());
}

export function MobileICBDrilldown({ value, onChange }: MobileICBDrilldownProps) {
  const language = useLanguageStore((state) => state.language);
  const [level, setLevel] = useState<1 | 2 | 3 | 4>(1);
  const [itemsByLevel, setItemsByLevel] = useState<Record<number, ICBLevel[]>>({});
  const [isLoading, setIsLoading] = useState(false);

  const activeParent = useMemo(() => {
    if (level === 2) return value.icb_level1;
    if (level === 3) return value.icb_level2;
    if (level === 4) return value.icb_level3;
    return undefined;
  }, [level, value.icb_level1, value.icb_level2, value.icb_level3]);

  useEffect(() => {
    if (level > 1 && !activeParent) return;
    let cancelled = false;
    setIsLoading(true);
    fetchIcbLevel(level, activeParent)
      .then((items) => {
        if (!cancelled) setItemsByLevel((current) => ({ ...current, [level]: items }));
      })
      .catch(() => {
        if (!cancelled) setItemsByLevel((current) => ({ ...current, [level]: [] }));
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeParent, level]);

  const items = itemsByLevel[level] || [];
  const levelLabels = [
    t("profile.icbLevel1", language),
    t("profile.icbLevel2", language),
    t("profile.icbLevel3", language),
    t("profile.icbLevel4", language),
  ];

  const selectedForLevel = (nextLevel: 1 | 2 | 3 | 4) => {
    if (nextLevel === 1) return value.icb_level1;
    if (nextLevel === 2) return value.icb_level2;
    if (nextLevel === 3) return value.icb_level3;
    return value.icb_level4;
  };

  const selectItem = (id: number | string) => {
    const selected = String(id);
    if (level === 1) {
      onChange({ icb_level1: selected });
      setLevel(2);
    } else if (level === 2) {
      onChange({ icb_level1: value.icb_level1, icb_level2: selected });
      setLevel(3);
    } else if (level === 3) {
      onChange({ icb_level1: value.icb_level1, icb_level2: value.icb_level2, icb_level3: selected });
      setLevel(4);
    } else {
      onChange({ ...value, icb_level4: selected });
    }
  };

  const goBack = () => {
    if (level === 1) return;
    const nextLevel = (level - 1) as 1 | 2 | 3;
    setLevel(nextLevel);
  };

  return (
    <div className="border border-[#2a2a2a] bg-[#0c0f0f]">
      <div className="flex h-11 items-center gap-2 border-b border-[#2a2a2a] px-2">
        <button
          type="button"
          onClick={goBack}
          disabled={level === 1}
          aria-label={t("aria.icbBack", language)}
          className="mobile-touch-target flex h-9 w-9 items-center justify-center disabled:opacity-30"
        >
          <ChevronLeft className="h-4 w-4" />
        </button>
        <div className="min-w-0 flex-1 truncate text-xs font-semibold text-[#d5c4ab]">
          {levelLabels.slice(0, level).join(" / ")}
        </div>
        <button
          type="button"
          onClick={() => {
            onChange({});
            setLevel(1);
          }}
          className="h-9 px-2 text-xs font-semibold text-[#ff6b6b]"
        >
          {t("action.clear", language)}
        </button>
      </div>
      <div className="max-h-[312px] overflow-y-auto">
        {isLoading ? (
          <div className="flex h-24 items-center justify-center text-sm text-[#a8a8a8]">{t("action.loading", language)}</div>
        ) : items.length ? (
          items.map((item) => {
            const selected = selectedForLevel(level) === String(item.id);
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => selectItem(item.id)}
                className={`flex h-12 w-full items-center justify-between border-b border-[#242424] px-3 text-left text-sm ${
                  selected ? "bg-[#181510] text-[#ffb800]" : "text-[#e2e2e2] active:bg-[#151515]"
                }`}
              >
                <span className="min-w-0 truncate">{getLocalizedName(item, language)}</span>
                {level < 4 ? <ChevronRight className="h-4 w-4 flex-none text-[#777777]" /> : null}
              </button>
            );
          })
        ) : (
          <div className="flex h-24 items-center justify-center text-sm text-[#a8a8a8]">{t("action.noData", language)}</div>
        )}
      </div>
    </div>
  );
}
