import assert from "node:assert/strict";
import { COMPANY_TABS, getCompanyTabById } from "../src/pages/company/companyTabsModel";

assert.deepEqual(
  COMPANY_TABS.map((tab) => tab.id),
  ["chart", "fundamentals", "financials", "health", "profile", "dividends", "events"],
);

assert.equal(getCompanyTabById("chart")?.label, "Chart");
assert.equal(getCompanyTabById("unknown"), undefined);

console.log("companyTabs tests passed");
