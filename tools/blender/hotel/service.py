"""
Back-of-house, ground floor: the staff corridor behind the lobby, reception back office, security
room, service stairwell (to the first floor) and the restaurant kitchen.

  staff corridor  x[-5.7, 19.6]  y[10.3, 12.1]  ceiling 3.0   terrazzo, painted walls, green dado
  back office     x[-5.7, 1.6]   y[12.4, 18.7]  ceiling 3.0
  security        x[1.9, 6.9]    y[12.4, 18.7]  ceiling 3.0   CCTV monitor wall
  stairwell       x[7.2, 10.4]   y[12.4, 18.7]  ground -> first floor (z 0 -> 4), switchback
  store           door only (locked)
  kitchen         x[19.9, 33.6]  y[9.2, 18.7]   ceiling 3.4   stainless line, pass, prep, dish

Doors: lobby STAFF ONLY door and the concealed reception door open into the corridor (lobby.py);
the corridor's east end leads into the kitchen; the kitchen's south doors lead to the dining room
(restaurant.py); the stairwell door at first-floor level is built by upper.py.
"""
import math
import os
import subprocess

import bpy

from . import common as C
from .common import idle, route, rp, MAT, X, Y, Z, NX, NY, mb, collide, place, top_of, add_light, K, walk_flat, walk_ramp_y, \
    ceiling, npc
from . import arch as A

CX0, CX1, CY0, CY1, CH = -5.7, 19.6, 10.3, 12.1, 3.0
RY0, RY1 = 12.4, 18.7
OFF = (-5.7, 1.6)
SEC = (1.9, 6.9)
STW = (7.2, 10.4)
KX0, KX1, KY0, KY1, KH = 19.9, 33.6, 9.2, 18.7, 3.4
F1 = 4.0
STEP_Y0, STEP_Y1 = 13.0, 16.2          # flights run between these y
FL1 = (7.3, 8.7)                       # flight 1 (up, northward) x range
FL2 = (8.9, 10.3)                      # flight 2 (up, southward) x range

DOOR_STAFF = (7.8, 9.0, 2.3)           # from lobby.py
DOOR_RECEP = (5.3, 6.25, 2.4)
D_OFFICE = (-1.0, 0.0, 2.2)
D_SEC = (3.0, 4.0, 2.2)
D_STAIR = (7.3, 8.7, 2.2)
D_STORE = (12.4, 13.4, 2.2)
D_KITCH = (10.5, 11.9, 2.3)            # kitchen west wall (y range)

NEUTRAL = K(4000)
WARM = K(2900)
CCTV = []   # (image, camera loc, target)

C.zone("service", "Staff corridor",
       [(CX0, CY0, 0, CX1, CY1, CH), (OFF[0], RY0, 0, OFF[1], RY1, CH), (SEC[0], RY0, 0, SEC[1], RY1, CH),
        (STW[0], RY0, 0, STW[1], RY1, 7.2)],
       probe=(6.0, 11.2, 1.6), probe_box=(CX0, CY0, 0, CX1, CY1, CH), probe_res=256)
C.zone("kitchen", "Kitchen", [(KX0, KY0, 0, KX1, KY1, KH), (CX1, D_KITCH[0], 0, KX0, D_KITCH[1], D_KITCH[2])],
       probe=(26.5, 13.0, 1.6), probe_res=512)


# ------------------------------------------------------------------------------ kitchen helpers
def steel_table(x0, x1, y0, y1, h=0.9, shelf=True, splash=None, key="Kitchen_Steel"):
    st = mb(key, "stainless", "A")
    st.box((x0, y0, h - 0.04), (x1, y1, h), 0.8)
    st.box((x0, y0, h - 0.12), (x1, y1, h - 0.04), 0.8, skip=("+z",))
    for (x, y) in ((x0 + 0.03, y0 + 0.03), (x1 - 0.07, y0 + 0.03), (x0 + 0.03, y1 - 0.07), (x1 - 0.07, y1 - 0.07)):
        st.box((x, y, 0), (x + 0.04, y + 0.04, h - 0.12), 0.5)
    if shelf:
        st.box((x0 + 0.03, y0 + 0.03, 0.18), (x1 - 0.03, y1 - 0.03, 0.2), 0.8)
    if splash == "+y":
        st.box((x0, y1 - 0.02, h), (x1, y1, h + 0.2), 0.8)
    elif splash == "-y":
        st.box((x0, y0, h), (x1, y0 + 0.02, h + 0.2), 0.8)
    elif splash == "+x":
        st.box((x1 - 0.02, y0, h), (x1, y1, h + 0.2), 0.8)
    collide((x0, y0, 0), (x1, y1, h), kind="prop")


