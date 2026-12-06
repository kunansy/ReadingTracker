import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  base: "/",
  test: {
    exclude: ["e2e/**", "node_modules/**", "dist/**"],
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/api/schema.ts", "src/test/**", "src/**/*.test.{ts,tsx}", "src/main.tsx"],
      // The measured level; raise it as pages get tests, never lower it.
      thresholds: { statements: 70, branches: 63, functions: 65, lines: 72 },
    },
  },
  server: {
    port: 8001,
    strictPort: true,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
});
