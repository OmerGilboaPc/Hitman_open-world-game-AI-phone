"""
Bar 31: the hotel cocktail bar and lounge, west of the Grand Lobby (through the walnut double doors
under the mezzanine).

  x[-25.7, -14.3]  y[-1.2, 10.0]  ceiling 4.2
  herringbone parquet, rosewood panelling with green jacquard above, rosewood ceiling beams,
  bar counter along the west side with a backlit onyx back bar, lounge seating, fireplace on the
  south wall, two windows onto the courtyard (north).
"""
import math

from . import common as C
from .common import MAT, X, Y, Z, NX, NY, mb, collide, place, top_of, add_light, K, walk_flat, ceiling, npc, idle, route, rp
from . import arch as A

BX0, BX1, BY0, BY1, BH = -25.7, -14.3, -1.2, 10.0, 4.2
DOOR = (7.6, 9.4, 2.8)             # lobby doors (east wall, y range, height)
CTR = (-23.6, -23.0, 1.6, 8.3)     # counter x0, x1 (front face), y0, y1
BACK = -25.2                       # back bar front face (x)
WIN = [-21.3, -17.6]               # courtyard windows (north wall, x centres)
FIRE_X = -18.6                     # fireplace (south wall)

WARM = K(2600)
WARM2 = K(2400)

C.zone("bar", "Bar 31", [(BX0, BY0, 0, BX1, BY1, BH), (BX1, DOOR[0], 0, BX1 + 0.3, DOOR[1], DOOR[2])],
       probe=(-19.6, 4.4, 1.6), probe_res=512)


def bottle(b, lab, x, y, z, kind, s=1.0):
    profs = [
        [(0.036, 0.0), (0.037, 0.2), (0.03, 0.23), (0.013, 0.26), (0.012, 0.3), (0.014, 0.305)],
        [(0.045, 0.0), (0.045, 0.16), (0.03, 0.2), (0.014, 0.24), (0.014, 0.29)],
        [(0.05, 0.0), (0.05, 0.12), (0.045, 0.15), (0.016, 0.19), (0.016, 0.24)],
        [(0.04, 0.0), (0.042, 0.2), (0.016, 0.26), (0.014, 0.33)],
    ]
    p = [(r * s, h * s) for r, h in profs[kind % 4]]
    C.lathe(b, x, y, z, p, seg=10, close_top=True)
    C.lathe(lab, x, y, z + 0.05 * s, [(p[1][0] + 0.001, 0.0), (p[1][0] + 0.001, 0.07 * s)], seg=10)


def counter():
    x0, x1, y0, y1 = CTR
    rw = mb("Bar_Counter", "rosewood", "A")
    # front and ends: plinth, raised panels, top rail
    rw.box((x0, y0, 0.1), (x1, y1, 1.02), 0.8, skip=("+z",))
    blk = mb("Bar_Plinth", "black", "A")
    blk.box((x0, y0 - 0.02, 0), (x1 + 0.03, y1 + 0.02, 0.1), 1.0, skip=("-z",))
    n = int((y1 - y0) / 0.9)
    pw = (y1 - y0) / n
    for i in range(n):
        a = y0 + i * pw + 0.08
        rw.box((x1, a, 0.25), (x1 + 0.025, a + pw - 0.16, 0.9), 0.5, skip=("-x",))
    top = mb("Bar_Top", "black", "A")
    top.box((x0 - 0.05, y0 - 0.06, 1.02), (x1 + 0.12, y1 + 0.06, 1.08), 1.0)
    br = mb("Bar_Brass", "brass", None)
    # foot rail on brackets
    for y in (y0 + 0.2, (y0 + y1) / 2, y1 - 0.2):
        br.box((x1 + 0.02, y - 0.015, 0.18), (x1 + 0.2, y + 0.015, 0.22), 0.3)
    br.box((x1 + 0.17, y0 + 0.1, 0.19), (x1 + 0.23, y1 - 0.1, 0.25), 0.3)
    br.box((x1 + 0.1, y0 - 0.06, 1.08), (x1 + 0.13, y1 + 0.06, 1.1), 0.3)
    # bartender's working shelf behind the front
    st = mb("Bar_Steel", "stainless", None)
    st.box((x0 - 0.45, y0 + 0.2, 0.0), (x0, y1 - 0.2, 0.86), 0.6)
    collide((x0 - 0.05, y0 - 0.06, 0), (x1 + 0.25, y1 + 0.06, 1.1), kind="prop")
    # glassware, goblets, register on the counter
    gl = mb("Glass_Bar", "glass", None)
    for i, y in enumerate((y0 + 0.5, y0 + 0.62, y0 + 0.74, y1 - 1.4, y1 - 1.28)):
        C.lathe(gl, x0 + 0.15, y, 1.08, [(0.04, 0.0), (0.04, 0.005), (0.007, 0.015), (0.006, 0.09),
                                          (0.05, 0.11), (0.06, 0.14)], seg=12)
    place("brass_goblets", x0 + 0.2, 3.4, 1.08, rot=-90, solid=False, atlas=None, name="brass_goblets")
    place("CashRegister_01", x0 + 0.05, y1 - 0.55, 1.08, rot=-90, solid=False, atlas=None, name="CashRegister_01")
    # pendants over the counter
    sh = mb("Bar_PendantShade", "shade", None)
    for y in (2.4, 4.2, 6.0, 7.6):
        x = (x0 + x1) / 2
        C.lathe(sh, x, y, 1.95, [(0.16, 0.0), (0.09, 0.18), (0.03, 0.24)], seg=20)
        C.lathe(sh, x, y, 1.95, [(0.03, 0.24), (0.09, 0.18), (0.16, 0.0)], seg=20)
        C.lathe(br, x, y, 1.93, [(0.165, 0.0), (0.165, 0.025)], seg=20)
        C.cylinder("Pendant_Cords", "cord", None, x, y, 2.19, BH, 0.006, seg=6, caps=False)
        add_light("L_Bar_Pendant", "SPOT", (x, y, 2.05), 30, WARM, size=0.08, spot=110, blend=0.8,
                  rot=(0, 0, 0))


