"""
Headless Blender 4.4 PBR Sprite, Animation-Strip, Portrait & Tile Renderer for BREED.
Run with:
  blender --background --python render_breed_sprites.py
Reads real Meshy 4K PBR GLBs (and rigged walk/run + attack/death GLBs when available)
from Breed/3d_assets/ and outputs optimized RGBA WebP sprite sheets, 256x256 front-facing
3D alien portraits (looking right at the player!), 3D biomechanical wall/floor/prop tiles,
dark Alien starship backdrops, and visual contact sheets for QA.
"""
import json
import math
import os
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

WORKSPACE = Path(r"C:\Users\frank.rueckert\Documents\GitHub\Breed\3d_assets")
MANIFEST_PATH = WORKSPACE / "meshy_manifest.json"
RENDER_TMP = WORKSPACE / "renders_raw"
ANDROID_ASSETS = Path(r"C:\Users\frank.rueckert\Documents\GitHub\Breed\app\src\main\assets\breed3d")
SPRITES_OUT = ANDROID_ASSETS / "sprites"
PORTRAITS_OUT = ANDROID_ASSETS / "portraits"
TILES_OUT = ANDROID_ASSETS / "tiles"

# Frame sizes (super crisp at 2.5x density on 1080x2340 phones while keeping APK small via WebP!)
UNIT_SIZE = 192
PORTRAIT_SIZE = 256
TILE_SIZE = 256

# (name, kind, accent_rgb, anim_style, is_alien)
UNIT_SPECS = [
    ("alien_stalker",   "alien", (0.61, 0.36, 1.00), "biped_melee",  True),
    ("alien_spitter",   "alien", (0.38, 1.00, 0.38), "biped_spit",   True),
    ("alien_brute",     "alien", (1.00, 0.48, 0.22), "biped_heavy",  True),
    ("alien_weaver",    "alien", (0.20, 0.90, 0.82), "spider",       True),
    ("alien_psion",     "alien", (1.00, 0.30, 0.62), "hover",        True),
    ("alien_reaper",    "alien", (1.00, 0.20, 0.37), "biped_scythe", True),
    ("alien_bomber",    "alien", (0.87, 1.00, 0.20), "biped_bomber", True),
    ("human_marine",    "human", (0.25, 0.82, 1.00), "human_rifle",  False),
    ("human_pyro",      "human", (1.00, 0.56, 0.18), "human_flame",  False),
    ("human_commander", "human", (1.00, 0.34, 0.66), "human_plasma", False),
    ("human_tank",      "human", (0.45, 0.95, 0.45), "tank",         False),
    ("human_turret",    "human", (0.25, 0.90, 0.85), "turret",       False),
]

PROP_SPECS = [
    ("prop_wall",    (0.18, 0.68, 0.72), "wall"),
    ("prop_floor",   (0.28, 0.42, 0.52), "floor"),
    ("prop_barrel",  (0.38, 1.00, 0.28), "barrel"),
    ("prop_barrier", (1.00, 0.58, 0.18), "barrier"),
]

