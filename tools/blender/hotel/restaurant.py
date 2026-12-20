"""
The Orangery: the hotel restaurant, east of the Grand Lobby.

  foyer        x[14.3, 19.6]  y[4.0, 9.7]   ceiling 3.2   (lobby marble, walnut + cream jacquard)
  dining room  x[19.9, 33.6]  y[-9.7, 8.9]  ceiling 5.6   (black/white marble checker, walnut wainscot,
               white marble pilasters, tall bronze windows to the street (south) and garden (east),
               glass lantern skylight over the centre)

Entered from the lobby through the bronze/glass doors (lobby.py); the kitchen (service.py) is
behind the double swing door in the north wall.
"""
import math

from . import common as C
from .common import MAT, X, Y, Z, NX, NY, mb, collide, place, top_of, add_light, K, walk_flat, ceiling, npc, idle, route, rp
from . import arch as A

FX0, FX1, FY0, FY1, FH = 14.3, 19.6, 4.0, 9.7, 3.2
DX0, DX1, DY0, DY1, DH = 19.9, 33.6, -9.7, 8.9, 5.6
LAN = (23.6, 29.9, -5.6, 4.6)        # skylight lantern opening x0,x1,y0,y1
LAN_Z = (5.6, 6.2, 6.8)              # well top, clerestory top (glass roof)
ARCH = (5.4, 8.0, 2.7)               # foyer -> dining arch (y range, height)
KDOOR = (29.0, 30.6, 2.3)            # kitchen door in the north wall (x range, height)
S_WIN = [21.75, 25.15, 28.55, 31.95]            # street window centres (x)
E_WIN = [-7.6, -4.2, -0.8, 2.6, 6.0]            # garden window centres (y)
WIN_W, WIN_Z = 1.8, (0.55, 4.35)
ROUND = [(24.0, -6.6), (28.0, -6.6), (24.0, -2.6), (28.0, -2.6), (24.0, 1.4), (28.0, 1.4)]
TWO = [(32.45, y) for y in E_WIN]

WARM = K(2800)
WARM2 = K(2650)

C.zone("restaurant", "The Orangery",
       [(FX0, FY0, 0, FX1, FY1, FH), (DX0, DY0, 0, DX1, DY1, LAN_Z[2]), (FX1, ARCH[0], 0, DX0, ARCH[1], ARCH[2])],
       probe=(26.75, -0.6, 1.7), probe_box=(DX0, DY0, 0, DX1, DY1, DH), probe_res=512)


def chair_rot(cx, cy, x, y):
    """place() rotation (deg) for a chair at (x,y) facing the point (cx,cy). Model front is -Y."""
    phi = math.degrees(math.atan2(y - cy, x - cx))
    return phi - 90.0


def table_setting(cx, cy, ang, r=0.36):
    """Plate, charger, napkin, cutlery and glasses for one cover at angle ang (deg) round (cx,cy)."""
    a = math.radians(ang)
    dx, dy = math.cos(a), math.sin(a)
    tx, ty = -dy, dx                      # tangent (diner's left/right)
    px, py = cx + dx * r, cy + dy * r
    z = 0.762
    ch = mb("Table_China", "china", None)
    C.lathe(ch, px, py, z, [(0.0, 0.004), (0.1, 0.004), (0.135, 0.016), (0.14, 0.02)], seg=24, close_top=False)
    C.lathe(ch, px, py, z, [(0.14, 0.02), (0.135, 0.018), (0.1, 0.008), (0.0, 0.008)], seg=24)
    sv = mb("Table_Silver", "silver", None)
    for s, ln in ((-1, 0.19), (1, 0.2)):
        qx, qy = px + tx * s * 0.18, py + ty * s * 0.18
        # cutlery lies along the radial direction
        x0, x1 = sorted((qx - dx * ln / 2 - tx * 0.008, qx + dx * ln / 2 + tx * 0.008))
        y0, y1 = sorted((qy - dy * ln / 2 - ty * 0.008, qy + dy * ln / 2 + ty * 0.008))
        sv.box((x0, y0, z), (x1, y1, z + 0.006), 0.2)
    gl = mb("Glass_Tableware", "glass", None)
    gx, gy = px - dx * 0.17 + tx * 0.16, py - dy * 0.17 + ty * 0.16
    C.lathe(gl, gx, gy, z, [(0.035, 0.0), (0.035, 0.004), (0.006, 0.01), (0.005, 0.1), (0.03, 0.13),
                            (0.042, 0.17), (0.036, 0.22)], seg=12)
    gx2, gy2 = gx - tx * 0.09, gy - ty * 0.09
    C.lathe(gl, gx2, gy2, z, [(0.03, 0.0), (0.033, 0.11)], seg=12)
    nap = mb("Table_Napkins", "linen", None)
    nx, ny = px - tx * 0.2, py - ty * 0.2
    nap.box((nx - 0.05, ny - 0.05, z + 0.003), (nx + 0.05, ny + 0.05, z + 0.11), 0.3)


