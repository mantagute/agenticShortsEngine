import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const API_TARGET = "http://127.0.0.1:8000";

export default defineConfig({
  base: "/studio/",
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/analytics": API_TARGET,
      "/episodes": API_TARGET,
      "/episode": API_TARGET,
      "/health": API_TARGET,
      "/studio/auth": API_TARGET
    },
  },
});