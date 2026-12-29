import { defineConfig, devices } from "@playwright/test";

/** Runs against a site that is already up, filled by backend/demo/seed.py. */
export default defineConfig({
  testDir: "e2e",
  forbidOnly: !!process.env.CI,
  workers: 2,
  reporter: "list",
  use: {
    baseURL: process.env.SITE_URL ?? "http://127.0.0.1:3000",
    locale: "en-US",
    launchOptions: { executablePath: process.env.CHROME_PATH },
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "phone", use: { ...devices["Pixel 7"] } },
  ],
});
