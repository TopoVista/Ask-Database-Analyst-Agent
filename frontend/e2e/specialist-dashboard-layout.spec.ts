import { expect, test } from "@playwright/test";

// Run against the documented local demo and loopback backend.
test.skip(process.env.PLAYWRIGHT_LOCAL_DEMO !== "true", "Requires the real local demo backend");

const cells = [
  "Replay cell,Revenue (INR)",
  "Old data / old SQL,2400000",
  "Old data / new SQL,2100000",
  "New data / old SQL,2220000",
  "New data / new SQL,1800000",
].join("\n");

for (const width of [1440, 390]) {
  test(`a single specialist panel uses the workspace at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/specialists");
    await page.getByRole("button", { name: /dashboard expert/i }).click();
    await page.getByRole("textbox", { name: /data rows/i }).fill(cells);
    await page.getByRole("textbox", { name: /dashboard title/i }).fill("Four replay cells");
    const response = page.waitForResponse((r) =>
      r.url().includes("/specialists/") && r.url().endsWith("/invoke") && r.status() === 200
    );
    await page.getByRole("button", { name: "Run Assemble Dashboard" }).click();
    await response;
    await page.getByRole("link", { name: /view dashboard/i }).click();
    const region = page.getByRole("region", { name: "Specialist dashboard result" });
    const dashboard = region.getByRole("region", { name: "Four replay cells" });
    const plot = dashboard.locator(".recharts-wrapper");
    await expect(dashboard.getByText("1 evidence-backed panel from this analysis")).toBeVisible();
    await expect(plot.locator(".recharts-bar-rectangle")).toHaveCount(4);
    const container = await dashboard.boundingBox();
    const chart = await plot.boundingBox();
    const workbench = await page.getByRole("heading", { name: "Specialist workbench" }).boundingBox();
    expect(chart!.width).toBeGreaterThan(container!.width * 0.75);
    expect(container!.x).toBeLessThan(workbench!.x);
    expect(await page.locator("main").evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
    await expect(dashboard.locator(".recharts-yAxis")).toContainText("M");
    await expect(dashboard.locator("p").filter({ hasText: "Highest" })).not.toContainText("**");
  });
}
