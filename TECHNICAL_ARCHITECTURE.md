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
world/Lobby.ts           level loader: lightmaps, probe, materials, collision, light grid
world/Collision.ts       AABB push-out, walkable flats/ramps, ray casts, spatial grid
characters/CharacterFactory.ts  model + shared animation library loading, cloning
characters/Character.ts  AnimationMixer wrapper, cross-fades, additive crouch-walk, clip speeds
characters/Player.ts     movement, collision, ground following, animation selection/sync
camera/ThirdPersonCamera.ts  orbit, spring follow, shoulder offset, collision, ceilings
ui/TouchControls.ts      floating joystick, look zone, buttons (pointer events, multitouch)
ui/UI.ts, ui/style.css   loading/title/pause/settings/HUD/inventory/rotate hint
```

## Rendering

**Static world = fully baked.** The lobby is lit offline in Cycles (path traced, 64 spp, then
denoised with OIDN) into three lightmap atlases:

| Atlas | Content | Size | UVs |
|---|---|---|---|
| A | floors, stairs, rugs, exterior paving | 2048² | smart UV project |
| B | walls, ceilings, desk, doors, columns | 2048² | lightmap pack |
| C | furniture props | 1024² | each prop's own UV0 packed into cells |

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
and a per-character tint sampled from a **baked light grid** (floor irradiance on a 1 m grid for
the ground floor and mezzanine), so people darken under the mezzanine and warm near lamps.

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
tools/blender/build_lobby.py   architecture (procedural), furniture placement, materials,
                               lights, colliders/walkables, lightmap UVs, Cycles bake, probe,
                               reference renders, glTF export, manifest
tools/blender/post_lobby.py    dilate + OIDN + encode lightmaps, light grid, exterior backdrop
tools/blender/build_characters.py  Rocketbox FBX -> glTF (PBR rebuild, retargeted anim libraries)
tools/optimize-assets.mjs      dedup/prune, prop texture 512² + WebP, foliage simplification,
                               meshopt compression, lightmaps -> WebP, animation track pruning
tools/screenshot.mjs           headless Chromium test drive (desktop + emulated iPhone)
```

Download size of the slice: ~17 MB total (lobby 4.6 MB, lightmaps 3.6 MB, probe 1.5 MB,
characters 6.5 MB, JS 260 KB gzipped).

## Coordinate conventions

Blender Z-up is converted to glTF/three Y-up: game `(x, y, z) = (bx, bz, -by)`. Level manifest
yaws use *forward = −Z*; character models face +Z at yaw 0 (`MANIFEST_YAW = π` in `Game.ts`).
