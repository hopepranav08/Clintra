import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // The API runs on :8000 in development; same-origin in production.
    proxy: { "/api": { target: "http://localhost:8000" } },
  },
  // Never inline assets as data: URIs; the CSP only allows fonts and scripts from self.
  build: { outDir: "dist", chunkSizeWarningLimit: 1200, assetsInlineLimit: 0 },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    globals: true,
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
