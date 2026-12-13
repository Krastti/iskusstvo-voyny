import { defineConfig } from "vite";

export default defineConfig({
  server: {
    port: 8080,
    strictPort: true,
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", ws: true }
    }
  }
});