def range_line(x0, x1, y0, y1):
    """Cooking line against the north wall: ranges with ovens, a flat top and fryers; hood above."""
    st = mb("Kitchen_Range", "stainless", "A")
    st.box((x0, y0, 0.1), (x1, y1, 0.88), 0.8)
    mb("Kitchen_Plinth", "rubber", "A").box((x0 + 0.05, y0 + 0.05, 0), (x1 - 0.05, y1, 0.1), 0.8, skip=("-z",))
    gr = mb("Kitchen_Grates", "grate", None)
    blk = mb("Kitchen_Black", "black_lacquer", None)
    n = int((x1 - x0) / 0.9)
    w = (x1 - x0) / n
    for i in range(n):
        a = x0 + i * w
        kind = i % 3
        # oven door + handle + knobs on the front
        st.box((a + 0.06, y0 - 0.02, 0.18), (a + w - 0.06, y0, 0.66), 0.6)
        mb("Kitchen_Handles", "stainless", None).box((a + 0.12, y0 - 0.06, 0.6), (a + w - 0.12, y0 - 0.04, 0.62), 0.3)
        for k in range(4):
            kx = a + 0.15 + k * (w - 0.3) / 3
            blk.box((kx - 0.02, y0 - 0.04, 0.74), (kx + 0.02, y0, 0.78), 0.2)
        top = 0.88
        if kind == 0:   # four burners with cast-iron grates
            for (dx, dy) in ((0.25, 0.25), (0.65, 0.25), (0.25, 0.6), (0.65, 0.6)):
                cx, cy = a + dx * w / 0.9, y0 + dy
                gr.box((cx - 0.16, cy - 0.012, top), (cx + 0.16, cy + 0.012, top + 0.03), 0.3)
                gr.box((cx - 0.012, cy - 0.16, top), (cx + 0.012, cy + 0.16, top + 0.03), 0.3)
                C.disk("Kitchen_Burners", "grate", None, cx, cy, top + 0.002, 0.0, 0.06, seg=12)
        elif kind == 1:  # flat top
            blk.box((a + 0.05, y0 + 0.05, top), (a + w - 0.05, y1 - 0.12, top + 0.02), 0.5)
        else:            # fryer wells
            for dx in (0.22, 0.62):
                cx = a + dx * w / 0.9
                blk.box((cx - 0.15, y0 + 0.15, top - 0.005), (cx + 0.15, y0 + 0.6, top + 0.004), 0.3)
    # back splash + shelf over the line
    st.box((x0, y1 - 0.06, 0.88), (x1, y1, 1.4), 0.8)
    st.box((x0, y1 - 0.32, 1.45), (x1, y1, 1.48), 0.8)
    collide((x0, y0, 0), (x1, y1, 1.0), kind="prop")
    # hood
    hd = mb("Kitchen_Hood", "stainless", "A")
    hz0, hz1 = 2.15, 2.75
    hd.box((x0 - 0.1, y0 - 0.15, hz0), (x1 + 0.1, y1, hz0 + 0.06), 0.8)
    hd.box((x0 - 0.1, y0 - 0.15, hz0 + 0.06), (x1 + 0.1, y0 - 0.12, hz1), 0.8)
    hd.box((x0 - 0.1, y0 - 0.15, hz1), (x1 + 0.1, y1, hz1 + 0.02), 0.8)
    hd.box((x0 - 0.1, y0 - 0.12, hz0), (x0 - 0.07, y1, hz1), 0.8)
    hd.box((x1 + 0.07, y0 - 0.12, hz0), (x1 + 0.1, y1, hz1), 0.8)
    for i in range(int((x1 - x0) / 0.5)):
        a = x0 + 0.1 + i * 0.5
        gr.box((a, y0 + 0.1, hz0 - 0.002), (a + 0.4, y1 - 0.1, hz0), 0.3)
    hl = mb("Kitchen_HoodLights", "panel_light", None)
    for i in range(int((x1 - x0) / 1.2)):
        a = x0 + 0.35 + i * 1.2
        hl.box((a, y0 + 0.05, hz0 - 0.008), (a + 0.5, y0 + 0.2, hz0 - 0.002), 0.3)
        add_light("L_Hood", "AREA", (a + 0.25, y0 + 0.12, hz0 - 0.02), 22, NEUTRAL, size=0.5, size_y=0.15)
    # pots and pans on the burners
    for i, (dx, mid) in enumerate(((0.45, "pot_enamel_01"), (2.2, "brass_pan_01"), (3.05, "pot_enamel_01"),
                                   (5.0, "brass_pan_01"))):
        if x0 + dx < x1:
            place(mid, x0 + dx, y0 + 0.3, 0.91, rot=35 * i, solid=False, atlas=None, scale=1.3, name=mid)


def fluorescent(x, y, z, length=1.25, along="x", energy=55, color=None):
    hs = mb("Fluor_Housing", "stainless", None)
    lt = mb("Fluor_Tubes", "fluor", None)
    w = 0.22
    if along == "x":
        hs.box((x - length / 2, y - w / 2, z - 0.07), (x + length / 2, y + w / 2, z), 0.5)
        lt.box((x - length / 2 + 0.03, y - w / 2 + 0.03, z - 0.075), (x + length / 2 - 0.03, y + w / 2 - 0.03, z - 0.07),
               0.5)
        add_light("L_Fluor", "AREA", (x, y, z - 0.09), energy, color or NEUTRAL, size=length, size_y=w)
    else:
        hs.box((x - w / 2, y - length / 2, z - 0.07), (x + w / 2, y + length / 2, z), 0.5)
        lt.box((x - w / 2 + 0.03, y - length / 2 + 0.03, z - 0.075), (x + w / 2 - 0.03, y + length / 2 - 0.03, z - 0.07),
               0.5)
        add_light("L_Fluor", "AREA", (x, y, z - 0.09), energy, color or NEUTRAL, size=w, size_y=length)


def ceiling_panel(x, y, z, energy=28, color=None, sz=0.6):
    fr = mb("Panel_Frames", "stainless", None)
    pl = mb("Panel_Lights", "panel_light", None)
    s = sz / 2
    fr.box((x - s - 0.02, y - s - 0.02, z - 0.02), (x + s + 0.02, y + s + 0.02, z), 0.5)
    pl.box((x - s, y - s, z - 0.026), (x + s, y + s, z - 0.02), 0.5)
    add_light("L_Panel", "AREA", (x, y, z - 0.04), energy, color or WARM, size=sz)