def round_table(cx, cy, covers=4, start=45.0):
    pb = mb("Table_Pedestal", "black_lacquer", "A")
    C.lathe(pb, cx, cy, 0, [(0.3, 0.0), (0.3, 0.03), (0.1, 0.06), (0.05, 0.1), (0.05, 0.7)], seg=16)
    cl = mb("Table_Cloth", "linen", "A")
    C.lathe(cl, cx, cy, 0, [(0.6, 0.47), (0.6, 0.5), (0.59, 0.74), (0.58, 0.758), (0.55, 0.762)], seg=40, tile=0.5)
    C.disk("Table_Cloth", "linen", "A", cx, cy, 0.762, 0.0, 0.55, seg=40, tile=0.5)
    collide((cx - 0.55, cy - 0.55, 0), (cx + 0.55, cy + 0.55, 0.77), kind="prop")
    for k in range(covers):
        ang = start + k * 360.0 / covers
        a = math.radians(ang)
        x, y = cx + math.cos(a) * 0.82, cy + math.sin(a) * 0.82
        place("dining_chair_02", x, y, 0, rot=chair_rot(cx, cy, x, y), name="dining_chair_02", shrink=0.08)
        table_setting(cx, cy, ang)
    A.table_lamp(cx, cy, 0.762, 5.0, WARM, shade_r=0.07, height=0.3)


def two_top(cx, cy):
    cl = mb("Table_Cloth", "linen", "A")
    w = 0.38
    cl.box((cx - w, cy - w, 0.5), (cx + w, cy + w, 0.762), 0.5, skip=("-z",))
    pb = mb("Table_Pedestal", "black_lacquer", "A")
    pb.box((cx - 0.05, cy - 0.05, 0), (cx + 0.05, cy + 0.05, 0.5), 0.5)
    pb.box((cx - 0.25, cy - 0.25, 0), (cx + 0.25, cy + 0.25, 0.03), 0.5)
    collide((cx - w, cy - w, 0), (cx + w, cy + w, 0.77), kind="prop")
    for s in (-1, 1):
        y = cy + s * 0.62
        place("GreenChair_01", cx, y, 0, rot=chair_rot(cx, cy, cx, y), name="GreenChair_01", shrink=0.08)
        table_setting(cx, cy, 90 * s, r=0.22)
    A.table_lamp(cx + 0.18, cy, 0.762, 4.0, WARM, shade_r=0.06, height=0.26)


def bottle(b_glass, b_label, x, y, z, kind):
    if kind == 0:   # bordeaux
        prof = [(0.036, 0.0), (0.037, 0.2), (0.03, 0.23), (0.013, 0.26), (0.012, 0.3), (0.014, 0.305)]
    elif kind == 1:  # burgundy
        prof = [(0.04, 0.0), (0.04, 0.15), (0.03, 0.21), (0.013, 0.26), (0.012, 0.3)]
    else:          # spirits / champagne
        prof = [(0.044, 0.0), (0.044, 0.17), (0.022, 0.24), (0.015, 0.28), (0.016, 0.31)]
    C.lathe(b_glass, x, y, z, prof, seg=10, close_top=True)
    C.lathe(b_label, x, y, z + 0.06, [(prof[1][0] + 0.001, 0.0), (prof[1][0] + 0.001, 0.07)], seg=10)