def back_bar():
    x0, x1 = BX0, BACK
    y0, y1 = CTR[2] - 0.2, CTR[3] + 0.2
    rw = mb("BackBar_Rosewood", "rosewood", "A")
    rw.box((x0, y0, 0), (x1, y1, 0.95), 0.8, skip=("-x",))
    rw.box((x0, y0, 0.95), (x1 + 0.05, y1, 1.0), 0.8, skip=("-x",), mat=MAT["black"])
    # onyx panels between rosewood pilasters
    onyx = mb("BackBar_Onyx", "onyx", None)
    n = 4
    pw = (y1 - y0) / n
    for i in range(n + 1):
        y = y0 + i * pw
        rw.box((x0, y - 0.07, 1.0), (x0 + 0.14, y + 0.07, 3.05), 0.8, skip=("-x",))
    for i in range(n):
        a = y0 + i * pw + 0.07
        onyx.quad((x0 + 0.005, 0, 0), Y, Z, a, a + pw - 0.14, 1.0, 3.0, tile=1.6, off=(0.21 * i, 0.1 * i))
    rw.box((x0, y0, 3.05), (x0 + 0.3, y1, 3.3), 0.8, skip=("-x",))
    # glass shelves with bottles
    shelf = mb("Glass_BackBarShelves", "glass", None)
    gb = {k: mb(f"BackBar_Bottles_{k}", k, None) for k in ("bottle_green", "bottle_amber", "bottle_clear")}
    lab = mb("BackBar_Labels", "label", None)
    keys = list(gb)
    for zs in (1.0, 1.45, 1.9, 2.35):
        if zs > 1.0:
            shelf.box((x0 + 0.01, y0 + 0.07, zs - 0.012), (x0 + 0.3, y1 - 0.07, zs), 1.0)
        for i in range(n):
            a = y0 + i * pw + 0.14
            cnt = int((pw - 0.28) / 0.1)
            for j in range(cnt):
                h = C.hash01("bb", zs, i, j)
                if h < 0.1:
                    continue
                bottle(gb[keys[int(h * 13) % 3]], lab, x0 + 0.16, a + 0.04 + j * 0.1, zs, int(h * 31) % 4,
                       s=0.95 + 0.3 * C.hash01("bs", zs, i, j))
    collide((x0, y0, 0), (x1 + 0.05, y1, 3.3), kind="solid")
    C.text_mesh("Sign_Bar31", "BAR  31", 0.16, (x0 + 0.31, (y0 + y1) / 2, 3.11), rot_z=-math.pi / 2,
                extrude=0.012, spacing=1.2)
    add_light("L_BackBar_Wash", "AREA", (x0 + 0.5, (y0 + y1) / 2, 3.0), 90, K(2500), size=0.2, size_y=y1 - y0 - 0.4,
              rot=(0, math.radians(200), 0))


