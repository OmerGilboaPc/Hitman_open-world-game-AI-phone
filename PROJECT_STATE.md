# Project State

_Last updated: 2026-12-20. **Milestone 3 (NPC AI)** is complete on branch
`claude/admiring-mendel-yqzk9g` and awaiting review; it is not merged or deployed. Phase 3 (world
polish) was merged in PR #3 and deployed._

## Milestone 3 — NPC AI (this branch)

What NPCs now do (no perception or stealth: Milestone 4):

- **Navigate** the whole hotel on an offline-baked multi-level grid (`public/assets/hotel/nav.json`,
  25.8k nodes, 9.6 KB, bake 0.1 s: `node tools/bake-nav.mjs`). They use both staircases and
  every unlocked door, and never locked rooms or lifts.
- **Avoid each other and the player** with predictive steering, sliding along walls, waiting at
  doors and repathing when stuck.
- **Follow schedules**:
  - staff walk their rounds, now pathed;
  - nine guests move between the lobby, Bar 31 and The Orangery, claiming free seats (49 seats
    are exported from the Blender build) or standing spots, and talk when they arrive next to
    someone;
  - seats are never double-booked;
  - a game clock starts at 19:30.
- **Animate through a state machine**:
  - walk with speed-matched rate, and hesitate when blocked;
  - sit down and stand up as 0.7 s crossfades with a slide (the CC0 library has no transition
    clips);
  - seated, talk and use-object performances.
- **LOD**:
  - Animation runs at full rate up to 14 m, half rate to 26 m and quarter rate beyond.
  - A meshoptimizer LOD1 for every character is built at load, at 36 % of the triangles:
    136k → 49k over 17 models. It is swapped in beyond 15 m (10 m on mobile).
- The Phase 3 `Ambient.ts` behaviours remain as the fallback: `?ambient`, or if `nav.json` is
  missing.

Verification (headless Chromium + SwiftShader in the cloud container):

