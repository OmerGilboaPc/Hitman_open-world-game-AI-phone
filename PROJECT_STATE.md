# Project State

_Last updated: 2026-12-13 — end of Milestone 2 (full hotel expansion), awaiting review._

## Summary

Milestone 1's Grand Lobby (reviewed by you on an iPhone at ~60 FPS in both profiles) is now the
centre of a connected, walkable **Hotel Aurelian**. There are 11 zones on two floors, joined by
working doors, a service stair, the grand stair/mezzanine and three elevators. Everything is
baked offline in one Blender/Cycles scene. Zones stream in behind play and are portal-culled at
runtime. Player controller, camera, touch/desktop controls, menus, quality profiles and the
performance overlay are unchanged from M1. No NPC AI, missions, disguises or stealth systems are
included, by design.

### Areas and how they connect

```
                        FIRST FLOOR (y = 4 m)
  [Room 101]  [Room 102]  [Suite 103 living|bed]   [104 🔒] [Housekeeping] [stair] [105 🔒]
      |           |              |                              |            |
  ====================== first-floor corridor =================================== elevator hall
      |  (mezzanine door)                                         (stair_1 door)    | 3 cars
                                                                                    |
                        GROUND FLOOR (y = 0)                                        |
  [Back office] [Security] [Store 🔒] [Service stair] ......... [Kitchen] [cold room 🔒]
      |            |                       |                        |   \
  ======================= staff corridor ============================   \ swing door
      |  STAFF ONLY door + concealed door behind reception               \
  [Bar 31] ==double doors== [ GRAND LOBBY ] ==glass doors== [Orangery foyer] -- arch -- [Orangery dining]
                                    | elevator bank (3 cars) ─────────────────────────────────────┘
```

- **Lobby → The Orangery**: glass double doors in the east wall → foyer → arch → dining room →
  kitchen swing door.
- **Lobby → Bar 31**: double doors in the west wall.
- **Lobby → staff corridor**: *Staff only* door and the concealed walnut door behind reception.
  The corridor leads to the back office, the security room, the (locked) store, the service stair
  and the kitchen.
- **Up**: grand stair → mezzanine → door → first-floor corridor; or service stair; or elevators.
  The first floor has rooms 101 (king) and 102 (twin), Suite 103 (living room + bedroom),
  housekeeping, and the elevator hall. Rooms 104/105 and the bathrooms are locked.

## Implemented and verified

Verified with automated runs in headless Chromium on a software rasteriser (SwiftShader), plus
unit tests. "Verified" here means the behaviour was checked in this environment, **not on your
devices**.

| Feature | How it was verified | Result |
|---|---|---|
| Unit tests | `npm test` (zones, portal BFS, ceilings, door swing direction, door open/close/lock/never-close-on-player, collider enable flags, elevator call + ride, M1 collision tests) | **29/29 pass** |
| Production build, GitHub Pages sub-path | `BASE_PATH=/Hitman_open-world-game-AI-phone/ npm run build`, served by `vite preview` under that sub-path; hotel test run against it | builds; loads; no console errors (only pre-existing three.js / SwiftShader warnings) |
| All zones stream in | `tools/hotel-test.mjs` | **pass**: 11/11 zones streamed in 47.2 s (software renderer) |
| All NPCs spawn | same | **pass**: 26/26 |
| Every unlocked door, both directions | the test walks the player through each door from 1.5 m on one side to 1.5 m on the other and back, steering with the real input path | **pass**: 15/15 doors, both directions |
| Locked doors block + show a prompt | walks into each locked door from its walkable side, checks the player stays on that side and the *Locked* prompt appears | **pass**: 7/7 (store, cold room, rooms 104/105, three bathrooms) |
| Service stair | walks from the ground-floor staff corridor through the stair door, up both flights, through the first-floor door into the corridor, and back down | **pass**: up (ends y 4.00, first-floor corridor) and down (ends y 0.01) |
| Elevator | at the lobby landing: E → car arrives, doors open; walk in; E → doors close, fade, ride; doors open on the first floor; walk out into the corridor | **pass**: call, ride (y 4.00), walk-out into the corridor |
| Mobile profile | emulated iPhone 14 Pro landscape (touch UI, Mobile profile): all zones load, HUD + touch controls render | **pass**: all zones, 27 actors (26 NPCs + player), res ×0.75 |
| M1 regression (lobby views, keyboard W/Shift/C/Esc, touch joystick + simultaneous look) | `npm run shots` against the production build | **pass**: W 1.03 m walk, Shift+W 2.97 m run, C → crouch, Esc → pause/resume; touch joystick moved 3.10 m while the second finger turned the camera (yaw 3.14 → 2.54) |
| Touch input not blocked by overlays | added to `hotel-test.mjs` after the M1 touch regression caught a bug (the new elevator fade layer sat above the thumb zones and swallowed every touch; fixed in `style.css`) | **pass** |
| Screenshots | 8 gameplay views + 20 still views + navigation shots in [`docs/screenshots/m2/`](docs/screenshots/m2/) | taken |

The full 30-check hotel run was made on the production build just before the one-line CSS fix for
the touch bug; after the fix, the M1 regression and a short hotel run (zones, NPCs, mobile, touch
zones: 4/4) were repeated on the rebuilt production build.

## Implemented, NOT verified on real hardware

- **No real iPhone, Android or desktop GPU was available.** All rendering here ran on a software
  rasteriser at ~10 fps, which says nothing about real frame rates. **60 FPS on iPhone has not
  been verified for Milestone 2.** It needs your test (`?stats` shows FPS/draws/triangles).
- Memory on iOS with all zones resident (see numbers below): plausible but unmeasured.
- Touch feel of the contextual *Interact* button for elevators.

