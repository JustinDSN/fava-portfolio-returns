import { expect, test } from "@playwright/test";

const BASE_URL = "http://127.0.0.1:5000/beancount/extension/FavaPortfolioReturns/";

test("Portfolio page", async ({ page }) => {
  await page.goto(BASE_URL);
  await expect(page.locator("body")).toContainText(
    "The performance chart shows the total profit and loss of the portfolio",
  );
});

test("Metric which is not available", async ({ page }) => {
  await page.route("**/metric_values?*", (route) => {
    const isHeatmap = route.request().url().includes("interval=heatmap");
    const series = isHeatmap
      ? [
          ["2020-01", null],
          ["2020", null],
        ]
      : [["2020", null]];
    return route.fulfill({ json: { success: true, data: { series } } });
  });
  await page.goto(`${BASE_URL}?path=returns`);

  const charts = page.locator("canvas");
  await expect(charts).toHaveCount(3);
  for (const chart of await charts.all()) {
    // the tooltip shows a dash instead of "null"
    await chart.hover();
    await expect(page.locator("body")).toContainText(/2020\s*–|Jan\s*–|Returns\s*–/);
    await expect(page.locator("body")).not.toContainText("null");
    await page.mouse.move(0, 0);
  }
});
