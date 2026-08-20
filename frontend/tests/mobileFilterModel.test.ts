import assert from "node:assert/strict";
import { countMobileFilterSections, getMobileFilterSections } from "../src/components/screener/mobileFilterModel";

const sections = getMobileFilterSections();
assert.deepEqual(sections.map((section) => section.id), ["general", "technical", "ratios"]);
assert.equal(countMobileFilterSections(sections), 3);
assert.ok(sections.every((section) => section.label.length > 0));
assert.ok(sections.every((section) => section.filters.length > 0));

console.log("mobileFilterModel tests passed");
