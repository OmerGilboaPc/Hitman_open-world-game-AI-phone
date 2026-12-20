"""
Character pipeline: Microsoft Rocketbox (MIT) FBX avatars + animations -> game-ready GLB.

Run with Blender's Python module (bpy 5.x):
    python tools/blender/build_characters.py --rocketbox /path/to/microsoft-rocketbox --out public/assets/characters

Produces:
  <out>/<id>.glb          skinned character, no animations (WebP textures, PBR conversion)
  <out>/anims_male.glb    shared male animation library (skeleton only)
  <out>/anims_female.glb  shared female animation library (skeleton only)

The specular-workflow Rocketbox textures are converted to metal/roughness PBR:
  roughness = 1 - specular * k  (clamped), metalness = 0.
"""
import argparse
import os
import subprocess
import sys
import tempfile

import bpy

ap = argparse.ArgumentParser()
ap.add_argument("--rocketbox", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--tex", type=int, default=1024)
ap.add_argument("--only", default="")
args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])

RB = os.path.abspath(args.rocketbox)
OUT = os.path.abspath(args.out)
os.makedirs(OUT, exist_ok=True)
TMP = tempfile.mkdtemp(prefix="chartex_")

# id -> (rocketbox folder, gender)
CHARACTERS = {
    "agent": ("Professions/Business_Male_03", "m"),
    "guest_male_a": ("Professions/Business_Male_02", "m"),
    "receptionist": ("Professions/Business_Female_04", "f"),
    "guest_female_a": ("Professions/Business_Female_02", "f"),
    "guard": ("Professions/Security_Male_01", "m"),
    # --- Milestone 2: hotel staff and more guests
    "waiter": ("Professions/Business_Male_06", "m"),
    "maitre_d": ("Professions/Business_Male_01", "m"),
    "bartender": ("Professions/Business_Male_07", "m"),
    "chef": ("Professions/Chef_Female_01", "f"),
    "guard_female": ("Professions/Security_Female_01", "f"),
    "housekeeper": ("Adults/Female_Adult_02", "f"),
    "guest_female_b": ("Professions/Business_Female_03", "f"),
    "guest_male_b": ("Professions/Business_Male_05", "m"),
    # --- Phase 3 (world polish): duty manager, porter and two more guests
    "manager": ("Professions/Business_Female_01", "f"),
    "porter": ("Professions/Business_Male_04", "m"),
    "guest_male_c": ("Adults/Male_Adult_03", "m"),
    "guest_female_c": ("Adults/Female_Adult_09", "f"),
}

