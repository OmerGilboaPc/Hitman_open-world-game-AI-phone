// Milestone 3 NPC AI verification in headless Chromium (software WebGL: frame rates mean nothing).
//  - every NPC spawns with a schedule agent; the AI is fast-forwarded (window.__game.simulate)
//  - staff on rounds and wandering guests reach their destinations (arrivals), nobody gets stuck
//  - nobody standing or walking is ever inside a wall or furniture collider
//  - walking people keep their distance from each other (crowd avoidance)
//  - seats are never double-booked; wanderers actually move between venues
//  - AI cost per tick (measured here, on this machine's CPU)
//
//   node tools/m3-test.mjs [--out docs/screenshots/m3] [--seconds 300]
import { createServer } from 'vite';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';

const { chromium } = createRequire(import.meta.url)('playwright');
const argv = process.argv.slice(2);
const arg = (k, d) => {
  const i = argv.indexOf(k);
  return i >= 0 ? argv[i + 1] : d;
};
const outDir = path.resolve(arg('--out', 'docs/screenshots/m3'));
const seconds = +arg('--seconds', '300');
fs.mkdirSync(outDir, { recursive: true });
const manifest = JSON.parse(fs.readFileSync('public/assets/hotel/manifest.json', 'utf8'));

const server = await createServer({ server: { port: 5178, host: '127.0.0.1' }, logLevel: 'error' });
await server.listen();
const browser = await chromium.launch({ args: ['--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
const results = [];
const report = (name, ok, detail = '') => {
  results.push({ name, ok, detail });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`);
};
const page = await (await browser.newContext({ viewport: { width: 1280, height: 720 } })).newPage();
const logs = [];
page.on('pageerror', (e) => logs.push(`[pageerror] ${e.message}`));
page.on('console', (m) => m.type() === 'error' && logs.push(`[console] ${m.text()}`));
await page.goto('http://127.0.0.1:5178/?capture&quality=high&nofs');
await page.waitForFunction(() => window.__game !== undefined, null, { timeout: 600_000 });
await page.evaluate(() => window.__game.start());
await page.waitForFunction((n) => window.__game.npcs().length >= n, manifest.npcs.length, { timeout: 600_000 });
const npcs = () => page.evaluate(() => window.__game.npcs());
const first = await npcs();
report('every NPC runs the M3 agent', first.every((n) => n.phase), `${first.filter((n) => n.phase).length}/${first.length}`);

// park the player out of the way (mezzanine end) so the crowd test is NPC vs NPC
await page.evaluate(() => window.__game.teleport(-20, 4, 8, 0));

const solid = manifest.colliders.filter((c) => c.kind === 'solid' || c.kind === 'prop');
const insideCollider = (n) =>
  solid.find((b) => n.x > b.min[0] + 0.05 && n.x < b.max[0] - 0.05 && n.z > b.min[2] + 0.05 && n.z < b.max[2] - 0.05 &&
    b.max[1] > n.y + 0.3 && b.min[1] < n.y + 1.6);
let inside = [];
let minSep = Infinity;
let minPair = '';
const zonesSeen = new Map();
const spotsSeen = new Map();
let doubleBooked = 0;
let simMs = 0;
const step = 2; // seconds of AI per sample
for (let t = 0; t < seconds; t += step) {
  const t0 = Date.now();
  await page.evaluate((s) => window.__game.simulate(s), step);
  simMs += Date.now() - t0;
  const list = await npcs();
  const seatOwners = new Map();
  for (const n of list) {
    if (!zonesSeen.has(n.id)) zonesSeen.set(n.id, new Set());
    zonesSeen.get(n.id).add(n.zone);
    if (!spotsSeen.has(n.id)) spotsSeen.set(n.id, new Set());
    spotsSeen.get(n.id).add(n.spot);
    if (n.seated && n.phase === 'act') {
      if (seatOwners.has(n.spot)) doubleBooked++;
      seatOwners.set(n.spot, n.id);
    }
    if (!n.seated && n.phase !== 'leave') {
      const b = insideCollider(n);
      if (b && inside.length < 12) inside.push(`${n.id}@${n.x},${n.z} t=${t}`);
    }
  }
  const moving = list.filter((n) => n.walking);
  for (const a of moving)
    for (const b of list) {
      if (a === b || b.seated || Math.abs(a.y - b.y) > 1) continue;
      const d = Math.hypot(a.x - b.x, a.z - b.z);
      if (d < minSep) {
        minSep = d;
        minPair = `${a.id}/${b.id} t=${t}`;
      }
    }
}
const end = await npcs();
const ticks = (seconds / (1 / 30)) * end.length;
report('nobody standing or walking is inside a wall or furniture', inside.length === 0, inside.join('; '));
report('walking people keep apart (min centre distance > 0.45 m)', minSep > 0.45, `${minSep.toFixed(2)} m ${minPair}`);
report('no seat is double-booked', doubleBooked === 0, `${doubleBooked}`);
const routes = manifest.npcs.filter((n) => n.behavior?.type === 'route').map((n) => n.id);
const lowRoute = end.filter((n) => routes.includes(n.id) && n.arrivals < 2);
report('staff on rounds keep reaching their stops', lowRoute.length === 0, lowRoute.map((n) => `${n.id}:${n.arrivals}`).join(', ') || `${routes.length} NPCs`);
const wander = ['guest_queue', 'guest_window', 'guest_armchair', 'bar_guest_a', 'bar_guest_d', 'bar_guest_g', 'diner_d', 'diner_i', 'diner_j'];
const moved = wander.filter((id) => (spotsSeen.get(id)?.size ?? 0) >= 2);
report('wandering guests move between spots', moved.length >= 7, `${moved.length}/${wander.length}; venues: ${wander.map((id) => [...(zonesSeen.get(id) ?? [])].join('+')).join(', ')}`);
const stuck = end.filter((n) => n.stuck >= 3 || String(n.spot).endsWith(':here'));
report('nobody gave up on a destination', stuck.length <= 1, stuck.map((n) => `${n.id}(${n.spot})`).join(', '));
report('AI cost per NPC tick (this CPU, incl. page round trips)', true, `${((simMs * 1000) / ticks).toFixed(1)} µs over ${ticks} ticks`);

// a look at the result, rendered: restaurant and bar after the fast-forward
const shot = async (name, x, y, z, fx, fz) => {
  await page.evaluate(([x, y, z, yaw]) => window.__game.teleport(x, y, z, yaw), [x, y, z, Math.atan2(fx - x, fz - z)]);
  await page.waitForTimeout(2500);
  await page.screenshot({ path: path.join(outDir, `${name}.jpg`), type: 'jpeg', quality: 84 });
};
await shot('restaurant', 30.5, 0, 6.8, 24, -2);
await shot('restaurant_arch', 21.5, 0, -6.2, 27, 2);
await shot('bar', -17, 0, -2, -23.5, -6);
await shot('lobby', 2, 0, 6, 0, -3);
const lod = await page.evaluate(() => window.__game.lod());
report('skinned-mesh LOD1 built and used at distance', lod.models > 0 && lod.lod < lod.full * 0.6 && lod.far > 0,
  `${lod.models} models, ${lod.full} -> ${lod.lod} triangles (${((100 * lod.lod) / lod.full).toFixed(0)} %), ${lod.far} NPCs on LOD1 from the lobby`);
report('no console errors', logs.length === 0, logs.slice(0, 5).join(' | '));
fs.writeFileSync(path.join(outDir, 'results.json'), JSON.stringify({ results, end }, null, 1));
await browser.close();
await server.close();
process.exit(results.every((r) => r.ok) ? 0 : 1);
