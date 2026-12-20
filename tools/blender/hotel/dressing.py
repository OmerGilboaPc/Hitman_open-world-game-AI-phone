"""
Phase 3 set dressing: the small, specific things that make each room look used (CC0 Poly Haven
models, see ASSET_CREDITS.md). Runs after the zone modules, so it can stand objects on the
furniture they placed.

Each area gets props that belong to what happens there, and only that: the reception desk's
register and wireless set, the waiters' station's cake and fruit, a chess game between the two
guests in the bar's armchairs, mise en place on the kitchen pass, mops and buckets in the staff
corridor and housekeeping, papers and a wall telephone in the back office, a 1930s radio where
Milestone 2 had a television, and the guests' own things (alarm clocks, spectacles, books,
luggage) in the rooms.
"""
import math

import bpy
from mathutils import Vector

from . import common as C
from .common import place


def surface(x, y, zone, z_max=2.0):
    """Height of the first upward-facing surface of a placed object under (x, y), looking down from
    z_max above the zone's floor (so a shelf under a hutch or a counter under a lamp is found)."""
    z0 = C.ZONES[zone]["boxes"][0][2]
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    origin = Vector((x, y, z0 + z_max))
    for _ in range(6):
        hit, loc, nrm, _i, ob, _m = bpy.context.scene.ray_cast(dg, origin, Vector((0, 0, -1)))
        if not hit or loc.z <= z0 + 0.02:
            break
        if nrm.z > 0.5 and ob.name.startswith(f"{zone}__"):
            return loc.z
        origin = loc - Vector((0, 0, 0.002))
    # fall back to the bounding-box top of a placed object under the point
    best = None
    for ob in bpy.data.objects:
        if not ob.name.startswith(f"{zone}__") or ob.type != "MESH":
            continue
        bb = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
        if min(v.x for v in bb) <= x <= max(v.x for v in bb) and min(v.y for v in bb) <= y <= max(v.y for v in bb):
            top = max(v.z for v in bb)
            if top <= z0 + z_max:
                best = top if best is None else max(best, top)
    if best is not None:
        return best
    near = []
    for ob in bpy.data.objects:
        if ob.type == "MESH" and (Vector(ob.matrix_world.translation.xy) - Vector((x, y))).length < 1.5:
            near.append(f"{ob.name}@({ob.matrix_world.translation.x:.2f},{ob.matrix_world.translation.y:.2f})")
    raise RuntimeError(f"no surface under ({x}, {y}) in {zone}; nearby: {near}")


def deco(mid, x, y, z, rot=0.0, scale=1.0, name=None):
    """Small decorative object: no collider, lit by the zone probe (no lightmap)."""
    return place(mid, x, y, z, rot=rot, scale=scale, solid=False, atlas=None, name=name or mid)


def on(mid, x, y, rot=0.0, scale=1.0, zone=None, lift=0.0, name=None):
    return deco(mid, x, y, surface(x, y, zone or C.ZONE) + lift, rot=rot, scale=scale, name=name)


def lobby():
    C.set_zone("lobby")
    # reception: register and pen tray on the counter, reference books and the wireless set
    # on the work surface behind it
    deco("clipboard", 0.35, 6.55, 1.13, rot=172, name="Desk_Register")
    deco("magnifying_glass_01", 0.75, 6.62, 1.13, rot=200, scale=0.9, name="Desk_Glass")
    deco("vintage_stapler", -0.55, 6.6, 1.13, rot=190, name="Desk_Stapler")
    deco("book_encyclopedia_set_01", -3.85, 7.18, 0.76, rot=180, name="Desk_Books")
    deco("vintage_radio_transceiver", 3.95, 7.15, 0.76, rot=180, scale=0.62, name="Desk_Radio")
    # porter's trolley spot: a second case stacked on the first
    on("vintage_suitcase", -5.55, 5.6, rot=215, scale=0.8, name="Luggage_Top")
    on("brass_vase_02", 11.2, 4.4, scale=0.8, name="Vase_Elev")
    on("standing_picture_frame_02", -8.55, 9.62, rot=-10, scale=1.1, name="Frame_Mezz")


