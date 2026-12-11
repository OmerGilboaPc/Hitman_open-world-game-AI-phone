# Aurelian — A Contract in the Grand Hotel

An original third-person stealth game for mobile browsers (iPhone Safari first, landscape) and
desktop, built with Three.js + TypeScript + Vite and hosted as a static site on GitHub Pages.

**Status: Milestone 1 — visual vertical slice** (the Grand Lobby, player movement, camera, touch
controls). See [PROJECT_STATE.md](PROJECT_STATE.md) for exactly what works and what does not yet.

![Lobby](docs/screenshots/reception.jpg)

## Play

- Live build (after GitHub Pages is enabled and `main` is deployed):
  https://omergilboapc.github.io/Hitman_open-world-game-AI-phone/
- Phone: open the link in Safari, rotate to landscape. Optional: Share → *Add to Home Screen*
  for a full-screen app-like experience (iOS Safari does not allow page full-screen otherwise).

| | Touch | Desktop |
|---|---|---|
| Move | left thumb (floating joystick) | WASD / arrows |
| Look | right thumb drag | mouse (click to capture) |
| Run | Run button, or double-tap the joystick to lock | Shift (Caps Lock toggles) |
| Crouch | Crouch button | C |
| Interact | contextual button (no interactables yet) | E |
| Pause | ‖ button | Esc / P |

URL options: `?quality=high|mobile`, `?stats` (performance overlay), `?autostart`, `?touch`
(force touch UI on desktop).

## Develop

```bash
npm ci
npm run dev          # http://localhost:5173
npm test             # unit tests (vitest)
npm run build        # type-check + production build into dist/
npm run shots        # boots the game in headless Chromium, drives it, saves docs/screenshots/
```

The game assets in `public/assets/` are committed, so the above is all you need to run it.

### Rebuilding assets (optional, slow)

The level and characters are produced by scripted Blender builds — nothing is hand-placed in a
binary file. Requirements: Python 3.13 with the `bpy` wheel (Blender as a module), `numpy`,
`Pillow`, ImageMagick, and Node 22.

```bash
python tools/fetch_assets.py                     # download CC0 assets + licence metadata to asset-src/
python tools/blender/build_lobby.py --samples 64 --lm 2048 --preview --save-blend   # ~25 min, 4 cores
python tools/blender/post_lobby.py               # denoise/encode lightmaps, light grid, backdrop
python tools/blender/build_characters.py --rocketbox <Microsoft-Rocketbox checkout> --out build/characters
npm run assets:optimize                          # build/ -> public/assets/ (meshopt, WebP)
```

## Documentation

- [PROJECT_STATE.md](PROJECT_STATE.md) — current state, test results, known limitations
- [GAME_DESIGN.md](GAME_DESIGN.md) — pillars, setting, mechanics
- [TECHNICAL_ARCHITECTURE.md](TECHNICAL_ARCHITECTURE.md) — engine, rendering, pipeline
- [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) — milestones
- [ASSET_CREDITS.md](ASSET_CREDITS.md) — every third-party asset and its licence

## Legal

Original game. Not affiliated with, and contains no material from, any existing game franchise.
Third-party assets are CC0 (Poly Haven, ambientCG) or MIT (Microsoft Rocketbox); see
[ASSET_CREDITS.md](ASSET_CREDITS.md).
