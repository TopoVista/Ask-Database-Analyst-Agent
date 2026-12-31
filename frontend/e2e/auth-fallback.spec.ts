import { test, expect } from "@playwright/test";

test.use({
  browserName: "chromium",
  launchOptions: process.env.CHROME_BIN ? { executablePath: process.env.CHROME_BIN, args: ["--no-sandbox"] } : {},
});

// Only run against an explicitly configured local preview without Clerk keys.
// No live authentication or private workspace operations.
test.skip(process.env.METRICTRACE_AUTH_FALLBACK_TEST !== "1", "Explicit local missing-auth guest check.");

for (const viewport of [{ width: 320, height: 640 }, { width: 390, height: 844 }, { width: 1440, height: 900 }]) {
  test("guest authentication alternatives at " + viewport.width, async ({ page }) => {
    await page.setViewportSize(viewport);
    const origin = new URL(process.env.PLAYWRIGHT_BASE_URL || "http://localhost:3000").origin;
    expect(["localhost", "127.0.0.1"]).toContain(new URL(origin).hostname);
    const unexpected: string[] = [];
    await page.route("**/*", route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin || url.pathname.startsWith("/api/") || route.request().method() !== "GET") {
        unexpected.push(route.request().method() + " " + url.pathname);
        return route.abort();
      }
      return route.continue();
    });

    await page.goto("/ask?intent=replay");
    await expect(page.getByRole("heading", { name: "Sign in to your workspace" })).toBeVisible();
    await expect(page.getByLabel("Your business question")).toHaveCount(0);
    await page.getByRole("link", { name: "Sign in", exact: true }).click();
    await expect(page).toHaveURL(/\/sign-in$/);

    for (const path of ["/sign-in", "/sign-up"]) {
      if (path === "/sign-up") await page.goto(path);
      await expect(page.getByText("MetricTrace", { exact: true }).filter({ visible: true })).toHaveCount(1);
      await expect(page.getByRole("heading", { name: "No authentication configured" })).toBeVisible();
      await expect(page.getByText("NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY")).toBeVisible();
      await expect(page.getByRole("link", { name: "Open workspace" })).toHaveCount(0);
      await expect(page.getByRole("link", { name: "Try local example" })).toHaveAttribute("href", "/kpi-review");
      await expect(page.getByRole("link", { name: "Return to home" })).toHaveAttribute("href", "/");
      await expect(page.getByRole("link", { name: "Clerk setup docs" })).toHaveAttribute("href", "https://clerk.com/docs");
      const sizes = await page.getByRole("link", { name: /Try local example|Return to home|Clerk setup docs/ }).evaluateAll(links =>
        links.map(link => {
          const box = link.getBoundingClientRect();
          return { width: box.width, height: box.height, right: box.right };
        })
      );
      expect(sizes).toHaveLength(3);
      for (const size of sizes) {
        expect(size.width).toBeGreaterThanOrEqual(44);
        expect(size.height).toBeGreaterThanOrEqual(44);
        expect(size.right).toBeLessThanOrEqual(viewport.width);
      }
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    }

    await page.getByRole("link", { name: "Try local example" }).focus();
    await page.getByRole("link", { name: "Try local example" }).press("Enter");
    await expect(page).toHaveURL(/\/kpi-review$/);
    await page.goto("/sign-in");
    await page.getByRole("link", { name: "Return to home" }).focus();
    await page.getByRole("link", { name: "Return to home" }).press("Enter");
    await expect(page).toHaveURL(origin + "/");
    expect(unexpected).toEqual([]);
  });
}
