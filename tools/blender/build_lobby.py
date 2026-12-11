"""
Hotel Aurelian - Grand Lobby builder (Milestone 1 vertical slice).

Builds the lobby architecture procedurally in Blender, dresses it with CC0 Poly Haven furniture,
lights it, bakes denoised lightmaps with Cycles, renders an interior reflection probe, and exports:

  build/lobby/lobby.glb            (geometry + PBR materials, TEXCOORD_1 = lightmap UVs)
  build/lobby/lm_<atlas>.png       (lightmaps, sRGB-encoded, scale stored in manifest)
  build/lobby/probe.hdr            (equirect interior radiance probe for reflections / IBL)
  build/lobby/manifest.json        (lightmap assignment, colliders, walkable floors, spawns, NPCs)

tools/optimize-assets.mjs then compresses these into public/assets/lobby/.

Coordinates: authored in Blender (Z up, metres). Exported data is converted to the game's
Y-up space: game = (bx, bz, -by).

Usage:
  python tools/blender/build_lobby.py [--quick] [--samples N] [--lm 2048] [--preview]
"""
import argparse
import glob
import json
import math
import os
import random
import subprocess
import sys
import time

import bpy  # noqa: E402,F401  (must be imported before bmesh)
import bmesh
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from oidn_denoise import denoise  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--quick", action="store_true", help="low-res, low-sample bake for iteration")
ap.add_argument("--samples", type=int, default=192)
ap.add_argument("--lm", type=int, default=2048)
ap.add_argument("--no-bake", action="store_true")
ap.add_argument("--preview", action="store_true", help="also render Cycles preview stills")
ap.add_argument("--save-blend", action="store_true")
ap.add_argument("--uv-only", action="store_true", help="generate lightmap UVs, report, and exit")
args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
if args.quick:
    args.samples, args.lm = 24, 512

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.path.join(ROOT, "asset-src")
BUILD = os.path.join(ROOT, "build", "lobby")
TEXC = os.path.join(ROOT, "build", "texcache")
os.makedirs(BUILD, exist_ok=True)
os.makedirs(TEXC, exist_ok=True)
random.seed(1931)
T0 = time.time()


def log(*a):
    print(f"[{time.time() - T0:7.1f}s]", *a, flush=True)


bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"

# --------------------------------------------------------------------------------------------
# Dimensions (Blender coordinates)
# --------------------------------------------------------------------------------------------
X0, X1 = -14.0, 14.0      # hall interior x
Y0, Y1 = -10.0, 10.0      # hall interior y (south facade at Y0, reception wall at Y1)
H = 7.2                   # main ceiling height
COF = (-6.5, 6.5, -3.5, 3.5)  # central coffer x0,x1,y0,y1
HC = 8.0                  # coffer ceiling height
MZ = (-14.0, -6.0, 6.5, 10.0)  # mezzanine footprint
MZ_H = 4.0                # mezzanine floor level
MZ_T = 0.4                # slab thickness
ST_X = (-14.0, -11.8)     # stair width
ST_Y0 = -2.0              # stair foot
N_STEPS = 24
LOWER = 3.6               # stone wainscot height

# --------------------------------------------------------------------------------------------
# Texture preparation (resize / tint / roughness remap via ImageMagick, cached)
# --------------------------------------------------------------------------------------------


def prep(src, key, size=None, tint=None, level=None, gray=False):
    dst = os.path.join(TEXC, key + (".png" if src.endswith(".png") else ".jpg"))
    if os.path.exists(dst):
        return dst
    cmd = ["convert", src]
    if gray:
        cmd += ["-colorspace", "Gray"]
    if size:
        cmd += ["-resize", f"{size}x{size}"]
    if tint:
        cmd += ["-color-matrix", f"{tint[0]} 0 0 0 {tint[1]} 0 0 0 {tint[2]}"]
    if level:  # map [0,1] -> [a,b]
        a, b = level
        cmd += ["-fx", f"{a}+u*{b - a}"]
    cmd += ["-quality", "93", dst]
    subprocess.run(cmd, check=True)
    return dst


def acg(aid, kind):
    m = glob.glob(os.path.join(SRC, "ambientcg", aid, f"*_{kind}.jpg"))
    return m[0] if m else None


def ph(aid, kind):
    p = os.path.join(SRC, "polyhaven", "textures", aid, f"{aid}_{kind}.jpg")
    return p if os.path.exists(p) else None


_img_cache = {}


def load_img(path, noncolor=False):
    key = (path, noncolor)
    if key not in _img_cache:
        img = bpy.data.images.load(path)
        if noncolor:
            img.colorspace_settings.name = "Non-Color"
        _img_cache[key] = img
    return _img_cache[key]


def make_mat(name, color=None, normal=None, rough=None, metal=None, base=(0.8, 0.8, 0.8),
             rough_v=0.5, metal_v=0.0, emission=None, emission_strength=0.0, emission_color=None,
             alpha=None, transmission=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs[0], out.inputs[0])
    b.inputs["Base Color"].default_value = (*base, 1)
    b.inputs["Roughness"].default_value = rough_v
    b.inputs["Metallic"].default_value = metal_v
    if color:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = load_img(color)
        nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
    if normal:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = load_img(normal, True)
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(t.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    if rough:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = load_img(rough, True)
        nt.links.new(t.outputs["Color"], b.inputs["Roughness"])
    if metal:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = load_img(metal, True)
        nt.links.new(t.outputs["Color"], b.inputs["Metallic"])
    if emission:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = load_img(emission)
        nt.links.new(t.outputs["Color"], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = emission_strength
    elif emission_color:
        b.inputs["Emission Color"].default_value = (*emission_color, 1)
        b.inputs["Emission Strength"].default_value = emission_strength
    if alpha is not None:
        b.inputs["Alpha"].default_value = alpha
        m.surface_render_method = "BLENDED"
    if transmission:
        b.inputs["Transmission Weight"].default_value = transmission
    return m


def K(kelvin):
    """Approximate blackbody colour (linear RGB) for interior lighting."""
    t = kelvin / 100.0
    r = 1.0 if t <= 66 else min(1, 1.292936186 * ((t - 60) ** -0.1332047592))
    g = (0.390081579 * math.log(t) - 0.631841444) if t <= 66 else 1.129890861 * ((t - 60) ** -0.0755148492)
    b = 0 if t <= 19 else (1.0 if t >= 66 else 0.543206789 * math.log(t - 10) - 1.19625409)
    srgb = [max(0, min(1, c)) for c in (r, g, b)]
    return tuple(((c + 0.055) / 1.055) ** 2.4 for c in srgb)


log("preparing textures")
S2 = 2048 if not args.quick else 512
S1 = 1024 if not args.quick else 512

MAT = {}
MAT["floor"] = make_mat("M_FloorMarble",
                        color=prep(acg("Marble014", "Color"), "floor_col", S2),
                        normal=prep(acg("Marble014", "NormalGL"), "floor_nrm", S1),
                        rough=prep(acg("Marble014", "Roughness"), "floor_rgh", S1, gray=True, level=(0.06, 0.2)))
MAT["black"] = make_mat("M_BlackMarble",
                        color=prep(acg("Marble006", "Color"), "black_col", S1),
                        normal=prep(acg("Marble006", "NormalGL"), "black_nrm", S1),
                        rough=prep(acg("Marble006", "Roughness"), "black_rgh", S1, gray=True, level=(0.05, 0.18)))
MAT["white"] = make_mat("M_WhiteMarble",
                        color=prep(acg("Marble021", "Color"), "white_col", S1),
                        normal=prep(acg("Marble021", "NormalGL"), "white_nrm", S1),
                        rough=prep(acg("Marble021", "Roughness"), "white_rgh", S1, gray=True, level=(0.08, 0.25)))
MAT["desktop"] = make_mat("M_DeskMarble",
                          color=prep(acg("Marble016", "Color"), "desk_col", S1),
                          normal=prep(acg("Marble016", "NormalGL"), "desk_nrm", S1),
                          rough=prep(acg("Marble016", "Roughness"), "desk_rgh", S1, gray=True, level=(0.05, 0.16)))
MAT["trav"] = make_mat("M_WallStone",
                       color=prep(acg("Marble020", "Color"), "stone_col", S1, tint=(1.08, 1.04, 0.98)),
                       normal=prep(acg("Marble020", "NormalGL"), "stone_nrm", S1),
                       rough=prep(acg("Marble020", "Roughness"), "stone_rgh", S1, gray=True, level=(0.16, 0.32)))
MAT["joint"] = make_mat("M_Joint", base=(0.08, 0.07, 0.06), rough_v=0.9)
MAT["walnut"] = make_mat("M_Walnut",
                         color=prep(ph("black_walnut_veneer_01", "diff"), "walnut_col", S1),
                         normal=prep(ph("black_walnut_veneer_01", "nor_gl"), "walnut_nrm", S1),
                         rough=prep(ph("black_walnut_veneer_01", "rough"), "walnut_rgh", S1, gray=True, level=(0.25, 0.45)))
MAT["plaster"] = make_mat("M_Plaster",
                          color=prep(ph("white_plaster_02", "diff"), "plaster_col2", S1, tint=(1.14, 1.1, 1.02)),
                          normal=prep(ph("white_plaster_02", "nor_gl"), "plaster_nrm", 512),
                          rough_v=0.85)
MAT["ceiling"] = make_mat("M_Ceiling",
                          color=prep(ph("white_plaster_02", "diff"), "ceiling_col2", 512, tint=(1.18, 1.16, 1.1)),
                          rough_v=0.9)
MAT["brass"] = make_mat("M_Brass",
                        normal=prep(acg("Metal048A", "NormalGL"), "brass_nrm", 512),
                        rough=prep(acg("Metal048A", "Roughness"), "brass_rgh", 512, gray=True, level=(0.18, 0.32)),
                        base=(0.83, 0.62, 0.34), metal_v=1.0)
MAT["bronze"] = make_mat("M_Bronze",
                         normal=prep(acg("Metal048A", "NormalGL"), "brass_nrm", 512),
                         rough=prep(acg("Metal048A", "Roughness"), "bronze_rgh", 512, gray=True, level=(0.28, 0.42)),
                         base=(0.32, 0.22, 0.14), metal_v=1.0)
MAT["onyx"] = make_mat("M_OnyxBacklit",
                       color=prep(acg("Onyx007", "Color"), "onyx_col", S1),
                       emission=prep(acg("Onyx007", "Color"), "onyx_col", S1),
                       emission_strength=2.4, rough_v=0.08)
MAT["rug"] = make_mat("M_Rug",
                      color=prep(ph("poly_wool_herringbone", "diff"), "rug_col2", S1, tint=(0.24, 0.33, 0.36)),
                      normal=prep(ph("poly_wool_herringbone", "nor_gl"), "rug_nrm", S1),
                      rough_v=0.95)
MAT["runner"] = make_mat("M_Runner",
                         color=prep(ph("velour_velvet", "diff"), "runner_col", 512, tint=(0.62, 0.32, 0.3)),
                         normal=prep(ph("velour_velvet", "nor_gl"), "runner_nrm", 512),
                         rough_v=0.9)
MAT["mat"] = make_mat("M_EntranceMat",
                      color=prep(ph("poly_wool_herringbone", "diff"), "mat_col", 512, tint=(0.22, 0.2, 0.19)),
                      rough_v=1.0)
MAT["paving"] = make_mat("M_Paving",
                         color=prep(acg("Travertine009", "Color"), "paving_col", 512, tint=(0.62, 0.62, 0.64)),
                         rough_v=0.75)
MAT["glass"] = make_mat("M_Glass", base=(0.9, 0.95, 0.95), rough_v=0.03, alpha=0.12, transmission=1.0)
MAT["steel"] = make_mat("M_ElevatorBronze",
                        normal=prep(acg("Metal048A", "NormalGL"), "brass_nrm", 512),
                        rough=prep(acg("Metal048A", "Roughness"), "steel_rgh", 512, gray=True, level=(0.22, 0.38)),
                        base=(0.55, 0.42, 0.3), metal_v=1.0)
MAT["led"] = make_mat("M_LedWarm", base=(1, 0.85, 0.65), emission_color=(1.0, 0.78, 0.5), emission_strength=12)
MAT["button"] = make_mat("M_ButtonGlow", base=(1, 0.9, 0.7), emission_color=(1.0, 0.85, 0.6), emission_strength=6)
MAT["downlight"] = make_mat("M_Downlight", base=(1, 0.95, 0.85), emission_color=(1.0, 0.82, 0.6), emission_strength=25)
MAT["sconce"] = make_mat("M_SconceGlass", base=(1, 0.93, 0.82), emission_color=(1.0, 0.8, 0.55), emission_strength=8,
                         rough_v=0.4)
MAT["cord"] = make_mat("M_Cord", base=(0.02, 0.02, 0.02), rough_v=0.5)

# --------------------------------------------------------------------------------------------
# Mesh builder
# --------------------------------------------------------------------------------------------
BUILDERS = {}
COLLIDERS = []     # game-space AABBs
OBJ_INFO = {}      # object name -> dict(atlas=..., ...)


class MB:
    """Accumulates world-space quads/polys with UV0 for one (object, material)."""

    def __init__(self, name, mat, atlas, weld=True):
        self.name, self.mat, self.atlas, self.weld = name, mat, atlas, weld
        self.verts, self.faces, self.uvs = [], [], []

    def poly(self, pts, uvs):
        i = len(self.verts)
        self.verts.extend(pts)
        self.faces.append(list(range(i, i + len(pts))))
        self.uvs.append(uvs)

    def quad(self, o, U, V, u0, u1, v0, v1, tile=1.0, off=(0, 0), rot=0, uvfun=None):
        """Quad on plane o + u*U + v*V (U,V unit vectors); normal = U x V. UVs in world units / tile."""
        o, U, V = Vector(o), Vector(U), Vector(V)
        pts = [o + U * u0 + V * v0, o + U * u1 + V * v0, o + U * u1 + V * v1, o + U * u0 + V * v1]
        if uvfun:
            uvs = [uvfun(p, uu, vv) for p, uu, vv in zip(pts, (u0, u1, u1, u0), (v0, v0, v1, v1))]
        else:
            uvs = []
            for uu, vv in ((u0, v0), (u1, v0), (u1, v1), (u0, v1)):
                a, b = uu / tile, vv / tile
                if rot == 1:
                    a, b = b, -a
                uvs.append((a + off[0], b + off[1]))
        self.poly(pts, uvs)

    def box(self, mn, mx, tile=1.0, off=(0, 0), skip=(), rot_sides=False):
        x0, y0, z0 = mn
        x1, y1, z1 = mx
        X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))
        r = 1 if rot_sides else 0
        if "+z" not in skip:
            self.quad((0, 0, z1), X, Y, x0, x1, y0, y1, tile, off)
        if "-z" not in skip:
            self.quad((0, 0, z0), Y, X, y0, y1, x0, x1, tile, off)
        if "-y" not in skip:
            self.quad((0, y0, 0), X, Z, x0, x1, z0, z1, tile, off, r)
        if "+y" not in skip:
            self.quad((0, y1, 0), -X, Z, -x1, -x0, z0, z1, tile, off, r)
        if "+x" not in skip:
            self.quad((x1, 0, 0), Y, Z, y0, y1, z0, z1, tile, off, r)
        if "-x" not in skip:
            self.quad((x0, 0, 0), -Y, Z, -y1, -y0, z0, z1, tile, off, r)

    def build(self):
        me = bpy.data.meshes.new(self.name)
        me.from_pydata([tuple(v) for v in self.verts], [], self.faces)
        uv = me.uv_layers.new(name="UVMap")
        k = 0
        for f, fuv in zip(me.polygons, self.uvs):
            for li, u in zip(f.loop_indices, fuv):
                uv.data[li].uv = u
        me.materials.append(self.mat)
        ob = bpy.data.objects.new(self.name, me)
        scene.collection.objects.link(ob)
        if self.weld:
            bm = bmesh.new()
            bm.from_mesh(me)
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0004)
            bm.to_mesh(me)
            bm.free()
        me.validate()
        OBJ_INFO[ob.name] = {"atlas": self.atlas}
        return ob


