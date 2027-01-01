"""Blender 4.5.18 LTS Cycles CPU renderer — V3 1:1 Carbon-Copy Aaradhana Theatre Master.

Calibrated directly against the 16 extracted frames of ARADHANA TITLE CARD.mp4:
  - Font: SairaCondensed-Black (chamfered octagonal corners), forward italic shear=+0.26
  - Material 0 (Front face): Satin brushed aluminum-steel (Metallic=0.88, Roughness=0.24-0.38,
    55-deg hairline streaks 45x stretch, Bump=0.06) calibrated to crisp mid-silver RGB 150-190
  - Material 1 (3D Sides/Bevels): Dark gunmetal charcoal (RGB 0.09,0.09,0.10, Metallic=0.92,
    Roughness=0.25), total Extrude=0.18, Bevel Depth=0.016, Bevel Resolution=3
  - Lighting: Poly Haven studio_small_09 1k EXR HDRI mixed via Light Path -> Is Camera Ray
    (camera sees pure pitch black 0,0,0; metals get genuine multi-strip Element-3D reflections)
  - Compositor: CPU, CompositorNodeGlare FOG_GLOW (Threshold=1.65, Strength=0.18, Size=6)
  - Act 4 (F336-477): 8-window non-stop 3D volumetric storm clouds + razor-thin multi-forked
    fractal white lightning right through final frame F477
  - Watermark: genuine 3D extruded beveled forward-italic brushed-steel `mr_vikky__07`
"""
import argparse
import math
import os
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", default="build")
    ap.add_argument("--shard", type=int)
    ap.add_argument("--shards", type=int, default=C.SHARDS)
    ap.add_argument("--frames", default="", help="comma-separated explicit frames 1..477")
    ap.add_argument("--watermark", default="", help="'all' or comma list of loop indices 0..47")
    ap.add_argument("--smoke", action="store_true", help="fast API smoke gate")
    ap.add_argument("--calib", action="store_true", help="render 8 key Phase-3 calibration frames")
    ap.add_argument("--res-pct", type=int, default=100)
    ap.add_argument("--samples", type=int, default=16)
    return ap.parse_args(argv)


A = parse_args()
BUILD = Path(A.build).resolve()


def set_input(node, name, value):
    sock = node.inputs.get(name)
    if sock is None:
        return False
    try:
        sock.default_value = value
        return True
    except Exception as e:
        print(f"[render] WARN: {node.name}.{name}={value!r}: {e}", flush=True)
        return False


def load_font():
    for name in ("hero_font.ttf", "SairaCondensed-Black.ttf", "ChakraPetch-Bold.ttf", "Anton-Regular.ttf"):
        p = BUILD / name
        if p.exists() and p.stat().st_size > 10_000:
            return bpy.data.fonts.load(str(p))
    fb = Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf")
    return bpy.data.fonts.load(str(fb)) if fb.exists() else None


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.edit.keyframe_new_interpolation_type = "LINEAR"
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    c = scene.cycles
    c.device = "CPU"
    c.samples = int(A.samples)
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.05
    c.max_bounces = 2
    c.diffuse_bounces = 1
    c.glossy_bounces = 2
    c.transmission_bounces = 1
    c.volume_bounces = 0
    c.transparent_max_bounces = 4
    c.volume_step_rate = 2.5
    c.volume_max_steps = 32
    if hasattr(c, "volume_preview_step_rate"):
        c.volume_preview_step_rate = 2.5
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    c.sample_clamp_indirect = 5.0

    r = scene.render
    r.resolution_x = C.W
    r.resolution_y = C.H
    r.resolution_percentage = int(A.res_pct)
    r.fps = C.FPS
    r.use_persistent_data = True
    r.use_motion_blur = True
    r.motion_blur_shutter = 0.85
    if hasattr(r, "motion_blur_position"):
        r.motion_blur_position = "CENTER"
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    if hasattr(r, "compositor_device"):
        r.compositor_device = "CPU"

    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - High Contrast"
    except Exception:
        try:
            scene.view_settings.view_transform = "Standard"
            scene.view_settings.look = "None"
        except Exception:
            pass
    scene.view_settings.exposure = 0.0
    return scene


def link(scene, obj):
    if obj.name not in scene.collection.objects:
        scene.collection.objects.link(obj)
    return obj


def setup_glare(scene, strength=0.18, threshold=1.65, size_int=6, size_float=0.40, transparent_preserve=False):
    """Blender 4.5.18 LTS safe CompositorNodeGlare (CPU compositor, zero glare.mix assignment)."""
    scene.use_nodes = True
    if hasattr(scene.render, "compositor_device"):
        scene.render.compositor_device = "CPU"
    nt = scene.node_tree
    nt.nodes.clear()
    rl = nt.nodes.new("CompositorNodeRLayers")
    g = nt.nodes.new("CompositorNodeGlare")
    g.glare_type = "FOG_GLOW"
    g.quality = "HIGH"

    if "Strength" in g.inputs:
        set_input(g, "Strength", float(strength))
    elif hasattr(g, "mix"):
        g.mix = -0.68

    if "Threshold" in g.inputs:
        set_input(g, "Threshold", float(threshold))
    elif hasattr(g, "threshold"):
        g.threshold = float(threshold)

    if "Size" in g.inputs:
        sock = g.inputs["Size"]
        if sock.type == "INT":
            sock.default_value = int(size_int)
        else:
            sock.default_value = float(size_float)
    elif hasattr(g, "size"):
        g.size = int(size_int)

    out = nt.nodes.new("CompositorNodeComposite")
    nt.links.new(rl.outputs["Image"], g.inputs["Image"])
    if transparent_preserve:
        nt.links.new(g.outputs["Image"], out.inputs["Image"])
    else:
        sa = nt.nodes.new("CompositorNodeSetAlpha")
        sa.mode = "REPLACE_ALPHA"
        set_input(sa, "Alpha", 1.0)
        nt.links.new(g.outputs["Image"], sa.inputs["Image"])
        nt.links.new(sa.outputs["Image"], out.inputs["Image"])


