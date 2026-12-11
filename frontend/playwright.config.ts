import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "qa",
  testMatch: "**/*.spec.ts",
  workers: 1,
  retries: 0,
  timeout: 40000,
  use: {
    baseURL: "http://127.0.0.1:5173",
    viewport: { width: 390, height: 844 },
    locale: "ru-RU",
    trace: "retain-on-failure",
  },
  projects: [
    { name: "chromium", use: { browserName: "chromium" } },
    { name: "webkit", use: { browserName: "webkit" } },
  ],
});