def wine_wall(x0, x1, y0, y1, z1):
    """Walnut wine cabinet against the west wall: open shelves of upright bottles, brass rails."""
    cab = mb("WineWall_Walnut", "walnut", "A")
    d = x1 - x0
    cab.box((x0, y0, 0), (x1, y0 + 0.06, z1), 0.8, skip=("-x",))      # end panels
    cab.box((x0, y1 - 0.06, 0), (x1, y1, z1), 0.8, skip=("-x",))
    cab.box((x0, y0, z1 - 0.12), (x1 + 0.05, y1, z1), 0.8, skip=("-x",))  # crown
    cab.box((x0, y0, 0), (x1, y1, 0.75), 0.8, skip=("-x",))           # base cupboard
    br = mb("WineWall_Brass", "brass", None)
    br.box((x1, y0, 0.75), (x1 + 0.02, y1, 0.78), 0.3)
    n_bays = max(1, round((y1 - y0) / 1.2))
    bw = (y1 - y0) / n_bays
    for i in range(1, n_bays):
        yy = y0 + i * bw
        cab.box((x0, yy - 0.025, 0.75), (x1, yy + 0.025, z1 - 0.12), 0.8, skip=("-x",))
    back = mb("WineWall_Back", "black_lacquer", "A")
    back.quad((x0 + 0.01, 0, 0), Y, Z, y0, y1, 0.75, z1 - 0.12, 1.0)
    shelves = [0.78 + k * 0.42 for k in range(int((z1 - 0.12 - 0.78) / 0.42))]
    gl_g, gl_a = mb("Bottles_Green", "bottle_green", None), mb("Bottles_Amber", "bottle_amber", None)
    lab = mb("Bottles_Labels", "label", None)
    for zs in shelves:
        cab.box((x0, y0, zs - 0.025), (x1, y1, zs), 0.8, skip=("-x",))
        br.box((x1 - 0.01, y0 + 0.06, zs + 0.08), (x1, y1 - 0.06, zs + 0.095), 0.3)
        for i in range(n_bays):
            yb0 = y0 + i * bw + 0.1
            nb = int((bw - 0.2) / 0.095)
            for j in range(nb):
                h = C.hash01("wine", zs, i, j)
                if h < 0.12:
                    continue
                yy = yb0 + 0.05 + j * 0.095
                bottle(gl_g if h < 0.7 else gl_a, lab, x0 + d * 0.55, yy, zs, int(h * 7) % 3)
    collide((x0, y0, 0), (x1 + 0.05, y1, z1), kind="prop")


