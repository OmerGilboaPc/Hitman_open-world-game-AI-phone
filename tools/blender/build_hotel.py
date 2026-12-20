"""
Hotel Aurelian level build (Milestone 2): Grand Lobby + restaurant, bar, kitchen and service wing,
first-floor guest rooms and elevators, as one connected Blender scene.

Every zone module (tools/blender/hotel/*.py) declares its zone and builds its geometry, props,
lights, colliders, walkable surfaces, doors and NPC placements into the shared state in
hotel/common.py. This script then

  1. builds the meshes, sets up the world (same CC0 dusk HDRI as Milestone 1) and Cycles,
  2. generates lightmap UVs and bakes one lightmap per (zone, atlas) with the whole hotel present,
     so light travels through open doorways and windows between zones,
  3. renders one equirect reflection probe per zone (+ optional Cycles preview stills),
  4. merges static meshes per (zone, atlas, 8 m cell) to cut draw calls,
  5. exports one glTF per zone (textures written once to a shared folder) and the level manifest.

Usage (Blender as a Python module, `pip install bpy`):
  python -W ignore tools/blender/build_hotel.py [--quick] [--no-bake] [--preview] [--zones lobby,restaurant]
Then: python -W ignore tools/blender/post_hotel.py ; npm run assets:optimize
"""
import argparse
import json
import math
import os
import sys
import time

import bpy  # noqa: F401
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from hotel import common as C  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--quick", action="store_true", help="low-res textures, lightmaps and samples")
ap.add_argument("--samples", type=int, default=64, help="bake samples for the lobby (M1 benchmark)")
ap.add_argument("--samples-other", type=int, default=32, help="bake samples for the other zones (OIDN-denoised)")
ap.add_argument("--density", type=float, default=450.0, help="lightmap texels per m^2 (before rounding)")
ap.add_argument("--no-bake", action="store_true")
ap.add_argument("--no-probe", action="store_true")
ap.add_argument("--preview", action="store_true", help="render Cycles preview stills (real lights)")
ap.add_argument("--shots", default="", help="comma list of preview shot names (default: all built)")
ap.add_argument("--preview-samples", type=int, default=48)
ap.add_argument("--zones", default="", help="comma list of zone modules to build (default: all)")
ap.add_argument("--no-export", action="store_true")
ap.add_argument("--save-blend", action="store_true")
args = ap.parse_args()
if args.quick:
    args.samples = min(args.samples, 16)
    args.samples_other = min(args.samples_other, 16)
    args.density = min(args.density, 160.0)

MODULES = ["lobby", "restaurant", "bar", "service", "upper", "elevators"]
if args.zones:
    MODULES = [m for m in MODULES if m in args.zones.split(",")]

scene = C.reset_scene()
C.init_materials(args.quick)

import importlib  # noqa: E402

mods = {}
for name in MODULES:
    try:
        mods[name] = importlib.import_module(f"hotel.{name}")
    except ModuleNotFoundError as e:
        if e.name == f"hotel.{name}":
            C.log(f"zone module {name} not written yet, skipping")
            continue
        raise
for name, m in mods.items():
    C.log(f"building zone module: {name}")
    m.build()
from hotel import dressing  # noqa: E402
C.log("set dressing")
dressing.build()

C.log("building meshes")
for key, b in C.BUILDERS.items():
    if b.verts:
        b.build()

# ---------------------------------------------------------------------------------- world
world = bpy.data.worlds.new("World")
scene.world = world
world.use_nodes = True
wn = world.node_tree
wn.nodes.clear()
env = wn.nodes.new("ShaderNodeTexEnvironment")
env.image = bpy.data.images.load(os.path.join(C.SRC, "polyhaven", "hdri", "neuer_zollhof.hdr"))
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
INFO = C.OBJ_INFO


def is_glass(o):
    return any(m and m.name == "M_Glass" for m in o.data.materials)


glass_objs = [o for o in meshes if is_glass(o)]
for o in meshes:
    if o.name not in INFO:
        raise RuntimeError(f"object without zone info: {o.name}")
C.log(f"{len(meshes)} mesh objects, {sum(len(o.data.polygons) for o in meshes)} polygons")

