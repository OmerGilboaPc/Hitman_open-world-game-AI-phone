"""
Architecture helpers for the Milestone 2 hotel zones.

A room is an inward-facing shell (floor, ceiling, four wall faces) with rectangular holes for doors
and windows. Neighbouring rooms leave a gap (the wall thickness) between their shells; doors and
windows add the reveals that close that gap, so every shell is closed and light only travels
through real openings (Cycles shadow rays are blocked by faces from both sides). For every face the
builder also emits a collider slab behind the face (door holes cut out, windows stay solid).
"""
import math

from mathutils import Vector

from . import common as C
from .common import (MAT, X, Y, Z, NX, NY, mb, dyn, collide, subtract_rects, panel_wall, plain_wall,
                     floor_tiles, walk_flat, portal)



# --------------------------------------------------------------------------------------------
# Faces
# --------------------------------------------------------------------------------------------
def face(key, mat, atlas, axis, fixed, nsign, a0, a1, v0, v1, holes=(), style=("plain", 2.0)):
    """Wall face in a vertical plane. axis 'x': plane y=fixed (spans x a0..a1); axis 'y': plane x=fixed.
    nsign: +1/-1 normal direction along the plane's perpendicular axis. holes: (h0, h1, z0, z1) in
    absolute coordinates along the face. style: ('plain', tile) | ('panel', pw, ph, tile, stagger)."""
    if axis == "x":
        o = (0, fixed, 0)
        if nsign < 0:
            U, m = X, (lambda h: h)
        else:
            U, m = NX, (lambda h: -h)
    else:
        o = (fixed, 0, 0)
        if nsign > 0:
            U, m = Y, (lambda h: h)
        else:
            U, m = NY, (lambda h: -h)
    u0, u1 = sorted((m(a0), m(a1)))
    hs = []
    for (h0, h1, z0, z1) in holes:
        p, q = sorted((m(h0), m(h1)))
        hs.append((p, q, z0, z1))
    if style[0] == "plain":
        plain_wall(key, mat, atlas, o, U, Z, u0, u1, v0, v1, holes=hs, tile=style[1])
    else:
        _, pw, ph_, tile, stagger = style
        panel_wall(key, mat, atlas, o, U, Z, u0, u1, v0, v1, pw, ph_, holes=hs, tile=tile, stagger=stagger)


SIDES = ("S", "N", "W", "E")


def side_geom(side, x0, x1, y0, y1):
    """(axis, fixed, normal sign into the room, a0, a1) of a room side."""
    return {"S": ("x", y0, 1, x0, x1), "N": ("x", y1, -1, x0, x1),
            "W": ("y", x0, 1, y0, y1), "E": ("y", x1, -1, y0, y1)}[side]


def slab_box(axis, fixed, nsign, a0, a1, z0, z1, t):
    """Box behind a face (outside the room), thickness t."""
    if axis == "x":
        ya, yb = sorted((fixed, fixed - nsign * t))
        return (a0, ya, z0), (a1, yb, z1)
    xa, xb = sorted((fixed, fixed - nsign * t))
    return (xa, a0, z0), (xb, a1, z1)


