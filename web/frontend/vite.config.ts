import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// VITE_BASE_PATH lets the same build be served at "/" or e.g. "/dashboard/".
const base = process.env.VITE_BASE_PATH || "/";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  base,
  build: {
    outDir: "dist",
    sourcemap: false,
    chunkSizeWarningLimit: 900,
  },
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      // Development only. The production build uses relative /api paths.
      "/api": {
        target: process.env.VITE_DEV_API || "http://127.0.0.1:8090",
        changeOrigin: true,
      },
    },
  },
});
