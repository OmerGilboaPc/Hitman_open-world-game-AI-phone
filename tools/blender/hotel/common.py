"""
Shared state and helpers for the Hotel Aurelian level build (Blender, Z up, metres).

Everything that was a module-level helper in the Milestone 1 lobby builder lives here, extended
with *zones*: every builder, placed prop, light, door and collider is tagged with the zone that is
current when it is created (see set_zone). The orchestrator (build_hotel.py) bakes lightmaps per
zone atlas, renders one reflection probe per zone and exports one glTF per zone.

Coordinates: authored in Blender (Z up). Exported data is converted to the game's Y-up space:
game = (bx, bz, -by).
"""
import glob
import math
import os
import random
import subprocess
import time

import bpy  # noqa: F401  (must be imported before bmesh)
import bmesh
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
SRC = os.path.join(ROOT, "asset-src")
BUILD = os.path.join(ROOT, "build", "hotel")
TEXC = os.path.join(ROOT, "build", "texcache")
os.makedirs(BUILD, exist_ok=True)
os.makedirs(TEXC, exist_ok=True)
T0 = time.time()
QUICK = False


def log(*a):
    print(f"[{time.time() - T0:7.1f}s]", *a, flush=True)


scene = None


def reset_scene():
    global scene
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    random.seed(1931)
    return scene


# --------------------------------------------------------------------------------------------
# Zones
# --------------------------------------------------------------------------------------------
ZONE = "lobby"
ZONES = {}          # id -> dict(label, boxes=[...], probe=(x,y,z), probe_box=(min,max), probe_res)


def set_zone(z):
    global ZONE
    ZONE = z


def zone(zid, label, boxes, probe, probe_box=None, probe_res=512, level=0):
    """Declare a zone. boxes: Blender-space (x0,y0,z0,x1,y1,z1) volumes the zone occupies (used at
    runtime to find which zone the camera is in). probe_box defaults to the first box."""
    ZONES[zid] = {"label": label, "boxes": boxes, "probe": probe, "probe_box": probe_box or boxes[0],
                  "probe_res": probe_res, "level": level}


# --------------------------------------------------------------------------------------------
# Texture preparation (resize / tint / roughness remap via ImageMagick, cached)
# --------------------------------------------------------------------------------------------
def prep(src, key, size=None, tint=None, level=None, gray=False, desat=False, extra=None):
    if src is None:
        raise FileNotFoundError(key)
    dst = os.path.join(TEXC, key + (".png" if src.endswith(".png") else ".jpg"))
    if os.path.exists(dst):
        return dst
    cmd = ["convert", src]
    if gray:
        cmd += ["-colorspace", "Gray"]
    if desat:
        cmd += ["-modulate", "100,0"]
    if size:
        cmd += ["-resize", f"{size}x{size}"]
    if tint:
        cmd += ["-color-matrix", f"{tint[0]} 0 0 0 {tint[1]} 0 0 0 {tint[2]}"]
    if level:  # map [0,1] -> [a,b]
        a, b = level
        cmd += ["-fx", f"{a}+u*{b - a}"]
    if extra:
        cmd += extra
    cmd += ["-quality", "93", dst]
    subprocess.run(cmd, check=True)
    return dst


def make_checker(key, a_src, b_src, n=4, size=2048, grout=None):
    """n x n checkerboard of crops from two square source textures (distinct crop per tile), so a
    floor can be one continuous mesh (one lightmap island) with a single material."""
    dst = os.path.join(TEXC, key + ".jpg")
    if os.path.exists(dst):
        return dst
    t = size // n
    tmp = os.path.join(TEXC, key + "_tiles")
    os.makedirs(tmp, exist_ok=True)
    rows = []
    for j in range(n):
        row = []
        for i in range(n):
            src = a_src if (i + j) % 2 == 0 else b_src
            k = j * n + i
            f = os.path.join(tmp, f"t{k}.png")
            # crop a different quarter of the source per tile, then resize to the tile size
            cx, cy = (k * 37) % 50, (k * 61) % 50
            subprocess.run(["convert", src, "-gravity", "NorthWest", "-crop", f"50%x50%+{cx * 10}+{cy * 10}",
                            "+repage", "-resize", f"{t}x{t}!", f], check=True)
            row.append(f)
        rf = os.path.join(tmp, f"r{j}.png")
        subprocess.run(["convert", *row, "+append", rf], check=True)
        rows.append(rf)
    cmd = ["convert", *rows, "-append"]
    if grout:
        for i in range(n + 1):
            cmd += ["-fill", grout, "-draw", f"rectangle {i * t - 1},0 {i * t},{size}",
                    "-draw", f"rectangle 0,{i * t - 1} {size},{i * t}"]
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


MAT = {}


