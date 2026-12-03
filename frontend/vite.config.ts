import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const apiPort = process.env.P25_API_PORT || 8225;
const proxy = Object.fromEntries(
  ["/api", "/health", "/openapi.json", "/docs", "/metrics", "/redoc"].map(
    (path) => [path, `http://127.0.0.1:${apiPort}`],
  ),
);

export default defineConfig({
  plugins: [react()],
  server: { proxy },
  preview: { proxy },
});
