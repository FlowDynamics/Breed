"""Fast targeted Blender 4.4 polish pass (~90s):
1) Darker moody horror portraits (deep obsidian + rich glowing eyes, centered WEAVER & STALKER headroom)
2) Steeper Giger biomechanical WALL tile showing full ribs & teal vent
3) Re-render attack frames for the 6 units WITHOUT the opaque white muzzle-glow spheres!
"""
import json
import math
import sys
from pathlib import Path
import bpy
from mathutils import Euler, Vector

sys.path.insert(0, str(Path(__file__).parent))
import render_breed_sprites as rbs

manifest = json.loads(rbs.MANIFEST_PATH.read_text(encoding="utf-8"))

# 1. Moody darker horror portraits (rich glossy dark obsidian + vivid colored bioluminescence!)
PORTRAIT_CFG = {
    "alien_stalker": ((0.61, 0.36, 1.00),  0.0, 0.77, 1.38, 70.0),
    "alien_spitter": ((0.38, 1.00, 0.38),  0.0, 0.74, 1.42, 72.0),
    "alien_brute":   ((1.00, 0.48, 0.22),  0.0, 0.75, 1.42, 72.0),
    "alien_weaver":  ((0.20, 0.90, 0.82), 52.0, 0.40, 1.42, 62.0),
    "alien_psion":   ((1.00, 0.30, 0.62),  0.0, 0.71, 1.46, 68.0),
    "alien_reaper":  ((1.00, 0.20, 0.37),  0.0, 0.77, 1.32, 74.0),
    "alien_bomber":  ((0.87, 1.00, 0.20),  0.0, 0.75, 1.42, 70.0),
}

for name, (accent, yaw, h_frac, dist, lens) in PORTRAIT_CFG.items():
    glb = manifest["models"][name]["glb"]
    scene = rbs.reset_scene()
    scene.view_settings.exposure = -0.55
    bg = scene.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.04, 0.06, 0.09, 1.0)
        bg.inputs["Strength"].default_value = 0.55
    scene.render.resolution_x = rbs.PORTRAIT_SIZE
    scene.render.resolution_y = rbs.PORTRAIT_SIZE

    target = (0.0, 0.0, 0.55)
    rbs.add_area_light("Key", (1.5, -2.3, 1.6), target, 105.0, (0.85, 0.92, 1.0), size=1.4)
    rbs.add_area_light("Fill", (-1.8, -1.9, 0.8), target, 36.0, (0.50, 0.65, 0.85), size=1.8)
    rbs.add_area_light("RimL", (-1.4, 1.4, 1.4), target, 240.0, accent, size=1.1)
    rbs.add_area_light("RimR", (1.4, 1.4, 1.2), target, 200.0, accent, size=1.1)

    root, objs = rbs.import_glb_root(glb)
    mn, mx = rbs.normalize_root(root, objs, target_max_dim=1.2, extra_yaw_deg=yaw)
    rbs.enhance_materials(objs, accent, is_alien=True, emission_boost=2.0)

    head_z = mn.z + (mx.z - mn.z) * h_frac
    cx = (mn.x + mx.x) * 0.5
    if name == "alien_weaver":
        # Center directly on the front cyan eye head
        rbs.setup_camera((0.18, -dist, head_z + 0.08), (0.06, -0.18, head_z), lens=lens)
    else:
        rbs.setup_camera((cx, -dist, head_z - 0.02), (cx, 0.0, head_z), lens=lens)
    out_png = rbs.RENDER_TMP / f"portrait_{name}.png"
    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)
    print(f"[POLISHED PORTRAIT] {name}", flush=True)

# 2. Steeper WALL tile showing full H.R. Giger biomechanical ribs & teal emergency vent!
scene = rbs.reset_scene()
scene.view_settings.exposure = -0.20
scene.render.resolution_x = rbs.TILE_SIZE
scene.render.resolution_y = rbs.TILE_SIZE
rbs.setup_studio_lights((0.18, 0.72, 0.78), mode="tile")
root, objs = rbs.import_glb_root(manifest["models"]["prop_wall"]["glb"])
rbs.normalize_root(root, objs, target_max_dim=1.18, extra_yaw_deg=0.0)
rbs.enhance_materials(objs, (0.18, 0.72, 0.78), is_alien=True, emission_boost=2.4)
rbs.setup_camera((0.0, -1.55, 0.92), (0.0, 0.0, 0.42), ortho_scale=0.88)
scene.render.filepath = str(rbs.RENDER_TMP / "tile_wall.png")
bpy.ops.render.render(write_still=True)
print("[POLISHED WALL]", flush=True)

# 3. Re-render ONLY attack frames for the 6 units WITHOUT white muzzle spheres!
# Disable add_muzzle_glow in-memory cleanly:
def no_glow(*args, **kwargs):
    bpy.ops.object.empty_add(location=(0, 0, -10))
    return bpy.context.active_object
rbs.add_muzzle_glow = no_glow

ATTACK_FIX = {"alien_spitter", "human_marine", "human_pyro", "human_commander", "human_tank", "human_turret"}
for name, kind, accent, style, is_alien in rbs.UNIT_SPECS:
    if name not in ATTACK_FIX:
        continue
    glb = manifest["models"][name]["glb"]
    rig_info = manifest.get("rigs", {}).get(name)
    anim_info = manifest.get("anims", {}).get(name)
    rbs.render_unit_state_frames(
        name, glb, rig_info, anim_info, accent, style, is_alien, "attack", rbs.RENDER_TMP / name
    )
    print(f"[POLISHED ATTACK] {name}", flush=True)

print("POLISH_PASS_COMPLETE", flush=True)