def kitchen():
    C.set_zone("kitchen")
    wins = [(23.0, 24.4), (26.3, 27.7)]
    A.room("Kitchen", KX0, KX1, KY0, KY1, 0.0, KH, ("tiles", "kitchen_floor", 0.6, False), "paint_staff",
           {"*": [(0, 2.1, "subway", ("plain", 0.6)), (2.1, KH, "paint_staff", ("plain", 2.0))]},
           holes={"S": [(29.0, 30.6, 0, 2.3), (21.0, 22.2, 0, 2.2)], "W": [(D_KITCH[0], D_KITCH[1], 0, D_KITCH[2])],
                  "N": [(a, b, 2.25, 3.15) for (a, b) in wins]},
           skirting=("subway", 0.1, 0.012), ceil_tile=2.0)
    walk_flat(KX0, KX1, KY0, KY1, 0.0)
    ceiling(KX0, KX1, KY0, KY1, 0.0, KH)
    for i, (a, b) in enumerate(wins):
        A.window(f"Kitchen_Win{i}", "x", KY1, -1, a, b, 2.25, 3.15, depth=0.3, frame_mat="paint_dado",
                 reveal_mat="subway", nx=2, ny=1, sill_mat="stainless")
    # tile cap on the wainscot
    for side, hl in (("S", [(29.0, 30.6, 0, 2.3), (21.0, 22.2, 0, 2.2)]), ("W", [(D_KITCH[0], D_KITCH[1], 0, 2.3)]),
                     ("N", []), ("E", [])):
        A.dado("Kitchen", side, KX0, KX1, KY0, KY1, 2.06, "paint_dado", 0.05, 0.015, holes=hl)
    # cooking line (north wall), pass (centre), prep (east wall), dish (south-east), shelving (west)
    range_line(21.2, 30.2, KY1 - 0.85, KY1)
    steel_table(22.8, 30.0, 13.4, 14.4, key="Kitchen_Pass")
    ps = mb("Kitchen_PassShelf", "stainless", "A")
    for x in (22.9, 26.4, 29.9):
        ps.box((x - 0.02, 13.85, 0.9), (x + 0.02, 13.95, 1.55), 0.4)
    ps.box((22.8, 13.6, 1.55), (30.0, 14.2, 1.6), 0.8)
    hl = mb("Kitchen_HeatLamps", "shade", None)
    for i in range(6):
        x = 23.4 + i * 1.2
        hl.box((x - 0.2, 13.75, 1.535), (x + 0.2, 14.05, 1.55), 0.3)
    add_light("L_HeatLamps", "AREA", (26.4, 13.9, 1.52), 60, K(2400), size=7.0, size_y=0.3, rot=(0, 0, 0))
    ch = mb("Kitchen_China", "china", None)
    for i in range(7):
        x = 23.3 + i * 1.0
        C.lathe(ch, x, 13.75, 0.9, [(0.0, 0.004), (0.1, 0.004), (0.135, 0.016), (0.14, 0.02)], seg=18)
        C.lathe(ch, x, 13.75, 0.9, [(0.14, 0.02), (0.135, 0.018), (0.1, 0.008), (0.0, 0.008)], seg=18)
    tk = mb("Kitchen_Tickets", "paper", None)
    for i in range(9):
        x = 23.0 + i * 0.8
        tk.box((x, 14.18, 1.6), (x + 0.08, 14.19, 1.75), 0.2)
    # prep counters with sinks along the east wall
    steel_table(KX1 - 0.75, KX1, 10.6, 17.6, splash="+x", key="Kitchen_Prep")
    sk = mb("Kitchen_Sinks", "stainless", "A")
    for y in (11.6, 12.4):
        sk.box((KX1 - 0.6, y - 0.32, 0.72), (KX1 - 0.1, y + 0.32, 0.86), 0.6, skip=("+z",))
        sk.box((KX1 - 0.12, y - 0.02, 0.9), (KX1 - 0.08, y + 0.02, 1.25), 0.3)
        sk.box((KX1 - 0.35, y - 0.02, 1.21), (KX1 - 0.08, y + 0.02, 1.25), 0.3)
    bd = mb("Kitchen_Boards", "rosewood", None)
    for y in (14.0, 15.6):
        bd.box((KX1 - 0.6, y - 0.25, 0.9), (KX1 - 0.2, y + 0.25, 0.93), 0.4)
    place("pot_enamel_01", KX1 - 0.4, 16.8, 0.9, rot=10, solid=False, atlas=None, scale=1.2, name="pot_enamel_01")
    # dish station by the dining doors
    steel_table(31.0, 32.9, KY0, KY0 + 0.75, splash="-y", key="Kitchen_Dish")
    rk = mb("Kitchen_DishRack", "stainless", None)
    for i in range(6):
        rk.box((31.15 + i * 0.28, KY0 + 0.05, 0.9), (31.17 + i * 0.28, KY0 + 0.65, 1.15), 0.3)
    # steel shelving on the west wall with pots, crates and stock
    for (y, rot) in ((14.4, 90), (16.9, 90)):
        place("steel_frame_shelves_03", KX0 + 0.38, y, 0, rot=rot, name="steel_frame_shelves_03", kind="solid")
        for k, zz in enumerate((0.37, 1.04, 1.69)):
            place("plastic_crate_01", KX0 + 0.38, y - 0.7 + 0.35 * k, zz, rot=90 * k, solid=False, atlas=None,
                  name="plastic_crate_01")
            place("pot_enamel_01", KX0 + 0.38, y + 0.5 - 0.2 * k, zz, solid=False, atlas=None, scale=1.4,
                  name="pot_enamel_01")
    place("metal_stool_02", 31.6, 15.5, 0, rot=20, name="metal_stool_02")
    place("industrial_storage_cart", 24.0, 11.0, 0, rot=0, scale=0.9, name="industrial_storage_cart")
    # cold room door (locked) in the south wall
    A.door("coldroom", ["kitchen", "kitchen"], "x", KY0 - 0.3, KY0, 21.0, 22.2, 0.0, 2.2, "kitchen", swing=-1,
           leaf_mat="stainless", frame_mat="stainless", reveal_mat="subway", locked=True, label="Cold room",
           panels=False, threshold="stainless")
    C.text_mesh("Sign_ColdRoom", "COLD ROOM", 0.08, (21.6, KY0 + 0.03, 2.3), rot_z=math.pi, mat="black_lacquer",
                extrude=0.004)
    # lighting
    for x in (22.0, 25.0, 28.0, 31.0):
        for y in (11.0, 14.0, 16.4):
            fluorescent(x, y, KH, energy=32)
    # NPCs
    npc("chef_line", "chef", "idle", 24.6, KY1 - 1.35, 0.0, 0,
        behavior=route([rp(22.6, KY1 - 1.35, wait=(6, 12), anims=["idle", "idle_b"], face=0),
                        rp(27.2, KY1 - 1.35, wait=(6, 12), anims=["idle_b", "wait"], face=0)], walk="walk_slow"))
    npc("chef_prep", "chef", "idle_b", 32.25, 13.0, 0.0, -90,
        behavior=idle(["idle_b", "idle", "wait", "idle_look"], hold=(6, 12)))
    npc("chef_cold", "chef", "walk", 21.3, 12.4, 0.0, 90,
        behavior=route([rp(21.3, 12.4, wait=(5, 9), anims=["idle", "documents"], face=90),
                        rp(21.3, 16.9, wait=(5, 9), anims=["idle_b"], face=90)], walk="walk_slow"))
    npc("chef_pass", "chef", "wait", 27.6, 14.85, 0.0, 180)
    npc("waiter_pass", "waiter", "idle", 28.6, 12.8, 0.0, 0)


