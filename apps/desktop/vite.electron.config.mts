import { builtinModules } from "node:module";
import { defineConfig } from "vite";

// Bundles the Electron main and preload scripts as CommonJS (preload must be CJS under sandbox: true).
export default defineConfig({
  build: {
    outDir: "dist-electron",
    emptyOutDir: true,
    target: "node22",
    minify: false,
    sourcemap: true,
    lib: {
      entry: { main: "electron/main.ts", preload: "electron/preload.ts" },
      formats: ["cjs"],
      fileName: (_fmt, name) => `${name}.cjs`,
    },
    rollupOptions: {
      external: ["electron", ...builtinModules, ...builtinModules.map((m) => `node:${m}`)],
    },
  },
});