def init_materials(quick):
    """Shared material library. Zones reuse these so textures are shared across the hotel."""
    global QUICK, TEXC
    QUICK = quick
    # quick and full builds prepare textures at different sizes: keep separate caches
    TEXC = os.path.join(ROOT, "build", "texcache", "quick" if quick else "full")
    os.makedirs(TEXC, exist_ok=True)
    S2 = 2048 if not quick else 512
    S1 = 1024 if not quick else 512
    log("preparing textures")
    # ---- Milestone 1 lobby materials (unchanged) ----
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

    # ---- Milestone 2: shared hotel materials ----
    MAT["parquet"] = make_mat("M_Parquet",
                              color=prep(ph("herringbone_parquet", "diff"), "parquet_col", S1, tint=(0.62, 0.5, 0.42)),
                              normal=prep(ph("herringbone_parquet", "nor_gl"), "parquet_nrm", S1),
                              rough=prep(ph("herringbone_parquet", "rough"), "parquet_rgh", 512, gray=True, level=(0.18, 0.4)))
    MAT["rosewood"] = make_mat("M_Rosewood",
                               color=prep(ph("rosewood_veneer1", "diff"), "rosewood_col", S1, tint=(0.82, 0.72, 0.66)),
                               normal=prep(ph("rosewood_veneer1", "nor_gl"), "rosewood_nrm", 512),
                               rough=prep(ph("rosewood_veneer1", "rough"), "rosewood_rgh", 512, gray=True, level=(0.16, 0.34)))
    # jacquard wallcovering: the source is dyed red; desaturate and re-tint per use
    jac_n = prep(ph("quatrefoil_jacquard_fabric", "nor_gl"), "jacquard_nrm", 512)
    MAT["jacquard_green"] = make_mat("M_JacquardGreen",
                                     color=prep(ph("quatrefoil_jacquard_fabric", "diff"), "jacq_green", 512, desat=True,
                                                tint=(0.42, 0.68, 0.52)),
                                     normal=jac_n, rough_v=0.8)
    MAT["jacquard_cream"] = make_mat("M_JacquardCream",
                                     color=prep(ph("quatrefoil_jacquard_fabric", "diff"), "jacq_cream", 512, desat=True,
                                                tint=(2.6, 2.35, 1.9)),
                                     normal=jac_n, rough_v=0.75)
    MAT["linen"] = make_mat("M_Linen",
                            color=prep(ph("rough_linen", "diff"), "linen_col", 512, desat=True, tint=(1.32, 1.3, 1.24)),
                            normal=prep(ph("rough_linen", "nor_gl"), "linen_nrm", 512), rough_v=0.85)
    MAT["terry"] = make_mat("M_Towel",
                            color=prep(ph("terry_cloth", "diff"), "terry_col", 512, desat=True, tint=(2.1, 2.08, 2.0)),
                            normal=prep(ph("terry_cloth", "nor_gl"), "terry_nrm", 512), rough_v=1.0)
    MAT["leather"] = make_mat("M_Leather",
                              color=prep(ph("brown_leather", "diff"), "leather_col", 512, tint=(0.75, 0.62, 0.55)),
                              normal=prep(ph("brown_leather", "nor_gl"), "leather_nrm", 512),
                              rough=prep(ph("brown_leather", "rough"), "leather_rgh", 512, gray=True, level=(0.3, 0.55)))
    MAT["velvet_green"] = make_mat("M_VelvetGreen",
                                   color=prep(ph("velour_velvet", "diff"), "velvet_green", 512, desat=True,
                                              tint=(0.16, 0.34, 0.27)),
                                   normal=prep(ph("velour_velvet", "nor_gl"), "runner_nrm", 512), rough_v=0.9)
    MAT["velvet_gold"] = make_mat("M_VelvetGold",
                                  color=prep(ph("velour_velvet", "diff"), "velvet_gold", 512, desat=True,
                                             tint=(0.85, 0.62, 0.3)),
                                  normal=prep(ph("velour_velvet", "nor_gl"), "runner_nrm", 512), rough_v=0.85)
    MAT["carpet_corr"] = make_mat("M_CarpetCorridor",
                                  color=prep(acg("Carpet015", "Color"), "carpet_corr", S1, tint=(0.62, 0.34, 0.36)),
                                  normal=prep(acg("Carpet015", "NormalGL"), "carpet_corr_n", 512), rough_v=0.95)
    MAT["carpet_room"] = make_mat("M_CarpetRoom",
                                  color=prep(acg("Carpet008", "Color"), "carpet_room", S1, tint=(0.95, 0.92, 0.86)),
                                  normal=prep(acg("Carpet008", "NormalGL"), "carpet_room_n", 512), rough_v=0.95)
    MAT["carpet_office"] = make_mat("M_CarpetOffice",
                                    color=prep(acg("Carpet012", "Color"), "carpet_off", 512),
                                    normal=prep(acg("Carpet012", "NormalGL"), "carpet_off_n", 512), rough_v=0.95)
    MAT["terrazzo"] = make_mat("M_Terrazzo",
                               color=prep(acg("Tiles110", "Color"), "terrazzo_col", S1),
                               normal=prep(acg("Tiles110", "NormalGL"), "terrazzo_nrm", 512),
                               rough=prep(acg("Tiles110", "Roughness"), "terrazzo_rgh", 512, gray=True, level=(0.2, 0.4)))
    MAT["kitchen_floor"] = make_mat("M_KitchenFloor",
                                    color=prep(acg("Tiles043", "Color"), "kfloor_col", S1, tint=(0.82, 0.82, 0.8)),
                                    normal=prep(acg("Tiles043", "NormalGL"), "kfloor_nrm", 512),
                                    rough=prep(acg("Tiles043", "Roughness"), "kfloor_rgh", 512, gray=True, level=(0.3, 0.5)))
    MAT["subway"] = make_mat("M_KitchenTile",
                             color=prep(acg("Tiles010", "Color"), "subway_col", S1, tint=(1.05, 1.05, 1.04)),
                             normal=prep(acg("Tiles010", "NormalGL"), "subway_nrm", 512),
                             rough=prep(acg("Tiles010", "Roughness"), "subway_rgh", 512, gray=True, level=(0.08, 0.2)))
    MAT["stainless"] = make_mat("M_Stainless",
                                normal=prep(acg("Metal012", "NormalGL"), "stain_nrm", 512),
                                rough=prep(acg("Metal012", "Roughness"), "stain_rgh", 512, gray=True, level=(0.22, 0.36)),
                                base=(0.78, 0.78, 0.78), metal_v=1.0)
    MAT["paint_staff"] = make_mat("M_PaintStaff",
                                  color=prep(ph("white_plaster_02", "diff"), "paint_staff", 512, desat=True,
                                             tint=(1.0, 1.02, 0.94), extra=["+level", "62%,100%"]),
                                  rough_v=0.7)
    MAT["paint_dado"] = make_mat("M_PaintDado", base=(0.16, 0.24, 0.22), rough_v=0.45)
    MAT["rubber"] = make_mat("M_Rubber", base=(0.05, 0.05, 0.05), rough_v=0.7)
    MAT["black_lacquer"] = make_mat("M_BlackLacquer", base=(0.015, 0.014, 0.013), rough_v=0.18)
    MAT["china"] = make_mat("M_China", base=(0.92, 0.91, 0.88), rough_v=0.12)
    MAT["silver"] = make_mat("M_Silver", base=(0.92, 0.92, 0.92), metal_v=1.0, rough_v=0.15)
    MAT["bottle_green"] = make_mat("M_BottleGreen", base=(0.02, 0.07, 0.03), rough_v=0.06)
    MAT["bottle_amber"] = make_mat("M_BottleAmber", base=(0.22, 0.08, 0.01), rough_v=0.06)
    MAT["bottle_clear"] = make_mat("M_BottleClear", base=(0.5, 0.52, 0.5), rough_v=0.04)
    MAT["label"] = make_mat("M_Label", base=(0.85, 0.8, 0.68), rough_v=0.6)
    MAT["shade"] = make_mat("M_LampShade", base=(1.0, 0.92, 0.78), emission_color=(1.0, 0.75, 0.45),
                            emission_strength=3.0, rough_v=0.8)
    MAT["candle"] = make_mat("M_CandleGlow", base=(1, 0.85, 0.6), emission_color=(1.0, 0.62, 0.25),
                             emission_strength=14)
    MAT["fluor"] = make_mat("M_Fluorescent", base=(1, 1, 1), emission_color=(0.95, 0.97, 1.0),
                            emission_strength=14)
    MAT["panel_light"] = make_mat("M_PanelLight", base=(1, 1, 1), emission_color=(1.0, 0.92, 0.8),
                                  emission_strength=9)
    MAT["fire"] = make_mat("M_Embers", base=(0.3, 0.1, 0.02), emission_color=(1.0, 0.36, 0.08),
                           emission_strength=10, rough_v=0.9)
    MAT["red_paint"] = make_mat("M_RedPaint", base=(0.5, 0.02, 0.02), rough_v=0.35)
    MAT["paper"] = make_mat("M_Paper", base=(0.85, 0.84, 0.8), rough_v=0.9)
    MAT["cork"] = make_mat("M_Cork", base=(0.45, 0.3, 0.17), rough_v=0.95)
    MAT["mirror"] = make_mat("M_Mirror", base=(0.95, 0.95, 0.95), metal_v=1.0, rough_v=0.02)
    MAT["locker"] = make_mat("M_LockerPaint", base=(0.32, 0.36, 0.36), metal_v=0.0, rough_v=0.42,
                             normal=prep(acg("Metal012", "NormalGL"), "stain_nrm", 512))
    MAT["grate"] = make_mat("M_CastIron", base=(0.03, 0.03, 0.03), metal_v=1.0, rough_v=0.55)
    MAT["checker"] = make_mat("M_CheckerMarble",
                              color=prep(make_checker("checker_col_src", acg("Marble021", "Color"), acg("Marble006", "Color"),
                                                      grout="#3a352f"), "checker_col", S2),
                              normal=prep(make_checker("checker_nrm_src", acg("Marble021", "NormalGL"),
                                                       acg("Marble006", "NormalGL")), "checker_nrm", S1),
                              rough_v=0.12)
    MAT["screen_off"] = make_mat("M_ScreenGlass", base=(0.01, 0.012, 0.014), rough_v=0.08)