AN = RB + "/Assets/Animations/"
XY = AN + "all_animations_max_motextr_xy/"
ST = AN + "all_animations_max_motextr_static/"
ANIMS = {
    "m": {
        "idle": ST + "m_idle_neutral_01.max.fbx",
        "idle_b": ST + "m_idle_neutral_02.max.fbx",
        "idle_c": ST + "m_idle_neutral_03.max.fbx",
        "idle_look": ST + "m_idle_look_around_01.max.fbx",
        "idle_look_b": ST + "m_idle_look_around_02.max.fbx",
        "walk": XY + "m_walk_neutral_02.max.fbx",
        "walk_slow": XY + "m_walk_slow_01.max.fbx",
        "walk_stroll": XY + "m_walk_stroll_01.max.fbx",
        "run": XY + "m_run_neutral_01.max.fbx",
        "crouch_idle": ST + "m_crouch_idle.max.fbx",
        "crouch_in": XY + "m_crouch_in.max.fbx",
        "crouch_out": XY + "m_crouch_out.max.fbx",
        "sit_idle": ST + "m_sit_chair_idle_neutral_01.max.fbx",
        "sit_look": ST + "m_sit_chair_idle_look_around.max.fbx",
        "sit_relaxed": ST + "m_sit_chair_idle_relaxed_01.max.fbx",
        "talk": ST + "m_gestic_talk_neutral_01.max.fbx",
        "talk_b": ST + "m_gestic_talk_neutral_02.max.fbx",
        "talk_relaxed": ST + "m_gestic_talk_relaxed_01.max.fbx",
        "phone": ST + "m_cell_phone_talk_01.max.fbx",
        "text": ST + "m_cell_phone_textmessage.max.fbx",
        "newspaper": ST + "m_newspaper_hand_idle.max.fbx",
        "knock": ST + "m_knock_door.max.fbx",
        "sit_table": ST + "m_sit_table_idle_neutral_01.max.fbx",
        "sit_table_look": ST + "m_sit_table_idle_look_around.max.fbx",
        "sit_table_think": ST + "m_sit_table_gestic_thoughtful.max.fbx",
        "drink": ST + "m_drink_idle.max.fbx",
        "drinking": ST + "m_drink_drinking.max.fbx",
        "wait": ST + "m_idle_waiting_01.max.fbx",
        "wait_b": ST + "m_idle_waiting_02.max.fbx",
        "documents": ST + "m_documents_idle.max.fbx",
        "clipboard": ST + "m_documentfile_idle.max.fbx",
        "trolley": ST + "m_trolley_idle.max.fbx",
        "hold_bag": ST + "m_hold_bag_idle.max.fbx",
        "wave": ST + "m_wave_01.max.fbx",
    },
    "f": {
        "idle": ST + "f_idle_neutral_01.max.fbx",
        "idle_b": ST + "f_idle_neutral_02.max.fbx",
        "idle_c": ST + "f_idle_neutral_03.max.fbx",
        "idle_look": ST + "f_idle_look_around_01.max.fbx",
        "idle_look_b": ST + "f_idle_look_around_02.max.fbx",
        "walk": XY + "f_walk_neutral_01.max.fbx",
        "walk_slow": XY + "f_walk_stroll_01.max.fbx",
        "walk_stroll": XY + "f_walk_slow_01.max.fbx",
        "run": XY + "f_run_neutral_01.max.fbx",
        "crouch_idle": ST + "f_crouch_idle.max.fbx",
        "crouch_in": ST + "f_crouch_in.max.fbx",
        "crouch_out": ST + "f_crouch_out.max.fbx",
        "sit_idle": ST + "f_sit_chair_idle_neutral_01.max.fbx",
        "sit_look": ST + "f_sit_chair_idle_look_around.max.fbx",
        "sit_relaxed": ST + "f_sit_chair_idle_relaxed_01.max.fbx",
        "talk": ST + "f_gestic_talk_neutral_01.max.fbx",
        "talk_b": ST + "f_gestic_talk_neutral_02.max.fbx",
        "talk_relaxed": ST + "f_gestic_talk_relaxed_01.max.fbx",
        "phone": AN + "all_animations_max_motextr_xyz/f_cell_phone_talk_01.max.fbx",
        "text": ST + "f_cell_phone_textmessage.max.fbx",
        "newspaper": ST + "f_newspaper_hand_idle.max.fbx",
        "knock": ST + "f_knock_door.max.fbx",
        "documents": ST + "f_documents_idle.max.fbx",
        "clipboard": ST + "f_documentfile_idle.max.fbx",
        "sit_table": ST + "f_sit_table_idle_neutral_01.max.fbx",
        "sit_table_look": ST + "f_sit_table_idle_look_around.max.fbx",
        "sit_table_think": ST + "f_sit_table_gestic_thoughtful.max.fbx",
        "drink": ST + "f_drink_idle.max.fbx",
        "drinking": ST + "f_drink_drinking.max.fbx",
        "wait": ST + "f_idle_waiting_01.max.fbx",
        "wait_b": AN + "all_animations_max_motextr_xyz/f_idle_waiting_02.max.fbx",
        "trolley": ST + "f_trolley_idle.max.fbx",
        "hold_bag": ST + "f_hold_bag_idle_01.max.fbx",
        "wave": ST + "f_wave_01.max.fbx",
    },
}


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def magick(*a):
    subprocess.run(["convert", *a], check=True)


def find_tex(folder, name):
    """Rocketbox FBX texture paths point at the original author's machine; resolve by filename."""
    p = os.path.join(folder, "Textures", os.path.basename(name))
    return p if os.path.exists(p) else None


