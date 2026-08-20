import assert from "node:assert/strict";
import { formatPercentPoint } from "../src/components/screener/StockMobileScannerTable";

assert.equal(formatPercentPoint(25), "25.00%");
assert.equal(formatPercentPoint(0), "-");
assert.equal(formatPercentPoint(null), "-");

console.log("mobileMarketFormat tests passed");
