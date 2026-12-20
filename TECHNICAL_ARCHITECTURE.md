# Technical Architecture

## Constraints

Static hosting only (GitHub Pages): no server code, no runtime APIs. Primary target iPhone Safari
(WebGL 2, limited GPU memory and fill rate, no page full-screen), secondary desktop browsers.
Visual quality is the top priority, so as much lighting as possible is computed offline.

## Stack

| Layer | Choice | Why |
|---|---|---|
| Language/build | TypeScript, Vite | Fast dev server, static `dist/`, `BASE_PATH` for the Pages sub-path |
| Rendering | three.js (WebGL 2) | Mature glTF/PBR pipeline, works on iOS Safari |
| Post FX | `postprocessing` (pmndrs) | Merged effect passes (cheaper than three's EffectComposer chain) |
| Assets | glTF 2.0 binary + EXT_meshopt_compression, WebP textures, Radiance HDR probe | Small downloads, fast decode |
| Offline tools | Blender (Python module) + Cycles, Intel OIDN, glTF-Transform, sharp | Reproducible scripted builds |
| Physics | Custom (AABB + walkable surfaces) | Rapier not needed for a character-scale indoor game yet (keeps ~2 MB WASM out of the download); revisit for ragdolls/props in Milestone 5 |

## Runtime modules (`src/`)

```
main.ts                  WebGL2 check, boots Game
core/Game.ts             state machine (loading/title/play/pause), frame loop, wiring
core/Input.ts            keyboard/mouse + touch intent -> one InputState
core/Settings.ts         quality profiles, persisted settings (LocalStorage)
core/Assets.ts           loaders (GLTF + meshopt, HDR, textures, JSON), byte-accurate progress
render/Renderer.ts       WebGLRenderer + post chain (exposure/WB, bloom, ACES, vignette, AA)
render/StaticMaterial.ts shader patches for baked surfaces (see below)
render/PerfMonitor.ts    FPS/frame time stats, adaptive resolution
world/Hotel.ts           level loader (M2): manifest, zone streaming, per-zone lightmaps/probes,
                         materials, door-leaf re-parenting, portal culling, light grid
world/Zones.ts           pure logic: zone lookup, portal BFS visibility, ceiling regions
world/Doors.ts           door states (auto swing / slide / locked), collider switching; hinged
                         leaves are collision slabs while open, stop against people, never
                         close on someone in the doorway; single / double-acting swing
world/Ambient.ts         Phase 3 ambient NPC behaviours (fallback when nav.json is missing, or ?ambient)
ai/NavGrid.ts            M3 multi-level navigation grid: offline bake + A* + string pulling
ai/Crowd.ts              M3 predictive (time-to-collision) local avoidance
ai/NpcAnimator.ts        M3 NPC animation state machine (idle/walk/hesitate/sit/perform)
ai/Schedule.ts           M3 spots, activities, plans, seat reservations, game clock
ai/Population.ts         M3 builds spots + per-NPC plans from the manifest
ai/Npc.ts                M3 NPC agent: schedule -> path -> steer -> arrive/sit -> act
characters/MeshLod.ts    M3 skinned-mesh LOD1 (meshoptimizer-simplified shared index buffers)
world/Elevators.ts       call / ride state machine; Game supplies the fade + teleport
world/Collision.ts       AABB push-out, walkable flats/ramps, ray casts, spatial grid,
                         per-box enable flags (door colliders), slabs (moving door leaves),
                         discs (NPC bodies), furniture tops and overhead boxes (jumping)
audio/AudioSystem.ts     Phase 3 Web Audio: synthesised ambience beds per area, positional
                         one-shots, footsteps per floor, doors, lift bell
characters/CharacterFactory.ts  model + shared animation library loading, cloning
characters/Character.ts  AnimationMixer wrapper, cross-fades, one-shots, clip speeds, fade-out
characters/ProceduralClips.ts  derived clips: crouch enter/exit, ground-locked crouch-walk, jump
characters/Player.ts     movement, jump/air physics, collision, ground following, animation
camera/ThirdPersonCamera.ts  orbit, spring follow, collision-cast shoulder offset, ray-bundle
                         boom collision (walls, door leaves), ceilings
ui/TouchControls.ts      floating joystick, look zone, buttons (pointer events, multitouch)
ui/UI.ts, ui/style.css   loading/title/pause/settings/HUD/inventory/rotate hint
```

## Hotel structure (Milestone 2)

The whole hotel is **one Blender scene** (so light bounces between rooms through open doorways
and windows are correct) split into **11 zones**: `lobby`, `restaurant`, `bar`, `kitchen`,
`service`, `upper` (first-floor corridor + elevator hall), `room101`, `room102`, `suite`,
`housekeeping`, `elevators`. Every builder call, prop, light, door and collider is tagged with a
zone. Per zone the build writes a glTF (`{zone}.gltf` + `.bin`), its lightmap atlases and an
equirect reflection probe; the manifest lists zones (boxes, label, probe), portals, doors,
elevators, colliders, walkables, ceiling regions, NPC spawns and the light grid.

**Streaming.** `Hotel.load()` blocks only on `lobby` + `elevators` (what you can see at the
spawn); the other zones stream in the background in a fixed order (restaurant, bar, upper,
service, kitchen, rooms, …). A door stays shut until both its zones have loaded. Each zone's
shaders are pre-compiled as it arrives.

**Portal culling.** Each frame the camera's zone (and the player's) is the start of a
breadth-first walk through portals (doorways, archways, elevator openings) whose door is open
(glass doors always count as open) and whose opening intersects the view frustum, depth ≤ 3.
Zones not reached are hidden, and so are their NPCs (no skinning or animation cost). Door leaves
are drawn when either neighbouring zone is visible.

