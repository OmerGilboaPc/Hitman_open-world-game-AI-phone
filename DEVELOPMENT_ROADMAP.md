# Development Roadmap

Each milestone ends with a playable build on GitHub Pages, screenshots, and an update to
`PROJECT_STATE.md`. A milestone is reviewed before the next one starts.

## Milestone 1 — Visual vertical slice (done)

- [x] Project setup: Vite + TypeScript + Three.js, GitHub Pages workflow, base-path aware assets
- [x] Asset pipeline: licensed asset fetch (Poly Haven, ambientCG — CC0), Microsoft Rocketbox
      characters (MIT), Blender (headless) level build, Cycles light baking, OIDN denoise,
      glTF optimisation (meshopt, WebP)
- [x] Grand Lobby: reception, lounges, mezzanine + grand stair, elevators, entrances
- [x] Rendering: baked lightmaps, interior reflection probe with box projection, ACES tone mapping,
      bloom, MSAA/SMAA/FXAA by profile, quality profiles, adaptive resolution, perf overlay
- [x] Player: walk / run / crouch / crouch-walk with speed-matched animation, collision, stairs
- [x] Third-person camera with collision and smoothing
- [x] Touch controls (joystick, look, buttons, multitouch, safe areas, rotate hint) + desktop controls
- [x] Title, loading, pause/settings, HUD
- [x] Ambient NPCs (static performances only)
- [x] Review on a real iPhone (done by the user: ~60 FPS in Mobile and High profiles)

## Milestone 2 — The hotel (done)

- [x] Zoned Blender build (one scene, 11 zones, per-zone lightmap atlases, probes and glTF files)
- [x] Restaurant (*The Orangery*), *Bar 31*, kitchen, staff corridor, back office, security room,
      service stair, first-floor corridor, rooms 101/102, Suite 103, housekeeping
- [x] Functional doors (auto swing, locked), elevators between the two floors
- [x] Zone streaming (lobby first, the rest in the background), portal culling by zone,
      per-zone reflection probes, light grid for characters across the whole hotel
- [x] Shared texture folder (each image uploaded once), conservative texture sizes for iOS
- [x] 26 ambient NPCs (8 new Rocketbox characters, 3 new clips), zone-culled
- [ ] Real-device review (needs the user)
- Deferred: rooftop terrace (no new gameplay value yet — would only add map size);
  KTX2/Basis compression (only if a real-device test shows memory pressure).

## Phase 3 — World polish & immersion (this phase)

Not new systems: make the existing hotel feel right before AI and stealth are built on it.

- [x] Crouch fixed at the root: the asset optimiser was deleting the pelvis translation track, so
      crouch and sit poses floated ("sitting in mid-air"). Crouch enter/exit transitions, a
      ground-locked crouch-walk
- [x] Jump: gravity, takeoff / air / fall / land animation, landing on floors, stairs and low
      furniture, head bumps, no double jump, Space and a touch Jump button
- [x] Doors: leaves hinge on their real pivot and swing 90° the architecturally correct way
      (single), kitchen doors stay double-acting; leaves are physical while moving and push
      aside or stop against people; a closed door only swings toward someone heading into it;
      a build-time and a unit-test sweep check against walls and furniture
- [x] Camera: fixed "walking blind" in narrow doorways (shoulder offset was cast from inside the
      jamb); ray-bundle boom, door leaves occlude, the boom centres behind the character when a
      jamb blocks the shoulder view
- [x] Set dressing in every area (CC0 Poly Haven), 1930s replacements for anachronisms,
      corridor sconces
- [x] 48 ambient NPCs (was 26) with lightweight behaviours: routes, door use, idle variety,
      seated guests, conversations — still no perception or AI
- [x] Synthesised ambience and effects (Web Audio, unlocked by the play gesture)
- [ ] Real-device performance check of the new population and props (needs the user)
- Deferred: lightweight NPC-NPC avoidance on crossing routes (routes are authored not to cross
  standing people; walkers can still meet head-on in rare cases) → Milestone 3 crowd steering.

## Milestone 3 — NPC AI

Navigation mesh (Recast-style, baked offline), crowd steering, schedules, animation state machine
for NPCs (walk/sit/talk/use-object), LOD for skinned meshes and animation update rate.

- [x] Offline-baked multi-level navigation grid (stairs, unlocked doors), A* + string pulling
- [x] Crowd steering (predictive avoidance, player included), grid-constrained sliding, stuck recovery
- [x] Schedules: seats exported from the level build, reservations, staff rounds, wandering guests, game clock
- [x] NPC animation state machine: walk (speed-matched), hesitate, sit down / seated / stand up, talk, use-object
- [x] LOD: animation update tiers by distance; meshoptimizer LOD1 for skinned meshes
- [x] Tests: nav, crowd, schedules, animator (vitest); `tools/m3-test.mjs` in the browser
- [ ] Real-device performance check (needs the user)
- Deferred: authored sit-down/stand-up clips (none in the CC0 library; crossfades are used);
  time-of-day schedule content (the clock and windows exist, the evening is one long shift);
  NPCs riding lifts (they take the stairs).

## Milestone 4 — Stealth systems

Perception (vision cones, hearing), suspicion meter, disguises & zone permissions, search and
alert states, security escalation, body discovery.

## Milestone 5 — Interaction

Contextual interaction system, inventory, item pickup/use, doors/keys, distractions, takedowns,
hiding spots, disguise change.

## Milestone 6 — Missions

Mission scripting (opportunities, objectives, exits), briefing, scoring, save/load (LocalStorage).

## Milestone 7 — Polish

Audio (original score, recorded foley to replace the Phase 3 synthesis where it helps), VFX, UI polish, accessibility options,
haptics where available, performance pass on real devices.

## Milestone 8 — Release

Asset/size audit, offline caching (service worker), final licence audit, store-quality screenshots,
release notes.
