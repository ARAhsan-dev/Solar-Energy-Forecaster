import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { port: 5173 },
  build: {
    rollupOptions: {
      output: {
        // Keep the charting library in its own cacheable chunk.
        manualChunks: (id) => (id.includes("node_modules/recharts") || id.includes("node_modules/d3-") ? "charts" : undefined),
      },
    },
    chunkSizeWarningLimit: 600,
  },
});
