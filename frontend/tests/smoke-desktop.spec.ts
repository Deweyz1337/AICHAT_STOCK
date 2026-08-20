import { expect, test } from "@playwright/test";

const routes = ["/market", "/screener", "/stocks/FPT", "/statistics", "/snapshot", "/policy"];

test.describe("desktop smoke", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  for (const route of routes) {
    test(`renders ${route}`, async ({ page }) => {
      await page.goto(route);
      await expect(page.locator("body")).toBeVisible();
      await expect(page.locator("header")).toBeVisible();
      await page.screenshot({
        path: `output/playwright/desktop/${route.replaceAll("/", "_").replaceAll("?", "_") || "home"}.png`,
        fullPage: true,
      });
    });
  }

  test("Market and Footprint occupy the available desktop viewport", async ({ page }) => {
    await page.goto("/market");
    const marketTable = page.locator("[data-desktop-stock-table]");
    await expect(marketTable).toBeVisible();
    await expect.poll(async () => {
      const box = await marketTable.boundingBox();
      return box?.width ?? 0;
    }).toBeGreaterThan(1100);
    await expect.poll(async () => {
      const box = await marketTable.boundingBox();
      return box?.height ?? 0;
    }).toBeGreaterThan(650);

    await page.goto("/statistics");
    const footprint = page.locator("[data-footprint-tab]");
    await expect(footprint).toBeVisible();
    const chartPane = page.locator("[data-footprint-chart-pane]");
    const profilePane = page.locator("[data-footprint-profile-pane]");
    await expect(chartPane).toBeVisible();
    await expect(profilePane).toBeVisible();

    await expect.poll(async () => {
      const box = await chartPane.boundingBox();
      return box?.width ?? 0;
    }).toBeGreaterThan(900);
    await expect.poll(async () => {
      const box = await chartPane.boundingBox();
      return box?.height ?? 0;
    }).toBeGreaterThan(700);
    const chartRoot = chartPane.locator(".tv-lightweight-charts").first();
    await expect(chartRoot).toBeVisible();
    await expect.poll(async () => {
      const paneBox = await chartPane.boundingBox();
      const chartBox = await chartRoot.boundingBox();
      if (!paneBox || !chartBox) return 0;
      return chartBox.height / paneBox.height;
    }).toBeGreaterThan(0.92);
  });
});