def room(key, x0, x1, y0, y1, z0, h, floor, ceil, walls, holes=None, atlas="A", skirting=None,
         cornice=None, collide_walls=True, sides=SIDES, ceil_tile=3.0, ceil_holes=(), col_holes=None):
    """Build a room shell.
    floor: ('tiles', mat, size) | ('plain', mat, tile) | None
    ceil:  mat key | None
    walls: {side or '*': [(v0, v1, mat, style), ...]} bands relative to z0
    holes: {side: [(a0, a1, v0, v1), ...]} v relative to z0
    skirting: (mat, height, depth) ; cornice: (mat, height, depth)
    """
    holes = holes or {}
    if floor:
        if floor[0] == "tiles":
            floor_tiles(f"{key}_Floor", floor[1], atlas, x0, x1, y0, y1, z0, floor[2],
                        rotate=floor[3] if len(floor) > 3 else True)
        else:
            mb(f"{key}_Floor", floor[1], atlas).quad((0, 0, z0), X, Y, x0, x1, y0, y1, floor[2])
    if ceil:
        cb = mb(f"{key}_Ceiling", ceil, atlas)
        for r in subtract_rects(y0, y1, x0, x1, [(hy0, hy1, hx0, hx1) for (hx0, hx1, hy0, hy1) in ceil_holes]):
            cb.quad((0, 0, z0 + h), Y, X, r[0], r[1], r[2], r[3], ceil_tile)
    for side in sides:
        axis, fixed, ns, a0, a1 = side_geom(side, x0, x1, y0, y1)
        hl = [(h0, h1, z0 + v0, z0 + v1) for (h0, h1, v0, v1) in holes.get(side, [])]
        bands = walls.get(side, walls.get("*"))
        if bands:
            for (v0, v1, mat, style) in bands:
                face(f"{key}_{side}_{mat}", mat, atlas, axis, fixed, ns, a0, a1, z0 + v0, z0 + v1, hl, style)
        if collide_walls:
            if col_holes is not None and side in col_holes:
                door_holes = [(h0, h1, z0 + v0, z0 + v1) for (h0, h1, v0, v1) in col_holes[side]]
            else:
                door_holes = [hh for hh in hl if hh[2] - z0 < 0.3]
            for r in subtract_rects(a0, a1, z0, z0 + h, door_holes):
                mn, mx = slab_box(axis, fixed, ns, r[0], r[1], r[2], r[3], 0.25)
                collide(mn, mx)
        if skirting:
            trim_run(key, side, x0, x1, y0, y1, z0, skirting, hl, base=True)
        if cornice:
            trim_run(key, side, x0, x1, y0, y1, z0 + h - cornice[1], cornice, hl, base=False)


def _shift(p, axis, ns, d):
    """Move a point further outside the room (away from the face)."""
    if axis == "x":
        return (p[0], p[1] - ns * d, p[2])
    return (p[0] - ns * d, p[1], p[2])


def trim_run(key, side, x0, x1, y0, y1, z, spec, holes, base=True):
    """Skirting / cornice / dado band along one side, interrupted by holes that it would cross."""
    mat, hgt, dep = spec
    axis, fixed, ns, a0, a1 = side_geom(side, x0, x1, y0, y1)
    cuts = sorted((h0, h1) for (h0, h1, hz0, hz1) in holes if hz0 < z + hgt and hz1 > z)
    segs, cur = [], a0
    for c0, c1 in cuts:
        if c0 > cur:
            segs.append((cur, c0))
        cur = max(cur, c1)
    if cur < a1:
        segs.append((cur, a1))
    b = mb(f"{key}_Trim_{mat}", mat, "A")
    for s0, s1 in segs:
        if s1 - s0 < 0.02:
            continue
        if axis == "x":
            ya, yb = sorted((fixed, fixed + ns * dep))
            b.box((s0, ya, z), (s1, yb, z + hgt), 1.0, skip=("-z",) if base else ())
        else:
            xa, xb = sorted((fixed, fixed + ns * dep))
            b.box((xa, s0, z), (xb, s1, z + hgt), 1.0, skip=("-z",) if base else ())


def dado(key, side, x0, x1, y0, y1, z, mat, hgt, dep, holes=()):
    trim_run(key, side, x0, x1, y0, y1, z, (mat, hgt, dep), holes, base=False)


# --------------------------------------------------------------------------------------------
# Openings
# --------------------------------------------------------------------------------------------
def reveal(key, mat, axis, f0, f1, a0, a1, z0, z1, top=True, bottom=False, tile=1.2):
    """Faces lining a rectangular opening through a wall gap f0..f1 (perpendicular coordinate)."""
    b = mb(key, mat, "A")
    if axis == "x":   # wall runs along x; gap spans y f0..f1; opening spans x a0..a1
        b.quad((a0, 0, 0), Y, Z, f0, f1, z0, z1, tile)             # faces +x
        b.quad((a1, 0, 0), NY, Z, -f1, -f0, z0, z1, tile)          # faces -x
        if top:
            b.quad((0, 0, z1), Y, X, f0, f1, a0, a1, tile)         # faces -z
        if bottom:
            b.quad((0, 0, z0), X, Y, a0, a1, f0, f1, tile)         # faces +z
    else:             # wall runs along y; gap spans x f0..f1; opening spans y a0..a1
        b.quad((0, a0, 0), NX, Z, -f1, -f0, z0, z1, tile)          # faces +y
        b.quad((0, a1, 0), X, Z, f0, f1, z0, z1, tile)             # faces -y
        if top:
            b.quad((0, 0, z1), Y, X, a0, a1, f0, f1, tile)         # faces -z
        if bottom:
            b.quad((0, 0, z0), X, Y, f0, f1, a0, a1, tile)


