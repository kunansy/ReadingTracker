import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  base: "/",
  build: {
    // The policy of nginx allows no data: URI for a font, so a small subset stays a file too.
    assetsInlineLimit: (filePath) => (filePath.endsWith(".woff2") ? false : undefined),
  },
  test: {
    environment: "jsdom",
    exclude: ["e2e/**", "node_modules/**", "dist/**"],
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/api/schema.ts", "src/test/**", "src/**/*.test.{ts,tsx}", "src/main.tsx"],
      // The measured level; raise it as pages get tests, never lower it.
      thresholds: { statements: 84, branches: 77, functions: 81, lines: 85 },
    },
  },
  server: {
    port: 8001,
    strictPort: true,
    proxy: {
      "/api": {
        target: process.env.API_PROXY_TARGET ?? "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
