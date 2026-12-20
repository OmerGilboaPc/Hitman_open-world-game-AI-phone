// Door walk trace: walks the player through hinged doors from each side (swing side first, door
// closed) and prints position, door opening and blocked state per step.
//   DOORS=staff,r101 [ORDER=1,-1] node tools/door-trace.mjs
// Starts its own Vite dev server on port 5177. Diagnostic only (not part of npm test).
import { createServer } from 'vite';
import { createRequire } from 'node:module';
const { chromium } = createRequire(import.meta.url)('playwright');
const server = await createServer({ server: { port: 5177, host: '127.0.0.1' }, logLevel: 'error' });
await server.listen();
const browser = await chromium.launch({ args: ['--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
const page = await (await browser.newContext({ viewport: { width: 960, height: 540 } })).newPage();
await page.goto('http://127.0.0.1:5177/?capture&quality=high&nofs&mute');
await page.waitForFunction(() => window.__game !== undefined, null, { timeout: 600000 });
const G = (fn, a) => page.evaluate(fn, a);
const frames = async (n) => { const s = await G(() => window.__game.info().frames); await page.waitForFunction((t) => window.__game.info().frames >= t, s + n, { timeout: 600000 }); };
await G(() => window.__game.start());
await G(() => window.__game.waitLoaded());
const m = await G(async () => (await fetch('assets/hotel/manifest.json')).json());
for (const id of (process.env.DOORS || 'staff').split(',')) {
  const d = m.doors.find((x) => x.id === id); const c = d.center; const col = m.colliders[d.collider];
  const n = col.max[0] - col.min[0] < col.max[2] - col.min[2] ? [1, 0] : [0, 1];
  console.log(id, 'leaf', JSON.stringify(d.leaves[0]));
  for (const sgn of (process.env.ORDER || "1,-1").split(",").map(Number)) {
    const A = [c[0] - sgn * n[0] * 1.5, c[2] - sgn * n[1] * 1.5], B = [c[0] + sgn * n[0] * 1.5, c[2] + sgn * n[1] * 1.5];
    await G(([x, y, z, yaw]) => window.__game.teleport(x, y, z, yaw), [A[0], c[1], A[1], Math.atan2(c[0] - A[0], c[2] - A[1])]);
    await frames(3);
    const rows = [];
    for (let i = 0; i < 40; i++) {
      const p = await G(() => window.__game.player());
      const dist = Math.hypot(B[0] - p.x, B[1] - p.z);
      if (dist < 0.35) break;
      const st = (await G(() => window.__game.doors())).find((x) => x.id === id);
      rows.push(`${i}: p=(${p.x.toFixed(2)},${p.z.toFixed(2)}) t=${st.t} blk=${st.blocked}`);
      await G(([cy, r]) => { window.__game.view(cy, 0.15); window.__game.setMove(0, 1, r); }, [Math.atan2(B[0] - p.x, B[1] - p.z) + Math.PI, dist > 1.2]);
      await frames(2);
    }
    await G(() => window.__game.setMove(0, 0, false));
    console.log(` from ${sgn < 0 ? 'B-side' : 'A-side'} (${A.map((v) => v.toFixed(2))}) ->`, rows.slice(0, 14).join(' | '), rows.length >= 40 ? ' STUCK' : ' ok');
  }
}
await browser.close(); await server.close(); process.exit(0);