def _rot_sign(d, t):
    """Sign of the rotation (about +Z) taking 2D direction d to t."""
    c = d[0] * t[1] - d[1] * t[0]
    return 1.0 if c > 0 else -1.0


def door_leaf(key, mat, atlas, axis, hinge_a, free_a, mid_f, z0, hh, thick=0.045, panels=True, glass=False,
              handle=True, origin=None, owner=None, pivot=None):
    """Door leaf in the wall plane. axis 'x': leaf spans x from hinge_a to free_a at y=mid_f.
    pivot (a, f): the hinge line, if it is not on the leaf's centre line at its hinge edge."""
    lo, hi = sorted((hinge_a, free_a))
    t2 = thick / 2
    pa, pf = pivot if pivot is not None else (hinge_a, mid_f)
    hinge = (pa, pf, z0) if axis == "x" else (pf, pa, z0)
    if origin is not None:
        lf = dyn(key, mat, atlas, origin=hinge, zone_id=owner)
    else:
        lf = mb(key, mat, atlas, zone_id=owner)

    def bx(a, b_, f0, f1, zz0, zz1, m=None, tile=1.2):
        if axis == "x":
            lf.box((a, f0, zz0), (b_, f1, zz1), tile, mat=m)
        else:
            lf.box((f0, a, zz0), (f1, b_, zz1), tile, mat=m)

    bx(lo, hi, mid_f - t2, mid_f + t2, z0, z0 + hh - 0.005)
    if panels:
        # applied mouldings: two raised panels per face
        for side in (-1, 1):
            f0, f1 = (mid_f + t2, mid_f + t2 + 0.012) if side > 0 else (mid_f - t2 - 0.012, mid_f - t2)
            for (pz0, pz1) in ((z0 + 0.18, z0 + hh * 0.42), (z0 + hh * 0.48, z0 + hh - 0.16)):
                m = 0.11
                bx(lo + m, hi - m, f0, f1, pz0, pz0 + 0.025, tile=0.6)
                bx(lo + m, hi - m, f0, f1, pz1 - 0.025, pz1, tile=0.6)
                bx(lo + m, lo + m + 0.025, f0, f1, pz0, pz1, tile=0.6)
                bx(hi - m - 0.025, hi - m, f0, f1, pz0, pz1, tile=0.6)
    if handle:
        hx = free_a - 0.09 if free_a > hinge_a else free_a + 0.09
        for side in (-1, 1):
            f0, f1 = (mid_f + t2, mid_f + t2 + 0.06) if side > 0 else (mid_f - t2 - 0.06, mid_f - t2)
            bx(hx - 0.012, hx + 0.012, f0, f1, z0 + 0.98, z0 + 1.1, m=MAT["brass"], tile=0.3)
            bx(hx - 0.045, hx + 0.045, f0 + (0.0 if side > 0 else 0.045), f1 - (0.045 if side > 0 else 0.0),
               z0 + 0.95, z0 + 1.13, m=MAT["brass"], tile=0.3)
    return lf.name, hinge