# --------------------------------------------------------------------------------------------
# Mesh builder
# --------------------------------------------------------------------------------------------
BUILDERS = {}
COLLIDERS = []     # game-space AABBs
OBJ_INFO = {}      # object name -> dict(atlas=..., zone=..., dynamic=bool)


class MB:
    """Accumulates world-space quads/polys with UV0 for one (object, material)."""

    def __init__(self, name, mat, atlas, weld=True, origin=None, zone_id=None, dynamic=False):
        self.name, self.mat, self.atlas, self.weld = name, mat, atlas, weld
        self.origin = Vector(origin) if origin is not None else None
        self.zone = zone_id or ZONE
        self.dynamic = dynamic
        self.verts, self.faces, self.uvs, self.mats = [], [], [], []
        self.extra_mats = []

    def poly(self, pts, uvs, mat=None):
        i = len(self.verts)
        self.verts.extend(pts)
        self.faces.append(list(range(i, i + len(pts))))
        self.uvs.append(uvs)
        self.mats.append(mat)

    def quad(self, o, U, V, u0, u1, v0, v1, tile=1.0, off=(0, 0), rot=0, uvfun=None, mat=None):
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
        self.poly(pts, uvs, mat)

    def box(self, mn, mx, tile=1.0, off=(0, 0), skip=(), rot_sides=False, mat=None):
        x0, y0, z0 = mn
        x1, y1, z1 = mx
        X_, Y_, Z_ = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))
        r = 1 if rot_sides else 0
        if "+z" not in skip:
            self.quad((0, 0, z1), X_, Y_, x0, x1, y0, y1, tile, off, mat=mat)
        if "-z" not in skip:
            self.quad((0, 0, z0), Y_, X_, y0, y1, x0, x1, tile, off, mat=mat)
        if "-y" not in skip:
            self.quad((0, y0, 0), X_, Z_, x0, x1, z0, z1, tile, off, r, mat=mat)
        if "+y" not in skip:
            self.quad((0, y1, 0), -X_, Z_, -x1, -x0, z0, z1, tile, off, r, mat=mat)
        if "+x" not in skip:
            self.quad((x1, 0, 0), Y_, Z_, y0, y1, z0, z1, tile, off, r, mat=mat)
        if "-x" not in skip:
            self.quad((x0, 0, 0), -Y_, Z_, -y1, -y0, z0, z1, tile, off, r, mat=mat)

    def build(self):
        me = bpy.data.meshes.new(self.name)
        o = self.origin or Vector((0, 0, 0))
        me.from_pydata([tuple(Vector(v) - o) for v in self.verts], [], self.faces)
        uv = me.uv_layers.new(name="UVMap")
        for f, fuv in zip(me.polygons, self.uvs):
            for li, u in zip(f.loop_indices, fuv):
                uv.data[li].uv = u
        slots = [self.mat]
        for m in self.mats:
            if m is not None and m not in slots:
                slots.append(m)
        for m in slots:
            me.materials.append(m)
        if len(slots) > 1:
            for f, m in zip(me.polygons, self.mats):
                f.material_index = slots.index(m) if m is not None else 0
        ob = bpy.data.objects.new(self.name, me)
        ob.location = o
        scene.collection.objects.link(ob)
        if self.weld:
            bm = bmesh.new()
            bm.from_mesh(me)
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0004)
            bm.to_mesh(me)
            bm.free()
        me.validate()
        OBJ_INFO[ob.name] = {"atlas": self.atlas, "zone": self.zone, "dynamic": self.dynamic}
        return ob