def mb(key, mat, atlas):
    """Get or create the builder for (key)."""
    if key not in BUILDERS:
        BUILDERS[key] = MB(key, MAT[mat], atlas)
    return BUILDERS[key]


def collide(mn, mx, shrink=0.0, kind="solid"):
    """Register a Blender-space AABB as a game-space collider."""
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    s = shrink
    COLLIDERS.append({"min": [round(x0 + s, 3), round(z0, 3), round(-y1 + s, 3)],
                      "max": [round(x1 - s, 3), round(z1, 3), round(-y0 - s, 3)], "kind": kind})


def subtract_rects(u0, u1, v0, v1, holes):
    """Split rectangle minus rectangular holes into rectangles (grid decomposition)."""
    us = sorted({u0, u1, *[h[0] for h in holes], *[h[1] for h in holes]})
    vs = sorted({v0, v1, *[h[2] for h in holes], *[h[3] for h in holes]})
    us = [u for u in us if u0 <= u <= u1]
    vs = [v for v in vs if v0 <= v <= v1]
    cells = []
    for i in range(len(us) - 1):
        for j in range(len(vs) - 1):
            cu, cv = (us[i] + us[i + 1]) / 2, (vs[j] + vs[j + 1]) / 2
            if any(h[0] <= cu <= h[1] and h[2] <= cv <= h[3] for h in holes):
                continue
            cells.append([us[i], us[i + 1], vs[j], vs[j + 1]])
    # merge vertically adjacent cells with same u-span
    merged = True
    while merged:
        merged = False
        for a in cells:
            for b in cells:
                if a is not b and a[0] == b[0] and a[1] == b[1] and abs(a[3] - b[2]) < 1e-6:
                    a[3] = b[3]
                    cells.remove(b)
                    merged = True
                    break
            if merged:
                break
    return cells


def hash01(*k):
    r = random.Random(hash(k) & 0xFFFFFFFF)
    return r.random()


def panel_wall(name, mat, atlas, o, U, V, u0, u1, v0, v1, pw, ph, holes=(), joint=0.005,
               tile=None, jitter=True, stagger=True):
    """Cladding panels with recessed joints. Panels use per-panel random UV offsets (stone variation)."""
    o, U, V = Vector(o), Vector(U), Vector(V)
    N = U.cross(V)
    pan = mb(name, mat, atlas)
    jnt = mb(name + "_joint", "joint", atlas)
    tile = tile or max(pw, ph) * 1.6
    for r in subtract_rects(u0, u1, v0, v1, holes):
        jnt.quad(o - N * 0.008, U, V, r[0], r[1], r[2], r[3], 4.0)
        row0 = math.floor((r[2] - v0) / ph)
        row1 = math.ceil((r[3] - v0) / ph)
        for row in range(row0, row1):
            sh = (pw * 0.5) if (stagger and row % 2) else 0.0
            c0 = math.floor((r[0] - u0 + sh) / pw) - 1
            c1 = math.ceil((r[1] - u0 + sh) / pw) + 1
            for col in range(c0, c1):
                cu0 = u0 + col * pw - sh
                cu1 = cu0 + pw
                cv0 = v0 + row * ph
                cv1 = cv0 + ph
                a0, a1 = max(cu0, r[0]), min(cu1, r[1])
                b0, b1 = max(cv0, r[2]), min(cv1, r[3])
                if a1 - a0 < 0.01 or b1 - b0 < 0.01:
                    continue
                j = joint / 2
                a0i = a0 + (j if abs(a0 - cu0) < 1e-6 else 0)
                a1i = a1 - (j if abs(a1 - cu1) < 1e-6 else 0)
                b0i = b0 + (j if abs(b0 - cv0) < 1e-6 else 0)
                b1i = b1 - (j if abs(b1 - cv1) < 1e-6 else 0)
                off = (hash01(name, row, col, 1), hash01(name, row, col, 2)) if jitter else (0, 0)
                pan.quad(o, U, V, a0i, a1i, b0i, b1i, tile, off)


def plain_wall(name, mat, atlas, o, U, V, u0, u1, v0, v1, holes=(), tile=3.0):
    b = mb(name, mat, atlas)
    for r in subtract_rects(u0, u1, v0, v1, holes):
        b.quad(o, U, V, r[0], r[1], r[2], r[3], tile)


def floor_tiles(name, mat, atlas, x0, x1, y0, y1, z, size, tex_tile=None):
    """Large-format slabs: connected grid (for continuous lightmap), per-slab UV offset + rotation."""
    b = mb(name, mat, atlas)
    tex_tile = tex_tile or size
    nx, ny = max(1, round((x1 - x0) / size)), max(1, round((y1 - y0) / size))
    sx, sy = (x1 - x0) / nx, (y1 - y0) / ny
    for i in range(nx):
        for j in range(ny):
            ax, bx = x0 + i * sx, x0 + (i + 1) * sx
            ay, by = y0 + j * sy, y0 + (j + 1) * sy
            ox, oy = hash01(name, i, j, 3), hash01(name, i, j, 4)
            rot = int(hash01(name, i, j, 5) * 4)

            def uvf(p, uu, vv, ax=ax, ay=ay, ox=ox, oy=oy, rot=rot):
                lu, lv = (p.x - ax) / tex_tile, (p.y - ay) / tex_tile
                for _ in range(rot):
                    lu, lv = lv, -lu
                return (lu + ox, lv + oy)
            b.quad((0, 0, z), (1, 0, 0), (0, 1, 0), ax, bx, ay, by, uvfun=uvf)


