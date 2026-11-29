import { test, expect } from "@playwright/test";
import path from "path";
import fs from "fs";

const SCREENSHOTS = path.resolve(__dirname, "../screenshots");

test.beforeAll(() => {
  fs.mkdirSync(SCREENSHOTS, { recursive: true });
});

test("landing page — hero section", async ({ page }) => {
  await page.goto("/");
  // Wait for the animated gradient heading
  await page.waitForSelector("h1");
  await page.screenshot({ path: `${SCREENSHOTS}/01-landing-hero.png`, fullPage: false });
  await expect(page.locator("h1")).toBeVisible();
});

test("landing page — full scroll", async ({ page }) => {
  await page.goto("/");
  await page.waitForSelector("h1");
  await page.screenshot({ path: `${SCREENSHOTS}/02-landing-full.png`, fullPage: true });
});

test("landing page — stats bar", async ({ page }) => {
  await page.goto("/");
  await page.waitForSelector("h1");
  // Scroll past hero to stats
  await page.evaluate(() => window.scrollBy(0, 700));
  await page.waitForTimeout(300);
  await page.screenshot({ path: `${SCREENSHOTS}/03-landing-stats.png` });
});

test("landing page — features grid", async ({ page }) => {
  await page.goto("/");
  await page.waitForSelector("h1");
  await page.evaluate(() => window.scrollBy(0, 1400));
  await page.waitForTimeout(300);
  await page.screenshot({ path: `${SCREENSHOTS}/04-landing-features.png` });
});

test("landing page — CTA banner", async ({ page }) => {
  await page.goto("/");
  await page.waitForSelector("h1");
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight - 600));
  await page.waitForTimeout(300);
  await page.screenshot({ path: `${SCREENSHOTS}/05-landing-cta.png` });
});

test("sign-in page renders", async ({ page }) => {
  await page.goto("/sign-in");
  // Wait for either the Clerk widget or the dev-mode placeholder
  await page.waitForSelector("h2, .cl-rootBox", { timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${SCREENSHOTS}/06-sign-in.png`, fullPage: true });
});

test("dashboard app shell", async ({ page }) => {
  // Without Clerk keys the layout bypasses auth and renders the full shell
  await page.goto("/dashboard", { waitUntil: "networkidle", timeout: 20000 });
  // Wait for the sidebar nav to be present
  await page.waitForSelector("nav, aside", { timeout: 10000 }).catch(() => {});
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${SCREENSHOTS}/07-dashboard-redirect.png`, fullPage: true });
});
