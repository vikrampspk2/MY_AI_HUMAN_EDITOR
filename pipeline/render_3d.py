"""Blender 4.5.18 LTS Cycles CPU renderer (100% genuine 3D, zero 2D hacks).

Renders:
  - Hero frames 1..335 -> build/frames/hero_XXXX.png
      Act 1 (F1-91): WELCOME 3D brushed silver + 3D volumetric smoke (F1-26) + 100 3D sparks
      Transition (F92-100): Fast motion-blurred camera whip through 3D volumetric smoke
      Act 2 (F101-182): DEVI 3D brushed silver + swirling upper-left 3D smoke (F101-122) + sparks
      Pull-Back (F183-216): Roll straightens to 0 deg, DoF blur + top-left 3D lightning arc
      Act 3 (F228-335): Sequential 7-0-M-M depth slams + behind-text 3D forked lightning
                        illuminating 3D volumetric smoke + beat-synced micro-shake + whip zoom
  - Act 4 storm sky frames 336..477 -> build/frames/sky_XXXX.png
      Real 3D volumetric thundercloud domains + beat-snapped 3D forked white lightning
      + embedded storm flash point lights + CompositorNodeGlare FOG_GLOW
  - Genuine 3D brushed-silver watermark loop -> build/wm/wm_XX.png (48 frames, RGBA)

Usage:
  blender -b --factory-startup --python-exit-code 1 -P pipeline/render_3d.py -- --build build [opts]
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
    ap.add_argument("--smoke", action="store_true", help="fast API smoke check on Blender 4.5.18")
    return ap.parse_args(argv)


A = parse_args()
BUILD = Path(A.build).resolve()


def set_input(node, name, value):
    """Safely set a shader/compositor node input socket if present in this Blender version."""
    sock = node.inputs.get(name)
    if sock is None:
        return False
    try:
        sock.default_value = value
        return True
    except Exception as e:
        print(f"[render] WARN: could not set {node.name}.{name}={value!r}: {e}", flush=True)
        return False


def load_font():
    p = BUILD / "Anton-Regular.ttf"
    if p.exists() and p.stat().st_size > 10_000:
        return bpy.data.fonts.load(str(p))
    fallback = Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf")
    if fallback.exists():
        return bpy.data.fonts.load(str(fallback))
    return None


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.edit.keyframe_new_interpolation_type = "LINEAR"
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    c = scene.cycles
    c.device = "CPU"
    c.samples = 16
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
    c.sample_clamp_indirect = 6.0

    r = scene.render
    r.resolution_x = C.W
    r.resolution_y = C.H
    r.resolution_percentage = 100
    r.fps = C.FPS
    r.use_persistent_data = True
    r.use_motion_blur = True
    r.motion_blur_shutter = 0.68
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
    scene.collection.objects.link(obj)
    return obj


def setup_glare(scene, strength=0.45, threshold=1.1, size_int=7, size_float=0.62, transparent_preserve=False):
    """Blender 4.5.18 LTS safe CompositorNodeGlare (NO bare glare.mix assignment)."""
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
        g.mix = -0.35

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


def make_brushed_steel(name="BrushedSilver", base_val=0.76, roughness=0.28, bump_strength=0.24):
    """Pure monochrome ~55 deg diagonal brushed silver-steel (ZERO tint)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF") or nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_input(bsdf, "Base Color", (base_val, base_val, base_val, 1.0))
    set_input(bsdf, "Metallic", 0.92)
    set_input(bsdf, "Roughness", roughness)
    set_input(bsdf, "Anisotropic", 0.78)
    set_input(bsdf, "Anisotropic Rotation", 0.15)
    set_input(bsdf, "Specular IOR Level", 0.65)

    geo = nt.nodes.new("ShaderNodeNewGeometry")
    rot = nt.nodes.new("ShaderNodeMapping")
    rot.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(-55.0))
    stretch = nt.nodes.new("ShaderNodeMapping")
    stretch.inputs["Scale"].default_value = (1.2, 62.0, 4.0)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    set_input(noise, "Scale", 1.0)
    set_input(noise, "Detail", 3.5)
    set_input(noise, "Roughness", 0.55)
    bump = nt.nodes.new("ShaderNodeBump")
    set_input(bump, "Strength", bump_strength)
    set_input(bump, "Distance", 0.03)

    nt.links.new(geo.outputs["Position"], rot.inputs["Vector"])
    nt.links.new(rot.outputs["Vector"], stretch.inputs["Vector"])
    nt.links.new(stretch.outputs["Vector"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # Slight roughness micro-variation along brushed grain
    rmap = nt.nodes.new("ShaderNodeMapRange")
    set_input(rmap, "From Min", 0.25)
    set_input(rmap, "From Max", 0.75)
    set_input(rmap, "To Min", max(0.14, roughness - 0.08))
    set_input(rmap, "To Max", min(0.50, roughness + 0.10))
    nt.links.new(noise.outputs["Fac"], rmap.inputs["Value"])
    nt.links.new(rmap.outputs["Result"], bsdf.inputs["Roughness"])
    return m


def make_emitter(name, strength):
    """Pure white emissive material (zero color tint)."""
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


def make_volume_smoke(name, density_mult=0.65, noise_scale=0.55, color_val=0.88, emission_val=0.0):
    """Genuine Blender 3D Principled Volume procedural monochrome smoke/storm cloud."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    pv = nt.nodes.new("ShaderNodeVolumePrincipled")
    set_input(pv, "Color", (color_val, color_val, color_val, 1.0))
    set_input(pv, "Anisotropy", 0.35)
    set_input(pv, "Emission Color", (color_val, color_val, color_val, 1.0))
    set_input(pv, "Emission Strength", float(emission_val))

    coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.name = "SmokeScroll"
    mapping.inputs["Scale"].default_value = (1.0, 1.3, 1.0)

    noise = nt.nodes.new("ShaderNodeTexNoise")
    set_input(noise, "Scale", float(noise_scale))
    set_input(noise, "Detail", 4.0)
    set_input(noise, "Roughness", 0.62)

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.42
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 0.78
    ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)

    # Soft spherical/box edge fade in Object coordinates (prevents sharp cube borders!)
    grad = nt.nodes.new("ShaderNodeTexGradient")
    grad.gradient_type = "QUADRATIC_SPHERE"
    gmap = nt.nodes.new("ShaderNodeMapping")
    gmap.inputs["Location"].default_value = (0.0, 0.0, 0.0)
    gmap.inputs["Scale"].default_value = (1.05, 1.05, 1.05)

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
    return m, mapping, pv


def add_volume_box(scene, name, location, scale, mat):
    bpy.ops.mesh.primitive_cube_add(size=2.0, location=location)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    # Remove any default collection link duplicates safely
    if obj.name not in scene.collection.objects:
        link(scene, obj)
    return obj


def add_3d_text(scene, body, height, mat, font, shear=0.0, extrude_k=0.085, bevel_k=0.013):
    cu = bpy.data.curves.new(body, "FONT")
    cu.body = body
    if font is not None:
        cu.font = font
    cu.shear = shear
    cu.align_x = "CENTER"
    cu.align_y = "CENTER"
    cu.materials.append(mat)
    ob = link(scene, bpy.data.objects.new(body, cu))
    bpy.context.view_layer.update()
    k = height / max(ob.dimensions.y, 1e-3)
    cu.size *= k
    cu.extrude = height * extrude_k
    cu.bevel_depth = height * bevel_k
    cu.bevel_resolution = 3
    bpy.context.view_layer.update()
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


def add_point_light(scene, name, loc, energy=0.0, radius=1.2):
    li = bpy.data.lights.new(name, "POINT")
    li.energy = energy
    li.color = (1.0, 1.0, 1.0)
    li.shadow_soft_size = radius
    ob = link(scene, bpy.data.objects.new(name, li))
    ob.location = loc
    return ob


def add_studio_world(scene, bg_strength=0.65, camera_pitch_black=True):
    """Monochrome brushed-band reflection world; camera rays see pure pitch-black void."""
    w = bpy.data.worlds.new("StudioMono")
    scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")

    coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.4, 5.5, 1.4)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.42
    ramp.color_ramp.elements[0].color = (0.04, 0.04, 0.04, 1.0)
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)

    refl_bg = nt.nodes.new("ShaderNodeBackground")
    set_input(refl_bg, "Strength", bg_strength)

    nt.links.new(coord.outputs["Generated"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], refl_bg.inputs["Color"])

    if camera_pitch_black:
        lp = nt.nodes.new("ShaderNodeLightPath")
        black_bg = nt.nodes.new("ShaderNodeBackground")
        set_input(black_bg, "Color", (0.0, 0.0, 0.0, 1.0))
        set_input(black_bg, "Strength", 1.0)
        mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs["Fac"])
        nt.links.new(refl_bg.outputs["Background"], mix.inputs[1])
        nt.links.new(black_bg.outputs["Background"], mix.inputs[2])
        nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    else:
        nt.links.new(refl_bg.outputs["Background"], out.inputs["Surface"])


def add_camera(scene, lens=50.0):
    cam = bpy.data.cameras.new("MainCam")
    cam.lens = lens
    cam.sensor_width = 36.0
    cam.clip_end = 250.0
    ob = link(scene, bpy.data.objects.new("MainCam", cam))
    scene.camera = ob
    return ob


def make_forked_bolt(scene, rng, name, start, end, mat, radius=0.045, depth=6, jag=1.15, branches=6, z_jit=0.12):
    """Genuine 3D branching emissive lightning mesh (recursive midpoint displacement)."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 2
    cu.materials.append(mat)

    def subdivide(a, b, d, j):
        pts = [a.copy(), b.copy()]
        for _ in range(d):
            nxt = [pts[0]]
            for p, q in zip(pts, pts[1:]):
                mid = (p + q) * 0.5 + Vector((
                    rng.uniform(-j, j),
                    rng.uniform(-j * 0.55, j * 0.55),
                    rng.uniform(-z_jit, z_jit),
                ))
                nxt.extend([mid, q])
            pts = nxt
            j *= 0.54
        return pts

    def add_spline(pts, width_mult):
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        denom = max(1, len(pts) - 1)
        for i, p in enumerate(pts):
            sp.points[i].co = (p.x, p.y, p.z, 1.0)
            sp.points[i].radius = width_mult * (1.0 - 0.78 * (i / denom))

    trunk = subdivide(start, end, depth, jag)
    add_spline(trunk, 1.0)
    span = (end - start).length
    for b_idx in range(branches):
        if len(trunk) < 12:
            break
        i = rng.randrange(max(3, len(trunk) // 6), len(trunk) - max(4, len(trunk) // 6))
        origin = trunk[i]
        side = -1.0 if (b_idx % 2 == 0) else 1.0
        tip = origin + Vector((
            side * rng.uniform(span * 0.14, span * 0.34),
            rng.uniform(-span * 0.32, -span * 0.04),
            rng.uniform(-0.15, 0.15),
        ))
        sub = subdivide(origin, tip, max(3, depth - 2), jag * 0.45)
        add_spline(sub, 0.52)
        # Occasional secondary fork twig
        if rng.random() < 0.55 and len(sub) > 6:
            j = rng.randrange(2, len(sub) - 2)
            tip2 = sub[j] + Vector((rng.uniform(-span * 0.12, span * 0.12), rng.uniform(-span * 0.16, 0.0), 0.0))
            add_spline(subdivide(sub[j], tip2, 3, jag * 0.25), 0.30)

    return link(scene, bpy.data.objects.new(name, cu))


def key_visibility(obj, first, last, max_frame=C.N):
    """Render object strictly on frames [first, last]."""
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
    beats = C.load_beats(BUILD)
    slams = C.slam_frames(beats)
    strikes = C.hero_strikes(beats)
    rng = random.Random(707)

    add_studio_world(scene, bg_strength=0.62, camera_pitch_black=True)
    steel_mat = make_brushed_steel("HeroSteel", base_val=0.76, roughness=0.28, bump_strength=0.24)

    # Pure white/silver studio light rig (ZERO color tint)
    add_area_light(scene, "Key", (-8.0, 6.5, 14.0), 2600, 9.0, 5.0)
    add_area_light(scene, "Fill", (9.5, -3.5, 12.5), 900, 6.5, 4.5)
    add_area_light(scene, "RimL", (-13.0, 2.0, -2.5), 1800, 1.4, 9.0)
    add_area_light(scene, "RimR", (13.0, 3.0, -2.5), 1800, 1.4, 9.0)
    add_area_light(scene, "BackEdge", (0.0, 9.5, -5.0), 1100, 13.0, 1.2)
    sweep = add_area_light(scene, "SpecularSweep", (-15.0, 1.2, 7.5), 1200, 0.8, 10.5)

    # Giant ultra-bold condensed italic WELCOME (shear=0.24)
    welcome = add_3d_text(scene, "WELCOME", 4.65, steel_mat, font, shear=0.24)
    key_visibility(welcome, 1, 95, C.HERO_END)

    # Monumental DEVI
    devi = add_3d_text(scene, "DEVI", 3.15, steel_mat, font, shear=0.0)
    devi.location = (0.0, 0.0, 0.0)
    key_visibility(devi, 96, C.HERO_END, C.HERO_END)
    for f in range(96, C.HERO_END + 1):
        # Center on F101-222, lift smoothly upward as 70 MM slams underneath at F228+
        y = 0.0 if f <= 220 else 1.08 * ease_smooth((f - 220) / 14.0)
        devi.location = (0.0, y, 0.0)
        devi.keyframe_insert("location", frame=f)

    # Individual 3D brushed-steel characters: 7 -> 0 -> M -> M
    letters = [add_3d_text(scene, ch, 1.72, steel_mat, font, shear=0.0) for ch in "70MM"]
    widths = [o.dimensions.x for o in letters]
    gaps = [0.16, 0.68, 0.16]
    cursor = -(sum(widths) + sum(gaps)) / 2.0
    for i, (ob, hit) in enumerate(zip(letters, slams)):
        home_x = cursor + widths[i] * 0.5
        cursor += widths[i] + (gaps[i] if i < 3 else 0.0)
        appear = max(228, hit - 7)
        for f in range(appear, C.HERO_END + 1):
            t = min(max((f - (hit - 7)) / 7.0, 0.0), 1.0)
            bounce = -0.32 * math.sin(math.pi * min(max((f - hit) / 4.0, 0.0), 1.0))
            ob.location = (home_x, -1.62, 13.5 * (1.0 - t ** 3) + bounce)
            ob.keyframe_insert("location", frame=f)
        key_visibility(ob, appear, C.HERO_END, C.HERO_END)

    # Camera animation across F1..335 (7 deg CCW roll on close-up glides, straightens by F216)
    cam = add_camera(scene, lens=50.0)
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_fstop = 11.0
    ww = welcome.dimensions.x
    dw = devi.dimensions.x

    for f in range(1, C.HERO_END + 1):
        roll_deg = 0.0
        fstop = 11.0
        focus_dist = 15.0
        if f <= 91:
            # Act 1: tight left-to-right close-up glide across WELCOME (~95% height, ~7 deg roll)
            t = (f - 1) / 90.0
            d, y = 13.2, 0.0
            x = -ww * 0.43 + (ww * 0.86) * t
            roll_deg = -7.0
            focus_dist = d
        elif f <= 95:
            # Exit whip into smoke
            t = (f - 91) / 4.0
            d, y = 13.2 + 2.2 * t, 0.0
            x = ww * 0.43 + 4.8 * t
            roll_deg = -7.0
            fstop = 2.8
            focus_dist = d
        elif f <= 100:
            # Smoke whip into DEVI
            t = (f - 95) / 5.0
            d, y = 10.6 - 1.4 * t, 0.0
            x = -dw * 0.65 + (dw * 0.28) * t
            roll_deg = -7.0
            fstop = 2.8
            focus_dist = d
        elif f <= 182:
            # Act 2: tight left-to-right close-up glide across DEVI
            t = (f - 101) / 81.0
            d, y = 9.2, 0.0
            x = -dw * 0.37 + (dw * 0.74) * t
            roll_deg = -7.0
            focus_dist = d
        elif f <= 216:
            # Pull-back lock: straighten roll 7 -> 0, heavy DoF blur peaking around F194 (~00:08)
            t = ease_smooth((f - 183) / 33.0)
            d = 9.2 + (20.0 - 9.2) * (1.0 - (1.0 - t) ** 2.4)
            x = (dw * 0.37) * (1.0 - t)
            y = 0.0
            roll_deg = -7.0 * (1.0 - t)
            blur_bell = math.sin(math.pi * min(max((f - 185) / 22.0, 0.0), 1.0))
            fstop = 11.0 - 9.2 * blur_bell
            focus_dist = d * (1.0 + 0.35 * blur_bell)
        elif f <= 330:
            # Dead-center level hero lock + Act 3 70MM slams
            d, x, y = 20.0, 0.0, 0.0
            roll_deg = 0.0
            focus_dist = d
        else:
            # Rapid zoom/whip dissolve into Act 4 theatre reveal (F331..335)
            t = (f - 330) / 5.0
            d = 20.0 - 12.5 * (t ** 1.6)
            x = 0.8 * t
            y = 0.4 * t
            roll_deg = -3.5 * t
            fstop = 2.0
            focus_dist = d

        # Beat-synced camera micro-shake on 70MM slams and major lightning
        for hit in slams:
            if 0 <= f - hit < 6:
                amp = 0.16 * (1.0 - (f - hit) / 6.0)
                x += rng.uniform(-amp, amp)
                y += rng.uniform(-amp, amp)
        for s0, s1, kind in strikes:
            if "main_diag" in kind and s0 <= f <= s1:
                amp = 0.09 if "peak" in kind else 0.05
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

        sweep.location.x = -15.0 + 30.0 * ((f % 84) / 84.0)
        sweep.keyframe_insert("location", frame=f)

    # REAL 3D Principled Volume smoke domains (hidden when inactive -> blazing CPU speed!)
    smoke_entry_mat, smoke_entry_map, _ = make_volume_smoke("SmokeEntry", density_mult=0.72, noise_scale=0.55, color_val=0.86)
    smoke_entry_l = add_volume_box(scene, "SmokeAct1Left", (-ww * 0.42, 0.4, 2.2), (6.5, 4.5, 3.2), smoke_entry_mat)
    key_visibility(smoke_entry_l, 1, 26, C.HERO_END)
    for f in (1, 26):
        smoke_entry_map.inputs["Location"].default_value = (f * 0.09, -f * 0.04, f * 0.03)
        smoke_entry_map.inputs["Location"].keyframe_insert("default_value", frame=f)

    smoke_whip_mat, smoke_whip_map, _ = make_volume_smoke("SmokeWhip", density_mult=1.25, noise_scale=0.45, color_val=0.88)
    smoke_whip = add_volume_box(scene, "SmokeTransitionWhip", (0.0, 0.0, 7.2), (18.0, 8.0, 6.0), smoke_whip_mat)
    key_visibility(smoke_whip, 92, 100, C.HERO_END)
    for f in (92, 100):
        smoke_whip_map.inputs["Location"].default_value = ((f - 92) * 0.38, 0.0, (f - 92) * 0.12)
        smoke_whip_map.inputs["Location"].keyframe_insert("default_value", frame=f)

    smoke_act2_mat, smoke_act2_map, _ = make_volume_smoke("SmokeAct2", density_mult=0.68, noise_scale=0.62, color_val=0.86)
    smoke_act2 = add_volume_box(scene, "SmokeAct2UpperLeft", (-dw * 0.42, 1.5, 1.6), (4.8, 3.2, 2.5), smoke_act2_mat)
    key_visibility(smoke_act2, 101, 122, C.HERO_END)
    for f in (101, 122):
        smoke_act2_map.inputs["Location"].default_value = ((f - 101) * 0.10, -(f - 101) * 0.05, 0.0)
        smoke_act2_map.inputs["Location"].keyframe_insert("default_value", frame=f)

    # Volumetric haze strictly BEHIND text during Act 3 lightning (physically lit by 3D bolts!)
    smoke_back_mat, smoke_back_map, _ = make_volume_smoke("SmokeBehindText", density_mult=0.42, noise_scale=0.38, color_val=0.92)
    smoke_back = add_volume_box(scene, "SmokeAct3Back", (0.0, 0.0, -2.5), (14.5, 6.8, 2.2), smoke_back_mat)
    key_visibility(smoke_back, 236, C.HERO_END, C.HERO_END)
    for f in (236, C.HERO_END):
        smoke_back_map.inputs["Location"].default_value = ((f - 236) * 0.025, 0.0, (f - 236) * 0.015)
        smoke_back_map.inputs["Location"].keyframe_insert("default_value", frame=f)

    # Soft key light illuminating entry smoke on F1-26, F92-100, F101-122
    smoke_light = add_area_light(scene, "SmokeKey", (-6.0, 3.0, 11.0), 0.0, 12.0, 8.0, target=(-2.0, 0.0, 0.0))
    for f, val in ((1, 900.0), (26, 550.0), (27, 0.0), (91, 0.0), (96, 1800.0), (100, 900.0),
                   (101, 800.0), (122, 400.0), (123, 0.0), (330, 0.0), (335, 1100.0)):
        smoke_light.data.energy = val
        smoke_light.data.keyframe_insert("energy", frame=f)

    # REAL 3D Emissive Branching Lightning Meshes BEHIND text (z = -1.65)
    bolt_hot = make_emitter("BoltHot", 55.0)
    bolt_mid = make_emitter("BoltMid", 32.0)
    flash_light = add_point_light(scene, "LightningFlash", (-1.5, 1.8, -1.9), energy=0.0, radius=1.8)
    flash_events = []

    for idx, (s0, s1, kind) in enumerate(strikes):
        if kind == "pullback_arc":
            b = make_forked_bolt(
                scene, rng, f"Bolt_{idx}",
                Vector((-6.5, 4.4, -1.6)), Vector((-1.8, 1.2, -1.6)),
                bolt_mid, radius=0.028, depth=5, jag=0.75, branches=3,
            )
            key_visibility(b, s0, s1, C.HERO_END)
            flash_events.append((s0, s1, 4000.0, (-3.5, 2.5, -1.9)))
        elif kind == "lower_left":
            b = make_forked_bolt(
                scene, rng, f"Bolt_{idx}",
                Vector((-7.8, -0.2, -1.65)), Vector((-2.4, -3.9, -1.65)),
                bolt_mid, radius=0.036, depth=5, jag=0.85, branches=4,
            )
            key_visibility(b, s0, s1, C.HERO_END)
            flash_events.append((s0, s1, 8000.0, (-5.2, -1.8, -2.0)))
        elif kind == "main_diag":
            b = make_forked_bolt(
                scene, rng, f"Bolt_{idx}",
                Vector((-3.8, 5.4, -1.65)), Vector((6.2, -4.6, -1.65)),
                bolt_hot, radius=0.068, depth=6, jag=1.25, branches=8,
            )
            key_visibility(b, s0, s1, C.HERO_END)
            flash_events.append((s0, s1, 22000.0, (1.0, 0.4, -2.1)))
        elif kind == "main_diag_peak":
            b = make_forked_bolt(
                scene, rng, f"Bolt_{idx}",
                Vector((-2.6, 5.5, -1.70)), Vector((7.8, -4.5, -1.70)),
                bolt_hot, radius=0.082, depth=6, jag=1.35, branches=9,
            )
            key_visibility(b, s0, s1, C.HERO_END)
            flash_events.append((s0, s1, 30000.0, (2.2, 0.5, -2.1)))

    # Keyframe embedded lightning flash point light so smoke & steel bevels genuinely light up
    for f in range(1, C.HERO_END + 1):
        energy = 0.0
        pos = Vector((0.0, 0.5, -2.0))
        for s0, s1, peak, loc in flash_events:
            if s0 <= f <= s1:
                # Realistic stroboscopic lightning flicker
                phase = (f - s0) / max(1, s1 - s0)
                pulse = 1.0 if (f - s0) in (0, 2, 5) else max(0.28, 1.0 - phase * 0.65)
                if peak * pulse > energy:
                    energy = peak * pulse
                    pos = Vector(loc)
        flash_light.data.energy = energy
        flash_light.location = pos
        flash_light.data.keyframe_insert("energy", frame=f)
        flash_light.keyframe_insert("location", frame=f)

    # 100+ motion-blurred 3D emissive white spark streaks (Act 1 + Act 2)
    spark_mat = make_emitter("SparkWhite", 14.0)
    for first, last, span in ((1, 95, ww), (101, 182, dw)):
        for _ in range(100):
            me = bpy.data.meshes.new("spark")
            ln = rng.uniform(0.05, 0.24)
            th = rng.uniform(0.005, 0.013)
            me.from_pydata([(-ln, 0.0, 0.0), (0.0, th, 0.0), (ln, 0.0, 0.0), (0.0, -th, 0.0)], [], [(0, 1, 2, 3)])
            me.materials.append(spark_mat)
            o = link(scene, bpy.data.objects.new("spark", me))
            p = Vector((rng.uniform(-span * 0.55 - 3.5, span * 0.55 + 3.5), rng.uniform(-3.0, 3.6), rng.uniform(-2.6, 2.2)))
            v = Vector((rng.uniform(0.04, 0.16), rng.uniform(-0.035, 0.035), 0.0))
            o.rotation_euler.z = math.atan2(v.y, v.x)
            for f in (first, last):
                o.location = p + v * (f - first)
                o.keyframe_insert("location", frame=f)
            key_visibility(o, first, last, C.HERO_END)

    setup_glare(scene, strength=0.45, threshold=1.1, size_int=7, size_float=0.62, transparent_preserve=False)
    return scene


def build_storm_sky_scene():
    """Act 4 (F336..477): Genuine 3D Blender volumetric thunderclouds + 3D forked lightning."""
    scene = reset_scene()
    scene.render.film_transparent = False
    scene.render.image_settings.color_mode = "RGB"
    scene.render.use_motion_blur = False
    beats = C.load_beats(BUILD)
    strikes = C.sky_strikes(beats)
    rng = random.Random(4242)

    # Very dark overcast slate-charcoal sky world (neutral/monochrome, ZERO blue tint)
    w = bpy.data.worlds.new("StormSkyWorld")
    scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = nt.nodes.get("Background") or nt.nodes.new("ShaderNodeBackground")
    set_input(bg, "Color", (0.012, 0.012, 0.013, 1.0))
    set_input(bg, "Strength", 1.0)

    cam = add_camera(scene, lens=28.0)
    cam.location = (0.0, 0.0, 14.0)
    cam.rotation_euler = (0.0, 0.0, 0.0)
    # Match slight camera pull-back coherence with theatre facade (F336..408)
    for f in range(C.ACT4, C.N + 1):
        t = min(max((f - C.ACT4) / (408 - C.ACT4), 0.0), 1.0)
        e = 1.0 - (1.0 - t) ** 3
        cam.data.lens = 36.0 - 8.0 * e
        cam.data.keyframe_insert("lens", frame=f)

    # Subtle moonlight rim illuminating upper cloud crests so storm billows always read clearly
    add_area_light(scene, "StormTopKey", (-8.0, 9.0, 4.0), 1400.0, 26.0, 8.0, target=(0.0, 2.5, -6.0))
    add_area_light(scene, "StormFillR", (10.0, 8.0, 5.0), 900.0, 22.0, 7.0, target=(0.0, 2.5, -6.0))

    # Two genuine 3D volumetric thundercloud banks spanning upper half of frame (above roofline)
    c_mat_1, c_map_1, _ = make_volume_smoke("ThunderCloudMain", density_mult=1.05, noise_scale=0.34, color_val=0.68)
    add_volume_box(scene, "CloudBankMain", (0.0, 3.6, -6.5), (16.5, 4.2, 3.4), c_mat_1)
    c_mat_2, c_map_2, _ = make_volume_smoke("ThunderCloudLow", density_mult=0.80, noise_scale=0.52, color_val=0.78)
    add_volume_box(scene, "CloudBankDetail", (0.0, 2.8, -4.6), (16.0, 3.4, 2.2), c_mat_2)

    for f in (C.ACT4, C.N):
        df = f - C.ACT4
        c_map_1.inputs["Location"].default_value = (-df * 0.018, df * 0.004, df * 0.005)
        c_map_1.inputs["Location"].keyframe_insert("default_value", frame=f)
        c_map_2.inputs["Location"].default_value = (-df * 0.030, -df * 0.003, df * 0.008)
        c_map_2.inputs["Location"].keyframe_insert("default_value", frame=f)

    # Beat-snapped 3D forked white lightning meshes + embedded volumetric cloud flash lights
    bolt_hot = make_emitter("SkyBoltHot", 65.0)
    bolt_bright = make_emitter("SkyBoltPeak", 95.0)
    sky_flash = add_point_light(scene, "CloudFlash", (0.0, 4.0, -5.2), energy=0.0, radius=2.5)
    flash_defs = []

    for idx, (s0, s1, kind) in enumerate(strikes):
        if kind == "upper_left":
            b = make_forked_bolt(
                scene, rng, f"SkyBolt_{idx}",
                Vector((-6.6, 5.8, -4.8)), Vector((-4.8, 0.2, -4.8)),
                bolt_hot, radius=0.055, depth=6, jag=0.95, branches=6,
            )
            key_visibility(b, s0, s1, C.N)
            flash_defs.append((s0, s1, 24000.0, (-5.8, 3.6, -5.5)))
        elif kind == "upper_left_fork":
            b1 = make_forked_bolt(
                scene, rng, f"SkyBoltA_{idx}",
                Vector((-5.2, 5.8, -4.8)), Vector((-7.4, 0.3, -4.8)),
                bolt_hot, radius=0.060, depth=6, jag=1.05, branches=6,
            )
            b2 = make_forked_bolt(
                scene, rng, f"SkyBoltB_{idx}",
                Vector((-5.2, 5.8, -4.8)), Vector((-2.8, 0.5, -4.8)),
                bolt_hot, radius=0.048, depth=5, jag=0.90, branches=5,
            )
            key_visibility(b1, s0, s1, C.N)
            key_visibility(b2, s0, s1, C.N)
            flash_defs.append((s0, s1, 32000.0, (-5.0, 3.8, -5.5)))
        else:
            # Massive thick vertical top-center strike lighting up surrounding thunderclouds!
            b = make_forked_bolt(
                scene, rng, f"SkyBoltTop_{idx}",
                Vector((0.2, 6.2, -4.6)), Vector((-0.3, 0.0, -4.6)),
                bolt_bright, radius=0.115, depth=6, jag=1.15, branches=10,
            )
            key_visibility(b, s0, s1, C.N)
            flash_defs.append((s0, s1, 58000.0, (0.0, 3.8, -5.2)))

    for f in range(C.ACT4, C.N + 1):
        energy = 0.0
        pos = Vector((0.0, 3.8, -5.2))
        for s0, s1, peak, loc in flash_defs:
            if s0 <= f <= s1:
                step = f - s0
                pulse = 1.0 if step in (0, 2, 4) else max(0.22, 1.0 - step / max(1.0, s1 - s0 + 1))
                if peak * pulse > energy:
                    energy = peak * pulse
                    pos = Vector(loc)
        sky_flash.data.energy = energy
        sky_flash.location = pos
        sky_flash.data.keyframe_insert("energy", frame=f)
        sky_flash.keyframe_insert("location", frame=f)

    setup_glare(scene, strength=0.55, threshold=1.0, size_int=8, size_float=0.68, transparent_preserve=False)
    return scene


def build_watermark_scene():
    """Genuine 3D extruded brushed-silver mr_vikky__07 watermark loop (48 frames, RGBA)."""
    scene = reset_scene()
    font = load_font()
    scene.render.resolution_x = 560
    scene.render.resolution_y = 120
    scene.render.film_transparent = True
    scene.render.use_motion_blur = False
    scene.render.image_settings.color_mode = "RGBA"
    scene.cycles.samples = 16

    add_studio_world(scene, bg_strength=0.72, camera_pitch_black=False)
    mat = make_brushed_steel("WatermarkSteel", base_val=0.84, roughness=0.22, bump_strength=0.18)
    ob = add_3d_text(scene, "mr_vikky__07", 1.0, mat, font, shear=0.06, extrude_k=0.08, bevel_k=0.015)

    cam = add_camera(scene)
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = max(ob.dimensions.x * 1.12, ob.dimensions.y * 1.32 * (560.0 / 120.0))
    cam.location = (0.0, 0.0, 10.0)

    add_area_light(scene, "WMKey", (-3.5, 3.0, 6.0), 260.0, 5.5)
    add_area_light(scene, "WMFill", (4.0, -1.5, 6.0), 110.0, 4.5)
    sweep = add_area_light(scene, "WMSweep", (-8.5, 0.4, 2.2), 340.0, 0.42, 3.5)
    for i in range(C.WM_N):
        sweep.location.x = -8.5 + 17.0 * (i / max(1, C.WM_N - 1))
        sweep.keyframe_insert("location", frame=i + 1)

    setup_glare(scene, strength=0.25, threshold=1.2, size_int=6, size_float=0.45, transparent_preserve=True)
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

    out_dir = BUILD / "frames"
    out_dir.mkdir(parents=True, exist_ok=True)

    if A.smoke:
        # Fast Blender 4.5.18 LTS API gate verifying hero, smoke, lightning, sky, glare, OIDN
        hero_s = build_hero_scene()
        hero_s.render.resolution_percentage = 25
        hero_s.cycles.samples = 4
        smoke_dir = BUILD / "smoke"
        smoke_dir.mkdir(parents=True, exist_ok=True)
        render_frame(hero_s, 10, smoke_dir / "smoke_hero_act1.png")
        render_frame(hero_s, 305, smoke_dir / "smoke_hero_bolt.png")
        sky_s = build_storm_sky_scene()
        sky_s.render.resolution_percentage = 25
        sky_s.cycles.samples = 4
        render_frame(sky_s, 430, smoke_dir / "smoke_sky_bolt.png")
        print("[render] Blender 4.5.18 LTS smoke gate PASSED", flush=True)
        return

    if A.frames:
        frames = sorted(int(x) for x in A.frames.split(",") if x.strip())
    elif A.shard is not None:
        frames = C.shard_frames(A.shard, A.shards)
    else:
        raise RuntimeError("Specify --shard, --frames, --watermark, or --smoke")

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
