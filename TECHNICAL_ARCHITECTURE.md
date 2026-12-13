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
world/Doors.ts           door states (auto swing / slide / locked), collider switching
world/Elevators.ts       call / ride state machine; Game supplies the fade + teleport
world/Collision.ts       AABB push-out, walkable flats/ramps, ray casts, spatial grid,
                         per-box enable flags (door colliders)
characters/CharacterFactory.ts  model + shared animation library loading, cloning
characters/Character.ts  AnimationMixer wrapper, cross-fades, additive crouch-walk, clip speeds
characters/Player.ts     movement, collision, ground following, animation selection/sync
camera/ThirdPersonCamera.ts  orbit, spring follow, shoulder offset, collision, ceilings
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

- Locomotion playback rate is scaled by *measured* clip speed (foot stance velocity is sampled
  at load) against actual ground speed, so feet do not slide.
- Crouch-walk is synthesised: walk leg rotations applied as an additive layer (relative to the
  idle pose) on top of `crouch_idle`, because the library has no crouch locomotion clip.

## Collision & movement

The Blender build exports axis-aligned boxes (walls, columns, desk, furniture, stair mass) and
walkable surfaces (flat floors at given heights, the stair as a linear ramp). The player is a
vertical cylinder pushed out of boxes (with a step-height allowance) and snapped to the highest
reachable walkable surface. The camera ray-casts against architecture (not small props) and
pulls in fast / eases out slowly; it also respects the local ceiling height.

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
```

Download size: see PROJECT_STATE.md (numbers are measured on each build). Runtime texture
sharing: `Assets.ts` registers a GLTFLoader plugin that returns the same `THREE.Texture` for the
same URI + sampler, so a texture used by several zones is decoded and uploaded once.

## Coordinate conventions

Blender Z-up is converted to glTF/three Y-up: game `(x, y, z) = (bx, bz, -by)`. Level manifest
yaws use *forward = −Z*; character models face +Z at yaw 0 (`MANIFEST_YAW = π` in `Game.ts`).
