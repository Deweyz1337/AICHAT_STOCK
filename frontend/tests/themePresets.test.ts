import assert from "node:assert/strict";

const { THEME_BASKETS, THEME_PRESETS, buildThemeQuery, getThemePreset, scoreStocksForTheme } = await import("../src/lib/screener/themePresets");
const { translations } = await import("../src/lib/i18n/translations");

const assertTranslation = (key: string) => {
    assert.ok(translations[key], `missing translation key ${key}`);
    for (const lang of ["vi", "en", "cn", "tw"] as const) {
        assert.ok(translations[key][lang], `missing ${lang} translation for ${key}`);
    }
};

for (const basket of THEME_BASKETS) {
    assert.ok(basket.tickers.length > 0, `${basket.id} must not be empty`);
    assert.equal(new Set(basket.tickers).size, basket.tickers.length, `${basket.id} has duplicate tickers`);
    assert.ok(basket.source);
    assert.ok(basket.asOf);
    assert.ok(basket.updatePolicy);
}

const basketIds = new Set(THEME_BASKETS.map((basket) => basket.id));
for (const preset of THEME_PRESETS) {
    assert.ok(preset.segments.length > 0, `${preset.id} needs at least one segment`);
    assertTranslation(preset.labelKey);
    assertTranslation(preset.descriptionKey);
    assertTranslation(preset.sourceNoteKey);
    for (const segment of preset.segments) {
        assertTranslation(segment.labelKey);
        assertTranslation(segment.descriptionKey);
        for (const basketId of segment.universe.basketIds ?? []) {
            assert.ok(basketIds.has(basketId), `${preset.id}/${segment.id} references missing basket ${basketId}`);
        }
        const weightSum = Object.values(segment.scoreWeights).reduce((sum, value) => sum + value, 0);
        assert.ok(Math.abs(weightSum - 1) < 0.00001, `${preset.id}/${segment.id} weights sum to ${weightSum}`);
    }
}

[
    "theme.mode.theme",
    "theme.mode.manual",
    "theme.mode.mobileButton",
    "theme.mode.hint",
    "theme.disabled.badge",
    "theme.disabled.message",
    "theme.column.avgTradeValue30d",
    "theme.column.avgTradeValue30d.short",
    "theme.column.themeScore",
    "theme.column.dividendYearsPaid3y",
    "theme.column.dividendYearsPaid3y.short",
    "theme.column.cashDividendTtmPerShare",
    "theme.column.cashDividendTtmPerShare.short",
    "theme.column.valuationPeTtm",
    "theme.column.valuationPb",
    "theme.column.peMedian3y",
    "theme.column.pbMedian3y",
    "theme.column.peObs3y",
    "theme.column.pbObs3y",
    "theme.column.peDiscount3yPct",
    "theme.column.peDiscount3yPct.short",
    "theme.column.pbDiscount3yPct",
    "theme.column.pbDiscount3yPct.short",
    "theme.column.valuationDiscount3yPct",
    "theme.column.valuationDiscount3yPct.short",
    "theme.column.foreignRoom",
    "theme.column.foreignRoomPct",
    "theme.column.foreignOwnershipPct",
    "theme.column.maxForeignPct",
    "theme.column.freeFloatRate",
].forEach(assertTranslation);

const ftse = getThemePreset("ftse_upgrade");
assert.ok(ftse);
assert.deepEqual(ftse.segments.map((segment: { id: string }) => segment.id), ["ftse_direct", "ftse_banks", "ftse_securities"]);
assert.equal(THEME_PRESETS.some((preset) => preset.id === "ftse_banks" || preset.id === "ftse_securities"), false);

const ftseDirectPlan = buildThemeQuery("ftse_upgrade", "ftse_direct");
assert.ok(ftseDirectPlan.params.ticker__in?.startsWith("BID,"));
assert.equal(ftseDirectPlan.params.market_cap_min, 10_000_000_000_000);
assert.equal(ftseDirectPlan.params.avg_trade_value_30d_min, 20_000_000_000);
assert.equal(ftseDirectPlan.params.limit, 2000);

const bankPlan = buildThemeQuery("ftse_upgrade", "ftse_banks");
assert.ok(bankPlan.params.ticker__in?.includes("VCB"));
assert.ok(!getThemePreset("ftse_banks"));

const dividendPlan = buildThemeQuery("high_cash_dividend");
assert.equal(dividendPlan.params.div_yield_min, 5);
assert.equal(dividendPlan.params.roe_min, 8);
assert.equal(dividendPlan.postFilters.requirePositiveProfit, true);

const valuationPlan = buildThemeQuery("valuation_below_3y_average");
assert.equal(valuationPlan.disabledReason, undefined);
assert.equal(valuationPlan.params.valuation_discount_3y_pct_max, -20);
assert.equal(valuationPlan.params.valuation_obs_3y_min, 250);

const scoreResult = scoreStocksForTheme([
    {
        ticker: "AAA",
        name: "AAA",
        exchange: "HOSE",
        sector_name: null,
        sector_code: null,
        market_cap: "1000000000000",
        pe_ratio: "10",
        pb_ratio: "1",
        roe: "20",
        roa: "5",
        change_1d: 0,
        change_1w: null,
        change_1m: null,
        change_6m: null,
        change_1y: null,
        change_3y: null,
        free_float: null,
        free_float_shares: null,
        volume: 1000,
        avg_volume_30d: 1000,
        avg_trade_value_30d: 50_000_000_000,
        dividend_yield: "7",
        dividend_years_paid_3y: 3,
    },
], "high_cash_dividend");
assert.equal(scoreResult[0].ticker, "AAA");
assert.ok(scoreResult[0].theme_score > 0);

console.log("theme preset coverage ok");
