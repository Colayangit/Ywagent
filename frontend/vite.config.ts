import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

// /api 代理目标：后端本机 http://localhost:8117；在 127.0.0.1 时设
// VITE_API_TARGET=http://127.0.0.1:8117（见 env.example）
const apiTarget = process.env.VITE_API_TARGET ?? 'http://localhost:8117'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    proxy: {
      // VITE_USE_MOCK=false 时联调真实后端（见 env.example）
      '/api': {
        target: apiTarget,
        changeOrigin: true,
      },
    },
  },
})
