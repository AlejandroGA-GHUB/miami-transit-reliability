import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  // Relative asset paths: the build works from any URL (pages.dev now, the custom domain at launch).
  base: "./",
  test: {
    environment: "node", // pages are rendered to static markup in tests; no DOM needed
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
