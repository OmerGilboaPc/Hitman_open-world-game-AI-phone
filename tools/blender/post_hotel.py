"""
Post-process the hotel bake (run after build_hotel.py):

1. Lightmaps: dilate empty texels, denoise (OIDN), encode each atlas to 8-bit sRGB PNG with a
   per-atlas scale (runtime lightMapIntensity = scale * pi).
2. Exterior backdrop: the CC0 HDRI used as the Cycles world, re-projected to the three.js equirect
   convention with the bake's world rotation (same as the M1 lobby).

The character light grid is computed by build_hotel.py itself (light_grid.json).

Usage: python -W ignore tools/blender/post_hotel.py [--skip-bg] [--atlases a,b]
"""
import bpy  # noqa: F401  (must be imported before mathutils)
import argparse
import json
import math
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from oidn_denoise import denoise  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
BUILD = os.path.join(ROOT, "build", "hotel")
SRC = os.path.join(ROOT, "asset-src")

ap = argparse.ArgumentParser()
ap.add_argument("--skip-bg", action="store_true")
ap.add_argument("--atlases", default="")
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
only = set(a for a in args.atlases.split(",") if a)
for atlas in sorted(manifest["lightmaps"].keys()):
    if only and atlas not in only:
        continue
    rawf = os.path.join(BUILD, f"lm_{atlas}_raw.npy")
    if not os.path.exists(rawf):
        print(f"lightmap {atlas}: no raw bake, skipped")
        continue
    raw = np.load(rawf).astype(np.float32)
    res = raw.shape[0]
    filled = dilate(raw, 16)
    den = np.maximum(denoise(np.ascontiguousarray(filled)), 0)
    lum = den @ LUM
    lit = lum[lum > 1e-5]
    if lit.size == 0:
        lit = np.array([1.0], np.float32)
    # keep 99.7% unclipped, but never let a few emitter-adjacent hot spots squash the atlas
    scale = max(1e-4, min(float(np.percentile(lit, 99.7)) * 1.15, float(np.percentile(lit, 90)) * 6.0))
    enc = srgb_encode(np.clip(den / scale, 0, 1))
    img = (enc * 255 + 0.5).astype(np.uint8)
    Image.fromarray(img, "RGB").save(os.path.join(BUILD, "gltf", f"lm_{atlas}.png"), optimize=True)
    manifest["lightmaps"][atlas].update({"file": f"lm_{atlas}.png", "scale": round(scale, 5)})
    cover = float((raw.max(axis=2) > 1e-6).mean())
    print(f"lightmap {atlas}: {res}px coverage {cover:.3f} scale {scale:.3f} mean {float(lum.mean()):.3f}")


# ---------------------------------------------------------------- zone exposure grades
# Per-zone exposure applied at runtime to baked light + reflections (like grading each room).
# Chosen from the software-rendered review: white-tiled kitchen/staff areas read washed out,
# walnut-panelled first floor and guest rooms read too dark, next to the lobby benchmark.
GAIN = {"kitchen": 0.62, "service": 0.8, "housekeeping": 0.9, "upper": 1.9, "room101": 1.6, "room102": 1.7,
        "suite": 1.5, "bar": 1.3}
for z, zd in manifest["zones"].items():
    zd["gain"] = GAIN.get(z, 1.0)


# ---------------------------------------------------------------- 2. exterior backdrop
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
    Image.fromarray(enc, "RGB").save(os.path.join(BUILD, "gltf", "exterior.jpg"), quality=86)
    print(f"background {W}x{H} scale {scale:.3f}")
    return {"file": "exterior.jpg", "intensity": scale}



if not args.skip_bg:
    bgm = build_background()
    if bgm:
        manifest["background"] = bgm

json.dump(manifest, open(man_path, "w"), indent=1)
print("manifest updated")
