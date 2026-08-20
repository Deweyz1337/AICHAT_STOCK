import assert from "node:assert/strict";
import {
  chartHref,
  companyHref,
  getMarketViewFromSearch,
  getMobileMainTab,
  marketHref,
  type MobileMainTab,
} from "../src/lib/navigation/mobileRoutes";

assert.equal(getMarketViewFromSearch("?view=watchlist"), null);
assert.equal(getMarketViewFromSearch("?view=market"), "market");
assert.equal(getMarketViewFromSearch("?view=bad"), null);

assert.equal(marketHref("market"), "/market?view=market");
assert.equal(companyHref(null), "/stocks/FPT");
assert.equal(companyHref("vea"), "/stocks/VEA");
assert.equal(chartHref(null), "/chart");
assert.equal(chartHref("fpt"), "/chart/FPT");

const routes: Array<[string, string, MobileMainTab]> = [
  ["/market", "?view=watchlist", "market"],
  ["/market", "?view=market", "market"],
  ["/screener", "", "screener"],
  ["/stocks/FPT", "", "company"],
  ["/statistics", "", "more"],
  ["/macro", "", "more"],
  ["/snapshot", "", "more"],
  ["/policy", "", "more"],
  ["/about", "", "more"],
  ["/profile", "", "more"],
  ["/login", "", "more"],
  ["/chart", "", "more"],
  ["/chart/VNM", "", "more"],
  ["/ai", "", "more"],
  ["/ai/FPT", "", "more"],
];

for (const [pathname, search, expected] of routes) {
  assert.equal(getMobileMainTab(pathname, search), expected);
}

console.log("mobileRoutes tests passed");
