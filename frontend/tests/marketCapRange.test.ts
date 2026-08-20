import assert from "node:assert/strict";
import { parseNumber } from "../src/components/screener/FilterWorkbench";
import {
  MARKET_CAP_MAX_DISPLAY,
  MARKET_CAP_STEP,
  MARKET_CAP_UNIT_FACTOR,
  toMarketCapDisplayRange,
  toMarketCapStoredRange,
} from "../src/components/screener/marketCapRange";

assert.equal(MARKET_CAP_MAX_DISPLAY.vi, 500000);
assert.equal(MARKET_CAP_MAX_DISPLAY.en, 500000);
assert.equal(MARKET_CAP_MAX_DISPLAY.cn, 5000000);
assert.equal(MARKET_CAP_MAX_DISPLAY.tw, 5000000);
assert.equal(MARKET_CAP_STEP.vi, 100);
assert.equal(MARKET_CAP_UNIT_FACTOR.vi, 1e9);
assert.equal(parseNumber("500.000"), 500000);
assert.equal(parseNumber("500,000"), 500000);
assert.equal(parseNumber("500.000,5"), 500000.5);
assert.equal(parseNumber("500,000.5"), 500000.5);

assert.deepEqual(toMarketCapDisplayRange({ min: 2_000_000_000_000, max: 500_000_000_000_000 }, "vi"), {
  min: 2000,
  max: 500000,
});

assert.deepEqual(toMarketCapStoredRange({ min: 2000, max: 500000 }, "vi"), {
  min: 2_000_000_000_000,
  max: 500_000_000_000_000,
});

console.log("marketCapRange tests passed");
