/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const secondPort = process.env.KILNDESIGNER_WEB_PORT;

export default defineConfig({
  plugins: [react()],
  // A second dev loop pre-bundles its dependencies into its own folder so concurrent dev servers
  // never overwrite each other's pre-bundled module chunks.
  cacheDir: secondPort ? `node_modules/.vite-${secondPort}` : undefined,
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            {
              name: "codemirror",
              test: /node_modules[\\/](@codemirror|@uiw|@lezer)/,
            },
            {
              name: "tanstack",
              test: /node_modules[\\/]@tanstack/,
            },
            {
              name: "react-vendor",
              test: /node_modules[\\/](react|react-dom|scheduler)[\\/]/,
            },
          ],
        },
      },
    },
  },
  server: {
    // In development the API runs on the host: `uv run kilndesigner-api`. KILNDESIGNER_API and
    // KILNDESIGNER_WEB_PORT run a second dev loop beside the first, against another API.
    proxy: { "/api": process.env.KILNDESIGNER_API ?? "http://127.0.0.1:8000" },
    port: Number(secondPort ?? 5173),
    strictPort: true,
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"], // e2e/ is Playwright's
    testTimeout: 15_000,
    setupFiles: ["./src/testSetup.ts"],
  },
});
