import { defineConfig, devices } from '@playwright/test'

// 冒烟测试：先 pnpm build，再由 backend/scripts/e2e_server.py 用假 CLI + 夹具起服务。
export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: process.env.E2E_BASE_URL || 'http://127.0.0.1:18799',
    trace: 'retain-on-failure',
  },
  webServer: process.env.E2E_BASE_URL
    ? undefined
    : {
        command: 'uv run --directory ../backend python scripts/e2e_server.py',
        url: 'http://127.0.0.1:18799/api/health',
        reuseExistingServer: true,
        timeout: 120_000,
        stdout: 'ignore',
        stderr: 'pipe',
      },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
