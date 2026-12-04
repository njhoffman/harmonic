import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The app is served by `harmonic-web serve` (or `npm run dev`, which proxies data and audio to it).
export default defineConfig({
  plugins: [react()],
  base: "./",
  build: { outDir: "dist", emptyOutDir: true },
  server: {
    fs: { allow: [".."] },
    proxy: { "/data": "http://127.0.0.1:8888", "/audio": "http://127.0.0.1:8888" },
  },
  test: { environment: "jsdom" },
});