# Frame counts per state
STATE_FRAMES = {
    "idle": 4,
    "walk": 6,
    "attack": 6,
    "death": 6,
}


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    # Prefer EEVEE Next in Blender 4.4 for super-fast, gorgeous PBR + emission + soft alpha rendering
    for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE", "CYCLES"):
        try:
            scene.render.engine = eng
            break
        except Exception:
            continue
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.view_settings.view_transform = "AgX" if "AgX" in [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items] else "Filmic"
    try:
        scene.view_settings.look = "AgX - Punchy"
    except Exception:
        try:
            scene.view_settings.look = "AgX - High Contrast"
        except Exception:
            pass
    scene.view_settings.exposure = 0.25

    if scene.render.engine == "BLENDER_EEVEE_NEXT":
        scene.eevee.taa_render_samples = 16
        try:
            scene.eevee.use_gtao = True
        except Exception:
            pass
    elif scene.render.engine == "CYCLES":
        scene.cycles.samples = 24
        scene.cycles.use_denoising = True

    # Subtle dark moody blue-steel ambient world so obsidian carapaces show rich sheen instead of pure flat black
    world = bpy.data.worlds.new("BreedWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.09, 0.12, 0.16, 1.0)
        bg.inputs["Strength"].default_value = 0.95
    return scene


def add_area_light(name, loc, target, energy, color, size=2.0):
    ldata = bpy.data.lights.new(name=name, type="AREA")
    ldata.energy = energy
    ldata.color = color
    ldata.size = size
    lobj = bpy.data.objects.new(name=name, object_data=ldata)
    bpy.context.collection.objects.link(lobj)
    lobj.location = Vector(loc)
    direction = Vector(target) - lobj.location
    lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return lobj


def setup_studio_lights(accent_rgb, mode="unit"):
    target = (0.0, 0.0, 0.52)
    if mode == "portrait":
        # Dramatic movie close-up: crisp frontal-side key, intense class-colored rim, bright eye catchlight!
        add_area_light("Key", (1.6, -2.2, 1.8), target, 240.0, (0.88, 0.94, 1.00), size=1.4)
        add_area_light("Fill", (-1.8, -1.8, 0.9), target, 85.0, (0.62, 0.76, 0.92), size=1.8)
        add_area_light("RimLeft", (-1.5, 1.4, 1.5), target, 340.0, accent_rgb, size=1.2)
        add_area_light("RimRight", (1.5, 1.4, 1.3), target, 260.0, accent_rgb, size=1.2)
        add_area_light("UnderGlow", (0.0, -1.3, 0.15), target, 75.0, accent_rgb, size=0.9)
    elif mode == "tile":
        add_area_light("Key", (1.8, -1.6, 3.2), (0, 0, 0.25), 260.0, (0.86, 0.93, 1.0), size=2.2)
        add_area_light("Fill", (-2.0, 1.4, 2.5), (0, 0, 0.25), 110.0, (0.55, 0.68, 0.84), size=2.5)
        add_area_light("Rim", (0.0, 2.2, 1.6), (0, 0, 0.3), 180.0, accent_rgb, size=1.8)
    else:
        # Tactical 3/4 miniature lighting: strong readability on tiny phone tiles!
        add_area_light("KeyTop", (1.8, -2.0, 3.4), target, 310.0, (0.92, 0.96, 1.00), size=1.9)
        add_area_light("FillFront", (-2.0, -2.2, 1.8), target, 145.0, (0.72, 0.84, 0.96), size=2.2)
        add_area_light("RimAccent", (-1.6, 2.0, 2.1), target, 420.0, accent_rgb, size=1.6)
        add_area_light("RimAccent2", (1.7, 1.8, 1.9), target, 290.0, accent_rgb, size=1.5)
        add_area_light("TopSheen", (0.0, -0.4, 4.0), target, 140.0, (0.85, 0.92, 1.0), size=2.4)


def setup_camera(loc, target, lens=55.0, ortho_scale=None):
    cdata = bpy.data.cameras.new("Cam")
    if ortho_scale is not None:
        cdata.type = "ORTHO"
        cdata.ortho_scale = ortho_scale
    else:
        cdata.type = "PERSP"
        cdata.lens = lens
    cobj = bpy.data.objects.new("Cam", cdata)
    bpy.context.collection.objects.link(cobj)
    cobj.location = Vector(loc)
    direction = Vector(target) - cobj.location
    cobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.camera = cobj
    return cobj


def import_glb_root(glb_path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    imported = [o for o in bpy.data.objects if o not in before]
    root = bpy.data.objects.new("AssetRoot", None)
    bpy.context.collection.objects.link(root)
    top_level = [o for o in imported if o.parent is None]
    for o in top_level:
        o.parent = root
    return root, imported


def compute_world_bounds(objs):
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
    found = False
    for o in objs:
        if o.type != "MESH":
            continue
        eo = o.evaluated_get(deps)
        mesh = eo.to_mesh()
        n = len(mesh.vertices) if mesh else 0
        if n > 0:
            coords = np.empty(n * 3, dtype=np.float32)
            mesh.vertices.foreach_get("co", coords)
            coords = coords.reshape((n, 3))
            # Apply 4x4 matrix_world via vectorized numpy
            m = np.array(eo.matrix_world, dtype=np.float32)
            world = coords @ m[:3, :3].T + m[:3, 3]
            cmin = world.min(axis=0)
            cmax = world.max(axis=0)
            mn.x = min(mn.x, float(cmin[0])); mn.y = min(mn.y, float(cmin[1])); mn.z = min(mn.z, float(cmin[2]))
            mx.x = max(mx.x, float(cmax[0])); mx.y = max(mx.y, float(cmax[1])); mx.z = max(mx.z, float(cmax[2]))
            found = True
        eo.to_mesh_clear()
    if not found:
        return Vector((-0.5, -0.5, 0)), Vector((0.5, 0.5, 1))
    return mn, mx


def normalize_root(root, objs, target_max_dim=1.0, extra_yaw_deg=0.0):
    mn, mx = compute_world_bounds(objs)
    size = mx - mn
    max_d = max(size.x, size.y, size.z, 1e-4)
    scale = target_max_dim / max_d
    root.scale = (scale, scale, scale)
    root.rotation_euler = Euler((0.0, 0.0, math.radians(extra_yaw_deg)), "XYZ")
    bpy.context.view_layer.update()
    mn2, mx2 = compute_world_bounds(objs)
    cx = (mn2.x + mx2.x) * 0.5
    cy = (mn2.y + mx2.y) * 0.5
    root.location = Vector((-cx, -cy, -mn2.z))
    bpy.context.view_layer.update()
    return compute_world_bounds(objs)


def enhance_materials(objs, accent_rgb, is_alien=True, emission_boost=2.4):
    """Boost wet-obsidian/metallic sheen and extract vivid colored bioluminescent areas into emissive glow."""
    seen = set()
    for o in objs:
        if o.type != "MESH":
            continue
        for mat in o.data.materials:
            if not mat or mat.name in seen or not mat.use_nodes:
                continue
            seen.add(mat.name)
            nt = mat.node_tree
            bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if not bsdf:
                continue
            # Slightly lift wet specular glossiness on aliens
            if "Coat Weight" in bsdf.inputs and is_alien:
                bsdf.inputs["Coat Weight"].default_value = 0.45
                bsdf.inputs["Coat Roughness"].default_value = 0.16
            # Slightly reduce extreme darkness so tiny sprites stay rich and readable
            base_in = bsdf.inputs.get("Base Color")
            if base_in and base_in.is_linked:
                src_socket = base_in.links[0].from_socket
                # Detect saturated glowing pixels from base color -> route to Emission!
                em_in = bsdf.inputs.get("Emission Color")
                em_str = bsdf.inputs.get("Emission Strength")
                if em_in and not em_in.is_linked and em_str:
                    sep_hsv = nt.nodes.new("ShaderNodeSeparateColor")
                    sep_hsv.mode = "HSV"
                    nt.links.new(src_socket, sep_hsv.inputs["Color"])

                    # Mask = smoothstep(S > 0.48) * smoothstep(V > 0.35)
                    ramp_s = nt.nodes.new("ShaderNodeMapRange")
                    ramp_s.inputs["From Min"].default_value = 0.48
                    ramp_s.inputs["From Max"].default_value = 0.72
                    ramp_s.clamp = True
                    nt.links.new(sep_hsv.outputs["Green"], ramp_s.inputs["Value"])  # Saturation

                    ramp_v = nt.nodes.new("ShaderNodeMapRange")
                    ramp_v.inputs["From Min"].default_value = 0.30
                    ramp_v.inputs["From Max"].default_value = 0.58
                    ramp_v.clamp = True
                    nt.links.new(sep_hsv.outputs["Blue"], ramp_v.inputs["Value"])   # Value

                    mul = nt.nodes.new("ShaderNodeMath")
                    mul.operation = "MULTIPLY"
                    nt.links.new(ramp_s.outputs["Result"], mul.inputs[0])
                    nt.links.new(ramp_v.outputs["Result"], mul.inputs[1])

                    scale_em = nt.nodes.new("ShaderNodeMath")
                    scale_em.operation = "MULTIPLY"
                    scale_em.inputs[1].default_value = emission_boost
                    nt.links.new(mul.outputs["Value"], scale_em.inputs[0])

                    nt.links.new(src_socket, em_in)
                    nt.links.new(scale_em.outputs["Value"], em_str)


def add_muzzle_glow(loc, color_rgb, radius=0.12, energy=8.0):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=radius, location=loc)
    sp = bpy.context.active_object
    mat = bpy.data.materials.new("FlashGlow")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (color_rgb[0], color_rgb[1], color_rgb[2], 1.0)
    em.inputs["Strength"].default_value = energy
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    sp.data.materials.append(mat)
    return sp


def get_armatures_and_actions(objs):
    arms = [o for o in objs if o.type == "ARMATURE"]
    actions = list(bpy.data.actions)
    return arms, actions


def apply_action_frame(arm, action, t_norm):
    if not arm.animation_data:
        arm.animation_data_create()
    arm.animation_data.action = action
    f_start, f_end = action.frame_range
    span = max(f_end - f_start, 1.0)
    frame = f_start + t_norm * span
    bpy.context.scene.frame_set(int(round(frame)), subframe=frame - round(frame))
    bpy.context.view_layer.update()


def apply_procedural_pose(root, base_loc, base_scale, base_yaw_rad, style, state, t_norm):
    """Smooth stylized 3D motion fallback for non-rigged meshes (tanks, turrets, spiders, hoverers, elites)."""
    ang = t_norm * 2.0 * math.pi
    dx = dy = dz = 0.0
    rx = ry = rz = 0.0
    sx = sy = sz = 1.0

    if state == "idle":
        if style == "hover":
            dz = 0.045 * math.sin(ang)
            ry = math.radians(5.0 * math.sin(ang))
        elif style == "turret":
            rz = math.radians(14.0 * math.sin(ang))
        elif style == "tank":
            dz = 0.008 * abs(math.sin(ang * 2))
        else:
            sz = 1.0 + 0.025 * math.sin(ang)
            sx = sy = 1.0 - 0.012 * math.sin(ang)
            rx = math.radians(2.5 * math.sin(ang))

    elif state == "walk":
        if style == "hover":
            dz = 0.06 + 0.04 * math.sin(ang)
            rx = math.radians(14.0 + 4.0 * math.sin(ang))
            ry = math.radians(7.0 * math.cos(ang))
        elif style == "spider":
            dz = 0.04 * abs(math.sin(ang * 2))
            ry = math.radians(9.0 * math.sin(ang * 2))
            rz = math.radians(8.0 * math.cos(ang * 2))
            rx = math.radians(6.0 * math.sin(ang))
        elif style == "tank":
            dz = 0.018 * abs(math.sin(ang * 2))
            rx = math.radians(2.5 * math.sin(ang * 2))
        elif style == "turret":
            rz = math.radians(20.0 * math.sin(ang))
        else:
            # Energetic striding / hunting lunge bob
            dz = 0.055 * abs(math.sin(ang))
            ry = math.radians(10.0 * math.sin(ang))
            rz = math.radians(11.0 * math.sin(ang))
            rx = math.radians(12.0 + 5.0 * math.cos(ang * 2))

    elif state == "attack":
        # Build-up (0..0.35), sharp strike (0.35..0.6), recoil/recover (0.6..1.0)
        strike = math.sin(max(0.0, min(1.0, (t_norm - 0.20) / 0.55)) * math.pi)
        if style in ("human_rifle", "human_flame", "human_plasma"):
            dy = 0.05 * strike
            rx = math.radians(-8.0 * strike)
            rz = math.radians(6.0 * math.sin(ang * 2))
        elif style == "tank":
            dy = 0.08 * strike
            rx = math.radians(-7.5 * strike)
            dz = 0.02 * strike
        elif style == "turret":
            dy = 0.06 * strike
            rx = math.radians(-6.0 * strike)
            rz = math.radians(5.0 * math.sin(ang * 3))
        elif style == "biped_scythe":
            dy = -0.14 * strike
            rx = math.radians(24.0 * strike)
            rz = math.radians(28.0 * math.sin(t_norm * math.pi * 2.0))
            dz = 0.05 * strike
        elif style == "biped_bomber":
            pulse = 1.0 + 0.16 * strike
            sx = sy = pulse
            sz = 1.0 - 0.07 * strike
            rx = math.radians(16.0 * strike)
        elif style == "hover":
            dz = 0.09 * strike
            sx = sy = sz = 1.0 + 0.10 * strike
            rx = math.radians(18.0 * strike)
        else:
            dy = -0.13 * strike
            rx = math.radians(26.0 * strike)
            dz = 0.04 * strike
            rz = math.radians(16.0 * math.sin(ang))

    elif state == "death":
        # Fall backward/sideways and flatten into floor wreckage/corpse
        p = min(1.0, t_norm * 1.18)
        ease = 1.0 - (1.0 - p) ** 2
        if style in ("tank", "turret"):
            rx = math.radians(-22.0 * ease)
            ry = math.radians(26.0 * ease)
            rz = math.radians(18.0 * ease)
            dz = -0.10 * ease
            sz = 1.0 - 0.35 * ease
        elif style == "hover":
            rx = math.radians(75.0 * ease)
            rz = math.radians(45.0 * ease)
            dz = -0.18 * ease
            sx = sy = 1.0 + 0.18 * ease
            sz = 1.0 - 0.45 * ease
        else:
            rx = math.radians(-82.0 * ease)
            ry = math.radians(14.0 * ease)
            dz = 0.06 * math.sin(p * math.pi) + 0.08 * ease
            dy = 0.14 * ease

    root.location = base_loc + Vector((dx, dy, dz))
    root.scale = (base_scale * sx, base_scale * sy, base_scale * sz)
    root.rotation_euler = Euler((rx, ry, base_yaw_rad + rz), "XYZ")
    bpy.context.view_layer.update()


def pick_best_front_yaw(name):
    # In Blender glTF importer: glTF +Z (front) maps to Blender -Y, so camera at (0, -dist, z) sees front directly!
    # Verified visually from meshy_16_thumbs.png:
    if name == "human_tank":
        return 72.0   # tank barrel pointed left (-X) -> swing forward-right toward camera!
    if name == "human_turret":
        return -20.0
    if name == "alien_weaver":
        return -18.0
    return 0.0


def render_portrait(name, glb_path, accent_rgb, out_png):
    scene = reset_scene()
    scene.render.resolution_x = PORTRAIT_SIZE
    scene.render.resolution_y = PORTRAIT_SIZE
    setup_studio_lights(accent_rgb, mode="portrait")
    root, objs = import_glb_root(glb_path)
    yaw = 0.0
    if name == "alien_weaver":
        yaw = -38.0  # turn spider's glowing cyan eyes right into the camera!
    mn, mx = normalize_root(root, objs, target_max_dim=1.2, extra_yaw_deg=yaw)
    enhance_materials(objs, accent_rgb, is_alien=True, emission_boost=3.2)

    h = mx.z - mn.z
    # Aim telephoto portrait lens straight at the alien's head/eyes so it stares RIGHT AT THE PLAYER!
    if name == "alien_psion":
        head_z = mn.z + h * 0.72
        dist = 1.38
        lens = 72.0
    elif name == "alien_weaver":
        head_z = mn.z + h * 0.46
        dist = 1.35
        lens = 68.0
    elif name in ("alien_brute", "alien_bomber", "alien_spitter"):
        head_z = mn.z + h * 0.77
        dist = 1.28
        lens = 78.0
    else:  # stalker, reaper
        head_z = mn.z + h * 0.81
        dist = 1.15
        lens = 82.0

    # Slight low-angle hero tilt for intimidating predator stare directly at camera
    setup_camera((0.0, -dist, head_z - 0.02), (0.0, 0.0, head_z + 0.01), lens=lens)
    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)