def cylinder(name, mat, atlas, cx, cy, z0, z1, r, seg=40, tile=1.0, caps=True):
    b = mb(name, mat, atlas)
    circ = 2 * math.pi * r
    for i in range(seg):
        a0, a1 = 2 * math.pi * i / seg, 2 * math.pi * (i + 1) / seg
        p0 = Vector((cx + r * math.cos(a0), cy + r * math.sin(a0), z0))
        p1 = Vector((cx + r * math.cos(a1), cy + r * math.sin(a1), z0))
        u0, u1 = circ * i / seg / tile, circ * (i + 1) / seg / tile
        b.poly([p0, p1, p1 + Vector((0, 0, z1 - z0)), p0 + Vector((0, 0, z1 - z0))],
               [(u0, z0 / tile), (u1, z0 / tile), (u1, z1 / tile), (u0, z1 / tile)])
    if caps:
        top = [Vector((cx + r * math.cos(2 * math.pi * i / seg), cy + r * math.sin(2 * math.pi * i / seg), z1))
               for i in range(seg)]
        b.poly(top, [((p.x) / tile, (p.y) / tile) for p in top])
        bot = [Vector((p.x, p.y, z0)) for p in reversed(top)]
        b.poly(bot, [((p.x) / tile, (p.y) / tile) for p in bot])


def disk(name, mat, atlas, cx, cy, z, r0, r1, seg=96, tile=1.0, up=True):
    """Flat annulus (r0>0) or disk (r0==0) facing +Z (or -Z)."""
    b = mb(name, mat, atlas)
    for i in range(seg):
        a0, a1 = 2 * math.pi * i / seg, 2 * math.pi * (i + 1) / seg
        pts = [Vector((cx + r0 * math.cos(a0), cy + r0 * math.sin(a0), z)),
               Vector((cx + r1 * math.cos(a0), cy + r1 * math.sin(a0), z)),
               Vector((cx + r1 * math.cos(a1), cy + r1 * math.sin(a1), z)),
               Vector((cx + r0 * math.cos(a1), cy + r0 * math.sin(a1), z))]
        if r0 == 0:
            pts = pts[1:]
        if not up:
            pts = list(reversed(pts))
        b.poly(pts, [(p.x / tile, p.y / tile) for p in pts])


X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)
NX, NY = (-1, 0, 0), (0, -1, 0)

# --------------------------------------------------------------------------------------------
# FLOORS
# --------------------------------------------------------------------------------------------
log("building architecture")
floor_tiles("Floor_Field", "floor", "A", X0, X1, Y0, Y1, 0.0, 1.2)
# central medallion under the chandelier: black ring + white disk + black inner ring
disk("Floor_Inlay_Black", "black", "A", 0, 0, 0.004, 3.05, 3.35, tile=1.5)
disk("Floor_Inlay_White", "white", "A", 0, 0, 0.004, 0.75, 3.05, tile=2.0)
disk("Floor_Inlay_Black", "black", "A", 0, 0, 0.004, 0.0, 0.75, tile=1.5)
# black marble border band framing the lounges / circulation
for (bx0, bx1, by0, by1) in [(-12.2, -6.2, -8.6, -1.6), (6.9, 12.0, -8.8, -4.4)]:
    w = 0.22
    b = mb("Floor_Inlay_Black", "black", "A")
    b.box((bx0, by0, 0), (bx1, by0 + w, 0.004), 1.5, skip=("-z",))
    b.box((bx0, by1 - w, 0), (bx1, by1, 0.004), 1.5, skip=("-z",))
    b.box((bx0, by0 + w, 0), (bx0 + w, by1 - w, 0.004), 1.5, skip=("-z",))
    b.box((bx1 - w, by0 + w, 0), (bx1, by1 - w, 0.004), 1.5, skip=("-z",))
# lounge rug
mb("Rug_Lounge", "rug", "A").box((-11.7, -7.9, 0.0), (-6.7, -2.3, 0.012), 1.2, skip=("-z",))
# entrance mat
mb("Mat_Entrance", "mat", "A").box((-2.2, -9.7, 0.0), (2.2, -8.0, 0.01), 1.0, skip=("-z",))
# exterior paving + kerb (visible through the facade)
floor_tiles("Exterior_Paving", "paving", "A", -30, 30, -26, -10.35, -0.15, 1.5)
mb("Exterior_Step", "paving", "A").box((-14.0, -10.35, -0.15), (14.0, -10.0, 0.0), 1.5, skip=("-z", "+y"))

# --------------------------------------------------------------------------------------------
# WALLS
# --------------------------------------------------------------------------------------------
# hole lists in wall-local (u,v) coordinates
# North wall (y=Y1), U=+X, V=+Z, normal -Y
N_HOLES_LOW = [(-7.2, 7.2, 0, LOWER),        # reception feature zone (walnut + onyx)
               (7.8, 9.0, 0, 2.3)]           # staff door
o_n = (0, Y1, 0)
panel_wall("Wall_Travertine", "trav", "B", o_n, X, Z, X0, X1, 0, LOWER, 1.2, 0.6, N_HOLES_LOW + [(-14, -6, 3.6, 4.0)])
plain_wall("Wall_Plaster", "plaster", "B", o_n, X, Z, X0, X1, LOWER, H,
           holes=[(-11.0, -9.4, LOWER, 6.4), (-14, -6, LOWER, MZ_H + 1.2)])
# mezzanine level stone on north wall (wainscot above mezzanine floor)
panel_wall("Wall_Travertine", "trav", "B", o_n, X, Z, X0, MZ[1], MZ_H, MZ_H + 1.2, 1.2, 0.6,
           [(-11.0, -9.4, MZ_H, 6.4)])
# West wall (x=X0), U=+Y, V=+Z, normal +X
o_w = (X0, 0, 0)
W_HOLES = [(7.6, 9.4, 0, 2.8)]  # bar entrance under mezzanine
panel_wall("Wall_Travertine", "trav", "B", o_w, Y, Z, Y0, Y1, 0, LOWER, 1.2, 0.6, W_HOLES + [(6.5, 10, 3.6, 4.0)])
plain_wall("Wall_Plaster", "plaster", "B", o_w, Y, Z, Y0, Y1, LOWER, H, holes=[(6.5, 10, LOWER, MZ_H + 1.2)])
panel_wall("Wall_Travertine", "trav", "B", o_w, Y, Z, MZ[2], Y1, MZ_H, MZ_H + 1.2, 1.2, 0.6)
# East wall (x=X1), U=-Y, V=+Z, normal -X  (u = -y)
o_e = (X1, 0, 0)
ELEV_Y = [-5.0, -1.5, 2.0]
E_HOLES = [(-y - 0.65, -y + 0.65, 0, 2.55) for y in ELEV_Y] + [(-8.2, -5.2, 0, 3.0)]  # elevators + restaurant
panel_wall("Wall_Travertine", "trav", "B", o_e, NY, Z, -Y1, -Y0, 0, LOWER, 1.2, 0.6, E_HOLES)
plain_wall("Wall_Plaster", "plaster", "B", o_e, NY, Z, -Y1, -Y0, LOWER, H)
# South facade (y=Y0), U=-X, V=+Z, normal +Y: corner piers + spandrel above glazing
o_s = (0, Y0, 0)
plain_wall("Wall_Plaster", "plaster", "B", o_s, NX, Z, -X1, -X0, 6.6, H)
panel_wall("Wall_Travertine", "trav", "B", o_s, NX, Z, -X1, -13.6, 0, 6.6, 1.2, 0.6)
panel_wall("Wall_Travertine", "trav", "B", o_s, NX, Z, 13.6, -X0, 0, 6.6, 1.2, 0.6)

# wall colliders (thick slabs outside the interior)
collide((X0 - 0.5, Y0 - 0.5, 0), (X0, Y1 + 0.5, 12))
collide((X1, Y0 - 0.5, 0), (X1 + 0.5, Y1 + 0.5, 12))
collide((X0 - 0.5, Y1, 0), (X1 + 0.5, Y1 + 0.5, 12))
collide((X0 - 0.5, Y0 - 0.5, 0), (X1 + 0.5, Y0, 12))   # facade glass (closed doors in M1)

# --- reception feature wall: walnut flanks + backlit onyx -----------------------------------
panel_wall("Wall_Walnut", "walnut", "B", (0, Y1 - 0.02, 0), X, Z, -7.2, -4.35, 0, LOWER, 0.95, LOWER,
           stagger=False, tile=2.4)
panel_wall("Wall_Walnut", "walnut", "B", (0, Y1 - 0.02, 0), X, Z, 4.35, 7.2, 0, LOWER, 0.95, LOWER,
           stagger=False, tile=2.4)
panel_wall("Wall_Walnut", "walnut", "B", (0, Y1 - 0.02, 0), X, Z, -4.35, 4.35, 0, 0.9, 1.45, 0.9,
           stagger=False, tile=2.4)
plain_wall("Wall_Backing", "joint", "B", o_n, X, Z, -7.2, 7.2, 0.0, LOWER)
onyx = mb("Onyx_Backlit", "onyx", None)
for k in range(4):  # four book-matched onyx slabs
    a0 = -4.2 + k * 2.1
    onyx.quad((0, Y1 - 0.03, 0), X, Z, a0 + 0.004, a0 + 2.1 - 0.004, 0.9, 5.0, tile=2.3,
              off=(0.13 * k, 0.07 * k))
br = mb("Trim_Brass", "brass", "B")
br.box((-4.32, Y1 - 0.09, 0.82), (4.32, Y1 - 0.01, 0.9), 0.5)      # bottom
br.box((-4.32, Y1 - 0.09, 5.0), (4.32, Y1 - 0.01, 5.08), 0.5)      # top
br.box((-4.32, Y1 - 0.09, 0.82), (-4.2, Y1 - 0.01, 5.08), 0.5)     # left
br.box((4.2, Y1 - 0.09, 0.82), (4.32, Y1 - 0.01, 5.08), 0.5)       # right

# --- skirting, string course, cornice ---------------------------------------------------------
sk = mb("Skirting_Black", "black", "B")
sc = mb("StringCourse", "white", "B")
co = mb("Cornice", "ceiling", "B")
def _segs(a0, a1, cuts):
    out, cur = [], a0
    for c0, c1 in sorted(cuts):
        if c0 > cur:
            out.append((cur, c0))
        cur = max(cur, c1)
    if cur < a1:
        out.append((cur, a1))
    return out


_ecuts = [(y - 0.97, y + 0.97) for y in ELEV_Y] + [(5.1, 8.3)]
runs = []  # (axis, fixed, a0, a1, inward normal sign, parts)
UPLIGHTS = []
for a, b_ in _segs(X0, X1, [(-7.2, 7.2), (7.72, 9.08)]):
    runs.append(("x", Y1, a, b_, -1, "k"))
