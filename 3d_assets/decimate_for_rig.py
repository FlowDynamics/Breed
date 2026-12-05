"""Decimate the 6 bipedal hero GLBs to ~42k triangles preserving UVs & PBR textures for Meshy auto-rigging (0 credits!)."""
from pathlib import Path
import bpy

ROOT = Path(r"C:\Users\frank.rueckert\Documents\GitHub\Breed\3d_assets")
MODELS = ROOT / "models"
OUT = ROOT / "rig_inputs"
OUT.mkdir(parents=True, exist_ok=True)

TARGETS = [
    "alien_stalker",
    "alien_spitter",
    "alien_brute",
    "human_marine",
    "human_pyro",
    "human_commander",
]
TARGET_TRIS = 42000

for name in TARGETS:
    src = MODELS / name / "model.glb"
    dst = OUT / f"{name}_40k.glb"
    if dst.exists() and dst.stat().st_size > 100_000:
        print(f"[SKIP] {dst}")
        continue
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(src))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    total_polys = sum(len(m.data.polygons) for m in meshes)
    ratio = min(1.0, TARGET_TRIS / max(total_polys, 1))
    print(f"[DECIMATE] {name}: {total_polys} polys -> ratio={ratio:.4f}", flush=True)
    for m in meshes:
        if len(m.data.polygons) < 500:
            continue
        mod = m.modifiers.new("Dec", "DECIMATE")
        mod.decimate_type = "COLLAPSE"
        mod.ratio = ratio
        mod.use_collapse_triangulate = True
        bpy.context.view_layer.objects.active = m
        bpy.ops.object.modifier_apply(modifier=mod.name)
    # Resize embedded 4K textures down to 2048px JPEG/WEBP so GLB stays compact (<15 MiB) for fast upload
    for img in bpy.data.images:
        if img.size[0] > 1536 or img.size[1] > 1536:
            scale = 1536.0 / max(img.size[0], img.size[1])
            img.scale(max(64, int(img.size[0] * scale)), max(64, int(img.size[1] * scale)))
    new_polys = sum(len(m.data.polygons) for m in meshes)
    bpy.ops.export_scene.gltf(
        filepath=str(dst),
        export_format="GLB",
        export_yup=True,
        export_image_format="JPEG",
        export_image_quality=88,
        export_apply=True,
    )
    print(f"[EXPORTED] {dst} ({new_polys} polys, {dst.stat().st_size / (1024*1024):.2f} MiB)", flush=True)
print("DECIMATE_ALL_DONE")
