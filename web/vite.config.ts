import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";
import { VitePWA } from "vite-plugin-pwa";

// Dev: the browser talks to Vite on :5173; /api and /ws are proxied to the host agent,
// so the phone only needs one URL and there is no CORS / mixed-content trouble.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "");
  const agent = env.VITE_PROXY_TARGET || "http://127.0.0.1:8765";
  return {
    plugins: [
      react(),
      VitePWA({
        registerType: "autoUpdate",
        includeAssets: [
          "icons/icon.svg",
          "icons/apple-touch-icon.png",
          "icons/icon-192.png",
          "icons/icon-512.png",
          "icons/logo-128.png",
        ],
        manifest: {
          name: "DudungDesk AI",
          short_name: "DudungDesk",
          description: "Mobile-first remote Windows controller & local MCP AI Copilot",
          theme_color: "#f8fafc",
          background_color: "#f8fafc",
          display: "standalone",
          orientation: "portrait-primary",
          start_url: "/",
          scope: "/",
          icons: [
            {
              src: "icons/icon-192.png",
              sizes: "192x192",
              type: "image/png",
              purpose: "any",
            },
            {
              src: "icons/icon-512.png",
              sizes: "512x512",
              type: "image/png",
              purpose: "any maskable",
            },
            {
              src: "icons/icon.svg",
              sizes: "any",
              type: "image/svg+xml",
              purpose: "any",
            },
          ],
        },
        workbox: {
          globPatterns: ["**/*.{js,css,html,svg,png,ico,woff2}"],
          navigateFallbackDenylist: [/^\/api\//, /^\/ws\//],
        },
      }),
    ],
    server: {
      port: 5173,
      allowedHosts: true,
      proxy: {
        "/api": { target: agent, changeOrigin: true },
        "/ws": { target: agent, ws: true, changeOrigin: true },
      },
    },
    preview: {
      port: 5173,
      allowedHosts: true,
      proxy: {
        "/api": { target: agent, changeOrigin: true },
        "/ws": { target: agent, ws: true, changeOrigin: true },
      },
    },
  };
});
