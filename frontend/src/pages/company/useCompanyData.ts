import { useCallback, useEffect, useState } from "react";

import { buildApiUrl } from "../../lib/api/base";

export interface CompanyData {
  ticker: string;
  name: string;
  name_en?: string | null;
  name_cn?: string | null;
  name_tw?: string | null;
  names?: { vn?: string | null; en?: string | null; cn?: string | null; tw?: string | null } | null;
  exchange: string;
  icb_level1?: { name?: string | null; name_cn?: string | null; name_tw?: string | null } | null;
  icb_level2?: { name?: string | null; name_cn?: string | null; name_tw?: string | null } | null;
  icb_level3?: { name?: string | null; name_cn?: string | null; name_tw?: string | null } | null;
  icb_level4?: { name?: string | null; name_cn?: string | null; name_tw?: string | null } | null;
  description: string;
  history: string;
  website: string;
  marketCap: number;
  pe: number;
  pb: number;
  roe: number;
  roa: number;
  eps: number;
  bvps: number;
  beta: number;
  totalVolume: number;
  avgVolume30d: number;
  high52w: number;
  low52w: number;
  foreignRoom: number;
  foreignBuy: number;
  foreignSell: number;
  foreignOwnershipPct: number;
  cashDividend: number;
  dividendYield: number;
  currentPrice: number;
  priceChange: number;
  priceChangePercent: number;
}

function parseFloatOrZero(value: unknown): number {
  const parsed = parseFloat(String(value ?? ""));
  return Number.isFinite(parsed) ? parsed : 0;
}

function parseIntOrZero(value: unknown): number {
  const parsed = parseInt(String(value ?? ""), 10);
  return Number.isFinite(parsed) ? parsed : 0;
}

function normalizeCompany(data: any): CompanyData {
  return {
    ticker: data.ticker,
    name: data.name || data.ticker,
    name_en: data.name_en || null,
    name_cn: data.name_cn || null,
    name_tw: data.name_tw || null,
    names: data.names || null,
    exchange: data.exchange || "-",
    icb_level1: data.icb_level1 || null,
    icb_level2: data.icb_level2 || null,
    icb_level3: data.icb_level3 || null,
    icb_level4: data.icb_level4 || null,
    description: data.description || "",
    history: data.history || "",
    website: data.website || "",
    marketCap: parseFloatOrZero(data.market_cap),
    pe: parseFloatOrZero(data.pe_ratio),
    pb: parseFloatOrZero(data.pb_ratio),
    roe: parseFloatOrZero(data.roe),
    roa: parseFloatOrZero(data.roa),
    eps: parseFloatOrZero(data.eps),
    bvps: parseFloatOrZero(data.bvps),
    beta: parseFloatOrZero(data.beta),
    totalVolume: parseIntOrZero(data.total_volume),
    avgVolume30d: parseIntOrZero(data.avg_volume_30d),
    high52w: parseFloatOrZero(data.high_52w),
    low52w: parseFloatOrZero(data.low_52w),
    foreignRoom: parseIntOrZero(data.foreign_room),
    foreignBuy: parseIntOrZero(data.foreign_buy),
    foreignSell: parseIntOrZero(data.foreign_sell),
    foreignOwnershipPct: parseFloatOrZero(data.foreign_ownership_pct),
    cashDividend: parseFloatOrZero(data.cash_dividend),
    dividendYield: parseFloatOrZero(data.dividend_yield),
    currentPrice: parseFloatOrZero(data.last_price),
    priceChange: parseFloatOrZero(data.change_1d),
    priceChangePercent: parseFloatOrZero(data.change_1d),
  };
}

export function useCompanyData(ticker: string | undefined) {
  const [company, setCompany] = useState<CompanyData | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchCompany = useCallback(async () => {
    if (!ticker) {
      setCompany(null);
      setIsLoading(false);
      return;
    }

    try {
      setIsLoading(true);
      setError(null);
      const response = await fetch(buildApiUrl(`/companies/${ticker}/`));
      if (!response.ok) {
        throw new Error(`Company request failed with ${response.status}`);
      }
      const data = await response.json();
      setCompany(normalizeCompany(data));
    } catch (err) {
      console.error("Error fetching company:", err);
      setCompany(null);
      setError(err instanceof Error ? err.message : "Unable to fetch company");
    } finally {
      setIsLoading(false);
    }
  }, [ticker]);

  useEffect(() => {
    fetchCompany();
  }, [fetchCompany]);

  return { company, isLoading, error, refetch: fetchCompany };
}