def atlas_id(atlas, zid=None):
    if atlas is None:
        return None
    return f"{zid or ZONE}_{atlas}"


def mb(key, mat, atlas, zone_id=None):
    """Get or create the builder for (zone, key). atlas is zone-local ('A', 'W', 'P'...) or None."""
    z = zone_id or ZONE
    k = f"{z}__{key}"
    if k not in BUILDERS:
        BUILDERS[k] = MB(k, MAT[mat] if isinstance(mat, str) else mat, atlas_id(atlas, z), zone_id=z)
    return BUILDERS[k]


def dyn(key, mat, atlas, origin, zone_id=None):
    """A separate dynamic object (door leaf, elevator car) with its origin at a pivot point."""
    z = zone_id or ZONE
    k = key
    if k not in BUILDERS:
        BUILDERS[k] = MB(k, MAT[mat] if isinstance(mat, str) else mat, atlas_id(atlas, z), origin=origin,
                         zone_id=z, dynamic=True)
    return BUILDERS[k]


def collide(mn, mx, shrink=0.0, kind="solid"):
    """Register a Blender-space AABB as a game-space collider. Returns its index."""
    x0, y0, z0 = mn
    x1, y1, z1 = mx
    s = shrink
    COLLIDERS.append({"min": [round(x0 + s, 3), round(z0, 3), round(-y1 + s, 3)],
                      "max": [round(x1 - s, 3), round(z1, 3), round(-y0 - s, 3)], "kind": kind})
    return len(COLLIDERS) - 1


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


