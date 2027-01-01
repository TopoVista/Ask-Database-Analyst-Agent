import { test, expect } from "@playwright/test";
test.use({ browserName: "chromium", launchOptions: process.env.CHROME_BIN ? { executablePath: process.env.CHROME_BIN } : {} });

for (const width of [320, 390, 768, 1440]) {
  test("analysis desk at " + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.route("**/api/v1/**", route => route.fulfill({ json: [] }));
    await page.goto("/ask");
    await expect(page.getByRole("heading", { name: "What would you like to investigate?" })).toBeVisible();
    const prompt = page.getByRole("textbox", { name: "Investigation prompt" });
    await expect(prompt).toBeVisible();
    await expect(page.getByRole("button", { name: "Start investigation" })).toBeDisabled();
    await page.getByRole("button", { name: /Explain a metric change/ }).click();
    await expect(prompt).toHaveValue("Why did revenue change compared to the previous period?");
    await expect(page.getByRole("button", { name: "Start investigation" })).toBeDisabled();
    await page.getByText("Explore all analysis capabilities", { exact: true }).click();
    await expect(page.getByRole("heading", { name: /Choose the evidence path/ })).toBeVisible();
    await page.getByText("Explore all analysis capabilities", { exact: true }).click();
    if (width < 1024) await page.getByRole("button", { name: "Open navigation menu" }).click();
    const nav = page.getByRole("navigation", { name: "Primary navigation" });
    await expect(nav.getByRole("link", { name: "Ask", exact: true })).toBeVisible();
    await expect(nav.getByRole("link", { name: "SQL and document analyst" })).toHaveCount(0);
    await nav.getByText("Expert tools", { exact: true }).click();
    await expect(nav.getByRole("link", { name: "Daily metric workspace" })).toBeVisible();
    await expect(nav.getByRole("link", { name: "Replay Lab" })).toBeVisible();
    await expect(nav.getByRole("link", { name: "System Health" })).toBeVisible();
    await nav.getByText("Expert tools", { exact: true }).click();
    await expect(nav.getByRole("link", { name: "System Health" })).toBeHidden();
    if (width < 1024) {
      await page.keyboard.press("Escape");
      await expect(page.getByRole("dialog", { name: "Navigation menu" })).toBeHidden();
      await expect(page.getByRole("button", { name: "Open navigation menu" })).toBeFocused();
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
}
