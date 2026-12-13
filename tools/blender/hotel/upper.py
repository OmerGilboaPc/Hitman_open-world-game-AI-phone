"""
First floor (z = 4.0): guest corridor, elevator hall, three fully furnished guest rooms and the
housekeeping room.

  guest corridor  x[-13.7, 19.6]  y[10.3, 12.1]   ceiling 7.0 (3.0 above the floor)
  elevator hall   x[16.8, 19.6]   y[-6.4, 10.3]   (rear doors of the three through-cars, elevators.py)
  101 Deluxe King x[-13.7, -9.0]  y[12.4, 18.7]
  102 Deluxe Twin x[-8.7, -4.0]
  103 Suite       x[-3.7, 3.6]    living room + bedroom
  104             locked door     x[3.9, 6.9]
  stairwell       x[7.2, 10.4]    (service.py; its first-floor door is built here)
  housekeeping    x[10.7, 14.6]
  105             locked door     x[14.9, 19.6]

Reached from the lobby mezzanine (double doors, lobby.py), the service stairwell and the elevators.
"""
import math

from . import common as C
from .common import MAT, X, Y, Z, NX, NY, mb, collide, place, top_of, add_light, K, walk_flat, ceiling, npc, idle, route, rp
from . import arch as A

F = 4.0
FH = 3.0
CX0, CX1, CY0, CY1 = -13.7, 19.6, 10.3, 12.1
LX0, LX1, LY0 = 16.8, 19.6, -6.4
RY0, RY1 = 12.4, 18.7
MEZZ = (-11.0, -9.4, 2.4)          # lobby mezzanine doors (relative height)
ELEV_Y = [-5.0, -1.5, 2.0]
R101 = (-13.7, -9.0)
R102 = (-8.7, -4.0)
SUITE = (-3.7, 3.6)
HK = (10.7, 14.6)
DOORS = {"101": (-10.3, -9.3), "102": (-8.4, -7.4), "103": (-1.6, -0.6), "104": (4.9, 5.9), "hk": (11.0, 12.0),
         "105": (15.6, 16.6), "stair_1": (8.9, 10.3)}
WARM = K(2800)

C.zone("upper", "First floor", [(CX0, CY0, F, CX1, CY1, F + FH), (LX0, LY0, F, LX1, CY0, F + FH)],
       probe=(3.0, 11.2, F + 1.6), probe_box=(CX0, CY0, F, CX1, CY1, F + FH), probe_res=256, level=1)
C.zone("room101", "Room 101", [(R101[0], RY0, F, R101[1], RY1, F + FH)],
       probe=(-11.0, 16.0, F + 1.5), probe_res=256, level=1)
C.zone("room102", "Room 102", [(R102[0], RY0, F, R102[1], RY1, F + FH)],
       probe=(-6.2, 16.0, F + 1.5), probe_res=256, level=1)
C.zone("suite", "Suite 103", [(SUITE[0], RY0, F, SUITE[1], RY1, F + FH)],
       probe=(-1.6, 16.0, F + 1.5), probe_res=256, level=1)
C.zone("housekeeping", "Housekeeping", [(HK[0], RY0, F, HK[1], RY1, F + FH)],
       probe=(12.6, 15.5, F + 1.5), probe_res=256, level=1)

GUEST_WALLS = {"*": [(0, 0.95, "walnut", ("panel", 0.9, 0.95, 2.4, False)), (0.95, FH, "jacquard_cream", ("plain", 1.2))]}


