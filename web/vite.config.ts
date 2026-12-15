import { defineConfig, type Plugin } from "vite";

// the replay page lives in replay.html; its address is /replay (and /replay.html redirects there)
const replayRoute: Plugin = {
  name: "replay-route",
  configureServer(server) {
    server.middlewares.use((req, res, next) => {
      const url = req.url ?? "";
      if (url === "/replay.html" || url.startsWith("/replay.html?")) {
        res.statusCode = 301;
        res.setHeader("Location", "/replay" + url.slice("/replay.html".length));
        res.end();
        return;
      }
      if (url === "/replay" || url.startsWith("/replay?")) req.url = "/replay.html" + url.slice("/replay".length);
      next();
    });
  },
};

export default defineConfig({
  plugins: [replayRoute],
  server: {
    port: 5173,
    // REHEARSAL_API points a test copy of the web app at a test backend (see scripts/playthrough.sh)
    proxy: {
      "/api": process.env.REHEARSAL_API ?? "http://localhost:8000",
      // the replay page talks to its own server: eval/replay/server.py
      "/replay-api": process.env.REPLAY_API ?? "http://localhost:8200",
    },
  },
  build: { rollupOptions: { input: { main: "index.html", replay: "replay.html" } } },
});
