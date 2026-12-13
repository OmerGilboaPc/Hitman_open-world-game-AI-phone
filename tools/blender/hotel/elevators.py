"""
Three through-cars between the Grand Lobby (ground, doors on the west side) and the first-floor
elevator hall (z = 4.0, doors on the east side).

Shafts: x[14.3, 16.45], car centres y = -5.0, -1.5, 2.0 (interior 1.6 m wide, 2.6 m high).
Each car is one dynamic object (origin at its floor centre); the runtime moves it between the
floors behind closed landing doors (see src/world/Elevators.ts). Cars are baked at the ground
floor, lit by their own ceiling light only, so the bake is valid at either floor.
"""
import math

from . import common as C
from .common import MAT, X, Y, Z, NX, NY, mb, dyn, collide, add_light, K, walk_flat, ceiling, portal
from . import arch as A

SX0, SX1 = 14.3, 16.45
ELEV_Y = [-5.0, -1.5, 2.0]
HW = 0.8          # half interior width
CH = 2.6
FLOORS = [0.0, 4.0]
HALL_X = 16.8     # first-floor hall wall (west face)

C.zone("elevators", "Elevator", [(SX0, ELEV_Y[0] - HW, 0, SX1, ELEV_Y[-1] + HW, 7.0)],
       probe=(15.4, -1.5, 1.3), probe_box=(SX0, -1.5 - HW, 0, SX1, -1.5 + HW, CH), probe_res=256)


def car(i, y):
    cx = (SX0 + SX1) / 2
    org = (cx, y, 0.0)
    key = f"Car__elev{i}"
    b = dyn(key, "walnut", "A", origin=org)
    y0, y1 = y - HW, y + HW
    # floor (marble) and ceiling
    b.quad((0, 0, 0.0), X, Y, SX0, SX1, y0, y1, 1.2, mat=MAT["floor"])
    b.quad((0, 0, CH), Y, X, y0, y1, SX0, SX1, 1.5, mat=MAT["ceiling"])
    # side walls: walnut panels framed in brass, mirror panel on the south wall
    for (yy, U, ns) in ((y0, X, 1), (y1, NX, -1)):
        u0, u1 = (SX0, SX1) if ns > 0 else (-SX1, -SX0)
        b.quad((0, yy, 0), U, Z, u0, u1, 0.0, CH, 1.2)
    for (yy, s) in ((y0 + 0.004, 1), (y1 - 0.004, -1)):
        fa, fb = sorted((yy, yy + s * 0.02))
        for x in (SX0 + 0.05, SX1 - 0.09):
            b.box((x, fa, 0.08), (x + 0.04, fb, CH - 0.08), 0.4, mat=MAT["brass"])
        b.box((SX0 + 0.05, fa, 0.08), (SX1 - 0.05, fb, 0.12), 0.4, mat=MAT["brass"])
        b.box((SX0 + 0.05, fa, CH - 0.12), (SX1 - 0.05, fb, CH - 0.08), 0.4, mat=MAT["brass"])
        # handrail
        ra, rb = sorted((yy + s * 0.05, yy + s * 0.09))
        b.box((SX0 + 0.25, ra, 0.9), (SX1 - 0.25, rb, 0.94), 0.3, mat=MAT["brass"])
        for x in (SX0 + 0.3, SX1 - 0.32):
            b.box((x, fa, 0.9), (x + 0.02, rb, 0.92), 0.3, mat=MAT["brass"])
    fa = y0 + 0.024
    b.quad((0, fa, 0), X, Z, SX0 + 0.35, SX1 - 0.35, 0.95, 2.2, 1.0, mat=MAT["mirror"])
    # skirting
    b.box((SX0, y0, 0), (SX1, y0 + 0.03, 0.1), 0.5, mat=MAT["black"])
    b.box((SX0, y1 - 0.03, 0), (SX1, y1, 0.1), 0.5, mat=MAT["black"])
    # ceiling light panel
    b.box((cx - 0.55, y - 0.45, CH - 0.02), (cx + 0.55, y + 0.45, CH), 0.4, mat=MAT["brass"])
    b.box((cx - 0.5, y - 0.4, CH - 0.026), (cx + 0.5, y + 0.4, CH - 0.02), 0.4, mat=MAT["panel_light"])
    # button panels next to both openings (north wall)
    for (x, s) in ((SX0 + 0.18, 1), (SX1 - 0.3, 1)):
        b.box((x, y1 - 0.03, 1.0), (x + 0.12, y1 - 0.01, 1.45), 0.3, mat=MAT["brass"])
        for k in range(2):
            b.box((x + 0.04, y1 - 0.036, 1.12 + k * 0.12), (x + 0.08, y1 - 0.03, 1.16 + k * 0.12), 0.3,
                  mat=MAT["button"])
    add_light(f"L_Car_{i}", "AREA", (cx, y, CH - 0.05), 45, K(3000), size=1.0, size_y=0.8, rot=(math.pi, 0, 0))
    return b