def lbox(cx, cy, d, u0, u1, v0, v1, z0, z1):
    """Box in a local frame at (cx,cy): u along direction d ('+x','-x','+y','-y'), v to its left."""
    ux, uy = {"+x": (1, 0), "-x": (-1, 0), "+y": (0, 1), "-y": (0, -1)}[d]
    vx, vy = -uy, ux
    pts = [(cx + ux * u + vx * v, cy + uy * u + vy * v) for u in (u0, u1) for v in (v0, v1)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return (min(xs), min(ys), z0), (max(xs), max(ys), z1)


ROT = {"-y": 0.0, "+x": 90.0, "+y": 180.0, "-x": -90.0}


def bed(key, cx, cy, d, length, width, cover="velvet_gold", head="velvet_green"):
    """Bed with its head at (cx,cy) against a wall; d = direction from head to foot."""
    z = F
    wd = mb(f"{key}_Frame", "walnut", "A")
    wd.box(*lbox(cx, cy, d, 0.08, length, -width / 2, width / 2, z + 0.1, z + 0.32), 0.8)
    for (u, v) in ((0.12, -width / 2 + 0.04), (0.12, width / 2 - 0.08), (length - 0.08, -width / 2 + 0.04),
                   (length - 0.08, width / 2 - 0.08)):
        wd.box(*lbox(cx, cy, d, u, u + 0.06, v, v + 0.06, z, z + 0.1), 0.5)
    mn, mx = lbox(cx, cy, d, 0.1, length - 0.02, -width / 2 + 0.02, width / 2 - 0.02, z + 0.32, z + 0.56)
    C.soft_box(f"{key}_Mattress", "linen", "A", mn, mx, bevel=0.05, segments=3)
    mn, mx = lbox(cx, cy, d, 0.55, length + 0.02, -width / 2 - 0.02, width / 2 + 0.02, z + 0.5, z + 0.6)
    C.soft_box(f"{key}_Duvet", "linen", "A", mn, mx, bevel=0.04, segments=3)
    mn, mx = lbox(cx, cy, d, length - 0.55, length + 0.04, -width / 2 - 0.04, width / 2 + 0.04, z + 0.46, z + 0.63)
    C.soft_box(f"{key}_Throw", cover, "A", mn, mx, bevel=0.03, segments=2)
    n = 2 if width > 1.3 else 1
    pw = (width - 0.2) / n
    for i in range(n):
        v0 = -width / 2 + 0.1 + i * pw
        mn, mx = lbox(cx, cy, d, 0.14, 0.52, v0 + 0.03, v0 + pw - 0.03, z + 0.55, z + 0.75)
        C.soft_box(f"{key}_Pillow", "linen", "A", mn, mx, bevel=0.06, subdiv=1, squash=0.45, segments=2)
    mn, mx = lbox(cx, cy, d, 0.0, 0.1, -width / 2 - 0.06, width / 2 + 0.06, z + 0.25, z + 1.35)
    C.soft_box(f"{key}_Headboard", head, "A", mn, mx, bevel=0.04, segments=3)
    collide(*lbox(cx, cy, d, 0.0, length + 0.04, -width / 2 - 0.06, width / 2 + 0.06, z, z + 0.62), kind="prop")


def nightstand_pair(cx, cy, d, width, energy=14):
    for s in (-1, 1):
        mn, mx = lbox(cx, cy, d, 0.0, 0.42, s * (width / 2 + 0.33) - 0.2, s * (width / 2 + 0.33) + 0.2, 0, 0)
        x, y = (mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2
        ns = place("ClassicNightstand_01", x, y, F, rot=ROT[d], name="ClassicNightstand_01")
        A.table_lamp(x, y, top_of(ns), energy, WARM, shade_r=0.11, height=0.45)


def bathroom_block(key, x0, x1, y0, y1, door_side, door_a):
    """Closed bathroom box inside a guest room: walls facing the room, a locked panelled door."""
    sides = []
    for s in ("S", "N", "W", "E"):
        axis, fixed, ns, a0, a1 = A.side_geom(s, x0, x1, y0, y1)
        sides.append((s, axis, fixed, -ns, a0, a1))   # outward-facing (into the bedroom)
    for (s, axis, fixed, ns, a0, a1) in sides:
        if (s == "S" and abs(y0 - RY0) < 0.01) or (s == "N" and abs(y1 - RY1) < 0.01) or \
                (s in ("W", "E") and abs(fixed - (x0 if s == "W" else x1)) < 0.01 and (fixed in (R101 + R102 + SUITE))):
            continue
        holes = [(door_a, door_a + 0.85, F, F + 2.1)] if s == door_side else []
        for (v0, v1, mat, style) in GUEST_WALLS["*"]:
            A.face(f"{key}_Walls_{mat}", mat, "A", axis, fixed, ns, a0, a1, F + v0, F + v1, holes, style)
        mn, mx = A.slab_box(axis, fixed, -ns, a0, a1, F, F + FH, 0.1)
        collide(mn, mx)
    # the locked door sits in the hole of door_side
    axis, fixed, ns, a0, a1 = A.side_geom(door_side, x0, x1, y0, y1)
    f0, f1 = sorted((fixed, fixed + ns * 0.1))
    A.door(f"{key}_bath", [C.ZONE, C.ZONE], axis, f0, f1, door_a, door_a + 0.85, F, 2.1, C.ZONE, locked=True,
           leaf_mat="walnut", frame_mat="walnut", reveal_mat="walnut", label="Bathroom", threshold="white")


def guest_room(zid, x0, x1, door, windows):
    C.set_zone(zid)
    A.room(f"Room_{zid}", x0, x1, RY0, RY1, F, FH, ("plain", "carpet_room", 2.0), "ceiling", GUEST_WALLS,
           holes={"S": [(door[0], door[1], 0, 2.2)], "N": [(a, b, 0.8, 2.55) for (a, b) in windows]},
           skirting=("walnut", 0.12, 0.015), cornice=("ceiling", 0.14, 0.12))
    for side, hl in (("S", [(door[0], door[1], F, F + 2.2)]), ("N", [(a, b, F + 0.8, F + 2.55) for (a, b) in windows]),
                     ("W", []), ("E", [])):
        A.dado(f"Room_{zid}", side, x0, x1, RY0, RY1, F + 0.92, "walnut", 0.05, 0.025, holes=hl)
    walk_flat(x0, x1, RY0, RY1, F)
    ceiling(x0, x1, RY0, RY1, F, F + FH)
    for i, (a, b) in enumerate(windows):
        A.window(f"{zid}_Win{i}", "x", RY1, -1, a, b, F + 0.8, F + 2.55, depth=0.3, nx=2, ny=1, transom=F + 2.1,
                 curtain=("velvet_green", F), cw=0.4)


def room101():
    x0, x1 = R101
    guest_room("room101", x0, x1, DOORS["101"], [(-12.6, -11.4), (-10.6, -9.6)])
    bathroom_block("r101", x0, -11.5, RY0, 14.6, "E", 13.0)
    bed("R101_Bed", x0, 16.55, "+x", 2.1, 1.85)
    nightstand_pair(x0, 16.55, "+x", 1.85)
    com = place("GothicCommode_01", x1 - 0.32, 16.4, F, rot=-90, name="GothicCommode_01")
    # a 1930s wireless set (Milestone 2 had an anachronistic television here)
    place("vintage_radio_transceiver", x1 - 0.33, 16.6, top_of(com), rot=-90, scale=0.72, solid=False, atlas=None,
          name="vintage_radio_transceiver")
    place("ornate_mirror_01", x1 - 0.01, 16.4, F + 2.05, rot=-90, scale=1.4, solid=False, name="ornate_mirror_01")
    place("ArmChair_01", -10.0, 17.95, F, rot=200, name="ArmChair_01")
    place("side_table_01", -10.85, 18.25, F, name="side_table_01")
    place("vintage_suitcase", -10.55, 13.75, F, rot=90, scale=0.9, name="vintage_suitcase")
    place("hanging_picture_frame_03", x0 + 0.01, 16.55, F + 1.95, rot=90, scale=1.6, solid=False,
          name="hanging_picture_frame_03")
    rug = mb("R101_Rug", "rug", "A")
    rug.box((x0 + 1.2, 15.1, F), (x0 + 3.4, 18.0, F + 0.012), 1.4, skip=("-z",))
    for (x, y) in ((-10.3, 15.2), (-12.0, 18.0)):
        A.downlight(x, y, F + FH, 22, WARM)
    A.downlight(-10.3, 13.3, F + FH, 18, WARM)


def room102():
    x0, x1 = R102
    guest_room("room102", x0, x1, DOORS["102"], [(-7.8, -6.6), (-5.8, -4.6)])
    bathroom_block("r102", -6.2, x1, RY0, 14.6, "W", 13.0)
    for (y, k) in ((15.45, "a"), (17.55, "b")):
        bed(f"R102_Bed_{k}", x1, y, "-x", 2.0, 1.05, cover="velvet_green", head="leather")
    ns = place("ClassicNightstand_01", x1 - 0.22, 16.5, F, rot=-90, name="ClassicNightstand_01")
    A.table_lamp(x1 - 0.22, 16.5, top_of(ns), 15, WARM, shade_r=0.11, height=0.45)
    place("GothicCommode_01", x0 + 0.32, 16.5, F, rot=90, name="GothicCommode_01")
    place("ornate_mirror_01", x0 + 0.01, 16.5, F + 2.05, rot=90, scale=1.4, solid=False, name="ornate_mirror_01")
    place("modern_arm_chair_01", -7.3, 18.0, F, rot=160, scale=0.95, name="modern_arm_chair_01")
    place("fancy_picture_frame_02", x1 - 0.01, 16.5, F + 2.15, rot=-90, scale=0.9, solid=False,
          name="fancy_picture_frame_02")
    rug = mb("R102_Rug", "rug", "A")
    rug.box((-7.2, 15.0, F), (-5.0, 18.0, F + 0.012), 1.4, skip=("-z",))
    for (x, y) in ((-6.4, 15.6), (-6.4, 17.8)):
        A.downlight(x, y, F + FH, 22, WARM)
    A.downlight(-7.9, 13.3, F + FH, 18, WARM)


def suite():
    x0, x1 = SUITE
    guest_room("suite", x0, x1, DOORS["103"], [(-3.0, -1.6), (-1.1, 0.1), (1.3, 2.5)])
    # partition between living room and bedroom (x 0.4..0.55) with a wide opening near the entrance
    div0, div1 = 0.4, 0.55
    op = (13.3, 14.9)
    pz = mb("Suite_Partition", "walnut", "A")
    for (a0, a1) in ((RY0, op[0]), (op[1], RY1)):
        for (v0, v1, mat, style) in GUEST_WALLS["*"]:
            A.face(f"Suite_Part_{mat}", mat, "A", "y", div0, -1, a0, a1, F + v0, F + v1, (), style)
            A.face(f"Suite_Part_{mat}", mat, "A", "y", div1, 1, a0, a1, F + v0, F + v1, (), style)
        collide((div0, a0, F), (div1, a1, F + FH))
    pz.box((div0, op[0], F + 2.4), (div1, op[1], F + FH), 0.8)
    A.reveal("Suite_PartReveal", "walnut", "y", div0, div1, op[0], op[1], F, F + 2.4)
    # living room
    place("sofa_03", x0 + 0.5, 16.4, F, rot=90, scale=0.85, name="sofa_03")
    ct = place("coffee_table_round_01", -2.0, 16.4, F, scale=0.8, name="coffee_table_round_01")
    place("tea_set_01", -2.0, 16.4, top_of(ct), scale=0.7, solid=False, atlas=None, name="tea_set_01")
    place("ArmChair_01", -0.75, 15.6, F, rot=-90 - 25, name="ArmChair_01")
    place("ArmChair_01", -0.75, 17.2, F, rot=-90 + 25, name="ArmChair_01")
    place("vintage_cabinet_01", -2.75, RY0 + 0.42, F, rot=180, scale=0.9, name="vintage_cabinet_01")
    place("potted_plant_02", x0 + 0.4, RY1 - 0.45, F, rot=10, scale=1.2, atlas=None, name="potted_plant_02")
    place("fancy_picture_frame_01", x0 + 0.01, 16.4, F + 1.85, rot=90, scale=2.4, solid=False,
          name="fancy_picture_frame_01")
    place("Chandelier_02", -1.6, 16.4, F + FH - 0.85, scale=1.0, solid=False, atlas=None, name="Chandelier_02")
    add_light("L_Suite_Chandelier", "POINT", (-1.6, 16.4, F + FH - 0.45), 60, K(2650), size=0.25)
    rug = mb("Suite_Rug", "rug", "A")
    rug.box((-3.0, 15.0, F), (-0.4, 17.8, F + 0.012), 1.4, skip=("-z",))
    # bedroom
    bathroom_block("suite", 2.4, x1, RY0, 14.3, "W", 13.0)
    bed("Suite_Bed", x1, 16.6, "-x", 2.1, 1.95)
    nightstand_pair(x1, 16.6, "-x", 1.95)
    place("GothicCommode_01", div1 + 0.32, 16.6, F, rot=90, name="GothicCommode_01")
    place("ornate_mirror_01", div1 + 0.01, 16.6, F + 2.05, rot=90, scale=1.4, solid=False, name="ornate_mirror_01")
    place("modern_arm_chair_01", 1.0, 18.0, F, rot=200, scale=0.95, name="modern_arm_chair_01")
    for (x, y) in ((-2.6, 13.4), (1.5, 15.3), (1.5, 17.8)):
        A.downlight(x, y, F + FH, 20, WARM)


def housekeeping():
    x0, x1 = HK
    C.set_zone("housekeeping")
    A.room("Housekeeping", x0, x1, RY0, RY1, F, FH, ("tiles", "kitchen_floor", 0.6, False), "paint_staff",
           {"*": [(0, 1.1, "paint_dado", ("plain", 2.0)), (1.1, FH, "paint_staff", ("plain", 2.0))]},
           holes={"S": [(DOORS["hk"][0], DOORS["hk"][1], 0, 2.2)], "N": [(12.0, 13.4, 1.0, 2.5)]},
           skirting=("rubber", 0.1, 0.01))
    walk_flat(x0, x1, RY0, RY1, F)
    ceiling(x0, x1, RY0, RY1, F, F + FH)
    A.window("HK_Win", "x", RY1, -1, 12.0, 13.4, F + 1.0, F + 2.5, depth=0.3, frame_mat="paint_dado", nx=2, ny=1)
    tw = mb("HK_Towels", "terry", None)
    ln = mb("HK_Linen", "linen", None)
    for (y, rot) in ((14.0, 90), (16.4, 90)):
        place("steel_frame_shelves_03", x1 - 0.38, y, F, rot=-rot, name="steel_frame_shelves_03", kind="solid")
        for k, zz in enumerate((0.37, 1.04, 1.69)):
            for j in range(5):
                yy = y - 0.85 + j * 0.36
                b = tw if (j + k) % 2 else ln
                h = 0.12 + 0.12 * C.hash01("stack", y, k, j)
                b.box((x1 - 0.62, yy, F + zz), (x1 - 0.18, yy + 0.3, F + zz + h), 0.4)
    place("industrial_storage_cart", 11.7, 15.6, F, rot=90, scale=0.8, name="industrial_storage_cart")
    for i in range(3):
        place("multi_cleaner_bottle", 11.5 + 0.12 * i, 15.4, F + 1.12, solid=False, atlas=None,
              name="multi_cleaner_bottle")
    place("wicker_basket_02", 11.1, 17.9, F, rot=30, scale=1.6, name="wicker_basket_02")
    place("wicker_basket_02", 11.6, 18.1, F, rot=-60, scale=1.4, name="wicker_basket_02")
    from .service import fluorescent
    fluorescent(12.65, 14.2, F + FH, along="y", energy=40)
    fluorescent(12.65, 16.8, F + FH, along="y", energy=40)
    npc("housekeeper_1", "housekeeper", "idle", 12.2, 13.9, F, -60)


def corridor():
    C.set_zone("upper")
    holes_s = [(MEZZ[0], MEZZ[1], 0, MEZZ[2]), (LX0, LX1, 0, FH)]
    holes_n = [(a, b, 0, 2.2) for (a, b) in DOORS.values()]
    A.room("Corr1", CX0, CX1, CY0, CY1, F, FH, ("plain", "carpet_corr", 1.6), "ceiling",
           GUEST_WALLS, holes={"S": holes_s, "N": holes_n, "W": [(10.7, 11.7, 0.8, 2.6)]},
           skirting=("walnut", 0.12, 0.015), cornice=("ceiling", 0.14, 0.12))
    for side, hl in (("S", [(a, b, F + v0, F + v1) for (a, b, v0, v1) in holes_s]),
                     ("N", [(a, b, F, F + 2.2) for (a, b) in DOORS.values()]), ("W", [(10.7, 11.7, F + 0.8, F + 2.6)]),
                     ("E", [])):
        A.dado("Corr1", side, CX0, CX1, CY0, CY1, F + 0.92, "walnut", 0.05, 0.025, holes=hl)
    A.window("Corr1_Win", "y", CX0, 1, 10.7, 11.7, F + 0.8, F + 2.6, depth=0.3, nx=1, ny=2,
             curtain=("velvet_green", F), cw=0.3)
    walk_flat(CX0, CX1, CY0, CY1, F)
    ceiling(CX0, CX1, CY0, CY1, F, F + FH)
    # elevator hall (link corridor) — open to the corridor at its north end
    e_holes = [(y - 0.65, y + 0.65, 0, 2.55) for y in ELEV_Y]
    A.room("ElevHall1", LX0, LX1, LY0, CY0, F, FH, ("plain", "carpet_corr", 1.6), "ceiling", GUEST_WALLS,
           holes={"W": e_holes}, sides=("S", "W", "E"), skirting=("walnut", 0.12, 0.015),
           cornice=("ceiling", 0.14, 0.12))
    for side, hl in (("W", [(a, b, F, F + 2.55) for (a, b, _, _) in e_holes]), ("E", []), ("S", [])):
        A.dado("ElevHall1", side, LX0, LX1, LY0, CY0, F + 0.92, "walnut", 0.05, 0.025, holes=hl)
    walk_flat(LX0, LX1, LY0, CY0 + 0.05, F)
    ceiling(LX0, LX1, LY0, CY0, F, F + FH)
    # doors
    for rid, zid, label in (("101", "room101", "Room 101"), ("102", "room102", "Room 102"), ("103", "suite", "Suite 103")):
        a, b = DOORS[rid]
        # guest-room doors swing into the room, hinged on the side that folds them back against a wall
        A.door(f"r{rid}", ["upper", zid], "x", CY1, RY0, a, b, F, 2.2, "upper", swing=1, leaf_mat="walnut",
               frame_mat="walnut", reveal_mat="walnut", label=label, threshold="white", auto=True,
               hinge_end="a1" if rid == "101" else "a0")
    for rid in ("104", "105"):
        a, b = DOORS[rid]
        A.door(f"r{rid}", ["upper", "upper"], "x", CY1, RY0, a, b, F, 2.2, "upper", swing=1, leaf_mat="walnut",
               frame_mat="walnut", reveal_mat="walnut", label=f"Room {rid}", locked=True, threshold="white")
    a, b = DOORS["hk"]
    A.door("hk", ["upper", "housekeeping"], "x", CY1, RY0, a, b, F, 2.2, "upper", swing=1, leaf_mat="paint_dado",
           frame_mat="walnut", reveal_mat="paint_staff", label="Housekeeping", threshold="white")
    a, b = DOORS["stair_1"]
    A.door("stair_1", ["upper", "service"], "x", CY1, RY0, a, b, F, 2.2, "upper", swing=1, leaf_mat="paint_dado",
           frame_mat="walnut", reveal_mat="paint_staff", label="Staff stairs", threshold="white")
    for rid in ("101", "102", "103", "104", "105"):
        a, b = DOORS[rid]
        C.text_mesh(f"Sign_Room_{rid}", rid, 0.09, (b + 0.3, CY1 - 0.005, F + 1.55), extrude=0.005)
    C.text_mesh("Sign_HK", "HOUSEKEEPING", 0.06, ((DOORS["hk"][0] + DOORS["hk"][1]) / 2, CY1 - 0.005, F + 2.36),
                mat="black_lacquer", extrude=0.004)
    C.text_mesh("Sign_Stair1", "STAFF ONLY", 0.06, ((DOORS["stair_1"][0] + DOORS["stair_1"][1]) / 2, CY1 - 0.005,
                                                   F + 2.36), mat="black_lacquer", extrude=0.004)
    C.text_mesh("Sign_Lifts1", "ELEVATORS", 0.1, (LX1 - 0.005, 7.0, F + 2.2), rot_z=-math.pi / 2, extrude=0.006)
    # furniture and lights along the corridor
    for (x, mid) in ((-6.3, "ClassicConsole_01"), (2.0, "ClassicConsole_01")):
        c = place(mid, x, CY0 + 0.33, F, rot=180, scale=0.9, name=mid)
        place("brass_vase_01", x + 0.3, CY0 + 0.3, top_of(c), solid=False, atlas=None, scale=0.8, name="brass_vase_01")
        place("hanging_picture_frame_02", x, CY0 + 0.01, F + 1.9, rot=180, scale=1.6, solid=False,
              name="hanging_picture_frame_02")
    place("potted_plant_02", CX1 - 0.5, CY1 - 0.4, F, rot=30, scale=1.2, atlas=None, name="potted_plant_02")
    place("ArmChair_01", LX1 - 0.45, -4.2, F, rot=-90, name="ArmChair_01")
    st = place("side_table_tall_01", LX1 - 0.4, -5.3, F, name="side_table_tall_01")
    place("ceramic_vase_01", LX1 - 0.4, -5.3, top_of(st), solid=False, atlas=None, name="ceramic_vase_01")
    place("fancy_picture_frame_02", LX1 - 0.01, 0.2, F + 1.75, rot=-90, scale=1.6, solid=False,
          name="fancy_picture_frame_02")
    place("ornate_mirror_01", (LX0 + LX1) / 2, LY0 + 0.01, F + 1.8, rot=180, scale=1.5, solid=False,
          name="ornate_mirror_01")
    for x in [-12.4 + i * 3.2 for i in range(11)]:
        if x < CX1 - 0.5:
            A.downlight(x, (CY0 + CY1) / 2, F + FH, 55, WARM)
    # phase 3: brass and opal-glass sconces between the guest-room doors (warm pools on the walnut)
    for x in (-12.0, -4.5, 2.2, 7.4, 13.8):
        A.sconce("x", CY1, -1, x, F + 1.9, 18, K(2700))
    for y in (-5.0, -1.5, 2.0, 5.5, 8.6):
        A.downlight((LX0 + LX1) / 2 + 0.3, y, F + FH, 55, WARM)
    for x in (-12.0, -8.0, -3.2, 0.8, 7.0, 13.6, 18.0):
        A.sconce("x", CY1, -1, x, F + 1.75, 30, WARM)
    for y in (-3.25, 0.25):
        A.sconce("y", LX0, 1, y, F + 1.75, 30, WARM)
    npc("guest_elev1", "guest_male_b", "phone", 18.6, 4.5, F, 160)
    npc("guest_corr1", "guest_female_a", "idle_b", -3.3, 11.75, F, 70,
        behavior=idle(["idle_b", "idle_look", "phone"], hold=(6, 12)))
    # housekeeping makes the rounds, knocking at the guest-room doors
    npc("housekeeper_corr", "housekeeper", "walk", 11.5, 11.62, F, 0,
        behavior=route([rp(11.5, 11.62, F, wait=(5, 9), anims=["wait", "idle"], face=0),
                        rp(5.4, 11.62, F, wait=(4, 7), anims=["knock", "wait"], face=0),
                        rp(-1.1, 11.62, F, wait=(4, 7), anims=["knock", "wait", "idle_b"], face=0)], walk="walk_slow"))
    # a guest heading from the elevators to Room 102 and back
    npc("guest_walk_up", "guest_male_c", "walk", 17.8, -2.5, F, 0,
        behavior=route([rp(17.8, -2.5, F, wait=(6, 12), anims=["idle_look", "phone"], face=90),
                        rp(17.6, 11.15, F),
                        rp(-7.9, 11.15, F, wait=(4, 8), anims=["wait", "idle_look"], face=0),
                        rp(17.6, 11.15, F)], start=1))


def build():
    corridor()
    room101()
    room102()
    suite()
    housekeeping()
    C.set_zone("upper")


SHOTS = {
    "up_corr_e": ((-12.8, 11.2, F + 1.6), (19.0, 11.2, F + 1.2)),
    "up_corr_w": ((18.2, 10.4, F + 1.6), (-12.0, 11.4, F + 1.2)),
    "up_elevhall": ((18.2, 9.8, F + 1.6), (17.2, -6.0, F + 1.0)),
    "up_101": ((-9.6, 12.8, F + 1.6), (-13.2, 17.5, F + 0.6)),
    "up_102": ((-7.9, 12.8, F + 1.6), (-4.3, 17.5, F + 0.6)),
    "up_suite_living": ((-1.1, 13.5, F + 1.6), (-3.4, 17.8, F + 0.8)),
    "up_suite_bed": ((0.8, 13.6, F + 1.6), (3.4, 17.8, F + 0.6)),
    "up_hk": ((11.5, 12.7, F + 1.6), (14.2, 17.5, F + 1.0)),
}
