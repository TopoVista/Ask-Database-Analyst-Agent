import { test, expect } from "@playwright/test";
import path from "path";
import fs from "fs";

const SCREENSHOTS = path.resolve(__dirname, "../screenshots");

test.beforeAll(() => {
  fs.mkdirSync(SCREENSHOTS, { recursive: true });
});

test("landing page — hero section", async ({ page }) => {
  await page.goto("/");
  await page.waitForSelector("h1");
  await page.waitForTimeout(600);
  await page.screenshot({ path: `${SCREENSHOTS}/01-landing-hero.png`, fullPage: false });
  await expect(page.locator("h1")).toBeVisible();
});

test("landing page — full scroll", async ({ page }) => {
  await page.goto("/");
  await page.waitForSelector("h1");
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${SCREENSHOTS}/02-landing-full.png`, fullPage: true });
});

test("landing page — chart preview section", async ({ page }) => {
  await page.goto("/");
  await page.waitForSelector("h1");
  await page.evaluate(() => window.scrollBy(0, 1100));
  await page.waitForTimeout(600);
  await page.screenshot({ path: `${SCREENSHOTS}/03-landing-chart-preview.png` });
});

test("landing page — features grid", async ({ page }) => {
  await page.goto("/");
  await page.waitForSelector("h1");
  await page.evaluate(() => window.scrollBy(0, 2600));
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
  await page.waitForSelector("h2, .cl-rootBox", { timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${SCREENSHOTS}/06-sign-in.png`, fullPage: true });
});

test("dashboard — empty state with demo charts", async ({ page }) => {
  await page.goto("/dashboard", { waitUntil: "networkidle", timeout: 20000 });
  await page.waitForSelector("nav, aside", { timeout: 10000 }).catch(() => {});
  await page.waitForTimeout(1200);
  await page.screenshot({ path: `${SCREENSHOTS}/07-dashboard-empty.png`, fullPage: true });
});

test("dashboard — sidebar tooltip", async ({ page }) => {
  await page.goto("/dashboard", { waitUntil: "networkidle", timeout: 20000 });
  await page.waitForSelector("aside", { timeout: 10000 }).catch(() => {});
  await page.waitForTimeout(800);
  const connectionsLink = page.locator("aside a[href='/connections']");
  await connectionsLink.waitFor({ timeout: 5000 }).catch(() => {});
  await connectionsLink.hover();
  await page.waitForTimeout(600);
  await page.screenshot({ path: `${SCREENSHOTS}/08-sidebar-tooltip.png`, fullPage: false });
});

test("dashboard — PDF upload panel", async ({ page }) => {
  await page.goto("/dashboard", { waitUntil: "networkidle", timeout: 20000 });
  await page.waitForSelector("aside", { timeout: 10000 }).catch(() => {});
  await page.waitForTimeout(1000);
  // Click the paperclip button to open the PDF panel
  const paperclip = page.locator("button[title='Analyse a PDF document']");
  await paperclip.waitFor({ timeout: 5000 }).catch(() => {});
  await paperclip.click();
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${SCREENSHOTS}/09-pdf-upload-panel.png`, fullPage: false });
});
