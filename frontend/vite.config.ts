/// <reference types="vitest/config" />
import { fileURLToPath, URL } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

// Development: the browser talks only to the Vite origin (http://localhost:5173), which
// proxies /api and /ws to Django. Cookies, CSRF and the WebSocket Origin check therefore
// behave as same-origin, like the planned production proxy (D-021). Production builds
// call relative URLs unless VITE_API_ORIGIN is set at build time.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "UNIVOX_");
  const target = env.UNIVOX_DEV_API_TARGET || "http://127.0.0.1:8000";
  const port = Number(env.UNIVOX_DEV_PORT || 5173);
  return {
    plugins: [react(), tailwindcss()],
    resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
    server: {
      host: "localhost",
      port,
      strictPort: true,
      proxy: {
        "/api": { target, changeOrigin: false },
        "/ws": { target: target.replace(/^http/, "ws"), ws: true, changeOrigin: false },
      },
    },
    preview: { host: "localhost", port: 4173, strictPort: true },
    build: { sourcemap: false, target: "es2022" },
    test: {
      globals: true,
      environment: "jsdom",
      setupFiles: ["./src/test/setup.ts"],
      include: ["src/**/*.test.{ts,tsx}", "functions/**/*.test.js"],
      css: false,
      restoreMocks: true,
      coverage: {
        provider: "v8",
        include: ["src/**/*.{ts,tsx}"],
        exclude: ["src/**/*.test.{ts,tsx}", "src/test/**", "src/api/schema.d.ts", "src/main.tsx"],
        reporter: ["text-summary", "text"],
      },
    },
  };
});
