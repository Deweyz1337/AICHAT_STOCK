import type { RangeFilter } from "../../lib/store/filterStore";

export const MARKET_CAP_UNIT_FACTOR: Record<string, number> = { vi: 1e9, en: 1e9, cn: 1e8, tw: 1e8 };
export const MARKET_CAP_MAX_DISPLAY: Record<string, number> = { vi: 500000, en: 500000, cn: 5000000, tw: 5000000 };
export const MARKET_CAP_STEP: Record<string, number> = { vi: 100, en: 100, cn: 1000, tw: 1000 };

export function getMarketCapUnitFactor(language: string): number {
  return MARKET_CAP_UNIT_FACTOR[language] || MARKET_CAP_UNIT_FACTOR.vi;
}

export function getMarketCapMaxDisplay(language: string): number {
  return MARKET_CAP_MAX_DISPLAY[language] || MARKET_CAP_MAX_DISPLAY.vi;
}

export function getMarketCapStep(language: string): number {
  return MARKET_CAP_STEP[language] || MARKET_CAP_STEP.vi;
}

export function toMarketCapDisplayRange(value: RangeFilter | undefined, language: string): RangeFilter | undefined {
  if (!value) return undefined;
  const unitFactor = getMarketCapUnitFactor(language);
  return {
    min: value.min !== undefined ? Math.round(value.min / unitFactor) : undefined,
    max: value.max !== undefined ? Math.round(value.max / unitFactor) : undefined,
  };
}

export function toMarketCapStoredRange(value: RangeFilter | undefined, language: string): RangeFilter | undefined {
  if (!value) return undefined;
  const unitFactor = getMarketCapUnitFactor(language);
  return {
    min: value.min !== undefined ? value.min * unitFactor : undefined,
    max: value.max !== undefined ? value.max * unitFactor : undefined,
  };
}