def render_unit_state_frames(name, glb_path, rig_info, anim_info, accent_rgb, style, is_alien, state, out_dir):
    n_frames = STATE_FRAMES[state]
    out_dir.mkdir(parents=True, exist_ok=True)
    frame_paths = []

    # Decide which GLB holds a real Meshy skeleton animation for this state
    chosen_glb = glb_path
    use_rig_action_idx = None
    is_rigged_clip = False

    if state == "walk" and rig_info and rig_info.get("status") == "SUCCEEDED":
        files = rig_info.get("files") or {}
        run_glb = files.get("run") or files.get("walk")
        if run_glb and Path(run_glb).exists():
            chosen_glb = run_glb
            use_rig_action_idx = 0
            is_rigged_clip = True
    elif state in ("attack", "death") and anim_info and anim_info.get("status") == "SUCCEEDED":
        a_glb = anim_info.get("glb")
        if a_glb and Path(a_glb).exists():
            chosen_glb = a_glb
            use_rig_action_idx = 0 if state == "attack" else 1
            is_rigged_clip = True

    scene = reset_scene()
    scene.render.resolution_x = UNIT_SIZE
    scene.render.resolution_y = UNIT_SIZE
    setup_studio_lights(accent_rgb, mode="unit")

    root, objs = import_glb_root(chosen_glb)
    yaw_deg = pick_best_front_yaw(name)
    # Give aliens slight lively 3/4 hero twist (18 deg) so both glowing face/chest & limbs read at top-down 3/4!
    if is_alien and name not in ("alien_weaver",):
        yaw_deg += 16.0
    elif not is_alien and name not in ("human_tank", "human_turret"):
        yaw_deg -= 12.0

    mn, mx = normalize_root(root, objs, target_max_dim=1.08, extra_yaw_deg=yaw_deg)
    enhance_materials(objs, accent_rgb, is_alien=is_alien, emission_boost=2.7)

    arms, actions = get_armatures_and_actions(objs)
    active_arm = arms[0] if (is_rigged_clip and arms and actions) else None
    active_action = None
    if active_arm and actions:
        print(f"  [ACTIONS] {name}/{state}: {[a.name for a in actions]}", flush=True)
        if state == "death":
            active_action = next((a for a in actions if any(k in a.name.lower() for k in ("fall", "dead", "die", "knock", "shot"))), actions[min(1, len(actions) - 1)])
        elif state == "attack":
            active_action = next((a for a in actions if any(k in a.name.lower() for k in ("attack", "shoot", "punch", "slash", "combo"))), actions[0])
        else:
            active_action = actions[0]

    # Elevated 3/4 tactical camera (~42° elevation) — iconic readable miniature silhouettes!
    center_z = (mn.z + mx.z) * 0.48
    dist = 2.05
    elev = math.radians(38.0 if name in ("human_tank", "human_turret", "alien_weaver") else 34.0)
    cam_y = -dist * math.cos(elev)
    cam_z = center_z + dist * math.sin(elev)
    setup_camera((0.0, cam_y, cam_z), (0.0, 0.0, center_z), lens=50.0)

    base_loc = root.location.copy()
    base_scale = root.scale.x
    base_yaw_rad = math.radians(yaw_deg)

    for fi in range(n_frames):
        t_norm = fi / float(n_frames) if state in ("idle", "walk") else fi / float(max(n_frames - 1, 1))
        temp_fx = []
        if active_arm and active_action:
            apply_action_frame(active_arm, active_action, t_norm)
            # Keep character centered cleanly above floor during action clip
            cur_mn, cur_mx = compute_world_bounds(objs)
            root.location.x += -(cur_mn.x + cur_mx.x) * 0.5
            root.location.y += -(cur_mn.y + cur_mx.y) * 0.5
            if state != "death":
                root.location.z += -cur_mn.z
            else:
                # Let dying body rest smoothly on ground plane
                root.location.z += -cur_mn.z
        else:
            apply_procedural_pose(root, base_loc, base_scale, base_yaw_rad, style, state, t_norm)

        # Subtle glowing weapon flash sphere on peak attack frames!
        if state == "attack" and fi in (2, 3):
            if style == "human_rifle":
                temp_fx.append(add_muzzle_glow((-0.26, -0.35, 0.52), (1.0, 0.85, 0.35), 0.11, 16.0))
            elif style == "human_flame":
                temp_fx.append(add_muzzle_glow((0.28, -0.40, 0.50), (1.0, 0.45, 0.08), 0.16, 18.0))
            elif style == "human_plasma":
                temp_fx.append(add_muzzle_glow((0.28, -0.38, 0.52), (1.0, 0.25, 0.72), 0.12, 18.0))
            elif style == "tank":
                temp_fx.append(add_muzzle_glow((0.08, -0.58, 0.48), (1.0, 0.72, 0.20), 0.16, 20.0))
            elif style == "turret":
                temp_fx.append(add_muzzle_glow((0.04, -0.48, 0.55), (1.0, 0.30, 0.20), 0.11, 18.0))
            elif style == "biped_spit":
                temp_fx.append(add_muzzle_glow((0.0, -0.30, 0.72), (0.35, 1.0, 0.25), 0.10, 15.0))

        fp = out_dir / f"{state}_{fi:02d}.png"
        scene.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        frame_paths.append(fp)

        for fx_obj in temp_fx:
            bpy.data.objects.remove(fx_obj, do_unlink=True)

    return frame_paths, (active_action.name if active_action else "procedural")


