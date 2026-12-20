// Bakes the NPC navigation grid (src/ai/NavGrid.ts) from the hotel manifest.
// usage: node tools/bake-nav.mjs [manifest] [out]
import { readFileSync, writeFileSync } from 'node:fs';
import { bakeNav, NavGrid } from '../src/ai/NavGrid.ts';
const src = process.argv[2] ?? 'public/assets/hotel/manifest.json';
const out = process.argv[3] ?? 'public/assets/hotel/nav.json';
const m = JSON.parse(readFileSync(src, 'utf8'));
const t0 = performance.now();
const bake = bakeNav(m);
const grid = new NavGrid(bake, m);
writeFileSync(out, JSON.stringify(bake));
console.log(`nav: ${grid.size} nodes, ${grid.adj.length} links, ${(performance.now() - t0).toFixed(0)} ms -> ${out}`);