def restaurant():
    C.set_zone("restaurant")
    from .restaurant import ROUND, DX0, DY1
    # water jugs on every round table, bread on the occupied ones
    for i, (cx, cy) in enumerate(ROUND):
        deco("jug_01", cx + 0.25, cy + 0.02, 0.762, rot=90 + 37 * i, scale=0.85, name="Table_Jug")
    for (cx, cy) in ((24.0, -2.6), (28.0, -6.6), (24.0, 1.4), (28.0, 1.4)):
        deco("wicker_basket_01", cx - 0.25, cy, 0.762, rot=90, scale=0.55, name="Bread_Basket")
        for k in range(2):
            deco("croissant", cx - 0.25 + (k - 0.5) * 0.07, cy + (k - 0.5) * 0.04, 0.785, rot=30 + 70 * k,
                 scale=0.8, name="Bread_Croissant")
    # waiters' station: the dessert of the day and a fruit bowl
    deco("strawberry_chocolate_cake", DX0 + 0.34, 0.3, 0.96, rot=20, name="Station_Cake")
    deco("wooden_bowl_01", DX0 + 0.34, 2.25, 0.96, name="Station_FruitBowl")
    for k, (mid, dx, dy) in enumerate((("food_apple_01", -0.06, 0.02), ("food_pears_asian_01", 0.05, -0.03),
                                       ("food_pomegranate_01", 0.0, 0.07))):
        deco(mid, DX0 + 0.34 + dx, 2.25 + dy, 0.985, rot=50 * k, name="Station_Fruit")
    # sideboard on the north wall
    on("carrot_cake", 24.35, DY1 - 0.52, rot=10, name="Sideboard_Cake")
    on("metal_jug", 25.1, DY1 - 0.5, scale=0.85, name="Sideboard_Jug")


def bar():
    C.set_zone("bar")
    from .bar import CTR
    # garnish bowl and the bartender's lighter on the counter; a guest's cigarette case
    x = (CTR[0] + CTR[1]) / 2
    deco("wooden_bowl_02", x, 7.55, 1.08, name="Bar_GarnishBowl")
    for k, (mid, dx, dy) in enumerate((("lemon", -0.03, 0.02), ("food_lime_01", 0.03, -0.02), ("food_lime_01", 0.0, 0.04))):
        deco(mid, x + dx, 7.55 + dy, 1.1, rot=80 * k, name="Bar_Citrus")
    deco("cigarette_case", x + 0.12, 6.45, 1.08, rot=100, scale=0.8, name="Bar_CigaretteCase")
    deco("vintage_lighter", x + 0.1, 6.15, 1.08, rot=70, name="Bar_Lighter")
    deco("brass_vase_03", x - 0.1, 3.0, 1.08, name="Bar_BudVase")


def kitchen():
    C.set_zone("kitchen")
    z = 0.9
    # mise en place along the pass
    deco("wooden_cutting_board", 24.1, 13.9, z, rot=95, name="Pass_Board")
    for k, (mid, dx, dy) in enumerate((("yellow_onion", -0.05, -0.08), ("yellow_onion", 0.04, -0.12),
                                       ("sweet_potato", 0.0, 0.07), ("food_lime_01", 0.06, 0.12))):
        deco(mid, 24.1 + dx, 13.9 + dy, z + 0.035, rot=60 * k, name="Pass_Veg")
    deco("wooden_spoon", 24.45, 13.75, z, rot=20, name="Pass_Spoon")
    deco("wooden_cutting_board", 26.7, 13.85, z, rot=80, name="Pass_Board")
    deco("CheeseBox_01", 26.65, 13.9, z + 0.035, rot=10, name="Pass_Cheese")
    deco("brass_pot_01", 28.5, 13.95, z, rot=30, scale=0.9, name="Pass_Pot")
    deco("ceramic_pot", 23.25, 13.95, z, rot=0, scale=0.55, name="Pass_Crock")
    deco("metal_jug", 29.3, 13.7, z, scale=0.9, name="Pass_Jug")
    # deliveries by the service door
    place("wooden_crate_01", 20.42, 9.78, 0.0, rot=0, name="Kitchen_Crate")
    deco("cardboard_box_01", 20.4, 9.78, 0.34, rot=93, scale=0.9, name="Kitchen_Box")
    place("wooden_crate_01", 23.0, 9.66, 0.0, rot=4, scale=0.9, name="Kitchen_Crate")
    deco("trashbag", 33.15, 9.75, 0.0, rot=40, scale=0.9, name="Kitchen_Trash")