| Check | Result |
|---|---|
| `npm test` (vitest) | 74/74 (new: `tests/nav.test.ts` 6, `tests/npcai.test.ts` 12) |
| `node tools/m3-test.mjs` (5 min of AI fast-forwarded) | 10/10. Nobody inside walls or furniture; min distance between walkers 0.61 m; no double-booked seat; all 12 round-walkers keep arriving; 9/9 wanderers changed venue; nobody gave up |
| AI cost | 68 µs per NPC tick, **measured** on the container CPU including Playwright round trips (an upper bound, not a device figure) |
| Phase 3 regression `tools/phase3-test.mjs` | all pass: 29/29 in the first run, which hit my 28-minute timeout under CPU contention before the doorway-camera section; that section, plus NPCs and blocking, reran 16/16 |
| M2 regression `tools/hotel-test.mjs` (production build) | 28/28 navigation checks (every door both ways, all 7 locked doors, service stair both ways, elevator call and ride), then a `--skip-nav` run 4/4 (screenshots, mobile profile, touch zones). Production JS is 945 KB (283 KB gzip), and the meshopt simplifier is a separate 54 KB chunk loaded on demand |
| Real-device performance | **not measured** (needs the user's phone) |

Screenshots: `docs/screenshots/m3/` (restaurant, restaurant arch, bar, lobby after the fast-forward).

# Phase 3 record

## Summary

Phase 3 builds on Milestone 2's 11-zone **Hotel Aurelian** without replacing any system. It
fixes how the character moves and how the world responds, and makes the hotel feel occupied:

- **Crouch** is grounded. The root cause was in the asset optimiser, not the animation.
- **Jump** is added, with gravity and landing. Space on desktop; a Jump button for the right thumb on touch.
- **Doors** hinge on their real pivot and swing the way the architecture says. They are
  physical while moving, wait for and give way to people, and locked doors stay locked.
- The **camera** no longer goes "blind" in narrow doorways.
- **Set dressing** (CC0 Poly Haven props) gives every area its own identity.
- **48 ambient NPCs** (M2 had 26) have lightweight behaviours: routes through doors, idle
  variety, seated guests and conversations. There is no perception or AI.
- **Procedural audio**: room tone, distant conversation, kitchen and bar sounds, footsteps per
  floor, doors and the lift bell. It is synthesised in the browser at the play gesture, and
  nothing is downloaded.

Out of scope, as requested: vision, suspicion, detection, investigation, body discovery,
missions.

## What changed and why

### Crouching ("sitting in mid-air")
The cause was in the asset optimiser. `tools/optimize-assets.mjs` stripped root-motion tracks
by bone name and also matched `Bip01 Pelvis`. That deleted the pelvis translation track of
every clip, so crouch and sit poses kept the standing hip height and the legs folded in the
air. The optimiser now keeps the pelvis track. Every character was re-optimised.

On top of that:
- crouch enter and exit transitions;
- a crouch-walk derived from the crouch pose with the feet locked to the floor (no sliding);
- the capsule and camera pivot lower with the pose, not the model.

Measured: crouch-idle soles 8 mm below the floor (standing: 5 mm above). Over a crouch-walk
cycle, the lowest sole is within 2.4 cm of the floor. Screenshots from four angles are in
`docs/screenshots/p3/crouch_*.jpg`.

### Jumping
- Gravity 20 m/s², take-off 4.3 m/s, measured apex 0.35–0.46 m.
- Animation: a brief take-off crouch, then air, fall and land phases.
- One jump per ground contact (no double jump).
- Head bumps on ceilings. Landing on floors, stairs and low furniture.
- Jumping while crouched stands up first.
- Not available while travelling in an elevator.
- Desktop: Space. Touch: a Jump button directly above Run on the right thumb. Moving and
  looking at the same time still work.

### Doors
- **Pivots.** The level build now puts each leaf's pivot on its hinge line, on the swing-side
  face, 15 mm inside the wall. A 90° rotation lays the leaf against the jamb without cutting
  the frame.
- **Swing direction:**
  - single doors swing one way: guest rooms into the room; bar and Orangery doors into those rooms;
  - staff doors into the corridor;
  - kitchen café doors are double-acting.
- **Timing.** 0.85 s to open, 1.15 s to close.
- **People in the sweep.** Leaves are collision slabs while open and while moving. A leaf
  pushes a person aside or stops; it never passes through them.
- **When doors open.** A closed door no longer swings open into someone walking past it or
  waiting beside it with their back to it. It opens early for someone heading into it or
  facing it.
- **Waiting for a pulled door.** The player waits at the edge of the sweep (≤ 0.85 s) instead
  of being shoved past the jamb.
- **Locked doors are unchanged.** Store, cold room, rooms 104/105 and the bathrooms all
  still block and show their prompt.
- **Checks.** The build and `tests/level.test.ts` check every leaf's sweep against walls and
  furniture; during the build, one plant was in a sweep and was moved.

### Camera in guest rooms ("walking blind")
The cause: the over-the-shoulder offset (0.42 m) was applied to the boom's origin. In a 1 m
doorway that origin was inside the jamb, so the boom collapsed onto the character's head until
the player was well inside the room.

Now:
- the shoulder offset is itself collision-cast from the body centre;
- the boom is a five-ray bundle;
- open leaves block the camera;
- when a jamb blocks the shoulder view, the camera slides toward a centred boom.

Result: in all 10 narrow doorways tested, the camera never enters a wall and never needs to
fade the player out (detail below).

### Environment
- **Props.** Placed by `tools/blender/hotel/dressing.py`, each one ray-cast onto the surface
  below it. Every area has its own items:
  - lobby (reception and writing desk): clipboard, magnifying glass, stapler, encyclopaedias,
    radio, luggage, brass vase, picture frame;
  - Orangery (sideboard and waiter station): jugs, bread basket, croissants, cakes, bowls;
  - Bar 31: chess set, cigarette case, lighter, brass vase, bowls;
  - kitchen: cutting boards, spoons, pots, a jug, boxes, rubbish bags;
  - staff areas (office, security, store): files, notepads, spectacles, a wall telephone and
    clock, a radio, cleaning things;
  - guest rooms: alarm clocks, spectacles, a pocket watch, books, picture frames, a carved
    elephant, a vase, a suitcase;
  - housekeeping: broom, dustpan, bleach, linen bags.
- **Period fixes.** Anachronisms were replaced: a laptop became a clipboard; a television
  became a period radio.
- **Lighting.** Five sconces were added along the first-floor corridor.
- **Bake.** The level was rebuilt and fully re-baked (Cycles lightmaps, 69 min on 4 CPU
  cores).

### NPCs
**48 NPCs** (M2 had 26). By area:

| Area | NPCs |
|---|---|
| Orangery | 14 |
| Lobby | 11 |
| Bar 31 | 8 |
| Kitchen | 5 |
| Staff areas | 5 |
| First floor | 4 |
| Housekeeping | 1 |

Each has a reason to be where they are:
- staff on duty;
- 12 walkers on routes:
  - waiters to the kitchen pass and back;
  - a guard patrolling the lobby and one patrolling the staff corridor;
  - the porter and the manager;
  - the bar waiter;
  - chefs on the line;
  - housekeeping knocking on doors;
  - a guest going to Room 102;
- guests seated, talking in pairs, queuing at the desk, or at the window.

Behaviours are lightweight and authored in the level build:
- walkers open only their own door and wait for it;
- they turn smoothly and pause if the player blocks their path;
- idle NPCs vary their idle clips.

For cost:
- NPCs beyond a draw distance (High 60 m, Mobile 30 m) are not drawn;
- NPCs in unseen zones are updated at 4 Hz.

### Audio
- **Synthesis.** All WebAudio, synthesised on the play gesture. Effects take ~80–100 ms;
  then one ambience bed per main-thread task, current area first.
- **Beds and one-shots.** Each zone has its own bed. One-shots (cutlery, glasses, pans,
  doors, lift bell) are positioned in the room.
- **Footsteps** follow the floor surface: marble, carpet, wood or tile.
- **Pause and mute.** Pausing fades the sound to silence. `?mute` disables audio.

## Verification

All checks ran in headless Chromium on a software rasteriser (SwiftShader), plus unit tests.
"Pass" means the behaviour was checked in this environment, **not on your devices**.

| Check | How | Result |
|---|---|---|
| Unit tests | `npm test` | **56/56 pass**, including: door hinge and swing side, leaf vs person, waiting for a pulled door, door-opening intent, collider switching, double-acting doors, and level manifest checks (leaf sweeps clear of walls and furniture, NPC routes on walkable floor and clear of colliders and standing NPCs, standing NPCs not inside furniture) |
| Typecheck + production build | `BASE_PATH=/Hitman_open-world-game-AI-phone/ npm run build` | builds (JS 922 KB, 275 KB gzipped) |
| M2 hotel regression, production build | `tools/hotel-test.mjs` against `vite preview` under the Pages sub-path | **31/31 pass**: 11/11 zones in 74.2 s, 48/48 NPCs, 15/15 unlocked doors walkable both ways, 7/7 locked doors block and show their prompt, service stair up and down, elevator call, ride and walk-out, Mobile profile, touch zones unobstructed |
| Phase 3 checks | `tools/phase3-test.mjs` (dev server) | **36/36 pass**: jump (takes off, lands at y 0.000, apex 0.345 m, a second press mid-air ignored), crouch grounded (soles 8 mm below the floor; crouch-walk worst 2.4 cm), jump while crouched stands up, all 15 hinged doors open their authored way and are walkable both ways, a door stays shut for someone standing in its sweep with their back to it, a leaf never passes through a person (stopped at t=0.29 while the player stepped back), camera through 10 narrow doorways (never inside a wall, never faded, nearest 0.72 m in the 1.8 m corridors, 3.10 m elsewhere), 48/48 NPCs and 12/12 walkers moving, audio context running with 12 effects and 6 beds synthesised; no console errors |
| M1 regression + iPhone emulation | `npm run shots` against the production build | **pass**: W 1.03 m walk, Shift+W 2.97 m run, C → crouch, Esc pause and resume; emulated iPhone 14 Pro: the joystick moved the player 3.13 m while a second finger turned the camera (yaw 3.14 → 2.54); Jump button above Run, clear of the other controls (`docs/screenshots/p3/m1-regression/mobile_hud.jpg`) |

## Screenshots

- [`docs/screenshots/p3/`](docs/screenshots/p3/): jump, crouch from four angles, crouch-walk, door leaf
  against the player, the camera in 10 narrow doorways
- [`docs/screenshots/p3/hotel/`](docs/screenshots/p3/hotel/): gameplay and still views of every area
  with the new props and NPCs, navigation, Mobile HUD
- [`docs/screenshots/p3/m1-regression/`](docs/screenshots/p3/m1-regression/): the M1 lobby views,
  walk, run, crouch-walk, pause menu, the touch HUD

## Performance

**No real device was available, so real-device frame rates are unmeasured.** The fps in the
screenshots is the software rasteriser (~10 fps) and means nothing for your iPhone. Please
check with `?stats` (it shows FPS, draw calls and triangles).

Measured in the test (draw calls / rendered triangles per view; full list in
[`docs/screenshots/p3/hotel/view-stats.txt`](docs/screenshots/p3/hotel/view-stats.txt)):

| View | High, 1280×720 (M2 → Phase 3) |
|---|---|
| Lobby, gameplay camera | 227 / 412k → **328 / 657k** |
| Orangery among the tables (heaviest) | 320 / 709k → **445 / 992k** |
| Bar 31 | 113 / 202k → 155 / 288k |
| Kitchen | 90 / 128k → 112 / 187k |
| Staff corridor | 157 / 186k → 180 / 218k |
| First-floor corridor | 94 / 89k → 106 / 110k |
| Suite 103 | 69 / 84k → 77 / 94k |
| Lobby, **Mobile** profile (844×390, emulated iPhone 14 Pro, res ×0.75) | 188 / 304k → **239 / 419k** |

The extra props and 22 more NPCs cost roughly 30–40 % more draw calls and triangles in the
busy rooms. M2 ran at ~60 FPS on your iPhone and the target is a stable 30. My **estimate** is
that the Mobile profile stays above 30, but that is not measured. If it does not:

1. Lower the Mobile NPC draw distance (30 m → 20 m).
2. Draw the restaurant's table dressing only on High.
3. Merge the static props per zone into one draw.

| Size | M2 → Phase 3 |
|---|---|
| Hotel level (glTF, lightmaps, probes, textures) | 31.2 MB → 35.7 MB |
| Characters (17 models + animation libraries) | 12.9 MB → 22.4 MB |
| JS | 891 KB → 922 KB (275 KB gzipped) |

## Known issues / limitations

- **Real-device performance and memory are unverified** (see above). Download size grew by
  ~14 MB, mostly the four new character models.
- **NPC crossings.** Walkers do not steer around each other. Routes are authored not to cross
  standing people, but two walkers can meet head-on in rare cases (crowd steering is
  Milestone 3).
- **Seated NPCs** are placed by hand. Small chair offsets can show at some angles.
- **Pull-side doors.** Someone standing inside a leaf's sweep who then heads into the door is
  met by the leaf. It stops on them and they step back at 1 m/s, or, if they are mid-stride,
  it nudges them aside. It never passes through them. From outside the sweep, the player
  simply waits for the door.
- **Corridor camera.** The first-floor corridor is 1.8 m wide, so walking into a guest room
  the camera sits 0.7 m behind the player instead of 3.1 m. This is a clear view, not a
  blind one, but it is close.
- **Audio** is synthesised. It is subtle by design but less rich than recordings would be.
  Recorded foley is planned for Milestone 7.
- **Zones never unload**, and the iOS GPU memory estimate (~270 MB with everything loaded)
  is still the main risk, as in M2.
- M1/M2 limitations still apply:
  - the camera can pass through NPCs;
  - elevator rides are a fade and teleport;
  - iOS Safari goes full-screen only via *Add to Home Screen*.

## How to review

1. Check out `claude/admiring-mendel-yqzk9g`, then `npm ci` and `npm run dev`. Open
   http://localhost:5173/?stats, or the LAN URL on your phone in landscape.
2. **Crouch** (C / Crouch button): orbit the camera around the crouched player and walk.
   **Jump** (Space / Jump button): try it on low furniture and with a ceiling overhead.
3. **Doors:**
   - First floor: walk into rooms 101–103 from the corridor and back. The doors open into
     the rooms and the camera stays usable.
   - Staff corridor: stand by the stair door with your back to the *Staff only* door. It
     stays closed.
   - Kitchen: push the café doors from both sides.
4. **NPCs:** watch the waiters go through the kitchen door, the lobby guard's patrol, and
   housekeeping knocking upstairs.
5. **Audio:** headphones help. The lobby, bar, restaurant and kitchen each have their own bed.
6. Compare `?quality=mobile` and `?quality=high` and read the `?stats` overlay.
7. Automated checks: `npm test`, `npm run test:hotel`, `node tools/phase3-test.mjs`,
   `npm run shots`. `node tools/door-trace.mjs` traces door walks step by step.

## Deployment

Not deployed. Milestone 2 is live on GitHub Pages (main). Phase 3 is on
`claude/admiring-mendel-yqzk9g` until you approve a merge.

## Environment notes for future sessions

- Asset downloads need: polyhaven.com, api.polyhaven.com, dl.polyhaven.org, cdn.polyhaven.com,
  ambientcg.com, acg-download.struffelproductions.com.
- **Level build steps:**
  - Full build (`tools/blender/build_hotel.py`): 69 min on 4 CPU cores in Phase 3, with more
    props than M2.
  - `--quick --no-bake --no-probe` (~2 min) validates layout, door sweeps and NPC routes, and
    writes to `build/hotel` only.
  - After a full build, run `post_hotel.py` (~2 min), then `npm run assets:optimize` (~2 min).
- **Headless test runs are slow** (SwiftShader):
  - `phase3-test.mjs` ~35 min (`ONLY=jump,crouch,doors,block,camera,npcs` runs a subset);
  - `hotel-test.mjs` ~45 min.
  Do not edit `src/` while a dev-server test is running: Vite hot-reloads and the run fails.