def lantern():
    lx0, lx1, ly0, ly1 = LAN
    zw, zc, zr = LAN_Z
    # well (plaster), facing into the opening
    A.face("Lantern_Well", "plaster", "A", "x", ly0, 1, lx0, lx1, zw, zc, style=("plain", 2.5))
    A.face("Lantern_Well", "plaster", "A", "x", ly1, -1, lx0, lx1, zw, zc, style=("plain", 2.5))
    A.face("Lantern_Well", "plaster", "A", "y", lx0, 1, ly0, ly1, zw, zc, style=("plain", 2.5))
    A.face("Lantern_Well", "plaster", "A", "y", lx1, -1, ly0, ly1, zw, zc, style=("plain", 2.5))
    # moulded frame round the opening
    mo = mb("Lantern_Moulding", "white", "A")
    w = 0.22
    mo.box((lx0 - w, ly0 - w, zw - 0.14), (lx1 + w, ly0, zw), 1.0, skip=("+z",))
    mo.box((lx0 - w, ly1, zw - 0.14), (lx1 + w, ly1 + w, zw), 1.0, skip=("+z",))
    mo.box((lx0 - w, ly0, zw - 0.14), (lx0, ly1, zw), 1.0, skip=("+z",))
    mo.box((lx1, ly0, zw - 0.14), (lx1 + w, ly1, zw), 1.0, skip=("+z",))
    # clerestory + roof: bronze glazing bars with glass
    fr = mb("Lantern_Bronze", "bronze", "A")
    gl = mb("Glass_Lantern", "glass", None)
    gl.quad((0, 0, zr), Y, X, ly0, ly1, lx0, lx1)                       # roof, faces down
    gl.quad((0, ly0, 0), NX, Z, -lx1, -lx0, zc, zr)
    gl.quad((0, ly1, 0), X, Z, lx0, lx1, zc, zr)
    gl.quad((lx0, 0, 0), Y, Z, ly0, ly1, zc, zr)
    gl.quad((lx1, 0, 0), NY, Z, -ly1, -ly0, zc, zr)
    b = 0.05
    nx = 7
    for i in range(nx + 1):
        x = lx0 + (lx1 - lx0) * i / nx
        fr.box((x - b / 2, ly0, zr - 0.1), (x + b / 2, ly1, zr), 0.5)
        fr.box((x - b / 2, ly0 - 0.02, zc), (x + b / 2, ly0 + 0.02, zr), 0.5)
        fr.box((x - b / 2, ly1 - 0.02, zc), (x + b / 2, ly1 + 0.02, zr), 0.5)
    ny_ = 11
    for j in range(ny_ + 1):
        y = ly0 + (ly1 - ly0) * j / ny_
        fr.box((lx0, y - b / 2, zr - 0.06), (lx1, y + b / 2, zr - 0.01), 0.5)
        fr.box((lx0 - 0.02, y - b / 2, zc), (lx0 + 0.02, y + b / 2, zr), 0.5)
        fr.box((lx1 - 0.02, y - b / 2, zc), (lx1 + 0.02, y + b / 2, zr), 0.5)
    for (a0, a1, f, ax) in ((lx0, lx1, ly0, "x"), (lx0, lx1, ly1, "x"), (ly0, ly1, lx0, "y"), (ly0, ly1, lx1, "y")):
        if ax == "x":
            fr.box((a0, f - 0.04, zc - 0.02), (a1, f + 0.04, zc + 0.04), 0.5)
        else:
            fr.box((f - 0.04, a0, zc - 0.02), (f + 0.04, a1, zc + 0.04), 0.5)


def chandelier(x, y, bottom, top, scale=1.35, energy=230):
    ob = place("Chandelier_02", x, y, bottom, scale=scale, solid=False, name="Chandelier_02")
    t = top_of(ob)
    C.cylinder("Chandelier_Rod", "brass", None, x, y, t - 0.02, top, 0.012, seg=8)
    C.disk("Chandelier_Rose", "brass", None, x, y, top - 0.005, 0.0, 0.12, seg=24, up=False)
    add_light("L_Rest_Chandelier", "POINT", (x, y, bottom + 0.55 * scale), energy, WARM2, size=0.35)


def pilaster(axis, fixed, ns, a, z1, w=0.42, d=0.1):
    p = mb("Pilasters", "white", "A")
    if axis == "x":
        fa, fb = sorted((fixed, fixed + ns * d))
        p.box((a - w / 2, fa, 0), (a + w / 2, fb, z1), 1.0, skip=("-z",))
        fa2, fb2 = sorted((fixed, fixed + ns * (d + 0.06)))
        p.box((a - w / 2 - 0.06, fa2, z1), (a + w / 2 + 0.06, fb2, z1 + 0.28), 1.0)
        p.box((a - w / 2 - 0.04, fa2, 0), (a + w / 2 + 0.04, fb2, 0.2), 1.0, skip=("-z",))
    else:
        fa, fb = sorted((fixed, fixed + ns * d))
        p.box((fa, a - w / 2, 0), (fb, a + w / 2, z1), 1.0, skip=("-z",))
        fa2, fb2 = sorted((fixed, fixed + ns * (d + 0.06)))
        p.box((fa2, a - w / 2 - 0.06, z1), (fb2, a + w / 2 + 0.06, z1 + 0.28), 1.0)
        p.box((fa2, a - w / 2 - 0.04, 0), (fb2, a + w / 2 + 0.04, 0.2), 1.0, skip=("-z",))
    A.sconce(axis, fixed + ns * d, ns, a, 2.5, 22, WARM)