def service():
    C.set_zone("service")
    # cleaning things by the housekeeper's post, boxes waiting outside the store
    place("wooden_bucket_01", 17.65, 11.78, 0.0, rot=15, scale=0.8, name="Corr_Bucket")
    deco("wooden_broom", 18.15, 12.02, 0.0, rot=0, name="Corr_Broom")
    deco("bleach_bottle", 17.25, 11.9, 0.0, rot=40, name="Corr_Bleach")
    place("cardboard_box_01", 13.95, 11.84, 0.0, rot=90, name="Corr_Box")
    deco("cardboard_box_01", 13.98, 11.84, 0.34, rot=97, scale=0.85, name="Corr_Box")
    deco("trashbag", -5.25, 11.75, 0.0, rot=200, scale=0.8, name="Corr_Trash")
    # back office: paperwork and a wall telephone
    deco("vintage_stapler", -3.65, 15.3, 0.79, rot=170, name="Office_Stapler")
    deco("round_spectacles", -2.85, 14.98, 0.79, rot=190, scale=0.9, name="Office_Glasses")
    deco("office_notepads", -0.9, 15.32, 0.79, rot=180, scale=0.35, name="Office_Notepads")
    deco("vintage_telephone_wall_clock", -4.6, 12.41, 1.45, rot=180, name="Office_WallPhone")
    # security: the radio and the duty log
    deco("vintage_radio_transceiver", 6.3, 18.25, 0.78, rot=180, scale=0.65, name="Security_Radio")
    deco("clipboard", 3.4, 18.2, 0.78, rot=175, name="Security_Log")


def rooms():
    # Room 101: the occupant's things
    C.set_zone("room101")
    on("alarm_clock_01", -13.38, 15.12, rot=110, name="R101_Clock")
    on("round_spectacles", -13.38, 17.98, rot=60, scale=0.9, name="R101_Glasses")
    on("vintage_pocket_watch", -13.36, 17.63, rot=20, name="R101_Watch")
    on("standing_picture_frame_01", -9.3, 16.15, rot=-80, name="R101_Frame")
    # Room 102
    C.set_zone("room102")
    on("alarm_clock_01", -4.22, 16.7, rot=-80, name="R102_Clock")
    on("book_encyclopedia_set_01", -8.4, 16.5, rot=90, scale=0.6, name="R102_Books")
    place("vintage_suitcase", -5.9, 18.25, 4.0, rot=10, scale=0.9, name="R102_Suitcase")
    # Suite 103
    C.set_zone("suite")
    on("wicker_basket_01", -3.05, 13.0, rot=180, scale=0.7, name="Suite_FruitBasket")
    for k, (mid, dx, dy) in enumerate((("food_pears_asian_01", -0.06, 0.0), ("food_pomegranate_01", 0.07, 0.02),
                                       ("food_apple_01", 0.0, -0.05))):
        on(mid, -3.05 + dx, 13.0 + dy * 0.6, rot=40 * k, name="Suite_Fruit")
    on("carved_wooden_elephant", -2.35, 13.0, rot=160, scale=1.4, name="Suite_Elephant")
    on("ceramic_vase_03", 0.87, 16.3, scale=1.0, name="Suite_Vase")
    on("book_encyclopedia_set_01", 0.85, 16.85, rot=90, scale=0.6, name="Suite_Books")
    on("alarm_clock_01", 3.42, 15.12, rot=-110, name="Suite_Clock")


def upper():
    C.set_zone("upper")
    from .upper import CY0
    on("standing_picture_frame_02", -6.65, CY0 + 0.3, rot=170, name="Corr_Frame")
    on("ceramic_vase_04", 1.7, CY0 + 0.32, scale=1.1, name="Corr_Vase")


def housekeeping():
    C.set_zone("housekeeping")
    place("wooden_bucket_01", 13.0, 12.75, 4.0, rot=30, name="HK_Bucket")
    deco("wooden_broom", 10.82, 14.45, 4.0, rot=90, name="HK_Broom")
    deco("dustpan", 11.1, 14.45, 4.0, rot=80, name="HK_Dustpan")
    deco("bleach_bottle", 13.25, 12.6, 4.0, rot=0, name="HK_Bleach")
    deco("trashbag", 14.1, 18.25, 4.0, rot=120, name="HK_Trash")
    place("cardboard_box_01", 13.9, 12.82, 4.0, rot=0, name="HK_Box")


def build():
    for fn, zone in ((lobby, "lobby"), (restaurant, "restaurant"), (bar, "bar"), (kitchen, "kitchen"),
                     (service, "service"), (rooms, "room101"), (upper, "upper"), (housekeeping, "housekeeping")):
        if zone in C.ZONES:
            fn()
