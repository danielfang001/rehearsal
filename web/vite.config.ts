import { defineConfig } from "vite";

export default defineConfig({
  server: {
    port: 5173,
    // REHEARSAL_API points a test copy of the web app at a test backend (see scripts/playthrough.sh)
    proxy: { "/api": process.env.REHEARSAL_API ?? "http://localhost:8000" },
  },
});
