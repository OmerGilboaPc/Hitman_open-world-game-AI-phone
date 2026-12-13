// Milestone 2 hotel verification in headless Chromium (software WebGL):
//  - every zone streams in, every NPC spawns
//  - every unlocked door auto-opens and can be walked through in both directions
//  - locked doors block and show the "Locked" prompt
//  - service stair: walk from the ground-floor staff corridor up to the first-floor corridor
//  - elevator: call, ride lobby -> first floor, walk out
//  - screenshots of every area (gameplay camera and still cameras), draw-call / triangle stats
//
//   node tools/hotel-test.mjs [--out docs/screenshots/m2] [--url http://localhost:4173/sub/] [--skip-shots]
//       [--skip-nav] [--quality high|mobile]
//
// Starts a Vite dev server itself unless --url is given (use `vite preview` for the production build).
import { createServer } from 'vite';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';

const { chromium, devices } = createRequire(import.meta.url)('playwright');

const argv = process.argv.slice(2);
const arg = (k, d) => {
  const i = argv.indexOf(k);
  return i >= 0 ? argv[i + 1] : d;
};
const has = (k) => argv.includes(k);
const outDir = path.resolve(arg('--out', 'docs/screenshots/m2'));
const quality = arg('--quality', 'high');
fs.mkdirSync(outDir, { recursive: true });

let server = null;
let base = arg('--url', null);
if (!base) {
  server = await createServer({ server: { port: 5174, host: '127.0.0.1' }, logLevel: 'error' });
  await server.listen();
  base = 'http://127.0.0.1:5174/';
}

