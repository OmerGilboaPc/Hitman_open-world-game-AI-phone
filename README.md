# Aurelian — A Contract in the Grand Hotel

An original third-person stealth game for mobile browsers (iPhone Safari first, landscape) and
desktop, built with Three.js + TypeScript + Vite and hosted as a static site on GitHub Pages.

**Status: Milestone 2 — the hotel** (Grand Lobby, *The Orangery* restaurant, *Bar 31*, kitchen,
staff corridor with back office and security room, service stair, first floor with guest rooms,
a suite and housekeeping, three working elevators, automatic and locked doors, 26 ambient NPCs).
See [PROJECT_STATE.md](PROJECT_STATE.md) for exactly what works and what does not yet.

![Lobby](docs/screenshots/reception.jpg)
![The Orangery](docs/screenshots/m2/still_rest_arch.jpg)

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
| Interact (call / ride elevator, locked doors) | contextual button (appears when available) | E |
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
npm run test:hotel   # walks every door, the service stair and an elevator; screenshots to docs/screenshots/m2/
```

The game assets in `public/assets/` are committed, so the above is all you need to run it.

### Rebuilding assets (optional, slow)

The level and characters are produced by scripted Blender builds — nothing is hand-placed in a
binary file. Requirements: Python 3.13 with the `bpy` wheel (Blender as a module), `numpy`,
`Pillow`, ImageMagick, and Node 22.

```bash
python tools/fetch_assets.py                     # download CC0 assets + licence metadata to asset-src/
python tools/blender/build_hotel.py              # whole hotel: build, bake, probes, export (hours on 4 cores; --quick ~20 min)
python tools/blender/post_hotel.py               # denoise/encode lightmaps, backdrop
python tools/blender/build_characters.py --rocketbox <Microsoft-Rocketbox checkout> --out build/characters
npm run assets:optimize                          # build/ -> public/assets/hotel + characters (meshopt, WebP)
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