def make_front_satin_steel(name="FrontSatinAluminum", base_rgb=(0.50, 0.50, 0.52)):
    """Element-3D satin brushed aluminum-steel (crisp mid-silver RGB 150-190 under AgX)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF") or nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_input(bsdf, "Base Color", (*base_rgb, 1.0))
    set_input(bsdf, "Metallic", 0.88)
    set_input(bsdf, "Roughness", 0.30)
    set_input(bsdf, "Anisotropic", 0.72)
    set_input(bsdf, "Anisotropic Rotation", 0.15)
    set_input(bsdf, "Specular IOR Level", 0.58)

    coord = nt.nodes.new("ShaderNodeTexCoord")
    rot = nt.nodes.new("ShaderNodeMapping")
    rot.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(-55.0))
    stretch = nt.nodes.new("ShaderNodeMapping")
    stretch.inputs["Scale"].default_value = (1.0, 45.0, 3.0)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    set_input(noise, "Scale", 1.6)
    set_input(noise, "Detail", 3.5)
    set_input(noise, "Roughness", 0.55)

    bump = nt.nodes.new("ShaderNodeBump")
    set_input(bump, "Strength", 0.06)
    set_input(bump, "Distance", 0.02)

    rmap = nt.nodes.new("ShaderNodeMapRange")
    set_input(rmap, "From Min", 0.25)
    set_input(rmap, "From Max", 0.75)
    set_input(rmap, "To Min", 0.24)
    set_input(rmap, "To Max", 0.38)

    # Subtle diagonal tonal sheen modulation matching fine brushed hairline aluminum
    cmap = nt.nodes.new("ShaderNodeValToRGB")
    cmap.color_ramp.elements[0].position = 0.28
    cmap.color_ramp.elements[0].color = (base_rgb[0] * 0.78, base_rgb[1] * 0.78, base_rgb[2] * 0.79, 1.0)
    cmap.color_ramp.elements[1].position = 0.74
    cmap.color_ramp.elements[1].color = (min(1.0, base_rgb[0] * 1.14), min(1.0, base_rgb[1] * 1.14), min(1.0, base_rgb[2] * 1.15), 1.0)

    nt.links.new(coord.outputs["Object"], rot.inputs["Vector"])
    nt.links.new(rot.outputs["Vector"], stretch.inputs["Vector"])
    nt.links.new(stretch.outputs["Vector"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(noise.outputs["Fac"], rmap.inputs["Value"])
    nt.links.new(rmap.outputs["Result"], bsdf.inputs["Roughness"])
    nt.links.new(noise.outputs["Fac"], cmap.inputs["Fac"])
    nt.links.new(cmap.outputs["Color"], bsdf.inputs["Base Color"])
    return m


def make_side_gunmetal(name="SideGunmetal", base_rgb=(0.09, 0.09, 0.10)):
    """Dark extruded gunmetal charcoal bevels/walls for crisp Element-3D depth separation."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF") or nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_input(bsdf, "Base Color", (*base_rgb, 1.0))
    set_input(bsdf, "Metallic", 0.92)
    set_input(bsdf, "Roughness", 0.25)
    set_input(bsdf, "Specular IOR Level", 0.65)
    return m


def make_emitter(name, strength):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    set_input(em, "Color", (1.0, 1.0, 1.0, 1.0))
    set_input(em, "Strength", float(strength))
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return m


