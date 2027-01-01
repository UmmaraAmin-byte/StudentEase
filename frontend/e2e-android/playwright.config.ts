import { defineConfig } from '@playwright/test'

// Needs an emulator or a phone with the debug app, and the server from docker-compose.yml.
// SERVER is its address as the phone sees it. See .github/workflows/android.yml.
export default defineConfig({
  testDir: '.',
  outputDir: '../test-results/android',
  forbidOnly: !!process.env.CI,
  reporter: [['list', { printSteps: true }]],
  workers: 1,
  timeout: 420_000,
  expect: { timeout: 20_000 },
})
