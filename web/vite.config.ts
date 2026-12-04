/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// 开发时 Vite 代理 /api 到本地后端；生产由 FastAPI 直接托管 dist/。
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { '/api': process.env.DCA_API_URL || 'http://127.0.0.1:18790' },
  },
  build: { outDir: 'dist', sourcemap: false },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    // e2e/ 由 Playwright 跑，vitest 不认它的 test()
    exclude: ['e2e/**', 'node_modules/**', 'dist/**'],
  },
})