def fireplace():
    x = FIRE_X
    y = BY0
    bk = mb("Fireplace_Surround", "black", "A")
    w, h, d = 1.9, 1.25, 0.32
    # surround with a firebox opening
    bk.box((x - w / 2, y, 0), (x - 0.5, y + d, h), 1.0)
    bk.box((x + 0.5, y, 0), (x + w / 2, y + d, h), 1.0)
    bk.box((x - 0.5, y, 0.82), (x + 0.5, y + d, h), 1.0)
    wh = mb("Fireplace_Mantel", "white", "A")
    wh.box((x - w / 2 - 0.1, y, h), (x + w / 2 + 0.1, y + d + 0.08, h + 0.07), 1.0)
    wh.box((x - w / 2 - 0.2, y, 0), (x + w / 2 + 0.2, y + d + 0.45, 0.04), 1.0, skip=("-z",))
    fb = mb("Fireplace_Box", "grate", "A")
    fb.quad((0, y + 0.02, 0), NX, Z, -(x + 0.5), -(x - 0.5), 0.04, 0.82, 0.6)
    fb.quad((0, 0, 0.82), Y, X, y, y + d, x - 0.5, x + 0.5, 0.6)
    fb.quad((x - 0.5, 0, 0), Y, Z, y, y + d, 0.04, 0.82, 0.6)
    fb.quad((x + 0.5, 0, 0), NY, Z, -(y + d), -y, 0.04, 0.82, 0.6)
    gr = mb("Fireplace_Grate", "grate", None)
    for k in range(5):
        xx = x - 0.32 + k * 0.16
        gr.box((xx - 0.012, y + 0.08, 0.04), (xx + 0.012, y + 0.28, 0.14), 0.3)
    gr.box((x - 0.35, y + 0.26, 0.04), (x + 0.35, y + 0.29, 0.22), 0.3)
    fire = mb("Fireplace_Embers", "fire", None)
    for k, (dx, r) in enumerate(((-0.18, 0.05), (0.02, 0.055), (0.2, 0.045))):
        fire.box((x + dx - 0.18, y + 0.12 + 0.03 * k, 0.12), (x + dx + 0.18, y + 0.12 + 0.03 * k + 2 * r, 0.12 + 2 * r), 0.3)
    add_light("L_Fire", "POINT", (x, y + 0.3, 0.35), 55, K(1700), size=0.25)
    collide((x - w / 2 - 0.2, y, 0), (x + w / 2 + 0.2, y + d + 0.1, h + 0.07))
    place("mantel_clock_01", x, y + 0.2, h + 0.07, rot=0, solid=False, atlas=None, scale=1.2, name="mantel_clock_01")
    place("brass_vase_01", x - 0.75, y + 0.2, h + 0.07, solid=False, atlas=None, scale=0.6, name="brass_vase_01")
    place("brass_vase_01", x + 0.75, y + 0.2, h + 0.07, solid=False, atlas=None, scale=0.6, name="brass_vase_01")
    place("ornate_mirror_01", x, y + 0.02, h + 1.05, rot=180, scale=1.8, solid=False, name="ornate_mirror_01")


def cocktail_table(cx, cy, chairs):
    b = mb("Lounge_TableBase", "bronze", "A")
    C.lathe(b, cx, cy, 0, [(0.22, 0.0), (0.22, 0.025), (0.05, 0.06), (0.035, 0.1), (0.035, 0.66)], seg=16)
    top = mb("Lounge_TableTop", "black", "A")
    C.lathe(top, cx, cy, 0.66, [(0.36, 0.0), (0.37, 0.02), (0.36, 0.04)], seg=28)
    C.disk("Lounge_TableTop", "black", "A", cx, cy, 0.7, 0.0, 0.36, seg=28)
    collide((cx - 0.36, cy - 0.36, 0), (cx + 0.36, cy + 0.36, 0.7), kind="prop")
    for ang in chairs:
        a = math.radians(ang)
        x, y = cx + math.cos(a) * 0.72, cy + math.sin(a) * 0.72
        place("GreenChair_01", x, y, 0, rot=ang - 90, name="GreenChair_01", shrink=0.08)
    gl = mb("Glass_Bar", "glass", None)
    C.lathe(gl, cx + 0.12, cy + 0.05, 0.7, [(0.035, 0.0), (0.006, 0.012), (0.005, 0.08), (0.05, 0.1),
                                            (0.055, 0.12)], seg=12)
    A.table_lamp(cx - 0.1, cy - 0.08, 0.7, 4.0, WARM, shade_r=0.06, height=0.26)