# ---------------------------------------------------------------------------------- lightmaps
ATLASES = sorted({INFO[o.name]["atlas"] for o in meshes} - {None})
LM_META = {}
FIXED_RES = {"lobby_A": 2048, "lobby_B": 2048, "lobby_C": 1024}


def objects_in(atlas):
    # glass is never lightmapped (transparent, hidden from render while baking)
    return [o for o in meshes if INFO[o.name]["atlas"] == atlas and not is_glass(o)]


def surface_area(objs):
    tot = 0.0
    for o in objs:
        s = o.matrix_world.to_scale()
        tot += sum(p.area for p in o.data.polygons) * abs(s.x * s.y)
    return tot


def atlas_res(atlas, objs):
    if atlas in FIXED_RES:
        r = FIXED_RES[atlas]
        return r // 4 if args.quick else r
    area = surface_area(objs)
    want = math.sqrt(area * args.density / 0.62)
    # multiples of 256 (WebGL2 handles non-power-of-two lightmaps without mips)
    return int(min(2048, max(256, math.ceil(want / 256) * 256)))


def pack_uv0_cells(objs, atlas, res):
    """Imported props: reuse each prop's own UV0 unwrap scaled into a shelf-packed atlas cell sized
    by its surface area."""
    items = []
    for o in objs:
        if "lightmap" not in o.data.uv_layers:
            o.data.uv_layers.new(name="lightmap")
        o.data.uv_layers["UVMap"].active_render = True
        area = sum(p.area for p in o.data.polygons) * (o.matrix_world.to_scale().x ** 2)
        items.append([o, math.sqrt(area)])
    items.sort(key=lambda it: -it[1])
    pad = 4.0 / res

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


def make_lightmap_uvs(objs, atlas, res):
    kind = atlas.split("_")[-1]
    if kind in ("C", "P"):
        return pack_uv0_cells(objs, atlas, res)
    if bpy.context.object and bpy.context.object.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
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
    bpy.ops.mesh.select_all(action="SELECT")
    if kind == "B":
        bpy.ops.uv.lightmap_pack(PREF_CONTEXT="ALL_FACES", PREF_PACK_IN_ONE=True, PREF_NEW_UVLAYER=False,
                                 PREF_BOX_DIV=12, PREF_MARGIN_DIV=0.15)
    else:
        bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=6.0 / res, area_weight=0.0,
                                 correct_aspect=True, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode="OBJECT")


