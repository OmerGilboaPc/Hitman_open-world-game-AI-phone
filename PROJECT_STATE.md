# Project State

_Last updated: 2026-12-11 — end of Milestone 1 (visual vertical slice), awaiting review._

## Summary

A playable, original, third-person slice: the **Grand Lobby of Hotel Aurelian** with baked
path-traced lighting, a realistic suited player character who walks/runs/crouches with
speed-matched animation, a collision-aware third-person camera, five ambient NPCs, touch and
desktop controls, title/pause/settings UI, and quality profiles with adaptive resolution.

## Implemented and verified

Verified by automated runs in headless Chromium (software WebGL / SwiftShader) via
`npm run shots`, plus unit tests. Screenshots in [`docs/screenshots/`](docs/screenshots/).

| Feature | How it was verified |
|---|---|
| Production build with GitHub Pages base path | `BASE_PATH=/Hitman_open-world-game-AI-phone/ npm run build`, served under that sub-path, game loads with no console errors |
| Lobby renders with lightmaps, probe reflections, bloom, tone mapping | screenshots from 7 positions (High profile) and the emulated phone (Mobile profile) |
| Player walk / run / crouch / crouch-walk | scripted input; position and active clip checked (walk ≈1.45 m/s, run ≈3.9 m/s) |
| Keyboard controls + pause | W walked 1.0 m, Shift+W ran 3.0 m, C → `crouch_idle`, Esc → paused, Esc → resumed |
| Touch controls, multitouch | emulated iPhone 14 Pro (landscape) with CDP touch events: left-thumb joystick moved the player 3.3 m (walk anim) while a simultaneous right-thumb drag rotated the camera |
| Collision | unit tests (push-out, step height, ramps, ray casts); in-game the player stops at the centre table and walls |
| Stairs + mezzanine | player placed on mezzanine (y = 4 m) renders and grounds correctly; ramp height logic unit-tested |
| Ambient NPCs | receptionist, desk guest, guard, lounge guest, window guest load and play their idle/talk/phone clips |
| Unit tests | `npm test`: 10/10 pass |

## Implemented, NOT yet verified on real hardware

- **No real iPhone, iPad, Android phone or desktop GPU has been tested.** The build environment
  has no GPU and no Apple devices: all rendering ran on a software rasteriser at ~10 fps, which
  says nothing about real-device frame rates. Real-device performance, Safari-specific behaviour
  (safe areas, address bar, audio unlock later), touch feel and thermal behaviour need your test.
- Desktop pointer-lock mouse look (headless runs used scripted look input).
- Pausing when pointer lock is released by Esc (implemented after the automated run).
- Adaptive resolution tuning (logic runs; thresholds need tuning against a real phone).

## Not implemented yet (by design, later milestones)

- NPC AI: NPCs are static performers — no navigation, schedules, perception or reactions.
- Interactions, inventory items, doors that open, disguises, takedowns, missions, saving progress.
- Audio.
- Other hotel areas: the restaurant, bar, elevator and staff doors are closed façades.
- Character LOD, KTX2/Basis texture compression, occlusion culling.

## Known issues / limitations

- **GPU memory on iPhone is the main risk.** ~150 textures are resident (props at 512², hero
  materials ≤1024², lightmaps 2×2048² + 1024², probe). KTX2 compression is planned for
  Milestone 2 if a real-device test shows memory pressure.
- Lightmap atlas A uses only ~45% of its area (the floor island packing is inefficient).
- The black marble inlay near the entrance reflects the bright exterior and can read blue.
- The camera does not avoid NPCs (it can pass through a person standing behind the player).
- Crouch-walk is an additive approximation (no dedicated clip in the library); it reads well
  from behind but not perfectly from the side.
- Character shadows: one soft key-light shadow (High) + blob shadows; they do not match every
  baked light direction.
- iOS Safari cannot enter page full-screen; use *Add to Home Screen* for a chrome-less view.
- Software-rendered screenshots are slightly softer/noisier than a GPU render will be.

## Numbers (High profile, 1280×720)

Draw calls 100–160, rendered triangles 160k–300k per view, ~45 shader programs, ~17 MB total
download (JS 260 KB gzipped).

## Deployment

- Hosted on GitHub Pages via `.github/workflows/deploy.yml` (runs on every push to `main`):
  https://omergilboapc.github.io/Hitman_open-world-game-AI-phone/
- Pages source must be **GitHub Actions** (Settings → Pages). The first run after the merge of
  PR #1 failed at `configure-pages` because Pages was not enabled yet; the build/test steps
  before it passed.

## Next step

**Review the slice on your iPhone** (see README → Play). Report frame rate (`?stats`), visual
impressions, and control feel. Then Milestone 2 (rest of the hotel) per
[DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md).

## Environment notes for future sessions

- Asset downloads need these hosts allowed: polyhaven.com, api.polyhaven.com, dl.polyhaven.org,
  cdn.polyhaven.com, ambientcg.com, acg-download.struffelproductions.com.
- Sketchfab downloads require an account/API token, so it was not used.
- Full lobby bake: ~24 min on 4 CPU cores (`--samples 64 --lm 2048`); `--quick` takes ~6 min.