def door(did, zones, axis, f0, f1, a0, a1, z0, hh, owner, swing=+1, double=False, leaf_mat="walnut",
         frame_mat="walnut", reveal_mat="paint_staff", locked=False, label="", panels=True, auto=True,
         frames=(True, True), radius=1.9, threshold="white", double_acting=False, hinge_end="a0"):
    """A doorway through the wall gap f0..f1 with frames, reveals, threshold, leaf/leaves, collider,
    portal and runtime door entry. axis 'x': wall runs along x (door spans x a0..a1), swing +1 opens
    toward +y; axis 'y': wall runs along y, swing +1 opens toward +x."""
    C.set_zone(owner)
    reveal(f"Reveal_{reveal_mat}", reveal_mat, axis, f0, f1, a0, a1, z0, z0 + hh)
    thr = mb(f"Thresholds_{threshold}", threshold, "A")
    if axis == "x":
        thr.box((a0, f0, z0 - 0.02), (a1, f1, z0 + 0.004), 1.2, skip=("-z",))
        walk_flat(a0, a1, f0 - 0.05, f1 + 0.05, z0)
    else:
        thr.box((f0, a0, z0 - 0.02), (f1, a1, z0 + 0.004), 1.2, skip=("-z",))
        walk_flat(f0 - 0.05, f1 + 0.05, a0, a1, z0)
    # architraves on both faces
    fr = mb(f"Architrave_{frame_mat}", frame_mat, "A")
    w, d = 0.09, 0.025
    for k, f in enumerate((f0, f1)):
        if not frames[k]:
            continue
        s = -1 if f == f0 else 1
        fa, fb = sorted((f, f + s * d))
        if axis == "x":
            fr.box((a0 - w, fa, z0), (a0, fb, z0 + hh + w), 0.5)
            fr.box((a1, fa, z0), (a1 + w, fb, z0 + hh + w), 0.5)
            fr.box((a0, fa, z0 + hh), (a1, fb, z0 + hh + w), 0.5)
        else:
            fr.box((fa, a0 - w, z0), (fb, a0, z0 + hh + w), 0.5)
            fr.box((fa, a1, z0), (fb, a1 + w, z0 + hh + w), 0.5)
            fr.box((fa, a0, z0 + hh), (fb, a1, z0 + hh + w), 0.5)
    mid = (f0 + f1) / 2
    leaves = []
    target = (0, swing) if axis == "x" else (swing, 0)
    spans = [(a0, (a0 + a1) / 2 - 0.003), (a1, (a0 + a1) / 2 + 0.003)] if double else \
        ([(a0 + 0.003, a1 - 0.003)] if hinge_end == "a0" else [(a1 - 0.003, a0 + 0.003)])
    thick = 0.045
    for i, (ha, fa_) in enumerate(spans):
        key = f"Door__{did}__{i}"
        da = 1 if fa_ > ha else -1
        if double_acting:
            # double-acting (cafe) doors: pivot on the leaf's centre line, set into the opening by half
            # the leaf thickness so the leaf clears its jamb in both directions
            pivot_a = ha + da * (thick / 2 + 0.004)
            leaf_f, pivot_f = mid, mid
        else:
            # hinged on the swing-side face of the opening: the swing face sits 15 mm inside the wall
            # face, the hinge line is on that face at the jamb, so the open leaf lies flat against
            # the jamb on the swing side and its thickness never rotates into the frame
            face = f1 if swing > 0 else f0
            pivot_a = ha
            pivot_f = face - swing * 0.015
            leaf_f = pivot_f - swing * thick / 2
        name, hinge = door_leaf(key, leaf_mat, "A", axis, pivot_a if double_acting else ha, fa_, leaf_f, z0, hh,
                                thick=thick, panels=panels, origin=None if locked else True, owner=owner,
                                pivot=(pivot_a, pivot_f))
        if not locked:
            dvec = (da, 0) if axis == "x" else (0, da)
            ang = _rot_sign(dvec, target) * math.radians(90)
            gdir = [float(dvec[0]), float(-dvec[1])]
            leaves.append({"node": name, "hinge": C.g(hinge), "open": round(ang, 4), "dir": gdir,
                           "width": round(abs(fa_ - pivot_a), 3), "thick": thick, "height": round(hh, 3)})
    if axis == "x":
        mn, mx = (a0, f0, z0), (a1, f1, z0 + hh)
        ctr = ((a0 + a1) / 2, mid, z0)
    else:
        mn, mx = (f0, a0, z0), (f1, a1, z0 + hh)
        ctr = (mid, (a0 + a1) / 2, z0)
    col = collide(mn, mx, kind="solid" if locked else "door")
    entry = {"id": did, "zones": zones, "kind": "swing", "label": label, "leaves": leaves,
             "center": C.g(ctr), "radius": radius, "collider": col,
             "swing": "double" if double_acting else "single"}
    if locked:
        entry["locked"] = True
    if not auto:
        entry["auto"] = False
    C.DOORS.append(entry)
    if not locked:
        pad = 0.12
        if axis == "x":
            portal(zones[0], zones[1], (a0, f0 - pad, z0), (a1, f1 + pad, z0 + hh), door=did)
        else:
            portal(zones[0], zones[1], (f0 - pad, a0, z0), (f1 + pad, a1, z0 + hh), door=did)
    return entry