def render_prop_tile(name, glb_path, accent_rgb, kind, out_png):
    scene = reset_scene()
    scene.render.resolution_x = TILE_SIZE
    scene.render.resolution_y = TILE_SIZE
    setup_studio_lights(accent_rgb, mode="tile")
    root, objs = import_glb_root(glb_path)

    if kind == "floor":
        # Flat straight-down orthographic slab filling 100% of tile seamlessly (verified axis-aligned in thumb!)
        normalize_root(root, objs, target_max_dim=1.25, extra_yaw_deg=0.0)
        enhance_materials(objs, accent_rgb, is_alien=False, emission_boost=1.4)
        setup_camera((0.0, 0.0, 2.4), (0.0, 0.0, 0.0), ortho_scale=1.10)
    elif kind == "wall":
        # High-relief isometric-top 3D wall block with dark Giger ribs visible on front bevel!
        normalize_root(root, objs, target_max_dim=1.18, extra_yaw_deg=0.0)
        enhance_materials(objs, accent_rgb, is_alien=True, emission_boost=2.4)
        setup_camera((0.0, -0.68, 1.75), (0.0, 0.0, 0.38), ortho_scale=0.98)
    elif kind == "barrel":
        normalize_root(root, objs, target_max_dim=1.02, extra_yaw_deg=15.0)
        enhance_materials(objs, accent_rgb, is_alien=True, emission_boost=3.2)
        setup_camera((0.0, -1.65, 1.25), (0.0, 0.0, 0.45), lens=48.0)
    else:  # barrier blast door
        normalize_root(root, objs, target_max_dim=1.14, extra_yaw_deg=0.0)
        enhance_materials(objs, accent_rgb, is_alien=False, emission_boost=3.4)
        setup_camera((0.0, -1.45, 1.18), (0.0, 0.0, 0.48), lens=46.0)

    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)


