import { expect, test, type Locator } from "@playwright/test";

const routes = ["/market", "/market?view=market", "/screener", "/stocks/FPT", "/statistics", "/snapshot"];

async function switchToManualFilter(sheet: Locator) {
  const manualButton = sheet.getByRole("button", { name: /lọc thủ công/i });
  if (await manualButton.count()) {
    await manualButton.click();
  }
}

test.describe("mobile smoke", () => {
  test.use({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
  });

  for (const route of routes) {
    test(`renders ${route}`, async ({ page }) => {
      await page.goto(route);
      await expect(page.locator("body")).toBeVisible();
      await expect(page.locator("header")).toBeVisible();

      const horizontalOverflow = await page.evaluate(() => {
        const root = document.documentElement;
        return root.scrollWidth - root.clientWidth;
      });
      expect(horizontalOverflow).toBeLessThanOrEqual(2);

      await page.screenshot({
        path: `output/playwright/mobile/${route.replaceAll("/", "_").replaceAll("?", "_").replaceAll("=", "_") || "home"}.png`,
        fullPage: true,
      });
    });
  }

  test("opens mobile filter and More sheets inside the viewport", async ({ page }) => {
    await page.goto("/screener");

    await expect(page.getByRole("button", { name: /chọn đơn vị tiền tệ/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /chọn ngôn ngữ/i })).toBeVisible();

    await page.getByRole("button", { name: /mở bộ lọc/i }).click();
    const filterSheet = page.locator('[data-slot="drawer-content"]').last();
    await expect(filterSheet).toContainText(/Bộ lọc/i);
    await expect(filterSheet).not.toContainText(/\bFilters\b|\bApply\b|\bClear\b|\bClose\b/);
    await expect.poll(async () => {
      const box = await filterSheet.boundingBox();
      return box?.y ?? Number.POSITIVE_INFINITY;
    }).toBeLessThan(220);
    await page.keyboard.press("Escape");

    await page.goto("/market?view=market");
    await page.getByRole("button", { name: /thêm/i }).click();
    const moreSheet = page.locator('[data-slot="drawer-content"]').last();
    await expect(moreSheet).toContainText(/Doanh nghiệp/i);
    await expect(moreSheet).toContainText(/Thống kê/i);
    await expect(moreSheet).not.toContainText(/Profile|Hồ sơ|Ngôn ngữ|Đơn vị tiền tệ|Tham khảo|Tài khoản|\bMore\b|\bExplore\b|\bAnalysis\b|\bReference\b|\bAccount\b|\bLanguage\b|\bCurrency\b/i);
    await expect.poll(async () => {
      const box = await moreSheet.boundingBox();
      return box ? box.height / page.viewportSize()!.height : 1;
    }).toBeLessThan(0.72);
  });

  test("renders Screener results as a frozen sortable table and improves range controls", async ({ page }) => {
    test.setTimeout(45_000);
    await page.goto("/screener");

    await expect(page.getByRole("button", { name: /sắp xếp|sort/i })).toHaveCount(0);

    const table = page.locator("[data-mobile-screener-table]");
    await expect(table).toBeVisible({ timeout: 30_000 });
    const stickyCell = table.locator("[data-mobile-market-sticky-cell]").first();
    await expect(stickyCell).toBeVisible();

    const marketCapHeader = table.getByRole("button", { name: /vốn hóa|market cap/i });
    await expect(marketCapHeader).toBeVisible();
    await marketCapHeader.click();
    await expect(marketCapHeader).toHaveAttribute("aria-sort", "ascending");
    await marketCapHeader.click();
    await expect(marketCapHeader).toHaveAttribute("aria-sort", "descending");

    const before = await stickyCell.boundingBox();
    await table.evaluate((element) => {
      element.scrollLeft = 260;
    });
    await expect.poll(async () => table.evaluate((element) => element.scrollLeft)).toBeGreaterThan(0);
    const after = await stickyCell.boundingBox();
    expect(Math.abs((after?.x ?? 0) - (before?.x ?? 0))).toBeLessThanOrEqual(1);

    await page.getByRole("button", { name: /mở bộ lọc/i }).click();
    const filterSheet = page.locator('[data-slot="drawer-content"]').last();
    await switchToManualFilter(filterSheet);
    const rsiRange = filterSheet.getByRole("group", { name: "RSI" });
    await expect(rsiRange.getByRole("button", { name: /khoảng/i })).toBeVisible();
    await rsiRange.getByRole("button", { name: /khoảng/i }).click();
    await expect(rsiRange.locator("[data-slot=slider]")).toBeVisible();
    const marketCapRange = filterSheet.getByRole("group", { name: /Vốn hóa/i });
    await expect(marketCapRange.getByPlaceholder(/^đến/i)).toHaveValue("500.000");
    await marketCapRange.getByRole("button", { name: /≥ hơn/i }).click();
    await marketCapRange.getByPlaceholder(/giá trị/i).fill("500.000");
    await filterSheet.getByRole("button", { name: /^áp dụng$/i }).click();
    await expect.poll(() => new URL(page.url()).searchParams.get("mc_min")).toBe("500000000000000");
    await expect(table.getByRole("button", { name: /vốn hóa|market cap/i })).toBeVisible();
    await expect(table.getByRole("button", { name: /^P\/E$/i })).toHaveCount(0);

    await page.getByRole("button", { name: /mở bộ lọc/i }).click();
    const filterSheetAfterMarketCap = page.locator('[data-slot="drawer-content"]').last();
    await switchToManualFilter(filterSheetAfterMarketCap);
    const rsiRangeAfterMarketCap = filterSheetAfterMarketCap.getByRole("group", { name: "RSI" });
    await rsiRangeAfterMarketCap.getByPlaceholder(/^từ/i).fill("20");
    await rsiRangeAfterMarketCap.getByPlaceholder(/^đến/i).fill("70");
    await filterSheetAfterMarketCap.getByRole("button", { name: /^áp dụng$/i }).click();

    await page.getByRole("button", { name: /mở bộ lọc/i }).click();
    const reopenedFilterSheet = page.locator('[data-slot="drawer-content"]').last();
    await switchToManualFilter(reopenedFilterSheet);
    const reopenedRsiRange = reopenedFilterSheet.getByRole("group", { name: "RSI" });
    await expect(reopenedRsiRange.getByPlaceholder(/^từ/i)).toHaveValue("20");
    await expect(reopenedRsiRange.getByPlaceholder(/^đến/i)).toHaveValue("70");
    await reopenedRsiRange.getByRole("button", { name: /≥ hơn/i }).click();
    await expect(reopenedRsiRange.getByPlaceholder(/giá trị/i)).toBeVisible();
    await expect(reopenedRsiRange.getByPlaceholder(/đến/i)).toHaveCount(0);
  });

  test("keeps Big Snapshot identity columns frozen during horizontal scroll", async ({ page }) => {
    test.setTimeout(60_000);
    await page.goto("/snapshot");

    const scrollTables = page.locator("[data-snapshot-scroll-table]");
    await expect(scrollTables.first()).toBeVisible({ timeout: 30_000 });
    await expect.poll(async () => scrollTables.count()).toBeGreaterThanOrEqual(3);

    const tableCount = await scrollTables.count();
    for (let index = 0; index < Math.min(tableCount, 5); index += 1) {
      const scrollTable = scrollTables.nth(index);
      const stickyCell = scrollTable.locator("[data-snapshot-sticky-cell]").first();
      await expect(stickyCell).toBeVisible();

      const before = await stickyCell.boundingBox();
      await scrollTable.evaluate((element) => {
        element.scrollLeft = 240;
      });
      await expect.poll(async () => scrollTable.evaluate((element) => element.scrollLeft)).toBeGreaterThan(0);

      const after = await stickyCell.boundingBox();
      expect(Math.abs((after?.x ?? 0) - (before?.x ?? 0))).toBeLessThanOrEqual(1);
      const stickyLayer = await stickyCell.evaluate((element) => {
        const style = window.getComputedStyle(element);
        return {
          backgroundColor: style.backgroundColor,
          zIndex: Number(style.zIndex),
        };
      });
      expect(stickyLayer.backgroundColor).not.toBe("rgba(0, 0, 0, 0)");
      expect(stickyLayer.zIndex).toBeGreaterThanOrEqual(30);
    }
  });

  test("lets mobile Footprint switch between full chart and full profile views", async ({ page }) => {
    await page.goto("/statistics");

    const footprint = page.locator("[data-footprint-tab]");
    await expect(footprint).toBeVisible();
    await expect(page.getByRole("button", { name: /biểu đồ|chart/i })).toBeVisible();
    await expect(page.getByRole("button", { name: /profile|hồ sơ/i })).toBeVisible();

    const chartPane = page.locator("[data-footprint-chart-pane]");
    const profilePane = page.locator("[data-footprint-profile-pane]");
    await expect(chartPane).toBeVisible();
    await expect(profilePane).toBeHidden();

    const chartBox = await chartPane.boundingBox();
    expect(chartBox?.width ?? 0).toBeGreaterThan(300);

    await page.getByRole("button", { name: /profile|hồ sơ/i }).click();
    await expect(profilePane).toBeVisible();
    await expect(chartPane).toBeHidden();

    const profileBox = await profilePane.boundingBox();
    expect(profileBox?.width ?? 0).toBeGreaterThan(300);
  });

  test("renders Market as a VN30 frozen scanner without Watchlist", async ({ page }) => {
    test.setTimeout(45_000);
    await page.goto("/market?view=market");

    await expect(page.getByRole("heading", { name: /thị trường|market/i })).toBeVisible();
    await expect(page.getByRole("navigation", { name: /main navigation/i })).not.toContainText("Watchlist");
    await expect(page.locator("[data-mobile-market-universe]")).toContainText("VN30");
    await expect(page.locator("[data-mobile-market-universe]")).toContainText(/30 mã/, { timeout: 30_000 });
    await expect(page.locator("[data-mobile-market-universe]")).toContainText(/Phân ngành ICB/);
    await expect(page.locator("[data-mobile-market-universe]")).not.toContainText(/\bma\b/);

    const icbChip = page.getByText(/Phân ngành ICB/).first();
    const vn30Chip = page.getByRole("button", { name: "VN30" });
    const icbBox = await icbChip.boundingBox();
    const vn30Box = await vn30Chip.boundingBox();
    expect((icbBox?.y ?? Number.POSITIVE_INFINITY)).toBeLessThan(vn30Box?.y ?? 0);
    await expect(page.getByRole("button", { name: /^Index$/i })).toBeVisible();

    const scanner = page.locator("[data-mobile-market-scanner]");
    await expect(scanner).toBeVisible();
    await expect(scanner).not.toContainText(/₫\s*\d{7,}/);
    await expect(scanner.getByRole("button", { name: /5D/i })).toBeVisible();
    await scanner.getByRole("button", { name: /5D/i }).click();
    await expect(scanner.getByRole("button", { name: /5D/i })).toHaveAttribute("aria-sort", "ascending");
    await scanner.getByRole("button", { name: /5D/i }).click();
    await expect(scanner.getByRole("button", { name: /5D/i })).toHaveAttribute("aria-sort", "descending");

    const stickyCell = scanner.locator("[data-mobile-market-sticky-cell]").first();
    await expect(stickyCell).toBeVisible();

    const before = await stickyCell.boundingBox();
    await scanner.evaluate((element) => {
      element.scrollLeft = 260;
    });
    await expect.poll(async () => scanner.evaluate((element) => element.scrollLeft)).toBeGreaterThan(0);

    const after = await stickyCell.boundingBox();
    expect(Math.abs((after?.x ?? 0) - (before?.x ?? 0))).toBeLessThanOrEqual(1);
  });
});