def bake_atlas(atlas, objs, res):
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
    scene.cycles.samples = args.samples if atlas.startswith("lobby_") else args.samples_other
    t = time.time()
    bpy.ops.object.bake(type="DIFFUSE", pass_filter={"DIRECT", "INDIRECT"}, uv_layer="lightmap", margin=6,
                        use_clear=True)
    C.log(f"  baked {atlas} ({res}px, {len(objs)} objects) in {time.time() - t:.1f}s")
    px = np.empty(res * res * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(res, res, 4)[::-1, :, :3]
    np.save(os.path.join(C.BUILD, f"lm_{atlas}_raw.npy"), px)
    for m in mats:
        n = m.node_tree.nodes.get("LM_TARGET")
        if n:
            m.node_tree.nodes.remove(n)
    bpy.data.images.remove(img)


RES = {}
for a in ATLASES:
    objs = objects_in(a)
    RES[a] = atlas_res(a, objs)
    C.log(f"atlas {a}: {len(objs)} objects, {surface_area(objs):.0f} m2 -> {RES[a]}px")
    zone_of = a.rsplit("_", 1)[0]
    LM_META[a] = {"file": f"lm_{a}.png", "zone": zone_of, "res": RES[a]}

if not args.no_bake:
    for a in ATLASES:
        make_lightmap_uvs(objects_in(a), a, RES[a])
    for o in glass_objs:
        o.hide_render = True
    for a in ATLASES:
        bake_atlas(a, objects_in(a), RES[a])
    for o in glass_objs:
        o.hide_render = False

# ---------------------------------------------------------------------------------- light grid
LUM = np.array([0.2126, 0.7152, 0.0722], np.float32)


def build_light_grid(cell=1.0, levels=(0.0, 2.0, 4.0)):
    """Irradiance on a horizontal grid (for skinned characters), sampled from the raw bakes under
    each grid point and normalised per zone to the irradiance near that zone's probe (the IBL that
    lights characters there). Written to light_grid.json; post-processing is not needed."""
    from mathutils import geometry
    raws = {}
    for a in ATLASES:
        f = os.path.join(C.BUILD, f"lm_{a}_raw.npy")
        if os.path.exists(f):
            raws[a] = np.load(f)
    if not raws:
        return None
    dg = bpy.context.evaluated_depsgraph_get()
    allb = [b for zd in C.ZONES.values() for b in zd["boxes"]]
    bx0 = math.floor(min(b[0] for b in allb)) - 1
    bx1 = math.ceil(max(b[3] for b in allb)) + 1
    by0 = math.floor(min(b[1] for b in allb)) - 1
    by1 = math.ceil(max(b[4] for b in allb)) + 1
    # game grid: x = bx, z = -by
    gx0, gz0 = bx0, -by1
    nx = int((bx1 - bx0) / cell) + 1
    nz = int((by1 - by0) / cell) + 1
    tri_cache = {}

    def sample(obj, fi, loc_world):
        inf = INFO.get(obj.name)
        if not inf or inf["atlas"] not in raws:
            return None
        img = raws[inf["atlas"]]
        r = img.shape[0]
        me = obj.data
        uv = me.uv_layers.get("lightmap")
        if uv is None:
            return None
        if obj.name not in tri_cache:
            me.calc_loop_triangles()
            d = {}
            for t in me.loop_triangles:
                d.setdefault(t.polygon_index, []).append(t)
            tri_cache[obj.name] = d
        loc = obj.matrix_world.inverted() @ loc_world
        tris = tri_cache[obj.name].get(fi, [])
        if not tris:
            return None
        pick = next((t for t in tris if geometry.intersect_point_tri(
            loc, *(me.vertices[v].co for v in t.vertices))), tris[0])
        va, vb, vc = (me.vertices[v].co for v in pick.vertices)
        ua, ub, uc = (Vector((*uv.data[li].uv, 0)) for li in pick.loops)
        q = geometry.barycentric_transform(loc, va, vb, vc, ua, ub, uc)
        x = int(np.clip(q.x * r, 2, r - 3))
        y = int(np.clip((1 - q.y) * r, 2, r - 3))
        win = img[y - 2:y + 3, x - 2:x + 3].reshape(-1, 3)
        ok = win.max(axis=1) > 1e-6
        return win[ok].mean(axis=0) if ok.any() else None

    def zone_of(bx, by, bz):
        best, vol = None, 1e9
        for zid, zd in C.ZONES.items():
            for b in zd["boxes"]:
                if b[0] <= bx <= b[3] and b[1] <= by <= b[4] and b[2] - 0.1 <= bz <= b[5]:
                    v = (b[3] - b[0]) * (b[4] - b[1]) * (b[5] - b[2])
                    if v < vol:
                        best, vol = zid, v
        return best

    # reference irradiance per zone: median of samples near the probe, at the probe's floor level
    raw_levels = []
    zone_grid = []
    for ly in levels:
        data = np.full((nz, nx, 3), np.nan, np.float32)
        zg = [[None] * nx for _ in range(nz)]
        for j in range(nz):
            for i in range(nx):
                bx, by = gx0 + i * cell, -(gz0 + j * cell)
                zg[j][i] = zone_of(bx, by, ly + 0.5)
                hit, loc, nrm, fi, obj, _ = scene.ray_cast(dg, Vector((bx, by, ly + 1.2)), Vector((0, 0, -1)),
                                                          distance=ly + 1.4)
                if not hit or nrm.z < 0.7 or obj is None:
                    continue
                v = sample(obj, fi, loc)
                if v is not None:
                    data[j, i] = v
        raw_levels.append(data)
        zone_grid.append(zg)
    refs = {}
    for zid, zd in C.ZONES.items():
        px, py, pz = zd["probe"]
        li = int(np.argmin([abs((pz - 1.5) - ly) for ly in levels]))
        vals = []
        for j in range(nz):
            for i in range(nx):
                bx, by = gx0 + i * cell, -(gz0 + j * cell)
                v = raw_levels[li][j, i]
                if math.hypot(bx - px, by - py) < 3.5 and not np.isnan(v[0]) and zone_grid[li][j][i] == zid:
                    vals.append(float(v @ LUM))
        refs[zid] = float(np.median(vals)) if vals else None
    fallback = float(np.median([r for r in refs.values() if r])) if any(refs.values()) else 1.0
    out_levels = []
    for li, ly in enumerate(levels):
        data = raw_levels[li]
        norm = np.full_like(data, np.nan)
        for j in range(nz):
            for i in range(nx):
                if np.isnan(data[j, i, 0]):
                    continue
                ref = refs.get(zone_grid[li][j][i]) or fallback
                norm[j, i] = data[j, i] / ref
        mask = ~np.isnan(norm[..., 0])
        if not mask.any():
            continue
        filled = np.where(mask[..., None], norm, 0).astype(np.float32)
        for _ in range(40):  # grow valid cells into holes (furniture footprints, walls)
            if mask.all():
                break
            acc = np.zeros_like(filled)
            cnt = np.zeros(mask.shape, np.float32)
            for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                sm = np.roll(np.roll(mask, dy, 0), dx, 1)
                acc += np.roll(np.roll(filled, dy, 0), dx, 1) * sm[..., None]
                cnt += sm
            grow = (~mask) & (cnt > 0)
            filled[grow] = acc[grow] / cnt[grow][:, None]
            mask = mask | grow
        lum = np.maximum(filled @ LUM, 1e-4)
        c = filled * (np.power(lum, 0.6) / lum)[..., None]
        c = np.clip(c, 0.22, 1.8)
        out_levels.append({"y": ly, "data": [round(float(v), 2) for v in c.reshape(-1)]})
        C.log(f"light grid y={ly}: {nx}x{nz} range {c.min():.2f}..{c.max():.2f}")
    C.log("light grid refs " + ", ".join(f"{k}={v:.3f}" for k, v in refs.items() if v))
    return {"origin": [gx0, gz0], "cell": cell, "nx": nx, "nz": nz, "levels": out_levels}


if not args.no_bake:
    grid = build_light_grid()
    if grid:
        with open(os.path.join(C.BUILD, "light_grid.json"), "w") as f:
            json.dump(grid, f)


# ---------------------------------------------------------------------------------- probes
def render_pano(loc, path, w, samples):
    cam_d = bpy.data.cameras.new("ProbeCam")
    cam_d.type = "PANO"
    cam_d.panorama_type = "EQUIRECTANGULAR"
    cam = bpy.data.objects.new("ProbeCam", cam_d)
    scene.collection.objects.link(cam)
    cam.location = loc
    cam.rotation_euler = (math.pi / 2, 0, -math.pi / 2)
    scene.camera = cam
    scene.render.resolution_x, scene.render.resolution_y = w, w // 2
    scene.render.resolution_percentage = 100
    scene.cycles.samples = samples
    scene.render.image_settings.file_format = "HDR"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = 0.0
    scene.render.filepath = path
    t = time.time()
    bpy.ops.render.render(write_still=True)
    C.log(f"probe {os.path.basename(path)} {time.time() - t:.1f}s")
    bpy.data.objects.remove(cam)


built_zones = sorted({INFO[o.name]["zone"] for o in meshes} & set(C.ZONES.keys()))
if not args.no_probe:
    for z in built_zones:
        zd = C.ZONES[z]
        w = zd["probe_res"] if not args.quick else 256
        render_pano(zd["probe"], os.path.join(C.BUILD, f"probe_{z}.hdr"), w, max(32, args.samples // 2))

# extra renders requested by zone modules (e.g. CCTV monitor images)
for name, m in mods.items():
    if hasattr(m, "after_bake"):
        m.after_bake(scene, args)


def render_previews():
    shots = {}
    for name, m in mods.items():
        shots.update(getattr(m, "SHOTS", {}))
    if args.shots:
        shots = {k: v for k, v in shots.items() if k in args.shots.split(",")}
    cam_d = bpy.data.cameras.new("PrevCam")
    cam_d.lens = 20
    cam = bpy.data.objects.new("PrevCam", cam_d)
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.resolution_x, scene.render.resolution_y = 960, 540
    scene.cycles.samples = args.preview_samples
    scene.render.image_settings.file_format = "JPEG"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.exposure = 0.0
    os.makedirs(os.path.join(C.BUILD, "preview"), exist_ok=True)
    for name, (loc, tgt) in shots.items():
        cam.location = loc
        d = Vector(tgt) - Vector(loc)
        cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = os.path.join(C.BUILD, "preview", f"{name}.jpg")
        t = time.time()
        bpy.ops.render.render(write_still=True)
        C.log(f"preview {name} {time.time() - t:.1f}s")
    bpy.data.objects.remove(cam)


if args.preview:
    render_previews()

if args.no_export:
    if args.save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(C.BUILD, "hotel.blend"))
    C.log("done (no export)")
    sys.exit(0)

# ---------------------------------------------------------------------------------- merge
CELL = 8.0


def merge_static():
    groups = {}
    for o in [o for o in scene.objects if o.type == "MESH"]:
        inf = INFO.get(o.name)
        if inf is None or inf["dynamic"] or inf["zone"].startswith("_"):
            continue
        if is_glass(o):
            key = (inf["zone"], "glass", 0, 0)
        else:
            c = sum((o.matrix_world @ Vector(b) for b in o.bound_box), Vector()) / 8
            key = (inf["zone"], inf["atlas"] or "u", int(math.floor(c.x / CELL)), int(math.floor(c.y / CELL)))
        groups.setdefault(key, []).append(o)
    n_before = sum(len(v) for v in groups.values())
    for key, objs in groups.items():
        zone, atlas, cx, cy = key
        name = f"{zone}__M_{atlas}_{cx}_{cy}".replace("-", "m")
        if len(objs) > 1:
            bpy.ops.object.select_all(action="DESELECT")
            for o in objs:
                o.select_set(True)
            bpy.context.view_layer.objects.active = objs[0]
            for o in objs[1:]:
                INFO.pop(o.name, None)
            old = objs[0].name
            bpy.ops.object.join()
            ob = bpy.context.view_layer.objects.active
        else:
            ob = objs[0]
            old = ob.name
        inf = INFO.pop(old)
        ob.name = name
        ob.data.name = name
        INFO[ob.name] = inf
    C.log(f"merged {n_before} static objects into {len(groups)}")


merge_static()

# ---------------------------------------------------------------------------------- export
for o in [o for o in scene.objects if o.type == "LIGHT"]:
    o.hide_set(True)
meshes = [o for o in scene.objects if o.type == "MESH" and o.name in INFO]
OUT = os.path.join(C.BUILD, "gltf")
os.makedirs(OUT, exist_ok=True)
objects_manifest = {}
for z in built_zones:
    zobjs = [o for o in meshes if INFO[o.name]["zone"] == z]
    if not zobjs:
        continue
    bpy.ops.object.select_all(action="DESELECT")
    for o in zobjs:
        o.hide_set(False)
        o.select_set(True)
    bpy.context.view_layer.objects.active = zobjs[0]
    bpy.ops.export_scene.gltf(
        filepath=os.path.join(OUT, f"{z}.gltf"), export_format="GLTF_SEPARATE", export_texture_dir="textures",
        use_selection=True, export_image_format="AUTO", export_texcoords=True, export_normals=True,
        export_tangents=False, export_materials="EXPORT", export_lights=False, export_cameras=False,
        export_animations=False, export_yup=True, export_apply=True)
    for o in zobjs:
        objects_manifest[o.name] = {"atlas": INFO[o.name]["atlas"], "zone": z,
                                    "dynamic": INFO[o.name]["dynamic"]}
    C.log(f"exported {z}: {len(zobjs)} objects")

g = C.g
zones_out = {}
for z in built_zones:
    zd = C.ZONES[z]
    boxes = []
    for (x0, y0, z0, x1, y1, z1) in zd["boxes"]:
        boxes.append({"min": [x0, z0, -y1], "max": [x1, z1, -y0]})
    pb = zd["probe_box"]
    zones_out[z] = {"label": zd["label"], "file": f"{z}.gltf", "boxes": boxes, "level": zd["level"],
                    "probe": {"file": f"probe_{z}.hdr", "position": g(zd["probe"]),
                              "box": {"min": [pb[0], pb[2], -pb[4]], "max": [pb[3], pb[5], -pb[1]]}}}



def door_thresholds(doors, colliders):
    """Every doorway gets a walkable strip across the wall thickness (game space), so doors built
    by hand (lobby facades) are as walkable as those made by arch.door()."""
    out = []
    for d in doors:
        b = colliders[d["collider"]]
        y = d["center"][1]
        out.append({"type": "flat", "min": [b["min"][0] - 0.05, b["min"][2] - 0.05],
                    "max": [b["max"][0] + 0.05, b["max"][2] + 0.05], "h": y})
    return out


def door_sweep_report(doors, colliders):
    """Check every hinged leaf's swing (0 -> open, both ways for double-acting doors) against the
    solid and furniture colliders, so no door opens through a wall, a jamb or a piece of furniture."""
    issues = []
    for d in doors:
        if d.get("kind") != "swing" or d.get("locked"):
            continue
        own = d["collider"]
        signs = (1, -1) if d.get("swing", "double") == "double" else (1,)
        for li, l in enumerate(d["leaves"]):
            if "dir" not in l:
                issues.append(f"{d['id']}: leaf {li} has no hinge metadata")
                continue
            hx, hy, hz = l["hinge"]
            dx, dz = l["dir"]
            w, t = l["width"], l["thick"]
            y0, y1 = hy + 0.15, hy + l["height"] - 0.1
            for sg in signs:
                for k in range(1, 19):
                    ang = l["open"] * sg * k / 18
                    c, s_ = math.cos(ang), math.sin(ang)
                    tx, tz = dx * c + dz * s_, -dx * s_ + dz * c
                    for j in range(1, 20):
                        u = 0.04 + (w - 0.08) * j / 20
                        px, pz = hx + tx * u, hz + tz * u
                        for ci, b in enumerate(colliders):
                            if ci == own or b["kind"] not in ("solid", "prop"):
                                continue
                            if b["max"][1] < y0 or b["min"][1] > y1:
                                continue
                            if b["min"][0] < px < b["max"][0] and b["min"][2] < pz < b["max"][2]:
                                issues.append(f"{d['id']}: leaf {li} hits collider {ci} ({b['kind']}) at "
                                              f"{math.degrees(ang):.0f} deg, ({px:.2f}, {pz:.2f})")
                                break
                        else:
                            continue
                        break
                    else:
                        continue
                    break
    return issues


for msg in door_sweep_report(C.DOORS, C.COLLIDERS):
    print("DOOR SWEEP WARNING:", msg)

manifest = {
    "version": 2,
    "zones": zones_out,
    "lightmaps": LM_META,
    "objects": objects_manifest,
    "colliders": C.COLLIDERS,
    "walkable": C.WALKABLE + door_thresholds(C.DOORS, C.COLLIDERS),
    "ceilings": C.CEILINGS,
    "doors": C.DOORS,
    "portals": [p for p in C.PORTALS if p["a"] in zones_out and p["b"] in zones_out],
    "elevators": C.ELEVATORS,
    "spawn": {"position": g((0.0, -7.3, 0.0)), "rotY": 0.0},
    "npcs": [n for n in C.NPCS if n["zone"] in zones_out],
    "seats": [st for st in C.SEATS if st["zone"] in zones_out],
}
lg_path = os.path.join(C.BUILD, "light_grid.json")
if os.path.exists(lg_path):
    manifest["lightGrid"] = json.load(open(lg_path))
with open(os.path.join(C.BUILD, "manifest.json"), "w") as f:
    json.dump(manifest, f, indent=1)
if args.save_blend:
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(C.BUILD, "hotel.blend"))
C.log("done")
