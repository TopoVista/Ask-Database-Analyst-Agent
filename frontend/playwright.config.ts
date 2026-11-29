import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL || "http://localhost:3000",
    colorScheme: "dark",
    viewport: { width: 1440, height: 900 },
    screenshot: "on",
  },
  // No webServer block — reuse the already-running dev server on 3000
});
