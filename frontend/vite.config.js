import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 本地开发/预览时把 /api 代理到后端 uvicorn（默认 13400，可用 VITE_API_TARGET 覆盖），
// 与生产 nginx 的 /api 代理行为保持一致。
const apiTarget = process.env.VITE_API_TARGET || "http://127.0.0.1:13400";

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    proxy: { "/api": { target: apiTarget, changeOrigin: true } },
  },
  preview: {
    host: true,
    port: 8400,
    proxy: { "/api": { target: apiTarget, changeOrigin: true } },
  },
});
