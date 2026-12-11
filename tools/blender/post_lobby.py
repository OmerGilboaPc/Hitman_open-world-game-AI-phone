"""
Post-process the lobby bake (run after build_lobby.py):

1. Lightmaps: dilate empty texels, denoise (OIDN), encode to 8-bit sRGB PNG with a per-atlas scale.
   (Encoding happens here with Pillow; Blender's generated-image save path wrote black PNGs.)
2. Character light grid: samples the baked floor irradiance on a 1 m grid for the ground floor and
   the mezzanine, normalised to the probe location, so skinned characters darken under the
   mezzanine and warm up near lamps.
3. Exterior backdrop: the same CC0 HDRI used as Cycles world light, re-projected to three.js
   equirect convention (with the bake's world rotation), so the city seen through the glazing
   matches the baked light.

Usage: python -W ignore tools/blender/post_lobby.py [--skip-grid] [--skip-bg]
"""
import bpy  # noqa: F401  (must be imported before mathutils)
import argparse
import json
import math
import os
import sys

import numpy as np
from mathutils import Vector, geometry
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from oidn_denoise import denoise  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
BUILD = os.path.join(ROOT, "build", "lobby")
SRC = os.path.join(ROOT, "asset-src")

ap = argparse.ArgumentParser()
ap.add_argument("--skip-grid", action="store_true")
ap.add_argument("--skip-bg", action="store_true")
args = ap.parse_args()

man_path = os.path.join(BUILD, "manifest.json")
manifest = json.load(open(man_path))

LUM = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


def dilate(img, iters=12):
    """Grow valid texels outward so bilinear filtering and the denoiser never see black gaps."""
    valid = img.max(axis=2) > 1e-6
    out = img.copy()
    for _ in range(iters):
        if valid.all():
            break
        acc = np.zeros_like(out)
        cnt = np.zeros(valid.shape, np.float32)
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1)):
            sv = np.roll(np.roll(valid, dy, 0), dx, 1)
            so = np.roll(np.roll(out, dy, 0), dx, 1)
            acc += so * sv[..., None]
            cnt += sv
        grow = (~valid) & (cnt > 0)
        out[grow] = acc[grow] / cnt[grow][:, None]
        valid = valid | grow
    return out


def srgb_encode(x):
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(np.maximum(x, 0), 1 / 2.4) - 0.055)


# ---------------------------------------------------------------- 1. lightmaps
denoised = {}
for atlas in sorted(manifest["lightmaps"].keys()):
    raw = np.load(os.path.join(BUILD, f"lm_{atlas}_raw.npy")).astype(np.float32)
    res = raw.shape[0]
    filled = dilate(raw, 16)
    den = denoise(np.ascontiguousarray(filled))
    den = np.maximum(den, 0)
    denoised[atlas] = den
    lum = den @ LUM
    lit = lum[lum > 1e-5]
    # Encode range: keep 99.7% unclipped, but never let a few emitter-adjacent hot spots (LED
    # coves, uplight troughs) squash the whole atlas into the bottom of the 8-bit range.
    scale = min(float(np.percentile(lit, 99.7)) * 1.15, float(np.percentile(lit, 90)) * 6.0)
    enc = srgb_encode(np.clip(den / scale, 0, 1))
    out = (enc * 255 + 0.5).astype(np.uint8)
    Image.fromarray(out, "RGB").save(os.path.join(BUILD, f"lm_{atlas}.png"), optimize=True)
    manifest["lightmaps"][atlas] = {"file": f"lm_{atlas}.png", "scale": scale}
    cover = float((raw.max(axis=2) > 1e-6).mean())
    print(f"lightmap {atlas}: {res}px coverage {cover:.3f} scale {scale:.3f} mean {float(lum.mean()):.3f}")