**Doors** swing open automatically, away from the player, when they come within ~1.8–2.4 m, and
close 0.6 s after they leave, never onto them. A door's collider box is enabled only while it is
fully closed. Locked doors (rooms 104/105, bathrooms, store, cold room) keep their collider and
show a *Locked* prompt. **Elevators**: interact at a landing to call a car (landing doors slide
open), interact inside to ride; the doors close, the screen fades, car and player move 4 m,
doors open on the other floor. Cars never move with a door open.

**Reflections** use the probe of the zone the camera is in (`scene.environment` follows the
camera), and static materials are box-projected with their own zone's probe.

## Rendering

**Static world = fully baked.** The hotel is lit offline in Cycles (path traced; 64 spp for the
lobby, 32 spp elsewhere; denoised with OIDN) into per-zone lightmap atlases:

| Atlas | Content | Size | UVs |
|---|---|---|---|
| `{zone}_A` | architecture: floors, walls, ceilings, joinery | lobby 2048², others sized by area (~450 texels/m², multiples of 256, ≤ 2048) | smart UV project |
| `lobby_B` | lobby walls, ceilings, desk, doors, columns | 2048² | lightmap pack |
| `lobby_C`, `{zone}_P` | furniture props | lobby 1024², others by area | each prop's own UV0 packed into cells |

Static meshes are merged per (zone, atlas, 8 m cell) to keep draw calls down; glass is merged
separately and never baked.

