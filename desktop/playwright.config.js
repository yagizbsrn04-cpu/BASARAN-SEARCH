import { defineConfig } from "@playwright/test";

/** Needs the site at http://localhost:3000, filled by backend/demo/seed.py. */
export default defineConfig({ testDir: "e2e", timeout: 60_000, workers: 1, reporter: "list" });
