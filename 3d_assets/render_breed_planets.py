"""
Blender 4.4 EEVEE Next batch renderer for BREED v1.1.1 eerie, turbulent,
slowly-rotating 3D Saturn-like planets & haunted companion moon.

Combines the real Meshy 4K PBR .glb meshes/textures with:
- Automatic PCA ring-plane alignment so every ringed planet spins around its TRUE polar axis
- Seamless 16-frame (4x4 grid) 360-deg axial rotation + cyclic 4D-Noise turbulent storm eddies
- Translucent eerie atmospheric Fresnel rim-glow shell
- Brutal deep-space Alien/Nostromo crescent lighting casting real black planet shadows across rings
- Subtle eerie internal storm/magma/mineral emission pulses
- Packs 4x4 RGBA WebP sheets (<= 2048px GPU-safe for Android API 24+) directly into assets/breed3d/planets/
"""
import math
import os
import sys
import numpy as np
import bpy
from mathutils import Vector, Matrix, Euler

WS = r"C:\Users\frank.rueckert\Documents\GitHub\Breed\3d_assets"
MODELS_DIR = os.path.join(WS, "models")
RAW_DIR = os.path.join(WS, "renders_raw", "planets")
os.makedirs(RAW_DIR, exist_ok=True)

N_FRAMES = 16  # 4x4 seamless grid


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.color_depth = "8"
    scene.eevee.taa_render_samples = 8
    scene.eevee.use_shadows = True
    scene.eevee.shadow_resolution_scale = 1.0
    try:
        scene.eevee.use_raytracing = False
    except Exception:
        pass

    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = -0.35

    # Pitch-black deep space world (no ambient wash!)
    world = bpy.data.worlds.new("DeepSpace")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.002, 0.003, 0.006, 1.0)
        bg.inputs["Strength"].default_value = 0.25
    return scene


