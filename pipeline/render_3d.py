"""Blender 4.5.18 LTS Cycles CPU renderer — V2 Cinema-Grade Aaradhana 1:1 Overhaul.

Upgrades in V2:
  1. Two-tone Element-3D style dark gunmetal brushed steel (front RGB 0.24 / sides RGB 0.07)
     with moody studio light rig (45-68% luminance, zero white blowout) & tight FOG_GLOW.
  2. Aggressive forward italic slant (shear=+0.26) & exact Aaradhana DEVI / 70MM proportions.
  3. Pitch-black whip entry (W enters right edge F1, D enters right edge F101), shutter=0.82,
     razor-thin diagonal spark needles, dark-charcoal wispy localized 3D smoke (density 0.10-0.15).
  4. Sequential foreground Z-depth slam for 7-0-M-M (F240/254/268/282) + razor-thin fractal
     high-vertex-density (depth=7) 3D branching lightning behind text on pitch black.
  5. Act 4 continuous storm lightning ALL THE WAY through F477 (F362-376, F388-404, F426-442,
     F446-468, F469-477 trailing crackle) over dark charcoal 3D volumetric thunderclouds.
  6. Genuine 3D extruded beveled forward-italic brushed gunmetal-silver `mr_vikky__07` watermark.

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
    """Safely set a shader/compositor node input socket if present in Blender 4.5."""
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
    c.sample_clamp_indirect = 4.0

    r = scene.render
    r.resolution_x = C.W
    r.resolution_y = C.H
    r.resolution_percentage = 100
    r.fps = C.FPS
    r.use_persistent_data = True
    r.use_motion_blur = True
    r.motion_blur_shutter = 0.82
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
    scene.view_settings.exposure = -0.35
    return scene


def link(scene, obj):
    if obj.name not in scene.collection.objects:
        scene.collection.objects.link(obj)
    return obj


def setup_glare(scene, strength=0.16, threshold=1.65, size_int=5, size_float=0.36, transparent_preserve=False):
    """Blender 4.5.18 LTS safe CompositorNodeGlare — tight edge/lightning bloom only."""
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
        g.mix = -0.75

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


def make_front_brushed_steel(name="FrontBrushedSteel", base_rgb=(0.24, 0.24, 0.25), roughness=0.34):
    """Dark moody brushed silver-steel with crisp 55-deg diagonal anisotropic grain."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF") or nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_input(bsdf, "Base Color", (*base_rgb, 1.0))
    set_input(bsdf, "Metallic", 0.90)
    set_input(bsdf, "Roughness", roughness)
    set_input(bsdf, "Anisotropic", 0.80)
    set_input(bsdf, "Anisotropic Rotation", 0.15)
    set_input(bsdf, "Specular IOR Level", 0.55)

    geo = nt.nodes.new("ShaderNodeNewGeometry")
    rot = nt.nodes.new("ShaderNodeMapping")
    rot.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(-55.0))
    stretch = nt.nodes.new("ShaderNodeMapping")
    stretch.inputs["Scale"].default_value = (1.2, 68.0, 4.0)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    set_input(noise, "Scale", 1.0)
    set_input(noise, "Detail", 4.0)
    set_input(noise, "Roughness", 0.58)
    bump = nt.nodes.new("ShaderNodeBump")
    set_input(bump, "Strength", 0.28)
    set_input(bump, "Distance", 0.025)

    nt.links.new(geo.outputs["Position"], rot.inputs["Vector"])
    nt.links.new(rot.outputs["Vector"], stretch.inputs["Vector"])
    nt.links.new(stretch.outputs["Vector"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    rmap = nt.nodes.new("ShaderNodeMapRange")
    set_input(rmap, "From Min", 0.22)
    set_input(rmap, "From Max", 0.78)
    set_input(rmap, "To Min", max(0.20, roughness - 0.10))
    set_input(rmap, "To Max", min(0.52, roughness + 0.12))
    nt.links.new(noise.outputs["Fac"], rmap.inputs["Value"])
    nt.links.new(rmap.outputs["Result"], bsdf.inputs["Roughness"])
    return m


def make_side_gunmetal(name="SideGunmetal", base_rgb=(0.07, 0.07, 0.08), roughness=0.28):
    """Dark extruded gunmetal bevel/flank shader for crisp Element-3D depth separation."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF") or nt.nodes.new("ShaderNodeBsdfPrincipled")
    set_input(bsdf, "Base Color", (*base_rgb, 1.0))
    set_input(bsdf, "Metallic", 0.92)
    set_input(bsdf, "Roughness", roughness)
    set_input(bsdf, "Specular IOR Level", 0.65)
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


def make_volume_smoke(name, density_mult=0.14, noise_scale=0.55, color_val=0.14):
    """Dark charcoal wispy localized 3D Principled Volume smoke/storm clouds."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    pv = nt.nodes.new("ShaderNodeVolumePrincipled")
    set_input(pv, "Color", (color_val, color_val, color_val, 1.0))
    set_input(pv, "Anisotropy", 0.42)
    set_input(pv, "Emission Strength", 0.0)

    coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.name = "SmokeScroll"
    mapping.inputs["Scale"].default_value = (1.0, 1.35, 1.0)

    noise = nt.nodes.new("ShaderNodeTexNoise")
    set_input(noise, "Scale", float(noise_scale))
    set_input(noise, "Detail", 4.5)
    set_input(noise, "Roughness", 0.66)

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.48
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = 0.82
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
                x_stretch=1.0, extrude_k=0.08, bevel_k=0.015, letter_spacing=1.04):
    """Create forward-italic 3D text with separate front brushed-steel & side gunmetal shaders.
    In Blender curves, extrude = d gives total depth = 2*d (0.08 -> 0.16*height total depth)."""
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
    cu.extrude = height * extrude_k
    cu.bevel_depth = height * bevel_k
    cu.bevel_resolution = 3
    ob.scale = (x_stretch, 1.0, 1.0)
    bpy.context.view_layer.update()

    # Convert to mesh so front flat faces (slot 0) and extruded sides/bevels (slot 1)
    # get true Element-3D two-tone material separation!
    try:
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        bpy.ops.object.convert(target="MESH")
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        ob = bpy.context.active_object
        me = ob.data
        for poly in me.polygons:
            is_front_back = abs(poly.normal.z) > 0.88
            poly.material_index = 0 if is_front_back else 1
            poly.use_smooth = not is_front_back
        me.update()
        bpy.context.view_layer.update()
    except Exception as e:
        print(f"[render] WARN: mesh material split fallback for '{body}': {e}", flush=True)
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


def add_studio_world(scene, bg_strength=0.14, camera_pitch_black=True):
    """Dark moody charcoal reflection strips; camera rays see pure pitch-black void."""
    w = bpy.data.worlds.new("StudioDarkGunmetal")
    scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")

    coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.6, 6.0, 1.6)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.45
    ramp.color_ramp.elements[0].color = (0.015, 0.015, 0.017, 1.0)
    ramp.color_ramp.elements[1].position = 0.78
    ramp.color_ramp.elements[1].color = (0.58, 0.58, 0.60, 1.0)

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
    cam.clip_start = 0.1
    cam.clip_end = 250.0
    ob = link(scene, bpy.data.objects.new("MainCam", cam))
    scene.camera = ob
    return ob