The bake stores *irradiance only* (no albedo), so albedo textures keep full resolution and can be
re-graded without re-baking. Lightmaps are stored as 8-bit sRGB with a per-atlas scale
(`lightMapIntensity = scale·π`, because three's Lambert BRDF divides by π).

`StaticMaterial.ts` patches `MeshStandardMaterial` for baked surfaces:
- real-time lights are compiled out (the bake already contains them),
- IBL irradiance is removed where a lightmap exists (no double lighting),
- **box-projected reflections** from an interior probe (an equirect HDR rendered by Cycles in
  the lobby) give correct-looking reflections on the polished marble,
- **specular occlusion**: reflection strength is scaled by lightmap luminance so dark corners
  do not glow with reflected light.

**Dynamic objects (characters)** use the same probe as IBL, one soft key light (shadow map on the
High profile, composited onto invisible `ShadowMaterial` floor catchers), a blob contact shadow,
and a per-character tint sampled from a **baked light grid** (floor irradiance on a 1 m grid
over the whole hotel at heights 0, 2 and 4 m, normalised per zone to the irradiance at that
zone's probe), so people darken under the mezzanine and warm near lamps. The shadow catcher is a
single 9 m plane that follows the player.

**Post chain** (one merged pass): exposure + white balance → bloom (mip blur, threshold 1.6, only
true emitters/highlights) → ACES filmic tone mapping → vignette → AA. HDR (half float) buffers.

## Quality profiles

| | High (desktop default) | Mobile optimized (touch default) |
|---|---|---|
| Pixel ratio start / range | 1.75 / 1.0–2.0 | 1.25 / 0.75–1.6 |
| Anti-aliasing | MSAA 4× | FXAA |
| Bloom | 7 levels | 5 levels |
| Character shadow map | 2048 PCF soft | off (blob shadows only) |
| Anisotropy | 8 | 4 |
| Distant NPC animation (> 12 m) | every frame | every 2nd frame |

Adaptive resolution steps the pixel ratio down 12% when the smoothed frame time exceeds the target
by 18% for 1.5 s, and back up 7% after 4 s of headroom.

## Characters & animation

Microsoft Rocketbox avatars (7.8k triangles, 80-bone Bip01 skeleton, 1024² WebP textures).
Animations come from shared male/female libraries: each clip is **retargeted in Blender** onto
the character skeleton by world-space rotation constraints and baked (the library's FBX rest pose
differs from the character bind pose, so raw curves cannot be reused). At runtime, scale and
non-root translation tracks are stripped and clips are shared between all characters of a gender.
The pelvis (`Bip01 Pelvis`) translation track is **kept**: it carries the height of crouching
and sitting poses. (Until Phase 3 the optimiser's name test missed it — glTF node names keep the
space — and every crouch and sit pose floated at standing hip height.)

- Locomotion playback rate is scaled by *measured* clip speed (foot stance velocity is sampled
  at load) against actual ground speed, so feet do not slide.
- Derived clips (`ProceduralClips.ts`, built once per library at load): the library has no
  crouch locomotion or jump, so
  - `crouch_walk` = a half-crouch pose (72 % of the way from idle to `crouch_idle` on legs and
    pelvis) plus the slow walk's leg motion as a delta, then *ground-locked* frame by frame (the
    pelvis is lowered or raised so the lower sole touches the floor);
  - `crouch_enter` / `crouch_exit` = the transition windows trimmed out of the mocap clips;
  - `jump_takeoff`, `jump_air`, `jump_air_run`, `jump_fall`, `jump_land`, `jump_land_run` =
    short pose clips blended from the crouch and idle poses with a lifted, tucked air pose.
  `tests/animation.test.ts` loads the shipped libraries and checks sole heights for these.

## Jumping

Gravity 20 m/s², takeoff speed 4.3 m/s (apex ≈ 0.46 m), a 70 ms crouch before leaving the floor
when standing (none when running), air control 2.2 m/s², landing recovery 0.18 s. One jump per
contact with the ground (no double jump). In the air the player keeps colliding with walls; the
head stops against ceilings (zone ceiling regions) and the underside of overhead boxes; landing
snaps to the walkable floor, or to the top of a low piece of furniture (`kind: prop` boxes),
and walking off a furniture top falls. Jumping while crouched stands up first (if there is
headroom).

## Doors (Phase 3)

The level build puts each hinged leaf's node origin **on its hinge line, on the leaf's
swing-side face, at the jamb**, 15 mm inside the wall face. Rotating it 90° toward that side
lays the leaf against the jamb without its thickness ever cutting into the frame. The manifest
gives each leaf `hinge`, `open` (signed angle), `dir` (closed direction), `width`, `thick` and
`height`, and each door `swing: "single" | "double"`. Single doors only open toward their
authored side (guest rooms inward, bar and restaurant doors into those rooms, staff doors into
the corridor); the kitchen's café doors are double-acting (pivot on the leaf centre line, set
into the opening by half a leaf thickness) and open away from whoever pushes. Timing: 0.85 s to
open, 1.15 s to close (eased), 0.8 s before closing. While a leaf is off its frame it is a
collision slab: it pushes a person aside or stops against them instead of passing through them,
the player cannot walk through it, and the camera treats it as a wall.

When a door opens: from the push side, anyone (the player, or an NPC routed through that door)
within the door's radius. From the side a single leaf swings toward, the door opens early
(radius + 0.6 m) for someone **heading into the doorway**: their movement input
(`Player.intent`, so it also opens for someone pushing against it) or, when standing still,
their facing must be within 60° of the door centre. A closed door no longer swings open into a
person walking past it or waiting beside it with their back to it, which in a narrow corridor
used to wedge the leaf against them (and trap the camera). And as a real person waits for a
door they have pulled, the player cannot step closer to the hinge inside the part of a leaf's
sweep it has yet to cover (`DoorSystem.keepClear`, a pause of at most one opening time); if the
leaf has stopped against them they step back from it at 1 m/s. Before this, a 1.2 m leaf
opening into the 1.8 m staff corridor shoved a player who was heading into it sideways past the
jamb. The build prints a warning, and
`tests/level.test.ts` fails, if any leaf's sweep crosses a wall or a furniture collider.

