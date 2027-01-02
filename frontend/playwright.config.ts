import { defineConfig, devices } from '@playwright/test'

// The API, the worker, the database, Redis and storage must already be running. Playwright starts the web app.
export default defineConfig({
  testDir: 'e2e',
  forbidOnly: !!process.env.CI,
  reporter: 'list',
  use: {
    baseURL: 'http://localhost:4173',
    trace: 'retain-on-failure',
    launchOptions: { executablePath: process.env.CHROMIUM_PATH || undefined },
  },
  projects: [
    { name: 'desktop', use: devices['Desktop Chrome'] },
    // The tests of the sample data set the sizes themselves.
    { name: 'phone', testIgnore: 'demo.spec.ts', use: { ...devices['Desktop Chrome'], viewport: { width: 360, height: 740 } } },
  ],
  webServer: [
    {
      command: 'npm run build && npm run preview -- --port 4173 --strictPort',
      url: 'http://localhost:4173',
      reuseExistingServer: !process.env.CI,
    },
    // The worker must run with GEMINI_URL=http://127.0.0.1:4180 and any GEMINI_API_KEY.
    { command: 'node e2e/fake-gemini.mjs', url: 'http://127.0.0.1:4180', reuseExistingServer: !process.env.CI },
    // The API must run with SAFEPAY_URL=http://127.0.0.1:4181, and with any SAFEPAY_API_KEY and SAFEPAY_SECRET_KEY.
    { command: 'node e2e/fake-safepay.mjs', url: 'http://127.0.0.1:4181', reuseExistingServer: !process.env.CI },
  ],
})