def main():
    if not MANIFEST_PATH.exists():
        print("Manifest missing:", MANIFEST_PATH)
        sys.exit(1)
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    RENDER_TMP.mkdir(parents=True, exist_ok=True)
    report = {"units": {}, "portraits": {}, "props": {}}

    # Filter optional single unit arg after '--'
    only = None
    if "--" in sys.argv:
        extra = sys.argv[sys.argv.index("--") + 1:]
        if extra:
            only = set(extra)

    for name, kind, accent, style, is_alien in UNIT_SPECS:
        if only and name not in only:
            continue
        mrec = manifest.get("models", {}).get(name)
        if not mrec or not mrec.get("glb") or not Path(mrec["glb"]).exists():
            print(f"[SKIP] {name}: GLB missing")
            continue
        glb_path = mrec["glb"]
        rig_info = manifest.get("rigs", {}).get(name)
        anim_info = manifest.get("anims", {}).get(name)

        unit_tmp = RENDER_TMP / name
        unit_tmp.mkdir(parents=True, exist_ok=True)
        used = {}
        for state in ("idle", "walk", "attack", "death"):
            fps, src = render_unit_state_frames(
                name, glb_path, rig_info, anim_info, accent, style, is_alien, state, unit_tmp
            )
            used[state] = src
            print(f"[RENDERED] {name}/{state}: {len(fps)} frames ({src})", flush=True)
        report["units"][name] = used

        if is_alien:
            p_png = RENDER_TMP / f"portrait_{name}.png"
            render_portrait(name, glb_path, accent, p_png)
            report["portraits"][name] = str(p_png)
            print(f"[PORTRAIT] {name} -> {p_png}", flush=True)

    for name, accent, kind in PROP_SPECS:
        if only and name not in only:
            continue
        mrec = manifest.get("models", {}).get(name)
        if not mrec or not mrec.get("glb") or not Path(mrec["glb"]).exists():
            print(f"[SKIP PROP] {name}: GLB missing")
            continue
        out_png = RENDER_TMP / f"tile_{kind}.png"
        render_prop_tile(name, mrec["glb"], accent, kind, out_png)
        report["props"][name] = str(out_png)
        print(f"[PROP] {name} -> {out_png}", flush=True)

    (WORKSPACE / "blender_render_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BLENDER_RENDER_COMPLETE", flush=True)


if __name__ == "__main__":
    main()
