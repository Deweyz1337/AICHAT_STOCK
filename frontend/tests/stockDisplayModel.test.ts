import assert from "node:assert/strict";
import { normalizeStockRows, parseNumberOrZero } from "../src/components/screener/stockDisplayModel";

const rows = normalizeStockRows([
  {
    ticker: "FPT",
    name: "FPT Corp",
    exchange: "HOSE",
    sector_name: "Technology",
    market_cap: "120500000000000",
    pe_ratio: "20.5",
    pb_ratio: "4.1",
    roe: "25",
    roa: "10",
    change_1d: 2.34,
    change_1w: null,
    change_1m: null,
    change_6m: null,
    change_1y: null,
    change_3y: null,
    free_float: null,
    free_float_shares: null,
    volume: 1000000,
    avg_volume_30d: 900000,
    trade_value: 50000000000,
    deal_value: null,
    turnover_rate: 1.2,
    free_float_turnover_rate: 2.3,
    amplitude: 3.4,
    change_5d: 5.6,
    sector_code: null,
  },
]);

assert.equal(parseNumberOrZero("12.5"), 12.5);
assert.equal(parseNumberOrZero(null), 0);
assert.equal(rows.length, 1);
assert.equal(rows[0].ticker, "FPT");
assert.equal(rows[0].companyName, "FPT Corp");
assert.equal(rows[0].exchange, "HOSE");
assert.equal(rows[0].sectorName, "Technology");
assert.equal(rows[0].marketCap, 120500000000000);
assert.equal(rows[0].change1d, 2.34);
assert.equal(rows[0].change5d, 5.6);

console.log("stockDisplayModel tests passed");