for a, b_ in _segs(X0, X1, [(-14, -6)]):
    runs.append(("x", Y1, a, b_, -1, "s"))
runs += [("x", Y1, X0, X1, -1, "c"), ("x", Y0, X0, X1, 1, "c")]
for a, b_ in _segs(Y0, Y1, [(7.52, 9.48)]):
    runs.append(("y", X0, a, b_, 1, "k"))
for a, b_ in _segs(Y0, Y1, [(6.5, 10)]):
    runs.append(("y", X0, a, b_, 1, "s"))
runs.append(("y", X0, Y0, Y1, 1, "c"))
for a, b_ in _segs(Y0, Y1, _ecuts):
    runs.append(("y", X1, a, b_, -1, "ks"))
runs.append(("y", X1, Y0, Y1, -1, "c"))
for ax, f, a0, a1, s, parts in runs:
    def bx(z0, z1, d, mbld, a0=a0, a1=a1, f=f, s=s, ax=ax):
        if ax == "x":
            ya, yb = sorted((f, f + s * d))
            mbld.box((a0, ya, z0), (a1, yb, z1), 1.0)
        else:
            xa, xb = sorted((f, f + s * d))
            mbld.box((xa, a0, z0), (xb, a1, z1), 1.0)
    if "k" in parts:
        bx(0, 0.14, 0.018, sk)
    if "s" in parts:
        bx(LOWER - 0.02, LOWER + 0.12, 0.045, sc)
        UPLIGHTS.append((ax, f, a0, a1, s))
        strip = mb("Uplight_LED", "led", None)
        if ax == "x":
            ya_, yb_ = sorted((f + s * 0.012, f + s * 0.035))
            strip.box((a0, ya_, LOWER + 0.12), (a1, yb_, LOWER + 0.124), 1.0, skip=("-z",))
        else:
            xa_, xb_ = sorted((f + s * 0.012, f + s * 0.035))
            strip.box((xa_, a0, LOWER + 0.12), (xb_, a1, LOWER + 0.124), 1.0, skip=("-z",))
    if "c" in parts:
        bx(H - 0.32, H, 0.10, co)
        bx(H - 0.14, H, 0.22, co)

# --------------------------------------------------------------------------------------------
# CEILING with central coffer + cove lighting
# --------------------------------------------------------------------------------------------
ceil = mb("Ceiling", "ceiling", "B")
cx0, cx1, cy0, cy1 = COF
for r in subtract_rects(X0, X1, Y0, Y1, [(cx0, cx1, cy0, cy1)]):
    ceil.quad((0, 0, H), Y, X, r[2], r[3], r[0], r[1], 3.0)  # facing down: U=Y, V=X -> normal -Z
ceil.quad((0, 0, HC), Y, X, cy0, cy1, cx0, cx1, 3.0)
# coffer side walls (facing inward)
ceil.quad((0, cy0, 0), NX, Z, -cx1, -cx0, H, HC, 3.0)
ceil.quad((0, cy1, 0), X, Z, cx0, cx1, H, HC, 3.0)
ceil.quad((cx0, 0, 0), Y, Z, cy0, cy1, H, HC, 3.0)
ceil.quad((cx1, 0, 0), NY, Z, -cy1, -cy0, H, HC, 3.0)
# downstand beam with cove ledge around the coffer opening
dw = mb("Coffer_Beam", "ceiling", "B")
d, lip = 0.35, 0.18
dw.box((cx0, cy0, H - 0.28), (cx1, cy0 + d, H), 1.5, skip=("+z",))
dw.box((cx0, cy1 - d, H - 0.28), (cx1, cy1, H), 1.5, skip=("+z",))
dw.box((cx0, cy0 + d, H - 0.28), (cx0 + d, cy1 - d, H), 1.5, skip=("+z",))
dw.box((cx1 - d, cy0 + d, H - 0.28), (cx1, cy1 - d, H), 1.5, skip=("+z",))
# upstand lip hides the LED strip
dw.box((cx0 + d - 0.06, cy0 + d - 0.06, H), (cx1 - d + 0.06, cy0 + d, H + lip), 1.5)
dw.box((cx0 + d - 0.06, cy1 - d, H), (cx1 - d + 0.06, cy1 - d + 0.06, H + lip), 1.5)
dw.box((cx0 + d - 0.06, cy0 + d, H), (cx0 + d, cy1 - d, H + lip), 1.5)
dw.box((cx1 - d, cy0 + d, H), (cx1 - d + 0.06, cy1 - d, H + lip), 1.5)
led = mb("Cove_LED", "led", None)
for (a, b_) in [((cx0 + 0.05, cy0 + 0.05), (cx1 - 0.05, cy0 + d - 0.08)),
                ((cx0 + 0.05, cy1 - d + 0.08), (cx1 - 0.05, cy1 - 0.05))]:
    led.box((a[0], a[1], H + 0.002), (b_[0], b_[1], H + 0.02), 1.0, skip=("-z",))
for (a, b_) in [((cx0 + 0.05, cy0 + d), (cx0 + d - 0.08, cy1 - d)),
                ((cx1 - d + 0.08, cy0 + d), (cx1 - 0.05, cy1 - d))]:
    led.box((a[0], a[1], H + 0.002), (b_[0], b_[1], H + 0.02), 1.0, skip=("-z",))

# recessed downlights (emissive discs) on the main ceiling
DOWNLIGHTS = []
for x in np.arange(-12.0, 12.01, 3.0):
    for y in np.arange(-8.0, 8.01, 3.2):
        if cx0 - 0.6 < x < cx1 + 0.6 and cy0 - 0.6 < y < cy1 + 0.6:
            continue
        if MZ[0] <= x <= MZ[1] and MZ[2] - 0.3 <= y <= MZ[3]:
            continue
        DOWNLIGHTS.append((float(x), float(y), H))
for x in (-12.5, -9.5, -7.0):
    for y in (7.4, 9.0):
        DOWNLIGHTS.append((x, y, MZ_H - MZ_T))
for x, y, z in DOWNLIGHTS:
    disk("Downlight_Trim", "brass", None, x, y, z - 0.004, 0.07, 0.1, seg=24, up=False)
    disk("Downlight_Lens", "downlight", None, x, y, z - 0.006, 0.0, 0.07, seg=24, up=False)

# --------------------------------------------------------------------------------------------
# COLUMNS
# --------------------------------------------------------------------------------------------
COLS = [(cx0, cy0), (cx1, cy0), (cx0, cy1), (cx1, cy1)]
for (x, y) in COLS:
    cylinder("Columns_Marble", "white", "B", x, y, 0.28, H - 0.28 - 0.25, 0.45, tile=1.4, caps=False)
    cylinder("Columns_Brass", "brass", None, x, y, 0.0, 0.28, 0.5, tile=0.5)
    cylinder("Columns_Brass", "brass", None, x, y, H - 0.28 - 0.25, H - 0.28, 0.52, tile=0.5)
    collide((x - 0.5, y - 0.5, 0), (x + 0.5, y + 0.5, H))
# slender column supporting the mezzanine corner
cylinder("Columns_Marble", "white", "B", -6.35, 6.85, 0.0, MZ_H - MZ_T, 0.22, tile=1.4, caps=False)
collide((-6.6, 6.6, 0), (-6.1, 7.1, MZ_H - MZ_T))

# --------------------------------------------------------------------------------------------
# RECEPTION DESK
# --------------------------------------------------------------------------------------------
dx0, dx1, dfy = -4.5, 4.5, 6.4
wal = mb("Desk_Walnut", "walnut", "B")
wal.box((dx0, dfy, 0.1), (dx1, dfy + 0.4, 1.08), 1.2, skip=("+z",), rot_sides=False)
wal.box((dx0, dfy + 0.4, 0.0), (dx0 + 0.05, 7.45, 1.08), 1.2)
wal.box((dx1 - 0.05, dfy + 0.4, 0.0), (dx1, 7.45, 1.08), 1.2)
wal.box((dx0 + 0.05, 7.35, 0.0), (dx1 - 0.05, 7.45, 0.72), 1.2)
mb("Desk_Plinth", "black", "B").box((dx0 + 0.05, dfy + 0.08, 0.0), (dx1 - 0.05, dfy + 0.4, 0.1), 1.0)
top = mb("Desk_Top", "desktop", "B")
top.box((dx0 - 0.1, dfy - 0.12, 1.08), (dx1 + 0.1, dfy + 0.5, 1.13), 1.4)
top.box((dx0 + 0.05, dfy + 0.4, 0.72), (dx1 - 0.05, 7.45, 0.76), 1.4)
for xi in np.arange(dx0 + 1.5, dx1 - 0.1, 1.5):
    br.box((xi - 0.012, dfy - 0.004, 0.16), (xi + 0.012, dfy, 1.03), 0.5)
br.box((dx0, dfy - 0.004, 1.03), (dx1, dfy, 1.045), 0.5)
mb("Desk_Underglow", "led", None).box((dx0 + 0.1, dfy + 0.02, 0.095), (dx1 - 0.1, dfy + 0.08, 0.1), 1.0)
collide((dx0 - 0.1, dfy - 0.12, 0), (dx1 + 0.1, dfy + 0.5, 1.13))
collide((dx0, dfy, 0), (dx0 + 0.05, 7.45, 1.1))
collide((dx1 - 0.05, dfy, 0), (dx1, 7.45, 1.1))

# brand lettering above the onyx
def text_mesh(name, body, size, loc, rot_x=math.pi / 2, rot_z=0.0, extrude=0.015, mat="brass",
              align="CENTER", spacing=1.0):
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = body
    cu.size = size
    cu.extrude = extrude
    cu.align_x = align
    cu.space_character = spacing
    ob = bpy.data.objects.new(name + "_tmp", cu)
    scene.collection.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = (rot_x, 0, rot_z)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    me.transform(ob.matrix_world)
    bpy.data.objects.remove(ob)
    o2 = bpy.data.objects.new(name, me)
    scene.collection.objects.link(o2)
    me.materials.clear()
    me.materials.append(MAT[mat])
    uv = me.uv_layers.new(name="UVMap")
    for l in me.loops:
        v = me.vertices[l.vertex_index].co
        uv.data[l.index].uv = (v.x * 2, v.z * 2)
    OBJ_INFO[o2.name] = {"atlas": None}
    return o2


text_mesh("Sign_Aurelian", "AURELIAN", 0.62, (0, Y1 - 0.06, 5.45), rot_z=0, spacing=1.35)
text_mesh("Sign_Est", "HOTEL  ·  EST. 1931", 0.16, (0, Y1 - 0.06, 6.22), spacing=1.4)
# signs: rotate so text faces into the room
text_mesh("Sign_Staff", "STAFF ONLY", 0.09, (8.4, Y1 - 0.03, 2.45), spacing=1.2)
text_mesh("Sign_Orangery", "THE ORANGERY", 0.2, (X1 - 0.03, 6.7, 3.3), rot_z=-math.pi / 2, spacing=1.3)
text_mesh("Sign_Bar", "BAR 31", 0.2, (X0 + 0.03, 8.5, 3.0), rot_z=math.pi / 2, spacing=1.3)
text_mesh("Sign_Rooms", "ROOMS 101 - 118", 0.12, (-10.2, Y1 - 0.03, 6.55), spacing=1.25)