def panel_wall(name, mat, atlas, o, U, V, u0, u1, v0, v1, pw, ph_, holes=(), joint=0.005,
               tile=None, jitter=True, stagger=True):
    """Cladding panels with recessed joints. Panels use per-panel random UV offsets (stone variation)."""
    o, U, V = Vector(o), Vector(U), Vector(V)
    N = U.cross(V)
    pan = mb(name, mat, atlas)
    jnt = mb(name + "_joint", "joint", atlas)
    tile = tile or max(pw, ph_) * 1.6
    for r in subtract_rects(u0, u1, v0, v1, holes):
        jnt.quad(o - N * 0.008, U, V, r[0], r[1], r[2], r[3], 4.0)
        row0 = math.floor((r[2] - v0) / ph_)
        row1 = math.ceil((r[3] - v0) / ph_)
        for row in range(row0, row1):
            sh = (pw * 0.5) if (stagger and row % 2) else 0.0
            c0 = math.floor((r[0] - u0 + sh) / pw) - 1
            c1 = math.ceil((r[1] - u0 + sh) / pw) + 1
            for col in range(c0, c1):
                cu0 = u0 + col * pw - sh
                cu1 = cu0 + pw
                cv0 = v0 + row * ph_
                cv1 = cv0 + ph_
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


def floor_tiles(name, mat, atlas, x0, x1, y0, y1, z, size, tex_tile=None, rotate=True):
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
            rot = int(hash01(name, i, j, 5) * 4) if rotate else 0

            def uvf(p, uu, vv, ax=ax, ay=ay, ox=ox, oy=oy, rot=rot):
                lu, lv = (p.x - ax) / tex_tile, (p.y - ay) / tex_tile
                for _ in range(rot):
                    lu, lv = lv, -lu
                return (lu + ox, lv + oy)
            b.quad((0, 0, z), (1, 0, 0), (0, 1, 0), ax, bx, ay, by, uvfun=uvf)


def plain_floor(name, mat, atlas, x0, x1, y0, y1, z, tile=2.0, down=False):
    b = mb(name, mat, atlas)
    if down:
        b.quad((0, 0, z), (0, 1, 0), (1, 0, 0), y0, y1, x0, x1, tile)
    else:
        b.quad((0, 0, z), (1, 0, 0), (0, 1, 0), x0, x1, y0, y1, tile)


def cylinder(name, mat, atlas, cx, cy, z0, z1, r, seg=40, tile=1.0, caps=True, builder=None):
    b = builder or mb(name, mat, atlas)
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


def disk(name, mat, atlas, cx, cy, z, r0, r1, seg=96, tile=1.0, up=True, builder=None):
    """Flat annulus (r0>0) or disk (r0==0) facing +Z (or -Z)."""
    b = builder or mb(name, mat, atlas)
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


def lathe(builder, cx, cy, z, profile, seg=24, tile=0.2, mat=None, close_top=False):
    """Surface of revolution. profile: [(r, h), ...] from bottom to top (outer surface, normals out)."""
    pts_ring = []
    for (r, h) in profile:
        ring = [Vector((cx + r * math.cos(2 * math.pi * i / seg), cy + r * math.sin(2 * math.pi * i / seg), z + h))
                for i in range(seg)]
        pts_ring.append(ring)
    vacc = 0.0
    for k in range(len(profile) - 1):
        (r0, h0), (r1, h1) = profile[k], profile[k + 1]
        dl = math.hypot(r1 - r0, h1 - h0)
        for i in range(seg):
            j = (i + 1) % seg
            a, b_ = pts_ring[k][i], pts_ring[k][j]
            c, d = pts_ring[k + 1][j], pts_ring[k + 1][i]
            u0, u1 = i / seg, (i + 1) / seg
            builder.poly([a, b_, c, d], [(u0, vacc / tile), (u1, vacc / tile), (u1, (vacc + dl) / tile),
                                         (u0, (vacc + dl) / tile)], mat)
        vacc += dl
    if close_top and profile[-1][0] > 1e-4:
        ring = pts_ring[-1]
        builder.poly(ring, [(0.5 + 0.5 * math.cos(2 * math.pi * i / seg), 0.5 + 0.5 * math.sin(2 * math.pi * i / seg))
                            for i in range(seg)], mat)


X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)
NX, NY = (-1, 0, 0), (0, -1, 0)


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
    o2 = bpy.data.objects.new(f"{ZONE}__{name}", me)
    scene.collection.objects.link(o2)
    me.materials.clear()
    me.materials.append(MAT[mat])
    uv = me.uv_layers.new(name="UVMap")
    for l in me.loops:
        v = me.vertices[l.vertex_index].co
        uv.data[l.index].uv = (v.x * 2, v.z * 2)
    OBJ_INFO[o2.name] = {"atlas": None, "zone": ZONE, "dynamic": False}
    return o2


