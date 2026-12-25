import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Renderer bundle, loaded from file:// by the main process.
export default defineConfig({
  root: "src/renderer",
  base: "./",
  plugins: [react()],
  build: {
    outDir: "../../dist/renderer",
    emptyOutDir: true,
    sourcemap: true,
    rollupOptions: { input: ["src/renderer/index.html", "src/renderer/notch.html"] },
  },
});
