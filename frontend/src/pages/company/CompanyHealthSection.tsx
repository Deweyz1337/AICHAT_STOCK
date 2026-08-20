import type { Dispatch, SetStateAction } from "react";

import { HealthScoreCard, type HealthScoreData } from "../../components/company/HealthScoreCard";
import { t, type Language } from "../../lib/store/languageStore";

interface CompanyHealthSectionProps {
  language: Language;
  ticker: string;
  healthScoreData: HealthScoreData | null;
  healthScoreLoading: boolean;
  healthPeriodType: "quarterly" | "yearly";
  setHealthPeriodType: Dispatch<SetStateAction<"quarterly" | "yearly">>;
  healthYear: number | null;
  setHealthYear: Dispatch<SetStateAction<number | null>>;
  healthPeriod: string | null;
  setHealthPeriod: Dispatch<SetStateAction<string | null>>;
  availableHealthPeriods: { year: number; period: string }[];
  formatHealthPeriodOption: (year: number, period: string) => string;
}

export function CompanyHealthSection({
  language,
  ticker,
  healthScoreData,
  healthScoreLoading,
  healthPeriodType,
  setHealthPeriodType,
  healthYear,
  setHealthYear,
  healthPeriod,
  setHealthPeriod,
  availableHealthPeriods,
  formatHealthPeriodOption,
}: CompanyHealthSectionProps) {
  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3 flex-wrap justify-end">
        <div className="flex bg-[#111111] p-1 border border-[#2a2a2a] rounded-none">
          <button
            onClick={() => { setHealthPeriodType("quarterly"); setHealthYear(null); setHealthPeriod(null); }}
            className={`px-4 py-1.5 text-xs sm:text-sm font-medium rounded-none transition ${healthPeriodType === "quarterly"
                ? "bg-[#ffb800] text-[#0a0a0a] font-bold"
                : "text-muted-foreground hover:bg-[#1a1c1c]"
              }`}
          >
            {t("report.quarter", language) || "Quarter"}
          </button>
          <button
            onClick={() => { setHealthPeriodType("yearly"); setHealthYear(null); setHealthPeriod(null); }}
            className={`px-4 py-1.5 text-xs sm:text-sm font-medium rounded-none transition ${healthPeriodType === "yearly"
                ? "bg-[#ffb800] text-[#0a0a0a] font-bold"
                : "text-muted-foreground hover:bg-[#1a1c1c]"
              }`}
          >
            {t("report.year", language) || "Year"}
          </button>
        </div>

        {availableHealthPeriods.length > 0 && (
          <select
            value={
              healthYear
                ? (healthPeriodType === "quarterly" && healthPeriod ? `${healthPeriod} ${healthYear}` : `${healthYear}`)
                : ""
            }
            onChange={(e) => {
              const val = e.target.value;
              if (!val) {
                setHealthYear(null);
                setHealthPeriod(null);
              } else if (healthPeriodType === "quarterly") {
                const [q, y] = val.split(" ");
                setHealthPeriod(q);
                setHealthYear(Number(y));
              } else {
                setHealthYear(Number(val));
                setHealthPeriod(null);
              }
            }}
            className="bg-[#111111] border border-[#2a2a2a] rounded-none px-3 py-2 text-sm text-foreground focus:outline-none focus:border-[#ffb800] shadow-sm"
          >
            <option value="">{t("action.latest", language) || "Latest"}</option>

            {healthPeriodType === "quarterly"
              ? availableHealthPeriods.map((period) => (
                  <option key={`${period.period} ${period.year}`} value={`${period.period} ${period.year}`}>
                    {formatHealthPeriodOption(period.year, period.period)}
                  </option>
                ))
              : Array.from(new Set(availableHealthPeriods.map((period) => period.year))).map((year) => (
                  <option key={year} value={`${year}`}>{year}</option>
                ))
            }
          </select>
        )}
      </div>
      <HealthScoreCard
        data={healthScoreData}
        isLoading={healthScoreLoading}
        language={language}
        ticker={ticker}
        periodType={healthPeriodType}
        year={healthYear}
        period={healthPeriod}
      />
    </div>
  );
}