# --------------------------------------------------------------------------------------------
# Soft furnishings: beveled / subdivided boxes (mattresses, cushions, pillows, upholstery)
# --------------------------------------------------------------------------------------------
def soft_box(name, mat, atlas, mn, mx, bevel=0.03, subdiv=0, squash=None, rot=0.0, segments=3, tile=0.6):
    """A rounded box object (bevel modifier, optional subdivision and top 'squash' for pillows)."""
    cx, cy, cz = [(a + b) / 2 for a, b in zip(mn, mx)]
    sx, sy, sz = [(b - a) for a, b in zip(mn, mx)]
    bm_ = bmesh.new()
    bmesh.ops.create_cube(bm_, size=1.0)
    me = bpy.data.meshes.new(f"{ZONE}__{name}")
    bm_.to_mesh(me)
    bm_.free()
    ob = bpy.data.objects.new(f"{ZONE}__{name}", me)
    scene.collection.objects.link(ob)
    ob.scale = (sx, sy, sz)
    ob.location = (cx, cy, cz)
    ob.rotation_euler = (0, 0, math.radians(rot))
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel > 0:
        m = ob.modifiers.new("bev", "BEVEL")
        m.width = min(bevel, min(sx, sy, sz) * 0.49)
        m.segments = segments
        m.limit_method = "NONE"
        bpy.ops.object.modifier_apply(modifier=m.name)
    if subdiv:
        m = ob.modifiers.new("sub", "SUBSURF")
        m.levels = subdiv
        m.render_levels = subdiv
        bpy.ops.object.modifier_apply(modifier=m.name)
    if squash:
        # pillows: pull the centre of the top/bottom faces outward, edges stay thin
        for v in me.vertices:
            rx = abs(v.co.x) / (sx / 2)
            ry = abs(v.co.y) / (sy / 2)
            k = max(0.0, 1 - max(rx, ry) ** 2)
            v.co.z *= (1 - squash) + squash * k * 1.6
    # box-projected UVs in world units
    uv = me.uv_layers.new(name="UVMap")
    for poly in me.polygons:
        n = poly.normal
        for li in poly.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            if abs(n.z) > max(abs(n.x), abs(n.y)):
                u, v = co.x, co.y
            elif abs(n.x) > abs(n.y):
                u, v = co.y, co.z
            else:
                u, v = co.x, co.z
            uv.data[li].uv = (u / tile, v / tile)
    for p in me.polygons:
        p.use_smooth = True
    me.materials.append(MAT[mat] if isinstance(mat, str) else mat)
    OBJ_INFO[ob.name] = {"atlas": atlas_id(atlas), "zone": ZONE, "dynamic": False}
    return ob


def drape(name, mat, atlas, x0, x1, y, z0, z1, depth=0.06, folds=None, facing=-1, axis="x"):
    """Pleated curtain hanging in a vertical plane (axis 'x': spans x0..x1 at y; 'y': spans y at x=y)."""
    b = mb(name, mat, atlas)
    w = abs(x1 - x0)
    n = folds or max(3, int(w / 0.14))
    seg = n * 4
    pts = []
    for i in range(seg + 1):
        t = i / seg
        a = x0 + (x1 - x0) * t
        d = math.sin(t * n * 2 * math.pi) * depth * 0.5 + depth * 0.5
        pts.append((a, d))
    for i in range(seg):
        (a0, d0), (a1, d1) = pts[i], pts[i + 1]
        if axis == "x":
            p00 = Vector((a0, y + facing * d0, z0))
            p10 = Vector((a1, y + facing * d1, z0))
        else:
            p00 = Vector((y + facing * d0, a0, z0))
            p10 = Vector((y + facing * d1, a1, z0))
        p11 = p10 + Vector((0, 0, z1 - z0))
        p01 = p00 + Vector((0, 0, z1 - z0))
        u0, u1 = i / seg * w / 0.8, (i + 1) / seg * w / 0.8
        quad = [p00, p10, p11, p01]
        # winding so the normal faces into the room (facing direction)
        if (axis == "x" and (x1 - x0) * facing > 0) or (axis == "y" and (x1 - x0) * facing < 0):
            quad = list(reversed(quad))
            b.poly(quad, [(u0, z1 / 0.8), (u1, z1 / 0.8), (u1, z0 / 0.8), (u0, z0 / 0.8)][::-1])
        else:
            b.poly(quad, [(u0, z0 / 0.8), (u1, z0 / 0.8), (u1, z1 / 0.8), (u0, z1 / 0.8)])