# --------------------------------------------------------------------------------------------
# DOORS (closed in M1)
# --------------------------------------------------------------------------------------------
dr = mb("Doors_Walnut", "walnut", "B")
fr = mb("Door_Frames", "bronze", "B")


def door_north(x0, x1, z0, z1, double=False):
    dr.box((x0, Y1 - 0.06, z0), (x1, Y1, z1), 1.5, skip=("+y",))
    for (a, b_) in [((x0 - 0.08, x0), (z0, z1 + 0.08)), ((x1, x1 + 0.08), (z0, z1 + 0.08)),
                    ((x0, x1), (z1, z1 + 0.08))]:
        fr.box((a[0], Y1 - 0.1, b_[0]), (a[1], Y1, b_[1]), 0.5, skip=("+y",))
    hx = [(x0 + x1) / 2 - 0.08, (x0 + x1) / 2 + 0.08] if double else [x1 - 0.12]
    for h in hx:
        br.box((h - 0.012, Y1 - 0.12, z0 + 0.8), (h + 0.012, Y1 - 0.06, z0 + 1.3), 0.3)


door_north(7.8, 9.0, 0, 2.3)
door_north(-11.0, -9.4, MZ_H, 6.4, double=True)
# bar doors on west wall (u = +y)
dr.box((X0, 7.6, 0), (X0 + 0.06, 9.4, 2.8), 1.5, skip=("-x",))
fr.box((X0, 7.52, 0), (X0 + 0.1, 7.6, 2.88), 0.5, skip=("-x",))
fr.box((X0, 9.4, 0), (X0 + 0.1, 9.48, 2.88), 0.5, skip=("-x",))
fr.box((X0, 7.6, 2.8), (X0 + 0.1, 9.4, 2.88), 0.5, skip=("-x",))
for h in (8.42, 8.58):
    br.box((X0 + 0.06, h - 0.012, 0.8), (X0 + 0.12, h + 0.012, 1.6), 0.3)
# restaurant double glass doors on east wall (y 5.2..8.2)
fr.box((X1 - 0.1, 5.12, 0), (X1, 5.2, 3.08), 0.5, skip=("+x",))
fr.box((X1 - 0.1, 8.2, 0), (X1, 8.28, 3.08), 0.5, skip=("+x",))
fr.box((X1 - 0.1, 5.2, 3.0), (X1, 8.2, 3.08), 0.5, skip=("+x",))
fr.box((X1 - 0.08, 6.67, 0), (X1 - 0.02, 6.73, 3.0), 0.5, skip=("+x",))
fr.box((X1 - 0.08, 5.2, 0), (X1 - 0.02, 8.2, 0.12), 0.5, skip=("+x",))
gl = mb("Glass_Doors", "glass", None)
gl.quad((X1 - 0.05, 0, 0), NY, Z, -8.2, -5.2, 0.12, 3.0)
# dark vestibule behind restaurant glass
mb("Vestibule_Dark", "walnut", "B").box((X1 + 1.5, 5.0, 0), (X1 + 1.6, 8.4, 3.2), 1.5)
mb("Vestibule_Dark", "walnut", "B").box((X1, 5.0, 0), (X1 + 1.6, 5.1, 3.2), 1.5)
mb("Vestibule_Dark", "walnut", "B").box((X1, 8.3, 0), (X1 + 1.6, 8.4, 3.2), 1.5)
floor_tiles("Floor_Field", "floor", "A", X1, X1 + 1.5, 5.1, 8.3, 0.0, 1.2)
mb("Vestibule_Dark", "walnut", "B").box((X1, 5.0, 3.0), (X1 + 1.6, 8.4, 3.1), 1.5)

# elevators (east wall): recess, bronze doors, black marble portal, call buttons, indicators
el = mb("Elevator_Doors", "steel", "B")
po = mb("Elevator_Portal", "black", "B")
for y in ELEV_Y:
    ya, yb = y - 0.65, y + 0.65
    # recess jambs + head
    po.box((X1, ya, 0), (X1 + 0.25, ya + 0.02, 2.55), 1.0, skip=("+x",))
    po.box((X1, yb - 0.02, 0), (X1 + 0.25, yb, 2.55), 1.0, skip=("+x",))
    po.box((X1, ya, 2.53), (X1 + 0.25, yb, 2.55), 1.0, skip=("+x",))
    # two door leaves
    el.box((X1 + 0.2, ya + 0.02, 0), (X1 + 0.24, y - 0.003, 2.53), 1.0)
    el.box((X1 + 0.2, y + 0.003, 0), (X1 + 0.24, yb - 0.02, 2.53), 1.0)
    # portal surround
    po.box((X1 - 0.04, ya - 0.28, 0.0), (X1, ya, 2.83), 1.0)
    po.box((X1 - 0.04, yb, 0.0), (X1, yb + 0.28, 2.83), 1.0)
    po.box((X1 - 0.04, ya - 0.28, 2.55), (X1, yb + 0.28, 2.83), 1.0)
    br.box((X1 - 0.05, ya - 0.3, 2.83), (X1, yb + 0.3, 2.87), 0.5)
    # indicator
    text_mesh(f"Sign_Elev_{y}", "L", 0.13, (X1 - 0.045, y, 2.63), rot_z=-math.pi / 2, mat="button",
              extrude=0.002)
    # call button plate between portals (to the north of each portal)
    br.box((X1 - 0.03, yb + 0.45, 1.0), (X1, yb + 0.58, 1.28), 0.3)
    mb("Elevator_Buttons", "button", None).box((X1 - 0.036, yb + 0.497, 1.083), (X1 - 0.03, yb + 0.533, 1.117), 0.3)
    mb("Elevator_Buttons", "button", None).box((X1 - 0.036, yb + 0.497, 1.163), (X1 - 0.03, yb + 0.533, 1.197), 0.3)
    collide((X1 - 0.1, ya - 0.3, 0), (X1 + 0.3, yb + 0.3, 3))

# --------------------------------------------------------------------------------------------
# SOUTH FACADE: bronze mullions, transom, glazing, entrance doors
# --------------------------------------------------------------------------------------------
mul = mb("Facade_Mullions", "bronze", "B")
xs = np.arange(-13.6, 13.61, 2.4)
for x in xs:
    mul.box((x - 0.05, Y0 - 0.08, 0), (x + 0.05, Y0 + 0.06, 6.6), 0.5)
mul.box((-13.6, Y0 - 0.08, 3.05), (13.6, Y0 + 0.06, 3.15), 0.5)
mul.box((-13.6, Y0 - 0.08, 6.5), (13.6, Y0 + 0.06, 6.6), 0.5)
mul.box((-13.6, Y0 - 0.08, 0), (13.6, Y0 + 0.06, 0.06), 0.5)
glf = mb("Glass_Facade", "glass", None)
glf.quad((0, Y0 - 0.01, 0), NX, Z, -13.6, 13.6, 0.06, 6.5)
# entrance: central bay doors (closed), brass pull handles
for x in (-0.6, 0.6):
    br.box((x - 0.015, Y0 + 0.06, 0.9), (x + 0.015, Y0 + 0.12, 1.9), 0.3)
mul.box((-1.2 - 0.03, Y0 - 0.06, 0), (-1.2 + 0.03, Y0 + 0.05, 3.05), 0.5)
mul.box((1.2 - 0.03, Y0 - 0.06, 0), (1.2 + 0.03, Y0 + 0.05, 3.05), 0.5)
mul.box((-0.03, Y0 - 0.06, 0), (0.03, Y0 + 0.05, 3.05), 0.5)

# --------------------------------------------------------------------------------------------
# MEZZANINE + GRAND STAIR
# --------------------------------------------------------------------------------------------
mx0, mx1, my0, my1 = MZ
floor_tiles("Floor_Field", "floor", "A", mx0, mx1, my0, my1, MZ_H, 1.2)
fas = mb("Mezz_Fascia", "white", "B")
fas.quad((0, my0, 0), X, Z, ST_X[1], mx1, MZ_H - MZ_T, MZ_H, 1.5)      # south edge (facing -y)
fas.quad((mx1, 0, 0), Y, Z, my0, my1, MZ_H - MZ_T, MZ_H, 1.5)          # east edge (facing +x)
soff = mb("Mezz_Soffit", "ceiling", "B")
soff.quad((0, 0, MZ_H - MZ_T), Y, X, my0, my1, mx0, mx1, 3.0)
# glass balustrade + brass rail on mezzanine edges
glb = mb("Glass_Balustrade", "glass", None)
glb.quad((0, my0 + 0.05, 0), X, Z, ST_X[1], mx1 - 0.05, MZ_H, MZ_H + 1.0)
glb.quad((0, my0 + 0.05, 0), NX, Z, -(mx1 - 0.05), -ST_X[1], MZ_H, MZ_H + 1.0)
glb.quad((mx1 - 0.05, 0, 0), Y, Z, my0 + 0.05, my1, MZ_H, MZ_H + 1.0)
glb.quad((mx1 - 0.05, 0, 0), NY, Z, -my1, -(my0 + 0.05), MZ_H, MZ_H + 1.0)
rail = mb("Rail_Brass", "brass", None)
rail.box((ST_X[1], my0 + 0.02, MZ_H + 1.0), (mx1 - 0.02, my0 + 0.08, MZ_H + 1.06), 0.3)
rail.box((mx1 - 0.08, my0 + 0.02, MZ_H + 1.0), (mx1 - 0.02, my1, MZ_H + 1.06), 0.3)
rail.box((ST_X[1], my0 + 0.02, MZ_H), (mx1 - 0.02, my0 + 0.08, MZ_H + 0.05), 0.3)
rail.box((mx1 - 0.08, my0 + 0.02, MZ_H), (mx1 - 0.02, my1, MZ_H + 0.05), 0.3)
collide((ST_X[1], my0, MZ_H), (mx1, my0 + 0.1, MZ_H + 1.1))
collide((mx1 - 0.1, my0, MZ_H), (mx1, my1, MZ_H + 1.1))

