import { defineConfig } from "vite";

// One self-contained bundle per entry: the content script is injected with chrome.scripting.executeScript
// (classic script, no imports), so entries must not share chunks. Built in three passes by `npm run build`.
const ENTRIES = {
  content: { entry: "src/content/index.ts", format: "iife" as const, name: "RavenContent" },
  background: { entry: "src/background.ts", format: "es" as const, name: "RavenBackground" },
  popup: { entry: "src/popup.ts", format: "iife" as const, name: "RavenPopup" },
};

export default defineConfig(({ mode }) => {
  const e = ENTRIES[mode as keyof typeof ENTRIES];
  if (!e) throw new Error(`unknown build mode ${mode}; use content | background | popup`);
  return {
    publicDir: mode === "content" ? "static" : false,
    build: {
      outDir: "dist",
      emptyOutDir: mode === "content",
      minify: false,
      sourcemap: false,
      lib: { entry: e.entry, formats: [e.format], name: e.name, fileName: () => `${mode}.js` },
    },
  };
});
