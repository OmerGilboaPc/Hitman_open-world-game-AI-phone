// Phase 3 verification in headless Chromium (software WebGL; frame rates here mean nothing):
//  - jump: takeoff -> air -> land, apex height, no double jump, lands back on the floor
//  - crouch: soles stay on the floor (standing, crouched, crouch-walking), views from 4 sides
//  - jump while crouched stands up instead
//  - doors: single doors open toward their authored side only, the leaf stops against someone
//    standing in its sweep, every unlocked hinged door can be walked through
//  - camera: walking through each narrow doorway the camera never ends up inside a wall and
//    keeps a usable boom length (no "walking blind")
//  - NPCs: routed NPCs actually move; audio state
//
//   node tools/phase3-test.mjs [--out docs/screenshots/p3] [--quality high|mobile]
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
const outDir = path.resolve(arg('--out', 'docs/screenshots/p3'));
const quality = arg('--quality', 'high');
fs.mkdirSync(outDir, { recursive: true });

const server = await createServer({ server: { port: 5176, host: '127.0.0.1' }, logLevel: 'error' });
await server.listen();
const base = 'http://127.0.0.1:5176/';
const browser = await chromium.launch({ args: ['--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--autoplay-policy=no-user-gesture-required'] });
const results = [];
const report = (name, ok, detail = '') => {
  results.push({ name, ok, detail });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? '  — ' + detail : ''}`);
};

const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1 });
const page = await ctx.newPage();
const logs = [];
page.on('pageerror', (e) => logs.push(`[pageerror] ${e.message}`));
page.on('console', (m) => m.type() === 'error' && logs.push(`[console] ${m.text()}`));
await page.goto(base + `?capture&quality=${quality}&nofs&stats`);
await page.waitForFunction(() => window.__game !== undefined, null, { timeout: 600_000 });

const G = (fn, a) => page.evaluate(fn, a);
// ONLY=jump,crouch,doors,camera,npcs runs a subset of the sections
const want = (k) => !process.env.ONLY || process.env.ONLY.split(',').includes(k);
const frames = async (n) => {
  const s = await G(() => window.__game.info().frames);
  await page.waitForFunction((t) => window.__game.info().frames >= t, s + n, { timeout: 600_000 });
};
const shot = (name) => page.screenshot({ path: path.join(outDir, `${name}.jpg`), type: 'jpeg', quality: 86 });
const teleport = async (x, y, z, fx, fz) => {
  await G(([x, y, z, yaw]) => window.__game.teleport(x, y, z, yaw), [x, y, z, Math.atan2(fx - x, fz - z)]);
  await frames(3);
};
const player = () => G(() => window.__game.player());
async function walkTo(x, z, { run = false, tol = 0.3, maxSteps = 90, sample } = {}) {
  for (let i = 0; i < maxSteps; i++) {
    const p = await player();
    const dx = x - p.x;
    const dz = z - p.z;
    if (Math.hypot(dx, dz) < tol) break;
    await G(([yaw, r]) => {
      window.__game.orbit(yaw, 0.12);
      window.__game.setMove(0, 1, r);
    }, [Math.atan2(dx, dz) + Math.PI, run]);
    await frames(2);
    if (sample) await sample(i);
  }
  await G(() => window.__game.setMove(0, 0, false));
  await frames(2);
  return player();
}

try {
  await G(() => window.__game.start());
  const loaded = await G(() => window.__game.waitLoaded());
  report('all zones stream in', loaded);
  const manifest = await G(async () => (await fetch(new URL('assets/hotel/manifest.json', document.baseURI))).json());
  const solids = manifest.colliders.filter((c) => c.kind === 'solid');
  await frames(10);

  // ---------------------------------------------------------------- jump
  if (want('jump')) {
    await teleport(0, 0, 4, 0, 0);
    await frames(10);
    await G(() => window.__game.jump());
    const trace = [];
    for (let i = 0; i < 40; i++) {
      await frames(1);
      trace.push(await G(() => window.__game.air()));
      if (i === 6) await G(() => window.__game.jump()); // mid-air press: must not jump again
      if (i === 5) await shot('jump_air');
    }
    const ys = trace.map((t) => t.y);
    const apex = Math.max(...ys);
    const states = [...new Set(trace.map((t) => t.air))];
    const end = trace[trace.length - 1];
    report('jump: takes off, flies and lands', states.includes('air') && end.air === 'ground' && Math.abs(end.y) < 0.02,
      `states ${states.join('>')}, end y ${end.y.toFixed(3)}`);
    report('jump: apex 0.3-0.6 m (single jump only)', apex > 0.3 && apex < 0.6, `apex ${apex.toFixed(3)} m`);
  }

  // ---------------------------------------------------------------- crouch
  if (want('crouch')) {
    await teleport(0, 0, 4, 0, 0);
    await frames(15);
    const stand = await G(() => window.__game.feet());
    await G(() => window.__game.crouch());
    await frames(30);
    const crouch = await G(() => window.__game.feet());
    report('crouch: idle pose is grounded', Math.abs(crouch.min - crouch.ground) < 0.06 && crouch.anim === 'crouch_idle',
      `anim ${crouch.anim}, sole ${(crouch.min - crouch.ground).toFixed(3)} m (standing ${(stand.min - stand.ground).toFixed(3)})`);
    const angles = [['front', 0], ['side', Math.PI / 2], ['back', Math.PI], ['three_quarter', -2.2]];
    for (const [name, yaw] of angles) {
      await G(([y]) => window.__game.orbit(y, 0.05), [yaw]);
      await frames(8);
      await shot(`crouch_${name}`);
    }
    // crouch-walk: soles track the floor through the cycle
    let worst = 0;
    await G(() => {
      window.__game.orbit(Math.PI * 0.5, 0.12);
      window.__game.setMove(0, 1, false);
    });
    for (let i = 0; i < 24; i++) {
      await frames(1);
      const f = await G(() => window.__game.feet());
      if (f.anim === 'crouch_walk') worst = Math.max(worst, Math.abs(f.min - f.ground));
      if (i === 12) await shot('crouch_walk');
    }
    await G(() => window.__game.setMove(0, 0, false));
    report('crouch-walk: lowest sole within 6 cm of the floor', worst < 0.06, `worst ${worst.toFixed(3)} m`);
    // jump while crouched -> stand up, no jump
    await G(() => window.__game.jump());
    await frames(4);
    const a = await G(() => window.__game.air());
    report('jump while crouched stands up instead', a.stance === 'stand' && a.air === 'ground', JSON.stringify(a));
    await frames(20);
  }

  // ---------------------------------------------------------------- doors
  const doorSide = (d) => {
    const col = manifest.colliders[d.collider];
    const c = d.center;
    const n = col.max[0] - col.min[0] < col.max[2] - col.min[2] ? [1, 0] : [0, 1];
    const l = d.leaves[0];
    const a = l.open;
    const tx = l.dir[0] * Math.cos(a) + l.dir[1] * Math.sin(a);
    const tz = -l.dir[0] * Math.sin(a) + l.dir[1] * Math.cos(a);
    const tip = [l.hinge[0] + tx * l.width, l.hinge[2] + tz * l.width];
    const s = Math.sign((tip[0] - c[0]) * n[0] + (tip[1] - c[2]) * n[1]);
    return { n, s, c };
  };
  const hinged = manifest.doors.filter((d) => d.kind === 'swing' && !d.locked);
  for (const d of want('doors') ? hinged : []) {
    const { n, s, c } = doorSide(d);
    // approach from the side the leaf does NOT swing toward, so it opens away
    const from = [c[0] - n[0] * s * 1.6, c[2] - n[1] * s * 1.6];
    const to = [c[0] + n[0] * s * 1.6, c[2] + n[1] * s * 1.6];
    await teleport(from[0], c[1], from[1], c[0], c[2]);
    await frames(30);
    const st = (await G(() => window.__game.doors())).find((x) => x.id === d.id);
    const opensAway = d.swing === 'double' || st.sign === 1;
    const p = await walkTo(to[0], to[1]);
    const ok1 = Math.hypot(p.x - to[0], p.z - to[1]) < 0.6;
    const p2 = await walkTo(from[0], from[1]);
    const ok2 = Math.hypot(p2.x - from[0], p2.z - from[1]) < 0.6;
    report(`door ${d.id} (${d.swing}) opens the right way and is walkable both ways`, opensAway && ok1 && ok2,
      `t=${st.t} sign=${st.sign}${ok1 ? '' : ' stuck going in'}${ok2 ? '' : ' stuck coming back'}`);
  }
  // a leaf meets someone standing in its sweep: it stops instead of passing through them
  if (want('doors') || want('block')) {
    const d = hinged.find((x) => x.id === 'r102');
    const l = d.leaves[0];
    const a = l.open * 0.55;
    const tx = l.dir[0] * Math.cos(a) + l.dir[1] * Math.sin(a);
    const tz = -l.dir[0] * Math.sin(a) + l.dir[1] * Math.cos(a);
    const px = l.hinge[0] + tx * l.width * 0.7;
    const pz = l.hinge[2] + tz * l.width * 0.7;
    // standing in the sweep with their back to the door (waiting, talking...)
    await teleport(px, d.center[1], pz, 2 * px - d.center[0], 2 * pz - d.center[2]);
    await frames(20);
    const idle = (await G(() => window.__game.doors())).find((x) => x.id === d.id);
    report('door does not swing open into someone standing in its sweep, back to it', idle.t === 0, `t=${idle.t}`);
    // now step toward the doorway: the door opens, and its leaf meets the player and stops
    await G(([yaw]) => {
      window.__game.orbit(yaw, 0.12);
      window.__game.setMove(0, 1, false);
    }, [Math.atan2(d.center[0] - px, d.center[2] - pz) + Math.PI]);
    // sample the door every frame while the player steps in: the leaf must stop part-way on them
    const trace = [];
    for (let i = 0; i < 30; i++) {
      if (i === 3) await G(() => window.__game.setMove(0, 0, false)); // a short step only
      await frames(1);
      const st = (await G(() => window.__game.doors())).find((x) => x.id === d.id);
      const p = await player();
      // distance from the player's centre to the leaf at its current angle
      const ang = l.open * (st.sign ?? 1) * st.t * st.t * (3 - 2 * st.t); // same easing as Doors.leafAngle
      const ex = l.dir[0] * Math.cos(ang) + l.dir[1] * Math.sin(ang);
      const ez = -l.dir[0] * Math.sin(ang) + l.dir[1] * Math.cos(ang);
      const u = Math.max(0, Math.min(l.width, (p.x - l.hinge[0]) * ex + (p.z - l.hinge[2]) * ez));
      const gap = Math.hypot(p.x - l.hinge[0] - ex * u, p.z - l.hinge[2] - ez * u);
      trace.push({ t: +st.t.toFixed(2), b: st.blocked, h: +Math.hypot(p.x - l.hinge[0], p.z - l.hinge[2]).toFixed(2), gap: +gap.toFixed(2) });
    }
    await shot('door_blocked_by_player');
    // the leaf either stops on the person or pushes them aside; it never passes through them
    const stopped = trace.find((x) => x.b && x.t > 0.05 && x.t < 0.9);
    const minGap = Math.min(...trace.map((x) => x.gap));
    report('door leaf never passes through a person in its sweep (stops or pushes them aside)', !!stopped || minGap > 0.25,
      (stopped ? `stopped at t=${stopped.t}; ` : 'pushed aside; ') + `closest leaf-to-body-centre ${minGap.toFixed(2)} m, ` +
      `player ${trace[0].h} -> ${trace[trace.length - 1].h} m from the hinge`);
  }

  // ---------------------------------------------------------------- camera through narrow doorways
  const insideSolid = (x, y, z) => solids.some((b) => x > b.min[0] + 0.03 && x < b.max[0] - 0.03 && y > b.min[1] + 0.03 &&
    y < b.max[1] - 0.03 && z > b.min[2] + 0.03 && z < b.max[2] - 0.03);
  for (const id of !want('camera') ? [] : ['r101', 'r102', 'r103', 'hk', 'stair_1', 'office', 'security', 'stair_g', 'staff', 'reception']) {
    const d = manifest.doors.find((x) => x.id === id);
    if (!d) continue;
    const { n, s, c } = doorSide(d);
    console.log(`  … camera ${id} (${new Date().toISOString().slice(11, 19)})`);
    // 1.3 m back: the first-floor corridor is only 1.8 m wide
    const from = [c[0] - n[0] * s * 1.3, c[2] - n[1] * s * 1.3];
    const to = [c[0] + n[0] * s * 1.8, c[2] + n[1] * s * 1.8];
    await teleport(from[0], c[1], from[1], c[0], c[2]);
    await frames(20);
    let minBoom = 9;
    let inside = 0;
    let faded = 0;
    let samples = 0;
    let shotTaken = false;
    await walkTo(to[0], to[1], {
      sample: async () => {
        const cam = await G(() => window.__game.camera());
        const p = await player();
        const along = (p.x - c[0]) * n[0] + (p.z - c[2]) * n[1];
        if (Math.abs(along) > 1.0) return; // judge the passage through the doorway itself
        samples++;
        minBoom = Math.min(minBoom, cam.boom);
        if (insideSolid(cam.x, cam.y, cam.z)) inside++;
        if (cam.closeness > 0.5) faded++;
        if (!shotTaken && Math.abs(along) < 0.35) {
          shotTaken = true;
          await shot(`doorway_${id}`);
        }
      },
    });
    report(`camera through doorway ${id}: never inside a wall, view kept`, samples > 0 && inside === 0 && minBoom > 0.45 && faded <= 2,
      `min boom ${minBoom.toFixed(2)} m, in-wall ${inside}/${samples}, player faded ${faded}/${samples}`);
  }

  // ---------------------------------------------------------------- NPCs and audio
  if (want('npcs')) {
    await teleport(0, 0, 2, 0, 0);
    const before = await G(() => window.__game.npcs());
    await frames(250);
    const after = await G(() => window.__game.npcs());
    const routed = new Set(manifest.npcs.filter((n) => n.behavior?.type === 'route').map((n) => n.id));
    const moved = after.filter((a) => {
      const b = before.find((x) => x.id === a.id);
      return routed.has(a.id) && b && Math.hypot(a.x - b.x, a.z - b.z) > 0.5;
    });
    report('NPCs: population spawned', after.length === manifest.npcs.length, `${after.length}/${manifest.npcs.length}`);
    report('NPCs: routed staff and guests move about', moved.length >= Math.min(6, routed.size),
      `${moved.length}/${routed.size} routed NPCs moved: ${moved.map((m) => m.id).join(', ')}`);
    const au = await G(() => window.__game.audio());
    report('audio: context created on the play gesture, sounds synthesised', au.state !== 'none' && au.buffers > 10,
      JSON.stringify(au));
  }
} catch (e) {
  report('phase 3 run', false, String(e?.message ?? e));
} finally {
  if (logs.length) console.log(logs.slice(0, 20).join('\n'));
  const pass = results.filter((r) => r.ok).length;
  console.log(`\n${pass}/${results.length} checks passed`);
  fs.writeFileSync(path.join(outDir, 'phase3-results.json'), JSON.stringify({ results, logs }, null, 2));
  await browser.close();
  await server.close();
  process.exit(pass === results.length ? 0 : 1);
}