## Numbers (measured in the software-rendered test, 1280×720 High / 844×390 Mobile)

Per-view draw calls and rendered triangles are recorded in
[`docs/screenshots/m2/view-stats.txt`](docs/screenshots/m2/view-stats.txt). Typical values:

| View (High profile, 1280×720) | Draw calls | Triangles |
|---|---|---|
| Lobby (gameplay camera) | 227 | 412k |
| Restaurant, among the tables (worst gameplay view) | 320 | 709k |
| Restaurant arch | 152 | 318k |
| Bar 31 | 113 | 202k |
| Kitchen | 90 | 128k |
| Staff corridor | 157 | 186k |
| First-floor corridor | 94 | 89k |
| Suite 103 | 69 | 84k |
| Worst free-camera still (restaurant south-east) | 294 | 664k |
| Lobby, Mobile profile (844×390, emulated iPhone 14 Pro) | 188 | 304k |

The 10 fps shown in the overlay is the software rasteriser, not a frame-rate measurement.
For comparison, M1 measured 100–160 draw calls and 160k–300k triangles per view on the same
setup. M2 is heavier: the lobby view now also draws the Orangery through the glass doors plus more
NPCs, and the restaurant tables view (320 draws / 709k triangles on High) is the heaviest. The
Mobile profile brings the lobby back to 188 / 304k. **Whether this holds 60 FPS on your iPhone is
untested**; if it does not, the first levers are culling the restaurant from the lobby beyond a
distance and lowering the restaurant's table-setting detail.

| | Size |
|---|---|
| Hotel level (11 zone glTFs + bins, 22 lightmaps, 11 probes, 293 shared WebP textures, backdrop) | 32.7 MB |
| Characters (13 models + 2 animation libraries) | 13 MB |
| JS | 891 KB (264 KB gzipped) |
| Downloaded **before play** (lobby + elevators zones, their textures, backdrop, player + lobby NPCs) | ~19 MB (M1 total was ~17 MB) |
| GPU textures, all zones resident (estimate, RGBA8 + mips) | ~209 MB textures + 61 MB lightmaps |

Asset budget changes versus M1: architectural detail maps (normal/roughness) halved, prop
normal/ARM maps at 256², small table-top items at 256², each texture shared between zones.

## Not implemented (by design, later milestones)

- NPC AI (navigation, schedules, perception): NPCs are static performers.
- Disguises, permissions, stealth, interactions with items, missions, saving, audio.
- Rooftop terrace (deferred: it would only add map size without new gameplay value yet).

## Known issues / limitations

- **iOS GPU memory is the main risk.** With all 11 zones loaded, the textures and lightmaps come
  to ~270 MB (estimate). If Safari reloads the page or stutters while walking far into the hotel,
  the next steps are KTX2/Basis textures or unloading far zones. Both are planned, not done.
- Zones never unload once streamed (simple and hitch-free, but memory grows to the full hotel).
- Light levels differ between zones by design (bright kitchen/staff areas, warm and darker bar and
  guest floor). The first-floor corridor and guest rooms may still read dark on some screens;
  the build's light values are easy to raise.
- Seated NPCs (diners, bar guest, CCTV officer) are placed by hand: small chair/table offsets can
  show at certain angles.
- The glass doors' frames and the door leaves use the probe for lighting, not the bake, so they
  can look slightly flatter than the walls around them.
- Elevator rides are a fade + teleport (no visible car movement), by design for this milestone.
- Locked doors are scenery (rooms 104/105, bathrooms, store, cold room): there are no keys yet.
- M1 limitations still apply (camera can pass through NPCs; crouch-walk is additive; iOS Safari
  cannot go full-screen except via *Add to Home Screen*).
- Software-rendered screenshots are softer and noisier than a GPU render.

## How to review

1. Check out branch `claude/nifty-johnson-fupo1k`, `npm ci`, `npm run dev`, open
   http://localhost:5173/?stats (desktop) or the LAN URL on your phone (landscape).
2. From the spawn: east glass doors → the Orangery → kitchen door at the far end of the dining room.
   West doors → Bar 31. North *Staff only* door → corridor → security room, office, kitchen, stair.
3. Elevators (lobby east wall): walk up to a landing, press **E** / *Call elevator*, step in, press
   **E** / *Go to First floor*.
4. On the first floor: rooms 101, 102, Suite 103, housekeeping; stair door back down.
5. Compare `?quality=mobile` and `?quality=high`; watch the `?stats` overlay (FPS, draws, tris).
6. Automated checks: `npm test`, `npm run test:hotel`, `npm run shots`.

## Deployment

GitHub Pages via `.github/workflows/deploy.yml` (on push to `main`). Milestone 2 was merged into
`main` (PR #2) and deployed on 2026-12-13: https://omergilboapc.github.io/Hitman_open-world-game-AI-phone/
A smoke test against the live site passed (all 11 zones stream in, 26/26 NPCs, Mobile profile loads,
touch zones unobstructed).

## Environment notes for future sessions

- Asset downloads need: polyhaven.com, api.polyhaven.com, dl.polyhaven.org, cdn.polyhaven.com,
  ambientcg.com, acg-download.struffelproductions.com.
- Full hotel build (`tools/blender/build_hotel.py`, lobby 64 spp at 2048²/1024², others 32 spp at
  ~450 texels/m²): **42 min** on 4 CPU cores; `--quick` ~20 min. Then `post_hotel.py` (~2 min) and
  `npm run assets:optimize` (~2 min).
- Prepared textures are cached in `build/texcache/{quick,full}`. Delete the folder after
  changing a material's preparation.