rise = MZ_H / N_STEPS
run = (my0 - ST_Y0) / N_STEPS
tread = mb("Stair_Treads", "white", "A")
runr = mb("Stair_Runner", "runner", "A")
side = mb("Stair_Stringer", "white", "B")
for i in range(N_STEPS):
    ya, yb = ST_Y0 + i * run, ST_Y0 + (i + 1) * run
    z0, z1 = i * rise, (i + 1) * rise
    tread.quad((0, 0, z1), X, Y, ST_X[0], ST_X[1], ya, yb + (0.0 if i < N_STEPS - 1 else 0.0), 1.2)
    tread.quad((0, ya, 0), X, Z, ST_X[0], ST_X[1], z0, z1, 1.2)
    runr.quad((0, 0, z1 + 0.004), X, Y, -13.45, -12.35, ya, yb, 1.0)
    runr.quad((0, ya - 0.004, 0), X, Z, -13.45, -12.35, z0, z1 + 0.004, 1.0)
# closed stringer: a sloped white-marble band hiding the stepped profile, solid stone below
sx = ST_X[1]
cap = 0.16
side.poly([Vector((sx, ST_Y0, 0)), Vector((sx, my0, 0)), Vector((sx, my0, MZ_H))],
          [(ST_Y0 / 1.2, 0), (my0 / 1.2, 0), (my0 / 1.2, MZ_H / 1.2)])
strg = mb("Stair_StringerCap", "white", "B")
q0, q1 = Vector((sx, ST_Y0, 0.0)), Vector((sx, my0, MZ_H))
lift = Vector((0, 0, rise + cap))
strg.poly([q0, q1 + Vector((0, 0, -0.0)), q1 + lift, q0 + lift],
          [(0, 0), (L_ := (my0 - ST_Y0) / 1.2, 0), (L_, 0.3), (0, 0.3)])
strg.poly([q0 + lift, q1 + lift, q1 + lift + Vector((-0.05, 0, 0)), q0 + lift + Vector((-0.05, 0, 0))],
          [(0, 0), (L_, 0), (L_, 0.05), (0, 0.05)])
strg.poly([q0 + Vector((0, 0, 0)), q0 + lift, q0 + lift + Vector((-0.05, 0, 0)), q0 + Vector((-0.05, 0, 0))],
          [(0, 0), (0, 0.3), (0.05, 0.3), (0.05, 0)])
# stair balustrade (sloped glass) + handrail
gls = mb("Glass_Balustrade", "glass", None)
L = my0 - ST_Y0
p0 = Vector((ST_X[1] - 0.04, ST_Y0, 0.0))
p1 = Vector((ST_X[1] - 0.04, my0, MZ_H))
up = Vector((0, 0, 1.0))
gls.poly([p0, p1, p1 + up, p0 + up], [(0, 0), (1, 0), (1, 1), (0, 1)])
gls.poly([p0 + up, p1 + up, p1, p0], [(0, 1), (1, 1), (1, 0), (0, 0)])
seg = 24
for i in range(seg):
    a, b_ = p0.lerp(p1, i / seg), p0.lerp(p1, (i + 1) / seg)
    rail.poly([a + Vector((-0.03, 0, 1.0)), b_ + Vector((-0.03, 0, 1.0)), b_ + Vector((0.03, 0, 1.0)),
               a + Vector((0.03, 0, 1.0))], [(0, 0), (1, 0), (1, 1), (0, 1)])
    rail.poly([a + Vector((0.03, 0, 1.06)), b_ + Vector((0.03, 0, 1.06)), b_ + Vector((-0.03, 0, 1.06)),
               a + Vector((-0.03, 0, 1.06))], [(0, 0), (1, 0), (1, 1), (0, 1)])
    rail.poly([a + Vector((0.03, 0, 1.0)), b_ + Vector((0.03, 0, 1.0)), b_ + Vector((0.03, 0, 1.06)),
               a + Vector((0.03, 0, 1.06))], [(0, 0), (1, 0), (1, 1), (0, 1)])
    rail.poly([a + Vector((-0.03, 0, 1.06)), b_ + Vector((-0.03, 0, 1.06)), b_ + Vector((-0.03, 0, 1.0)),
               a + Vector((-0.03, 0, 1.0))], [(0, 0), (1, 0), (1, 1), (0, 1)])
# stair side colliders: balustrade blocks stepping off the open side
collide((ST_X[1] - 0.08, ST_Y0, 0.25), (ST_X[1] + 0.02, my0, MZ_H + 1.1))
# the solid mass under the stair blocks walking underneath from the side; the flight foot is open
for i in range(0, N_STEPS, 3):
    ya = ST_Y0 + i * run
    collide((ST_X[0], ya + run, 0), (ST_X[1], ST_Y0 + (i + 3) * run, max(0.01, i * rise - 0.35)), kind="stairmass")

WALKABLE = [
    {"type": "flat", "min": [X0, -Y1], "max": [X1, -Y0], "h": 0.0},
    {"type": "flat", "min": [X1, -8.3], "max": [X1 + 1.5, -5.1], "h": 0.0},
    {"type": "flat", "min": [mx0, -my1], "max": [mx1, -my0], "h": MZ_H},
    {"type": "ramp", "min": [ST_X[0], -my0], "max": [ST_X[1], -ST_Y0], "axis": "z", "h0": MZ_H, "h1": 0.0},
]

# --------------------------------------------------------------------------------------------
# FURNITURE & PROPS (Poly Haven, CC0)
# --------------------------------------------------------------------------------------------
log("importing furniture")
_model_cache = {}
# mobile triangle budget: decimation ratios for dense scanned props
DECIMATE = {"potted_plant_02": 0.13, "brass_vase_01": 0.2, "horse_statue_01": 0.25, "marble_bust_01": 0.3,
            "ceramic_vase_01": 0.3, "antique_ceramic_vase_01": 0.4, "Chandelier_03": 0.45, "Chandelier_01": 0.45,
            "vintage_suitcase": 0.5, "throw_pillows_01": 0.5}


def load_model(mid, decimate=None):
    if mid in _model_cache:
        return _model_cache[mid]
    path = glob.glob(os.path.join(SRC, "polyhaven", "models", mid, "*.gltf"))[0]
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    new_names = [o.name for o in new]
    meshes = [o for o in new if o.type == "MESH"]
    for o in meshes:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    src = bpy.context.view_layer.objects.active
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for n in new_names:
        o = bpy.data.objects.get(n)
        if o is not None and o != src:
            bpy.data.objects.remove(o)
    if src.data.shape_keys:
        src.shape_key_clear()
    if decimate:
        mod = src.modifiers.new("dec", "DECIMATE")
        mod.ratio = decimate
        bpy.ops.object.modifier_apply(modifier=mod.name)
    # keep only the first UV map as UVMap
    uvl = src.data.uv_layers
    while len(uvl) > 1:
        uvl.remove(uvl[-1])
    if len(uvl):
        uvl[0].name = "UVMap"
    scene.collection.objects.unlink(src)  # template lives outside the scene
    _model_cache[mid] = src
    return src


def place(mid, x, y, z=0.0, rot=0.0, scale=1.0, atlas="C", solid=True, shrink=0.06, decimate=None,
          name=None, tilt=0.0):
    """rot: degrees, model front (-Y) is rotated by rot around Z (90 => faces +X)."""
    tpl = load_model(mid, decimate or DECIMATE.get(mid))
    ob = tpl.copy()
    ob.data = tpl.data.copy()
    ob.name = name or mid
    scene.collection.objects.link(ob)
    ob.matrix_world = (Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.radians(rot), 4, "Z")
                       @ Matrix.Rotation(math.radians(tilt), 4, "X") @ Matrix.Scale(scale, 4))
    bpy.context.view_layer.update()
    OBJ_INFO[ob.name] = {"atlas": atlas}
    if solid:
        bb = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
        mn = Vector((min(v.x for v in bb), min(v.y for v in bb), min(v.z for v in bb)))
        mxv = Vector((max(v.x for v in bb), max(v.y for v in bb), max(v.z for v in bb)))
        collide(tuple(mn), tuple(mxv), shrink=shrink, kind="prop")
    return ob


def top_of(ob):
    return max((ob.matrix_world @ Vector(c)).z for c in ob.bound_box)


# Lounge A (west) - classic group on the rug
place("sofa_02", -9.2, -7.35, rot=180, scale=1.08, name="Sofa_Chesterfield")
place("Sofa_01", -9.2, -2.75, rot=0, scale=1.12, name="Sofa_Classic")
place("ArmChair_01", -11.25, -5.05, rot=90, name="Armchair_W")
place("ArmChair_01", -7.15, -5.05, rot=-90, name="Armchair_E")
t = place("coffee_table_round_01", -9.2, -5.05, scale=1.0, name="CoffeeTable_Lounge")
place("brass_vase_01", -9.0, -4.9, z=top_of(t), atlas=None, solid=False, scale=0.8, name="Vase_Brass_Lounge")
place("horse_statue_01", -9.45, -5.25, z=top_of(t), atlas=None, solid=False, scale=1.0, rot=30, name="Horse_Statue")
s1 = place("side_table_tall_01", -10.75, -7.75, name="SideTable_A")
place("ceramic_vase_01", -10.75, -7.75, z=top_of(s1), atlas=None, solid=False, scale=1.1, name="Vase_Ceramic_A")
s2 = place("side_table_tall_01", -7.65, -7.75, name="SideTable_B")
place("antique_ceramic_vase_01", -7.65, -7.75, z=top_of(s2), atlas=None, solid=False, scale=0.85, name="Vase_Antique_B")
place("throw_pillows_01", -9.2, -7.28, z=0.36, rot=180, scale=0.95, atlas=None, solid=False, name="Pillows_Sofa")
place("fancy_picture_frame_01", X0 + 0.03, -5.05, z=2.35, rot=90, scale=3.2, atlas=None, solid=False,
      name="Painting_Lounge")
place("vintage_grandfather_clock_01", X0 + 0.24, -8.75, rot=90, name="Clock_Grandfather")
place("potted_plant_02", -13.2, -9.25, scale=1.7, atlas=None, decimate=0.4, name="Plant_SW")
place("potted_plant_02", -6.5, -9.3, scale=1.5, rot=70, atlas=None, decimate=0.4, name="Plant_S1")

# Lounge B (east, by the windows) - mid-century group
place("mid_century_lounge_chair", 8.15, -6.6, rot=105, name="LoungeChair_A")
place("mid_century_lounge_chair", 10.75, -6.6, rot=-105, name="LoungeChair_B")
t2 = place("modern_coffee_table_01", 9.45, -6.65, rot=90, scale=1.1, name="CoffeeTable_Modern")
place("ceramic_vase_01", 9.6, -6.6, z=top_of(t2), atlas=None, solid=False, scale=0.8, name="Vase_Ceramic_B")
place("Ottoman_01", 9.45, -8.05, rot=0, name="Ottoman")
place("potted_plant_02", 12.9, -9.2, scale=1.75, rot=200, atlas=None, decimate=0.4, name="Plant_SE")
place("potted_plant_02", 6.3, -9.3, scale=1.5, rot=140, atlas=None, decimate=0.4, name="Plant_S2")
c1 = place("ClassicConsole_01", X1 - 0.4, -8.2, rot=-90, scale=1.1, name="Console_East")
place("marble_bust_01", X1 - 0.32, -8.55, z=top_of(c1), rot=-90, atlas=None, solid=False, name="Bust_Marble")
place("brass_vase_01", X1 - 0.32, -7.75, z=top_of(c1), atlas=None, solid=False, scale=0.9, name="Vase_Brass_Console")
place("hanging_picture_frame_02", X1 - 0.03, -8.2, z=2.45, rot=-90, scale=2.4, atlas=None, solid=False,
      name="Painting_East")

