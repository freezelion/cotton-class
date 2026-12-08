import { defineConfig } from 'vite'
import uni from '@dcloudio/vite-plugin-uni'

// 后端地址：默认本机回环；自部署时用环境变量覆盖
//   COTTON_API_TARGET=http://<你的后端>:8300 npm run dev:h5
const apiTarget = process.env.COTTON_API_TARGET || 'http://localhost:8300'

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [
    uni(),
  ],
  server: {
    host: 'localhost',
    port: 5173,
    proxy: {
      // 后端 /api/* 与 /ical/*.ics 都走同源代理：
      // Cookie（session_token）能自动带上，也不用为小程序另配一份地址
      '/api': { target: apiTarget, changeOrigin: false },
      '/ical': { target: apiTarget, changeOrigin: false },
    },
  },
})