const browser = await chromium.launch({ args: ['--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
const logs = [];
const results = [];
const report = (name, ok, detail = '') => {
  results.push({ name, ok, detail });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`);
};

async function boot(context, query) {
  const page = await context.newPage();
  page.on('console', (m) => logs.push(`[${m.type()}] ${m.text()}`));
  page.on('pageerror', (e) => logs.push(`[pageerror] ${e.message}`));
  page.on('requestfailed', (r) => logs.push(`[requestfailed] ${r.url()} ${r.failure()?.errorText}`));
  page.on('response', (r) => r.status() >= 400 && logs.push(`[http ${r.status()}] ${r.url()}`));
  await page.goto(base + query, { waitUntil: 'load' });
  await page.waitForFunction(() => window.__game !== undefined || document.querySelector('.error-screen:not(.hidden)'), null, {
    timeout: 600_000,
  });
  const err = await page.evaluate(() => document.querySelector('.error-screen:not(.hidden) .err-msg')?.textContent);
  if (err) throw new Error('Game error: ' + err);
  return page;
}

const frames = async (page, n) => {
  const start = await page.evaluate(() => window.__game.info().frames);
  await page.waitForFunction((s) => window.__game.info().frames >= s, start + n, { timeout: 600_000 });
};
const player = (page) => page.evaluate(() => window.__game.player());
const info = (page) => page.evaluate(() => window.__game.info());

async function shot(page, name) {
  const file = path.join(outDir, `${name}.jpg`);
  await page.screenshot({ path: file, type: 'jpeg', quality: 86 });
  return file;
}

/** Walk the player to (x, z) (game space): steer the camera toward the target every few frames. */
async function walkTo(page, x, z, { run = true, tol = 0.35, maxSteps = 120 } = {}) {
  for (let i = 0; i < maxSteps; i++) {
    const p = await player(page);
    const dx = x - p.x;
    const dz = z - p.z;
    const d = Math.hypot(dx, dz);
    if (d < tol) break;
    const yaw = Math.atan2(dx, dz);
    await page.evaluate(([cy, r]) => {
      window.__game.view(cy, 0.15);
      window.__game.setMove(0, 1, r);
    }, [yaw + Math.PI, run && d > 1.2]);
    await frames(page, 2);
  }
  await page.evaluate(() => window.__game.setMove(0, 0, false));
  await frames(page, 2);
  return player(page);
}

async function teleport(page, x, y, z, faceX, faceZ) {
  const yaw = Math.atan2(faceX - x, faceZ - z);
  await page.evaluate(([x, y, z, yaw]) => window.__game.teleport(x, y, z, yaw), [x, y, z, yaw]);
  await frames(page, 3);
}

try {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1 });
  const page = await boot(ctx, `?capture&quality=${quality}&nofs&stats`);
  const t0 = Date.now();
  await page.evaluate(() => window.__game.start());
  const loaded = await page.evaluate(() => window.__game.waitLoaded());
  const inf0 = await info(page);
  report('all zones stream in', loaded, `${inf0.loaded.length} zones in ${((Date.now() - t0) / 1000).toFixed(1)} s (${inf0.loaded.join(', ')})`);
  const manifest = await page.evaluate(async () => {
    const url = new URL('assets/hotel/manifest.json', document.baseURI).href;
    return (await fetch(url)).json();
  });
  await frames(page, 20);
  const inf1 = await info(page);
  const npcTotal = manifest.npcs.length;
  report('NPCs spawned', inf1.actors === npcTotal + 1, `${inf1.actors - 1}/${npcTotal}`);

  // ------------------------------------------------------------------ doors
  if (!has('--skip-nav')) {
    for (const d of manifest.doors) {
      const col = manifest.colliders[d.collider];
      const c = d.center;
      const sx = col.max[0] - col.min[0];
      const sz = col.max[2] - col.min[2];
      const n = sx < sz ? [1, 0] : [0, 1];
      if (d.id.startsWith('elev')) continue; // driven by the elevator test
      const A = [c[0] - n[0] * 1.5, c[2] - n[1] * 1.5];
      const B = [c[0] + n[0] * 1.5, c[2] + n[1] * 1.5];
      if (d.locked) {
        // approach from whichever side is walkable (the far side of a locked door may be unbuilt)
        let res = null;
        for (const [from, to] of [[A, B], [B, A]]) {
          await teleport(page, from[0], c[1], from[1], c[0], c[2]);
          const p0 = await player(page);
          const p = await walkTo(page, to[0], to[1], { run: false, maxSteps: 40 });
          if (Math.hypot(p.x - p0.x, p.z - p0.z) < 0.3 || Math.abs(p.y - c[1]) > 0.5) continue;
          const side0 = (from[0] - c[0]) * n[0] + (from[1] - c[2]) * n[1];
          const side1 = (p.x - c[0]) * n[0] + (p.z - c[2]) * n[1];
          res = { blocked: Math.sign(side0) === Math.sign(side1), prompt: (await info(page)).prompt };
          break;
        }
        report(`locked door ${d.id} blocks + shows prompt`, !!res && res.blocked && !!res.prompt, res ? `prompt=${res.prompt}` : 'no walkable side');
        continue;
      }
      const tries = [];
      for (const [from, to] of [[A, B], [B, A]]) {
        await teleport(page, from[0], c[1], from[1], c[0], c[2]);
        const z0 = (await info(page)).zone;
        const p = await walkTo(page, to[0], to[1], { maxSteps: 90 });
        const z1 = (await info(page)).zone;
        const ok = Math.hypot(p.x - to[0], p.z - to[1]) < 0.6;
        tries.push(`${z0}->${z1}${ok ? '' : ` stuck at (${p.x.toFixed(2)}, ${p.z.toFixed(2)})`}`);
        if (!ok) {
          tries.ok = false;
          await shot(page, `fail_door_${d.id}`);
        }
      }
      report(`door ${d.id} walkable both ways`, tries.ok !== false, tries.join(' | '));
    }

    // ------------------------------------------------------------------ service stair to floor 1
    {
      const dg = manifest.doors.find((d) => d.id === 'stair_g');
      const du = manifest.doors.find((d) => d.id === 'stair_1');
      await teleport(page, dg.center[0], 0, dg.center[2] + 1.2, dg.center[0], dg.center[2]);
      const route = [
        [dg.center[0], dg.center[2] - 0.7],
        [8.0, -13.4],
        [8.0, -16.4],
        [8.6, -17.4],
        [9.6, -17.0],
        [9.6, -13.6],
        [du.center[0], -12.75],
        [du.center[0], du.center[2] + 1.0],
      ];
      let p;
      for (const [x, z] of route) p = await walkTo(page, x, z, { run: false, maxSteps: 150 });
      const z = (await info(page)).zone;
      report('service stair: ground floor -> first floor', p.y > 3.9 && z === 'upper', `ended at y=${p.y.toFixed(2)} zone=${z}`);
      await shot(page, 'nav_stair_top');
      // and back down
      const back = [...route].reverse().slice(1);
      for (const [x, zz] of back) p = await walkTo(page, x, zz, { run: false, maxSteps: 150 });
      report('service stair: first floor -> ground floor', p.y < 0.1 && (await info(page)).zone === 'service', `ended at y=${p.y.toFixed(2)}`);
    }

    // ------------------------------------------------------------------ elevator ride
    {
      const e = manifest.elevators[0];
      const dg = manifest.doors.find((d) => d.id === e.floors[0].door);
      const b = e.box;
      const carC = [(b.min[0] + b.max[0]) / 2, (b.min[2] + b.max[2]) / 2];
      // lobby side of the landing
      const lx = dg.center[0] - 1.4;
      await teleport(page, lx, 0, dg.center[2], dg.center[0], dg.center[2]);
      const pr0 = (await info(page)).prompt;
      await page.evaluate(() => window.__game.interact());
      let opened = false;
      for (let i = 0; i < 60 && !opened; i++) {
        await frames(page, 5);
        opened = (await page.evaluate(() => window.__game.doors())).find((d) => d.id === dg.id)?.t >= 1;
      }
      report('elevator: call opens the landing doors', opened, `prompt "${pr0}"`);
      await shot(page, 'nav_elevator_open');
      await walkTo(page, carC[0], carC[1], { run: false, maxSteps: 80 });
      const pr1 = (await info(page)).prompt;
      await page.evaluate(() => window.__game.interact());
      let arrived = false;
      for (let i = 0; i < 120 && !arrived; i++) {
        await frames(page, 5);
        const p = await player(page);
        const st = await page.evaluate(() => window.__game.elevators());
        arrived = p.y > 3.9 && st[0].phase === 'open';
      }
      const pu = await player(page);
      report('elevator: ride lobby -> first floor', arrived, `prompt "${pr1}", player y=${pu.y.toFixed(2)}`);
      await frames(page, 30);
      await shot(page, 'nav_elevator_arrived');
      const du = manifest.doors.find((d) => d.id === e.floors[1].door);
      const p = await walkTo(page, du.center[0] + 1.6, du.center[2], { run: false, maxSteps: 80 });
      const z = (await info(page)).zone;
      report('elevator: walk out on the first floor', p.y > 3.9 && z === 'upper', `zone=${z} at (${p.x.toFixed(2)}, ${p.y.toFixed(2)}, ${p.z.toFixed(2)})`);
    }
  }

  // ------------------------------------------------------------------ screenshots + per-view stats
  if (!has('--skip-shots')) {
    const g = (b) => [b[0], b[2], -b[1]];
    const F = 4.0;
    // gameplay (third-person) views: player position (blender x,y,z), facing target (blender x,y)
    const play = {
      play_lobby: [[0, -6.5, 0], [0, 4]],
      play_restaurant_arch: [[21.5, 6.2, 0], [27, -2]],
      play_restaurant_tables: [[30.5, -6.8, 0], [24, 2]],
      play_bar: [[-17.0, 2.0, 0], [-23.5, 6.0]],
      play_kitchen: [[22.0, 11.0, 0], [30, 16.5]],
      play_staff_corridor: [[16.5, 11.2, 0], [0, 11.2]],
      play_upper_corridor: [[14.0, 11.2, F], [-8, 11.2]],
      play_suite: [[-0.8, 14.0, F], [-3.5, 17.5]],
    };
    const stats = {};
    for (const [name, [p, t]] of Object.entries(play)) {
      const [x, y, z] = g(p);
      const [tx, , tz] = g([t[0], t[1], 0]);
      await teleport(page, x, y, z, tx, tz);
      await frames(page, 12);
      await shot(page, name);
      stats[name] = await page.evaluate(() => window.__game.stats());
    }
    // still cameras (same viewpoints as the Blender previews)
    const stills = {
      lobby_entrance: [[0, -9.0, 1.75], [0, 8, 2.2]],
      lobby_mezzanine: [[-7.5, 7.5, 5.7], [4, -6, 1.0]],
      lobby_east: [[-2.0, 3.0, 1.7], [14.0, 6.0, 1.5]],
      rest_foyer: [[12.6, 6.7, 1.65], [19.9, 6.7, 1.4]],
      rest_arch: [[20.6, 7.6, 1.65], [30.0, -6.0, 1.2]],
      rest_se: [[32.8, -9.0, 1.7], [22.0, 4.0, 1.4]],
      bar_counter: [[-19.0, 0.4, 1.6], [-24.5, 6.5, 1.6]],
      bar_lounge: [[-23.0, 9.3, 1.7], [-15.5, 1.5, 1.0]],
      kit_line: [[32.0, 10.2, 1.7], [22.0, 17.8, 1.2]],
      svc_corridor_w: [[18.8, 11.2, 1.6], [-5.0, 11.2, 1.3]],
      svc_office: [[1.2, 12.8, 1.6], [-5.0, 17.5, 1.0]],
      svc_security: [[6.5, 12.7, 1.6], [2.5, 18.5, 1.2]],
      svc_stair: [[8.0, 12.6, 1.6], [8.0, 17.0, 2.6]],
      up_corr_w: [[18.2, 10.4, F + 1.6], [-12.0, 11.4, F + 1.2]],
      up_elevhall: [[18.2, 9.8, F + 1.6], [17.2, -6.0, F + 1.0]],
      up_101: [[-9.6, 12.8, F + 1.6], [-13.2, 17.5, F + 0.6]],
      up_102: [[-7.9, 12.8, F + 1.6], [-4.3, 17.5, F + 0.6]],
      up_suite_living: [[-1.1, 13.5, F + 1.6], [-3.4, 17.8, F + 0.8]],
      up_suite_bed: [[0.8, 13.6, F + 1.6], [3.4, 17.8, F + 0.6]],
      up_hk: [[11.5, 12.7, F + 1.6], [14.2, 17.5, F + 1.0]],
    };
    for (const [name, [c, t]] of Object.entries(stills)) {
      const [cx, cy, cz] = g(c);
      const [tx, ty, tz] = g(t);
      // stand the (hidden) player under the camera so zone visibility starts from the right room
      await page.evaluate(([x, y, z]) => window.__game.start() || window.__game.teleport(x, y, z, 0), [cx, cy > 3.5 ? F : 0, cz]);
      await frames(page, 3);
      await page.evaluate(([a, b, c, d, e, f]) => window.__game.freeCam(a, b, c, d, e, f), [cx, cy, cz, tx, ty, tz]);
      await frames(page, 6);
      await shot(page, `still_${name}`);
      stats[`still_${name}`] = await page.evaluate(() => window.__game.stats());
    }
    fs.writeFileSync(path.join(outDir, 'view-stats.txt'), Object.entries(stats).map(([k, v]) => `## ${k}\n${v}`).join('\n\n'));
    console.log('view stats written to', path.join(outDir, 'view-stats.txt'));
  }
  await page.close();
  await ctx.close();

  // ------------------------------------------------------------------ phone, mobile profile: load + memory
  const phone = await browser.newContext({ ...devices['iPhone 14 Pro landscape'] });
  const mp = await boot(phone, '?capture&nofs&stats');
  await mp.evaluate(() => window.__game.start());
  const ml = await mp.evaluate(() => window.__game.waitLoaded());
  await frames(mp, 10);
  const mi = await info(mp);
  report('mobile profile: all zones load', ml, `profile=${mi.profile} actors=${mi.actors}`);
  console.log('mobile stats:', await mp.evaluate(() => window.__game.stats()));
  // no full-screen overlay (fade, toast, HUD) may sit above the thumb zones
  const hits = await mp.evaluate(() => {
    const w = innerWidth, h = innerHeight;
    const at = (x, y) => document.elementFromPoint(x, y)?.className ?? '';
    return { left: at(w * 0.18, h * 0.7), right: at(w * 0.6, h * 0.5) };
  });
  report('mobile: touch zones receive touches', /touch-left/.test(hits.left) && /touch-right/.test(hits.right),
    `left=${hits.left} right=${hits.right}`);
  await shot(mp, 'mobile_hotel_hud');
  await mp.close();
  await phone.close();
} finally {
  fs.writeFileSync(path.join(outDir, 'console.log'), logs.join('\n'));
  const errs = logs.filter((l) => /error|requestfailed|http 4|http 5/i.test(l));
  if (errs.length) console.log('console errors:\n' + errs.slice(0, 30).join('\n'));
  const failed = results.filter((r) => !r.ok);
  console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
  fs.writeFileSync(path.join(outDir, 'results.json'), JSON.stringify(results, null, 1));
  await browser.close();
  await server?.close();
  if (failed.length) process.exitCode = 1;
}
