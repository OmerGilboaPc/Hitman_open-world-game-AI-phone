"""
Grand Lobby (Milestone 1 vertical slice), ported into the zoned hotel build.

Architecture, materials, furniture and lights are unchanged from Milestone 1. Milestone 2 changes:
  * the closed decorative doors became working doors (dynamic leaves, see DOORS):
      west wall  -> Bar 31 (double walnut doors)
      north wall -> staff corridor (STAFF ONLY door) and a concealed walnut door behind reception
      mezzanine  -> first-floor guest corridor (double doors)
      east wall  -> The Orangery restaurant (bronze/glass double doors) and three elevator cars
  * wall colliders are split around those openings
  * the dark vestibule box behind the restaurant doors is replaced by the real restaurant foyer
"""
import math

import numpy as np
from mathutils import Vector

from . import common as C
from .common import (idle, route, rp, MAT, X, Y, Z, NX, NY, mb, dyn, collide, subtract_rects, panel_wall, plain_wall,
                     floor_tiles, cylinder, disk, text_mesh, place, top_of, add_light, K, walk_flat, walk_ramp_y,
                     ceiling, portal, npc)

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
ELEV_Y = [-5.0, -1.5, 2.0]
WALL_T = 0.3              # thickness between the lobby and the neighbouring rooms

# openings (Blender coordinates)
BAR_DOOR = (7.6, 9.4, 2.8)            # west wall, y range, height
STAFF_DOOR = (7.8, 9.0, 2.3)          # north wall, x range, height
RECEPTION_DOOR = (5.3, 6.25, 2.4)     # north wall behind the desk (walnut flank panel)
MEZZ_DOOR = (-11.0, -9.4, 6.4)        # north wall at mezzanine level, top
REST_DOOR = (5.2, 8.2, 3.0)           # east wall, y range, height

C.zone("lobby", "Grand Lobby", [(X0, Y0, 0, X1, Y1, HC), (X0 - WALL_T, 7.6, 0, X0, 9.4, 2.8)],
       probe=(0.0, -1.5, 1.7), probe_box=(X0, Y0, 0, X1, Y1, HC), probe_res=1024)


def wall_colliders(axis, fixed, side, a0, a1, holes, z1=12.0, t=WALL_T):
    """Collider slab along a wall with door holes cut out. axis 'x': wall along x at y=fixed,
    slab extends to y=fixed+side*t. holes: (a0, a1, z0, z1)."""
    for r in subtract_rects(a0, a1, 0.0, z1, holes):
        if axis == "x":
            ya, yb = sorted((fixed, fixed + side * t))
            collide((r[0], ya, r[2]), (r[1], yb, r[3]))
        else:
            xa, xb = sorted((fixed, fixed + side * t))
            collide((xa, r[0], r[2]), (xb, r[1], r[3]))


def door_collider(mn, mx):
    return collide(mn, mx, kind="door")


