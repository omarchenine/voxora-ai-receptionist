import { fileURLToPath, URL } from "node:url"

import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// https://vite.dev/config/
export default defineConfig(() => {
  // GitHub Pages serves a project site under a sub-path (e.g. /voxora-ai-receptionist/),
  // so the deployed base must be set at build time. Local dev and any host that
  // serves from the domain root keep the default "/".
  const base = process.env.VITE_BASE ?? "/"

  return {
    base,
    plugins: [react()],
    resolve: {
      alias: {
        "@": fileURLToPath(new URL("./src", import.meta.url)),
      },
    },
    server: {
      port: 5173,
      proxy: {
        "/api": {
          // Override with VITE_API_TARGET if the backend runs on another port.
          target: process.env.VITE_API_TARGET ?? "http://127.0.0.1:8000",
          changeOrigin: true,
          // Proxy the browser-voice WebSocket through to the backend.
          ws: true,
        },
      },
    },
  }
})