def build():
    C.set_zone("restaurant")
    walnut_lo = (0, 1.1, "walnut", ("panel", 0.92, 1.1, 2.4, False))

    # ------------------------------------------------------------------------------------ foyer
    A.room("Foyer", FX0, FX1, FY0, FY1, 0.0, FH, ("tiles", "floor", 1.2), "ceiling",
           {"*": [walnut_lo, (1.1, FH, "jacquard_cream", ("plain", 1.2))]},
           holes={"W": [(5.2, 8.2, 0, 3.0)], "E": [(ARCH[0], ARCH[1], 0, ARCH[2])]},
           skirting=("black", 0.12, 0.015), cornice=("ceiling", 0.14, 0.12))
    for side in A.SIDES:
        A.dado("Foyer", side, FX0, FX1, FY0, FY1, 1.08, "walnut", 0.06, 0.03,
               holes=[(5.2, 8.2, 0, 3.0)] if side == "W" else ([(ARCH[0], ARCH[1], 0, ARCH[2])] if side == "E" else []))
    walk_flat(FX0, FX1, FY0, FY1, 0.0)
    ceiling(FX0, FX1, FY0, FY1, 0.0, FH)
    rug = mb("Foyer_Runner", "runner", "A")
    rug.box((14.6, 5.75, 0), (19.3, 7.65, 0.012), 1.2, skip=("-z",))
    br = mb("Foyer_RunnerRods", "brass", None)
    br.box((14.6, 5.7, 0), (14.65, 7.7, 0.02), 0.3)
    br.box((19.25, 5.7, 0), (19.3, 7.7, 0.02), 0.3)
    A.archway(["restaurant", "restaurant"], "y", FX1, DX0, ARCH[0], ARCH[1], 0.0, ARCH[2], "restaurant")
    C.text_mesh("Sign_Orangery", "THE  ORANGERY", 0.13, (FX1 - 0.02, (ARCH[0] + ARCH[1]) / 2, ARCH[2] + 0.17),
                rot_z=-math.pi / 2, extrude=0.012, spacing=1.15)
    # furniture: console with flowers and a painting on the north wall, a settee opposite
    con = place("ClassicConsole_01", 17.0, FY1 - 0.36, 0, rot=0, name="ClassicConsole_01")
    place("brass_vase_01", 17.0, FY1 - 0.3, top_of(con), solid=False, atlas=None, name="brass_vase_01")
    place("fancy_picture_frame_02", 17.0, FY1 - 0.01, 2.0, rot=0, solid=False, scale=1.3,
          name="fancy_picture_frame_02")
    place("Sofa_01", 17.0, FY0 + 0.38, 0, rot=180, name="Sofa_01")
    place("potted_plant_02", 19.05, 4.55, 0, rot=30, atlas=None, name="potted_plant_02")
    place("potted_plant_02", 19.05, 9.15, 0, rot=200, atlas=None, name="potted_plant_02")
    for (x, y) in ((15.6, 5.6), (15.6, 8.1), (18.2, 5.6), (18.2, 8.1)):
        A.downlight(x, y, FH, 16, WARM)
    for x in (15.3, 18.7):
        A.sconce("x", FY0, 1, x, 1.75, 12, WARM)
        A.sconce("x", FY1, -1, x, 1.75, 12, WARM)

    # ------------------------------------------------------------------------------- dining room
    s_holes = [(c - WIN_W / 2, c + WIN_W / 2, WIN_Z[0], WIN_Z[1]) for c in S_WIN]
    e_holes = [(c - WIN_W / 2, c + WIN_W / 2, WIN_Z[0], WIN_Z[1]) for c in E_WIN]
    A.room("Dining", DX0, DX1, DY0, DY1, 0.0, DH, None, "ceiling",
           {"*": [(0, 1.15, "walnut", ("panel", 0.95, 1.15, 2.4, False)), (1.15, DH, "plaster", ("plain", 2.5))]},
           holes={"S": s_holes, "E": e_holes, "W": [(ARCH[0], ARCH[1], 0, ARCH[2])],
                  "N": [(KDOOR[0], KDOOR[1], 0, KDOOR[2])]},
           skirting=("black", 0.14, 0.015), cornice=("ceiling", 0.3, 0.24), ceil_holes=[LAN])
    for side, hl in (("S", s_holes), ("E", e_holes), ("W", [(ARCH[0], ARCH[1], 0, ARCH[2])]),
                     ("N", [(KDOOR[0], KDOOR[1], 0, KDOOR[2])])):
        A.dado("Dining", side, DX0, DX1, DY0, DY1, 1.12, "walnut", 0.07, 0.035, holes=hl)
    # floor: black border + checkerboard field (one continuous surface)
    bw = 0.3
    fb = mb("Dining_Border", "black", "A")
    fb.quad((0, 0, 0), X, Y, DX0, DX1, DY0, DY0 + bw, 1.5)
    fb.quad((0, 0, 0), X, Y, DX0, DX1, DY1 - bw, DY1, 1.5)
    fb.quad((0, 0, 0), X, Y, DX0, DX0 + bw, DY0 + bw, DY1 - bw, 1.5)
    fb.quad((0, 0, 0), X, Y, DX1 - bw, DX1, DY0 + bw, DY1 - bw, 1.5)
    fc = mb("Dining_Checker", "checker", "A")
    t = 2.4
    fc.quad((0, 0, 0), X, Y, DX0 + bw, DX1 - bw, DY0 + bw, DY1 - bw, t,
            off=(-(DX0 + bw) / t, -(DY0 + bw) / t))
    walk_flat(DX0, DX1, DY0, DY1, 0.0)
    ceiling(DX0, DX1, DY0, DY1, 0.0, DH)
    lantern()

    # windows (street + garden), velvet drapes
    for i, c in enumerate(S_WIN):
        A.window(f"Rest_WinS{i}", "x", DY0, 1, c - WIN_W / 2, c + WIN_W / 2, WIN_Z[0], WIN_Z[1], depth=0.3,
                 nx=3, ny=1, transom=3.35, curtain=("velvet_green", 0.0), cw=0.4)
    for i, c in enumerate(E_WIN):
        A.window(f"Rest_WinE{i}", "y", DX1, -1, c - WIN_W / 2, c + WIN_W / 2, WIN_Z[0], WIN_Z[1], depth=0.3,
                 nx=3, ny=1, transom=3.35, curtain=("velvet_green", 0.0), cw=0.4)
    for a in [(S_WIN[i] + S_WIN[i + 1]) / 2 for i in range(len(S_WIN) - 1)]:
        pilaster("x", DY0, 1, a, 4.9)
    for a in [(E_WIN[i] + E_WIN[i + 1]) / 2 for i in range(len(E_WIN) - 1)]:
        pilaster("y", DX1, -1, a, 4.9)
    for a in (23.0, 26.4):
        pilaster("x", DY1, -1, a, 4.9)

    # kitchen door (double swing, walnut)
    A.door("kitchen", ["restaurant", "kitchen"], "x", DY1, DY1 + 0.3, KDOOR[0], KDOOR[1], 0.0, KDOOR[2],
           "restaurant", swing=1, double=True, double_acting=True, leaf_mat="walnut", label="Kitchen", panels=True,
           reveal_mat="walnut", threshold="black", radius=1.6)

    # wine wall + waiters' station on the west wall, maitre d' stand by the arch
    wine_wall(DX0, DX0 + 0.42, -8.9, -1.7, 3.3)
    st = mb("Station_Walnut", "walnut", "A")
    st.box((DX0, -0.9, 0), (DX0 + 0.62, 3.9, 0.92), 0.8, skip=("-x",))
    top = mb("Station_Top", "desktop", "A")
    top.box((DX0, -0.95, 0.92), (DX0 + 0.68, 3.95, 0.96), 1.0)
    collide((DX0, -0.95, 0), (DX0 + 0.68, 3.95, 1.0), kind="prop")
    ch = mb("Table_China", "china", None)
    for k in range(6):
        C.lathe(ch, DX0 + 0.32, -0.4 + 0.02 * 0, 0.96 + k * 0.018,
                [(0.0, 0.0), (0.12, 0.0), (0.135, 0.016)], seg=20)
    gl = mb("Glass_Tableware", "glass", None)
    for i in range(4):
        for j in range(3):
            C.lathe(gl, DX0 + 0.2 + j * 0.1, 2.9 + i * 0.1, 0.96,
                    [(0.03, 0.0), (0.006, 0.01), (0.005, 0.1), (0.03, 0.13), (0.04, 0.17), (0.034, 0.22)], seg=10)
    A.table_lamp(DX0 + 0.3, 1.4, 0.96, 6.0, WARM, shade_r=0.1, height=0.42)
    md = mb("MaitreD_Stand", "walnut", "A")
    sx, sy = 21.45, 4.75
    md.box((sx - 0.3, sy - 0.24, 0), (sx + 0.3, sy + 0.24, 1.05), 0.6)
    md.box((sx - 0.34, sy - 0.28, 1.05), (sx + 0.34, sy + 0.28, 1.1), 0.6, mat=MAT["desktop"])
    mb("MaitreD_Book", "leather", None).box((sx - 0.12, sy - 0.16, 1.1), (sx + 0.12, sy + 0.14, 1.13), 0.3)
    collide((sx - 0.34, sy - 0.28, 0), (sx + 0.34, sy + 0.28, 1.1), kind="prop")
    A.table_lamp(sx + 0.2, sy + 0.12, 1.1, 5.0, WARM, shade_r=0.07, height=0.32)

    # dining tables
    for (x, y) in ROUND:
        round_table(x, y)
    for (x, y) in TWO:
        two_top(x, y)

    # north wall: sideboard, mirror, painting; plants in the corners
    sb = place("vintage_cabinet_01", 24.7, DY1 - 0.3, 0, rot=0, name="vintage_cabinet_01")
    place("ornate_mirror_01", 21.4, DY1 - 0.01, 2.2, rot=0, scale=1.6, solid=False, name="ornate_mirror_01")
    place("fancy_picture_frame_02", 32.0, DY1 - 0.01, 2.3, rot=0, scale=1.5, solid=False,
          name="fancy_picture_frame_02")
    for (x, y, r) in ((20.55, -9.05, 20), (32.95, -9.05, 140), (32.95, 8.25, 250), (27.9, 8.35, 300)):
        place("potted_plant_02", x, y, 0, rot=r, scale=1.15, atlas=None, name="potted_plant_02")
    for (x, y) in ((20.6, 8.3),):
        place("potted_plant_01", x, y, 0, rot=10, atlas=None, name="potted_plant_01")

    # lighting: chandeliers in the lantern, perimeter downlights, sconces (on pilasters), table lamps
    for y in (-3.0, 2.0):
        chandelier(26.75 - 0.0, y, 3.55, LAN_Z[2] - 0.1, scale=1.5, energy=260)
    for x in (21.5, 32.0):
        for y in (-7.8, -4.6, -1.4, 1.8, 5.0, 7.6):
            A.downlight(x, y, DH, 26, WARM)
    for x in (24.5, 27.0, 29.5):
        A.downlight(x, -8.2, DH, 26, WARM)
        A.downlight(x, 7.3, DH, 26, WARM)

    # ------------------------------------------------------------------------------------- NPCs
    npc("maitre_d", "maitre_d", "idle", sx, sy - 0.55, 0.0, 30,
        behavior=idle(["idle", "documents", "idle_look", "idle_b"], hold=(5, 10)))
    npc("waiter_station", "waiter", "wait", DX0 + 1.15, 1.1, 0.0, 90)
    # the floor waiter's round: kitchen pass -> centre tables -> window tables -> kitchen
    kx = (KDOOR[0] + KDOOR[1]) / 2
    npc("waiter_floor", "waiter", "walk", 26.0, -4.6, 0.0, 200,
        behavior=route([rp(kx, DY1 - 1.3, wait=(0.2, 0.5), door="kitchen"),
                        rp(kx, DY1 + 2.0, wait=(3, 6), anims=["wait", "idle"], face=0),
                        rp(kx, DY1 + 1.3, wait=(0.2, 0.5), door="kitchen"),
                        rp(kx, DY1 - 1.3),
                        rp(26.0, 4.2),
                        rp(26.0, -0.6, wait=(3, 6), anims=["idle_look", "wait"], face=135),
                        rp(26.0, -4.6, wait=(2, 4), anims=["wait"], face=200),
                        rp(31.2, -4.2, wait=(4, 7), anims=["wait", "idle_b"], face=-90)], start=6))
    npc("waiter_b", "waiter", "walk", 22.1, 2.6, 0.0, 180,
        behavior=route([rp(22.1, 2.6, wait=(4, 8), anims=["idle", "wait"], face=-90),
                        rp(22.1, -4.6, wait=(3, 6), anims=["wait"], face=-90),
                        rp(22.1, -8.3, wait=(3, 6), anims=["idle_look", "wait"], face=-45)], walk="walk_slow"))
    seats = (((24.0, -2.6), 45, "diner_a", "guest_female_b"),
             ((24.0, -2.6), 225, "diner_b", "guest_male_b"),
             ((28.0, 1.4), 135, "diner_c", "guest_male_a"),
             ((28.0, -6.6), 315, "diner_e", "guest_male_c"),
             ((28.0, -6.6), 135, "diner_f", "guest_female_c"),
             ((24.0, 1.4), 225, "diner_g", "guest_female_a"),
             ((24.0, 1.4), 45, "diner_h", "guest_male_b"))
    for (tx_, ty_), ang, nid, model in seats:
        a = math.radians(ang)
        x, y = tx_ + math.cos(a) * 0.82, ty_ + math.sin(a) * 0.82
        yaw = math.degrees(math.atan2(-(tx_ - x), (ty_ - y)))  # face the table centre
        npc(nid, model, "sit_table", x, y, 0.0, yaw,
            behavior=idle(["sit_table", "sit_table_look", "sit_table", "sit_table_think"], hold=(6, 14)))
    x, y = TWO[1][0], TWO[1][1] - 0.62
    npc("diner_d", "guest_female_a", "sit_table", x, y, 0.0, 0)
    x, y = TWO[3][0], TWO[3][1]
    npc("diner_i", "guest_female_b", "sit_table", x, y + 0.62, 0.0, 180)
    npc("diner_j", "guest_male_c", "sit_table", x, y - 0.62, 0.0, 0)


SHOTS = {
    "rest_foyer": ((12.6, 6.7, 1.65), (19.9, 6.7, 1.4)),
    "rest_arch": ((20.6, 7.6, 1.65), (30.0, -6.0, 1.2)),
    "rest_se": ((32.8, -9.0, 1.7), (22.0, 4.0, 1.4)),
    "rest_west": ((31.0, 0.0, 1.6), (19.9, -3.0, 1.6)),
    "rest_up": ((26.75, -7.5, 1.5), (26.75, 0.0, 6.0)),
}
