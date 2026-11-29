/**
 * Quick visual inspection script.
 * Run:  npx ts-node playwright-inspect.ts
 * Or:   npx tsx playwright-inspect.ts
 */
import { chromium } from "@playwright/test";
import path from "path";

const BASE = "http://localhost:3000";
const OUT  = path.resolve(__dirname, "screenshots");

async function main() {
  const browser = await chromium.launch({ headless: false });
  const ctx = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    colorScheme: "dark",
  });
  const page = await ctx.newPage();

  // Silence console noise
  page.on("console", () => {});
  page.on("pageerror", () => {});

  // ── Landing page ─────────────────────────────────────────
  console.log("📸  Landing page…");
  await page.goto(BASE, { waitUntil: "networkidle" });
  await page.screenshot({ path: `${OUT}/01-landing.png`, fullPage: true });

  // Scroll to features section
  await page.evaluate(() => window.scrollTo(0, 600));
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${OUT}/02-landing-features.png` });

  // Scroll to CTA
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight - 800));
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${OUT}/03-landing-cta.png` });

  // ── Dashboard (redirects to sign-in but sidebar/header render briefly) ──
  console.log("📸  Dashboard…");
  await page.goto(`${BASE}/dashboard`, { waitUntil: "domcontentloaded", timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${OUT}/04-dashboard.png`, fullPage: true });

  console.log(`\n✅  Screenshots saved to: ${OUT}`);
  await browser.close();
}

main().catch(console.error);
