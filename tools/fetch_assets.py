#!/usr/bin/env python3
"""
Download the source assets used by the Blender build scripts into asset-src/ (git-ignored),
and write asset-src/credits.json with name / author / license / source URL for each asset.

Sources (all CC0):
  * Poly Haven  (https://polyhaven.com)  - models, textures, HDRIs
  * ambientCG   (https://ambientcg.com)  - PBR materials

Usage: python3 tools/fetch_assets.py
"""
import json
import os
import sys
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "asset-src")
UA = {"User-Agent": "aurelian-asset-fetch/1.0"}

# Poly Haven models: id -> resolution of textures
PH_MODELS = {
    "sofa_02": "2k",
    "Sofa_01": "2k",
    "ArmChair_01": "2k",
    "coffee_table_round_01": "1k",
    "side_table_tall_01": "1k",
    "Ottoman_01": "1k",
    "mid_century_lounge_chair": "2k",
    "modern_coffee_table_01": "1k",
    "Chandelier_03": "1k",
    "Chandelier_01": "1k",
    "modern_ceiling_lamp_01": "1k",
    "potted_plant_02": "1k",
    "potted_plant_04": "1k",
    "antique_ceramic_vase_01": "1k",
    "ceramic_vase_01": "1k",
    "brass_vase_01": "1k",
    "round_wooden_table_01": "1k",
    "vintage_grandfather_clock_01": "1k",
    "vintage_suitcase": "1k",
    "fancy_picture_frame_01": "1k",
    "hanging_picture_frame_02": "1k",
    "ClassicConsole_01": "1k",
    "marble_bust_01": "1k",
    "throw_pillows_01": "1k",
    "horse_statue_01": "1k",
    # --- Milestone 2: restaurant, bar, kitchen, staff areas, guest rooms
    "dining_chair_02": "1k",
    "GreenChair_01": "1k",
    "Chandelier_02": "1k",
    "wine_bottles_01": "1k",
    "tea_set_01": "1k",
    "ornate_mirror_01": "1k",
    "fancy_picture_frame_02": "1k",
    "vintage_cabinet_01": "1k",
    "potted_plant_01": "1k",
    "bar_chair_round_01": "1k",
    "sofa_03": "1k",
    "modern_arm_chair_01": "1k",
    "CashRegister_01": "1k",
    "brass_goblets": "1k",
    "pot_enamel_01": "1k",
    "brass_pan_01": "1k",
    "steel_frame_shelves_01": "1k",
    "steel_frame_shelves_03": "1k",
    "metal_stool_02": "1k",
    "plastic_crate_01": "1k",
    "mounted_fluorescent_lights": "1k",
    "metal_office_desk": "1k",
    "desk_lamp_arm_01": "1k",
    "binder_notebook": "1k",
    "stationery_supplies": "1k",
    "wall_clock": "1k",
    "drawer_cabinet": "1k",
    "television_02": "1k",
    "ClassicNightstand_01": "1k",
    "GothicCommode_01": "1k",
    "mantel_clock_01": "1k",
    "side_table_01": "1k",
    "hanging_picture_frame_03": "1k",
    "wicker_basket_02": "1k",
    "multi_cleaner_bottle": "1k",
    "industrial_storage_cart": "1k",
    "classic_laptop": "1k",
    # --- Phase 3 (world polish): decor, tableware, food, staff and office props, plants
    "decorative_book_set_01": "1k",
    "book_encyclopedia_set_01": "1k",
    "standing_picture_frame_01": "1k",
    "standing_picture_frame_02": "1k",
    "hanging_picture_frame_01": "1k",
    "brass_candleholders": "1k",
    "wooden_candlestick": "1k",
    "ceramic_vase_02": "1k",
    "ceramic_vase_03": "1k",
    "ceramic_vase_04": "1k",
    "brass_vase_02": "1k",
    "brass_vase_03": "1k",
    "carved_wooden_elephant": "1k",
    "chess_set": "1k",
    "vintage_oil_lamp": "1k",
    "postcard_set_01": "1k",
    "magnifying_glass_01": "1k",
    "alarm_clock_01": "1k",
    "gothic_coffee_table": "1k",
    "chinese_screen_panels": "1k",
    "anthurium_botany_01": "1k",
    "calathea_orbifolia_01": "1k",
    "fern_02": "1k",
    "shrub_sorrel_01": "1k",
    "jug_01": "1k",
    "metal_jug": "1k",
    "wooden_bowl_01": "1k",
    "wooden_bowl_02": "1k",
    "croissant": "1k",
    "carrot_cake": "1k",
    "strawberry_chocolate_cake": "1k",
    "food_apple_01": "1k",
    "food_pears_asian_01": "1k",
    "food_pomegranate_01": "1k",
    "lemon": "1k",
    "food_lime_01": "1k",
    "CoffeeCart_01": "1k",
    "brass_pot_01": "1k",
    "brass_pot_02": "1k",
    "ceramic_pot": "1k",
    "wooden_cutting_board": "1k",
    "wooden_spoon": "1k",
    "yellow_onion": "1k",
    "sweet_potato": "1k",
    "wooden_crate_01": "1k",
    "cardboard_box_01": "1k",
    "russian_food_cans_01": "1k",
    "CheeseBox_01": "1k",
    "round_spectacles": "1k",
    "vintage_pocket_watch": "1k",
    "fishermans_hat": "1k",
    "wicker_basket_01": "1k",
    "cigarette_case": "1k",
    "vintage_lighter": "1k",
    "wooden_broom": "1k",
    "dustpan": "1k",
    "wooden_bucket_01": "1k",
    "bleach_bottle": "1k",
    "trashbag": "1k",
    "metal_trash_can": "1k",
    "vintage_telephone_wall_clock": "1k",
    "vintage_radio_transceiver": "1k",
    "vintage_stapler": "1k",
    "office_notepads": "1k",
    "clipboard": "1k",
    "vintage_wooden_drawer_01": "1k",
    "Lantern_01": "1k",
}
# Poly Haven textures: id -> resolution
PH_TEXTURES = {
    "black_walnut_veneer_01": "2k",
    "white_plaster_02": "1k",
    "poly_wool_herringbone": "1k",
    "velour_velvet": "1k",
    # --- Milestone 2
    "herringbone_parquet": "2k",
    "rough_linen": "1k",
    "quatrefoil_jacquard_fabric": "1k",
    "brown_leather": "1k",
    "rosewood_veneer1": "1k",
    "terry_cloth": "1k",
}
PH_HDRIS = {"neuer_zollhof": "2k"}
# ambientCG materials (2K JPG)
ACG = ["Marble014", "Marble006", "Marble021", "Marble016", "Marble020", "Travertine009", "Onyx007", "Metal048A",
       # --- Milestone 2
       "Carpet008", "Carpet015", "Carpet012", "Tiles110", "Tiles010", "Tiles043", "Metal012"]