# Entrance & circulation
place("potted_plant_02", -2.9, -9.2, scale=1.85, rot=10, atlas=None, decimate=0.4, name="Plant_Door_W")
place("potted_plant_02", 2.9, -9.2, scale=1.85, rot=250, atlas=None, decimate=0.4, name="Plant_Door_E")
ct = place("round_wooden_table_01", 0.0, 0.0, scale=1.0, name="CenterTable")
place("antique_ceramic_vase_01", 0.0, 0.0, z=top_of(ct), atlas=None, solid=False, scale=2.1, name="Vase_Center")
for i, a in enumerate((40, 160, 280)):
    place("brass_vase_01", 0.48 * math.cos(math.radians(a)), 0.48 * math.sin(math.radians(a)), z=top_of(ct),
          atlas=None, solid=False, scale=0.55 + 0.12 * i, name=f"Vase_Center_Brass_{i}")
place("vintage_suitcase", -5.6, 5.55, rot=200, name="Luggage")
place("potted_plant_02", X1 - 0.55, -3.25, scale=1.45, rot=30, atlas=None, decimate=0.4, name="Plant_Elev_1")
place("potted_plant_02", X1 - 0.55, 0.25, scale=1.45, rot=120, atlas=None, decimate=0.4, name="Plant_Elev_2")
place("ceramic_vase_01", 3.6, 6.45, z=1.13, atlas=None, solid=False, scale=1.2, name="Vase_Desk")
place("ArmChair_01", 10.6, 3.6, rot=-120, name="Armchair_Elev")
place("side_table_tall_01", 11.2, 4.4, name="SideTable_Elev")

# Under the mezzanine (bar approach)
c2 = place("ClassicConsole_01", -9.0, Y1 - 0.4, rot=0, scale=1.1, name="Console_Mezz")
place("brass_vase_01", -9.3, Y1 - 0.32, z=top_of(c2), atlas=None, solid=False, scale=1.0, name="Vase_Brass_Mezz")
place("hanging_picture_frame_02", -9.0, Y1 - 0.03, z=2.2, rot=0, scale=2.2, atlas=None, solid=False,
      name="Painting_Mezz")
place("potted_plant_02", -6.9, 9.3, scale=1.5, rot=80, atlas=None, decimate=0.4, name="Plant_Mezz")

# Mezzanine level seating
place("Sofa_01", -10.0, 9.55, z=MZ_H, rot=0, name="Sofa_Mezz")
place("side_table_tall_01", -11.25, 9.55, z=MZ_H, name="SideTable_Mezz")
place("potted_plant_02", -6.8, 9.3, z=MZ_H, scale=1.4, rot=10, atlas=None, decimate=0.4, name="Plant_Mezz_Up")

# Lighting fixtures (unbaked: metal/glass rely on reflections)
place("Chandelier_03", 0, 0, z=HC, scale=2.4, atlas=None, solid=False, name="Chandelier_Grand")
place("Chandelier_01", -9.2, -5.05, z=H, scale=1.7, atlas=None, solid=False, name="Chandelier_Lounge")
place("Chandelier_01", 9.45, -6.65, z=H, scale=1.6, atlas=None, solid=False, name="Chandelier_LoungeB")
PEND = [(-3.0, 6.55), (0.0, 6.55), (3.0, 6.55)]
for i, (x, y) in enumerate(PEND):
    lamp = place("modern_ceiling_lamp_01", x, y, z=1.55, scale=1.25, atlas=None, solid=False, name=f"Pendant_{i}")
    t_ = top_of(lamp)
    cylinder("Pendant_Cords", "cord", None, x, y, t_, H, 0.006, seg=6, caps=False)

# --------------------------------------------------------------------------------------------
# Build meshes from builders
# --------------------------------------------------------------------------------------------
log("building meshes")
for key, b in BUILDERS.items():
    b.build()

# --------------------------------------------------------------------------------------------
# LIGHTS (bake + probe only; the game uses the baked result)
# --------------------------------------------------------------------------------------------
log("lights")
WARM = K(2900)
WARM2 = K(2700)


def add_light(name, kind, loc, energy, color, size=0.1, rot=(0, 0, 0), spot=None, blend=0.5, size_y=None):
    ld = bpy.data.lights.new(name, kind)
    ld.energy = energy
    ld.color = color
    if kind in ("POINT", "SPOT"):
        ld.shadow_soft_size = size
    if kind == "SPOT":
        ld.spot_size = math.radians(spot or 70)
        ld.spot_blend = blend
    if kind == "AREA":
        ld.shape = "RECTANGLE"
        ld.size = size
        ld.size_y = size_y or size
    ob = bpy.data.objects.new(name, ld)
    ob.location = loc
    ob.rotation_euler = rot
    scene.collection.objects.link(ob)
    return ob


for i, (x, y, z) in enumerate(DOWNLIGHTS):
    e = 55 if z > 5 else 22
    add_light(f"L_Down_{i}", "SPOT", (x, y, z - 0.03), e, WARM, size=0.05, spot=75, blend=0.7)
# cove (pointing up), along each side of the coffer
for (cx, cy, sx, sy) in [((cx0 + cx1) / 2, cy0 + 0.2, cx1 - cx0 - 0.8, 0.08),
                         ((cx0 + cx1) / 2, cy1 - 0.2, cx1 - cx0 - 0.8, 0.08),
                         (cx0 + 0.2, (cy0 + cy1) / 2, 0.08, cy1 - cy0 - 0.8),
                         (cx1 - 0.2, (cy0 + cy1) / 2, 0.08, cy1 - cy0 - 0.8)]:
    add_light("L_Cove", "AREA", (cx, cy, H + 0.05), 70 * max(sx, sy), K(3000), size=sx, size_y=sy,
              rot=(math.pi, 0, 0))
add_light("L_Chandelier_Grand", "POINT", (0, 0, HC - 1.6), 420, WARM2, size=0.6)
add_light("L_Chandelier_Lounge", "POINT", (-9.2, -5.05, H - 0.9), 170, WARM2, size=0.35)
add_light("L_Chandelier_LoungeB", "POINT", (9.45, -6.65, H - 0.9), 150, WARM2, size=0.35)
for (x, y) in PEND:
    add_light("L_Pendant", "POINT", (x, y, 1.75), 28, WARM2, size=0.12)
for ax, f, a0, a1, sgn in UPLIGHTS:
    length = a1 - a0
    if length < 0.5:
        continue
    mid = (a0 + a1) / 2
    off = sgn * 0.09
    loc = (mid, f + off, LOWER + 0.14) if ax == "x" else (f + off, mid, LOWER + 0.14)
    size = (length, 0.05) if ax == "x" else (0.05, length)
    tilt = math.radians(12) * sgn
    rot = (-tilt, 0, 0) if ax == "x" else (0, tilt, 0)
    add_light("L_Uplight", "AREA", loc, 32 * length, K(3000), size=size[0], size_y=size[1], rot=rot)
add_light("L_DeskGlow", "AREA", (0, dfy + 0.05, 0.08), 25, K(3000), size=8.8, size_y=0.05)
for y in ELEV_Y:
    add_light("L_Elev", "SPOT", (X1 - 0.5, y, H - 0.05), 45, WARM, size=0.05, spot=50, blend=0.6)

# world: dusk HDRI
world = bpy.data.worlds.new("World")
scene.world = world
world.use_nodes = True
wn = world.node_tree
wn.nodes.clear()
env = wn.nodes.new("ShaderNodeTexEnvironment")
env.image = bpy.data.images.load(os.path.join(SRC, "polyhaven", "hdri", "neuer_zollhof.hdr"))
mp = wn.nodes.new("ShaderNodeMapping")
tc = wn.nodes.new("ShaderNodeTexCoord")
mp.inputs["Rotation"].default_value = (0, 0, math.radians(200))
bg = wn.nodes.new("ShaderNodeBackground")
bg.inputs["Strength"].default_value = 1.0
wo = wn.nodes.new("ShaderNodeOutputWorld")
wn.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
wn.links.new(mp.outputs["Vector"], env.inputs["Vector"])
wn.links.new(env.outputs["Color"], bg.inputs["Color"])
wn.links.new(bg.outputs[0], wo.inputs[0])

# --------------------------------------------------------------------------------------------
# Cycles setup
# --------------------------------------------------------------------------------------------
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = args.samples
scene.cycles.use_denoising = True
scene.cycles.max_bounces = 6
scene.cycles.diffuse_bounces = 4
scene.cycles.glossy_bounces = 2
scene.cycles.transmission_bounces = 4
scene.cycles.sample_clamp_indirect = 8.0
scene.render.threads_mode = "AUTO"

meshes = [o for o in scene.objects if o.type == "MESH"]
glass_objs = [o for o in meshes if any(m and m.name == "M_Glass" for m in o.data.materials)]