# --------------------------------------------------------------------------------------------
# Imported models (Poly Haven, CC0)
# --------------------------------------------------------------------------------------------
_model_cache = {}
DECIMATE = {"potted_plant_02": 0.13, "brass_vase_01": 0.2, "horse_statue_01": 0.25, "marble_bust_01": 0.3,
            "ceramic_vase_01": 0.3, "antique_ceramic_vase_01": 0.4, "Chandelier_03": 0.45, "Chandelier_01": 0.45,
            "vintage_suitcase": 0.5, "throw_pillows_01": 0.5,
            # Milestone 2 (mobile triangle budget)
            "dining_chair_02": 0.12, "GreenChair_01": 0.55, "Chandelier_02": 0.35, "wine_bottles_01": 0.25,
            "tea_set_01": 0.2, "ornate_mirror_01": 0.35, "fancy_picture_frame_02": 0.12,
            "vintage_cabinet_01": 0.15, "potted_plant_01": 0.07, "bar_chair_round_01": 0.25, "sofa_03": 0.6,
            "modern_arm_chair_01": 0.5, "CashRegister_01": 0.3, "brass_goblets": 0.3, "pot_enamel_01": 0.3,
            "steel_frame_shelves_01": 0.5, "steel_frame_shelves_03": 0.5, "metal_stool_02": 0.4,
            "plastic_crate_01": 0.4, "mounted_fluorescent_lights": 0.3, "metal_office_desk": 0.6,
            "desk_lamp_arm_01": 0.35, "binder_notebook": 0.5, "stationery_supplies": 0.3, "wall_clock": 0.4,
            "drawer_cabinet": 0.2, "television_02": 0.25, "GothicCommode_01": 0.6, "mantel_clock_01": 0.2,
            "side_table_01": 0.8, "hanging_picture_frame_03": 0.15, "wicker_basket_02": 0.2,
            "multi_cleaner_bottle": 0.4, "industrial_storage_cart": 0.3, "classic_laptop": 0.3,
            "potted_plant_04": 0.3,
            # Phase 3 set dressing (small objects seen up close only: aggressive)
            "book_encyclopedia_set_01": 0.06, "wooden_candlestick": 0.02, "ceramic_vase_02": 0.25,
            "ceramic_vase_03": 0.25, "ceramic_vase_04": 0.25, "brass_vase_02": 0.3, "chess_set": 0.06,
            "vintage_oil_lamp": 0.3, "magnifying_glass_01": 0.2, "alarm_clock_01": 0.2, "jug_01": 0.3,
            "metal_jug": 0.3, "wooden_bowl_01": 0.12, "wooden_bowl_02": 0.3, "croissant": 0.5, "carrot_cake": 0.12,
            "strawberry_chocolate_cake": 0.08, "food_apple_01": 0.15, "food_pears_asian_01": 0.1,
            "food_pomegranate_01": 0.15, "lemon": 0.25, "food_lime_01": 0.15, "brass_pot_01": 0.4,
            "ceramic_pot": 0.4, "wooden_cutting_board": 0.3, "wooden_spoon": 0.15, "yellow_onion": 0.2,
            "sweet_potato": 0.4, "wooden_crate_01": 0.4, "cardboard_box_01": 0.08, "CheeseBox_01": 1.0,
            "round_spectacles": 0.12, "vintage_pocket_watch": 0.08, "wicker_basket_01": 0.08, "cigarette_case": 0.06,
            "vintage_lighter": 0.3, "wooden_broom": 0.1, "dustpan": 0.3, "wooden_bucket_01": 0.3,
            "bleach_bottle": 0.3, "trashbag": 0.3, "vintage_telephone_wall_clock": 0.12,
            "vintage_radio_transceiver": 0.07, "vintage_stapler": 0.25, "clipboard": 0.2,
            "carved_wooden_elephant": 0.5, "standing_picture_frame_01": 0.6, "standing_picture_frame_02": 0.4,
            "brass_vase_03": 0.5}


def load_model(mid, decimate=None):
    if (mid, decimate) in _model_cache:
        return _model_cache[(mid, decimate)]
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
    uvl = src.data.uv_layers
    while len(uvl) > 1:
        uvl.remove(uvl[-1])
    if len(uvl):
        uvl[0].name = "UVMap"
    scene.collection.objects.unlink(src)  # template lives outside the scene
    _model_cache[(mid, decimate)] = src
    return src


def place(mid, x, y, z=0.0, rot=0.0, scale=1.0, atlas="P", solid=True, shrink=0.06, decimate=None,
          name=None, tilt=0.0, kind="prop"):
    """rot: degrees, model front (-Y) is rotated by rot around Z (90 => faces +X).
    atlas is zone-local ('P' = props atlas, None = not lightmapped)."""
    tpl = load_model(mid, decimate or DECIMATE.get(mid))
    ob = tpl.copy()
    ob.data = tpl.data.copy()
    ob.name = f"{ZONE}__{name or mid}"
    scene.collection.objects.link(ob)
    ob.matrix_world = (Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.radians(rot), 4, "Z")
                       @ Matrix.Rotation(math.radians(tilt), 4, "X") @ Matrix.Scale(scale, 4))
    bpy.context.view_layer.update()
    OBJ_INFO[ob.name] = {"atlas": atlas_id(atlas), "zone": ZONE, "dynamic": False}
    record_seats(mid, x, y, z, rot, scale)
    if solid:
        bb = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
        mn = Vector((min(v.x for v in bb), min(v.y for v in bb), min(v.z for v in bb)))
        mxv = Vector((max(v.x for v in bb), max(v.y for v in bb), max(v.z for v in bb)))
        collide(tuple(mn), tuple(mxv), shrink=shrink, kind=kind)
    return ob


def top_of(ob):
    return max((ob.matrix_world @ Vector(c)).z for c in ob.bound_box)


def bounds_of(ob):
    bb = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    return (Vector((min(v.x for v in bb), min(v.y for v in bb), min(v.z for v in bb))),
            Vector((max(v.x for v in bb), max(v.y for v in bb), max(v.z for v in bb))))


