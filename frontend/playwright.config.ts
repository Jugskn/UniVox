import { defineConfig, devices } from "@playwright/test";

/**
 * Browser tests against the REAL backend in the isolated `univox-e2e` Compose project
 * (docker-compose.e2e.yml: API on 127.0.0.1:8100). The global setup resets and reseeds only
 * that project. The frontend under test runs on http://localhost:5174 and proxies to it.
 * Set E2E_SKIP_RESET=1 to reuse the current e2e data.
 */
const FRONTEND_PORT = process.env.UNIVOX_E2E_FRONTEND_PORT ?? "5174";

export default defineConfig({
  testDir: "./e2e",
  testMatch: /.*\.spec\.ts/,
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  reporter: [["list"], ["html", { open: "never" }]],
  globalSetup: "./e2e/global-setup.ts",
  use: {
    baseURL: `http://localhost:${FRONTEND_PORT}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "desktop",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
      testIgnore: /mobile\.spec/,
    },
    { name: "mobile", use: { ...devices["Pixel 7"] }, testMatch: /mobile\.spec\.ts/ },
  ],
  webServer: {
    command: "npx vite --strictPort",
    url: `http://localhost:${FRONTEND_PORT}`,
    reuseExistingServer: true,
    env: {
      UNIVOX_DEV_API_TARGET: `http://127.0.0.1:${process.env.UNIVOX_E2E_API_PORT ?? "8100"}`,
      UNIVOX_DEV_PORT: FRONTEND_PORT,
    },
    timeout: 60_000,
  },
});