def build():
    C.set_zone("bar")
    A.room("Bar", BX0, BX1, BY0, BY1, 0.0, BH, ("plain", "parquet", 2.0), "ceiling",
           {"*": [(0, 1.25, "rosewood", ("panel", 0.8, 1.25, 2.0, False)),
                  (1.25, BH, "jacquard_green", ("plain", 1.0))]},
           holes={"E": [(DOOR[0], DOOR[1], 0, DOOR[2])],
                  "N": [(c - 0.8, c + 0.8, 0.9, 3.3) for c in WIN]},
           skirting=("black", 0.12, 0.015), cornice=("rosewood", 0.22, 0.14))
    for side, hl in (("E", [(DOOR[0], DOOR[1], 0, DOOR[2])]), ("N", [(c - 0.8, c + 0.8, 0.9, 3.3) for c in WIN]),
                     ("S", []), ("W", [])):
        A.dado("Bar", side, BX0, BX1, BY0, BY1, 1.22, "brass", 0.03, 0.02, holes=hl)
    walk_flat(BX0, BX1, BY0, BY1, 0.0)
    ceiling(BX0, BX1, BY0, BY1, 0.0, BH)
    # rosewood ceiling beams
    bm = mb("Bar_Beams", "rosewood", "A")
    for x in (-22.85, -19.0, -16.6):
        bm.box((x - 0.14, BY0, BH - 0.28), (x + 0.14, BY1, BH), 1.0, skip=("+z",))
    for y in (1.6, 4.4, 7.2):
        bm.box((BX0, y - 0.1, BH - 0.2), (BX1, y + 0.1, BH), 1.0, skip=("+z",))
    # door reveal from the lobby side is built by lobby.py (stone); add the bar-side architrave
    fr = mb("Bar_DoorFrame", "rosewood", "A")
    fr.box((BX1 - 0.03, DOOR[0] - 0.12, 0), (BX1, DOOR[0], DOOR[2] + 0.12), 0.5)
    fr.box((BX1 - 0.03, DOOR[1], 0), (BX1, DOOR[1] + 0.12, DOOR[2] + 0.12), 0.5)
    fr.box((BX1 - 0.03, DOOR[0], DOOR[2]), (BX1, DOOR[1], DOOR[2] + 0.12), 0.5)
    rv = mb("Bar_DoorReveal", "rosewood", "A")
    for i, c in enumerate(WIN):
        A.window(f"Bar_Win{i}", "x", BY1, -1, c - 0.8, c + 0.8, 0.9, 3.3, depth=0.3, frame_mat="bronze",
                 reveal_mat="rosewood", nx=2, ny=1, transom=2.6, curtain=("velvet_gold", 0.0), cw=0.45)
    # rugs under the lounge groups
    rug = mb("Bar_Rugs", "rug", "A")
    rug.box((-21.2, -0.3, 0), (-15.8, 2.8, 0.012), 1.4, skip=("-z",))
    rug.box((-18.1, 3.6, 0), (-14.6, 7.0, 0.012), 1.4, skip=("-z",))

    counter()
    back_bar()
    fireplace()
    # bar stools face the counter (west)
    for k in range(7):
        y = CTR[2] + 0.45 + k * 0.92
        place("bar_chair_round_01", CTR[1] + 0.5, y, 0, rot=-90 + (C.hash01("stool", k) - 0.5) * 20,
              name="bar_chair_round_01", shrink=0.1)

    # lounge: fireplace group, sofa group on the east wall, cocktail tables by the windows
    place("modern_arm_chair_01", -20.0, 0.9, 0, rot=20, name="modern_arm_chair_01")
    place("modern_arm_chair_01", -17.2, 0.9, 0, rot=-20, name="modern_arm_chair_01")
    t1 = place("side_table_01", -18.6, 0.95, 0, name="side_table_01")
    place("tea_set_01", -18.6, 0.95, top_of(t1), scale=0.55, solid=False, atlas=None, name="tea_set_01")
    place("sofa_03", BX1 - 0.5, 5.3, 0, rot=-90, scale=0.9, name="sofa_03")
    ct = place("coffee_table_round_01", -16.25, 5.3, 0, scale=0.85, name="coffee_table_round_01")
    # a game of chess between the two guests in the armchairs (phase 3)
    place("chess_set", -16.3, 5.3, top_of(ct), rot=90, scale=0.62, solid=False, atlas=None, name="chess_set")
    place("ArmChair_01", -17.75, 4.45, 0, rot=90 - 20, name="ArmChair_01")
    place("ArmChair_01", -17.75, 6.15, 0, rot=90 + 20, name="ArmChair_01")
    cocktail_table(-21.0, 8.6, (0, 200))
    cocktail_table(-17.4, 8.75, (-20, 180))
    place("potted_plant_02", -15.8, 9.45, 0, rot=40, scale=1.3, atlas=None, name="potted_plant_02")
    place("potted_plant_02", -15.0, -0.6, 0, rot=140, scale=1.3, atlas=None, name="potted_plant_02")
    place("hanging_picture_frame_03", BX1 - 0.01, 2.2, 2.1, rot=-90, scale=2.2, solid=False,
          name="hanging_picture_frame_03")
    place("fancy_picture_frame_02", -21.6, BY0 + 0.01, 2.2, rot=180, scale=1.3, solid=False,
          name="fancy_picture_frame_02")

    # lighting: chandeliers, sconces, wall washers
    for (x, y) in ((-18.6, 2.6), (-18.6, 6.6)):
        place("Chandelier_01", x, y, BH - 0.2, scale=1.15, solid=False, atlas=None, name="Chandelier_01")
        add_light("L_Bar_Chandelier", "POINT", (x, y, BH - 0.85), 150, WARM2, size=0.3)
    for y in (2.2, 4.5, 6.4):
        A.sconce("y", BX1, -1, y, 2.0, 30, WARM)
    for x in (-23.4, -16.2):
        A.sconce("x", BY0, 1, x, 2.0, 30, WARM)
    for x in (-23.8, -19.45, -15.6):
        A.sconce("x", BY1, -1, x, 2.0, 28, WARM)

    for (x, y) in ((-20.6, 0.4), (-16.4, 0.4), (-16.4, 3.2), (-20.6, 9.0), (-16.6, 9.0), (-20.6, 5.6)):
        A.downlight(x, y, BH, 26, WARM)

    # NPCs
    npc("bartender", "bartender", "idle", -24.35, 4.6, 0.0, -90,
        behavior=route([rp(-24.35, 6.6, wait=(5, 10), anims=["idle", "wait", "idle_b"], face=-90),
                        rp(-24.35, 4.4, wait=(4, 9), anims=["wait", "idle_look"], face=-90),
                        rp(-24.35, 2.4, wait=(4, 8), anims=["idle_b", "idle"], face=-90)], walk="walk_slow"))
    npc("bar_guest_a", "guest_male_b", "drink", CTR[1] + 0.55, 6.2, 0.0, 90)
    npc("bar_guest_d", "guest_female_c", "drink", CTR[1] + 0.55, 4.33, 0.0, 95)
    # a conversation in the middle of the room
    npc("bar_guest_b", "guest_female_b", "talk", -17.6, 2.05, 0.0, 93)
    npc("bar_guest_f", "guest_male_c", "talk_b", -18.6, 2.0, 0.0, -87,
        behavior=idle(["idle_b", "talk_b", "drink", "talk_relaxed"], hold=(4, 8)))
    # a seated pair in the armchairs by the coffee table
    npc("bar_guest_c", "guest_male_a", "sit_idle", -17.75, 4.45, 0.0, -110)
    npc("bar_guest_g", "guest_female_a", "sit_relaxed", -17.75, 6.15, 0.0, -70,
        behavior=idle(["sit_relaxed", "sit_idle", "sit_look"], hold=(7, 14)))
    npc("bar_waiter", "waiter", "walk", -22.2, 0.9, 0.0, 90,
        behavior=route([rp(-22.2, 0.9, wait=(4, 8), anims=["wait", "idle"], face=90),
                        rp(-19.8, 4.2, wait=(2, 4), anims=["wait"], face=-90),
                        rp(-19.6, 7.3, wait=(3, 6), anims=["wait", "idle_look"], face=45)], walk="walk_slow"))


SHOTS = {
    "bar_door": ((-14.6, 8.5, 1.65), (-24.0, 3.0, 1.4)),
    "bar_counter": ((-19.0, 0.4, 1.6), (-24.5, 6.5, 1.6)),
    "bar_lounge": ((-23.0, 9.3, 1.7), (-15.5, 1.5, 1.0)),
    "bar_fire": ((-18.6, 6.0, 1.5), (-18.6, -1.2, 1.2)),
}
