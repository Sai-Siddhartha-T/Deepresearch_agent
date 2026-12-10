import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  use: { baseURL: "http://127.0.0.1:3271", channel: "chrome", reducedMotion: "reduce" },
  webServer: {
    command: "node node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port 3271",
    url: "http://127.0.0.1:3271",
    timeout: 120000,
  },
});