# ---------------------------------------------------------------- 2. light grid
def build_grid():
    blend = os.path.join(BUILD, "lobby.blend")
    if not os.path.exists(blend):
        print("no lobby.blend; skipping light grid")
        return None
    bpy.ops.wm.open_mainfile(filepath=blend)
    scene = bpy.context.scene
    dg = bpy.context.evaluated_depsgraph_get()
    objects = manifest["objects"]
    lmA = denoised.get("A")
    if lmA is None:
        return None
    res = lmA.shape[0]
    tri_cache = {}

    def sample(obj, face_index, loc_world):
        name = obj.name
        atlas = objects.get(name)
        if atlas not in denoised:
            return None
        img = denoised[atlas]
        r = img.shape[0]
        me = obj.data
        uv = me.uv_layers.get("lightmap")
        if uv is None:
            return None
        if name not in tri_cache:
            me.calc_loop_triangles()
            d = {}
            for t in me.loop_triangles:
                d.setdefault(t.polygon_index, []).append(t)
            tri_cache[name] = d
        loc = obj.matrix_world.inverted() @ loc_world
        tris = tri_cache[name].get(face_index, [])
        if not tris:
            return None
        pick = next((t for t in tris if geometry.intersect_point_tri(
            loc, *(me.vertices[v].co for v in t.vertices))), tris[0])
        a, b, c = (me.vertices[v].co for v in pick.vertices)
        ua, ub, uc = (Vector((*uv.data[l].uv, 0)) for l in pick.loops)
        p = geometry.barycentric_transform(loc, a, b, c, ua, ub, uc)
        x = int(np.clip(p.x * r, 1, r - 2))
        y = int(np.clip((1 - p.y) * r, 1, r - 2))
        return img[y - 1:y + 2, x - 1:x + 2].reshape(-1, 3).mean(axis=0)

    x0, x1, z0, z1, cell = -14.0, 14.0, -10.0, 10.0, 1.0
    nx = int((x1 - x0) / cell) + 1
    nz = int((z1 - z0) / cell) + 1
    levels = []
    for ly in (0.0, 4.0):
        data = np.full((nz, nx, 3), np.nan, np.float32)
        for j in range(nz):
            for i in range(nx):
                gx, gz = x0 + i * cell, z0 + j * cell
                # clamp samples just inside the room so wall-adjacent cells still hit the floor
                bx, by = np.clip(gx, -13.7, 13.7), -np.clip(gz, -9.7, 9.7)
                hit, loc, nrm, fi, obj, _ = scene.ray_cast(dg, Vector((bx, by, ly + 1.2)), Vector((0, 0, -1)),
                                                          distance=1.6)
                if not hit or nrm.z < 0.7 or obj is None:
                    continue
                v = sample(obj, fi, loc)
                if v is not None:
                    data[j, i] = v
        levels.append((ly, data))

    # normalise to the irradiance around the probe (where the IBL that lights characters was captured)
    g0 = levels[0][1]
    px, pz = manifest["probe"]["position"][0], manifest["probe"]["position"][2]
    ref = []
    for j in range(nz):
        for i in range(nx):
            gx, gz = x0 + i * cell, z0 + j * cell
            if math.hypot(gx - px, gz - pz) < 4 and not np.isnan(g0[j, i, 0]):
                ref.append(float(g0[j, i] @ LUM))
    ref_l = float(np.median(ref)) if ref else 1.0
    out_levels = []
    for ly, data in levels:
        # fill holes (columns, furniture footprints) from neighbours
        mask = ~np.isnan(data[..., 0])
        if mask.sum() == 0:
            continue
        filled = np.where(mask[..., None], data, 0)
        filled = dilate(filled, 30)
        c = filled / ref_l
        lum = np.maximum(c @ LUM, 1e-4)
        c = c * (np.power(lum, 0.6) / lum)[..., None]
        c = np.clip(c, 0.22, 1.8)
        out_levels.append({"y": ly, "data": [round(float(v), 3) for v in c.reshape(-1)]})
        print(f"grid level y={ly}: valid {mask.mean():.2f} range {c.min():.2f}..{c.max():.2f}")
    return {"origin": [x0, z0], "cell": cell, "nx": nx, "nz": nz, "levels": out_levels}


if not args.skip_grid:
    grid = build_grid()
    if grid:
        manifest["lightGrid"] = grid


# ---------------------------------------------------------------- 3. exterior backdrop
def build_background():
    path = os.path.join(SRC, "polyhaven", "hdri", "neuer_zollhof.hdr")
    if not os.path.exists(path):
        print("HDRI missing; skipping background")
        return None
    im = bpy.data.images.load(path)
    w, h = im.size
    px = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(px)
    src = px.reshape(h, w, 4)[:, :, :3]  # row 0 = bottom (Blender convention)
    W, H = 2048, 1024
    u = (np.arange(W) + 0.5) / W
    v = 1 - (np.arange(H) + 0.5) / H  # output row 0 = top
    uu, vv = np.meshgrid(u, v)
    # three.js equirect: u = atan(dir.z, dir.x)/(2pi) + 0.5 ; v = asin(dir.y)/pi + 0.5
    phi = (uu - 0.5) * 2 * math.pi
    th = (vv - 0.5) * math.pi
    gx, gy, gz = np.cos(phi) * np.cos(th), np.sin(th), np.sin(phi) * np.cos(th)
    # game -> blender: (bx, by, bz) = (gx, -gz, gy); then world Mapping node rotation (POINT, Rz 200deg)
    bx, by, bz = gx, -gz, gy
    a = math.radians(200)
    rx = bx * math.cos(a) - by * math.sin(a)
    ry = bx * math.sin(a) + by * math.cos(a)
    # blender equirect lookup
    su = (0.5 - np.arctan2(ry, rx) / (2 * math.pi)) % 1.0
    sv = 0.5 + np.arcsin(np.clip(bz, -1, 1)) / math.pi
    sx = np.clip((su * w).astype(int), 0, w - 1)
    sy = np.clip((sv * h).astype(int), 0, h - 1)
    out = src[sy, sx]
    lum = out @ LUM
    scale = float(np.percentile(lum, 99.0))
    enc = (srgb_encode(np.clip(out / scale, 0, 1)) * 255 + 0.5).astype(np.uint8)
    Image.fromarray(enc, "RGB").save(os.path.join(BUILD, "exterior.jpg"), quality=86)
    print(f"background {W}x{H} scale {scale:.3f}")
    return {"file": "exterior.jpg", "intensity": scale}


if not args.skip_bg:
    bg = build_background()
    if bg:
        manifest["background"] = bg

json.dump(manifest, open(man_path, "w"), indent=1)
print("manifest updated")
