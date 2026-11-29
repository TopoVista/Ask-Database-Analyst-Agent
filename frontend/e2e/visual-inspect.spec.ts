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

test("dashboard — empty state with investigation launcher", async ({ page }) => {
  await page.goto("/dashboard", { waitUntil: "networkidle", timeout: 20000 });
  await page.waitForSelector("aside", { timeout: 10000 }).catch(() => {});
  await expect(page.getByRole("heading", { name: /Investigation System Architecture/i })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Ask MetricTrace/i })).toBeVisible();
  await expect(page.getByLabel("Investigation prompt")).toBeVisible();
  await page.screenshot({ path: `${SCREENSHOTS}/07-dashboard-empty.png`, fullPage: false });
});

test("dashboard — sidebar tooltip", async ({ page }) => {
  await page.goto("/dashboard", { waitUntil: "networkidle", timeout: 20000 });
  await page.waitForSelector("aside", { timeout: 10000 }).catch(() => {});
  const connectionsLink = page.locator("aside a[href='/connections']");
  await connectionsLink.waitFor({ timeout: 5000 });
  await connectionsLink.hover();
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${SCREENSHOTS}/08-sidebar-tooltip.png`, fullPage: false });
});

test("dashboard — attachment dialog unclipped and supports file removal and validation", async ({ page }) => {
  await page.goto("/dashboard", { waitUntil: "networkidle", timeout: 20000 });
  const attachBtn = page.getByRole("button", { name: "Attach files or documents" });
  await expect(attachBtn).toBeVisible();
  await attachBtn.click();

  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  const box = await dialog.boundingBox();
  expect(box).not.toBeNull();
  const viewport = page.viewportSize()!;
  expect(box!.y).toBeGreaterThanOrEqual(0);
  expect(box!.y + box!.height).toBeLessThanOrEqual(viewport.height);

  // Reject invalid file extension
  const fileInput = dialog.locator("input[type='file']");
  await fileInput.setInputFiles({
    name: "bad.exe",
    mimeType: "application/octet-stream",
    buffer: Buffer.from("MZ" + "0".repeat(100)),
  });
  await expect(dialog.getByRole("alert")).toContainText("Unsupported file type");

  // Attach valid PDF and confirm chip appears + removal works
  await fileInput.setInputFiles({
    name: "q3-report.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n" + " ".repeat(80)),
  });
  await expect(dialog.getByText("q3-report.pdf")).toBeVisible();
  await page.screenshot({ path: `${SCREENSHOTS}/09-pdf-upload-panel.png`, fullPage: false });

  await dialog.getByRole("button", { name: /Use 1 file/i }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText("q3-report.pdf")).toBeVisible();
  await page.getByRole("button", { name: "Remove q3-report.pdf" }).click();
  await expect(page.getByText("q3-report.pdf")).toBeHidden();
});

for (const vp of [
  { width: 1440, height: 900 },
  { width: 1280, height: 720 },
  { width: 1024, height: 768 },
  { width: 390, height: 844 },
]) {
  test(`dashboard — responsive layout without horizontal overflow (${vp.width}x${vp.height})`, async ({ page }) => {
    await page.setViewportSize(vp);
    await page.goto("/dashboard", { waitUntil: "networkidle", timeout: 20000 });
    const prompt = page.getByLabel("Investigation prompt");
    await expect(prompt).toBeVisible();
    const promptBox = await prompt.boundingBox();
    expect(promptBox).not.toBeNull();
    expect(promptBox!.y + promptBox!.height).toBeLessThanOrEqual(vp.height);
    const hasOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    expect(hasOverflow).toBe(false);
  });
}

test("investigations — page renders cleanly without horizontal overflow", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto("/investigations", { waitUntil: "networkidle", timeout: 20000 });
  await expect(page.getByRole("heading", { name: /Plan, execute, and verify/i })).toBeVisible();
  await expect(page.getByPlaceholder(/Describe the business problem/i)).toBeVisible();
  await expect(page.getByRole("button", { name: /New investigation/i })).toBeVisible();
  const hasOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(hasOverflow).toBe(false);
});