## Ambient NPCs (Phase 3)

`Ambient.ts` drives each NPC from a behaviour authored in the level build (`npc(..., behavior=
idle(...) | route(...))`, see GAME_DESIGN.md). Walkers turn smoothly, play the walk clip at a
rate matched to their speed, follow the floor height, register a collision disc (solid for the
player), open only the door they are walking through and wait for it, and pause if the player is
in their path. NPCs in zones the camera cannot see tick at 4 Hz and are neither skinned nor drawn.
`tests/level.test.ts` checks every route against walls, furniture, the walkable floor and
standing NPCs.

## NPC AI (Milestone 3)

Still no perception, suspicion or stealth reactions (Milestone 4). The M3 layer replaces how
NPCs *move and spend their time*; Phase 3's `Ambient.ts` stays as the fallback.

- **Navigation** (`ai/NavGrid.ts`, baked by `node tools/bake-nav.mjs` into
  `public/assets/hotel/nav.json`, ~10 KB). A Recast-style voxel approach specialised to this
  level, which is made of axis-aligned colliders over flat floors and stair ramps. Every manifest
  walkable is sampled on a 0.2 m grid. A sample is standable if no blocking collider (solid,
  prop, stairmass, locked door, lift door) overlaps a 0.3 m agent disc between 0.25 m and 1.7 m
  above the surface. Same-height samples from overlapping rectangles merge, and 8-neighbour links
  need a step of 0.32 m or less (no corner cutting), so the floors, landings and both staircases
  form one graph (25.8k nodes). Usable doors are passable, and their nodes carry the door index.
  Queries are A* (binary heap, octile heuristic, optional door veto and per-node penalty), then
  string-pulled by grid line of sight. Door cells stay as waypoints so agents can wait at them.
  The bake is deterministic; `tests/nav.test.ts` fails if `nav.json` is stale.
- **Crowd** (`ai/Crowd.ts`). Predictive avoidance: for each neighbour on a collision course within
  2.2 s, the agent steers sideways from the predicted contact (a contact dead ahead passes on the
  right, so two people agree on a side) and slows in proportion to how soon contact would come.
  Standing people and the player are bodies too, and people on another storey are ignored. The
  steered move is then constrained to the grid, sliding along edges.
- **Schedules** (`ai/Schedule.ts`, `ai/Population.ts`).
  - Spots come from the 49 exported seats (`manifest.seats`, emitted by `record_seats` in
    `tools/blender/hotel/common.py`), NPC home poses and route stops.
  - Staff on rounds cycle their authored stops, now pathed.
  - Nine guests wander between the lobby, the bar and the restaurant: a free seat or a standing
    spot, claimed before they set off; on arrival next to someone standing, they talk.
  - Everyone else holds their post.
  - A game clock starts at 19:30 (one game minute per second); activities can carry opening
    windows.