# ------------------------------------------------------------------------------ staff areas
def office():
    x0, x1 = OFF
    wins = [(-4.4, -3.0), (-1.4, 0.0)]
    A.room("Office", x0, x1, RY0, RY1, 0.0, CH, ("plain", "carpet_office", 2.0), "ceiling",
           {"*": [(0, 1.0, "walnut", ("panel", 0.9, 1.0, 2.4, False)), (1.0, CH, "plaster", ("plain", 2.0))]},
           holes={"S": [(D_OFFICE[0], D_OFFICE[1], 0, D_OFFICE[2])], "N": [(a, b, 0.95, 2.45) for (a, b) in wins]},
           skirting=("black", 0.1, 0.012), cornice=("ceiling", 0.1, 0.08))
    walk_flat(x0, x1, RY0, RY1, 0.0)
    ceiling(x0, x1, RY0, RY1, 0.0, CH)
    for i, (a, b) in enumerate(wins):
        A.window(f"Office_Win{i}", "x", RY1, -1, a, b, 0.95, 2.45, depth=0.3, nx=2, ny=1,
                 curtain=("linen", None), cw=0.3)
    place("metal_office_desk", -3.2, 15.2, 0, rot=180, name="metal_office_desk")
    place("metal_office_desk", -0.3, 15.2, 0, rot=180, name="metal_office_desk")
    place("GreenChair_01", -3.2, 15.95, 0, rot=180, name="GreenChair_01")
    place("GreenChair_01", -0.3, 15.95, 0, rot=200, name="GreenChair_01")
    place("desk_lamp_arm_01", -4.0, 15.1, 0.79, rot=200, solid=False, atlas=None, name="desk_lamp_arm_01")
    place("desk_lamp_arm_01", 0.5, 15.1, 0.79, rot=160, solid=False, atlas=None, name="desk_lamp_arm_01")
    place("clipboard", -3.2, 15.2, 0.79, rot=185, solid=False, atlas=None, name="clipboard")
    place("binder_notebook", -0.5, 15.1, 0.79, rot=170, solid=False, atlas=None, name="binder_notebook")
    place("stationery_supplies", 0.2, 15.35, 0.88, rot=180, solid=False, atlas=None, name="stationery_supplies")
    place("potted_plant_04", -2.4, 14.95, 0.79, solid=False, atlas=None, scale=1.2, name="potted_plant_04")
    place("drawer_cabinet", x0 + 0.27, 14.0, 0, rot=-90, name="drawer_cabinet")
    place("drawer_cabinet", x0 + 0.27, 15.3, 0, rot=-90, name="drawer_cabinet")
    place("wall_clock", -2.2, RY0 + 0.01, 2.4, rot=180, solid=False, atlas=None, scale=1.3, name="wall_clock")
    # key board on the east wall: walnut board with brass hooks and keys
    kb = mb("Office_KeyBoard", "walnut", "A")
    kb.box((x1 - 0.04, 14.0, 1.2), (x1, 15.6, 2.1), 0.6)
    ky = mb("Office_Keys", "brass", None)
    for i in range(8):
        for j in range(4):
            y = 14.12 + i * 0.19
            z = 1.95 - j * 0.22
            ky.box((x1 - 0.07, y - 0.006, z - 0.006), (x1 - 0.04, y + 0.006, z + 0.006), 0.2)
            if C.hash01("key", i, j) > 0.25:
                ky.box((x1 - 0.065, y - 0.012, z - 0.1), (x1 - 0.058, y + 0.012, z - 0.012), 0.2)
                mb("Office_KeyTags", "red_paint", None).box((x1 - 0.066, y - 0.018, z - 0.15), (x1 - 0.058, y + 0.018, z - 0.1), 0.2)
    # safe in the corner
    sf = mb("Office_Safe", "grate", "A")
    sf.box((x1 - 0.75, RY1 - 0.65, 0), (x1 - 0.05, RY1 - 0.05, 0.95), 0.6)
    mb("Office_SafeDial", "brass", None).box((x1 - 0.48, RY1 - 0.68, 0.55), (x1 - 0.32, RY1 - 0.65, 0.71), 0.2)
    collide((x1 - 0.75, RY1 - 0.65, 0), (x1 - 0.05, RY1 - 0.05, 0.95), kind="prop")
    cb = mb("Office_Cork", "cork", None)
    cb.box((x0 + 0.01, 16.4, 1.3), (x0 + 0.03, 17.8, 2.1), 0.5)
    pp = mb("Office_Notes", "paper", None)
    for i in range(7):
        y = 16.55 + (i % 4) * 0.3
        z = 1.45 + (i // 4) * 0.35 + C.hash01("note", i) * 0.1
        pp.box((x0 + 0.03, y, z), (x0 + 0.035, y + 0.2, z + 0.27), 0.3)
    for (x, y) in ((-3.6, 14.2), (-0.4, 14.2), (-3.6, 17.2), (-0.4, 17.2)):
        ceiling_panel(x, y, CH, energy=24)


def security():
    x0, x1 = SEC
    A.room("Security", x0, x1, RY0, RY1, 0.0, CH, ("plain", "carpet_office", 2.0), "paint_staff",
           {"*": [(0, 1.1, "paint_dado", ("plain", 2.0)), (1.1, CH, "paint_staff", ("plain", 2.0))]},
           holes={"S": [(D_SEC[0], D_SEC[1], 0, D_SEC[2])]}, skirting=("rubber", 0.1, 0.01))
    walk_flat(x0, x1, RY0, RY1, 0.0)
    ceiling(x0, x1, RY0, RY1, 0.0, CH)
    # monitor console along the north wall
    dk = mb("Security_Desk", "walnut", "A")
    dk.box((x0 + 0.3, RY1 - 0.8, 0), (x1 - 0.3, RY1 - 0.05, 0.74), 0.6)
    dk.box((x0 + 0.25, RY1 - 0.85, 0.74), (x1 - 0.25, RY1 - 0.05, 0.78), 0.6, mat=MAT["black_lacquer"])
    collide((x0 + 0.25, RY1 - 0.85, 0), (x1 - 0.25, RY1 - 0.05, 0.78), kind="prop")
    fr = mb("Security_MonitorFrames", "black_lacquer", None)
    views = [((0.0, -9.0, 2.6), (0.0, 5.0, 1.0)), ((12.5, -6.0, 3.0), (-6.0, 6.0, 1.0)),
             ((-12.0, 9.0, 5.8), (2.0, -4.0, 1.5)), ((20.5, -9.0, 3.0), (30.0, 4.0, 0.5)),
             ((-15.0, -0.8, 3.0), (-23.0, 8.0, 0.8)), ((8.0, 10.6, 2.6), (-4.0, 11.6, 0.8))]
    mw, mh = 0.62, 0.38
    k = 0
    for row in range(2):
        for col in range(3):
            cx = (x0 + x1) / 2 + (col - 1) * 0.72
            cz = 1.25 + row * 0.47
            fr.box((cx - mw / 2 - 0.025, RY1 - 0.12, cz - mh / 2 - 0.025), (cx + mw / 2 + 0.025, RY1 - 0.04, cz + mh / 2 + 0.025), 0.3)
            path = os.path.join(C.TEXC, f"cctv_{k}.png")
            if not os.path.exists(path):
                subprocess.run(["convert", "-size", "320x192", "xc:#1a2024", path], check=True)
            img = C.load_img(path)
            mat = C.make_mat(f"M_CCTV_{k}", color=path, emission=path, emission_strength=1.6, rough_v=0.15)
            sc = mb(f"Security_Screen_{k}", mat, None)
            sc.quad((0, RY1 - 0.121, 0), NX, Z, -(cx + mw / 2), -(cx - mw / 2), cz - mh / 2, cz + mh / 2,
                    uvfun=lambda p, uu, vv, cx=cx, cz=cz: ((p.x - (cx - mw / 2)) / mw, (p.z - (cz - mh / 2)) / mh))
            CCTV.append((img, path, views[k]))
            k += 1
    kb = mb("Security_Keyboard", "black_lacquer", None)
    kb.box((4.1, RY1 - 0.55, 0.78), (4.55, RY1 - 0.4, 0.8), 0.3)
    place("GreenChair_01", 4.4, RY1 - 1.25, 0, rot=180, name="GreenChair_01")
    place("desk_lamp_arm_01", x0 + 0.5, RY1 - 0.4, 0.78, rot=200, solid=False, atlas=None, name="desk_lamp_arm_01")
    place("binder_notebook", 5.6, RY1 - 0.5, 0.78, rot=10, solid=False, atlas=None, name="binder_notebook")
    # lockers on the west wall
    lk = mb("Security_Lockers", "locker", "A")
    vents = mb("Security_LockerVents", "grate", None)
    for i in range(5):
        y = 13.0 + i * 0.42
        lk.box((x0, y, 0.1), (x0 + 0.5, y + 0.4, 1.95), 0.6)
        for v in range(4):
            vents.box((x0 + 0.5, y + 0.12, 1.65 + v * 0.05), (x0 + 0.505, y + 0.28, 1.67 + v * 0.05), 0.3)
        mb("Security_LockerHandles", "stainless", None).box((x0 + 0.5, y + 0.33, 1.0), (x0 + 0.52, y + 0.35, 1.15), 0.2)
    mb("Security_LockerBase", "rubber", "A").box((x0, 13.0, 0), (x0 + 0.48, 15.1, 0.1), 0.6, skip=("-z",))
    collide((x0, 13.0, 0), (x0 + 0.52, 15.1, 1.95))
    # gun-metal cabinet + radio charger on the east wall
    place("drawer_cabinet", x1 - 0.27, 13.5, 0, rot=90, name="drawer_cabinet")
    fluorescent((x0 + x1) / 2, 14.2, CH, along="x", energy=45)
    fluorescent((x0 + x1) / 2, 16.6, CH, along="x", energy=35)
    npc("guard_cctv", "guard_female", "sit_table", 4.4, RY1 - 1.3, 0.0, 0)


def store_door():
    A.door("store", ["service", "service"], "x", CY1, RY0, D_STORE[0], D_STORE[1], 0.0, D_STORE[2], "service",
           swing=1, leaf_mat="paint_dado", frame_mat="stainless", reveal_mat="paint_staff", locked=True,
           label="Store", panels=True, threshold="terrazzo")
    C.text_mesh("Sign_Store", "STORE", 0.09, ((D_STORE[0] + D_STORE[1]) / 2, CY1 - 0.005, 2.35), mat="black_lacquer",
                extrude=0.004)


def stairwell():
    x0, x1 = STW
    H2 = 7.2
    A.room("Stair", x0, x1, RY0, RY1, 0.0, H2, None, "paint_staff",
           {"*": [(0, H2, "paint_staff", ("plain", 2.0))]},
           holes={"S": [(D_STAIR[0], D_STAIR[1], 0, D_STAIR[2]), (FL2[0], FL2[1], F1, F1 + 2.2)],
                  "N": [(8.2, 9.4, 3.0, 5.6)]},
           col_holes={"S": [(D_STAIR[0], D_STAIR[1], 0, D_STAIR[2]), (FL2[0], FL2[1], F1, F1 + 2.2)]})
    # painted dado bands at both levels
    A.dado("Stair", "W", x0, x1, RY0, RY1, 1.0, "paint_dado", 0.04, 0.012)
    A.dado("Stair", "E", x0, x1, RY0, RY1, 1.0, "paint_dado", 0.04, 0.012)
    A.window("Stair_Win", "x", RY1, -1, 8.2, 9.4, 3.0, 5.6, depth=0.3, frame_mat="paint_dado", reveal_mat="paint_staff",
             nx=1, ny=2, sill_mat="terrazzo")
    tz = mb("Stair_Terrazzo", "terrazzo", "A")
    # ground landing and floor-1 platform (with soffit), mid landing
    tz.quad((0, 0, 0), X, Y, x0, x1, RY0, STEP_Y0, 1.5)
    tz.box((x0, RY0, F1 - 0.2), (x1, STEP_Y0, F1), 1.5)
    tz.box((x0, STEP_Y1, 2.0 - 0.2), (x1, RY1, 2.0), 1.5)
    walk_flat(x0, x1, RY0, STEP_Y0, 0.0)
    walk_flat(x0, x1, RY0, STEP_Y0, F1)
    walk_flat(x0, x1, STEP_Y1, RY1, 2.0)
    walk_ramp_y(FL1[0], FL1[1], STEP_Y0, STEP_Y1, 0.0, 2.0)
    walk_ramp_y(FL2[0], FL2[1], STEP_Y0, STEP_Y1, F1, 2.0)
    # steps (12 per flight) with rubber nosings, and sloped soffits
    n = 12
    run = (STEP_Y1 - STEP_Y0) / n
    rise = 2.0 / n
    nos = mb("Stair_Nosing", "rubber", None)
    for i in range(n):
        ya, yb = STEP_Y0 + i * run, STEP_Y0 + (i + 1) * run
        z = (i + 1) * rise
        tz.box((FL1[0], ya, z - rise), (FL1[1], yb, z), 0.8, skip=("-z", "-x", "+x") if i else ("-z",))
        nos.box((FL1[0], ya - 0.01, z - 0.02), (FL1[1], ya + 0.04, z + 0.002), 0.3)
        z2 = F1 - i * rise
        tz.box((FL2[0], ya, z2 - rise), (FL2[1], yb, z2), 0.8, skip=("-z",))
        nos.box((FL2[0], yb - 0.04, z2 - 0.02), (FL2[1], yb + 0.01, z2 + 0.002), 0.3)
    # stringers / soffit faces (flight 2 has open space beneath it closed by the spine wall)
    sf = mb("Stair_Soffit", "paint_staff", "A")
    sf.poly([(FL2[1], STEP_Y0, F1 - rise - 0.15), (FL2[0], STEP_Y0, F1 - rise - 0.15),
             (FL2[0], STEP_Y1, 2.0 - 0.2), (FL2[1], STEP_Y1, 2.0 - 0.2)],
            [(0, 0), (1.4, 0), (1.4, 3.3), (0, 3.3)])
    # spine wall between the flights (full height), and the wall closing the space under flight 2
    sp = mb("Stair_Spine", "paint_staff", "A")
    sp.box((FL1[1], STEP_Y0, 0), (FL2[0], STEP_Y1, H2 - 0.01), 2.0, skip=("+z",))
    sp.box((FL2[0], STEP_Y0 - 0.02, 0), (FL2[1], STEP_Y0, F1 - 0.2), 2.0)
    collide((FL1[1], STEP_Y0, 0), (FL2[0], STEP_Y1, H2))
    collide((FL2[0], STEP_Y0, 0), (FL2[1], STEP_Y1, 2.0))            # under flight 2
    collide((FL1[0], STEP_Y1, -0.5), (FL2[1], RY1, 1.95 - 0.42))   # under the mid landing (feet clear)
    # balustrade on the floor-1 platform over flight 1 + handrails
    rl = mb("Stair_Rails", "stainless", None)
    rl.box((FL1[0], STEP_Y0 - 0.03, F1), (FL1[1], STEP_Y0 + 0.03, F1 + 1.0), 0.5)
    collide((FL1[0], STEP_Y0 - 0.03, F1), (FL1[1], STEP_Y0 + 0.05, F1 + 1.1))
    for (xa, z0, z1) in ((x0 + 0.05, 0.9, 2.9), (x1 - 0.09, F1 + 0.9, 2.9)):
        ya, yb = STEP_Y0, STEP_Y1
        rl.poly([(xa, ya, z0), (xa, yb, z1), (xa, yb, z1 + 0.05), (xa, ya, z0 + 0.05)],
                [(0, 0), (3, 0), (3, 0.1), (0, 0.1)])
        rl.poly([(xa + 0.04, ya, z0 + 0.05), (xa + 0.04, yb, z1 + 0.05), (xa + 0.04, yb, z1), (xa + 0.04, ya, z0)],
                [(0, 0), (3, 0), (3, 0.1), (0, 0.1)])
    for z in (0.0, F1):
        C.text_mesh(f"Sign_Level_{int(z)}", "G" if z == 0 else "1", 0.25, (x0 + 0.02, 12.7, z + 2.1),
                    rot_z=-math.pi / 2 + math.pi, mat="paint_dado", extrude=0.004)
    fluorescent((x0 + x1) / 2, 17.5, H2, along="x", energy=50)
    fluorescent((x0 + x1) / 2, 12.7, F1 - 0.2, along="x", energy=30)
    fluorescent((x0 + x1) / 2, 12.7, H2, along="x", energy=30)
    ceiling(x0, x1, RY0, STEP_Y0, 0.0, F1 - 0.25)
    ceiling(x0, x1, RY0, RY1, 2.0, H2 - 0.1)
    ceiling(x0, x1, STEP_Y0, RY1, 0.0, H2 - 0.1)


def corridor():
    A.room("Corridor", CX0, CX1, CY0, CY1, 0.0, CH, ("tiles", "terrazzo", 1.2, False), "paint_staff",
           {"*": [(0, 1.1, "paint_dado", ("plain", 2.0)), (1.1, CH, "paint_staff", ("plain", 2.0))]},
           holes={"S": [(DOOR_STAFF[0], DOOR_STAFF[1], 0, DOOR_STAFF[2]), (DOOR_RECEP[0], DOOR_RECEP[1], 0, DOOR_RECEP[2])],
                  "N": [(d[0], d[1], 0, d[2]) for d in (D_OFFICE, D_SEC, D_STAIR, D_STORE)],
                  "E": [(D_KITCH[0], D_KITCH[1], 0, D_KITCH[2])]},
           skirting=("rubber", 0.1, 0.01))
    for side, hl in (("S", [(DOOR_STAFF[0], DOOR_STAFF[1], 0, 2.3), (DOOR_RECEP[0], DOOR_RECEP[1], 0, 2.4)]),
                     ("N", [(d[0], d[1], 0, d[2]) for d in (D_OFFICE, D_SEC, D_STAIR, D_STORE)]),
                     ("E", [(D_KITCH[0], D_KITCH[1], 0, 2.3)]), ("W", [])):
        A.dado("Corridor", side, CX0, CX1, CY0, CY1, 1.08, "stainless", 0.04, 0.01, holes=hl)
        A.dado("Corridor", side, CX0, CX1, CY0, CY1, 0.85, "rosewood", 0.14, 0.03, holes=hl)   # trolley guard
    walk_flat(CX0, CX1, CY0, CY1, 0.0)
    ceiling(CX0, CX1, CY0, CY1, 0.0, CH)
    for x in [-4.4 + i * 2.6 for i in range(10)]:
        fluorescent(x, (CY0 + CY1) / 2, CH, along="x", energy=30, color=K(3600))
    # doors off the corridor
    A.door("office", ["service", "service"], "x", CY1, RY0, D_OFFICE[0], D_OFFICE[1], 0.0, D_OFFICE[2], "service",
           swing=1, leaf_mat="walnut", frame_mat="walnut", reveal_mat="paint_staff", label="Back office",
           threshold="terrazzo")
    A.door("security", ["service", "service"], "x", CY1, RY0, D_SEC[0], D_SEC[1], 0.0, D_SEC[2], "service",
           swing=1, leaf_mat="paint_dado", frame_mat="stainless", reveal_mat="paint_staff", label="Security",
           threshold="terrazzo")
    A.door("stair_g", ["service", "service"], "x", CY1, RY0, D_STAIR[0], D_STAIR[1], 0.0, D_STAIR[2], "service",
           swing=1, leaf_mat="paint_dado", frame_mat="stainless", reveal_mat="paint_staff", label="Stairs",
           threshold="terrazzo")
    A.door("kitchen_w", ["service", "kitchen"], "y", CX1, KX0, D_KITCH[0], D_KITCH[1], 0.0, D_KITCH[2], "service",
           swing=1, double=True, double_acting=True, leaf_mat="stainless", frame_mat="stainless", reveal_mat="paint_staff", label="Kitchen",
           panels=False, threshold="terrazzo")
    store_door()
    for (txt, x) in (("SECURITY", (D_SEC[0] + D_SEC[1]) / 2), ("STAIRS", (D_STAIR[0] + D_STAIR[1]) / 2),
                     ("OFFICE", (D_OFFICE[0] + D_OFFICE[1]) / 2)):
        C.text_mesh(f"Sign_{txt}", txt, 0.09, (x, CY1 - 0.005, 2.35), mat="black_lacquer", extrude=0.004)
    C.text_mesh("Sign_Kitchen", "KITCHEN", 0.09, (CX1 - 0.005, (D_KITCH[0] + D_KITCH[1]) / 2, 2.45), rot_z=-math.pi / 2,
                mat="black_lacquer", extrude=0.004)
    # notice board, fire extinguisher, linen trolley, crates
    cb = mb("Corridor_Cork", "cork", None)
    cb.box((CX0 + 0.01, 10.6, 1.25), (CX0 + 0.03, 11.8, 2.0), 0.5)
    pp = mb("Corridor_Notes", "paper", None)
    for i in range(5):
        y = 10.7 + (i % 3) * 0.35
        z = 1.35 + (i // 3) * 0.32
        pp.box((CX0 + 0.03, y, z), (CX0 + 0.035, y + 0.21, z + 0.28), 0.3)
    fe = mb("Corridor_Extinguisher", "red_paint", None)
    C.lathe(fe, 10.9, CY1 - 0.12, 0.35, [(0.0, 0.0), (0.075, 0.0), (0.075, 0.5), (0.04, 0.58), (0.02, 0.62)], seg=14)
    place("industrial_storage_cart", 15.6, 11.55, 0, rot=0, scale=0.85, name="industrial_storage_cart")
    place("plastic_crate_01", 18.9, 10.6, 0, rot=10, name="plastic_crate_01")
    place("plastic_crate_01", 18.9, 10.6, 0.26, rot=80, solid=False, atlas=None, name="plastic_crate_01")
    npc("guard_corridor", "guard", "walk_slow", 2.2, 10.8, 0.0, -90,
        behavior=route([rp(-4.6, 10.8, wait=(4, 8), anims=["idle_look", "idle"], face=90),
                        rp(17.3, 10.8, wait=(4, 8), anims=["idle_look", "idle_look_b"], face=-90)],
                       walk="walk_slow", start=1))
    npc("housekeeper_g", "housekeeper", "wait", 16.9, 11.5, 0.0, 90)
    npc("guard_sec", "guard", "idle_look", 5.6, 15.2, 0.0, 0,
        behavior=idle(["idle_look", "wait", "idle", "documents"], hold=(6, 12)))
    npc("clerk_office", "receptionist", "documents", -4.9, 14.4, 0.0, 90)


def build():
    C.set_zone("service")
    corridor()
    office()
    security()
    stairwell()
    C.set_zone("kitchen")
    kitchen()
    C.set_zone("service")


def after_bake(scene, args):
    """Render the CCTV feeds (low-res Cycles stills of real hotel views) shown on the security monitors."""
    if not CCTV:
        return
    cam_d = bpy.data.cameras.new("CCTVCam")
    cam_d.lens = 14
    cam = bpy.data.objects.new("CCTVCam", cam_d)
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.resolution_x, scene.render.resolution_y = 320, 192
    scene.cycles.samples = 16
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"
    from mathutils import Vector
    for img, path, (loc, tgt) in CCTV:
        cam.location = loc
        cam.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        # desaturate + scanline tint like an old CCTV feed
        subprocess.run(["convert", path, "-modulate", "100,25", "-fill", "#9fc4b8", "-tint", "60", path], check=True)
        img.reload()
    bpy.data.objects.remove(cam)


SHOTS = {
    "svc_corridor_w": ((18.8, 11.2, 1.6), (-5.0, 11.2, 1.3)),
    "svc_corridor_e": ((-4.8, 11.2, 1.6), (19.0, 11.2, 1.3)),
    "svc_office": ((1.2, 12.8, 1.6), (-5.0, 17.5, 1.0)),
    "svc_security": ((6.5, 12.7, 1.6), (2.5, 18.5, 1.2)),
    "svc_stair": ((8.0, 12.6, 1.6), (8.0, 17.0, 2.6)),
    "kit_from_door": ((20.3, 11.2, 1.6), (31.0, 17.5, 1.2)),
    "kit_line": ((32.0, 10.2, 1.7), (22.0, 17.8, 1.2)),
}