def hall_doors(i, y):
    """First-floor landing: black marble portal and brass trim on the hall side, sliding bronze leaves."""
    C.set_zone("upper")
    ya, yb = y - 0.65, y + 0.65
    z = FLOORS[1]
    po = mb("Elevator_Portal1", "black", "A")
    xh = HALL_X
    po.box((xh, ya - 0.28, z), (xh + 0.04, ya, z + 2.83), 1.0)
    po.box((xh, yb, z), (xh + 0.04, yb + 0.28, z + 2.83), 1.0)
    po.box((xh, ya - 0.28, z + 2.55), (xh + 0.04, yb + 0.28, z + 2.83), 1.0)
    br = mb("Elevator_Brass1", "brass", None)
    br.box((xh, ya - 0.3, z + 2.83), (xh + 0.05, yb + 0.3, z + 2.87), 0.5)
    br.box((xh, ya - 0.58, z + 1.0), (xh + 0.03, ya - 0.45, z + 1.28), 0.3)
    mb("Elevator_Buttons1", "button", None).box((xh + 0.03, ya - 0.533, z + 1.083), (xh + 0.036, ya - 0.497, z + 1.117), 0.3)
    mb("Elevator_Buttons1", "button", None).box((xh + 0.03, ya - 0.533, z + 1.163), (xh + 0.036, ya - 0.497, z + 1.197), 0.3)
    C.text_mesh(f"Sign_Elev1_{i}", "1", 0.13, (xh + 0.045, y, z + 2.63), rot_z=math.pi / 2, mat="button", extrude=0.002)
    # reveal through the wall gap (SX1 .. HALL_X)
    A.reveal("Elevator_Reveal1", "black", "y", SX1, xh, ya, yb, z, z + 2.55)
    xl0, xl1 = SX1 + 0.05, SX1 + 0.09
    dl = dyn(f"Door__elev{i}u__L", "steel", "A", origin=((xl0 + xl1) / 2, y, z), zone_id="upper")
    dl.box((xl0, ya + 0.02, z), (xl1, y - 0.003, z + 2.53), 1.0)
    dr = dyn(f"Door__elev{i}u__R", "steel", "A", origin=((xl0 + xl1) / 2, y, z), zone_id="upper")
    dr.box((xl0, y + 0.003, z), (xl1, yb - 0.02, z + 2.53), 1.0)
    # jambs + door collider
    collide((SX1 - 0.05, ya - 0.3, z), (xh + 0.1, ya + 0.02, z + 3))
    collide((SX1 - 0.05, yb - 0.02, z), (xh + 0.1, yb + 0.3, z + 3))
    col = collide((SX1, ya, z), (SX1 + 0.15, yb, z + 2.55), kind="door")
    C.DOORS.append({"id": f"elev{i}u", "zones": ["upper", "elevators"], "kind": "slide", "label": "Elevator",
                    "auto": False,
                    "leaves": [{"node": dl.name, "slide": [0, 0, 0.61]}, {"node": dr.name, "slide": [0, 0, -0.61]}],
                    "center": C.g((xh - 0.1, y, z)), "radius": 1.6, "collider": col})
    portal("upper", "elevators", (SX1 - 0.05, ya, z), (xh + 0.1, yb, z + 2.55), door=f"elev{i}u")
    walk_flat(SX1 - 0.02, xh + 0.05, ya, yb, z)
    C.set_zone("elevators")


def build():
    C.set_zone("elevators")
    for i, y in enumerate(ELEV_Y):
        b = car(i, y)
        for z in FLOORS:
            walk_flat(SX0 - 0.02, SX1 + 0.02, y - HW, y + HW, z)
            ceiling(SX0, SX1, y - HW, y + HW, z, z + CH)
            collide((SX0 - 0.1, y - HW - 0.15, z), (SX1 + 0.1, y - HW, z + 3.2))
            collide((SX0 - 0.1, y + HW, z), (SX1 + 0.1, y + HW + 0.15, z + 3.2))
        # shaft walls behind the car's unused opening at each floor (never seen except from inside)
        sh = mb("Shaft_Walls", "grate", None)
        sh.quad((SX1 + 0.12, 0, 0), NY, Z, -(y + HW), -(y - HW), FLOORS[0] - 0.05, FLOORS[0] + CH + 0.1)
        sh.quad((SX0 - 0.02, 0, 0), Y, Z, y - HW, y + HW, FLOORS[1] - 0.05, FLOORS[1] + CH + 0.1)
        collide((SX1 + 0.12, y - HW, FLOORS[0]), (SX1 + 0.3, y + HW, FLOORS[0] + 3.0))
        collide((SX0 - 0.2, y - HW, FLOORS[1]), (SX0 - 0.02, y + HW, FLOORS[1] + 3.0))
        hall_doors(i, y)
        C.ELEVATORS.append({
            "id": f"elev{i}", "car": b.name,
            "floors": [{"y": FLOORS[0], "door": f"elev{i}g", "label": "Lobby"},
                       {"y": FLOORS[1], "door": f"elev{i}u", "label": "First floor"}],
            "box": {"min": [SX0, 0.0, round(-(y + HW), 3)], "max": [SX1, CH, round(-(y - HW), 3)]},
            "start": 0 if i != 1 else 1,
        })


SHOTS = {
    "elev_lobby": ((12.2, -1.5, 1.6), (16.4, -1.5, 1.2)),
    "elev_inside": ((14.5, 2.0, 1.6), (16.4, 2.6, 1.2)),
}
