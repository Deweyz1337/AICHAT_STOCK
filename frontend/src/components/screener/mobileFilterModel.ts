import { t, type Language } from "../../lib/store/languageStore";

export interface MobileFilterSection {
  id: "general" | "technical" | "ratios";
  label: string;
  filters: string[];
}

export function getMobileFilterSections(language: Language = "en"): MobileFilterSection[] {
  return [
    { id: "general", label: t("mobile.filter.general", language), filters: ["exchange", "icb", "marketCap", "volume"] },
    { id: "technical", label: t("mobile.filter.technical", language), filters: ["priceChange", "ma", "macd", "bollinger"] },
    { id: "ratios", label: t("mobile.filter.ratios", language), filters: ["pe", "pb", "roe", "roa"] },
  ];
}

export function countMobileFilterSections(sections: MobileFilterSection[]): number {
  return sections.length;
}