def make_fractal_bolt(scene, rng, name, start, end, mat,
                      main_radius=0.014, fork_radius=0.006, twig_radius=0.003,
                      depth=7, jag=1.18, branches=8, z_jit=0.08):
    """Razor-thin, high-vertex-density jagged fractal midpoint-displacement 3D lightning."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = 1.0  # absolute radius driven per spline point via sp.points[i].radius
    cu.bevel_resolution = 1
    cu.materials.append(mat)

    def subdivide(a, b, d, j):
        pts = [a.copy(), b.copy()]
        for _ in range(d):
            nxt = [pts[0]]
            for p, q in zip(pts, pts[1:]):
                perp = q - p
                seg_len = perp.length
                scale_j = min(j, seg_len * 0.42)
                mid = (p + q) * 0.5 + Vector((
                    rng.uniform(-scale_j, scale_j),
                    rng.uniform(-scale_j * 0.65, scale_j * 0.65),
                    rng.uniform(-z_jit, z_jit),
                ))
                nxt.extend([mid, q])
            pts = nxt
            j *= 0.57
        return pts

    def add_spline(pts, r_start, r_end):
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        denom = max(1, len(pts) - 1)
        for i, p in enumerate(pts):
            t = i / denom
            # Tiny random voltage thickness modulation for organic electric crackle
            flick = 1.0 + rng.uniform(-0.12, 0.14)
            sp.points[i].co = (p.x, p.y, p.z, 1.0)
            sp.points[i].radius = max(0.0015, (r_start * (1.0 - t) + r_end * t) * flick)

    trunk = subdivide(start, end, depth, jag)
    add_spline(trunk, main_radius, main_radius * 0.35)
    span = (end - start).length
    for b_idx in range(branches):
        if len(trunk) < 16:
            break
        i = rng.randrange(max(4, len(trunk) // 7), len(trunk) - max(5, len(trunk) // 7))
        origin = trunk[i]
        side = -1.0 if (b_idx % 2 == 0) else 1.0
        tip = origin + Vector((
            side * rng.uniform(span * 0.10, span * 0.32),
            rng.uniform(-span * 0.30, span * 0.08),
            rng.uniform(-0.08, 0.08),
        ))
        sub = subdivide(origin, tip, max(4, depth - 2), jag * 0.42)
        add_spline(sub, fork_radius, twig_radius * 0.6)
        # Sharp micro-twigs branching off forks
        for _ in range(rng.randint(1, 2)):
            if len(sub) > 10:
                j = rng.randrange(3, len(sub) - 3)
                tip2 = sub[j] + Vector((
                    rng.uniform(-span * 0.11, span * 0.11),
                    rng.uniform(-span * 0.14, span * 0.04),
                    0.0,
                ))
                add_spline(subdivide(sub[j], tip2, 4, jag * 0.22), twig_radius, twig_radius * 0.35)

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
    rng = random.Random(2027)

    # Dark moody charcoal reflection world (zero white blowout!)
    add_studio_world(scene, bg_strength=0.14, camera_pitch_black=True)
    front_steel = make_front_brushed_steel("HeroFrontSteel", base_rgb=(0.24, 0.24, 0.25), roughness=0.34)
    side_metal = make_side_gunmetal("HeroSideGunmetal", base_rgb=(0.07, 0.07, 0.08), roughness=0.28)

    # Drastically dialed-down moody studio lights (front faces 45-68% luminance, crisp silver rims)
    add_area_light(scene, "Key", (-9.0, 5.5, 13.0), 420.0, 8.5, 4.5)
    add_area_light(scene, "Fill", (9.0, -3.5, 12.0), 160.0, 6.0, 4.0)
    add_area_light(scene, "RimL", (-13.5, 2.5, -2.5), 360.0, 1.0, 9.0)
    add_area_light(scene, "RimR", (13.5, 3.0, -2.5), 360.0, 1.0, 9.0)
    add_area_light(scene, "BackEdge", (0.0, 8.5, -5.0), 220.0, 13.0, 1.0)
    sweep = add_area_light(scene, "SpecularSweep", (-16.0, 1.2, 7.5), 280.0, 0.55, 10.0)

    # Act 1: Giant tilted forward-italic WELCOME (shear=+0.26)
    welcome = add_3d_text(
        scene, "WELCOME", 3.35, front_steel, side_metal, font,
        shear=0.26, x_stretch=1.24, extrude_k=0.08, bevel_k=0.015, letter_spacing=1.06,
    )
    key_visibility(welcome, 1, 95, C.HERO_END)

    # Act 2-3: Sleek wide forward-italic DEVI (~57% frame width at d=20.0!)
    devi = add_3d_text(
        scene, "DEVI", 2.35, front_steel, side_metal, font,
        shear=0.26, x_stretch=1.38, extrude_k=0.08, bevel_k=0.015, letter_spacing=1.07,
    )
    key_visibility(devi, 96, C.HERO_END, C.HERO_END)
    for f in range(96, C.HERO_END + 1):
        y = 0.0 if f <= 218 else 0.36 * ease_smooth((f - 218) / 14.0)
        devi.location = (0.0, y, 0.0)
        devi.keyframe_insert("location", frame=f)

    # Sleek small forward-italic 70 MM (~26% of DEVI height = 0.62!)
    letters = [
        add_3d_text(
            scene, ch, 0.62, front_steel, side_metal, font,
            shear=0.26, x_stretch=1.32, extrude_k=0.085, bevel_k=0.016, letter_spacing=1.0,
        )
        for ch in "70MM"
    ]
    widths = [o.dimensions.x for o in letters]
    gaps = [0.11, 0.44, 0.11]
    cursor = -(sum(widths) + sum(gaps)) / 2.0
    for i, (ob, hit) in enumerate(zip(letters, slams)):
        home_x = cursor + widths[i] * 0.5
        cursor += widths[i] + (gaps[i] if i < 3 else 0.0)
        appear = max(228, hit - 6)
        # PURE FOREGROUND Z-DEPTH SLAM (straight from camera z=+16.0 -> z=0.0!)
        for f in range(appear, C.HERO_END + 1):
            t = min(max((f - appear) / 6.0, 0.0), 1.0)
            recoil = -0.18 * math.sin(math.pi * min(max((f - hit) / 4.0, 0.0), 1.0))
            z = 16.0 * ((1.0 - t) ** 3) + recoil
            ob.location = (home_x, -1.24, z)
            ob.keyframe_insert("location", frame=f)
        key_visibility(ob, appear, C.HERO_END, C.HERO_END)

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
            # F1 starts on pitch-black void with W just whipping in from RIGHT edge!
            t = (f - 1) / 90.0
            d, y = 12.2, 0.0
            half_w = d * (18.0 / 50.0)  # 4.39
            x_start = -ww * 0.5 - half_w * 0.90
            x_end = ww * 0.5 + half_w * 0.72
            # Smooth brisk entry & exit whip across W -> E -> L -> C -> O -> M -> E
            x = x_start + (x_end - x_start) * t
            roll_deg = -7.0
            focus_dist = d
        elif f <= 95:
            # Fast whip-pan exit into pitch black
            t = (f - 91) / 4.0
            d, y = 12.2 + 1.8 * t, 0.0
            half_w = 12.2 * (18.0 / 50.0)
            x = (ww * 0.5 + half_w * 0.72) + 5.5 * t
            roll_deg = -7.0
            fstop = 2.6
            focus_dist = d
        elif f <= 100:
            # Whip pan from pitch black approaching D from RIGHT edge
            t = (f - 95) / 5.0
            d, y = 10.6, 0.0
            half_w = d * (18.0 / 50.0)  # 3.82
            x = (-dw * 0.5 - half_w * 1.45) + (half_w * 0.55) * t
            roll_deg = -7.0
            fstop = 2.6
            focus_dist = d
        elif f <= 182:
            # Act 2: D whips in from RIGHT edge at F101, sweeps across D -> E -> V -> I
            t = (f - 101) / 81.0
            d, y = 10.6, 0.0
            half_w = d * (18.0 / 50.0)
            x_start = -dw * 0.5 - half_w * 0.88
            x_end = dw * 0.42
            x = x_start + (x_end - x_start) * t
            roll_deg = -7.0
            focus_dist = d
        elif f <= 216:
            # Fast shutter-blurred pullback straightening roll -7 -> 0, locking sleek wide DEVI
            t = ease_smooth((f - 183) / 33.0)
            d = 10.6 + (20.0 - 10.6) * (1.0 - (1.0 - t) ** 2.4)
            x = (dw * 0.42) * (1.0 - t)
            y = 0.0
            roll_deg = -7.0 * (1.0 - t)
            blur_bell = math.sin(math.pi * min(max((f - 184) / 22.0, 0.0), 1.0))
            fstop = 11.0 - 9.0 * blur_bell
            focus_dist = d * (1.0 + 0.30 * blur_bell)
        elif f <= 327:
            # Dead-center level hero lock + Act 3 70MM Z-depth slams
            d, x, y = 20.0, 0.0, 0.0
            roll_deg = 0.0
            focus_dist = d
        else:
            # F328-335: Intense whip/zoom shake smashing straight into Act 4 theatre reveal
            t = (f - 327) / 8.0
            d = 20.0 - 10.8 * (t ** 1.55)
            x = rng.uniform(-0.35, 0.35) * t + 1.1 * t
            y = rng.uniform(-0.18, 0.18) * t + 0.25 * t
            roll_deg = -3.8 * t
            fstop = 2.0
            focus_dist = d

        # Crisp beat-synced micro-shake on 70MM slams & lightning strikes
        for hit in slams:
            if 0 <= f - hit < 5:
                amp = 0.12 * (1.0 - (f - hit) / 5.0)
                x += rng.uniform(-amp, amp)
                y += rng.uniform(-amp, amp)
        for s0, s1, kind in strikes:
            if "tl_to_br" in kind and s0 <= f <= s1:
                amp = 0.055 if "peak" in kind else 0.035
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

        sweep.location.x = -16.0 + 32.0 * ((f % 72) / 72.0)
        sweep.keyframe_insert("location", frame=f)

    # Dark-charcoal wispy localized 3D smoke (90% pitch-black void, NO white fog wall!)
    s_top_mat, s_top_map = make_volume_smoke("SmokeTopWispy", density_mult=0.14, noise_scale=0.58, color_val=0.15)
    s_top = add_volume_box(scene, "SmokeTransitionTop", (0.0, 2.2, -1.5), (14.0, 2.4, 2.0), s_top_mat)
    key_visibility(s_top, 88, 122, C.HERO_END)
    for f in (88, 122):
        s_top_map.inputs["Location"].default_value = ((f - 88) * 0.11, -(f - 88) * 0.03, 0.0)
        s_top_map.inputs["Location"].keyframe_insert("default_value", frame=f)

    s_back_mat, s_back_map = make_volume_smoke("SmokeAct3Dark", density_mult=0.11, noise_scale=0.45, color_val=0.13)
    s_back = add_volume_box(scene, "SmokeAct3Behind", (0.0, 0.5, -2.5), (13.0, 4.8, 1.8), s_back_mat)
    key_visibility(s_back, 236, C.HERO_END, C.HERO_END)
    for f in (236, C.HERO_END):
        s_back_map.inputs["Location"].default_value = ((f - 236) * 0.025, 0.0, (f - 236) * 0.012)
        s_back_map.inputs["Location"].keyframe_insert("default_value", frame=f)

    # Dim localized smoke graze light (keeps smoke dark moody charcoal)
    smoke_light = add_area_light(scene, "SmokeGraze", (-5.0, 4.2, 6.0), 0.0, 10.0, 5.0, target=(0.0, 1.2, -2.0))
    for f, val in ((1, 0.0), (87, 0.0), (96, 125.0), (122, 60.0), (123, 0.0), (236, 0.0), (305, 80.0), (335, 0.0)):
        smoke_light.data.energy = val
        smoke_light.data.keyframe_insert("energy", frame=f)

    # Razor-thin high-vertex-density fractal 3D lightning BEHIND letters (z = -1.65)
    bolt_hot = make_emitter("BoltRazorWhite", 30.0)
    bolt_mid = make_emitter("BoltRazorMid", 19.0)
    flash_light = add_point_light(scene, "LightningFlash", (-1.5, 1.5, -2.0), energy=0.0, radius=1.5)
    flash_events = []

    for idx, (s0, s1, kind) in enumerate(strikes):
        if kind == "pullback_arc":
            b = make_fractal_bolt(
                scene, rng, f"Bolt_{idx}",
                Vector((-6.6, 3.8, -1.65)), Vector((-1.9, 1.1, -1.65)),
                bolt_mid, main_radius=0.012, fork_radius=0.005, twig_radius=0.0025,
                depth=7, jag=0.85, branches=5,
            )
            key_visibility(b, s0, s1, C.HERO_END)
            flash_events.append((s0, s1, 1400.0, (-3.6, 2.2, -1.9)))
        elif kind == "bl_to_tr":
            b = make_fractal_bolt(
                scene, rng, f"Bolt_{idx}",
                Vector((-8.4, -3.5, -1.65)), Vector((3.8, 3.9, -1.65)),
                bolt_hot, main_radius=0.015, fork_radius=0.0065, twig_radius=0.003,
                depth=7, jag=1.18, branches=8,
            )
            key_visibility(b, s0, s1, C.HERO_END)
            flash_events.append((s0, s1, 2400.0, (-2.2, 0.2, -2.0)))
        elif kind == "tl_to_br":
            b = make_fractal_bolt(
                scene, rng, f"Bolt_{idx}",
                Vector((-6.2, 4.5, -1.65)), Vector((7.6, -4.1, -1.65)),
                bolt_hot, main_radius=0.016, fork_radius=0.007, twig_radius=0.003,
                depth=7, jag=1.25, branches=10,
            )
            key_visibility(b, s0, s1, C.HERO_END)
            flash_events.append((s0, s1, 3200.0, (0.8, 0.4, -2.0)))
        elif kind == "tl_to_br_peak":
            b = make_fractal_bolt(
                scene, rng, f"Bolt_{idx}",
                Vector((-3.4, 4.6, -1.68)), Vector((8.4, -3.9, -1.68)),
                bolt_hot, main_radius=0.014, fork_radius=0.006, twig_radius=0.003,
                depth=7, jag=1.20, branches=9,
            )
            key_visibility(b, s0, s1, C.HERO_END)
            flash_events.append((s0, s1, 2900.0, (2.4, 0.5, -2.0)))

    for f in range(1, C.HERO_END + 1):
        energy = 0.0
        pos = Vector((0.0, 0.4, -2.0))
        for s0, s1, peak, loc in flash_events:
            if s0 <= f <= s1:
                step = f - s0
                pulse = 1.0 if step in (0, 3, 6, 10) else (0.35 if step % 2 == 0 else 0.72)
                if peak * pulse > energy:
                    energy = peak * pulse
                    pos = Vector(loc)
        flash_light.data.energy = energy
        flash_light.location = pos
        flash_light.data.keyframe_insert("energy", frame=f)
        flash_light.keyframe_insert("location", frame=f)

    # Razor-thin diagonal white spark needles drifting in pitch-black depth (NO fat pills!)
    spark_mat = make_emitter("SparkNeedle", 6.5)
    for first, last, span in ((1, 95, ww + 6.0), (101, 182, dw + 6.0)):
        for _ in range(110):
            me = bpy.data.meshes.new("spark")
            ln = rng.uniform(0.14, 0.38)
            th = rng.uniform(0.0018, 0.0038)
            me.from_pydata([(-ln, 0.0, 0.0), (0.0, th, 0.0), (ln, 0.0, 0.0), (0.0, -th, 0.0)], [], [(0, 1, 2, 3)])
            me.materials.append(spark_mat)
            o = link(scene, bpy.data.objects.new("spark", me))
            p = Vector((rng.uniform(-span * 0.62, span * 0.62), rng.uniform(-2.6, 3.0), rng.uniform(-2.4, 2.2)))
            v = Vector((rng.uniform(0.05, 0.16), rng.uniform(-0.045, 0.045), 0.0))
            o.rotation_euler.z = math.atan2(v.y, v.x)
            for f in (first, last):
                o.location = p + v * (f - first)
                o.keyframe_insert("location", frame=f)
            key_visibility(o, first, last, C.HERO_END)

    setup_glare(scene, strength=0.16, threshold=1.65, size_int=5, size_float=0.35, transparent_preserve=False)
    return scene


def build_storm_sky_scene():
    """Act 4 (F336..477): Dark charcoal 3D volumetric storm clouds + continuous razor-thin fractal lightning to F477."""
    scene = reset_scene()
    scene.render.film_transparent = False
    scene.render.image_settings.color_mode = "RGB"
    scene.render.use_motion_blur = False
    scene.view_settings.exposure = -0.25
    beats = C.load_beats(BUILD)
    strikes = C.sky_strikes(beats)
    rng = random.Random(2028)

    w = bpy.data.worlds.new("StormSkyDark")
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
        cam.data.lens = 36.0 - 8.0 * e
        cam.data.keyframe_insert("lens", frame=f)

    # Low moonlight graze so dark charcoal clouds keep moody storm texture
    add_area_light(scene, "StormRimL", (-10.0, 8.8, 4.0), 380.0, 26.0, 7.0, target=(0.0, 2.8, -6.0))
    add_area_light(scene, "StormRimR", (10.0, 8.8, 4.0), 280.0, 24.0, 6.5, target=(0.0, 2.8, -6.0))

    c_mat_1, c_map_1 = make_volume_smoke("ThunderCloudMain", density_mult=0.58, noise_scale=0.36, color_val=0.25)
    add_volume_box(scene, "CloudBankMain", (0.0, 3.6, -6.5), (16.5, 4.2, 3.2), c_mat_1)
    c_mat_2, c_map_2 = make_volume_smoke("ThunderCloudLow", density_mult=0.42, noise_scale=0.56, color_val=0.30)
    add_volume_box(scene, "CloudBankDetail", (0.0, 2.8, -4.8), (16.0, 3.4, 2.0), c_mat_2)

    for f in (C.ACT4, C.N):
        df = f - C.ACT4
        c_map_1.inputs["Location"].default_value = (-df * 0.020, df * 0.004, df * 0.005)
        c_map_1.inputs["Location"].keyframe_insert("default_value", frame=f)
        c_map_2.inputs["Location"].default_value = (-df * 0.032, -df * 0.004, df * 0.008)
        c_map_2.inputs["Location"].keyframe_insert("default_value", frame=f)

    bolt_hot = make_emitter("SkyBoltRazor", 36.0)
    bolt_peak = make_emitter("SkyBoltPeak", 46.0)
    bolt_fade = make_emitter("SkyBoltFade", 20.0)
    sky_flash = add_point_light(scene, "CloudFlash", (0.0, 3.6, -5.2), energy=0.0, radius=2.6)
    flash_defs = []

    for idx, (s0, s1, kind) in enumerate(strikes):
        if kind == "upper_left":
            b = make_fractal_bolt(
                scene, rng, f"SkyBolt_{idx}",
                Vector((-7.0, 5.8, -4.6)), Vector((-4.6, 0.3, -4.6)),
                bolt_hot, main_radius=0.017, fork_radius=0.008, twig_radius=0.0035,
                depth=7, jag=1.05, branches=7,
            )
            key_visibility(b, s0, s1, C.N)
            flash_defs.append((s0, s1, 4800.0, (-5.8, 3.6, -5.4)))
        elif kind == "left_and_right":
            b_l = make_fractal_bolt(
                scene, rng, f"SkyBoltL_{idx}",
                Vector((-6.0, 5.8, -4.6)), Vector((-8.8, 0.4, -4.6)),
                bolt_hot, main_radius=0.018, fork_radius=0.008, twig_radius=0.0035,
                depth=7, jag=1.12, branches=8,
            )
            b_r = make_fractal_bolt(
                scene, rng, f"SkyBoltR_{idx}",
                Vector((5.8, 5.8, -4.6)), Vector((9.2, 0.6, -4.6)),
                bolt_hot, main_radius=0.017, fork_radius=0.0075, twig_radius=0.0035,
                depth=7, jag=1.12, branches=8,
            )
            key_visibility(b_l, s0, s1, C.N)
            key_visibility(b_r, s0, s1, C.N)
            flash_defs.append((s0, s1, 6800.0, (0.0, 3.9, -5.4)))
        elif kind == "cloud_flash_center":
            b_l = make_fractal_bolt(
                scene, rng, f"SkyBoltCL_{idx}",
                Vector((-5.0, 5.9, -4.6)), Vector((-2.4, 0.4, -4.6)),
                bolt_hot, main_radius=0.018, fork_radius=0.008, twig_radius=0.0035,
                depth=7, jag=1.08, branches=8,
            )
            b_c = make_fractal_bolt(
                scene, rng, f"SkyBoltCC_{idx}",
                Vector((0.6, 5.9, -4.6)), Vector((2.6, 0.5, -4.6)),
                bolt_hot, main_radius=0.016, fork_radius=0.007, twig_radius=0.003,
                depth=7, jag=1.02, branches=7,
            )
            key_visibility(b_l, s0, s1, C.N)
            key_visibility(b_c, s0, s1, C.N)
            flash_defs.append((s0, s1, 8200.0, (-1.8, 3.8, -5.2)))
        elif kind == "peak_vertical_right":
            # Blazing multi-forked vertical strike behind top-center DEVI 70mm sign + right sky
            b_top = make_fractal_bolt(
                scene, rng, f"SkyBoltTop_{idx}",
                Vector((0.2, 6.2, -4.5)), Vector((-0.2, 0.1, -4.5)),
                bolt_peak, main_radius=0.022, fork_radius=0.009, twig_radius=0.004,
                depth=7, jag=1.22, branches=11,
            )
            b_rt = make_fractal_bolt(
                scene, rng, f"SkyBoltRt_{idx}",
                Vector((6.4, 5.8, -4.6)), Vector((4.2, 0.3, -4.6)),
                bolt_hot, main_radius=0.017, fork_radius=0.0075, twig_radius=0.0035,
                depth=7, jag=1.10, branches=8,
            )
            key_visibility(b_top, s0, s1, C.N)
            key_visibility(b_rt, s0, s1, C.N)
            flash_defs.append((s0, s1, 9200.0, (1.6, 3.8, -5.2)))
        elif kind == "trailing_crackle":
            # Subtle trailing electric crackle fade right to the final frame F477
            b_tr = make_fractal_bolt(
                scene, rng, f"SkyBoltEnd_{idx}",
                Vector((1.2, 5.9, -4.6)), Vector((5.0, 0.6, -4.6)),
                bolt_fade, main_radius=0.012, fork_radius=0.005, twig_radius=0.0025,
                depth=7, jag=0.95, branches=6,
            )
            key_visibility(b_tr, s0, s1, C.N)
            flash_defs.append((s0, s1, 3200.0, (2.6, 3.6, -5.2)))

    for f in range(C.ACT4, C.N + 1):
        energy = 0.0
        pos = Vector((0.0, 3.8, -5.2))
        for s0, s1, peak, loc in flash_defs:
            if s0 <= f <= s1:
                step = f - s0
                dur = max(1.0, float(s1 - s0))
                if s0 >= 469:
                    # Smooth fading crackle over final 9 frames
                    pulse = max(0.18, 1.0 - step / (dur + 1.0))
                else:
                    pulse = 1.0 if step in (0, 3, 6, 11) else (0.42 if step % 2 == 0 else 0.78)
                if peak * pulse > energy:
                    energy = peak * pulse
                    pos = Vector(loc)
        sky_flash.data.energy = energy
        sky_flash.location = pos
        sky_flash.data.keyframe_insert("energy", frame=f)
        sky_flash.keyframe_insert("location", frame=f)

    setup_glare(scene, strength=0.22, threshold=1.55, size_int=6, size_float=0.42, transparent_preserve=False)
    return scene


def build_watermark_scene():
    """Genuine 3D extruded beveled forward-italic brushed gunmetal-silver `mr_vikky__07` (48 frames)."""
    scene = reset_scene()
    font = load_font()
    scene.render.resolution_x = 560
    scene.render.resolution_y = 120
    scene.render.film_transparent = True
    scene.render.use_motion_blur = False
    scene.render.image_settings.color_mode = "RGBA"
    scene.cycles.samples = 16
    scene.view_settings.exposure = -0.10

    add_studio_world(scene, bg_strength=0.24, camera_pitch_black=False)
    front_mat = make_front_brushed_steel("WMFrontSteel", base_rgb=(0.30, 0.30, 0.32), roughness=0.28)
    side_mat = make_side_gunmetal("WMSideGunmetal", base_rgb=(0.08, 0.08, 0.09), roughness=0.24)
    ob = add_3d_text(
        scene, "mr_vikky__07", 1.0, front_mat, side_mat, font,
        shear=0.24, x_stretch=1.12, extrude_k=0.075, bevel_k=0.015, letter_spacing=1.03,
    )

    cam = add_camera(scene)
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = max(ob.dimensions.x * 1.12, ob.dimensions.y * 1.38 * (560.0 / 120.0))
    cam.location = (0.0, 0.0, 10.0)

    add_area_light(scene, "WMKey", (-3.5, 3.0, 6.0), 120.0, 5.5)
    add_area_light(scene, "WMFill", (4.0, -1.5, 6.0), 50.0, 4.5)
    sweep = add_area_light(scene, "WMSweep", (-8.5, 0.4, 2.2), 180.0, 0.38, 3.2)
    for i in range(C.WM_N):
        sweep.location.x = -8.5 + 17.0 * (i / max(1, C.WM_N - 1))
        sweep.keyframe_insert("location", frame=i + 1)

    setup_glare(scene, strength=0.14, threshold=1.75, size_int=4, size_float=0.28, transparent_preserve=True)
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
        hero_s = build_hero_scene()
        hero_s.render.resolution_percentage = 25
        hero_s.cycles.samples = 4
        smoke_dir = BUILD / "smoke"
        smoke_dir.mkdir(parents=True, exist_ok=True)
        render_frame(hero_s, 2, smoke_dir / "smoke_hero_f002.png")
        render_frame(hero_s, 295, smoke_dir / "smoke_hero_f295.png")
        sky_s = build_storm_sky_scene()
        sky_s.render.resolution_percentage = 25
        sky_s.cycles.samples = 4
        render_frame(sky_s, 458, smoke_dir / "smoke_sky_f458.png")
        print("[render] Blender 4.5.18 LTS V2 smoke gate PASSED", flush=True)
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