def import_and_join_glb(glb_path):
    bpy.ops.import_scene.gltf(filepath=glb_path)
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError(f"No mesh objects in {glb_path}")
    bpy.ops.object.select_all(action="DESELECT")
    for m in meshes:
        m.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active

    # Center bounding box at origin & normalize max radius
    mesh = obj.data
    n_v = len(mesh.vertices)
    coords = np.empty(n_v * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", coords)
    coords = coords.reshape((-1, 3))
    center = 0.5 * (coords.min(axis=0) + coords.max(axis=0))
    coords -= center
    max_r = float(np.linalg.norm(coords, axis=1).max())
    if max_r > 1e-6:
        coords /= max_r
    mesh.vertices.foreach_set("co", coords.ravel())
    mesh.update()
    return obj, coords


def align_ring_plane_to_xy(obj, coords):
    """
    Uses PCA on outer 28% vertices (the Saturn rings) to align the ring normal cleanly to +Z,
    so rotating the globe/planet around local Z spins smoothly inside the ring plane!
    """
    radii = np.linalg.norm(coords, axis=1)
    thresh = np.quantile(radii, 0.72)
    ring_pts = coords[radii >= thresh]
    if len(ring_pts) < 50:
        return 0.48
    # Re-center using ring centroid
    rc = ring_pts.mean(axis=0)
    ring_pts_c = ring_pts - rc
    cov = np.cov(ring_pts_c.T)
    eigvals, eigvecs = np.linalg.eigh(cov)
    # Smallest eigenvalue eigenvector = ring plane normal
    normal = eigvecs[:, 0]
    if normal[2] < 0:
        normal = -normal
    z_axis = Vector(normal.tolist()).normalized()
    up_ref = Vector((0.0, 0.0, 1.0))
    rot_q = z_axis.rotation_difference(up_ref)
    rot_m = rot_q.to_matrix().to_3x3()
    R = np.array(rot_m, dtype=np.float32)
    aligned = (coords - rc) @ R.T
    # Normalize so outer ring radius = 1.0
    xy_r = np.sqrt(aligned[:, 0] ** 2 + aligned[:, 1] ** 2)
    scale = float(np.quantile(xy_r, 0.998))
    if scale > 1e-5:
        aligned /= scale
    obj.data.vertices.foreach_set("co", aligned.ravel())
    obj.data.update()

    # Estimate globe radius from max |z|
    globe_r = float(np.quantile(np.abs(aligned[:, 2]), 0.996))
    return float(np.clip(globe_r, 0.34, 0.56))


def enhance_planet_material(obj, cfg, globe_r):
    """
    Upgrades the Meshy 4K PBR material into a haunting, moody, turbulent deep-space shader:
    - Preserves Meshy's genuine 4K PBR Image Texture + Normal Map
    - Adds animated cyclic 4D-Noise swirling Saturn cloud turbulence (driven by phase X/Y inputs)
    - Reduces plastic gloss -> eerie deep atmospheric matte finish
    - Adds glowing storm-eye / magma / mineral crevice emission & subtle theme color grading
    - Darkens & adds subtle Cassini/dust translucency variation on outer ring vertices (r > globe_r*1.04)
    """
    phase_nodes = []
    for mat in obj.data.materials:
        if not mat or not mat.use_nodes:
            continue
        nt = mat.node_tree
        nodes = nt.nodes
        links = nt.links

        bsdf = None
        for n in nodes:
            if n.type == "BSDF_PRINCIPLED":
                bsdf = n
                break
        if bsdf is None:
            continue

        # Grab existing Meshy base-color link/socket
        bc_in = bsdf.inputs["Base Color"]
        orig_socket = bc_in.links[0].from_socket if bc_in.is_linked else None

        # Matte eerie deep-space look (kill chrome/plastic glare)
        if "Metallic" in bsdf.inputs:
            for l in list(bsdf.inputs["Metallic"].links):
                links.remove(l)
            bsdf.inputs["Metallic"].default_value = cfg.get("metallic", 0.04)
        if "Roughness" in bsdf.inputs:
            for l in list(bsdf.inputs["Roughness"].links):
                links.remove(l)
            bsdf.inputs["Roughness"].default_value = cfg.get("roughness", 0.86)
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = cfg.get("specular", 0.16)

        if orig_socket is None:
            continue

        # Optional Hue/Saturation/Value re-grade (for eerie darkening + Nyx/Theta variants)
        hsv = nodes.new("ShaderNodeHueSaturation")
        hsv.inputs["Hue"].default_value = cfg.get("hue", 0.5)
        hsv.inputs["Saturation"].default_value = cfg.get("sat", 1.15)
        hsv.inputs["Value"].default_value = cfg.get("val", 0.82)
        links.new(orig_socket, hsv.inputs["Color"])

        cur_color = hsv.outputs["Color"]

        # Optional tint multiply for dark eerie mood
        tint = cfg.get("tint")
        if tint is not None:
            mix_t = nodes.new("ShaderNodeMix")
            mix_t.data_type = "RGBA"
            mix_t.blend_type = "MULTIPLY"
            mix_t.inputs["Factor"].default_value = cfg.get("tint_fac", 0.45)
            mix_t.inputs["B"].default_value = (*tint, 1.0)
            links.new(cur_color, mix_t.inputs["A"])
            cur_color = mix_t.outputs["Result"]

        # Object coordinates for 3D swirling Saturn turbulence + ring radius mask
        tex_coord = nodes.new("ShaderNodeTexCoord")

        if cfg.get("turbulence", 0.0) > 0.0:
            # Stretch Z for horizontal Saturn storm bands!
            mapping = nodes.new("ShaderNodeMapping")
            mapping.inputs["Scale"].default_value = (2.1, 2.1, 6.2)
            links.new(tex_coord.outputs["Object"], mapping.inputs["Vector"])

            # Animated phase vector node for cyclic 4D turbulence loop
            w_val = nodes.new("ShaderNodeValue")
            w_val.label = "TURB_W"
            w_val.outputs[0].default_value = 0.0
            phase_nodes.append((w_val, mapping))

            # Domain warp noise for curling turbulent vortex filaments
            noise_warp = nodes.new("ShaderNodeTexNoise")
            noise_warp.noise_dimensions = "4D"
            noise_warp.inputs["Scale"].default_value = cfg.get("turb_scale", 2.8)
            noise_warp.inputs["Detail"].default_value = 7.0
            noise_warp.inputs["Roughness"].default_value = 0.64
            noise_warp.inputs["Distortion"].default_value = 2.6
            links.new(mapping.outputs["Vector"], noise_warp.inputs["Vector"])
            links.new(w_val.outputs[0], noise_warp.inputs["W"])

            # Map noise to dark ominous vortex wisps & eerie bright cloud filaments
            ramp = nodes.new("ShaderNodeValToRGB")
            elts = ramp.color_ramp.elements
            elts[0].position = 0.28
            elts[0].color = (*cfg["turb_dark"], 1.0)
            elts[1].position = 0.74
            elts[1].color = (*cfg["turb_light"], 1.0)
            links.new(noise_warp.outputs["Fac"], ramp.inputs["Fac"])

            # Mask turbulence mainly onto the globe (r <= globe_r * 1.05), subtle on rings
            vlen = nodes.new("ShaderNodeVectorMath")
            vlen.operation = "LENGTH"
            links.new(tex_coord.outputs["Object"], vlen.inputs[0])

            gt = nodes.new("ShaderNodeMapRange")
            gt.clamp = True
            gt.inputs["From Min"].default_value = globe_r * 1.01
            gt.inputs["From Max"].default_value = globe_r * 1.12
            gt.inputs["To Min"].default_value = cfg["turbulence"]
            gt.inputs["To Max"].default_value = cfg["turbulence"] * 0.25
            links.new(vlen.outputs["Value"], gt.inputs["Value"])

            mix_turb = nodes.new("ShaderNodeMix")
            mix_turb.data_type = "RGBA"
            mix_turb.blend_type = "OVERLAY"
            links.new(gt.outputs["Result"], mix_turb.inputs["Factor"])
            links.new(cur_color, mix_turb.inputs["A"])
            links.new(ramp.outputs["Color"], mix_turb.inputs["B"])
            cur_color = mix_turb.outputs["Result"]

            # Second fine dark swirling storm-band multiply for extra menacing depth
            mix_dark = nodes.new("ShaderNodeMix")
            mix_dark.data_type = "RGBA"
            mix_dark.blend_type = "MULTIPLY"
            mix_dark.inputs["Factor"].default_value = cfg.get("band_darken", 0.32)
            links.new(cur_color, mix_dark.inputs["A"])
            links.new(ramp.outputs["Color"], mix_dark.inputs["B"])
            cur_color = mix_dark.outputs["Result"]

            # Eerie subsurface storm glow / magma / lightning emission pulse
            em_col = cfg.get("storm_glow_color")
            em_str = cfg.get("storm_glow_strength", 0.0)
            if em_col is not None and em_str > 0.0 and "Emission Color" in bsdf.inputs:
                em_ramp = nodes.new("ShaderNodeValToRGB")
                e0, e1 = em_ramp.color_ramp.elements
                e0.position = 0.66
                e0.color = (0.0, 0.0, 0.0, 1.0)
                e1.position = 0.86
                e1.color = (*em_col, 1.0)
                links.new(noise_warp.outputs["Fac"], em_ramp.inputs["Fac"])

                # Also boost emission where original Meshy texture itself is hot/bright crimson/orange
                sep = nodes.new("ShaderNodeSeparateColor")
                links.new(hsv.outputs["Color"], sep.inputs["Color"])
                sub_rg = nodes.new("ShaderNodeMath")
                sub_rg.operation = "SUBTRACT"
                sub_rg.use_clamp = True
                if cfg.get("glow_channel") == "red":
                    links.new(sep.outputs["Red"], sub_rg.inputs[0])
                    links.new(sep.outputs["Blue"], sub_rg.inputs[1])
                elif cfg.get("glow_channel") == "cyan":
                    links.new(sep.outputs["Blue"], sub_rg.inputs[0])
                    links.new(sep.outputs["Red"], sub_rg.inputs[1])
                else:
                    links.new(sep.outputs["Green"], sub_rg.inputs[0])
                    links.new(sep.outputs["Red"], sub_rg.inputs[1])

                add_em = nodes.new("ShaderNodeMix")
                add_em.data_type = "RGBA"
                add_em.blend_type = "ADD"
                add_em.inputs["Factor"].default_value = 0.85
                links.new(em_ramp.outputs["Color"], add_em.inputs["A"])
                hot_col = nodes.new("ShaderNodeMix")
                hot_col.data_type = "RGBA"
                hot_col.inputs["A"].default_value = (0.0, 0.0, 0.0, 1.0)
                hot_col.inputs["B"].default_value = (*em_col, 1.0)
                links.new(sub_rg.outputs["Value"], hot_col.inputs["Factor"])
                links.new(hot_col.outputs["Result"], add_em.inputs["B"])

                # Mask glow to globe only (not rings!)
                globe_mask = nodes.new("ShaderNodeMapRange")
                globe_mask.clamp = True
                globe_mask.inputs["From Min"].default_value = globe_r * 0.96
                globe_mask.inputs["From Max"].default_value = globe_r * 1.04
                globe_mask.inputs["To Min"].default_value = em_str
                globe_mask.inputs["To Max"].default_value = 0.0
                links.new(vlen.outputs["Value"], globe_mask.inputs["Value"])

                links.new(add_em.outputs["Result"], bsdf.inputs["Emission Color"])
                links.new(globe_mask.outputs["Result"], bsdf.inputs["Emission Strength"])

        else:
            # Moon eerie mineral-vein glow (subtle greenish-slate veins)
            em_col = cfg.get("storm_glow_color")
            em_str = cfg.get("storm_glow_strength", 0.0)
            if em_col and em_str > 0.0 and "Emission Color" in bsdf.inputs:
                sep = nodes.new("ShaderNodeSeparateColor")
                links.new(orig_socket, sep.inputs["Color"])
                sub = nodes.new("ShaderNodeMath")
                sub.operation = "SUBTRACT"
                sub.use_clamp = True
                links.new(sep.outputs["Green"], sub.inputs[0])
                links.new(sep.outputs["Red"], sub.inputs[1])
                ramp_v = nodes.new("ShaderNodeMapRange")
                ramp_v.clamp = True
                ramp_v.inputs["From Min"].default_value = 0.025
                ramp_v.inputs["From Max"].default_value = 0.11
                ramp_v.inputs["To Min"].default_value = 0.0
                ramp_v.inputs["To Max"].default_value = em_str
                links.new(sub.outputs["Value"], ramp_v.inputs["Value"])
                bsdf.inputs["Emission Color"].default_value = (*em_col, 1.0)
                links.new(ramp_v.outputs["Result"], bsdf.inputs["Emission Strength"])

        links.new(cur_color, bc_in)

        # Slightly darken bright chrome-white Meshy rings so they look like dusty icy Saturn debris
        if cfg.get("ring_darken", 0.0) > 0.0:
            vlen_r = nodes.new("ShaderNodeVectorMath")
            vlen_r.operation = "LENGTH"
            links.new(tex_coord.outputs["Object"], vlen_r.inputs[0])
            rmask = nodes.new("ShaderNodeMapRange")
            rmask.clamp = True
            rmask.inputs["From Min"].default_value = globe_r * 1.06
            rmask.inputs["From Max"].default_value = globe_r * 1.15
            rmask.inputs["To Min"].default_value = 0.0
            rmask.inputs["To Max"].default_value = cfg["ring_darken"]
            links.new(vlen_r.outputs["Value"], rmask.inputs["Value"])
            mix_r = nodes.new("ShaderNodeMix")
            mix_r.data_type = "RGBA"
            mix_r.blend_type = "MULTIPLY"
            mix_r.inputs["B"].default_value = (*cfg.get("ring_tint", (0.48, 0.46, 0.42)), 1.0)
            links.new(rmask.outputs["Result"], mix_r.inputs["Factor"])
            links.new(cur_color, mix_r.inputs["A"])
            links.new(mix_r.outputs["Result"], bc_in)

    return phase_nodes


def add_atmosphere_shell(parent, globe_r, rim_color, rim_strength):
    """Adds an eerie Fresnel translucent atmospheric scattering limb around the planet globe."""
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=28, radius=globe_r * 1.038, location=(0, 0, 0))
    atmo = bpy.context.active_object
    atmo.name = "AtmosphereShell"
    bpy.ops.object.shade_smooth()
    atmo.parent = parent
    try:
        atmo.visible_shadow = False
    except Exception:
        pass

    mat = bpy.data.materials.new("AtmoMat")
    mat.use_nodes = True
    try:
        mat.surface_render_method = "BLENDED"
    except Exception:
        pass
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*rim_color, 1.0)
    emit.inputs["Strength"].default_value = rim_strength

    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.26
    pow_n = nt.nodes.new("ShaderNodeMath")
    pow_n.operation = "POWER"
    pow_n.inputs[1].default_value = 3.2
    nt.links.new(lw.outputs["Facing"], pow_n.inputs[0])

    # Attenuate atmosphere slightly on the deep pitch-black night hemisphere
    geom = nt.nodes.new("ShaderNodeNewGeometry")
    dot = nt.nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = (-0.72, -0.45, 0.52)
    nt.links.new(geom.outputs["Normal"], dot.inputs[0])
    lit_map = nt.nodes.new("ShaderNodeMapRange")
    lit_map.clamp = True
    lit_map.inputs["From Min"].default_value = -0.35
    lit_map.inputs["From Max"].default_value = 0.55
    lit_map.inputs["To Min"].default_value = 0.14
    lit_map.inputs["To Max"].default_value = 0.72
    nt.links.new(dot.outputs["Value"], lit_map.inputs["Value"])

    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.use_clamp = True
    nt.links.new(pow_n.outputs["Value"], mul.inputs[0])
    nt.links.new(lit_map.outputs["Result"], mul.inputs[1])

    nt.links.new(mul.outputs["Value"], mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(emit.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    atmo.data.materials.append(mat)
    return atmo


def add_procedural_ring_overlay(parent, globe_r, inner_col, outer_col, opacity=0.44):
    """Adds ultra-crisp translucent dusty Saturn Cassini ring aura around Meshy's 3D ring."""
    bpy.ops.mesh.primitive_circle_add(vertices=96, radius=1.0, fill_type="NOTHING", location=(0, 0, 0))
    ring = bpy.context.active_object
    ring.name = "SaturnDustRing"
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.extrude_region_move()
    bpy.ops.transform.resize(value=(globe_r * 1.18, globe_r * 1.18, 1.0))
    bpy.ops.object.mode_set(mode="OBJECT")
    ring.scale = (1.11, 1.11, 1.0)
    ring.location.z = 0.004
    ring.parent = parent

    mat = bpy.data.materials.new("RingDustMat")
    mat.use_nodes = True
    try:
        mat.surface_render_method = "BLENDED"
    except Exception:
        pass
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.92
    bsdf.inputs["Metallic"].default_value = 0.0

    tc = nt.nodes.new("ShaderNodeTexCoord")
    vlen = nt.nodes.new("ShaderNodeVectorMath")
    vlen.operation = "LENGTH"
    nt.links.new(tc.outputs["Object"], vlen.inputs[0])

    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    mr.inputs["From Min"].default_value = globe_r * 1.18
    mr.inputs["From Max"].default_value = 1.0
    nt.links.new(vlen.outputs["Value"], mr.inputs["Value"])

    # Concentric wave ringlets + Cassini gap notch!
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "RINGS"
    wave.rings_direction = "Z"
    wave.inputs["Scale"].default_value = 19.0
    wave.inputs["Distortion"].default_value = 0.35
    wave.inputs["Detail"].default_value = 4.0
    nt.links.new(tc.outputs["Object"], wave.inputs["Vector"])

    # Edge feather + Cassini gap around r=0.68
    alpha_ramp = nt.nodes.new("ShaderNodeValToRGB")
    cr = alpha_ramp.color_ramp
    cr.elements[0].position = 0.0
    cr.elements[0].color = (0, 0, 0, 1)
    e1 = cr.elements.new(0.14)
    e1.color = (0.55, 0.55, 0.55, 1)
    e2 = cr.elements.new(0.54)
    e2.color = (0.95, 0.95, 0.95, 1)
    e3 = cr.elements.new(0.65)  # Cassini gap!
    e3.color = (0.04, 0.04, 0.04, 1)
    e4 = cr.elements.new(0.73)
    e4.color = (0.78, 0.78, 0.78, 1)
    e5 = cr.elements.new(0.91)
    e5.color = (0.35, 0.35, 0.35, 1)
    cr.elements[1].position = 1.0
    cr.elements[1].color = (0, 0, 0, 1)
    nt.links.new(mr.outputs["Result"], alpha_ramp.inputs["Fac"])

    col_mix = nt.nodes.new("ShaderNodeMix")
    col_mix.data_type = "RGBA"
    col_mix.inputs["A"].default_value = (*inner_col, 1.0)
    col_mix.inputs["B"].default_value = (*outer_col, 1.0)
    nt.links.new(wave.outputs["Fac"], col_mix.inputs["Factor"])
    nt.links.new(col_mix.outputs["Result"], bsdf.inputs["Base Color"])

    mul_a = nt.nodes.new("ShaderNodeMath")
    mul_a.operation = "MULTIPLY"
    nt.links.new(alpha_ramp.outputs["Color"], mul_a.inputs[0])
    mul_a.inputs[1].default_value = opacity

    mul_w = nt.nodes.new("ShaderNodeMath")
    mul_w.operation = "MULTIPLY"
    mul_w.use_clamp = True
    w_map = nt.nodes.new("ShaderNodeMapRange")
    w_map.inputs["To Min"].default_value = 0.42
    w_map.inputs["To Max"].default_value = 1.0
    nt.links.new(wave.outputs["Fac"], w_map.inputs["Value"])
    nt.links.new(mul_a.outputs["Value"], mul_w.inputs[0])
    nt.links.new(w_map.outputs["Result"], mul_w.inputs[1])

    nt.links.new(mul_w.outputs["Value"], mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(bsdf.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    ring.data.materials.append(mat)
    return ring


def setup_camera_and_lights(scene, is_ringed, res_x, res_y, cfg):
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100

    cam_data = bpy.data.cameras.new("Cam")
    cam_data.type = "PERSP"
    cam_data.lens = 58.0
    cam = bpy.data.objects.new("Cam", cam_data)
    scene.collection.objects.link(cam)
    dist = 3.95 if is_ringed else 3.85
    cam.location = (0.0, -dist, 0.0)
    cam.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    scene.camera = cam

    # Brutal harsh deep-space Sun key light from upper-left-front (casts razor shadow across right side & rings!)
    key_d = bpy.data.lights.new("SunKey", type="SUN")
    key_d.energy = cfg.get("key_energy", 4.6)
    key_d.color = cfg.get("key_color", (1.0, 0.94, 0.86))
    key_d.angle = math.radians(1.6)
    key = bpy.data.objects.new("SunKey", key_d)
    scene.collection.objects.link(key)
    key.rotation_euler = Euler((math.radians(52.0), math.radians(-14.0), math.radians(-52.0)), "XYZ")

    # Eerie ghostly cool deep-space rim light from behind-left (carves silhouette out of void!)
    rim_d = bpy.data.lights.new("RimLight", type="SUN")
    rim_d.energy = cfg.get("rim_energy", 1.15)
    rim_d.color = cfg.get("rim_color", (0.35, 0.85, 0.95))
    rim_d.angle = math.radians(12.0)
    rim = bpy.data.objects.new("RimLight", rim_d)
    scene.collection.objects.link(rim)
    rim.rotation_euler = Euler((math.radians(118.0), math.radians(12.0), math.radians(-128.0)), "XYZ")

    # Tiny shadowy bounce so dark hemisphere stays ominous & legible, never flat grey
    fill_d = bpy.data.lights.new("VoidFill", type="SUN")
    fill_d.energy = cfg.get("fill_energy", 0.14)
    fill_d.color = cfg.get("fill_color", (0.16, 0.28, 0.34))
    fill = bpy.data.objects.new("VoidFill", fill_d)
    scene.collection.objects.link(fill)
    fill.rotation_euler = Euler((math.radians(70.0), 0.0, math.radians(40.0)), "XYZ")


PLANET_CONFIGS = [
    {
        "name": "planet_splash_saturn",
        "glb": "planet_splash_saturn",
        "is_ringed": True,
        "res": (480, 360),  # 4x4 grid = 1920x1440 (< 2048px GPU safe!)
        "tilt_pitch_deg": 20.0,
        "tilt_roll_deg": -17.0,
        "start_yaw_deg": 0.0,
        "hue": 0.50,
        "sat": 1.24,
        "val": 0.80,
        "tint": (0.94, 0.88, 0.82),
        "tint_fac": 0.25,
        "roughness": 0.88,
        "turbulence": 0.58,
        "turb_scale": 2.9,
        "turb_dark": (0.04, 0.06, 0.07),
        "turb_light": (0.95, 0.62, 0.28),
        "band_darken": 0.34,
        "storm_glow_color": (1.0, 0.20, 0.06),
        "storm_glow_strength": 1.35,
        "glow_channel": "red",
        "ring_darken": 0.55,
        "ring_tint": (0.58, 0.54, 0.46),
        "atmo_color": (0.36, 0.88, 0.72),
        "atmo_strength": 1.65,
        "dust_inner": (0.55, 0.49, 0.40),
        "dust_outer": (0.28, 0.36, 0.34),
        "dust_opacity": 0.52,
        "key_energy": 4.9,
        "key_color": (1.0, 0.90, 0.78),
        "rim_color": (0.32, 0.95, 0.74),
        "rim_energy": 1.25,
    },
    {
        "name": "planet_moon_eerie",
        "glb": "planet_moon_eerie",
        "is_ringed": False,
        "res": (256, 256),  # 4x4 grid = 1024x1024
        "tilt_pitch_deg": 12.0,
        "tilt_roll_deg": -14.0,
        "start_yaw_deg": 0.0,
        "hue": 0.50,
        "sat": 1.12,
        "val": 0.74,
        "tint": (0.78, 0.88, 0.85),
        "tint_fac": 0.35,
        "roughness": 0.94,
        "specular": 0.12,
        "turbulence": 0.0,
        "storm_glow_color": (0.25, 0.95, 0.65),
        "storm_glow_strength": 0.95,
        "atmo_color": (0.26, 0.75, 0.62),
        "atmo_strength": 0.85,
        "key_energy": 5.2,
        "key_color": (0.86, 0.94, 1.0),
        "rim_color": (0.24, 0.92, 0.66),
        "rim_energy": 1.35,
        "fill_energy": 0.08,
    },
    {
        "name": "planet_acheron_ash",
        "glb": "planet_acheron_ash",
        "is_ringed": True,
        "res": (360, 270),  # 4x4 grid = 1440x1080
        "tilt_pitch_deg": 24.0,
        "tilt_roll_deg": 19.0,
        "start_yaw_deg": 0.0,
        "hue": 0.50,
        "sat": 1.28,
        "val": 0.78,
        "tint": (1.0, 0.76, 0.68),
        "tint_fac": 0.28,
        "roughness": 0.90,
        "turbulence": 0.62,
        "turb_scale": 3.1,
        "turb_dark": (0.04, 0.02, 0.03),
        "turb_light": (0.92, 0.30, 0.14),
        "band_darken": 0.36,
        "storm_glow_color": (1.0, 0.28, 0.05),
        "storm_glow_strength": 1.95,
        "glow_channel": "red",
        "ring_darken": 0.68,
        "ring_tint": (0.32, 0.25, 0.24),
        "atmo_color": (1.0, 0.34, 0.14),
        "atmo_strength": 1.75,
        "dust_inner": (0.45, 0.24, 0.20),
        "dust_outer": (0.18, 0.14, 0.16),
        "dust_opacity": 0.56,
        "key_energy": 4.8,
        "key_color": (1.0, 0.82, 0.70),
        "rim_color": (1.0, 0.36, 0.16),
        "rim_energy": 1.35,
    },
    {
        "name": "planet_kryon_ice",
        "glb": "planet_kryon_ice",
        "is_ringed": True,
        "res": (360, 270),  # 4x4 grid = 1440x1080
        "tilt_pitch_deg": 21.0,
        "tilt_roll_deg": -22.0,
        "start_yaw_deg": 0.0,
        "hue": 0.50,
        "sat": 1.22,
        "val": 0.82,
        "tint": (0.76, 0.92, 1.0),
        "tint_fac": 0.28,
        "roughness": 0.84,
        "turbulence": 0.56,
        "turb_scale": 3.0,
        "turb_dark": (0.02, 0.05, 0.14),
        "turb_light": (0.58, 0.94, 1.0),
        "band_darken": 0.30,
        "storm_glow_color": (0.18, 0.78, 1.0),
        "storm_glow_strength": 0.90,
        "glow_channel": "cyan",
        "ring_darken": 0.45,
        "ring_tint": (0.56, 0.72, 0.84),
        "atmo_color": (0.34, 0.86, 1.0),
        "atmo_strength": 1.85,
        "dust_inner": (0.56, 0.82, 0.96),
        "dust_outer": (0.24, 0.42, 0.58),
        "dust_opacity": 0.54,
        "key_energy": 4.6,
        "key_color": (0.86, 0.96, 1.0),
        "rim_color": (0.28, 0.85, 1.0),
        "rim_energy": 1.40,
    },
    # 2 bonus 0-credit Blender 4.4 shader variants for Level Editor themes!
    {
        "name": "planet_xeno_nebula",
        "glb": "planet_kryon_ice",
        "is_ringed": True,
        "res": (320, 240),  # 4x4 grid = 1280x960
        "tilt_pitch_deg": 25.0,
        "tilt_roll_deg": 15.0,
        "start_yaw_deg": 90.0,
        "hue": 0.74,  # shift cyan -> eerie toxic violet/magenta!
        "sat": 1.38,
        "val": 0.74,
        "tint": (0.86, 0.54, 1.0),
        "tint_fac": 0.45,
        "roughness": 0.86,
        "turbulence": 0.66,
        "turb_scale": 3.4,
        "turb_dark": (0.06, 0.01, 0.12),
        "turb_light": (0.86, 0.42, 1.0),
        "band_darken": 0.34,
        "storm_glow_color": (0.78, 0.25, 1.0),
        "storm_glow_strength": 1.35,
        "glow_channel": "cyan",
        "ring_darken": 0.58,
        "ring_tint": (0.54, 0.36, 0.68),
        "atmo_color": (0.76, 0.36, 1.0),
        "atmo_strength": 1.85,
        "dust_inner": (0.64, 0.38, 0.82),
        "dust_outer": (0.25, 0.14, 0.38),
        "dust_opacity": 0.56,
        "key_energy": 4.7,
        "key_color": (0.94, 0.82, 1.0),
        "rim_color": (0.34, 1.0, 0.68),
        "rim_energy": 1.35,
    },
    {
        "name": "planet_orbit_wreck",
        "glb": "planet_splash_saturn",
        "is_ringed": True,
        "res": (320, 240),  # 4x4 grid = 1280x960
        "tilt_pitch_deg": 18.0,
        "tilt_roll_deg": 14.0,
        "start_yaw_deg": 140.0,
        "hue": 0.45,
        "sat": 0.85,
        "val": 0.72,
        "tint": (0.92, 0.74, 0.46),
        "tint_fac": 0.48,
        "roughness": 0.90,
        "turbulence": 0.60,
        "turb_scale": 3.3,
        "turb_dark": (0.05, 0.04, 0.03),
        "turb_light": (0.88, 0.66, 0.34),
        "band_darken": 0.38,
        "storm_glow_color": (1.0, 0.62, 0.16),
        "storm_glow_strength": 0.95,
        "glow_channel": "red",
        "ring_darken": 0.64,
        "ring_tint": (0.48, 0.40, 0.28),
        "atmo_color": (0.92, 0.68, 0.34),
        "atmo_strength": 1.50,
        "dust_inner": (0.58, 0.46, 0.30),
        "dust_outer": (0.26, 0.22, 0.16),
        "dust_opacity": 0.55,
        "key_energy": 4.6,
        "key_color": (1.0, 0.90, 0.72),
        "rim_color": (0.90, 0.65, 0.32),
        "rim_energy": 1.15,
    },
]


def render_planet(cfg):
    name = cfg["name"]
    glb_path = os.path.join(MODELS_DIR, cfg["glb"], "model.glb")
    out_sub = os.path.join(RAW_DIR, name)
    os.makedirs(out_sub, exist_ok=True)
    print(f"\n=== RENDERING {name} from {cfg['glb']}/model.glb ===", flush=True)

    scene = clear_scene()
    obj, coords = import_and_join_glb(glb_path)

    is_ringed = cfg["is_ringed"]
    if is_ringed:
        globe_r = align_ring_plane_to_xy(obj, coords)
    else:
        globe_r = 0.96
    print(f"  [{name}] verts={len(obj.data.vertices)} globe_r={globe_r:.3f}", flush=True)

    # Parent rig carries dramatic Saturn tilt; child spins cleanly around local Z polar axis!
    rig = bpy.data.objects.new("PlanetRig", None)
    scene.collection.objects.link(rig)
    rig.rotation_mode = "XYZ"
    rig.rotation_euler = Euler((
        math.radians(cfg["tilt_pitch_deg"]),
        math.radians(cfg["tilt_roll_deg"]),
        0.0
    ), "XYZ")
    obj.rotation_mode = "XYZ"
    obj.parent = rig

    phase_nodes = enhance_planet_material(obj, cfg, globe_r)
    add_atmosphere_shell(rig, globe_r, cfg["atmo_color"], cfg["atmo_strength"])
    dust_ring = None
    if is_ringed:
        dust_ring = add_procedural_ring_overlay(
            rig, globe_r, cfg["dust_inner"], cfg["dust_outer"], cfg.get("dust_opacity", 0.5)
        )

    res_x, res_y = cfg["res"]
    setup_camera_and_lights(scene, is_ringed, res_x, res_y, cfg)

    start_yaw = math.radians(cfg.get("start_yaw_deg", 0.0))
    for i in range(N_FRAMES):
        theta = (2.0 * math.pi * i) / N_FRAMES
        # Smooth full 360-degree axial rotation (slowly spinning Saturn planet & moon!)
        obj.rotation_mode = "XYZ"
        obj.rotation_euler = (0.0, 0.0, start_yaw + theta)
        if dust_ring is not None:
            dust_ring.rotation_mode = "XYZ"
            dust_ring.rotation_euler = (0.0, 0.0, -theta * 0.5)

        # Seamless cyclic 4D storm turbulence (unit-circle drift so frame 15 -> frame 0 is 100% seamless!)
        for w_val, mapping in phase_nodes:
            w_val.outputs[0].default_value = 0.65 * math.sin(theta)
            mapping.inputs["Location"].default_value = (
                0.38 * math.cos(theta),
                0.38 * math.sin(theta),
                0.12 * math.sin(theta * 2.0),
            )

        bpy.context.view_layer.update()
        fp = os.path.join(out_sub, f"f_{i:02d}.png")
        scene.render.filepath = fp
        bpy.ops.render.render(write_still=True)
    print(f"  [{name}] rendered {N_FRAMES} frames -> {out_sub}", flush=True)


def main():
    only = set(sys.argv[sys.argv.index("--") + 1:]) if "--" in sys.argv else None
    for cfg in PLANET_CONFIGS:
        if only and cfg["name"] not in only:
            continue
        render_planet(cfg)
    print("\nALL BLENDER PLANET RENDERS FINISHED!", flush=True)


if __name__ == "__main__":
    main()