def make_volume_smoke(name, density_mult=0.22, noise_scale=0.52, color_val=0.45):
    """Genuine Blender 3D Principled Volume monochrome smoke/thunderclouds."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    pv = nt.nodes.new("ShaderNodeVolumePrincipled")
    set_input(pv, "Color", (color_val, color_val, color_val, 1.0))
    set_input(pv, "Anisotropy", 0.40)
    set_input(pv, "Emission Strength", 0.0)

    coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.name = "SmokeScroll"
    mapping.inputs["Scale"].default_value = (1.0, 1.3, 1.0)

    noise = nt.nodes.new("ShaderNodeTexNoise")
    set_input(noise, "Scale", float(noise_scale))
    set_input(noise, "Detail", 4.5)
    set_input(noise, "Roughness", 0.65)

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.46
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 0.80
    ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)

    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "QUADRATIC_SPHERE"
    gmap = nt.nodes.new("ShaderNodeMapping")
    gmap.inputs["Scale"].default_value = (1.08, 1.08, 1.08)

    mult = nt.nodes.new("ShaderNodeMath")
    mult.operation = "MULTIPLY"
    mult_d = nt.nodes.new("ShaderNodeMath")
    mult_d.operation = "MULTIPLY"
    mult_d.inputs[1].default_value = float(density_mult)

    nt.links.new(coord.outputs["Object"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(coord.outputs["Object"], gmap.inputs["Vector"])
    nt.links.new(gmap.outputs["Vector"], grad.inputs["Vector"])
    nt.links.new(ramp.outputs["Color"], mult.inputs[0])
    nt.links.new(grad.outputs["Fac"], mult.inputs[1])
    nt.links.new(mult.outputs["Value"], mult_d.inputs[0])
    nt.links.new(mult_d.outputs["Value"], pv.inputs["Density"])
    nt.links.new(pv.outputs["Volume"], out.inputs["Volume"])
    return m, mapping


def add_volume_box(scene, name, location, scale, mat):
    bpy.ops.mesh.primitive_cube_add(size=2.0, location=location)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return link(scene, obj)


def add_3d_text(scene, body, height, front_mat, side_mat, font, shear=0.26,
                x_stretch=1.0, extrude_half_k=0.09, bevel_k=0.016, letter_spacing=1.04):
    """Chamfered athletic forward-italic 3D text with true two-tone mesh material split.
    extrude_half_k=0.09 gives total depth 0.18*height."""
    cu = bpy.data.curves.new(body, "FONT")
    cu.body = body
    if font is not None:
        cu.font = font
    cu.shear = shear
    cu.space_character = letter_spacing
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.materials.append(front_mat)
    cu.materials.append(side_mat)

    ob = link(scene, bpy.data.objects.new(body, cu))
    bpy.context.view_layer.update()
    k = height / max(ob.dimensions.y, 1e-3)
    cu.size *= k
    cu.extrude = height * extrude_half_k
    cu.bevel_depth = height * bevel_k
    cu.bevel_resolution = 3
    ob.scale = (x_stretch, 1.0, 1.0)
    bpy.context.view_layer.update()

    try:
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.convert(target="MESH")
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        ob = bpy.context.active_object
        me = ob.data
        for poly in me.polygons:
            is_front = abs(poly.normal.z) > 0.88
            poly.material_index = 0 if is_front else 1
            poly.use_smooth = not is_front
        me.update()
        bpy.context.view_layer.update()
    except Exception as e:
        print(f"[render] WARN: material split fallback for '{body}': {e}", flush=True)
    return ob


def add_area_light(scene, name, loc, energy, size, size_y=None, target=(0, 0, 0)):
    li = bpy.data.lights.new(name, "AREA")
    li.energy = energy
    li.color = (1.0, 1.0, 1.0)
    li.size = size
    if size_y is not None:
        li.shape = "RECTANGLE"
        li.size_y = size_y
    ob = link(scene, bpy.data.objects.new(name, li))
    ob.location = loc
    direction = Vector(target) - Vector(loc)
    ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return ob


def add_point_light(scene, name, loc, energy=0.0, radius=1.4):
    li = bpy.data.lights.new(name, "POINT")
    li.energy = energy
    li.color = (1.0, 1.0, 1.0)
    li.shadow_soft_size = radius
    ob = link(scene, bpy.data.objects.new(name, li))
    ob.location = loc
    return ob


def add_hdri_studio_world(scene, hdri_strength=1.0, camera_pitch_black=True):
    """Poly Haven studio_small_09 1k EXR HDRI (desaturated monochrome) mixed with pitch-black camera ray."""
    w = bpy.data.worlds.new("StudioHDRI")
    scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    refl_bg = nt.nodes.new("ShaderNodeBackground")
    set_input(refl_bg, "Strength", float(hdri_strength))

    hdri_path = BUILD / "studio_1k.exr"
    if hdri_path.exists() and hdri_path.stat().st_size > 100_000:
        env = nt.nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(str(hdri_path), check_existing=True)
        # Rotate studio softbox strips for crisp vertical/diagonal Element-3D sheen
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(32.0))
        hsv = nt.nodes.new("ShaderNodeHueSaturation")
        set_input(hsv, "Saturation", 0.0)  # strictly pure monochrome neutral silver
        nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
        nt.links.new(env.outputs["Color"], hsv.inputs["Color"])
        nt.links.new(hsv.outputs["Color"], refl_bg.inputs["Color"])
        print(f"[render] using Poly Haven HDRI: {hdri_path.name} (strength={hdri_strength})", flush=True)
    else:
        # Procedural monochrome studio strip-light fallback
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (1.5, 5.5, 1.5)
        ns = nt.nodes.new("ShaderNodeTexNoise")
        rm = nt.nodes.new("ShaderNodeValToRGB")
        rm.color_ramp.elements[0].position = 0.44
        rm.color_ramp.elements[0].color = (0.04, 0.04, 0.04, 1.0)
        rm.color_ramp.elements[1].position = 0.74
        rm.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
        nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], ns.inputs["Vector"])
        nt.links.new(ns.outputs["Fac"], rm.inputs["Fac"])
        nt.links.new(rm.outputs["Color"], refl_bg.inputs["Color"])
        print("[render] using procedural studio strip-light world fallback", flush=True)

    if camera_pitch_black:
        lp = nt.nodes.new("ShaderNodeLightPath")
        blk = nt.nodes.new("ShaderNodeBackground")
        set_input(blk, "Color", (0.0, 0.0, 0.0, 1.0))
        set_input(blk, "Strength", 1.0)
        mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs["Fac"])
        nt.links.new(refl_bg.outputs["Background"], mix.inputs[1])
        nt.links.new(blk.outputs["Background"], mix.inputs[2])
        nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    else:
        nt.links.new(refl_bg.outputs["Background"], out.inputs["Surface"])


def add_camera(scene, lens=50.0):
    cam = bpy.data.cameras.new("MainCam")
    cam.lens = lens
    cam.sensor_width = 36.0
    cam.clip_start = 0.1
    cam.clip_end = 250.0
    ob = link(scene, bpy.data.objects.new("MainCam", cam))
    scene.camera = ob
    return ob


def make_fractal_bolt(scene, rng, name, start, end, mat,
                      r_main_start=0.011, r_main_end=0.004,
                      r_fork_start=0.005, r_fork_end=0.002,
                      r_twig=0.002, depth=7, jag=1.18, branches=8, z_jit=0.08):
    """Tapered high-vertex-density jagged fractal 3D plasma lightning mesh."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = 1.0
    cu.bevel_resolution = 1
    cu.materials.append(mat)

    def subdivide(a, b, d, j):
        pts = [a.copy(), b.copy()]
        for _ in range(d):
            nxt = [pts[0]]
            for p, q in zip(pts, pts[1:]):
                seg = (q - p).length
                sj = min(j, seg * 0.42)
                mid = (p + q) * 0.5 + Vector((
                    rng.uniform(-sj, sj),
                    rng.uniform(-sj * 0.65, sj * 0.65),
                    rng.uniform(-z_jit, z_jit),
                ))
                nxt.extend([mid, q])
            pts = nxt
            j *= 0.57
        return pts

    def add_spline(pts, r0, r1):
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        denom = max(1, len(pts) - 1)
        for i, p in enumerate(pts):
            t = i / denom
            mod = 1.0 + rng.uniform(-0.14, 0.16)
            sp.points[i].co = (p.x, p.y, p.z, 1.0)
            sp.points[i].radius = max(0.0012, (r0 * (1.0 - t) + r1 * t) * mod)

    trunk = subdivide(start, end, depth, jag)
    add_spline(trunk, r_main_start, r_main_end)
    span = (end - start).length
    for b_idx in range(branches):
        if len(trunk) < 16:
            break
        i = rng.randrange(max(4, len(trunk) // 7), len(trunk) - max(5, len(trunk) // 7))
        origin = trunk[i]
        side = -1.0 if (b_idx % 2 == 0) else 1.0
        tip = origin + Vector((
            side * rng.uniform(span * 0.10, span * 0.34),
            rng.uniform(-span * 0.28, span * 0.10),
            rng.uniform(-0.06, 0.06),
        ))
        sub = subdivide(origin, tip, max(4, depth - 2), jag * 0.42)
        add_spline(sub, r_fork_start, r_fork_end)
        for _ in range(rng.randint(1, 2)):
            if len(sub) > 10:
                j = rng.randrange(3, len(sub) - 3)
                tip2 = sub[j] + Vector((
                    rng.uniform(-span * 0.11, span * 0.11),
                    rng.uniform(-span * 0.14, span * 0.05),
                    0.0,
                ))
                add_spline(subdivide(sub[j], tip2, 4, jag * 0.22), r_twig, r_twig * 0.45)

    return link(scene, bpy.data.objects.new(name, cu))


def key_visibility(obj, first, last, max_frame=C.N):
    points = [(1, first > 1)]
    if first > 1:
        points.append((first, False))
    if last < max_frame:
        points.append((last + 1, True))
    for f, hidden in points:
        obj.hide_render = hidden
        obj.keyframe_insert("hide_render", frame=f)


def ease_smooth(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3.0 - 2.0 * t)


def build_hero_scene():
    scene = reset_scene()
    font = load_font()
    scene.render.film_transparent = False
    scene.render.image_settings.color_mode = "RGB"
    slams = C.slam_frames()
    strikes = C.hero_strikes()
    rng = random.Random(3030)

    # Real Poly Haven HDRI reflections with pure pitch-black camera void!
    add_hdri_studio_world(scene, hdri_strength=1.05, camera_pitch_black=True)
    front_steel = make_front_satin_steel("HeroSatinAluminum", base_rgb=(0.50, 0.50, 0.52))
    side_metal = make_side_gunmetal("HeroSideGunmetal", base_rgb=(0.09, 0.09, 0.10))

    # Controlled cool-neutral Element-3D key & rim lights (front faces RGB 150-190, NO blowout!)
    add_area_light(scene, "FrontKey", (-4.5, 4.0, 18.0), 680.0, 14.0, 8.0)
    add_area_light(scene, "FrontFill", (7.5, -2.5, 16.0), 280.0, 10.0, 6.0)
    add_area_light(scene, "RimL", (-13.5, 2.0, -2.0), 420.0, 1.1, 9.0)
    add_area_light(scene, "RimR", (13.5, 2.5, -2.0), 420.0, 1.1, 9.0)
    add_area_light(scene, "TopRim", (0.0, 8.5, -3.5), 260.0, 14.0, 1.2)
    sweep = add_area_light(scene, "SpecularSweep", (-16.0, 1.0, 9.0), 260.0, 0.7, 10.0)

    # WELCOME: chamfered athletic forward-italic (SairaCondensed-Black, shear=+0.26)
    welcome = add_3d_text(
        scene, "WELCOME", 3.60, front_steel, side_metal, font,
        shear=0.26, x_stretch=1.22, extrude_half_k=0.09, bevel_k=0.016, letter_spacing=1.06,
    )
    key_visibility(welcome, 1, 98, C.HERO_END)

    # DEVI: sleek athletic wide proportion (~58% frame width at F216 lock, d=20.0)
    devi = add_3d_text(
        scene, "DEVI", 2.45, front_steel, side_metal, font,
        shear=0.26, x_stretch=1.52, extrude_half_k=0.09, bevel_k=0.016, letter_spacing=1.10,
    )
    key_visibility(devi, 92, C.HERO_END, C.HERO_END)
    for f in range(92, C.HERO_END + 1):
        # Position DEVI right side of WELCOME during F96 whip handoff, then centered
        if f <= 102:
            x = welcome.dimensions.x * 0.5 + devi.dimensions.x * 0.5 + 1.8
            y = -0.1
        else:
            x = 0.0
            y = 0.0 if f <= 228 else 0.58 * ease_smooth((f - 228) / 14.0)
        devi.location = (x, y, 0.0)
        devi.keyframe_insert("location", frame=f)

    # Compact sleek forward-italic 70 MM (~27% of DEVI height = 0.66, generous clean gap below DEVI)
    letters = [
        add_3d_text(
            scene, ch, 0.66, front_steel, side_metal, font,
            shear=0.26, x_stretch=1.42, extrude_half_k=0.09, bevel_k=0.016, letter_spacing=1.0,
        )
        for ch in "70MM"
    ]
    widths = [o.dimensions.x for o in letters]
    gaps = [0.12, 0.50, 0.12]
    cursor = -(sum(widths) + sum(gaps)) / 2.0
    for i, (ob, hit) in enumerate(zip(letters, slams)):
        home_x = cursor + widths[i] * 0.5
        cursor += widths[i] + (gaps[i] if i < 3 else 0.0)
        appear = max(232, hit - 7)
        # FOREGROUND Z-DEPTH SLAM (z=+18 -> 0, cubic ease-out, never sliding from bottom!)
        for f in range(appear, C.HERO_END + 1):
            t = min(max((f - appear) / 7.0, 0.0), 1.0)
            recoil = -0.15 * math.sin(math.pi * min(max((f - hit) / 4.0, 0.0), 1.0))
            z = 18.0 * ((1.0 - t) ** 3) + recoil
            ob.location = (home_x, -1.58, z)
            ob.keyframe_insert("location", frame=f)
        key_visibility(ob, appear, C.HERO_END, C.HERO_END)

    cam = add_camera(scene, lens=50.0)
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_fstop = 11.0
    ww = welcome.dimensions.x
    dw = devi.dimensions.x
    handoff_x = ww * 0.5 + 1.8  # left edge of DEVI during F96 whip handoff

    for f in range(1, C.HERO_END + 1):
        roll_deg = 0.0
        fstop = 11.0
        focus_dist = 15.0
        if f <= 91:
            # F1 starts pure pitch-black void with only right-edge tip of W whipping in from RIGHT!
            t = (f - 1) / 90.0
            d, y = 12.6, 0.0
            half_w = d * (18.0 / 50.0)  # 4.536
            x_start = -ww * 0.5 - half_w * 0.96
            x_end = ww * 0.5 - half_w * 0.35
            x = x_start + (x_end - x_start) * (t ** 0.94)
            roll_deg = -7.0
            focus_dist = d
        elif f <= 102:
            # F92-102 whip transition matching ref F096: E exiting left, corner of D entering right!
            t = (f - 91) / 11.0
            d, y = 12.6, 0.0
            x = (ww * 0.5 - 1.58) + (handoff_x + dw * 0.14 - (ww * 0.5 - 1.58)) * ease_smooth(t)
            roll_deg = -7.0
            fstop = 3.2
            focus_dist = d
        elif f <= 182:
            # Act 2 close-up left-to-right glide filling ~92% frame height like ref F120
            t = (f - 103) / 79.0
            d, y = 8.4, 0.0
            half_w = d * (18.0 / 50.0)
            x_start = -dw * 0.5 + half_w * 0.18
            x_end = dw * 0.5 - half_w * 0.18
            x = x_start + (x_end - x_start) * t
            roll_deg = -7.0
            focus_dist = d
        elif f <= 216:
            # Pull-back lock straightening roll -7 -> 0, crackle flash behind D-E at F191-198
            t = ease_smooth((f - 183) / 33.0)
            d = 8.4 + (22.4 - 8.4) * (1.0 - (1.0 - t) ** 2.3)
            x = (dw * 0.5 - 0.54) * (1.0 - t)
            y = 0.0
            roll_deg = -7.0 * (1.0 - t)
            bell = math.sin(math.pi * min(max((f - 185) / 20.0, 0.0), 1.0))
            fstop = 11.0 - 8.8 * bell
            focus_dist = d * (1.0 + 0.28 * bell)
        elif f <= 325:
            # Dead-center level hero lock (~56% width, >82% pitch-black void!) + Act 3 Z-depth slams
            d, x, y = 22.4, 0.0, 0.0
            roll_deg = 0.0
            focus_dist = d
        else:
            # F326-335 rapid zoom back + intense horizontal motion-blur dissolve into dark smoke
            t = (f - 325) / 10.0
            d = 22.4 + 16.0 * (t ** 1.7)
            x = rng.uniform(-0.32, 0.32) * t
            y = rng.uniform(-0.15, 0.15) * t
            roll_deg = -2.0 * t
            fstop = 2.2
            focus_dist = 22.4

        for hit in slams:
            if 0 <= f - hit < 5:
                amp = 0.11 * (1.0 - (f - hit) / 5.0)
                x += rng.uniform(-amp, amp)
                y += rng.uniform(-amp, amp)
        for s0, s1, kind in strikes:
            if kind == "tl_to_br" and s0 <= f <= s1:
                amp = 0.045
                x += rng.uniform(-amp, amp)
                y += rng.uniform(-amp, amp)

        cam.location = (x, y, d)
        cam.rotation_euler = (0.0, 0.0, math.radians(roll_deg))
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)
        cam.data.dof.aperture_fstop = fstop
        cam.data.dof.focus_distance = focus_dist
        cam.data.dof.keyframe_insert("aperture_fstop", frame=f)
        cam.data.dof.keyframe_insert("focus_distance", frame=f)

        sweep.location.x = -16.0 + 32.0 * ((f % 76) / 76.0)
        sweep.keyframe_insert("location", frame=f)

    # Localized billowing dark-grey 3D volumetric smoke (keeps void >90% pure black!)
    s_l_mat, s_l_map = make_volume_smoke("SmokeLeftEntry", density_mult=0.28, noise_scale=0.52, color_val=0.55)
    s_l = add_volume_box(scene, "SmokeAct1Left", (-ww * 0.52, 0.6, -1.6), (4.8, 3.2, 1.8), s_l_mat)
    key_visibility(s_l, 10, 32, C.HERO_END)
    for f in (10, 32):
        s_l_map.inputs["Location"].default_value = ((f - 10) * 0.08, -(f - 10) * 0.02, 0.0)
        s_l_map.inputs["Location"].keyframe_insert("default_value", frame=f)

    s_w_mat, s_w_map = make_volume_smoke("SmokeWhipDark", density_mult=0.24, noise_scale=0.48, color_val=0.38)
    s_w = add_volume_box(scene, "SmokeWhip", (ww * 0.5 + 1.0, 0.8, -1.8), (6.5, 4.0, 2.2), s_w_mat)
    key_visibility(s_w, 88, 108, C.HERO_END)
    for f in (88, 108):
        s_w_map.inputs["Location"].default_value = ((f - 88) * 0.14, 0.0, 0.0)
        s_w_map.inputs["Location"].keyframe_insert("default_value", frame=f)

    s_b_mat, s_b_map = make_volume_smoke("SmokeBoltCurl", density_mult=0.14, noise_scale=0.45, color_val=0.22)
    s_b = add_volume_box(scene, "SmokeAct3Curl", (0.0, 0.2, -2.5), (12.0, 4.8, 1.6), s_b_mat)
    key_visibility(s_b, 246, C.HERO_END, C.HERO_END)
    for f in (246, C.HERO_END):
        s_b_map.inputs["Location"].default_value = ((f - 246) * 0.02, 0.0, (f - 246) * 0.01)
        s_b_map.inputs["Location"].keyframe_insert("default_value", frame=f)

    smoke_key = add_area_light(scene, "SmokeLight", (-ww * 0.65, 2.0, 8.0), 0.0, 9.0, 6.0, target=(-ww * 0.5, 0.5, -1.6))
    for f, val in ((1, 0.0), (9, 0.0), (14, 320.0), (26, 200.0), (33, 0.0), (88, 0.0), (96, 180.0), (108, 0.0)):
        smoke_key.data.energy = val
        smoke_key.data.keyframe_insert("energy", frame=f)

    # Razor-thin tapered fractal plasma 3D lightning BEHIND letters (z = -1.65)
    bolt_plasma = make_emitter("BoltPlasma", 26.0)
    flash_light = add_point_light(scene, "BoltRimFlash", (0.0, 0.5, -2.0), energy=0.0, radius=1.5)
    flash_events = []

    for idx, (s0, s1, kind) in enumerate(strikes):
        if kind == "pullback_arc":
            b = make_fractal_bolt(
                scene, rng, f"Bolt_{idx}",
                Vector((-6.8, 3.6, -1.65)), Vector((-1.4, 0.8, -1.65)),
                bolt_plasma, r_main_start=0.009, r_main_end=0.003,
                r_fork_start=0.004, r_fork_end=0.0018, r_twig=0.0018,
                depth=7, jag=0.90, branches=4,
            )
            key_visibility(b, s0, s1, C.HERO_END)
            flash_events.append((s0, s1, 1400.0, (-3.8, 2.0, -1.9)))
        elif kind == "bl_to_tr":
            b = make_fractal_bolt(
                scene, rng, f"Bolt_{idx}",
                Vector((-8.2, -3.5, -1.65)), Vector((2.6, 3.8, -1.65)),
                bolt_plasma, r_main_start=0.0095, r_main_end=0.0035,
                r_fork_start=0.0042, r_fork_end=0.0018, r_twig=0.0018,
                depth=7, jag=1.10, branches=6,
            )
            key_visibility(b, s0, s1, C.HERO_END)
            flash_events.append((s0, s1, 2000.0, (-2.2, 0.2, -2.0)))
        elif kind == "tl_to_br":
            b = make_fractal_bolt(
                scene, rng, f"Bolt_{idx}",
                Vector((-2.4, 4.4, -1.65)), Vector((7.8, -4.1, -1.65)),
                bolt_plasma, r_main_start=0.010, r_main_end=0.0035,
                r_fork_start=0.0042, r_fork_end=0.0018, r_twig=0.0018,
                depth=7, jag=1.16, branches=7,
            )
            key_visibility(b, s0, s1, C.HERO_END)
            # Subtle jitter during F286-322 so lightning crackles dynamically behind DEVI 70MM
            for f in range(s0, s1 + 1):
                b.location = (rng.uniform(-0.08, 0.08), rng.uniform(-0.05, 0.05), 0.0)
                b.keyframe_insert("location", frame=f)
            flash_events.append((s0, s1, 2400.0, (1.8, 0.6, -2.0)))

    for f in range(1, C.HERO_END + 1):
        energy = 0.0
        pos = Vector((0.0, 0.4, -2.0))
        for s0, s1, peak, loc in flash_events:
            if s0 <= f <= s1:
                step = f - s0
                pulse = 1.0 if step in (0, 4, 9, 16, 24) else (0.35 if step % 3 == 0 else 0.72)
                if peak * pulse > energy:
                    energy = peak * pulse
                    pos = Vector(loc)
        flash_light.data.energy = energy
        flash_light.location = pos
        flash_light.data.keyframe_insert("energy", frame=f)
        flash_light.keyframe_insert("location", frame=f)

    # Razor-thin diagonal white spark needles drifting in pitch-black depth
    spark_mat = make_emitter("SparkNeedle", 7.5)
    for first, last, span in ((1, 98, ww + 8.0), (101, 182, dw + 6.0)):
        for _ in range(120):
            me = bpy.data.meshes.new("spark")
            ln = rng.uniform(0.14, 0.36)
            th = rng.uniform(0.0018, 0.0038)
            me.from_pydata([(-ln, 0.0, 0.0), (0.0, th, 0.0), (ln, 0.0, 0.0), (0.0, -th, 0.0)], [], [(0, 1, 2, 3)])
            me.materials.append(spark_mat)
            o = link(scene, bpy.data.objects.new("spark", me))
            p = Vector((rng.uniform(-span * 0.65, span * 0.65), rng.uniform(-2.6, 3.0), rng.uniform(-2.2, 2.2)))
            v = Vector((rng.uniform(0.04, 0.14), rng.uniform(-0.04, 0.04), 0.0))
            o.rotation_euler.z = math.atan2(v.y, v.x)
            for f in (first, last):
                o.location = p + v * (f - first)
                o.keyframe_insert("location", frame=f)
            key_visibility(o, first, last, C.HERO_END)

    setup_glare(scene, strength=0.18, threshold=1.65, size_int=6, size_float=0.40, transparent_preserve=False)
    return scene


def build_storm_sky_scene():
    """Act 4 (F336..477): Non-stop Aaradhana 0.5s storm cadence right through F477."""
    scene = reset_scene()
    scene.render.film_transparent = False
    scene.render.image_settings.color_mode = "RGB"
    scene.render.use_motion_blur = False
    scene.view_settings.exposure = -0.10
    strikes = C.sky_strikes()
    rng = random.Random(4040)

    w = bpy.data.worlds.new("StormSkyPitch")
    scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = nt.nodes.get("Background") or nt.nodes.new("ShaderNodeBackground")
    set_input(bg, "Color", (0.008, 0.008, 0.010, 1.0))
    set_input(bg, "Strength", 1.0)

    cam = add_camera(scene, lens=28.0)
    cam.location = (0.0, 0.0, 14.0)
    cam.rotation_euler = (0.0, 0.0, 0.0)
    for f in range(C.ACT4, C.N + 1):
        t = min(max((f - C.ACT4) / (408 - C.ACT4), 0.0), 1.0)
        e = 1.0 - (1.0 - t) ** 3
        cam.data.lens = 40.0 - 12.0 * e  # matches 2.15x -> 1.0x facade pull-out!
        cam.data.keyframe_insert("lens", frame=f)

    # Low moonlight rim so rolling storm clouds hold moody dark-grey depth
    add_area_light(scene, "StormRimL", (-10.0, 9.0, 4.0), 260.0, 26.0, 7.0, target=(0.0, 2.8, -6.0))
    add_area_light(scene, "StormRimR", (10.0, 9.0, 4.0), 220.0, 24.0, 6.5, target=(0.0, 2.8, -6.0))

    c_mat_1, c_map_1 = make_volume_smoke("ThunderCloudMain", density_mult=0.62, noise_scale=0.35, color_val=0.38)
    add_volume_box(scene, "CloudBankMain", (0.0, 3.6, -6.5), (17.0, 4.4, 3.3), c_mat_1)
    c_mat_2, c_map_2 = make_volume_smoke("ThunderCloudLow", density_mult=0.45, noise_scale=0.56, color_val=0.44)
    add_volume_box(scene, "CloudBankDetail", (0.0, 2.8, -4.8), (16.5, 3.5, 2.1), c_mat_2)

    for f in (C.ACT4, C.N):
        df = f - C.ACT4
        c_map_1.inputs["Location"].default_value = (-df * 0.022, df * 0.004, df * 0.005)
        c_map_1.inputs["Location"].keyframe_insert("default_value", frame=f)
        c_map_2.inputs["Location"].default_value = (-df * 0.036, -df * 0.004, df * 0.008)
        c_map_2.inputs["Location"].keyframe_insert("default_value", frame=f)

    bolt_hot = make_emitter("SkyBoltPlasma", 34.0)
    bolt_peak = make_emitter("SkyBoltPeak", 44.0)
    sky_flash = add_point_light(scene, "CloudFlash", (0.0, 3.6, -5.2), energy=0.0, radius=2.8)
    flash_defs = []

    def add_sky_bolt(name, s0, s1, start, end, mat, r0=0.016, branches=8, jag=1.12):
        b = make_fractal_bolt(
            scene, rng, name, Vector(start), Vector(end), mat,
            r_main_start=r0, r_main_end=r0 * 0.35,
            r_fork_start=r0 * 0.45, r_fork_end=0.002, r_twig=0.002,
            depth=7, jag=jag, branches=branches,
        )
        key_visibility(b, s0, s1, C.N)
        return b

    for idx, (s0, s1, kind) in enumerate(strikes):
        if kind == "upper_left":
            add_sky_bolt(f"SB_{idx}", s0, s1, (-7.2, 5.9, -4.6), (-4.6, 0.3, -4.6), bolt_hot, 0.016, 8)
            flash_defs.append((s0, s1, 5200.0, (-5.8, 3.6, -5.4)))
        elif kind == "cloud_roll_right":
            # Internal billowing storm cloud illumination right/center
            flash_defs.append((s0, s1, 4600.0, (4.8, 3.9, -5.4)))
        elif kind == "double_left_right":
            add_sky_bolt(f"SBL_{idx}", s0, s1, (-6.4, 5.9, -4.6), (-9.0, 0.4, -4.6), bolt_hot, 0.017, 8)
            add_sky_bolt(f"SBR_{idx}", s0, s1, (5.8, 5.9, -4.6), (9.2, 0.5, -4.6), bolt_hot, 0.017, 8)
            flash_defs.append((s0, s1, 6800.0, (0.0, 3.8, -5.4)))
        elif kind == "internal_cloud_flash":
            add_sky_bolt(f"SBIC_{idx}", s0, s1, (-2.8, 5.9, -4.6), (-4.8, 0.9, -4.6), bolt_hot, 0.014, 6)
            flash_defs.append((s0, s1, 10500.0, (-2.2, 3.9, -5.2)))
        elif kind == "wide_web":
            # Wide horizontal + vertical multi-branching lightning web across entire top sky
            add_sky_bolt(f"SBW1_{idx}", s0, s1, (-10.5, 4.4, -4.6), (10.5, 3.8, -4.6), bolt_hot, 0.016, 12, 1.0)
            add_sky_bolt(f"SBW2_{idx}", s0, s1, (-4.2, 5.9, -4.6), (-2.2, 0.3, -4.6), bolt_hot, 0.015, 7)
            add_sky_bolt(f"SBW3_{idx}", s0, s1, (4.8, 5.9, -4.6), (6.4, 0.4, -4.6), bolt_hot, 0.015, 7)
            flash_defs.append((s0, s1, 8800.0, (0.0, 4.0, -5.2)))
        elif kind == "double_vert_left_center":
            add_sky_bolt(f"SBV1_{idx}", s0, s1, (-5.8, 6.0, -4.6), (-5.0, 0.3, -4.6), bolt_hot, 0.018, 9)
            add_sky_bolt(f"SBV2_{idx}", s0, s1, (0.2, 6.0, -4.5), (-0.4, 0.2, -4.5), bolt_peak, 0.020, 10)
            flash_defs.append((s0, s1, 9200.0, (-1.8, 3.8, -5.2)))
        elif kind == "massive_center_right":
            add_sky_bolt(f"SBM1_{idx}", s0, s1, (0.2, 6.2, -4.5), (0.8, 0.1, -4.5), bolt_peak, 0.021, 11)
            add_sky_bolt(f"SBM2_{idx}", s0, s1, (5.6, 5.9, -4.6), (8.6, 0.3, -4.6), bolt_hot, 0.017, 9)
            flash_defs.append((s0, s1, 11000.0, (2.2, 3.9, -5.2)))
        elif kind == "final_cloud_flash":
            # Blazing final internal thundercloud flash behind top-center roofline + trailing crackle
            add_sky_bolt(f"SBF_{idx}", s0, s1, (-0.8, 6.0, -4.6), (2.2, 0.5, -4.6), bolt_hot, 0.014, 7)
            flash_defs.append((s0, s1, 9600.0, (0.2, 3.9, -5.2)))

    for f in range(C.ACT4, C.N + 1):
        energy = 0.0
        pos = Vector((0.0, 3.8, -5.2))
        for s0, s1, peak, loc in flash_defs:
            if s0 <= f <= s1:
                step = f - s0
                dur = max(1.0, float(s1 - s0))
                if s0 >= 465:
                    pulse = max(0.32, 1.0 - 0.65 * (step / dur))
                else:
                    pulse = 1.0 if step in (0, 3, 7, 11) else (0.48 if step % 2 == 0 else 0.80)
                if peak * pulse > energy:
                    energy = peak * pulse
                    pos = Vector(loc)
        sky_flash.data.energy = energy
        sky_flash.location = pos
        sky_flash.data.keyframe_insert("energy", frame=f)
        sky_flash.keyframe_insert("location", frame=f)

    setup_glare(scene, strength=0.20, threshold=1.60, size_int=6, size_float=0.42, transparent_preserve=False)
    return scene


def build_watermark_scene():
    """Genuine 3D extruded beveled forward-italic brushed steel `mr_vikky__07` (48 frames)."""
    scene = reset_scene()
    font = load_font()
    scene.render.resolution_x = 560
    scene.render.resolution_y = 120
    scene.render.film_transparent = True
    scene.render.use_motion_blur = False
    scene.render.image_settings.color_mode = "RGBA"
    scene.cycles.samples = 16

    add_hdri_studio_world(scene, hdri_strength=1.0, camera_pitch_black=False)
    front_mat = make_front_satin_steel("WMFrontAluminum", base_rgb=(0.50, 0.50, 0.52))
    side_mat = make_side_gunmetal("WMSideGunmetal", base_rgb=(0.09, 0.09, 0.10))
    ob = add_3d_text(
        scene, "mr_vikky__07", 1.0, front_mat, side_mat, font,
        shear=0.26, x_stretch=1.18, extrude_half_k=0.085, bevel_k=0.016, letter_spacing=1.04,
    )

    cam = add_camera(scene)
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = max(ob.dimensions.x * 1.12, ob.dimensions.y * 1.38 * (560.0 / 120.0))
    cam.location = (0.0, 0.0, 10.0)

    add_area_light(scene, "WMKey", (-3.5, 3.0, 6.0), 160.0, 5.5)
    add_area_light(scene, "WMFill", (4.0, -1.5, 6.0), 70.0, 4.5)
    sweep = add_area_light(scene, "WMSweep", (-8.5, 0.4, 2.2), 200.0, 0.4, 3.2)
    for i in range(C.WM_N):
        sweep.location.x = -8.5 + 17.0 * (i / max(1, C.WM_N - 1))
        sweep.keyframe_insert("location", frame=i + 1)

    setup_glare(scene, strength=0.14, threshold=1.70, size_int=4, size_float=0.28, transparent_preserve=True)
    return scene


def render_frame(scene, frame, dest):
    if dest.exists() and dest.stat().st_size > 1000:
        return
    scene.frame_set(frame)
    tmp = dest.with_name("tmp_" + dest.name)
    scene.render.filepath = str(tmp)
    bpy.ops.render.render(write_still=True)
    os.replace(tmp, dest)
    print(f"[render] wrote {dest.name} ({dest.stat().st_size} bytes)", flush=True)


def main():
    if A.watermark:
        scene = build_watermark_scene()
        indices = range(C.WM_N) if A.watermark == "all" else [int(i) for i in A.watermark.split(",") if i.strip()]
        out_dir = BUILD / "wm"
        out_dir.mkdir(parents=True, exist_ok=True)
        for idx in indices:
            render_frame(scene, idx + 1, out_dir / f"wm_{idx:02d}.png")
        return

    if A.calib:
        # Phase 3 calibration frames (includes late Act 4 frames for hard QA gate!)
        cal_dir = BUILD / "calib"
        cal_dir.mkdir(parents=True, exist_ok=True)
        hero_s = build_hero_scene()
        for f in (1, 96, 120, 216, 252, 292):
            render_frame(hero_s, f, cal_dir / f"hero_{f:04d}.png")
        sky_s = build_storm_sky_scene()
        for f in (396, 412, 434, 458, 470):
            render_frame(sky_s, f, cal_dir / f"sky_{f:04d}.png")
        print("[render] Phase-3 calibration renders complete", flush=True)
        return

    out_dir = BUILD / "frames"
    out_dir.mkdir(parents=True, exist_ok=True)

    if A.smoke:
        hero_s = build_hero_scene()
        hero_s.render.resolution_percentage = 25
        hero_s.cycles.samples = 4
        smoke_dir = BUILD / "smoke"
        smoke_dir.mkdir(parents=True, exist_ok=True)
        render_frame(hero_s, 1, smoke_dir / "smoke_f001.png")
        render_frame(hero_s, 216, smoke_dir / "smoke_f216.png")
        sky_s = build_storm_sky_scene()
        sky_s.render.resolution_percentage = 25
        sky_s.cycles.samples = 4
        render_frame(sky_s, 458, smoke_dir / "smoke_f458.png")
        print("[render] Blender 4.5.18 LTS V3 smoke gate PASSED", flush=True)
        return

    if A.frames:
        frames = sorted(int(x) for x in A.frames.split(",") if x.strip())
    elif A.shard is not None:
        frames = C.shard_frames(A.shard, A.shards)
    else:
        raise RuntimeError("Specify --shard, --frames, --watermark, --calib, or --smoke")

    hero_frames = [f for f in frames if 1 <= f <= C.HERO_END]
    sky_frames = [f for f in frames if C.ACT4 <= f <= C.N]

    if hero_frames:
        hero_s = build_hero_scene()
        for f in hero_frames:
            render_frame(hero_s, f, out_dir / f"hero_{f:04d}.png")

    if sky_frames:
        sky_s = build_storm_sky_scene()
        for f in sky_frames:
            render_frame(sky_s, f, out_dir / f"sky_{f:04d}.png")


main()
