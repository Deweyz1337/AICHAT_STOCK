import type { Stock } from "../../types/stock";

export interface StockDisplayRow {
  index: number;
  ticker: string;
  company: string;
  companyName: string;
  exchange: string;
  sector: string;
  sectorName: string;
  icbLevel1Name: string;
  icbLevel2Name: string;
  icbLevel3Name: string;
  icbLevel4Name: string;
  sectorCode: string;
  industryCode: string;
  price: number;
  marketCap: number;
  pe: number;
  pb: number;
  valuationPeTtm: number | null;
  valuationPb: number | null;
  peMedian3y: number | null;
  pbMedian3y: number | null;
  peObs3y: number | null;
  pbObs3y: number | null;
  peDiscount3yPct: number | null;
  pbDiscount3yPct: number | null;
  valuationDiscount3yPct: number | null;
  roe: number;
  roa: number;
  eps: number | null;
  ps: number | null;
  evEbitda: number | null;
  peg: number | null;
  debtEquity: number | null;
  grossMargin: number | null;
  netMargin: number | null;
  revenueGrowth: number | null;
  profitGrowth: number | null;
  currentRatio: number | null;
  change1d: number | null;
  change1w: number | null;
  change1m: number | null;
  change6m: number | null;
  change1y: number | null;
  change3y: number | null;
  change5d: number | null;
  volume: number;
  avgVolume30d: number;
  tradeValue: number;
  avgTradeValue30d: number | null;
  dealValue: number;
  freeFloatRate: number | null;
  freeFloatPct: number | null;
  foreignRoom: number | null;
  foreignRoomPct: number | null;
  foreignOwnershipPct: number | null;
  maxForeignPct: number | null;
  dividendYield: number | null;
  cashDividendTtmPerShare: number | null;
  dividendYearsPaid3y: number | null;
  themeScore: number | null;
  turnoverRate: number | null;
  freeFloatTurnover: number | null;
  freeFloatTurnoverRate: number | null;
  amplitude: number | null;
  rsi14: number | null;
  maValue: number | null;
  macdLine: number | null;
  macdSignalLine: number | null;
  bbPosition: string | null;
  lastUpdated: string | null;
  raw: Stock;
}