def archway(zones, axis, f0, f1, a0, a1, z0, hh, owner, reveal_mat="walnut", frame_mat="walnut", frames=(True, True)):
    """Open passage (no leaf) between two zones."""
    C.set_zone(owner)
    reveal(f"Reveal_{reveal_mat}", reveal_mat, axis, f0, f1, a0, a1, z0, z0 + hh)
    if zones[0] == zones[1]:
        walk_flat(*((a0, a1, f0 - 0.05, f1 + 0.05) if axis == "x" else (f0 - 0.05, f1 + 0.05, a0, a1)), z0)
    elif axis == "x":
        walk_flat(a0, a1, f0 - 0.05, f1 + 0.05, z0)
        portal(zones[0], zones[1], (a0, f0 - 0.12, z0), (a1, f1 + 0.12, z0 + hh))
    else:
        walk_flat(f0 - 0.05, f1 + 0.05, a0, a1, z0)
        portal(zones[0], zones[1], (f0 - 0.12, a0, z0), (f1 + 0.12, a1, z0 + hh))
    fr = mb(f"Architrave_{frame_mat}", frame_mat, "A")
    w, d = 0.1, 0.03
    for k, f in enumerate((f0, f1)):
        if not frames[k]:
            continue
        s = -1 if f == f0 else 1
        fa, fb = sorted((f, f + s * d))
        if axis == "x":
            fr.box((a0 - w, fa, z0), (a0, fb, z0 + hh + w), 0.5)
            fr.box((a1, fa, z0), (a1 + w, fb, z0 + hh + w), 0.5)
            fr.box((a0, fa, z0 + hh), (a1, fb, z0 + hh + w), 0.5)
        else:
            fr.box((fa, a0 - w, z0), (fb, a0, z0 + hh + w), 0.5)
            fr.box((fa, a1, z0), (fb, a1 + w, z0 + hh + w), 0.5)
            fr.box((fa, a0, z0 + hh), (fb, a1, z0 + hh + w), 0.5)


def window(key, axis, fixed, nsign, a0, a1, z0, z1, depth=0.3, frame_mat="bronze", reveal_mat="plaster",
           nx=2, ny=3, sill_mat="white", curtain=None, transom=None, cw=0.55):
    """Window in a room face (axis/fixed/nsign as the room side). Reveal goes outward by depth."""
    out = fixed - nsign * depth
    f0, f1 = sorted((fixed, out))
    reveal(f"{key}_Reveal", reveal_mat, axis, f0, f1, a0, a1, z0, z1, top=True, bottom=False, tile=1.0)
    gpos = out + nsign * 0.06
    gl = mb("Glass_Windows", "glass", None)
    fr = mb(f"{key}_Frame", frame_mat, "A")
    sill = mb(f"{key}_Sill", sill_mat, "A")
    fw = 0.05
    if axis == "x":
        gl.quad((0, gpos, 0), X if nsign < 0 else NX, Z, *(sorted((a0, a1)) if nsign < 0 else sorted((-a1, -a0))),
                z0, z1)
        fa, fb = sorted((gpos - 0.03, gpos + 0.03))
        for i in range(nx + 1):
            x = a0 + (a1 - a0) * i / nx
            fr.box((x - fw / 2, fa, z0), (x + fw / 2, fb, z1), 0.5)
        rows = [z0 + (z1 - z0) * j / ny for j in range(ny + 1)]
        if transom:
            rows = sorted(set(rows + [transom]))
        for zz in rows:
            fr.box((a0, fa, zz - fw / 2), (a1, fb, zz + fw / 2), 0.5)
        sa, sb = sorted((out, fixed + nsign * 0.06))
        sill.box((a0 - 0.08, sa, z0 - 0.05), (a1 + 0.08, sb, z0), 0.8)
    else:
        gl.quad((gpos, 0, 0), Y if nsign > 0 else NY, Z, *(sorted((a0, a1)) if nsign > 0 else sorted((-a1, -a0))),
                z0, z1)
        fa, fb = sorted((gpos - 0.03, gpos + 0.03))
        for i in range(nx + 1):
            y = a0 + (a1 - a0) * i / nx
            fr.box((fa, y - fw / 2, z0), (fb, y + fw / 2, z1), 0.5)
        rows = [z0 + (z1 - z0) * j / ny for j in range(ny + 1)]
        if transom:
            rows = sorted(set(rows + [transom]))
        for zz in rows:
            fr.box((fa, a0, zz - fw / 2), (fb, a1, zz + fw / 2), 0.5)
        sa, sb = sorted((out, fixed + nsign * 0.06))
        sill.box((sa, a0 - 0.08, z0 - 0.05), (sb, a1 + 0.08, z0), 0.8)
    if curtain:
        top = z1 + 0.35
        base_z = curtain[1] + 0.02 if curtain[1] is not None else z0 - 0.08
        inner = fixed + nsign * 0.1
        if axis == "x":
            C.drape(f"{key}_Curtain", curtain[0], "A", a0 - cw, a0 + 0.05, inner, base_z, top, facing=nsign)
            C.drape(f"{key}_Curtain", curtain[0], "A", a1 - 0.05, a1 + cw, inner, base_z, top, facing=nsign)
            rod = mb(f"{key}_Rod", "brass", None)
            ra, rb = sorted((fixed + nsign * 0.06, fixed + nsign * 0.14))
            rod.box((a0 - cw - 0.1, ra, top + 0.02), (a1 + cw + 0.1, rb, top + 0.05), 0.3)
        else:
            C.drape(f"{key}_Curtain", curtain[0], "A", a0 - cw, a0 + 0.05, inner, base_z, top, facing=nsign, axis="y")
            C.drape(f"{key}_Curtain", curtain[0], "A", a1 - 0.05, a1 + cw, inner, base_z, top, facing=nsign, axis="y")
            rod = mb(f"{key}_Rod", "brass", None)
            ra, rb = sorted((fixed + nsign * 0.06, fixed + nsign * 0.14))
            rod.box((ra, a0 - cw - 0.1, top + 0.02), (rb, a1 + cw + 0.1, top + 0.05), 0.3)