def get(url, dst):
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        return dst
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r, open(dst + ".part", "wb") as f:
        while True:
            b = r.read(1 << 16)
            if not b:
                break
            f.write(b)
    os.replace(dst + ".part", dst)
    return dst


def jget(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def ph_info(aid):
    info = jget(f"https://api.polyhaven.com/info/{aid}")
    return {
        "id": aid,
        "name": info.get("name", aid),
        "authors": list(info.get("authors", {}).keys()),
        "license": "CC0 1.0",
        "source": f"https://polyhaven.com/a/{aid}",
        "provider": "Poly Haven",
    }


def main():
    credits = []
    for aid, res in PH_MODELS.items():
        files = jget(f"https://api.polyhaven.com/files/{aid}")
        if "gltf" not in files or res not in files["gltf"]:
            print("SKIP model without a glTF download:", aid)
            continue
        g = files["gltf"][res]["gltf"]
        d = os.path.join(SRC, "polyhaven", "models", aid)
        get(g["url"], os.path.join(d, os.path.basename(g["url"])))
        for rel, meta in g["include"].items():
            get(meta["url"], os.path.join(d, rel))
        credits.append({**ph_info(aid), "type": "model"})
        print("model", aid)
    for aid, res in PH_TEXTURES.items():
        files = jget(f"https://api.polyhaven.com/files/{aid}")
        d = os.path.join(SRC, "polyhaven", "textures", aid)
        for key, short in (("Diffuse", "diff"), ("nor_gl", "nor_gl"), ("Rough", "rough"), ("AO", "ao")):
            if key in files and res in files[key]:
                u = files[key][res]["jpg"]["url"]
                get(u, os.path.join(d, f"{aid}_{short}.jpg"))
        credits.append({**ph_info(aid), "type": "texture"})
        print("texture", aid)
    for aid, res in PH_HDRIS.items():
        files = jget(f"https://api.polyhaven.com/files/{aid}")
        u = files["hdri"][res]["hdr"]["url"]
        get(u, os.path.join(SRC, "polyhaven", "hdri", f"{aid}.hdr"))
        credits.append({**ph_info(aid), "type": "hdri"})
        print("hdri", aid)
    for aid in ACG:
        d = os.path.join(SRC, "ambientcg", aid)
        z = get(f"https://ambientcg.com/get?file={aid}_2K-JPG.zip", os.path.join(SRC, "ambientcg", f"{aid}_2K-JPG.zip"))
        if not os.path.isdir(d):
            with zipfile.ZipFile(z) as zf:
                zf.extractall(d)
        credits.append({
            "id": aid, "name": aid, "authors": ["Lennart Demes (ambientCG)"], "license": "CC0 1.0",
            "source": f"https://ambientcg.com/view?id={aid}", "provider": "ambientCG", "type": "material",
        })
        print("acg", aid)
    with open(os.path.join(SRC, "credits.json"), "w") as f:
        json.dump(credits, f, indent=2)
    print("done", len(credits))


if __name__ == "__main__":
    sys.exit(main())
