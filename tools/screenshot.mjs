// Automated in-browser verification: boots the game in headless Chromium (software WebGL),
// drives the player/camera through scripted views and saves screenshots.
//
//   node tools/screenshot.mjs [--out docs/screenshots] [--url http://localhost:5173/] [--only name,name]
//
// Starts a Vite dev server itself unless --url is given.
import { createServer } from 'vite';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';

// Playwright is resolved via require() so a globally installed copy (CI image / cloud sandbox)
// works without adding it to package.json.
const { chromium, devices } = createRequire(import.meta.url)('playwright');

const argv = process.argv.slice(2);
const arg = (k, d) => {
  const i = argv.indexOf(k);
  return i >= 0 ? argv[i + 1] : d;
};
const outDir = path.resolve(arg('--out', 'docs/screenshots'));
const only = arg('--only', '')?.split(',').filter(Boolean) ?? [];
fs.mkdirSync(outDir, { recursive: true });

let server = null;
let base = arg('--url', null);
if (!base) {
  server = await createServer({ server: { port: 5173, host: '127.0.0.1' }, logLevel: 'error' });
  await server.listen();
  base = 'http://127.0.0.1:5173/';
}

const browser = await chromium.launch({ args: ['--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
const logs = [];

async function boot(context, query) {
  const page = await context.newPage();
  page.on('console', (m) => logs.push(`[${m.type()}] ${m.text()}`));
  page.on('pageerror', (e) => logs.push(`[pageerror] ${e.message}`));
  await page.goto(base + query, { waitUntil: 'load' });
  await page.waitForFunction(() => window.__game !== undefined || document.querySelector('.error-screen:not(.hidden)'), null, {
    timeout: 300_000,
  });
  const err = await page.evaluate(() => document.querySelector('.error-screen:not(.hidden) .err-msg')?.textContent);
  if (err) throw new Error('Game error: ' + err);
  return page;
}

async function frames(page, n) {
  const start = await page.evaluate(() => window.__game.info().frames);
  await page.waitForFunction((s) => window.__game.info().frames >= s, start + n, { timeout: 300_000 });
}

async function shot(page, name, type = 'jpeg') {
  if (only.length && !only.includes(name)) return;
  const file = path.join(outDir, `${name}.${type === 'jpeg' ? 'jpg' : 'png'}`);
  await page.screenshot({ path: file, type, ...(type === 'jpeg' ? { quality: 88 } : {}) });
  console.log('shot', file);
}

try {
  // ------------------------------------------------------------------ desktop, high profile
  const desk = await browser.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1 });
  let page = await boot(desk, '?capture&quality=high&nofs&stats');
  await frames(page, 4);
  await shot(page, 'title');
  await page.evaluate(() => window.__game.start());
  await frames(page, 4);
  await shot(page, 'spawn_behind');
  console.log(await page.evaluate(() => JSON.stringify(window.__game.info())));
  console.log(await page.evaluate(() => window.__game.stats()));

  const views = [
    // name, player x,y,z,yaw, camera yaw,pitch
    ['reception', [2.5, 0, 1.0, Math.PI], [0.15, 0.1]],
    ['lounge', [-5.5, 0, 6.0, -Math.PI / 2], [Math.PI / 2 - 0.35, 0.16]],
    ['elevators', [8.5, 0, 2.0, Math.PI / 2], [Math.PI / 2 + Math.PI, 0.1]],
    ['stair_up', [-12.9, 0, 3.2, Math.PI], [0.3, 0.25]],
    ['mezzanine', [-9.0, 4, -8.2, Math.PI / 2], [-Math.PI / 2 + 0.5, 0.2]],
    ['entrance_look', [2.5, 0, 0.5, 0], [Math.PI + 0.2, 0.08]],
  ];
  for (const [name, p, v] of views) {
    if (only.length && !only.includes(name)) continue;
    await page.evaluate(([p, v]) => {
      window.__game.teleport(p[0], p[1], p[2], p[3]);
      window.__game.view(v[0], v[1]);
    }, [p, v]);
    await frames(page, 4);
    await shot(page, name);
  }

  // locomotion: walk, run, crouch-walk — check animation state and that the player moves
  const moveTest = async (label, x, y, run, crouch) => {
    await page.evaluate(() => window.__game.teleport(3, 0, -4, 0));
    if (crouch) await page.evaluate(() => window.__game.crouch());
    await page.evaluate(([x, y, r]) => window.__game.setMove(x, y, r), [x, y, run]);
    await frames(page, 30);
    const st = await page.evaluate(() => window.__game.player());
    console.log(label, JSON.stringify(st));
    await shot(page, label);
    await page.evaluate(() => window.__game.setMove(0, 0, false));
    if (crouch) await page.evaluate(() => window.__game.crouch());
    await frames(page, 10);
  };
  // keyboard: W walks, Shift+W runs, C toggles crouch, Escape opens the pause menu
  {
    await page.evaluate(() => window.__game.teleport(3, 0, -4, 0));
    await frames(page, 2);
    const a = await page.evaluate(() => window.__game.player());
    await page.keyboard.down('KeyW');
    await frames(page, 15);
    const b = await page.evaluate(() => window.__game.player());
    await page.keyboard.down('ShiftLeft');
    await frames(page, 15);
    const c = await page.evaluate(() => window.__game.player());
    await page.keyboard.up('ShiftLeft');
    await page.keyboard.up('KeyW');
    await page.keyboard.press('KeyC');
    await frames(page, 15);
    const d = await page.evaluate(() => window.__game.player());
    await page.keyboard.press('KeyC');
    await page.keyboard.press('Escape');
    await frames(page, 3);
    const paused = await page.evaluate(() => window.__game.state());
    await shot(page, 'pause_menu');
    await page.keyboard.press('Escape');
    await frames(page, 3);
    const resumed = await page.evaluate(() => window.__game.state());
    console.log(`keyboard test: W ${(b.z - a.z).toFixed(2)} m (${b.anim}), Shift+W ${(c.z - b.z).toFixed(2)} m (${c.anim}), C -> ${d.anim}, Esc -> ${paused}, Esc -> ${resumed}`);
  }
  await moveTest('walk', 0, 1, false, false);
  await moveTest('run', 0, 1, true, false);
  await moveTest('crouch_walk', 0.0, 1, false, true);
  await page.close();
  await desk.close();

  // ------------------------------------------------------------------ phone landscape, mobile profile
  const phone = await browser.newContext({ ...devices['iPhone 14 Pro landscape'] });
  page = await boot(phone, '?capture&nofs&stats');
  await page.evaluate(() => window.__game.start());
  await frames(page, 4);
  await shot(page, 'mobile_hud');
  console.log('mobile', await page.evaluate(() => JSON.stringify(window.__game.info())));

  // multitouch: left thumb pushes the joystick forward while the right thumb drags to look
  const cdp = await phone.newCDPSession(page);
  const vp = page.viewportSize();
  const L = { x: vp.width * 0.18, y: vp.height * 0.7 };
  const R = { x: vp.width * 0.6, y: vp.height * 0.5 };
  const before = await page.evaluate(() => window.__game.player());
  const touch = (type, pts) => cdp.send('Input.dispatchTouchEvent', {
    type,
    touchPoints: pts.map((p, i) => ({ x: p.x, y: p.y, id: p.id ?? i })),
  });
  await touch('touchStart', [{ ...L, id: 1 }]);
  await touch('touchStart', [{ ...L, id: 1 }, { ...R, id: 2 }]);
  for (let i = 1; i <= 8; i++) {
    await touch('touchMove', [{ x: L.x, y: L.y - i * 8, id: 1 }, { x: R.x + i * 6, y: R.y, id: 2 }]);
    await frames(page, 1);
  }
  await frames(page, 20);
  const during = await page.evaluate(() => window.__game.player());
  await shot(page, 'mobile_touch_move');
  await touch('touchEnd', []);
  await frames(page, 6);
  const moved = Math.hypot(during.x - before.x, during.z - before.z);
  console.log('touch test: moved', moved.toFixed(2), 'm, anim', during.anim, 'yaw', before.yaw.toFixed(2), '->', during.yaw.toFixed(2));
  if (moved < 0.5) console.log('TOUCH TEST FAILED: joystick did not move the player');
  await page.close();
  await phone.close();
} finally {
  fs.writeFileSync(path.join(outDir, 'console.log'), logs.join('\n'));
  const errs = logs.filter((l) => /error/i.test(l));
  if (errs.length) console.log('console errors:\n' + errs.slice(0, 20).join('\n'));
  await browser.close();
  await server?.close();
}