export function parseNumberOrZero(value: string | number | null | undefined): number {
  if (value === null || value === undefined || value === "") return 0;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

export function normalizeStockRows(rows: Stock[]): StockDisplayRow[] {
  return rows.map((row, index) => ({
    index: index + 1,
    ticker: row.ticker,
    company: row.name,
    companyName: row.name,
    exchange: row.exchange,
    sector: row.sector_name ?? "",
    sectorName: row.sector_name ?? "",
    icbLevel1Name: row.icb_level1?.name ?? row.sector_name ?? "",
    icbLevel2Name: row.icb_level2?.name ?? row.sector_name ?? "",
    icbLevel3Name: row.icb_level3?.name ?? row.sector_name ?? "",
    icbLevel4Name: row.icb_level4?.name ?? row.sector_name ?? "",
    sectorCode: row.sector_code ?? "",
    industryCode: "",
    price: 0,
    marketCap: parseNumberOrZero(row.market_cap),
    pe: parseNumberOrZero(row.pe_ratio),
    pb: parseNumberOrZero(row.pb_ratio),
    valuationPeTtm: row.valuation_pe_ttm != null ? parseNumberOrZero(row.valuation_pe_ttm) : null,
    valuationPb: row.valuation_pb != null ? parseNumberOrZero(row.valuation_pb) : null,
    peMedian3y: row.pe_median_3y != null ? parseNumberOrZero(row.pe_median_3y) : null,
    pbMedian3y: row.pb_median_3y != null ? parseNumberOrZero(row.pb_median_3y) : null,
    peObs3y: row.pe_obs_3y != null ? parseNumberOrZero(row.pe_obs_3y) : null,
    pbObs3y: row.pb_obs_3y != null ? parseNumberOrZero(row.pb_obs_3y) : null,
    peDiscount3yPct: row.pe_discount_3y_pct != null ? parseNumberOrZero(row.pe_discount_3y_pct) : null,
    pbDiscount3yPct: row.pb_discount_3y_pct != null ? parseNumberOrZero(row.pb_discount_3y_pct) : null,
    valuationDiscount3yPct: row.valuation_discount_3y_pct != null ? parseNumberOrZero(row.valuation_discount_3y_pct) : null,
    roe: parseNumberOrZero(row.roe),
    roa: parseNumberOrZero(row.roa),
    eps: row.eps != null ? parseNumberOrZero(row.eps) : null,
    ps: row.ps != null ? parseNumberOrZero(row.ps) : null,
    evEbitda: row.ev_ebitda != null ? parseNumberOrZero(row.ev_ebitda) : null,
    peg: row.peg != null ? parseNumberOrZero(row.peg) : null,
    debtEquity: row.debt_equity != null ? parseNumberOrZero(row.debt_equity) : null,
    grossMargin: row.gross_margin != null ? parseNumberOrZero(row.gross_margin) : null,
    netMargin: row.net_margin != null ? parseNumberOrZero(row.net_margin) : null,
    revenueGrowth: row.revenue_growth != null ? parseNumberOrZero(row.revenue_growth) : null,
    profitGrowth: row.profit_growth != null ? parseNumberOrZero(row.profit_growth) : null,
    currentRatio: row.current_ratio != null ? parseNumberOrZero(row.current_ratio) : null,
    change1d: row.change_1d,
    change1w: row.change_1w,
    change1m: row.change_1m,
    change6m: row.change_6m,
    change1y: row.change_1y,
    change3y: row.change_3y,
    change5d: row.change_5d ?? null,
    volume: row.volume ?? 0,
    avgVolume30d: row.avg_volume_30d ?? 0,
    tradeValue: row.trade_value ?? 0,
    avgTradeValue30d: row.avg_trade_value_30d != null ? parseNumberOrZero(row.avg_trade_value_30d) : null,
    dealValue: row.deal_value ?? 0,
    freeFloatRate: row.free_float_rate != null ? parseNumberOrZero(row.free_float_rate) : null,
    freeFloatPct: row.outstanding_shares && row.outstanding_shares > 0
      ? (parseNumberOrZero(row.free_float) / row.outstanding_shares) * 100
      : null,
    foreignRoom: row.foreign_room != null ? parseNumberOrZero(row.foreign_room) : null,
    foreignRoomPct: row.foreign_room_pct != null ? parseNumberOrZero(row.foreign_room_pct) : null,
    foreignOwnershipPct: row.foreign_ownership_pct != null ? parseNumberOrZero(row.foreign_ownership_pct) : null,
    maxForeignPct: row.max_foreign_pct != null ? parseNumberOrZero(row.max_foreign_pct) : null,
    dividendYield: row.dividend_yield != null ? parseNumberOrZero(row.dividend_yield) : null,
    cashDividendTtmPerShare: row.cash_dividend_ttm_per_share != null ? parseNumberOrZero(row.cash_dividend_ttm_per_share) : null,
    dividendYearsPaid3y: row.dividend_years_paid_3y != null ? parseNumberOrZero(row.dividend_years_paid_3y) : null,
    themeScore: null,
    turnoverRate: row.turnover_rate ?? null,
    freeFloatTurnover: row.free_float_turnover_rate ?? null,
    freeFloatTurnoverRate: row.free_float_turnover_rate ?? null,
    amplitude: row.amplitude ?? null,
    rsi14: row.rsi_14 ?? null,
    maValue: row.ma_value ?? null,
    macdLine: row.macd_line ?? null,
    macdSignalLine: row.macd_signal_line ?? null,
    bbPosition: row.bb_position ?? null,
    lastUpdated: null,
    raw: row,
  }));
}
