import type { Dispatch, SetStateAction } from "react";

import { BCTTSummaryTable, FinancialReportTable } from "../../components/company/FinancialReportTable";
import type { FinancialReport, ReportType } from "../../lib/hooks/useFinancialReports";
import { t, type Language } from "../../lib/store/languageStore";

interface CompanyFinancialsSectionProps {
  language: Language;
  selectedReportType: ReportType;
  setSelectedReportType: Dispatch<SetStateAction<ReportType>>;
  selectedPeriodType: "quarterly" | "yearly";
  setSelectedPeriodType: Dispatch<SetStateAction<"quarterly" | "yearly">>;
  sortOrder: "desc" | "asc";
  setSortOrder: Dispatch<SetStateAction<"desc" | "asc">>;
  periodLimit: number;
  setPeriodLimit: Dispatch<SetStateAction<number>>;
  displayUnit: "ngan" | "trieu" | "ti";
  setDisplayUnit: Dispatch<SetStateAction<"ngan" | "trieu" | "ti">>;
  showUnitDropdown: boolean;
  currencyLabel: string;
  isCnTw: boolean;
  reportsLoading: boolean;
  processedBCTT: { KQKD: FinancialReport[]; CDKT: FinancialReport[]; CSTC: FinancialReport[] };
  processedReports: FinancialReport[];
  tableUnitLabel: string;
}

export function CompanyFinancialsSection({
  language,
  selectedReportType,
  setSelectedReportType,
  selectedPeriodType,
  setSelectedPeriodType,
  sortOrder,
  setSortOrder,
  periodLimit,
  setPeriodLimit,
  displayUnit,
  setDisplayUnit,
  showUnitDropdown,
  currencyLabel,
  isCnTw,
  reportsLoading,
  processedBCTT,
  processedReports,
  tableUnitLabel,
}: CompanyFinancialsSectionProps) {
  return (
    <div>
      <div className="mb-6 space-y-3">
        <div className="flex items-center gap-2 flex-wrap">
          <h2 className="text-2xl sm:text-3xl font-bold text-foreground whitespace-nowrap">
            {t("company.financials", language) || "Financial Reports"}
          </h2>
          <div className="flex flex-wrap gap-1.5">
            {[
              { value: "BCTT", label: t("report.summary", language) || "Summary" },
              { value: "CDKT", label: t("report.balanceSheet", language) || "Balance Sheet" },
              { value: "KQKD", label: t("report.incomeStatement", language) || "Income Statement" },
              { value: "LCTT", label: t("report.cashFlow", language) || "Cash Flow" },
              { value: "CSTC", label: t("report.financialRatios", language) || "Financial Ratios" },
              { value: "CTKH", label: t("report.businessPlan", language) || "Business Plan" },
            ].map((opt) => (
              <button
                key={opt.value}
                onClick={() => setSelectedReportType(opt.value as ReportType)}
                className={`px-[0.4375rem] py-1 sm:px-[0.4375rem] sm:py-1.5 rounded-full text-xs sm:text-sm font-medium transition border
                ${selectedReportType === opt.value
                    ? "bg-primary text-primary-foreground shadow-sm border-primary/70"
                    : "bg-muted text-foreground border-border/80 hover:border-border"}`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center justify-end gap-3 flex-wrap">
          <select
            value={sortOrder}
            onChange={(e) => setSortOrder(e.target.value as "asc" | "desc")}
            className="bg-[#111111] border border-[#2a2a2a] rounded-none px-3 py-2 text-sm text-foreground focus:outline-none focus:border-[#ffb800] shadow-sm"
          >
            <option value="desc">{t("report.sortNewest", language) || "Newest"}</option>
            <option value="asc">{t("report.sortOldest", language) || "Oldest"}</option>
          </select>

          <select
            value={periodLimit}
            onChange={(e) => setPeriodLimit(Number(e.target.value))}
            className="bg-[#111111] border border-[#2a2a2a] rounded-none px-3 py-2 text-sm text-foreground focus:outline-none focus:border-[#ffb800] shadow-sm"
          >
            {[1, 2, 3, 4].map((n) => (
              <option key={n} value={n}>
                {n} {t("report.period", language) || "Period"}
              </option>
            ))}
          </select>

          {showUnitDropdown && (
            <select
              value={displayUnit}
              onChange={(e) => setDisplayUnit(e.target.value as "ngan" | "trieu" | "ti")}
              className="bg-[#111111] border border-[#2a2a2a] rounded-none px-3 py-2 text-sm text-foreground focus:outline-none focus:border-[#ffb800] shadow-sm"
            >
              <option value="ngan">{t("unit.thousand", language)} {currencyLabel}</option>
              <option value="trieu">{t("unit.million", language)} {currencyLabel}</option>
              <option value="ti">{isCnTw ? t("unit.yi", language) : t("unit.billion", language)} {currencyLabel}</option>
            </select>
          )}

          {selectedReportType !== "CTKH" && (
            <div className="flex items-center gap-1 rounded-none border border-[#2a2a2a] bg-[#111111] p-1 w-fit">
              <button
                onClick={() => setSelectedPeriodType("quarterly")}
                className={`px-4 py-1.5 text-xs sm:text-sm font-medium rounded-none transition ${selectedPeriodType === "quarterly"
                    ? "bg-[#ffb800] text-[#0a0a0a] font-bold"
                    : "text-muted-foreground hover:bg-[#1a1c1c]"
                  }`}
              >
                {t("report.quarter", language) || "Quarter"}
              </button>
              <button
                onClick={() => setSelectedPeriodType("yearly")}
                className={`px-4 py-1.5 text-xs sm:text-sm font-medium rounded-none transition ${selectedPeriodType === "yearly"
                    ? "bg-[#ffb800] text-[#0a0a0a] font-bold"
                    : "text-muted-foreground hover:bg-[#1a1c1c]"
                  }`}
              >
                {t("report.year", language) || "Year"}
              </button>
            </div>
          )}
        </div>
      </div>

      {reportsLoading ? (
        <div className="flex items-center justify-center py-12">
          <div className="w-5 h-5 border-2 border-primary border-t-transparent rounded-full animate-spin"></div>
          <span className="ml-2 text-muted-foreground">
            {t("action.loading", language) || "Loading..."}
          </span>
        </div>
      ) : selectedReportType === "BCTT" ? (
        processedBCTT.KQKD.length > 0 || processedBCTT.CDKT.length > 0 || processedBCTT.CSTC.length > 0 ? (
          <BCTTSummaryTable reportGroups={processedBCTT} unitLabel={tableUnitLabel} />
        ) : (
          <EmptyFinancialState language={language} />
        )
      ) : processedReports.length > 0 ? (
        <FinancialReportTable reports={processedReports} unitLabel={tableUnitLabel} />
      ) : (
        <EmptyFinancialState language={language} />
      )}
    </div>
  );
}

function EmptyFinancialState({ language }: { language: Language }) {
  return (
    <div className="text-center py-12">
      <p className="text-muted-foreground mb-2">
        {t("report.noData", language) || "No financial data"}
      </p>
      <p className="text-xs text-muted-foreground">
        {t("report.updateLater", language) || "Data will be updated later"}
      </p>
    </div>
  );
}
