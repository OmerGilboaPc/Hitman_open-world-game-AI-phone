import { defineConfig } from 'vite';

// GitHub Pages serves the site from https://<user>.github.io/<repo>/.
// BASE_PATH is set by the deploy workflow; local dev uses "/".
const base = process.env.BASE_PATH ?? '/';

export default defineConfig({
  base,
  build: {
    target: 'es2022',
    assetsInlineLimit: 0,
    chunkSizeWarningLimit: 1500,
  },
  server: { host: true },
  preview: { host: true },
});
