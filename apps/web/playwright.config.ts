import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: 0,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:3299",
    trace: "on-first-retry",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: [
    {
      command: "node e2e/mock-api-server.mjs",
      url: "http://127.0.0.1:8199/api/v1/health",
      reuseExistingServer: false,
      timeout: 30_000,
      env: {
        MOCK_API_PORT: "8199",
      },
    },
    {
      command: "npx next dev -p 3299 -H 127.0.0.1",
      url: "http://127.0.0.1:3299/login",
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        NEXORA_API_INTERNAL_URL: "http://127.0.0.1:8199/api/v1",
        NEXT_PUBLIC_API_BASE_URL: "http://127.0.0.1:8199/api/v1",
      },
    },
  ],
});
