import { useState } from "react";

import { useFinancialReports } from "../../lib/hooks/useFinancialReports";
import type { FinancialReport, FinancialReportValue, ReportType } from "../../lib/hooks/useFinancialReports";
import { t, type Language } from "../../lib/store/languageStore";

export function useCompanyFinancialsViewModel({
  ticker,
  language,
  currency,
  currencyLabel,
  convert,
}: {
  ticker: string;
  language: Language;
  currency: string;
  currencyLabel: string;
  convert: (value: number) => number;
}) {
  const [selectedReportType, setSelectedReportType] = useState<ReportType>("BCTT");
  const [selectedPeriodType, setSelectedPeriodType] = useState<"quarterly" | "yearly">("quarterly");
  const [sortOrder, setSortOrder] = useState<"desc" | "asc">("asc");
  const [periodLimit, setPeriodLimit] = useState<number>(4);
  const [displayUnit, setDisplayUnit] = useState<"ngan" | "trieu" | "ti">("ti");

  const effectivePeriodType = selectedReportType === "CTKH" ? "yearly" : selectedPeriodType;
  const { reports, bcttGroups, isLoading: reportsLoading } = useFinancialReports({
    ticker,
    type: selectedReportType,
    limit: 12,
    termType: effectivePeriodType,
  });

  const isCnTw = language === "cn" || language === "tw";
  const unitFactor = displayUnit === "ngan" ? 1_000 : displayUnit === "trieu" ? 1_000_000 : (isCnTw ? 100_000_000 : 1_000_000_000);
  const unitLabel = displayUnit === "ngan"
    ? `${t("unit.thousand", language)} ${currencyLabel}`
    : displayUnit === "trieu"
      ? `${t("unit.million", language)} ${currencyLabel}`
      : isCnTw
        ? `${t("unit.yi", language)} ${currencyLabel}`
        : `${t("unit.billion", language)} ${currencyLabel}`;

  const selectLatestPeriods = (data: typeof reports) => {
    const sortedDesc = [...data].sort((a, b) => {
      const ka = a.year * 10 + periodWeight(a.period);
      const kb = b.year * 10 + periodWeight(b.period);
      return kb - ka;
    });
    const latest = sortedDesc.slice(0, periodLimit);
    return sortOrder === "asc" ? [...latest].reverse() : latest;
  };

  const scaleValues = (report: FinancialReport): FinancialReport => {
    const scaledValues = report.values.map((value: FinancialReportValue) => {
      const unitRaw = (value.unit ?? "").toString().trim();
      const moneyUnit = isMoneyUnit(unitRaw);
      const valueDecimals = moneyUnit && currency !== "VND" ? 2 : null;

      const transform = (rawValue: number | null | undefined) => {
        if (rawValue == null) return rawValue;
        if (!moneyUnit) return rawValue;
        const converted = convert(rawValue);
        if (currency === "VND") return Math.round(converted / unitFactor);
        return roundTo(converted / unitFactor, 2);
      };

      return {
        ...value,
        value: transform(value.value),
        value1: transform(value.value1),
        value2: transform(value.value2),
        value3: transform(value.value3),
        value4: transform(value.value4),
        value_decimals: valueDecimals,
      } as FinancialReportValue;
    });
    return { ...report, values: scaledValues };
  };

  const processedReports = selectLatestPeriods(reports).map(scaleValues);
  const processedBCTT = {
    KQKD: selectLatestPeriods(bcttGroups.KQKD).map(scaleValues),
    CDKT: selectLatestPeriods(bcttGroups.CDKT).map(scaleValues),
    CSTC: selectLatestPeriods(bcttGroups.CSTC).map(scaleValues),
  };

  return {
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
    showUnitDropdown: true,
    isCnTw,
    reportsLoading,
    processedBCTT,
    processedReports,
    tableUnitLabel: unitLabel,
    millionUnitLabel: `${t("unit.million", language)} ${t("unit.vnd", language)}`,
  };
}

function normalizeUnitKey(raw: string) {
  return raw
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .replace(/[^A-Za-z0-9%]/g, "")
    .toUpperCase();
}

function isMoneyUnit(unitRaw: string | null | undefined) {
  if (!unitRaw) return true;
  const trimmed = unitRaw.toString().trim();
  if (!trimmed) return true;
  if (trimmed.includes("%")) return false;
  const unitKey = normalizeUnitKey(trimmed);
  if (!unitKey) return true;
  if (unitKey.includes("LAN") || unitKey.includes("NGAY")) return false;
  if (unitKey.includes("COPHIEU") || unitKey.includes("COPHAN") || unitKey.includes("CP")) return false;
  if (unitKey === "VND" || unitKey.includes("VND") || unitKey.endsWith("DONG")) return true;
  return false;
}

function roundTo(value: number, decimals = 2) {
  return Number(value.toFixed(decimals));
}

function periodWeight(period: string) {
  const map: Record<string, number> = { Q1: 1, Q2: 2, Q3: 3, Q4: 4, N: 5, Y: 5 };
  return map[period] ?? 0;
}