# --------------------------------------------------------------------------------------------
# Lightmap UVs + bake
# --------------------------------------------------------------------------------------------
LM_RES = {"A": args.lm, "B": args.lm, "C": max(256, args.lm // 2)}
ATLASES = sorted({OBJ_INFO.get(o.name, {}).get("atlas") for o in meshes} - {None})
LM_META = {}


def objects_in(atlas):
    return [o for o in meshes if OBJ_INFO.get(o.name, {}).get("atlas") == atlas]


def pack_uv0_cells(objs, atlas):
    """Lightmap UVs for imported props: reuse each prop's own non-overlapping UV0 unwrap, scaled into
    an atlas cell whose size follows the prop's surface area (shelf packing)."""
    items = []
    for o in objs:
        if "lightmap" not in o.data.uv_layers:
            o.data.uv_layers.new(name="lightmap")
        o.data.uv_layers["UVMap"].active_render = True
        area = sum(p.area for p in o.data.polygons) * (o.matrix_world.to_scale().x ** 2)
        items.append([o, math.sqrt(area)])
    # find a global scale so all cells fit in the unit square (shelf packing, tallest first)
    items.sort(key=lambda it: -it[1])
    pad = 4.0 / args.lm

    def try_pack(k):
        x = y = row_h = 0.0
        out = []
        for o, s_ in items:
            w = s_ * k
            if x + w > 1.0:
                x, y = 0.0, y + row_h
                row_h = 0.0
            out.append((o, x, y, w))
            x += w
            row_h = max(row_h, w)
        return out, y + row_h

    lo, hi = 0.0, 10.0
    for _ in range(40):
        mid = (lo + hi) / 2
        _, h = try_pack(mid)
        lo, hi = (mid, hi) if h <= 1.0 else (lo, mid)
    layout, _ = try_pack(lo)
    for o, x, y, w in layout:
        src = o.data.uv_layers["UVMap"].data
        dst = o.data.uv_layers["lightmap"].data
        uv = np.empty(len(src) * 2, np.float32)
        src.foreach_get("uv", uv)
        uv = uv.reshape(-1, 2)
        mn, mx = uv.min(0), uv.max(0)
        span = max(float((mx - mn).max()), 1e-6)
        uv = (uv - mn) / span
        uv = uv * (w - 2 * pad) + np.array([x + pad, y + pad])
        dst.foreach_set("uv", uv.astype(np.float32).ravel())
    log(f"  atlas {atlas}: {len(objs)} props packed from UV0 (scale {lo:.3f})")


def make_lightmap_uvs(objs, atlas):
    if atlas == "C":
        return pack_uv0_cells(objs, atlas)
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    for o in objs:
        o.data.update()
    bpy.context.view_layer.update()
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
        if "lightmap" not in o.data.uv_layers:
            o.data.uv_layers.new(name="lightmap")
        o.data.uv_layers["UVMap"].active_render = True
        o.data.uv_layers.active = o.data.uv_layers["lightmap"]
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.mode_set(mode="EDIT")
    log(f"  uv edit-mode objects: {len(bpy.context.objects_in_mode)} / {len(objs)} (mode={bpy.context.mode})")
    bpy.ops.mesh.select_all(action="SELECT")
    # smart_project packs all islands of all objects in edit mode into 0..1 at a uniform texel
    # density. (A separate average_islands_scale/pack_islands pass corrupted multi-object layouts
    # in background mode, so packing is left to smart_project.)
    if atlas == "B":
        bpy.ops.uv.lightmap_pack(PREF_CONTEXT="ALL_FACES", PREF_PACK_IN_ONE=True, PREF_NEW_UVLAYER=False,
                                 PREF_BOX_DIV=12, PREF_MARGIN_DIV=0.15)
    else:
        bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=6.0 / args.lm, area_weight=0.0,
                                 correct_aspect=True, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    tot = 0.0
    for o in objs:
        uv = o.data.uv_layers["lightmap"].data
        us = np.empty(len(uv) * 2, np.float32)
        uv.foreach_get("uv", us)
        us = us.reshape(-1, 2)
        area = 0.0
        for p in o.data.polygons:
            idx = list(p.loop_indices)
            pts = us[idx]
            x, y = pts[:, 0], pts[:, 1]
            area += 0.5 * abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1)))
        tot += area
        if us.size:
            log(f"   uv {atlas} {o.name:28s} polys={len(o.data.polygons):6d} bbox=({us[:,0].min():.3f},{us[:,1].min():.3f})-({us[:,0].max():.3f},{us[:,1].max():.3f}) area={area:.4f}")
    log(f"  atlas {atlas} uv coverage {tot:.3f}")


def bake_atlas(atlas, objs):
    log(f"bake atlas {atlas}: {len(objs)} objects")
    res = LM_RES.get(atlas, args.lm)
    img = bpy.data.images.new(f"LM_{atlas}", res, res, float_buffer=True, alpha=False)
    mats = {m for o in objs for m in o.data.materials if m}
    for m in mats:
        nt = m.node_tree
        n = nt.nodes.get("LM_TARGET") or nt.nodes.new("ShaderNodeTexImage")
        n.name = "LM_TARGET"
        n.image = img
        nt.nodes.active = n
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    scene.render.bake.use_pass_color = False
    scene.render.bake.use_pass_direct = True
    scene.render.bake.use_pass_indirect = True
    scene.render.bake.margin = 6
    scene.render.bake.margin_type = "EXTEND"
    scene.render.bake.use_clear = True
    t = time.time()
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, uv_layer="lightmap", margin=6,
                        use_clear=True)
    log(f"  baked in {time.time() - t:.1f}s")
    px = np.empty(res * res * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(res, res, 4)[::-1, :, :3]  # top row first
    np.save(os.path.join(BUILD, f"lm_{atlas}_raw.npy"), px)
    den = denoise(px)
    # sRGB-encode with a scale so 99.7% of texels are unclipped
    lum = den @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    scale = float(np.percentile(lum[lum > 1e-5], 99.7)) * 1.15
    enc = np.clip(den / scale, 0, 1)
    enc = np.where(enc <= 0.0031308, enc * 12.92, 1.055 * np.power(enc, 1 / 2.4) - 0.055)
    out8 = (enc * 255 + 0.5).astype(np.uint8)
    out_img = bpy.data.images.new(f"LM_{atlas}_8", res, res, alpha=False)
    flat = np.concatenate([out8[::-1].astype(np.float32) / 255.0,
                           np.ones((res, res, 1), np.float32)], axis=2).ravel()
    out_img.pixels.foreach_set(flat)
    out_img.filepath_raw = os.path.join(BUILD, f"lm_{atlas}.png")
    out_img.file_format = "PNG"
    out_img.colorspace_settings.name = "sRGB"
    out_img.save()
    LM_META[atlas] = {"file": f"lm_{atlas}.png", "scale": scale}
    for m in mats:
        n = m.node_tree.nodes.get("LM_TARGET")
        if n:
            m.node_tree.nodes.remove(n)


if not args.no_bake:
    for o in glass_objs:
        o.hide_render = True
    for a in ATLASES:
        objs = objects_in(a)
        make_lightmap_uvs(objs, a)
    if args.uv_only:
        if args.save_blend:
            bpy.ops.wm.save_as_mainfile(filepath=os.path.join(BUILD, "lobby_uv.blend"))
        sys.exit(0)
    for a in ATLASES:
        bake_atlas(a, objects_in(a))
    for o in glass_objs:
        o.hide_render = False

# --------------------------------------------------------------------------------------------
# Interior reflection probe (equirect) + optional preview stills
# --------------------------------------------------------------------------------------------
PROBE = (0.0, -1.5, 1.7)


def render_probe():
    cam_d = bpy.data.cameras.new("ProbeCam")
    cam_d.type = "PANO"
    cam_d.panorama_type = "EQUIRECTANGULAR"
    cam = bpy.data.objects.new("ProbeCam", cam_d)
    scene.collection.objects.link(cam)
    cam.location = PROBE
    cam.rotation_euler = (math.pi / 2, 0, -math.pi / 2)  # look along +X with Z up => equirect centred on +X
    scene.camera = cam
    w = 1024 if not args.quick else 256
    scene.render.resolution_x, scene.render.resolution_y = w, w // 2
    scene.render.resolution_percentage = 100
    scene.cycles.samples = max(32, args.samples // 2)
    scene.render.image_settings.file_format = "HDR"
    scene.view_settings.view_transform = "Standard"
    scene.render.filepath = os.path.join(BUILD, "probe.hdr")
    t = time.time()
    bpy.ops.render.render(write_still=True)
    log(f"probe rendered in {time.time() - t:.1f}s")
    bpy.data.objects.remove(cam)


def render_previews():
    shots = {
        "entrance": ((0, -9.0, 1.75), (0, 8, 2.2)),
        "reception": ((-4.0, -1.0, 1.7), (1.5, 9.0, 1.8)),
        "lounge": ((-4.5, -9.0, 1.7), (-11.5, -3.0, 1.0)),
        "mezzanine": ((-7.5, 7.5, 5.7), (4, -6, 1.0)),
    }
    cam_d = bpy.data.cameras.new("PrevCam")
    cam_d.lens = 22
    cam = bpy.data.objects.new("PrevCam", cam_d)
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.resolution_x, scene.render.resolution_y = 960, 540
    scene.cycles.samples = 64
    scene.render.image_settings.file_format = "JPEG"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.exposure = 0.0
    for name, (loc, tgt) in shots.items():
        cam.location = loc
        d = Vector(tgt) - Vector(loc)
        cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = os.path.join(BUILD, f"preview_{name}.jpg")
        t = time.time()
        bpy.ops.render.render(write_still=True)
        log(f"preview {name} {time.time() - t:.1f}s")
    bpy.data.objects.remove(cam)


render_probe()
if args.preview:
    render_previews()

# --------------------------------------------------------------------------------------------
# EXPORT
# --------------------------------------------------------------------------------------------
log("export")
for o in [o for o in scene.objects if o.type == "LIGHT"]:
    o.hide_set(True)
bpy.ops.object.select_all(action="DESELECT")
for o in meshes:
    o.select_set(True)
    # glTF exporter writes UV maps in order: keep UVMap first
bpy.ops.export_scene.gltf(
    filepath=os.path.join(BUILD, "lobby.glb"), export_format="GLB", use_selection=True,
    export_image_format="AUTO", export_texcoords=True, export_normals=True, export_tangents=False,
    export_materials="EXPORT", export_lights=False, export_cameras=False, export_animations=False,
    export_yup=True, export_apply=True,
)


def g(v):  # blender -> game coords
    return [round(v[0], 4), round(v[2], 4), round(-v[1], 4)]


manifest = {
    "version": 1,
    "lightmaps": LM_META,
    "objects": {o.name: OBJ_INFO.get(o.name, {}).get("atlas") for o in meshes},
    "colliders": COLLIDERS,
    "walkable": WALKABLE,
    "probe": {"file": "probe.hdr", "position": g(PROBE),
              "box": {"min": [X0, 0.0, -Y1], "max": [X1, HC, -Y0]}},
    "spawn": {"position": g((0.0, -7.3, 0.0)), "rotY": 0.0},
    "npcs": [
        {"id": "receptionist", "model": "receptionist", "anim": "idle", "position": g((-1.6, 7.0, 0)),
         "rotY": math.pi},
        {"id": "guest_desk", "model": "guest_male_a", "anim": "talk", "position": g((1.4, 5.65, 0)),
         "rotY": 0.0},
        {"id": "guard", "model": "guard", "anim": "idle_look", "position": g((11.7, 0.25, 0)),
         "rotY": math.pi / 2},
        {"id": "guest_lounge", "model": "guest_female_a", "anim": "idle", "position": g((-8.4, -3.6, 0)),
         "rotY": math.radians(200)},
        {"id": "guest_window", "model": "guest_male_a", "anim": "phone", "position": g((7.2, -8.6, 0)),
         "rotY": math.radians(160)},
    ],
    "bounds": {"min": [X0, 0, -Y1], "max": [X1, HC, -Y0]},
}
with open(os.path.join(BUILD, "manifest.json"), "w") as f:
    json.dump(manifest, f, indent=1)
if args.save_blend:
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(BUILD, "lobby.blend"))
log("done", os.path.getsize(os.path.join(BUILD, "lobby.glb")) // 1024, "KB")
