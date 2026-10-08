import { defineConfig } from "@playwright/test";

const output = process.env.SATELLITE_E2E_OUTPUT || "../.test-tmp/satellite-browser-acceptance/manual";

export default defineConfig({
  testDir: "./e2e",
  timeout: 150_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  outputDir: `${output}/artifacts`,
  reporter: [
    ["dot"],
    ["json", { outputFile: `${output}/playwright-report.json` }],
  ],
  use: {
    baseURL: process.env.SATELLITE_E2E_FRONTEND_URL || "http://127.0.0.1:5174",
    channel: "chrome",
    headless: true,
    locale: "ru-RU",
    acceptDownloads: true,
    trace: "off",
    video: "off",
    screenshot: "off",
  },
});