# --------------------------------------------------------------------------------------------
# Lighting fixtures (geometry + matching bake light)
# --------------------------------------------------------------------------------------------
def downlight(x, y, z, energy, color, atlas_none=True, spot=75):
    C.disk("Downlight_Trim", "brass", None, x, y, z - 0.004, 0.07, 0.1, seg=20, up=False)
    C.disk("Downlight_Lens", "downlight", None, x, y, z - 0.006, 0.0, 0.07, seg=20, up=False)
    C.add_light(f"L_{C.ZONE}_down", "SPOT", (x, y, z - 0.03), energy, color, size=0.05, spot=spot, blend=0.7)


def sconce(axis, fixed, nsign, a, z, energy, color):
    """Wall sconce: brass back plate + glowing glass shade, with a soft point light."""
    p = mb("Sconce_Brass", "brass", None)
    s = mb("Sconce_Glass", "sconce", None)
    off = fixed + nsign * 0.02
    if axis == "x":
        fa, fb = sorted((fixed, off))
        p.box((a - 0.06, fa, z - 0.16), (a + 0.06, fb, z + 0.12), 0.3)
        sa, sb = sorted((fixed + nsign * 0.04, fixed + nsign * 0.16))
        s.box((a - 0.07, sa, z - 0.02), (a + 0.07, sb, z + 0.2), 0.3)
        ctr = (a, fixed + nsign * 0.22, z + 0.1)
    else:
        fa, fb = sorted((fixed, off))
        p.box((fa, a - 0.06, z - 0.16), (fb, a + 0.06, z + 0.12), 0.3)
        sa, sb = sorted((fixed + nsign * 0.04, fixed + nsign * 0.16))
        s.box((sa, a - 0.07, z - 0.02), (sb, a + 0.07, z + 0.2), 0.3)
        ctr = (fixed + nsign * 0.22, a, z + 0.1)
    C.add_light(f"L_{C.ZONE}_sconce", "POINT", ctr, energy, color, size=0.08)


def table_lamp(x, y, z, energy, color, shade_r=0.13, height=0.42, light=True):
    """Brass column lamp with a linen drum shade (emissive)."""
    b = mb("Lamp_Brass", "brass", None)
    C.lathe(b, x, y, z, [(0.07, 0.0), (0.075, 0.02), (0.03, 0.04), (0.018, 0.08), (0.018, height * 0.7),
                         (0.028, height * 0.72), (0.012, height * 0.75)], seg=16)
    sh = mb("Lamp_Shade", "shade", None)
    zs = z + height * 0.62
    C.lathe(sh, x, y, zs, [(shade_r * 1.15, 0.0), (shade_r * 0.85, height * 0.42)], seg=20)
    C.lathe(sh, x, y, zs, [(shade_r * 0.85, height * 0.42), (shade_r * 1.15, 0.0)], seg=20)  # inside
    if light:
        C.add_light(f"L_{C.ZONE}_lamp", "POINT", (x, y, zs + height * 0.18), energy, color, size=0.06)
