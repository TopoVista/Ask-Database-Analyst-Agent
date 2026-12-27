import { test, expect } from "@playwright/test";
test.use({ browserName: "chromium", launchOptions: process.env.CHROME_BIN ? { executablePath: process.env.CHROME_BIN } : {} });

for (const width of [1440, 390, 320]) {
  test(`missing-data evidence and deep profile at ${width}`, async ({page}) => {
    await page.setViewportSize({width,height:900});
    const profile = {
      rows_observed: 5, columns_observed: 3, rows_complete: 2, rows_with_missing: 3,
      total_missing_cells: 5, columns_with_missing: 2, source_modified: false,
    };
    let profiled = false;
    const dataset = () => ({
      id: "synthetic-missing", name: "Synthetic missing values", filename: "missing.csv",
      source_type: "csv", row_count: 5, column_count: 3, created_at: "2026-01-01",
      storage_status: "local_only",
      descriptor: {quality_report:{missing_data_impact:{...profile, pattern_analysis:profiled ? {
        columns_considered:["due","cost"], columns_omitted:0, rows_with_selected_missing:3,
        other_pattern_rows:0, patterns:[{missing_columns:["due","cost"],rows:2},{missing_columns:["due"],rows:1}],
      } : null}}},
    });
    await page.route("**/api/v1/**", async route => {
      const path = new URL(route.request().url()).pathname;
      if (path.endsWith("/datasets/synthetic-missing/profile") && route.request().method()==="POST") {
        expect(route.request().headers()["authorization"]).toBe("Bearer synthetic-local-browser-fixture");
        profiled = true;
        return route.fulfill({json:dataset()});
      }
      if (path.endsWith("/datasets")) {
        expect(route.request().headers()["authorization"]).toBe("Bearer synthetic-local-browser-fixture");
        return route.fulfill({json:{datasets:[dataset()],total:1}});
      }
      return route.fulfill({json:[]});
    });
    await page.goto("/datasets");
    const result=page.getByRole("region",{name:"Missing-data impact"});
    await expect(result).toBeVisible();
    await expect(result.getByText("60.0%",{exact:true})).toBeVisible();
    await expect(result.getByText("Run deep profiling to calculate bounded missing-column patterns.")).toBeVisible();
    await page.getByRole("button",{name:"Run deep profiling for Synthetic missing values"}).click();
    const summary=result.locator("summary");
    await expect(summary).toBeVisible();
    await summary.focus();
    await page.keyboard.press("Enter");
    await expect(result.getByText("due, cost")).toBeVisible();
    await expect(result.getByText(/no values changed/i)).toBeVisible();
    expect(profiled).toBe(true);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    await page.screenshot({path:`test-results/missing-data-${width}.png`});
  });
}
