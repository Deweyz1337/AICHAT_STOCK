import { expect, test, type Page } from "@playwright/test";

async function expectNoHorizontalOverflow(page: Page) {
  const horizontalOverflow = await page.evaluate(() => {
    const root = document.documentElement;
    return root.scrollWidth - root.clientWidth;
  });
  expect(horizontalOverflow).toBeLessThanOrEqual(2);
}

test.describe("desktop critical smoke", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("desktop shell keeps desktop header and hides mobile chrome", async ({ page }) => {
    await page.goto("/market");
    await expect(page.locator("header")).toBeVisible();
    await expect(page.locator("header nav").first()).toBeVisible();

    const headerHeight = await page.locator("header").evaluate((element) =>
      Math.round(element.getBoundingClientRect().height),
    );
    expect(headerHeight).toBeGreaterThanOrEqual(36);
    expect(headerHeight).toBeLessThanOrEqual(48);

    const visibleMobileNavCount = await page
      .locator('nav[aria-label="Main navigation"]')
      .evaluateAll((nodes) =>
        nodes.filter((node) => {
          const element = node as HTMLElement;
          const style = window.getComputedStyle(element);
          const rect = element.getBoundingClientRect();
          return style.display !== "none" && style.visibility !== "hidden" && rect.height > 0;
        }).length,
      );

    expect(visibleMobileNavCount).toBe(0);
    await expectNoHorizontalOverflow(page);
  });

  test("desktop core routes keep shell visible", async ({ page }) => {
    for (const route of ["/market", "/screener", "/stocks/FPT", "/statistics", "/snapshot", "/policy"]) {
      await page.goto(route);
      await expect(page.locator("header")).toBeVisible();
      await expectNoHorizontalOverflow(page);
    }
  });

  test("desktop market keeps desktop stock container and hides mobile stock list", async ({ page }) => {
    await page.goto("/market");
    await expect(page.locator("header")).toBeVisible();
    await expect(page.locator("[data-desktop-stock-table]")).toBeVisible();
    await expect(page.locator("[data-mobile-stock-list]")).toHaveCount(0);
    await expectNoHorizontalOverflow(page);
  });

  test("desktop screener keeps filter workbench and hides mobile filter trigger", async ({ page }) => {
    await page.goto("/screener");
    await expect(page.locator("header")).toBeVisible();
    await expect(page.locator("[data-filter-workbench]")).toBeVisible();
    const desktopTable = page.locator("[data-desktop-screener-table]");
    await expect(desktopTable).toBeVisible();
    await expect(desktopTable).toContainText(/P\/E/);
    const marketCapLabel = page.getByText(/Vốn hóa \(tỷ VND\)/).first();
    const marketCapRow = marketCapLabel.locator("xpath=ancestor::div[contains(@class,'grid')][1]");
    await expect(marketCapRow.locator("input").last()).toHaveValue("500.000");
    await page.getByRole("checkbox", { name: "Vốn hóa (tỷ VND)" }).check();
    await marketCapRow.getByRole("combobox").selectOption("gte");
    const marketCapInput = marketCapRow.locator("input").last();
    await marketCapInput.fill("50000");
    await expect(marketCapInput).toHaveValue("50000");
    await expect.poll(() => new URL(page.url()).searchParams.get("mc_min")).toBe("50000000000000");
    await marketCapInput.blur();
    await expect(marketCapInput).toHaveValue("50.000");
    await marketCapInput.fill("500.000");
    await expect.poll(() => new URL(page.url()).searchParams.get("mc_min")).toBe("500000000000000");
    await expect(desktopTable).toContainText(/Vốn hóa/);
    await expect(desktopTable).not.toContainText(/P\/E/);
    await expect(page.getByLabel(/Open filters|Mở bộ lọc/)).toBeHidden();
    await expectNoHorizontalOverflow(page);
  });

  test("desktop company detail keeps desktop tabs and chart controls", async ({ page }) => {
    await page.goto("/stocks/FPT");
    await expect(page.locator("header")).toBeVisible();
    await expect(page.getByRole("tablist")).toBeVisible();
    await expect(page.getByRole("tab", { name: /chart|xem biểu đồ/i })).toBeVisible();
    await expect(page.getByText(/Trading Chart|Biểu đồ giao dịch/i)).toBeVisible();

    await expect(page.getByLabel("Open indicators")).toHaveCount(0);
    await expect(page.getByLabel("Open drawing tools")).toHaveCount(0);
    await expect(page.getByLabel("Open chart watchlist")).toHaveCount(0);
    await expectNoHorizontalOverflow(page);
  });

  test("chart-only drawing toolbar allows selecting line tools", async ({ page }) => {
    await page.goto("/chart/VIC");
    const toolbar = page.locator("[data-chart-drawing-toolbar]");
    await expect(toolbar).toBeVisible();

    await toolbar.locator('[data-chart-drawing-group="chart.drawing.group.lines"]').click();
    await toolbar.locator('[data-chart-drawing-tool="trend-line"]').click();
    await expect(toolbar).toHaveAttribute("data-selected-drawing-tool", "trend-line");
  });

  test("desktop statistics keeps desktop tabs and hides mobile lists", async ({ page }) => {
    await page.goto("/statistics");
    await expect(page.locator("header")).toBeVisible();
    await expect(page.locator("[data-desktop-statistics-tabs]")).toBeVisible();
    await expect(page.locator("[data-mobile-statistics-tabs]")).toBeHidden();
    await expect(page.locator("[data-mobile-ranking-list]")).toHaveCount(0);
    await expectNoHorizontalOverflow(page);
  });

  test("desktop snapshot keeps data table visible", async ({ page }) => {
    await page.route("**/api/v1/snapshot/big/**", async (route) => {
      await route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({
          trading_date: "2026-07-03",
          latest_quarter: null,
          top10_market_cap: [
            {
              rank: 1,
              symbol: "FPT",
              name: "FPT Corp",
              market_cap: 150000000000000,
              sector_weight: 0.12,
              price: 118.5,
              price_low_1y: 85,
              price_high_1y: 125,
              pe: 22,
              pb: 5.1,
              pe_range: { min: 16, max: 28 },
              pb_range: { min: 3.8, max: 6.2 },
              foreign_room_pct: 0.49,
              free_float_pct: 0.45,
            },
          ],
        }),
      });
    });

    await page.goto("/snapshot");
    await expect(page.locator("header")).toBeVisible();
    await expect(page.locator("[data-desktop-snapshot-table]")).toBeVisible();
    await expect(page.getByText("FPT Corp")).toBeVisible();
    await expectNoHorizontalOverflow(page);
  });
});