def convert_textures(folder, mat_prefix):
    """Return dict part -> dict(color, normal, rough[, alpha]) of converted file paths."""
    texdir = os.path.join(folder, "Textures")
    out = {}
    S = f"{args.tex}x{args.tex}"
    for f in sorted(os.listdir(texdir)):
        base, _ = os.path.splitext(f)
        dst = os.path.join(TMP, base)
        src = os.path.join(texdir, f)
        if base.endswith("_color") or base.endswith("_color_a"):
            part = base.replace("_color_a", "").replace("_color", "")
            if "opacity" in base:
                # RGBA hair / lashes card texture
                magick(src, "-resize", S, dst + ".png")
                out.setdefault(part, {})["color"] = dst + ".png"
                out[part]["alpha"] = True
            else:
                magick(src, "-alpha", "off", "-resize", S, "-quality", "92", dst + ".jpg")
                out.setdefault(part, {})["color"] = dst + ".jpg"
        elif "_normal" in base:
            part = base.replace("_normal_a", "").replace("_normal", "")
            magick(src, "-alpha", "off", "-resize", S, "-quality", "95", dst + ".jpg")
            out.setdefault(part, {})["normal"] = dst + ".jpg"
        elif "_specular" in base:
            part = base.replace("_specular_a", "").replace("_specular", "")
            # Rocketbox spec maps: bright = shiny. Map to roughness 0.92..0.35.
            magick(src, "-alpha", "off", "-colorspace", "Gray", "-resize", S,
                   "-fx", "0.92 - u*0.57", "-quality", "92", dst + "_rough.jpg")
            out.setdefault(part, {})["rough"] = dst + "_rough.jpg"
    return out


def build_material(mat, tex):
    """Rebuild a Principled material from converted textures (glTF exporter-friendly)."""
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    outn = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs[0], outn.inputs[0])
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.6
    if "color" in tex:
        img = bpy.data.images.load(tex["color"])
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = img
        nt.links.new(tn.outputs["Color"], bsdf.inputs["Base Color"])
        if tex.get("alpha"):
            nt.links.new(tn.outputs["Alpha"], bsdf.inputs["Alpha"])
            mat.surface_render_method = "DITHERED"
            try:
                mat.blend_method = "CLIP"
                mat.alpha_threshold = 0.5
            except Exception:
                pass
    if "normal" in tex:
        img = bpy.data.images.load(tex["normal"])
        img.colorspace_settings.name = "Non-Color"
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = img
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    if "rough" in tex:
        img = bpy.data.images.load(tex["rough"])
        img.colorspace_settings.name = "Non-Color"
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = img
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tn.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])


def import_character(cid):
    folder_rel, gender = CHARACTERS[cid]
    folder = os.path.join(RB, "Assets/Avatars", folder_rel)
    name = os.path.basename(folder_rel)
    bpy.ops.import_scene.fbx(filepath=os.path.join(folder, "Export", name + ".fbx"))
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    for o in list(bpy.data.objects):
        if o.type == "EMPTY":
            bpy.data.objects.remove(o)
    tex = convert_textures(folder, name)
    mesh = next(o for o in bpy.data.objects if o.type == "MESH")
    for slot in mesh.material_slots:
        m = slot.material
        # material names look like m020_body / m020_head / m020_opacity / m171_equipment
        part = m.name
        t = tex.get(part) or tex.get(part + "_a")
        if t is None:
            # fallback: match suffix
            for k, v in tex.items():
                if k.split("_", 1)[-1] == part.split("_", 1)[-1]:
                    t = v
        if t is None:
            # e.g. material f110_A_head vs textures f110_head_*: match on the last token
            for k, v in tex.items():
                if k.split("_")[-1] == part.split("_")[-1]:
                    t = v
        if t is None:
            print("WARN no textures for", part, list(tex.keys()))
            continue
        build_material(m, t)
    mesh.name = cid + "_mesh"
    arm.name = "Bip01"
    return arm, mesh, gender


