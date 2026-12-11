import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwind from "@tailwindcss/vite";
export default defineConfig({
  plugins: [react(), tailwind()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "/api/v1": "http://127.0.0.1:8178" },
  },
  // Проверка в Telegram до развёртывания: production-сборка + API на одном
  // HTTPS-origin через туннель. TUNNEL_HOST — домен туннеля, API_ORIGIN — backend.
  preview: {
    host: "127.0.0.1",
    port: 4173,
    strictPort: true,
    allowedHosts: process.env.TUNNEL_HOST ? [process.env.TUNNEL_HOST] : [],
    proxy: { "/api/v1": process.env.API_ORIGIN ?? "http://127.0.0.1:8000" },
  },
  build: { target: "es2022" },
});
