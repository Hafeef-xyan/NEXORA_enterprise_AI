import { fileURLToPath, URL } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { configDefaults } from "vitest/config";

// The backend serves the API on :8000. In development Vite proxies
// /api to it, so the browser sees one origin: the httpOnly refresh
// cookie (path /api/v1/auth, SameSite=Strict) then just works.
const API_TARGET = process.env.NEXORA_API_TARGET ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  build: {
    // Read by scripts/check-bundle-size.mjs to find what the first page loads.
    manifest: true,
    rolldownOptions: {
      output: {
        // Libraries that change rarely get their own files, so a new
        // NEXORA release does not make browsers download them again.
        codeSplitting: {
          groups: [
            { name: "react", test: /node_modules[\\/](react|react-dom|scheduler)[\\/]/ },
            { name: "tanstack", test: /node_modules[\\/]@tanstack[\\/]/ },
          ],
        },
      },
    },
  },
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": { target: API_TARGET },
    },
  },
  test: {
    environment: "jsdom",
    // e2e/ holds Playwright's browser tests (npm run e2e).
    exclude: [...configDefaults.exclude, "e2e/**"],
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: true,
    restoreMocks: true,
    // Room for a few findBy* waits in one test (see src/test/setup.ts).
    testTimeout: 30_000,
  },
});