def export_glb(path, animations):
    bpy.ops.export_scene.gltf(
        filepath=path,
        export_format="GLB",
        export_image_format="WEBP",
        export_image_quality=88,
        export_animations=animations,
        export_animation_mode="NLA_TRACKS",
        export_force_sampling=True,
        export_optimize_animation_size=True,
        export_anim_single_armature=True,
        export_skins=True,
        export_morph=False,
        export_yup=True,
        export_apply=False,
        export_def_bones=False,
        export_leaf_bone=False,
    )


def build_character(cid):
    reset()
    arm, mesh, gender = import_character(cid)
    if arm.animation_data:
        arm.animation_data_clear()
    out = os.path.join(OUT, cid + ".glb")
    export_glb(out, animations=False)
    print("WROTE", out, os.path.getsize(out) // 1024, "KB")


def build_anim_library(gender):
    reset()
    ref = next(c for c, (f, g) in CHARACTERS.items() if g == gender)
    arm, mesh, _ = import_character(ref)
    # skeleton-only library: drop the mesh
    bpy.data.objects.remove(mesh)
    arm.animation_data_create()
    for clip, path in ANIMS[gender].items():
        before = set(bpy.data.objects)
        acts_before = set(bpy.data.actions)
        bpy.ops.import_scene.fbx(filepath=path)
        new_objs = [o for o in bpy.data.objects if o not in before]
        src_arm = next(o for o in new_objs if o.type == "ARMATURE")
        src_act = src_arm.animation_data.action
        f0, f1 = (int(round(v)) for v in src_act.frame_range)
        # The animation FBX armatures have their own rest pose (it differs from the character
        # bind pose), so raw f-curves cannot be reused. Retarget in world space instead: drive
        # every target bone's rotation (and the root/pelvis location) from the source skeleton,
        # then bake visual transforms into a new action on the target armature.
        src_arm.matrix_world = arm.matrix_world.copy()
        names = {b.name for b in src_arm.pose.bones}
        for pb in arm.pose.bones:
            for c in list(pb.constraints):
                pb.constraints.remove(c)
            if pb.name not in names:
                continue
            c = pb.constraints.new("COPY_ROTATION")
            c.target, c.subtarget = src_arm, pb.name
            c.owner_space = c.target_space = "WORLD"
            if pb.name in ("Bip01", "Bip01 Pelvis"):
                c = pb.constraints.new("COPY_LOCATION")
                c.target, c.subtarget = src_arm, pb.name
                c.owner_space = c.target_space = "WORLD"
        bpy.ops.object.select_all(action="DESELECT")
        arm.select_set(True)
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.mode_set(mode="POSE")
        bpy.ops.pose.select_all(action="SELECT")
        arm.animation_data.action = None
        bpy.ops.nla.bake(frame_start=f0, frame_end=f1, only_selected=True, visual_keying=True,
                         clear_constraints=True, use_current_action=False, bake_types={"POSE"})
        bpy.ops.object.mode_set(mode="OBJECT")
        act = arm.animation_data.action
        slot = arm.animation_data.action_slot
        act.name = clip
        arm.animation_data.action = None
        # Push to an NLA track on the target armature.
        track = arm.animation_data.nla_tracks.new()
        track.name = clip
        strip = track.strips.new(clip, f0, act)
        try:
            strip.action_slot = slot
        except Exception as e:
            print("slot assign failed", e)
        track.mute = True
        for o in new_objs:
            bpy.data.objects.remove(o)
        for a in set(bpy.data.actions) - acts_before:
            if a is not act and a.users == 0:
                bpy.data.actions.remove(a)
        print("clip", clip, (f0, f1))
    arm.animation_data.action = None
    out = os.path.join(OUT, f"anims_{'male' if gender == 'm' else 'female'}.glb")
    export_glb(out, animations=True)
    print("WROTE", out, os.path.getsize(out) // 1024, "KB")


only = [s for s in args.only.split(",") if s]
for cid in CHARACTERS:
    if not only or cid in only:
        build_character(cid)
for g in ("m", "f"):
    if not only or ("anims_" + g) in only:
        build_anim_library(g)