def build():
    C.set_zone("lobby")
    # ----------------------------------------------------------------------------------------
    # FLOORS
    # ----------------------------------------------------------------------------------------
    floor_tiles("Floor_Field", "floor", "A", X0, X1, Y0, Y1, 0.0, 1.2)
    disk("Floor_Inlay_Black", "black", "A", 0, 0, 0.004, 3.05, 3.35, tile=1.5)
    disk("Floor_Inlay_White", "white", "A", 0, 0, 0.004, 0.75, 3.05, tile=2.0)
    disk("Floor_Inlay_Black", "black", "A", 0, 0, 0.004, 0.0, 0.75, tile=1.5)
    for (bx0, bx1, by0, by1) in [(-12.2, -6.2, -8.6, -1.6), (6.9, 12.0, -8.8, -4.4)]:
        w = 0.22
        b = mb("Floor_Inlay_Black", "black", "A")
        b.box((bx0, by0, 0), (bx1, by0 + w, 0.004), 1.5, skip=("-z",))
        b.box((bx0, by1 - w, 0), (bx1, by1, 0.004), 1.5, skip=("-z",))
        b.box((bx0, by0 + w, 0), (bx0 + w, by1 - w, 0.004), 1.5, skip=("-z",))
        b.box((bx1 - w, by0 + w, 0), (bx1, by1 - w, 0.004), 1.5, skip=("-z",))
    mb("Rug_Lounge", "rug", "A").box((-11.7, -7.9, 0.0), (-6.7, -2.3, 0.012), 1.2, skip=("-z",))
    mb("Mat_Entrance", "mat", "A").box((-2.2, -9.7, 0.0), (2.2, -8.0, 0.01), 1.0, skip=("-z",))
    # exterior paving + kerb (visible through the facades of the lobby and the restaurant)
    floor_tiles("Exterior_Paving", "paving", "A", -30, 46, -26, -10.35, -0.15, 1.5)
    mb("Exterior_Step", "paving", "A").box((-14.0, -10.35, -0.15), (14.0, -10.0, 0.0), 1.5, skip=("-z", "+y"))
    # thresholds in the new openings (marble, continuous with the lobby floor)
    th = mb("Thresholds", "white", "A")
    th.box((X0 - WALL_T, BAR_DOOR[0], -0.02), (X0, BAR_DOOR[1], 0.0), 1.2, skip=("-z",))
    th.box((STAFF_DOOR[0], Y1, -0.02), (STAFF_DOOR[1], Y1 + WALL_T, 0.0), 1.2, skip=("-z",))
    th.box((RECEPTION_DOOR[0], Y1, -0.02), (RECEPTION_DOOR[1], Y1 + WALL_T, 0.0), 1.2, skip=("-z",))
    th.box((MEZZ_DOOR[0], Y1, MZ_H - 0.02), (MEZZ_DOOR[1], Y1 + WALL_T, MZ_H), 1.2, skip=("-z",))

    # ----------------------------------------------------------------------------------------
    # WALLS
    # ----------------------------------------------------------------------------------------
    N_HOLES_LOW = [(-7.2, 7.2, 0, LOWER), (STAFF_DOOR[0], STAFF_DOOR[1], 0, STAFF_DOOR[2])]
    o_n = (0, Y1, 0)
    panel_wall("Wall_Travertine", "trav", "B", o_n, X, Z, X0, X1, 0, LOWER, 1.2, 0.6,
               N_HOLES_LOW + [(-14, -6, 3.6, 4.0)])
    plain_wall("Wall_Plaster", "plaster", "B", o_n, X, Z, X0, X1, LOWER, H,
               holes=[(MEZZ_DOOR[0], MEZZ_DOOR[1], LOWER, MEZZ_DOOR[2]), (-14, -6, LOWER, MZ_H + 1.2)])
    panel_wall("Wall_Travertine", "trav", "B", o_n, X, Z, X0, MZ[1], MZ_H, MZ_H + 1.2, 1.2, 0.6,
               [(MEZZ_DOOR[0], MEZZ_DOOR[1], MZ_H, MEZZ_DOOR[2])])
    o_w = (X0, 0, 0)
    W_HOLES = [(BAR_DOOR[0], BAR_DOOR[1], 0, BAR_DOOR[2])]
    panel_wall("Wall_Travertine", "trav", "B", o_w, Y, Z, Y0, Y1, 0, LOWER, 1.2, 0.6, W_HOLES + [(6.5, 10, 3.6, 4.0)])
    plain_wall("Wall_Plaster", "plaster", "B", o_w, Y, Z, Y0, Y1, LOWER, H, holes=[(6.5, 10, LOWER, MZ_H + 1.2)])
    panel_wall("Wall_Travertine", "trav", "B", o_w, Y, Z, MZ[2], Y1, MZ_H, MZ_H + 1.2, 1.2, 0.6)
    o_e = (X1, 0, 0)
    E_HOLES = [(-y - 0.65, -y + 0.65, 0, 2.55) for y in ELEV_Y] + [(-8.2, -5.2, 0, 3.0)]
    panel_wall("Wall_Travertine", "trav", "B", o_e, NY, Z, -Y1, -Y0, 0, LOWER, 1.2, 0.6, E_HOLES)
    plain_wall("Wall_Plaster", "plaster", "B", o_e, NY, Z, -Y1, -Y0, LOWER, H)
    o_s = (0, Y0, 0)
    plain_wall("Wall_Plaster", "plaster", "B", o_s, NX, Z, -X1, -X0, 6.6, H)
    panel_wall("Wall_Travertine", "trav", "B", o_s, NX, Z, -X1, -13.6, 0, 6.6, 1.2, 0.6)
    panel_wall("Wall_Travertine", "trav", "B", o_s, NX, Z, 13.6, -X0, 0, 6.6, 1.2, 0.6)

    # door reveals through the wall thickness (stone, like the wall face)
    rv = mb("Door_Reveals", "trav", "B")
    y0_, y1_, hh = BAR_DOOR
    rv.quad((0, y0_, 0), NX, Z, -X0, -(X0 - WALL_T), 0, hh, 1.2)            # faces +y
    rv.quad((0, y1_, 0), X, Z, X0 - WALL_T, X0, 0, hh, 1.2)                # faces -y
    rv.quad((0, 0, hh), Y, X, y0_, y1_, X0 - WALL_T, X0, 1.2)              # soffit, faces -z
    for (a, b_, hh, z0) in [(STAFF_DOOR[0], STAFF_DOOR[1], STAFF_DOOR[2], 0.0),
                            (RECEPTION_DOOR[0], RECEPTION_DOOR[1], RECEPTION_DOOR[2], 0.0),
                            (MEZZ_DOOR[0], MEZZ_DOOR[1], MEZZ_DOOR[2], MZ_H)]:
        rv.quad((a, 0, 0), Y, Z, Y1, Y1 + WALL_T, z0, hh, 1.2)                # faces +x
        rv.quad((b_, 0, 0), NY, Z, -(Y1 + WALL_T), -Y1, z0, hh, 1.2)          # faces -x
        rv.quad((0, 0, hh), Y, X, Y1, Y1 + WALL_T, a, b_, 1.2)                # soffit faces -z
    y0_, y1_, hh = REST_DOOR
    rvw = mb("Door_Reveals_Walnut", "walnut", "B")
    rvw.quad((0, y0_, 0), NX, Z, -(X1 + WALL_T), -X1, 0, hh, 1.2)             # faces +y
    rvw.quad((0, y1_, 0), X, Z, X1, X1 + WALL_T, 0, hh, 1.2)                  # faces -y
    rvw.quad((0, 0, hh), Y, X, y0_, y1_, X1, X1 + WALL_T, 1.2)                # soffit

    # wall colliders (thick slabs outside the interior) with the new openings cut out
    wall_colliders("y", X0, -1, Y0 - 0.5, Y1 + 0.5, [(BAR_DOOR[0], BAR_DOOR[1], -1, BAR_DOOR[2])])
    e_holes = [(y - 0.65, y + 0.65, -1, 2.55) for y in ELEV_Y] + [(REST_DOOR[0], REST_DOOR[1], -1, REST_DOOR[2])]
    wall_colliders("y", X1, 1, Y0 - 0.5, Y1 + 0.5, e_holes)
    wall_colliders("x", Y1, 1, X0 - 0.5, X1 + 0.5,
                   [(STAFF_DOOR[0], STAFF_DOOR[1], -1, STAFF_DOOR[2]),
                    (RECEPTION_DOOR[0], RECEPTION_DOOR[1], -1, RECEPTION_DOOR[2]),
                    (MEZZ_DOOR[0], MEZZ_DOOR[1], MZ_H, MEZZ_DOOR[2])])
    collide((X0 - 0.5, Y0 - 0.5, 0), (X1 + 0.5, Y0, 12))   # facade glass (street doors stay closed)

    # --- reception feature wall: walnut flanks + backlit onyx -------------------------------
    rd = RECEPTION_DOOR
    panel_wall("Wall_Walnut", "walnut", "B", (0, Y1 - 0.02, 0), X, Z, -7.2, -4.35, 0, LOWER, 0.95, LOWER,
               stagger=False, tile=2.4)
    panel_wall("Wall_Walnut", "walnut", "B", (0, Y1 - 0.02, 0), X, Z, 4.35, 7.2, 0, LOWER, 0.95, LOWER,
               stagger=False, tile=2.4, holes=[(rd[0], rd[1], 0, rd[2])])
    panel_wall("Wall_Walnut", "walnut", "B", (0, Y1 - 0.02, 0), X, Z, -4.35, 4.35, 0, 0.9, 1.45, 0.9,
               stagger=False, tile=2.4)
    plain_wall("Wall_Backing", "joint", "B", (0, Y1, 0), X, Z, -7.2, 7.2, 0.0, LOWER, holes=[(rd[0], rd[1], 0, rd[2])])
    onyx = mb("Onyx_Backlit", "onyx", None)
    for k in range(4):
        a0 = -4.2 + k * 2.1
        onyx.quad((0, Y1 - 0.03, 0), X, Z, a0 + 0.004, a0 + 2.1 - 0.004, 0.9, 5.0, tile=2.3,
                  off=(0.13 * k, 0.07 * k))
    br = mb("Trim_Brass", "brass", "B")
    br.box((-4.32, Y1 - 0.09, 0.82), (4.32, Y1 - 0.01, 0.9), 0.5)
    br.box((-4.32, Y1 - 0.09, 5.0), (4.32, Y1 - 0.01, 5.08), 0.5)
    br.box((-4.32, Y1 - 0.09, 0.82), (-4.2, Y1 - 0.01, 5.08), 0.5)
    br.box((4.2, Y1 - 0.09, 0.82), (4.32, Y1 - 0.01, 5.08), 0.5)

    # --- skirting, string course, cornice ----------------------------------------------------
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
    runs = []
    uplights = []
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
            uplights.append((ax, f, a0, a1, s))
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

    # ----------------------------------------------------------------------------------------
    # CEILING with central coffer + cove lighting
    # ----------------------------------------------------------------------------------------
    ceil = mb("Ceiling", "ceiling", "B")
    cx0, cx1, cy0, cy1 = COF
    for r in subtract_rects(X0, X1, Y0, Y1, [(cx0, cx1, cy0, cy1)]):
        ceil.quad((0, 0, H), Y, X, r[2], r[3], r[0], r[1], 3.0)
    ceil.quad((0, 0, HC), Y, X, cy0, cy1, cx0, cx1, 3.0)
    ceil.quad((0, cy0, 0), NX, Z, -cx1, -cx0, H, HC, 3.0)
    ceil.quad((0, cy1, 0), X, Z, cx0, cx1, H, HC, 3.0)
    ceil.quad((cx0, 0, 0), Y, Z, cy0, cy1, H, HC, 3.0)
    ceil.quad((cx1, 0, 0), NY, Z, -cy1, -cy0, H, HC, 3.0)
    dw = mb("Coffer_Beam", "ceiling", "B")
    d, lip = 0.35, 0.18
    dw.box((cx0, cy0, H - 0.28), (cx1, cy0 + d, H), 1.5, skip=("+z",))
    dw.box((cx0, cy1 - d, H - 0.28), (cx1, cy1, H), 1.5, skip=("+z",))
    dw.box((cx0, cy0 + d, H - 0.28), (cx0 + d, cy1 - d, H), 1.5, skip=("+z",))
    dw.box((cx1 - d, cy0 + d, H - 0.28), (cx1, cy1 - d, H), 1.5, skip=("+z",))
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

    downlights = []
    for x in np.arange(-12.0, 12.01, 3.0):
        for y in np.arange(-8.0, 8.01, 3.2):
            if cx0 - 0.6 < x < cx1 + 0.6 and cy0 - 0.6 < y < cy1 + 0.6:
                continue
            if MZ[0] <= x <= MZ[1] and MZ[2] - 0.3 <= y <= MZ[3]:
                continue
            downlights.append((float(x), float(y), H))
    for x in (-12.5, -9.5, -7.0):
        for y in (7.4, 9.0):
            downlights.append((x, y, MZ_H - MZ_T))
    for x, y, z in downlights:
        disk("Downlight_Trim", "brass", None, x, y, z - 0.004, 0.07, 0.1, seg=24, up=False)
        disk("Downlight_Lens", "downlight", None, x, y, z - 0.006, 0.0, 0.07, seg=24, up=False)

    # ----------------------------------------------------------------------------------------
    # COLUMNS
    # ----------------------------------------------------------------------------------------
    for (x, y) in [(cx0, cy0), (cx1, cy0), (cx0, cy1), (cx1, cy1)]:
        cylinder("Columns_Marble", "white", "B", x, y, 0.28, H - 0.28 - 0.25, 0.45, tile=1.4, caps=False)
        cylinder("Columns_Brass", "brass", None, x, y, 0.0, 0.28, 0.5, tile=0.5)
        cylinder("Columns_Brass", "brass", None, x, y, H - 0.28 - 0.25, H - 0.28, 0.52, tile=0.5)
        collide((x - 0.5, y - 0.5, 0), (x + 0.5, y + 0.5, H))
    cylinder("Columns_Marble", "white", "B", -6.35, 6.85, 0.0, MZ_H - MZ_T, 0.22, tile=1.4, caps=False)
    collide((-6.6, 6.6, 0), (-6.1, 7.1, MZ_H - MZ_T))

    # ----------------------------------------------------------------------------------------
    # RECEPTION DESK
    # ----------------------------------------------------------------------------------------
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

    text_mesh("Sign_Aurelian", "AURELIAN", 0.62, (0, Y1 - 0.06, 5.45), rot_z=0, spacing=1.35)
    text_mesh("Sign_Est", "HOTEL  ·  EST. 1931", 0.16, (0, Y1 - 0.06, 6.22), spacing=1.4)
    text_mesh("Sign_Staff", "STAFF ONLY", 0.09, (8.4, Y1 - 0.03, 2.45), spacing=1.2)
    text_mesh("Sign_Orangery", "THE ORANGERY", 0.2, (X1 - 0.03, 6.7, 3.3), rot_z=-math.pi / 2, spacing=1.3)
    text_mesh("Sign_Bar", "BAR 31", 0.2, (X0 + 0.03, 8.5, 3.0), rot_z=math.pi / 2, spacing=1.3)
    text_mesh("Sign_Rooms", "ROOMS 101 - 105", 0.12, (-10.2, Y1 - 0.03, 6.55), spacing=1.25)

    # ----------------------------------------------------------------------------------------
    # DOORS: frames (static) and leaves (dynamic, opened by the game when someone approaches)
    # ----------------------------------------------------------------------------------------
    fr = mb("Door_Frames", "bronze", "B")

    def frame_north(x0, x1, z0, z1):
        for (a, b_) in [((x0 - 0.08, x0), (z0, z1 + 0.08)), ((x1, x1 + 0.08), (z0, z1 + 0.08)),
                        ((x0, x1), (z1, z1 + 0.08))]:
            fr.box((a[0], Y1 - 0.1, b_[0]), (a[1], Y1, b_[1]), 0.5, skip=("+y",))

    def walnut_leaf(key, hinge, x_from, x_to, y0_, y1_, z0, z1, handle_x):
        """Leaf spanning x_from..x_to (hinge at x_from) in the north wall plane."""
        lf = dyn(key, "walnut", "B", origin=hinge)
        lo, hi = sorted((x_from, x_to))
        lf.box((lo, y0_, z0), (hi, y1_, z1), 1.5)
        for yy in (y0_ - 0.06, y1_):
            lf.box((handle_x - 0.012, yy, z0 + 0.8), (handle_x + 0.012, yy + 0.06, z0 + 1.3), 0.3, mat=MAT["brass"])
        return lf.name

    def leaf_meta(node, hinge, open_deg, d, width, thick, height):
        """Runtime leaf entry: hinge on the swing-side face at the jamb, 90 degree swing."""
        return {"node": node, "hinge": C.g(hinge), "open": round(math.radians(open_deg), 4),
                "dir": [float(d[0]), float(-d[1])], "width": round(width, 3), "thick": thick, "height": round(height, 3)}

    # Hinged leaves sit with their swing-side face 15 mm inside the wall face on the side they open
    # toward; the hinge line is on that face at the jamb, so an opening leaf never cuts into its frame.
    FACE_N = Y1 + WALL_T - 0.015       # swing face of leaves opening north (into the staff corridors)
    # staff door (single leaf, hinge west, swings north into the corridor)
    a, b_, hh = STAFF_DOOR
    frame_north(a, b_, 0, hh)
    yl0, yl1 = FACE_N - 0.05, FACE_N
    n1 = walnut_leaf("Door__staff__L", (a + 0.003, yl1, 0), a + 0.003, b_ - 0.003, yl0, yl1, 0, hh - 0.01, b_ - 0.12)
    staff_col = door_collider((a, Y1, 0), (b_, Y1 + WALL_T, hh))
    C.DOORS.append({"id": "staff", "zones": ["lobby", "service"], "kind": "swing", "label": "Staff only",
                    "leaves": [leaf_meta(n1, (a + 0.003, yl1, 0), 90, (1, 0), b_ - a - 0.006, 0.05, hh)],
                    "center": C.g(((a + b_) / 2, Y1 + 0.15, 0)), "radius": 1.9, "collider": staff_col,
                    "swing": "single"})
    portal("lobby", "service", (a, Y1 - 0.1, 0), (b_, Y1 + WALL_T + 0.1, hh), door="staff")

    # concealed walnut door behind reception (flush with the panelling)
    a, b_, hh = RECEPTION_DOOR
    # flush with the panelling on the lobby side, hinged east, swings north into the staff corridor
    n1 = walnut_leaf("Door__reception__L", (b_ - 0.003, Y1 + 0.03, 0), b_ - 0.003, a + 0.003, Y1 - 0.02, Y1 + 0.03, 0,
                     hh - 0.01, a + 0.1)
    rec_col = door_collider((a, Y1, 0), (b_, Y1 + WALL_T, hh))
    br.box((a, Y1 - 0.045, hh), (b_, Y1 - 0.02, hh + 0.012), 0.3)   # brass shadow gap above the leaf
    C.DOORS.append({"id": "reception", "zones": ["lobby", "service"], "kind": "swing", "label": "Back office",
                    "leaves": [leaf_meta(n1, (b_ - 0.003, Y1 + 0.03, 0), -90, (-1, 0), b_ - a - 0.006, 0.05, hh)],
                    "center": C.g(((a + b_) / 2, Y1 + 0.1, 0)), "radius": 1.6, "collider": rec_col,
                    "swing": "single"})
    portal("lobby", "service", (a, Y1 - 0.1, 0), (b_, Y1 + WALL_T + 0.1, hh), door="reception")

    # mezzanine double doors to the first-floor guest corridor
    a, b_, hh = MEZZ_DOOR
    frame_north(a, b_, MZ_H, hh)
    m = (a + b_) / 2
    yl0, yl1 = FACE_N - 0.05, FACE_N
    nl = walnut_leaf("Door__mezz__L", (a + 0.003, yl1, MZ_H), a + 0.003, m - 0.003, yl0, yl1, MZ_H, hh - 0.01, m - 0.08)
    nr = walnut_leaf("Door__mezz__R", (b_ - 0.003, yl1, MZ_H), b_ - 0.003, m + 0.003, yl0, yl1, MZ_H, hh - 0.01, m + 0.08)
    mz_col = door_collider((a, Y1, MZ_H), (b_, Y1 + WALL_T, hh))
    lw = m - a - 0.006
    C.DOORS.append({"id": "mezz", "zones": ["lobby", "upper"], "kind": "swing", "label": "Guest rooms",
                    "leaves": [leaf_meta(nl, (a + 0.003, yl1, MZ_H), 90, (1, 0), lw, 0.05, hh - MZ_H),
                               leaf_meta(nr, (b_ - 0.003, yl1, MZ_H), -90, (-1, 0), lw, 0.05, hh - MZ_H)],
                    "center": C.g((m, Y1 + 0.15, MZ_H)), "radius": 2.0, "collider": mz_col, "swing": "single"})
    portal("lobby", "upper", (a, Y1 - 0.1, MZ_H), (b_, Y1 + WALL_T + 0.1, hh), door="mezz")

    # bar double doors on the west wall (swing west into the bar)
    y0_, y1_, hh = BAR_DOOR
    fr.box((X0, 7.52, 0), (X0 + 0.1, 7.6, 2.88), 0.5, skip=("-x",))
    fr.box((X0, 9.4, 0), (X0 + 0.1, 9.48, 2.88), 0.5, skip=("-x",))
    fr.box((X0, 7.6, 2.8), (X0 + 0.1, 9.4, 2.88), 0.5, skip=("-x",))
    m = (y0_ + y1_) / 2
    xl0, xl1 = X0 - WALL_T + 0.015, X0 - WALL_T + 0.065     # swing face (west) 15 mm inside the bar wall face

    def bar_leaf(key, hinge_y, y_to, handle_y):
        lf = dyn(key, "walnut", "B", origin=(xl0, hinge_y, 0))
        lo, hi = sorted((hinge_y, y_to))
        lf.box((xl0, lo, 0), (xl1, hi, hh - 0.01), 1.5)
        for xx in (xl0 - 0.06, xl1):
            lf.box((xx, handle_y - 0.012, 0.8), (xx + 0.06, handle_y + 0.012, 1.6), 0.3, mat=MAT["brass"])
        return lf.name
    nl = bar_leaf("Door__bar__L", y0_ + 0.003, m - 0.003, m - 0.08)
    nr = bar_leaf("Door__bar__R", y1_ - 0.003, m + 0.003, m + 0.08)
    bar_col = door_collider((X0 - WALL_T, y0_, 0), (X0, y1_, hh))
    lw = m - y0_ - 0.006
    C.DOORS.append({"id": "bar", "zones": ["lobby", "bar"], "kind": "swing", "label": "Bar 31",
                    "leaves": [leaf_meta(nl, (xl0, y0_ + 0.003, 0), 90, (0, 1), lw, 0.05, hh),
                               leaf_meta(nr, (xl0, y1_ - 0.003, 0), -90, (0, -1), lw, 0.05, hh)],
                    "center": C.g((X0 - 0.15, m, 0)), "radius": 2.0, "collider": bar_col, "swing": "single"})
    portal("lobby", "bar", (X0 - WALL_T - 0.1, y0_, 0), (X0 + 0.1, y1_, hh), door="bar")

    # restaurant: bronze-framed glass double doors (swing east into the foyer)
    y0_, y1_, hh = REST_DOOR
    fr.box((X1 - 0.1, 5.12, 0), (X1, 5.2, 3.08), 0.5, skip=("+x",))
    fr.box((X1 - 0.1, 8.2, 0), (X1, 8.28, 3.08), 0.5, skip=("+x",))
    fr.box((X1 - 0.1, 5.2, 3.0), (X1, 8.2, 3.08), 0.5, skip=("+x",))
    m = (y0_ + y1_) / 2
    xg0, xg1 = X1 + WALL_T - 0.065, X1 + WALL_T - 0.015    # swing face (east) 15 mm inside the foyer wall face

    def glass_leaf(key, hinge_y, y_to, handle_y):
        lf = dyn(key, "bronze", "B", origin=(xg1, hinge_y, 0))
        lo, hi = sorted((hinge_y, y_to))
        s = 0.07
        lf.box((xg0, lo, 0), (xg1, lo + s, hh - 0.01), 0.5)
        lf.box((xg0, hi - s, 0), (xg1, hi, hh - 0.01), 0.5)
        lf.box((xg0, lo + s, 0), (xg1, hi - s, 0.18), 0.5)
        lf.box((xg0, lo + s, hh - 0.09), (xg1, hi - s, hh - 0.01), 0.5)
        lf.quad(((xg0 + xg1) / 2, 0, 0), NY, Z, -(hi - s), -(lo + s), 0.18, hh - 0.09, mat=MAT["glass"])
        lf.quad(((xg0 + xg1) / 2, 0, 0), Y, Z, lo + s, hi - s, 0.18, hh - 0.09, mat=MAT["glass"])
        for xx in (xg0 - 0.07, xg1):
            lf.box((xx, handle_y - 0.015, 0.7), (xx + 0.07, handle_y + 0.015, 2.1), 0.3, mat=MAT["brass"])
        return lf.name
    nl = glass_leaf("Door__orangery__L", y0_ + 0.003, m - 0.004, m - 0.12)
    nr = glass_leaf("Door__orangery__R", y1_ - 0.003, m + 0.004, m + 0.12)
    rest_col = door_collider((X1, y0_, 0), (X1 + WALL_T, y1_, hh))
    lw = m - y0_ - 0.007
    C.DOORS.append({"id": "orangery", "zones": ["lobby", "restaurant"], "kind": "swing", "label": "The Orangery",
                    "leaves": [leaf_meta(nl, (xg1, y0_ + 0.003, 0), -90, (0, 1), lw, 0.05, hh),
                               leaf_meta(nr, (xg1, y1_ - 0.003, 0), 90, (0, -1), lw, 0.05, hh)],
                    "center": C.g((X1 + 0.1, m, 0)), "radius": 2.4, "collider": rest_col, "glass": True,
                    "swing": "single"})
    portal("lobby", "restaurant", (X1 - 0.1, y0_, 0), (X1 + WALL_T + 0.1, y1_, hh), door="orangery")

    # elevators (east wall): recess, bronze landing doors (dynamic), black marble portal, buttons
    po = mb("Elevator_Portal", "black", "B")
    for i, y in enumerate(ELEV_Y):
        ya, yb = y - 0.65, y + 0.65
        po.box((X1, ya, 0), (X1 + 0.25, ya + 0.02, 2.55), 1.0, skip=("+x",))
        po.box((X1, yb - 0.02, 0), (X1 + 0.25, yb, 2.55), 1.0, skip=("+x",))
        po.box((X1, ya, 2.53), (X1 + 0.25, yb, 2.55), 1.0, skip=("+x",))
        po.box((X1 - 0.04, ya - 0.28, 0.0), (X1, ya, 2.83), 1.0)
        po.box((X1 - 0.04, yb, 0.0), (X1, yb + 0.28, 2.83), 1.0)
        po.box((X1 - 0.04, ya - 0.28, 2.55), (X1, yb + 0.28, 2.83), 1.0)
        br.box((X1 - 0.05, ya - 0.3, 2.83), (X1, yb + 0.3, 2.87), 0.5)
        text_mesh(f"Sign_Elev_{i}", "L", 0.13, (X1 - 0.045, y, 2.63), rot_z=-math.pi / 2, mat="button",
                  extrude=0.002)
        br.box((X1 - 0.03, yb + 0.45, 1.0), (X1, yb + 0.58, 1.28), 0.3)
        mb("Elevator_Buttons", "button", None).box((X1 - 0.036, yb + 0.497, 1.083), (X1 - 0.03, yb + 0.533, 1.117), 0.3)
        mb("Elevator_Buttons", "button", None).box((X1 - 0.036, yb + 0.497, 1.163), (X1 - 0.03, yb + 0.533, 1.197), 0.3)
        # jambs either side of the opening (the doorway itself is closed by the landing doors)
        collide((X1 - 0.1, ya - 0.3, 0), (X1 + 0.3, ya + 0.02, 3))
        collide((X1 - 0.1, yb - 0.02, 0), (X1 + 0.3, yb + 0.3, 3))
        # landing door leaves: slide apart along y
        dl = dyn(f"Door__elev{i}g__L", "steel", "B", origin=(X1 + 0.22, y, 0))
        dl.box((X1 + 0.2, ya + 0.02, 0), (X1 + 0.24, y - 0.003, 2.53), 1.0)
        dr_ = dyn(f"Door__elev{i}g__R", "steel", "B", origin=(X1 + 0.22, y, 0))
        dr_.box((X1 + 0.2, y + 0.003, 0), (X1 + 0.24, yb - 0.02, 2.53), 1.0)
        col = door_collider((X1 + 0.15, ya, 0), (X1 + 0.3, yb, 2.55))
        C.DOORS.append({"id": f"elev{i}g", "zones": ["lobby", "elevators"], "kind": "slide", "label": "Elevator",
                        "auto": False,
                        "leaves": [{"node": dl.name, "slide": [0, 0, round(0.61, 3)]},
                                   {"node": dr_.name, "slide": [0, 0, round(-0.61, 3)]}],
                        "center": C.g((X1 + 0.2, y, 0)), "radius": 1.6, "collider": col})
        portal("lobby", "elevators", (X1 - 0.1, ya, 0), (X1 + 0.35, yb, 2.55), door=f"elev{i}g")

    # ----------------------------------------------------------------------------------------
    # SOUTH FACADE: bronze mullions, transom, glazing, entrance doors
    # ----------------------------------------------------------------------------------------
    mul = mb("Facade_Mullions", "bronze", "B")
    for x in np.arange(-13.6, 13.61, 2.4):
        mul.box((x - 0.05, Y0 - 0.08, 0), (x + 0.05, Y0 + 0.06, 6.6), 0.5)
    mul.box((-13.6, Y0 - 0.08, 3.05), (13.6, Y0 + 0.06, 3.15), 0.5)
    mul.box((-13.6, Y0 - 0.08, 6.5), (13.6, Y0 + 0.06, 6.6), 0.5)
    mul.box((-13.6, Y0 - 0.08, 0), (13.6, Y0 + 0.06, 0.06), 0.5)
    glf = mb("Glass_Facade", "glass", None)
    glf.quad((0, Y0 - 0.01, 0), NX, Z, -13.6, 13.6, 0.06, 6.5)
    for x in (-0.6, 0.6):
        br.box((x - 0.015, Y0 + 0.06, 0.9), (x + 0.015, Y0 + 0.12, 1.9), 0.3)
    mul.box((-1.2 - 0.03, Y0 - 0.06, 0), (-1.2 + 0.03, Y0 + 0.05, 3.05), 0.5)
    mul.box((1.2 - 0.03, Y0 - 0.06, 0), (1.2 + 0.03, Y0 + 0.05, 3.05), 0.5)
    mul.box((-0.03, Y0 - 0.06, 0), (0.03, Y0 + 0.05, 3.05), 0.5)

    # ----------------------------------------------------------------------------------------
    # MEZZANINE + GRAND STAIR
    # ----------------------------------------------------------------------------------------
    mx0, mx1, my0, my1 = MZ
    floor_tiles("Floor_Field", "floor", "A", mx0, mx1, my0, my1, MZ_H, 1.2)
    fas = mb("Mezz_Fascia", "white", "B")
    fas.quad((0, my0, 0), X, Z, ST_X[1], mx1, MZ_H - MZ_T, MZ_H, 1.5)
    fas.quad((mx1, 0, 0), Y, Z, my0, my1, MZ_H - MZ_T, MZ_H, 1.5)
    soff = mb("Mezz_Soffit", "ceiling", "B")
    soff.quad((0, 0, MZ_H - MZ_T), Y, X, my0, my1, mx0, mx1, 3.0)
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
        tread.quad((0, 0, z1), X, Y, ST_X[0], ST_X[1], ya, yb, 1.2)
        tread.quad((0, ya, 0), X, Z, ST_X[0], ST_X[1], z0, z1, 1.2)
        runr.quad((0, 0, z1 + 0.004), X, Y, -13.45, -12.35, ya, yb, 1.0)
        runr.quad((0, ya - 0.004, 0), X, Z, -13.45, -12.35, z0, z1 + 0.004, 1.0)
    sx = ST_X[1]
    cap = 0.16
    side.poly([Vector((sx, ST_Y0, 0)), Vector((sx, my0, 0)), Vector((sx, my0, MZ_H))],
              [(ST_Y0 / 1.2, 0), (my0 / 1.2, 0), (my0 / 1.2, MZ_H / 1.2)])
    strg = mb("Stair_StringerCap", "white", "B")
    q0, q1 = Vector((sx, ST_Y0, 0.0)), Vector((sx, my0, MZ_H))
    lift = Vector((0, 0, rise + cap))
    L_ = (my0 - ST_Y0) / 1.2
    strg.poly([q0, q1, q1 + lift, q0 + lift], [(0, 0), (L_, 0), (L_, 0.3), (0, 0.3)])
    strg.poly([q0 + lift, q1 + lift, q1 + lift + Vector((-0.05, 0, 0)), q0 + lift + Vector((-0.05, 0, 0))],
              [(0, 0), (L_, 0), (L_, 0.05), (0, 0.05)])
    strg.poly([q0, q0 + lift, q0 + lift + Vector((-0.05, 0, 0)), q0 + Vector((-0.05, 0, 0))],
              [(0, 0), (0, 0.3), (0.05, 0.3), (0.05, 0)])
    gls = mb("Glass_Balustrade", "glass", None)
    p0 = Vector((ST_X[1] - 0.04, ST_Y0, 0.0))
    p1 = Vector((ST_X[1] - 0.04, my0, MZ_H))
    up = Vector((0, 0, 1.0))
    gls.poly([p0, p1, p1 + up, p0 + up], [(0, 0), (1, 0), (1, 1), (0, 1)])
    gls.poly([p0 + up, p1 + up, p1, p0], [(0, 1), (1, 1), (1, 0), (0, 0)])
    seg = 24
    for i in range(seg):
        a_, b2 = p0.lerp(p1, i / seg), p0.lerp(p1, (i + 1) / seg)
        rail.poly([a_ + Vector((-0.03, 0, 1.0)), b2 + Vector((-0.03, 0, 1.0)), b2 + Vector((0.03, 0, 1.0)),
                   a_ + Vector((0.03, 0, 1.0))], [(0, 0), (1, 0), (1, 1), (0, 1)])
        rail.poly([a_ + Vector((0.03, 0, 1.06)), b2 + Vector((0.03, 0, 1.06)), b2 + Vector((-0.03, 0, 1.06)),
                   a_ + Vector((-0.03, 0, 1.06))], [(0, 0), (1, 0), (1, 1), (0, 1)])
        rail.poly([a_ + Vector((0.03, 0, 1.0)), b2 + Vector((0.03, 0, 1.0)), b2 + Vector((0.03, 0, 1.06)),
                   a_ + Vector((0.03, 0, 1.06))], [(0, 0), (1, 0), (1, 1), (0, 1)])
        rail.poly([a_ + Vector((-0.03, 0, 1.06)), b2 + Vector((-0.03, 0, 1.06)), b2 + Vector((-0.03, 0, 1.0)),
                   a_ + Vector((-0.03, 0, 1.0))], [(0, 0), (1, 0), (1, 1), (0, 1)])
    collide((ST_X[1] - 0.08, ST_Y0, 0.25), (ST_X[1] + 0.02, my0, MZ_H + 1.1))
    for i in range(0, N_STEPS, 3):
        ya = ST_Y0 + i * run
        collide((ST_X[0], ya + run, 0), (ST_X[1], ST_Y0 + (i + 3) * run, max(0.01, i * rise - 0.35)), kind="stairmass")

    walk_flat(X0, X1, Y0, Y1, 0.0)
    walk_flat(mx0, mx1, my0, my1, MZ_H)
    walk_ramp_y(ST_X[0], ST_X[1], ST_Y0, my0, 0.0, MZ_H)
    # door thresholds
    walk_flat(X0 - WALL_T - 0.05, X0, BAR_DOOR[0], BAR_DOOR[1], 0.0)
    walk_flat(STAFF_DOOR[0], STAFF_DOOR[1], Y1, Y1 + WALL_T + 0.05, 0.0)
    walk_flat(RECEPTION_DOOR[0], RECEPTION_DOOR[1], Y1, Y1 + WALL_T + 0.05, 0.0)
    walk_flat(MEZZ_DOOR[0], MEZZ_DOOR[1], Y1, Y1 + WALL_T + 0.05, MZ_H)
    for y in ELEV_Y:
        walk_flat(X1, X1 + 0.32, y - 0.65, y + 0.65, 0.0)

    ceiling(X0, X1, Y0, Y1, 0.0, 6.95)
    ceiling(mx0, mx1, my0, my1, 0.0, 3.35)
    ceiling(COF[0] + 0.2, COF[1] - 0.2, COF[2] + 0.2, COF[3] - 0.2, 0.0, 7.7)
    ceiling(mx0, mx1, my0, my1, MZ_H, H - 0.25)

    # ----------------------------------------------------------------------------------------
    # FURNITURE & PROPS (Poly Haven, CC0)
    # ----------------------------------------------------------------------------------------
    def P(mid, x, y, **k):
        k.setdefault("atlas", "C")
        return place(mid, x, y, **k)

    P("sofa_02", -9.2, -7.35, rot=180, scale=1.08, name="Sofa_Chesterfield")
    P("Sofa_01", -9.2, -2.75, rot=0, scale=1.12, name="Sofa_Classic")
    P("ArmChair_01", -11.25, -5.05, rot=90, name="Armchair_W")
    P("ArmChair_01", -7.15, -5.05, rot=-90, name="Armchair_E")
    t = P("coffee_table_round_01", -9.2, -5.05, scale=1.0, name="CoffeeTable_Lounge")
    P("brass_vase_01", -9.0, -4.9, z=top_of(t), atlas=None, solid=False, scale=0.8, name="Vase_Brass_Lounge")
    P("horse_statue_01", -9.45, -5.25, z=top_of(t), atlas=None, solid=False, scale=1.0, rot=30, name="Horse_Statue")
    s1 = P("side_table_tall_01", -10.75, -7.75, name="SideTable_A")
    P("ceramic_vase_01", -10.75, -7.75, z=top_of(s1), atlas=None, solid=False, scale=1.1, name="Vase_Ceramic_A")
    s2 = P("side_table_tall_01", -7.65, -7.75, name="SideTable_B")
    P("antique_ceramic_vase_01", -7.65, -7.75, z=top_of(s2), atlas=None, solid=False, scale=0.85, name="Vase_Antique_B")
    P("throw_pillows_01", -9.2, -7.28, z=0.36, rot=180, scale=0.95, atlas=None, solid=False, name="Pillows_Sofa")
    P("fancy_picture_frame_01", X0 + 0.03, -5.05, z=2.35, rot=90, scale=3.2, atlas=None, solid=False,
      name="Painting_Lounge")
    P("vintage_grandfather_clock_01", X0 + 0.24, -8.75, rot=90, name="Clock_Grandfather")
    P("potted_plant_02", -13.2, -9.25, scale=1.7, atlas=None, decimate=0.4, name="Plant_SW")
    P("potted_plant_02", -6.5, -9.3, scale=1.5, rot=70, atlas=None, decimate=0.4, name="Plant_S1")
    P("mid_century_lounge_chair", 8.15, -6.6, rot=105, name="LoungeChair_A")
    P("mid_century_lounge_chair", 10.75, -6.6, rot=-105, name="LoungeChair_B")
    t2 = P("modern_coffee_table_01", 9.45, -6.65, rot=90, scale=1.1, name="CoffeeTable_Modern")
    P("ceramic_vase_01", 9.6, -6.6, z=top_of(t2), atlas=None, solid=False, scale=0.8, name="Vase_Ceramic_B")
    P("Ottoman_01", 9.45, -8.05, rot=0, name="Ottoman")
    P("potted_plant_02", 12.9, -9.2, scale=1.75, rot=200, atlas=None, decimate=0.4, name="Plant_SE")
    P("potted_plant_02", 6.3, -9.3, scale=1.5, rot=140, atlas=None, decimate=0.4, name="Plant_S2")
    c1 = P("ClassicConsole_01", X1 - 0.4, -8.2, rot=-90, scale=1.1, name="Console_East")
    P("marble_bust_01", X1 - 0.32, -8.55, z=top_of(c1), rot=-90, atlas=None, solid=False, name="Bust_Marble")
    P("brass_vase_01", X1 - 0.32, -7.75, z=top_of(c1), atlas=None, solid=False, scale=0.9, name="Vase_Brass_Console")
    P("hanging_picture_frame_02", X1 - 0.03, -8.2, z=2.45, rot=-90, scale=2.4, atlas=None, solid=False,
      name="Painting_East")
    P("potted_plant_02", -2.9, -9.2, scale=1.85, rot=10, atlas=None, decimate=0.4, name="Plant_Door_W")
    P("potted_plant_02", 2.9, -9.2, scale=1.85, rot=250, atlas=None, decimate=0.4, name="Plant_Door_E")
    ct = P("round_wooden_table_01", 0.0, 0.0, scale=1.0, name="CenterTable")
    P("antique_ceramic_vase_01", 0.0, 0.0, z=top_of(ct), atlas=None, solid=False, scale=2.1, name="Vase_Center")
    for i, a_ in enumerate((40, 160, 280)):
        P("brass_vase_01", 0.48 * math.cos(math.radians(a_)), 0.48 * math.sin(math.radians(a_)), z=top_of(ct),
          atlas=None, solid=False, scale=0.55 + 0.12 * i, name=f"Vase_Center_Brass_{i}")
    P("vintage_suitcase", -5.6, 5.55, rot=200, name="Luggage")
    P("potted_plant_02", X1 - 0.55, -3.25, scale=1.45, rot=30, atlas=None, decimate=0.4, name="Plant_Elev_1")
    P("potted_plant_02", X1 - 0.55, 0.25, scale=1.45, rot=120, atlas=None, decimate=0.4, name="Plant_Elev_2")
    P("ceramic_vase_01", 3.6, 6.45, z=1.13, atlas=None, solid=False, scale=1.2, name="Vase_Desk")
    P("ArmChair_01", 10.6, 3.6, rot=-120, name="Armchair_Elev")
    P("side_table_tall_01", 11.2, 4.4, name="SideTable_Elev")
    c2 = P("ClassicConsole_01", -9.0, Y1 - 0.4, rot=0, scale=1.1, name="Console_Mezz")
    P("brass_vase_01", -9.3, Y1 - 0.32, z=top_of(c2), atlas=None, solid=False, scale=1.0, name="Vase_Brass_Mezz")
    P("hanging_picture_frame_02", -9.0, Y1 - 0.03, z=2.2, rot=0, scale=2.2, atlas=None, solid=False,
      name="Painting_Mezz")
    P("potted_plant_02", -6.9, 9.3, scale=1.5, rot=80, atlas=None, decimate=0.4, name="Plant_Mezz")
    # Mezzanine seating (the sofa moves east of the new guest-room doors so the doorway stays clear)
    P("Sofa_01", -7.6, 9.55, z=MZ_H, rot=0, scale=0.9, name="Sofa_Mezz")
    P("side_table_tall_01", -12.9, 9.55, z=MZ_H, name="SideTable_Mezz")
    P("potted_plant_02", -6.5, 7.1, z=MZ_H, scale=1.4, rot=10, atlas=None, decimate=0.4, name="Plant_Mezz_Up")
    P("Chandelier_03", 0, 0, z=HC, scale=2.4, atlas=None, solid=False, name="Chandelier_Grand")
    P("Chandelier_01", -9.2, -5.05, z=H, scale=1.7, atlas=None, solid=False, name="Chandelier_Lounge")
    P("Chandelier_01", 9.45, -6.65, z=H, scale=1.6, atlas=None, solid=False, name="Chandelier_LoungeB")
    pend = [(-3.0, 6.55), (0.0, 6.55), (3.0, 6.55)]
    for i, (x, y) in enumerate(pend):
        lamp = P("modern_ceiling_lamp_01", x, y, z=1.55, scale=1.25, atlas=None, solid=False, name=f"Pendant_{i}")
        t_ = top_of(lamp)
        cylinder("Pendant_Cords", "cord", None, x, y, t_, H, 0.006, seg=6, caps=False)

    # ----------------------------------------------------------------------------------------
    # LIGHTS
    # ----------------------------------------------------------------------------------------
    WARM, WARM2 = K(2900), K(2700)
    for i, (x, y, z) in enumerate(downlights):
        e = 55 if z > 5 else 22
        add_light(f"L_Down_{i}", "SPOT", (x, y, z - 0.03), e, WARM, size=0.05, spot=75, blend=0.7)
    for (cx, cy, sx_, sy_) in [((cx0 + cx1) / 2, cy0 + 0.2, cx1 - cx0 - 0.8, 0.08),
                               ((cx0 + cx1) / 2, cy1 - 0.2, cx1 - cx0 - 0.8, 0.08),
                               (cx0 + 0.2, (cy0 + cy1) / 2, 0.08, cy1 - cy0 - 0.8),
                               (cx1 - 0.2, (cy0 + cy1) / 2, 0.08, cy1 - cy0 - 0.8)]:
        add_light("L_Cove", "AREA", (cx, cy, H + 0.05), 70 * max(sx_, sy_), K(3000), size=sx_, size_y=sy_,
                  rot=(math.pi, 0, 0))
    add_light("L_Chandelier_Grand", "POINT", (0, 0, HC - 1.6), 420, WARM2, size=0.6)
    add_light("L_Chandelier_Lounge", "POINT", (-9.2, -5.05, H - 0.9), 170, WARM2, size=0.35)
    add_light("L_Chandelier_LoungeB", "POINT", (9.45, -6.65, H - 0.9), 150, WARM2, size=0.35)
    for (x, y) in pend:
        add_light("L_Pendant", "POINT", (x, y, 1.75), 28, WARM2, size=0.12)
    for ax, f, a0, a1, sgn in uplights:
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

    # ----------------------------------------------------------------------------------------
    # NPCs (Milestone 1 ambient performers)
    # ----------------------------------------------------------------------------------------
    # Phase 3: ambient behaviours (see src/world/Ambient.ts). Seated guests face the way their
    # chair faces (npc yaw = chair rot - 180).
    npc("receptionist", "receptionist", "idle", -1.6, 7.16, 0, 180,
        behavior=idle(["idle", "documents", "idle_b", "idle_look", "documents"], hold=(5, 11)))
    npc("manager", "manager", "documents", 3.4, 7.16, 0, 180,
        behavior=route([rp(3.4, 7.16, wait=(7, 14), anims=["documents", "idle_b"], face=180),
                        rp(0.7, 7.16, wait=(5, 10), anims=["phone", "idle"], face=180)], walk="walk_slow"))
    npc("guest_desk", "guest_male_a", "talk", 1.4, 5.65, 0, 0)
    npc("guest_queue", "guest_female_c", "idle", -2.3, 5.5, 0, 10,
        behavior=idle(["idle", "idle_look", "text", "idle_b"], hold=(4, 9)))
    npc("guard", "guard", "idle_look", 11.7, 0.25, 0, 90,
        behavior=idle(["idle_look", "idle", "idle_look_b", "wait"], hold=(6, 12)))
    npc("guard_patrol", "guard_female", "walk_slow", -3.8, 1.6, 0, 90,
        behavior=route([rp(-3.8, 1.6, wait=(2, 5), anims=["idle_look"], face=90),
                        rp(-4.2, -6.4, wait=(3, 6), anims=["idle_look", "idle"], face=180),
                        rp(4.5, -6.4, wait=(2, 5), anims=["idle_look_b"], face=-90),
                        rp(4.2, 1.8, wait=(3, 7), anims=["idle_look", "wait"], face=0)], walk="walk_slow"))
    npc("porter", "porter", "walk", -4.8, 4.9, 0, 200,
        behavior=route([rp(-4.8, 4.9, wait=(4, 8), anims=["idle_b", "wait"], face=200),
                        rp(-2.0, -6.8, wait=(5, 9), anims=["wait", "idle_look"], face=180),
                        rp(3.0, -4.5, wait=(1, 2)),
                        rp(9.6, 1.5, wait=(4, 8), anims=["idle", "wait_b"], face=-90)], start=1))
    npc("guest_lounge", "guest_female_a", "talk", -8.4, -3.6, 0, -128,
        behavior=idle(["talk", "idle_b", "talk_relaxed", "idle"], hold=(4, 8)))
    npc("guest_lounge_b", "guest_male_c", "talk_b", -7.75, -4.1, 0, 52,
        behavior=idle(["idle_b", "talk_b", "idle", "talk"], hold=(4, 8)))
    npc("guest_armchair", "guest_male_b", "sit_idle", -11.25, -5.05, 0, -90,
        behavior=idle(["sit_idle", "sit_look", "sit_relaxed"], hold=(8, 16)))
    npc("guest_window", "guest_male_a", "phone", 7.2, -8.6, 0, 160,
        behavior=idle(["phone", "text", "idle_look", "phone"], hold=(6, 12)))


SHOTS = {
    "lobby_entrance": ((0, -9.0, 1.75), (0, 8, 2.2)),
    "lobby_reception": ((-4.0, -1.0, 1.7), (1.5, 9.0, 1.8)),
    "lobby_lounge": ((-4.5, -9.0, 1.7), (-11.5, -3.0, 1.0)),
    "lobby_mezzanine": ((-7.5, 7.5, 5.7), (4, -6, 1.0)),
    "lobby_east": ((-2.0, 3.0, 1.7), (14.0, 6.0, 1.5)),
}