- **Agent** (`ai/Npc.ts`). Its loop is act, then leave (stand up), move, arrive (sit or face),
  then act again.
  - Doors on the next three waypoints: the agent opens the one it is walking through (the
    opener's `only`) and waits within 1.7 m until it is passable.
  - Stuck detection repaths, and after five failures the agent does its activity where it stands.
- **Animation** (`ai/NpcAnimator.ts`).
  - Walk: chosen by speed (walk_slow below 0.75 m/s), with the clip rate matched to ground speed
    (clamped to ±30 %).
  - Hesitate: when blocked or waiting at a door.
  - Sit down / stand up: 0.7 s crossfades while the agent slides between the grid and the seat.
    The library has no transition clips.
  - Seated, idle and use-object performances vary only within their pose family.
- **LOD**.
  - Animation rate: every frame up to 14 m, every second frame to 26 m, then every fourth. Mobile
    profiles keep their reduced rate from 12 m. Characters in unseen zones are not animated, and
    their AI ticks at 4 Hz.
  - Skinned mesh: `characters/MeshLod.ts` simplifies each character mesh once per model at load
    with meshoptimizer (seam-aware, target 35 %). It shares the vertex and skin attributes and
    swaps only the index buffer, beyond 15 m (10 m on mobile).

## Audio (Phase 3)

No recordings are downloaded: at the play gesture (`unlock()`) the system synthesises its
sounds into AudioBuffers — effects first (~tens of ms), then one ambience bed per task (current
area first) so the main thread never stalls for long. Beds (room tone; distant conversation
made from formant-filtered voices with a room response; a kitchen fan) loop with layers of
different lengths and cross-fade by zone. One-shots (cutlery, glasses, pans, doors, the lift
bell) go through equal-power panners at their world position; footsteps follow the floor under
the player. The master level fades to silence while the game is paused. Cost per frame: a listener update
and an occasional buffer source.

## Collision & movement

The Blender build exports axis-aligned boxes (walls, columns, desk, furniture, stair mass) and
walkable surfaces (flat floors at given heights, the stair as a linear ramp). The player is a
vertical cylinder pushed out of boxes (with a step-height allowance), door-leaf slabs and NPC
discs, and snapped to the highest reachable walkable surface.

The camera ray-casts against architecture and door leaves (not small props) and pulls in fast /
eases out slowly; it also respects the local ceiling height. Phase 3 fixed "walking blind" in
narrow doorways: the over-the-shoulder offset (0.42 m to the right) used to be applied to the ray
origin, which put the origin inside the door jamb, so the boom collapsed to its minimum and the
camera sat in the wall or the head. Now the shoulder offset itself is collision-cast from the
body centre (it shrinks in a doorway), the boom is a bundle of five rays (radius 0.16 m) so it
cannot slip through a gap, and when the over-the-shoulder boom is blocked (typically by a jamb
as the character steps through), a half and a centred offset are tried too and the shoulder
slides (quickly in, slowly back out) to whichever keeps the camera further back. If the camera
must come within 1 m of the character anyway, the character fades out instead of filling the
screen. `tools/phase3-test.mjs` walks through ten narrow doorways and checks the camera never
enters a wall and keeps its distance.

## Asset pipeline

```
tools/fetch_assets.py          Poly Haven API + ambientCG downloads, licence metadata
tools/blender/build_hotel.py   M2 orchestrator: builds the zone modules in tools/blender/hotel/
                               (common, arch, lobby, restaurant, bar, service, upper, elevators),
                               lightmap UVs, Cycles bake per atlas, light grid, probes per zone,
                               preview stills, merge, per-zone glTF export, manifest
tools/blender/post_hotel.py    dilate + OIDN + encode lightmaps, exterior backdrop
tools/blender/build_lobby.py,
tools/blender/post_lobby.py    Milestone 1 lobby-only build (kept for reference)
tools/blender/build_characters.py  Rocketbox FBX -> glTF (PBR rebuild, retargeted anim libraries)
tools/optimize-assets.mjs      hotel: shared content-hashed WebP textures in tex/ (hero surfaces
                               1024², other architecture 512², prop albedo 512², prop normal/ARM
                               256², small items 256²), foliage simplification, meshopt per zone,
                               lightmaps -> WebP, probes + backdrop; characters: track pruning
tools/screenshot.mjs           headless Chromium test drive (desktop + emulated iPhone)
tools/hotel-test.mjs           M2 navigation test: zones/NPCs load, every door both ways, locked
                               doors, service stair, elevator ride, per-view stats + screenshots
tools/phase3-test.mjs          Phase 3: jump, crouch grounding (4 views), door swing direction
                               and blocking, camera through narrow doorways, NPC movement, audio
tools/blender/hotel/dressing.py  Phase 3 set dressing (stands props on furniture by ray cast)
```

Download size: see PROJECT_STATE.md (numbers are measured on each build). Runtime texture
sharing: `Assets.ts` registers a GLTFLoader plugin that returns the same `THREE.Texture` for the
same URI + sampler, so a texture used by several zones is decoded and uploaded once.

## Coordinate conventions

Blender Z-up is converted to glTF/three Y-up: game `(x, y, z) = (bx, bz, -by)`. Level manifest
yaws use *forward = −Z*; character models face +Z at yaw 0 (`MANIFEST_YAW = π` in `Game.ts`).