# --------------------------------------------------------------------------------------------
# Lights (bake + probe only; the game uses the baked result)
# --------------------------------------------------------------------------------------------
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


# --------------------------------------------------------------------------------------------
# Level data shared with the runtime
# --------------------------------------------------------------------------------------------
WALKABLE = []     # game-space walkable surfaces
CEILINGS = []     # game-space ceiling regions for the camera: {min:[x,z], max:[x,z], y0, y1, h}
DOORS = []        # door definitions (runtime animates them)
PORTALS = []      # zone connections: {a, b, door?, min, max} (game space box)
ELEVATORS = []
NPCS = []

# Seats NPCs can use (Milestone 3 schedules): model id -> (pose, local seat offsets along the
# model's width in metres, before scale). Seated NPCs sit at the chair's origin facing away
# from the model front (yaw = place rot - 180), like the hand-placed diners.
SEAT_MODELS = {
    "dining_chair_02": ("sit_table", (0.0,)),
    "GreenChair_01": ("sit_table", (0.0,)),
    "modern_arm_chair_01": ("sit_idle", (0.0,)),
    "sofa_03": ("sit_idle", (-0.5, 0.5)),
}
SEATS = []


def record_seats(mid, x, y, z, rot, scale):
    if mid not in SEAT_MODELS:
        return
    pose, offsets = SEAT_MODELS[mid]
    a = math.radians(rot)
    for k, off in enumerate(offsets):
        # the model's local +X axis after rotation
        sx, sy = x + math.cos(a) * off * scale, y + math.sin(a) * off * scale
        SEATS.append({"id": f"{ZONE}:{mid}:{len(SEATS)}", "model": mid, "pose": pose,
                      "position": [round(v, 3) for v in g((sx, sy, z))],
                      "rotY": math.radians(rot - 180.0), "zone": ZONE})
SIGNS = []        # (zone, text) for HUD location names


def g(v):  # blender -> game coords
    return [round(v[0], 4), round(v[2], 4), round(-v[1], 4)]


def walk_flat(x0, x1, y0, y1, h):
    """Blender-space rectangle at height h."""
    WALKABLE.append({"type": "flat", "min": [round(x0, 3), round(-y1, 3)], "max": [round(x1, 3), round(-y0, 3)],
                     "h": h})


def walk_ramp_y(x0, x1, y0, y1, h_at_y0, h_at_y1):
    """Ramp rising along Blender +Y (game -Z)."""
    WALKABLE.append({"type": "ramp", "min": [round(x0, 3), round(-y1, 3)], "max": [round(x1, 3), round(-y0, 3)],
                     "axis": "z", "h0": h_at_y1, "h1": h_at_y0})


def ceiling(x0, x1, y0, y1, z_floor, h):
    CEILINGS.append({"min": [round(x0, 3), round(-y1, 3)], "max": [round(x1, 3), round(-y0, 3)],
                     "y0": z_floor - 0.5, "y1": z_floor + 2.5, "h": h})


def portal(a, b, mn, mx, door=None):
    """Zone connection through an opening; mn/mx Blender-space box covering the opening."""
    gmn, gmx = g(mn), g(mx)
    PORTALS.append({"a": a, "b": b, "door": door,
                    "min": [min(gmn[i], gmx[i]) for i in range(3)], "max": [max(gmn[i], gmx[i]) for i in range(3)]})


def npc(nid, model, anim, x, y, z, yaw_deg, zone_id=None, behavior=None):
    """yaw_deg: facing direction, Blender degrees counter-clockwise from +Y (0 = facing north / +Y,
    90 = facing west / -X, 180 = facing the street / -Y, -90 = facing east / +X). Matches the
    Milestone 1 manifest convention (rotY).
    behavior: None (idle variations of `anim`), idle(...) or route(...)."""
    e = {"id": nid, "model": model, "anim": anim, "position": g((x, y, z)),
         "rotY": math.radians(yaw_deg), "zone": zone_id or ZONE}
    if behavior is not None:
        e["behavior"] = behavior
    NPCS.append(e)


def idle(anims=None, hold=None):
    """Ambient idle behaviour: cycle performances (anims) with hold times in the range `hold` (s)."""
    b = {"type": "idle"}
    if anims:
        b["anims"] = list(anims)
    if hold:
        b["hold"] = list(hold)
    return b


def rp(x, y, z=0.0, wait=None, anims=None, face=None, door=None):
    """A route point (Blender coords). wait: (min, max) s; face: yaw in degrees (npc() convention);
    door: id of a door between this point and the next one."""
    p = {"p": g((x, y, z))}
    if wait:
        p["wait"] = list(wait)
    if anims:
        p["anims"] = list(anims)
    if face is not None:
        p["face"] = round(math.radians(face), 4)
    if door:
        p["door"] = door
    return p


def route(points, walk="walk", speed=None, loop=True, start=0):
    b = {"type": "route", "points": points, "walk": walk, "loop": loop, "start": start}
    if speed:
        b["speed"] = speed
    return b
