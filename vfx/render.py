"""Blender 4.5.18 LTS Cycles CPU layer renderer for DEVI 70MM v6.

Pure stateless pose(t) functions (zero keyframes, handlers, or sequential state).
NO Blender compositor, NO EEVEE. Writes linear half-float RGBA EXR layers only.
"""
import argparse
import json
import math
import os
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Euler, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vfx" / "core"))

import glyphs as G
import timeline as T
from blender_geom import glyph_object


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True,
                    choices=["text", "smoke", "cloud_L", "cloud_C", "cloud_R",
                             "watermark", "geom_sheet", "mask"])
    ap.add_argument("--frames", default="", help="comma list or a-b range (0-based n)")
    ap.add_argument("--out", default="build/exr")
    ap.add_argument("--vdb-dir", default="/tmp/vdb/picks")
    ap.add_argument("--hdri", default="/tmp/assets/studio_small_09_1k.exr")
    ap.add_argument("--font", default="/tmp/assets/SairaCondensed-Black.ttf")
    ap.add_argument("--config", default=str(ROOT / "vfx" / "config.json"))
    ap.add_argument("--res-pct", type=int, default=100)
    ap.add_argument("--samples", type=int, default=0, help="override sample count if >0")
    ap.add_argument("--static-only", action="store_true", help="skip stepped blur subframes")
    return ap.parse_args(argv)


def parse_frame_list(spec, default_max=T.N):
    if not spec:
        return list(range(default_max))
    out = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def set_in(node, name, value):
    s = node.inputs.get(name)
    if s is not None:
        s.default_value = value
        return True
    return False


def ease_out_expo(p):
    p = max(0.0, min(1.0, p))
    return 1.0 if p >= 1.0 else 1.0 - 2.0 ** (-10.0 * p)


def ease_out_cubic(p):
    p = max(0.0, min(1.0, p))
    return 1.0 - (1.0 - p) ** 3


def ease_in_out(p):
    p = max(0.0, min(1.0, p))
    return p * p * (3.0 - 2.0 * p)


def ease_in_cubic(p):
    p = max(0.0, min(1.0, p))
    return p ** 3


def lerp(a, b, p):
    return a + (b - a) * p


# Camera FOV math: lens 24mm, horizontal sensor 36mm, aspect 1920/810
SENSOR_W = 36.0
LENS_MM = 24.0
ASPECT = T.W / T.H
TAN_HALF_X = (SENSOR_W * 0.5) / LENS_MM                 # 0.75
TAN_HALF_Y = TAN_HALF_X / ASPECT                        # 0.31640625
FRAME_H_FACTOR = 2.0 * TAN_HALF_Y                       # 0.6328125


def cam_dist_for_frac(f):
    """Distance so cap height 1.0 occupies fraction f of frame height."""
    return 1.0 / (max(f, 0.05) * FRAME_H_FACTOR)


def cam_dist_for_width(word_w, frac=0.90):
    """Distance so word_w occupies fraction frac of frame width."""
    return word_w / (frac * 2.0 * TAN_HALF_X)


# --------------------------------------------------------------------------- #
# Scene & EXR setup (Cycles CPU only, NO compositor, NO EEVEE)
# --------------------------------------------------------------------------- #
def init_cycles(res_x, res_y, res_pct=100, transparent=True, exposure_ev=0.0,
                max_bounces=2, diffuse_bounces=1, glossy_bounces=2, volume_bounces=0):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.use_nodes = False  # NEVER use Blender compositor

    c = scene.cycles
    c.device = "CPU"
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.03
    c.max_bounces = max_bounces
    c.diffuse_bounces = diffuse_bounces
    c.glossy_bounces = glossy_bounces
    c.transmission_bounces = 0
    c.volume_bounces = volume_bounces
    c.transparent_max_bounces = 8
    c.sample_clamp_direct = 10.0
    c.sample_clamp_indirect = 4.0
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    if volume_bounces > 0:
        c.volume_step_rate = 1.5
        c.volume_preview_step_rate = 1.5
        c.volume_max_steps = 96

    r = scene.render
    r.resolution_x = res_x
    r.resolution_y = res_y
    r.resolution_percentage = res_pct
    r.fps = T.FPS
    r.film_transparent = transparent
    r.use_motion_blur = False   # Stepped Element-3D blur handles motion blur
    r.use_persistent_data = True
    r.image_settings.file_format = "OPEN_EXR"
    r.image_settings.color_mode = "RGBA"
    r.image_settings.color_depth = "16"
    r.image_settings.exr_codec = "ZIP"

    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = float(exposure_ev)
    return scene


def setup_world_hdri(scene, hdri_path, strength=0.65, rot_z_deg=25.0):
    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg_env = nt.nodes.new("ShaderNodeBackground")
    set_in(bg_env, "Strength", strength)
    bg_cam = nt.nodes.new("ShaderNodeBackground")
    set_in(bg_cam, "Color", (0.0, 0.0, 0.0, 1.0))
    set_in(bg_cam, "Strength", 0.0)
    lp = nt.nodes.new("ShaderNodeLightPath")
    mix = nt.nodes.new("ShaderNodeMixShader")

    if hdri_path and Path(hdri_path).exists():
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(rot_z_deg))
        env = nt.nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(str(hdri_path), check_existing=True)
        nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
        nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
        nt.links.new(env.outputs["Color"], bg_env.inputs["Color"])
    else:
        set_in(bg_env, "Color", (0.28, 0.28, 0.28, 1.0))
    nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs["Fac"])
    nt.links.new(bg_env.outputs["Background"], mix.inputs[1])
    nt.links.new(bg_cam.outputs["Background"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])


def setup_world_black(scene):
    world = bpy.data.worlds.new("BlackWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    set_in(bg, "Color", (0.0, 0.0, 0.0, 1.0))
    set_in(bg, "Strength", 0.0)
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def add_camera(scene, name="Cam", lens=LENS_MM):
    cd = bpy.data.cameras.new(name)
    cd.lens = lens
    cd.sensor_width = SENSOR_W
    cd.sensor_fit = "HORIZONTAL"
    cd.clip_start = 0.05
    cd.clip_end = 500.0
    co = bpy.data.objects.new(name, cd)
    scene.collection.objects.link(co)
    scene.camera = co
    return co


def aim_camera(cam, pos, target, roll_deg=0.0):
    cam.location = Vector(pos)
    direction = Vector(target) - Vector(pos)
    quat = direction.to_track_quat("-Z", "Y")
    cam.rotation_mode = "QUATERNION"
    if abs(roll_deg) > 1e-6:
        from mathutils import Quaternion
        roll_q = Quaternion(direction.normalized(), math.radians(-roll_deg))
        quat = roll_q @ quat
    cam.rotation_quaternion = quat


def add_area_strip(scene, name, loc, rot_deg, size_x, size_y, energy, color=(1, 1, 1)):
    ld = bpy.data.lights.new(name, type="AREA")
    ld.shape = "RECTANGLE"
    ld.size = size_x
    ld.size_y = size_y
    ld.energy = energy
    ld.color = color
    lo = bpy.data.objects.new(name, ld)
    lo.location = Vector(loc)
    lo.rotation_euler = Euler([math.radians(a) for a in rot_deg], "XYZ")
    scene.collection.objects.link(lo)
    return lo


# --------------------------------------------------------------------------- #
# Materials: [face silver brushed, dark side wall, bright chamfer edge]
# --------------------------------------------------------------------------- #
def make_metal_materials():
    # 0: Face — brushed aluminum, 50-deg hairlines driving roughness 0.28..0.48, bump 0.12, base +-12%
    face = bpy.data.materials.new("FaceBrushedSilver")
    face.use_nodes = True
    nt = face.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    set_in(bsdf, "Metallic", 1.0)
    set_in(bsdf, "Base Color", (0.58, 0.58, 0.58, 1.0))
    set_in(bsdf, "Roughness", 0.38)
    set_in(bsdf, "Anisotropic", 0.0)   # Avoid radial UV-less hotspot; brush streaks drive roughness+bump

    tc = nt.nodes.new("ShaderNodeTexCoord")
    # Rotate FIRST (+50 deg around Z), THEN stretch strongly along X -> true ~50 deg diagonal hairlines!
    mrot = nt.nodes.new("ShaderNodeMapping")
    mrot.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(-50.0))
    mscale = nt.nodes.new("ShaderNodeMapping")
    mscale.inputs["Scale"].default_value = (1.2, 140.0, 1.0)

    noise = nt.nodes.new("ShaderNodeTexNoise")
    set_in(noise, "Scale", 1.6)
    set_in(noise, "Detail", 4.0)
    set_in(noise, "Roughness", 0.58)

    # Secondary medium streak band so 50-deg brushed grain survives downscaling & H.264 encode
    mscale2 = nt.nodes.new("ShaderNodeMapping")
    mscale2.inputs["Scale"].default_value = (0.7, 32.0, 1.0)
    noise2 = nt.nodes.new("ShaderNodeTexNoise")
    set_in(noise2, "Scale", 1.2)
    set_in(noise2, "Detail", 2.0)

    mix_n = nt.nodes.new("ShaderNodeMix")
    mix_n.data_type = "FLOAT"
    set_in(mix_n, "Factor", 0.48)
    nt.links.new(noise.outputs["Fac"], mix_n.inputs["A"])
    nt.links.new(noise2.outputs["Fac"], mix_n.inputs["B"])

    rmap = nt.nodes.new("ShaderNodeMapRange")
    set_in(rmap, "From Min", 0.28)
    set_in(rmap, "From Max", 0.72)
    set_in(rmap, "To Min", 0.28)
    set_in(rmap, "To Max", 0.48)

    cmap = nt.nodes.new("ShaderNodeValToRGB")
    cmap.color_ramp.elements[0].position = 0.25
    cmap.color_ramp.elements[0].color = (0.58 * 0.88, 0.58 * 0.88, 0.58 * 0.88, 1.0)
    cmap.color_ramp.elements[1].position = 0.75
    cmap.color_ramp.elements[1].color = (0.58 * 1.12, 0.58 * 1.12, 0.58 * 1.12, 1.0)

    bump = nt.nodes.new("ShaderNodeBump")
    set_in(bump, "Strength", 0.12)
    set_in(bump, "Distance", 0.015)

    nt.links.new(tc.outputs["Object"], mrot.inputs["Vector"])
    nt.links.new(mrot.outputs["Vector"], mscale.inputs["Vector"])
    nt.links.new(mscale.outputs["Vector"], noise.inputs["Vector"])
    nt.links.new(mrot.outputs["Vector"], mscale2.inputs["Vector"])
    nt.links.new(mscale2.outputs["Vector"], noise2.inputs["Vector"])
    nt.links.new(mix_n.outputs["Result"], rmap.inputs["Value"])
    nt.links.new(rmap.outputs["Result"], bsdf.inputs["Roughness"])
    nt.links.new(mix_n.outputs["Result"], cmap.inputs["Fac"])
    nt.links.new(cmap.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(mix_n.outputs["Result"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

    # 1: Side — dark gunmetal extruded walls (final RGB ~20-45)
    side = bpy.data.materials.new("SideDarkGunmetal")
    side.use_nodes = True
    sb = side.node_tree.nodes["Principled BSDF"]
    set_in(sb, "Metallic", 1.0)
    set_in(sb, "Base Color", (0.03, 0.03, 0.03, 1.0))
    set_in(sb, "Roughness", 0.45)

    # 2: Edge — bright 45-deg chamfer catching sharp studio specular line
    edge = bpy.data.materials.new("EdgeBrightChamfer")
    edge.use_nodes = True
    eb = edge.node_tree.nodes["Principled BSDF"]
    set_in(eb, "Metallic", 1.0)
    set_in(eb, "Base Color", (0.70, 0.70, 0.70, 1.0))
    set_in(eb, "Roughness", 0.22)

    return [face, side, edge]


def make_mask_materials():
    w = bpy.data.materials.new("MaskWhite")
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    set_in(em, "Color", (1.0, 1.0, 1.0, 1.0))
    set_in(em, "Strength", 1.0)
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])

    b = bpy.data.materials.new("MaskBlack")
    b.use_nodes = True
    nt2 = b.node_tree
    nt2.nodes.clear()
    out2 = nt2.nodes.new("ShaderNodeOutputMaterial")
    em2 = nt2.nodes.new("ShaderNodeEmission")
    set_in(em2, "Color", (0.0, 0.0, 0.0, 1.0))
    set_in(em2, "Strength", 0.0)
    nt2.links.new(em2.outputs["Emission"], out2.inputs["Surface"])
    return [w, b, b]


# --------------------------------------------------------------------------- #
# Word builder with exact sheared visual bounding-box centering
# --------------------------------------------------------------------------- #
def build_word(word, mats, scale=1.0, y_base=0.0, depth=0.42, bevel=0.016, track=70):
    glyph_list, _ = G.layout(word, track=track)
    # Compute exact visual sheared X bounding box across ALL vertices
    xs = [p[0] for _, loops in glyph_list for loop in loops for p in loop]
    x_mid = 0.5 * (min(xs) + max(xs))
    x_span = (max(xs) - min(xs)) * 0.001 * scale

    objs = []
    centers = []
    for idx, (ch, loops) in enumerate(glyph_list):
        shifted = [[(px - x_mid, py) for px, py in L] for L in loops]
        # Store glyph local geometry around its own center so depth slams scale around its centroid
        gxs = [p[0] for loop in shifted for p in loop]
        gx_mid = 0.5 * (min(gxs) + max(gxs)) * 0.001
        centered_loops = [[(px - 0.5 * (min(gxs) + max(gxs)), py - 500.0) for px, py in L] for L in shifted]
        bev = bevel
        ob = glyph_object(f"{word}_{idx}_{ch}", centered_loops, mats,
                          depth=depth, bevel=bev, unit=0.001)
        home = Vector((gx_mid * scale, y_base + 0.5 * scale, 0.0))
        ob.scale = Vector((scale, scale, scale))
        ob.location = home.copy()
        objs.append((ch, ob, home))
        centers.append(home.x)
    return objs, x_span


# --------------------------------------------------------------------------- #
# Stepped Element-3D blur subframe averaging (linear light, premultiplied RGBA)
# --------------------------------------------------------------------------- #
def read_exr_rgba_blender(path):
    img = bpy.data.images.load(str(path), check_existing=False)
    w, h = img.size
    arr = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(arr)
    bpy.data.images.remove(img)
    return arr.reshape((h, w, 4))


def write_exr_rgba_blender(arr, path):
    h, w, _ = arr.shape
    img = bpy.data.images.new("_accum_out", width=w, height=h, alpha=True, float_buffer=True)
    img.colorspace_settings.name = "Linear Rec.709"
    img.pixels.foreach_set(arr.reshape(-1))
    s = bpy.context.scene
    img.save_render(str(path), scene=s) if False else None
    old_fmt = img.file_format
    img.filepath_raw = str(path)
    img.file_format = "OPEN_EXR"
    img.save_render(str(path), scene=s)
    bpy.data.images.remove(img)


def save_accum_exr(arr, path, scene):
    """Save float32 linear RGBA array as half-float RGBA EXR via Blender image settings."""
    h, w, _ = arr.shape
    img = bpy.data.images.new("_tmp_exr", width=w, height=h, alpha=True, float_buffer=True)
    img.pixels.foreach_set(arr.astype(np.float32).reshape(-1))
    rs = scene.render.image_settings
    old_vt = scene.view_settings.view_transform
    old_exp = scene.view_settings.exposure
    scene.view_settings.view_transform = "Raw"
    scene.view_settings.exposure = 0.0
    rs.file_format = "OPEN_EXR"
    rs.color_mode = "RGBA"
    rs.color_depth = "16"
    rs.exr_codec = "ZIP"
    img.save_render(str(path), scene=scene)
    bpy.data.images.remove(img)
    scene.view_settings.view_transform = old_vt
    scene.view_settings.exposure = old_exp


# --------------------------------------------------------------------------- #
# TEXT ACT SCENE (stateless pose(t) for 0..335)
# --------------------------------------------------------------------------- #
def build_text_scene(args, cfg, mask_mode=False):
    scene = init_cycles(T.W, T.H, args.res_pct, transparent=True, exposure_ev=0.0,
                        max_bounces=2, diffuse_bounces=1, glossy_bounces=2, volume_bounces=0)
    if mask_mode:
        setup_world_black(scene)
        mats = make_mask_materials()
    else:
        setup_world_hdri(scene, args.hdri, strength=0.52, rot_z_deg=22.0)
        mats = make_metal_materials()

    cam = add_camera(scene)

    # Studio area strips for crisp Element-3D specular bevel highlights + moving glint
    glint = None
    if not mask_mode:
        add_area_strip(scene, "KeyTopLeft", (-3.8, 3.2, 4.2), (-32, 0, -35), 7.5, 1.4, 95.0, (1, 1, 1))
        add_area_strip(scene, "RimRightLow", (4.2, -1.6, 2.8), (22, 0, 52), 6.0, 1.1, 58.0, (0.95, 0.97, 1.0))
        glint = add_area_strip(scene, "MovingGlint", (-3.0, 2.0, 3.2), (-25, 0, 0), 0.75, 4.2, 0.0, (1, 1, 1))

    # Build the three word rigs (each letter individually animated by pose(t))
    welcome_objs, welcome_w = build_word("WELCOME", mats, scale=1.0, y_base=-0.5, depth=0.42, bevel=0.016, track=70)
    devi_objs, devi_w = build_word("DEVI", mats, scale=1.0, y_base=-0.5, depth=0.44, bevel=0.016, track=75)
    sub_objs, sub_w = build_word("70 MM", mats, scale=0.25, y_base=-0.78, depth=0.38, bevel=0.013, track=85)

    def set_group_vis(objs, vis):
        for _, ob, _ in objs:
            ob.hide_render = not vis
            ob.hide_viewport = not vis

    def pose(t):
        """Pure stateless pose for float frame t (0..335)."""
        act = T.shot(max(0, min(335, int(math.floor(t + 1e-4)))))

        # Subtle moving specular glint on edges during n=300..311 (never clips face!)
        if glint is not None:
            if 298.0 <= t <= 314.0:
                p = (t - 298.0) / 16.0
                glint.data.energy = 42.0 * math.sin(p * math.pi)
                glint.location = Vector((lerp(-3.4, 3.4, p), lerp(0.8, -0.4, p), 2.8))
            else:
                glint.data.energy = 0.0

        # ---- ACT 1: WELCOME (0..91) ----
        if t < 92.0:
            set_group_vis(welcome_objs, True)
            set_group_vis(devi_objs, False)
            set_group_vis(sub_objs, False)

            arrive_keys = ["W", "E", "L", "C", "O", "M", "E2"]
            # Track the newest letter during arrivals
            active_x = welcome_objs[0][2].x
            for i, (ch, ob, home) in enumerate(welcome_objs):
                arr = T.LETTER_ARRIVE[arrive_keys[i]]
                start = arr - 9.0
                if t < start - 1.5:
                    ob.hide_render = True
                    continue
                ob.hide_render = False
                p = ease_out_expo((t - start) / 9.0)
                # Fly in from right (+dx) and slight depth (+dz)
                dx = (1.0 - p) * (3.7 if i == 0 else 2.6)
                dz = (1.0 - p) * 1.15
                dy = (1.0 - p) * 0.14
                ob.location = Vector((home.x + dx, home.y + dy, home.z + dz))
                ob.scale = Vector((1.0, 1.0, 1.0))
                ob.rotation_euler = Euler((0.0, math.radians((1.0 - p) * 14.0), 0.0), "XYZ")
                if t >= start:
                    active_x = lerp(active_x, home.x, min(1.0, max(0.0, (t - start) / 7.0)))

            # Camera: extreme close-up f=0.95 roll 7° -> pullback n=66..76 -> hold 76..83 -> whip left 84..91
            d_close = cam_dist_for_frac(0.95)
            d_full = max(cam_dist_for_width(welcome_w, 0.90), cam_dist_for_frac(0.62))
            if t < 66.0:
                d = d_close
                cx = active_x + 0.12
                cy = 0.0
                roll = 7.0
                # Ensure n=0..3 shows mostly black with W entering right edge
                if t < 8.0:
                    ep = ease_out_cubic(t / 8.0)
                    cx = lerp(welcome_objs[0][2].x - 0.55, active_x + 0.12, ep)
            elif t < 76.0:
                p = ease_out_cubic((t - 66.0) / 10.0)
                d = lerp(d_close, d_full, p)
                cx = lerp(active_x + 0.12, 0.0, p)
                cy = 0.0
                roll = lerp(7.0, 1.5, p)
            elif t < 84.0:
                d = d_full
                cx = 0.0
                cy = 0.0
                roll = 1.5
            else:
                p = ease_in_cubic((t - 84.0) / 7.5)
                d = lerp(d_full, d_close * 0.92, p * 0.65)
                cx = lerp(0.0, welcome_w * 1.15, p)  # camera moves right => word whips left!
                cy = 0.0
                roll = lerp(1.5, 8.0, p)
            aim_camera(cam, (cx, cy, d), (cx, cy, 0.0), roll_deg=roll)
            return

        # ---- ACT 1B: SMOKE WHIP (92..101) — corner of D enters bottom-right at 101 ----
        if t < 102.0:
            set_group_vis(welcome_objs, False)
            set_group_vis(sub_objs, False)
            if t >= 100.0:
                set_group_vis(devi_objs, True)
                for _, ob, home in devi_objs:
                    ob.location = home.copy()
                    ob.scale = Vector((1.0, 1.0, 1.0))
                    ob.rotation_euler = Euler((0, 0, 0), "XYZ")
                d_close = cam_dist_for_frac(0.95)
                p = (t - 100.0) / 2.0
                cx = lerp(devi_objs[0][2].x - 1.55, devi_objs[0][2].x - 0.85, p)
                cy = lerp(0.95, 0.55, p)
                aim_camera(cam, (cx, cy, d_close), (cx, cy, 0.0), roll_deg=7.0)
            else:
                set_group_vis(devi_objs, False)
                aim_camera(cam, (0, 0, 5.0), (0, 0, 0), roll_deg=0.0)
            return

        # ---- ACT 2 & 3: DEVI (102..227) & 70 MM SLAMS (228..335) ----
        set_group_vis(welcome_objs, False)
        set_group_vis(devi_objs, True)
        for _, ob, home in devi_objs:
            ob.location = home.copy()
            ob.scale = Vector((1.0, 1.0, 1.0))
            ob.rotation_euler = Euler((0, 0, 0), "XYZ")

        # Locked DEVI hero distance so cap height is ~0.40 of frame (bold, crisp, room for 70 MM below)
        d_lock = max(cam_dist_for_width(devi_w, 0.68), cam_dist_for_frac(0.42))
        y_lock = -0.02  # visually balanced; slightly shifted up only slightly when 70 MM is present
        y_with_sub = -0.13

        if t < 180.0:
            set_group_vis(sub_objs, False)
            d_close = cam_dist_for_frac(0.95)
            p = (t - 102.0) / 78.0
            cx = lerp(devi_objs[0][2].x - 0.25, devi_objs[-1][2].x + 0.15, p)
            cy = 0.0
            aim_camera(cam, (cx, cy, d_close), (cx, cy, 0.0), roll_deg=7.0)
        elif t < 204.0:
            set_group_vis(sub_objs, False)
            p = (t - 180.0) / 24.0
            # Around n=192: dramatic whip showing thick dark D-E sidewalls on right + gap on left for bolt!
            d_close = cam_dist_for_frac(0.95)
            if t < 194.0:
                sp = ease_in_out((t - 180.0) / 14.0)
                cx = lerp(devi_objs[-1][2].x + 0.15, devi_objs[0][2].x + 0.20, sp)
                # Angled grazing view of extruded walls around 192
                bell = math.sin(sp * math.pi)
                cam_x = cx - 1.55 * bell
                cam_z = lerp(d_close, d_close * 1.15, sp)
                aim_camera(cam, (cam_x, 0.0, cam_z), (cx + 0.1, 0.0, -0.18), roll_deg=lerp(7.0, 3.0, sp))
            else:
                ep = ease_out_cubic((t - 194.0) / 10.0)
                cx = lerp(devi_objs[0][2].x + 0.20, 0.0, ep)
                cam_z = lerp(d_close * 1.15, d_lock * 1.12, ep)
                aim_camera(cam, (cx, lerp(0.0, y_lock, ep), cam_z), (cx, lerp(0.0, y_lock, ep), 0.0),
                           roll_deg=lerp(3.0, 0.0, ep))
        elif t < 216.0:
            set_group_vis(sub_objs, False)
            ep = ease_out_cubic((t - 204.0) / 12.0)
            aim_camera(cam, (0.0, y_lock, lerp(d_lock * 1.12, d_lock, ep)), (0.0, y_lock, 0.0), roll_deg=0.0)
        elif t < 248.0:
            # STRICTLY LOCKED DEVI (216..247) — dead center x=960, level 0.0 deg!
            set_group_vis(sub_objs, False)
            aim_camera(cam, (0.0, y_lock, d_lock), (0.0, y_lock, 0.0), roll_deg=0.0)
        elif t < 324.0:
            # 70 MM slams (SLAMS cues from config/timeline)
            slam_keys = ["7", "0", "M1", "M2"]
            # Gentle vertical lift so DEVI + 70 MM sit cleanly centered with generous margins
            lp = ease_in_out((t - 248.0) / 6.0)
            cy = lerp(y_lock, y_with_sub, lp)
            # Small pull-out to keep both comfortably framed
            d_sub = d_lock * lerp(1.0, 1.07, lp)
            aim_camera(cam, (0.0, cy, d_sub), (0.0, cy, 0.0), roll_deg=0.0)

            for idx, (ch, ob, home) in enumerate(sub_objs):
                cue = T.SLAMS[slam_keys[idx]]
                start = cue - 3.0
                if t < start - 0.5:
                    ob.hide_render = True
                    continue
                ob.hide_render = False
                sp = ease_out_cubic((t - start) / 3.0)
                # Slam from depth (-Z) forward to z=0, small scale-in (never rising from bottom edge!)
                z_off = (1.0 - sp) * (-2.6)
                sc = lerp(0.55, 1.0, sp)
                ob.location = Vector((home.x, home.y, home.z + z_off))
                ob.scale = Vector((0.25 * sc, 0.25 * sc, 0.25 * sc))
                ob.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
        else:
            # n=324..335: whole title rushes BACK into black with stepped blur
            set_group_vis(sub_objs, True)
            p = ease_in_cubic((t - 324.0) / 11.5)
            z_push = p * (-14.0)
            for _, ob, home in devi_objs:
                ob.location = Vector((home.x, home.y, home.z + z_push))
            for _, ob, home in sub_objs:
                ob.location = Vector((home.x, home.y, home.z + z_push))
                ob.scale = Vector((0.25, 0.25, 0.25))
            aim_camera(cam, (0.0, y_with_sub, d_lock * 1.07), (0.0, y_with_sub, z_push), roll_deg=0.0)

    def blur_spec(n):
        """Return (K, shutter) for stepped Element-3D blur."""
        if args.static_only or mask_mode:
            return 1, 0.0
        # Whips: K=12, shutter=2.0
        if (84 <= n <= 91) or (180 <= n <= 203) or (324 <= n <= 335):
            return 12, 2.0
        # Letter flights in WELCOME: K=10, shutter=1.1 (tight cohesive stepped trail)
        if 0 <= n <= 58:
            for arr in T.LETTER_ARRIVE.values():
                if arr - 9 <= n <= arr + 1:
                    return 10, 1.1
        # Slams 7, 0, M, M: K=8, shutter=1.5
        for cue in T.SLAMS.values():
            if cue - 3 <= n <= cue + 1:
                return 8, 1.5
        return 1, 0.0

    return scene, pose, blur_spec


def render_text(args, cfg, mask_mode=False):
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = parse_frame_list(args.frames, 336)
    scene, pose, blur_spec = build_text_scene(args, cfg, mask_mode=mask_mode)

    static_spp = args.samples or int(cfg["samples"]["static"])
    budget_spp = int(cfg["samples"]["subframe_budget"])
    if args.samples > 0:
        budget_spp = max(8 * 8, args.samples * 6)

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for n in frames:
            if n > 335:
                continue
            dst = out_dir / (f"mask_{n:04d}.exr" if mask_mode else f"text_{n:04d}.exr")
            K, shutter = blur_spec(n)
            if mask_mode:
                scene.cycles.samples = 8
                scene.cycles.use_denoising = False
            elif K >= 8:
                # Bug fix #6: disable per-subframe OIDN on stepped blur (preserves grain & speeds CPU!)
                scene.cycles.use_denoising = False
                scene.cycles.samples = max(8, budget_spp // K)
            else:
                scene.cycles.use_denoising = True
                scene.cycles.samples = static_spp

            if K == 1:
                pose(float(n))
                scene.cycles.seed = n * 100
                scene.render.filepath = str(dst)
                bpy.ops.render.render(write_still=True)
            else:
                accum = None
                for k in range(K):
                    t_sub = float(n) - shutter * k / (K - 1)
                    pose(max(0.0, t_sub))
                    scene.cycles.seed = n * 100 + k
                    sub_path = tmp / f"sub_{n:04d}_{k:02d}.exr"
                    scene.render.filepath = str(sub_path)
                    bpy.ops.render.render(write_still=True)
                    arr = read_exr_rgba_blender(sub_path)
                    accum = arr if accum is None else (accum + arr)
                    sub_path.unlink(missing_ok=True)
                accum /= float(K)
                save_accum_exr(accum, dst, scene)
            print(f"[render:text] n={n:03d} K={K} spp={scene.cycles.samples} oidn={scene.cycles.use_denoising} -> {dst.name}", flush=True)


# --------------------------------------------------------------------------- #
# VDB LOADER & VOLUME MATERIALS
# --------------------------------------------------------------------------- #
def import_vdb_cloud(scene, vdb_path, name, mat, loc=(0, 0, 0), rot_deg=(90, 0, 0), scale=0.05):
    bpy.ops.object.volume_import(filepath=str(vdb_path))
    ob = bpy.context.active_object
    ob.name = name
    ob.data.materials.clear()
    ob.data.materials.append(mat)
    ob.location = Vector(loc)
    ob.rotation_euler = Euler([math.radians(a) for a in rot_deg], "XYZ")
    ob.scale = Vector((scale, scale, scale))
    return ob


def make_cloud_material(name, density=0.14, anisotropy=0.35, color=(0.82, 0.85, 0.90)):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    pv = nt.nodes.new("ShaderNodeVolumePrincipled")
    set_in(pv, "Color", (*color, 1.0))
    set_in(pv, "Density", float(density))
    set_in(pv, "Anisotropy", float(anisotropy))
    set_in(pv, "Absorption Color", (0.25, 0.27, 0.30, 1.0))
    # Multiply VDB density grid explicitly so empty voxels stay transparent
    info = nt.nodes.new("ShaderNodeVolumeInfo")
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = float(density)
    nt.links.new(info.outputs["Density"], mul.inputs[0])
    nt.links.new(mul.outputs["Value"], pv.inputs["Density"])
    nt.links.new(pv.outputs["Volume"], out.inputs["Volume"])
    return m


# --------------------------------------------------------------------------- #
# SMOKE LAYER (half-res transparent VDB smoke bursts & whip)
# --------------------------------------------------------------------------- #
def smoke_needed(n):
    return (10 <= n <= 62) or (92 <= n <= 103) or (114 <= n <= 140) or (236 <= n <= 335)


def render_smoke(args, cfg):
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = [n for n in parse_frame_list(args.frames, 336) if smoke_needed(n)]
    if not frames:
        return

    scene = init_cycles(T.W // 2, T.H // 2, args.res_pct, transparent=True,
                        max_bounces=2, diffuse_bounces=0, glossy_bounces=0, volume_bounces=2)
    scene.cycles.volume_step_rate = 2.0
    scene.cycles.volume_max_steps = 64
    scene.cycles.samples = args.samples or int(cfg["samples"]["smoke"])
    setup_world_black(scene)
    cam = add_camera(scene)
    aim_camera(cam, (0, 0, 10.0), (0, 0, 0.0))

    # Dramatic top-left storm key light + dim rim
    add_area_strip(scene, "SmokeKeyUL", (-12.0, 7.0, 6.0), (-35, 0, -45), 8.0, 6.0, 4200.0, (1, 1, 1))
    add_area_strip(scene, "SmokeRim", (10.0, -4.0, 4.0), (15, 0, 60), 6.0, 4.0, 420.0, (1, 1, 1))

    vdb_dir = Path(args.vdb_dir)
    mat_a = make_cloud_material("SmokeA", density=0.14, anisotropy=0.45, color=(0.78, 0.78, 0.78))
    mat_b = make_cloud_material("SmokeB", density=0.18, anisotropy=0.35, color=(0.68, 0.68, 0.68))

    # JangaFX clouds lie flat with width along Y and height along Z -> rotate Z=90 puts width along X!
    c1 = import_vdb_cloud(scene, vdb_dir / "cloud_01_variant_0000.vdb", "Smk1", mat_a, (0, 0, 0), (0, 0, 90), 0.015)
    c2 = import_vdb_cloud(scene, vdb_dir / "cloud_05_variant_0000.vdb", "Smk2", mat_b, (0, 0, 0), (0, 0, 90), 0.018)
    c3 = import_vdb_cloud(scene, vdb_dir / "cloud_08_variant_0000.vdb", "Smk3", mat_a, (0, 0, 0), (0, 0, 90), 0.014)

    def pose_smoke(t):
        for c in (c1, c2, c3):
            c.hide_render = True
        if 10.0 <= t <= 62.0:
            # Localised smoke bursts: n~24 lower-left behind E; n~48 top-C & bottom-right O
            p = (t - 10.0) / 52.0
            c1.hide_render = False
            c1.location = Vector((lerp(-6.2, -2.5, p), lerp(-2.0, -0.5, p), lerp(-3.0, -1.0, p)))
            c1.rotation_euler = Euler((0.0, math.radians(p * 18.0), math.radians(90.0 + p * 12.0)), "XYZ")
            s1 = 0.010 + 0.008 * math.sin(min(1.0, max(0.0, (t - 10.0) / 28.0)) * math.pi)
            c1.scale = Vector((s1, s1, s1))
            if t >= 34.0:
                p2 = (t - 34.0) / 28.0
                c3.hide_render = False
                c3.location = Vector((lerp(3.2, 1.0, p2), lerp(-1.5, 1.2, p2), -2.5))
                s3 = 0.009 + 0.007 * math.sin(p2 * math.pi)
                c3.scale = Vector((s3, s3, s3))
                c3.rotation_euler = Euler((0.0, 0.0, math.radians(90.0 - p2 * 14.0)), "XYZ")
            mat_a.node_tree.nodes["Math"].inputs[1].default_value = 0.14
        elif 92.0 <= t <= 103.0:
            # Full-frame rolling charcoal storm smoke, brightest UL, dark LR
            p = (t - 92.0) / 11.0
            c1.hide_render = False
            c2.hide_render = False
            c3.hide_render = False
            c2.location = Vector((lerp(-2.8, 1.2, p), lerp(1.0, 0.2, p), -2.0))
            c2.scale = Vector((0.032, 0.032, 0.032))
            c2.rotation_euler = Euler((0.0, math.radians(p * 15.0), math.radians(90.0 + p * 8.0)), "XYZ")
            c1.location = Vector((lerp(-4.8, -1.6, p), lerp(2.2, 1.4, p), -1.0))
            c1.scale = Vector((0.024, 0.024, 0.024))
            c3.location = Vector((lerp(3.4, 5.2, p), -2.2, -0.5))
            c3.scale = Vector((0.022, 0.022, 0.022))
            mat_a.node_tree.nodes["Math"].inputs[1].default_value = 0.22
            mat_b.node_tree.nodes["Math"].inputs[1].default_value = 0.28
        elif 114.0 <= t <= 140.0:
            # Dim smoke in DEVI letter gaps around n=120..132
            p = (t - 114.0) / 26.0
            c1.hide_render = False
            c1.location = Vector((lerp(-4.0, 2.5, p), -0.6, -2.8))
            c1.scale = Vector((0.015, 0.015, 0.015))
            mat_a.node_tree.nodes["Math"].inputs[1].default_value = 0.09 * math.sin(p * math.pi)
        else:
            # Faint wisps 236..323, sheen 288..323, dark wisps 324..335
            p = (t - 236.0) / 99.0
            c1.hide_render = False
            c3.hide_render = True if t < 288.0 else False
            c1.location = Vector((lerp(-3.5, 2.2, p), lerp(-1.8, 0.6, p), -3.5))
            c1.scale = Vector((0.018, 0.018, 0.018))
            c1.rotation_euler = Euler((0.0, 0.0, math.radians(90.0 + p * 22.0)), "XYZ")
            c3.location = Vector((lerp(4.0, -1.0, p), 1.5, -4.0))
            c3.scale = Vector((0.016, 0.016, 0.016))
            sheen = 0.14 if (288.0 <= t <= 323.0) else (0.10 if t >= 324.0 else 0.045)
            mat_a.node_tree.nodes["Math"].inputs[1].default_value = sheen

    for n in frames:
        pose_smoke(float(n))
        scene.cycles.seed = 7000 + n
        dst = out_dir / f"smoke_{n:04d}.exr"
        scene.render.filepath = str(dst)
        bpy.ops.render.render(write_still=True)
        print(f"[render:smoke] n={n:03d} -> {dst.name}", flush=True)


# --------------------------------------------------------------------------- #
# CLOUD-LIGHT BASIS (2304x972, L / C / R separate denoised EXRs)
# --------------------------------------------------------------------------- #
def render_cloud_basis(args, cfg, which):
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    # 2304x972 (1.2x of 1920x810 for parallax & drift)
    scene = init_cycles(2304, 972, args.res_pct, transparent=False,
                        max_bounces=4, diffuse_bounces=0, glossy_bounces=0, volume_bounces=2)
    scene.cycles.samples = args.samples or int(cfg["samples"]["cloud"])
    scene.cycles.volume_step_rate = 2.8
    scene.cycles.volume_max_steps = 56
    scene.cycles.use_denoising = True
    setup_world_black(scene)

    cam = add_camera(scene, lens=28.0)
    aim_camera(cam, (0.0, 0.0, 16.0), (0.0, 0.6, 0.0))

    vdb_dir = Path(args.vdb_dir)
    m_main = make_cloud_material("CumuloMain", density=0.18, anisotropy=0.35, color=(0.86, 0.89, 0.96))
    m_dark = make_cloud_material("CumuloDark", density=0.26, anisotropy=0.35, color=(0.55, 0.59, 0.68))

    # Build one wide towering cumulonimbus bank from 5 distinct JangaFX VDB clouds!
    # JangaFX: Y is horizontal span, Z is vertical height -> rotate Z=90 puts span along X!
    import_vdb_cloud(scene, vdb_dir / "cloud_03_variant_0000.vdb", "BankL", m_main, (-7.2, 2.2, 1.5), (0, 0, 86), 0.024)
    import_vdb_cloud(scene, vdb_dir / "cloud_02_variant_0000.vdb", "BankC", m_main, (0.5, 2.8, -0.5), (0, 0, 92), 0.025)
    import_vdb_cloud(scene, vdb_dir / "cloud_05_variant_0000.vdb", "BankR", m_main, (7.6, 2.4, 2.0), (0, 0, 95), 0.023)
    # Darker foreground underbelly clouds for deep pockets and dramatic billow contrast
    import_vdb_cloud(scene, vdb_dir / "cloud_08_variant_0000.vdb", "PocketL", m_dark, (-4.0, 0.2, 4.8), (0, 0, 88), 0.017)
    import_vdb_cloud(scene, vdb_dir / "cloud_01_variant_0000.vdb", "PocketR", m_dark, (4.8, 0.5, 4.5), (0, 0, 94), 0.018)

    # One light per basis EXR (linear superposition in compose.py!)
    light_defs = {
        "L": ((-8.5, 6.2, 2.2), 18000.0, (0.90, 0.94, 1.0), 3.0),
        "C": ((0.2, 5.4, -2.8), 22000.0, (0.92, 0.95, 1.0), 3.2),
        "R": ((8.8, 6.4, 2.5), 18000.0, (0.88, 0.93, 1.0), 3.0),
    }
    pos, power, col, radius = light_defs[which]
    ld = bpy.data.lights.new(f"Sheet_{which}", type="POINT")
    ld.energy = power
    ld.color = col
    ld.shadow_soft_size = radius
    lo = bpy.data.objects.new(f"Sheet_{which}", ld)
    lo.location = Vector(pos)
    scene.collection.objects.link(lo)

    # Faint ambient top backlight just on L/C/R split so pocket structure stays legible
    ld2 = bpy.data.lights.new(f"Back_{which}", type="POINT")
    ld2.energy = power * 0.28
    ld2.color = col
    ld2.shadow_soft_size = 5.0
    lo2 = bpy.data.objects.new(f"Back_{which}", ld2)
    lo2.location = Vector((pos[0] * 0.65, pos[1] + 2.5, 6.5))
    scene.collection.objects.link(lo2)

    dst = out_dir / f"cloud_{which}.exr"
    scene.render.filepath = str(dst)
    bpy.ops.render.render(write_still=True)
    print(f"[render:cloud_{which}] -> {dst.name}", flush=True)


# --------------------------------------------------------------------------- #
# WATERMARK (96-frame transparent loop, Saira Condensed Black, separate _ bars)
# --------------------------------------------------------------------------- #
def build_watermark_geometry(scene, font_path, mats):
    """Build exact `mr_vikky__07` with SEPARATE beveled underscore bars so `__` never merges."""
    fnt = bpy.data.fonts.load(str(font_path))
    parts = [("mr", 0.0), ("_", 0.0), ("vikky", 0.0), ("__", 0.0), ("07", 0.0)]
    objs = []
    x = 0.0
    gap = 0.045
    bar_h = 0.088
    bar_w = 0.24
    bar_gap = 0.075

    def make_text(txt, px):
        cd = bpy.data.curves.new(f"WM_{txt}", type="FONT")
        cd.font = fnt
        cd.body = txt
        cd.size = 0.85
        cd.extrude = 0.075
        cd.bevel_depth = 0.012
        cd.bevel_resolution = 1
        cd.shear = 0.12
        cd.align_x = "LEFT"
        cd.align_y = "BOTTOM_BASELINE"
        ob = bpy.data.objects.new(f"WM_{txt}", cd)
        scene.collection.objects.link(ob)
        ob.data.materials.append(mats[0])
        ob.location = Vector((px, 0.0, 0.0))
        bpy.context.view_layer.update()
        pts = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
        return ob, max(v.x for v in pts)

    def make_bar(name, px):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(px + bar_w * 0.5, -0.025, 0.0))
        ob = bpy.context.active_object
        ob.name = name
        ob.scale = Vector((bar_w, bar_h, 0.15))
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        mod = ob.modifiers.new("bev", "BEVEL")
        mod.width = 0.012
        mod.segments = 1
        ob.data.materials.append(mats[2])
        return ob, px + bar_w

    o, x = make_text("mr", x); objs.append(o); x += gap
    o, x = make_bar("WM_u1", x); objs.append(o); x += gap
    o, x = make_text("vikky", x); objs.append(o); x += gap
    o, x = make_bar("WM_u2a", x); objs.append(o); x += bar_gap
    o, x = make_bar("WM_u2b", x); objs.append(o); x += gap
    o, x = make_text("07", x); objs.append(o)

    # Center group around origin
    bpy.context.view_layer.update()
    all_x = [(o.matrix_world @ Vector(c)).x for o in objs for c in o.bound_box]
    all_y = [(o.matrix_world @ Vector(c)).y for o in objs for c in o.bound_box]
    mx = 0.5 * (min(all_x) + max(all_x))
    my = 0.5 * (min(all_y) + max(all_y))
    for o in objs:
        o.location.x -= mx
        o.location.y -= my
    return max(all_x) - min(all_x), max(all_y) - min(all_y)


def render_watermark(args, cfg):
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = parse_frame_list(args.frames, 96)
    scene = init_cycles(640, 160, args.res_pct, transparent=True,
                        max_bounces=2, diffuse_bounces=1, glossy_bounces=2, volume_bounces=0)
    scene.cycles.samples = args.samples or int(cfg["samples"]["watermark"])
    setup_world_hdri(scene, args.hdri, strength=0.60, rot_z_deg=15.0)
    mats = make_metal_materials()
    wm_w, wm_h = build_watermark_geometry(scene, args.font, mats)

    cam = add_camera(scene, lens=50.0)
    # 50mm on 36mm horizontal -> full width at d = d * 36/50 = 0.72*d
    d = wm_w / (0.86 * 0.72)
    aim_camera(cam, (0.0, 0.0, d), (0.0, 0.0, 0.0))

    add_area_strip(scene, "WMKey", (-2.0, 2.5, 3.0), (-30, 0, -25), 5.0, 1.0, 70.0)
    sweep = add_area_strip(scene, "WMSweep", (0.0, 1.4, 2.2), (-25, 0, 0), 0.55, 2.8, 120.0)

    for n in frames:
        phase = (n % 96) / 96.0
        sweep.location = Vector((math.sin(phase * 2.0 * math.pi) * 2.4, 1.2, 2.0))
        sweep.data.energy = 75.0 + 70.0 * (0.5 + 0.5 * math.cos(phase * 2.0 * math.pi))
        scene.cycles.seed = 9000 + n
        dst = out_dir / f"wm_{n:02d}.exr"
        scene.render.filepath = str(dst)
        bpy.ops.render.render(write_still=True)
        print(f"[render:wm] n={n:02d} -> {dst.name}", flush=True)


# --------------------------------------------------------------------------- #
# GEOMETRY CONTACT SHEET (all 11 glyph keys, verifying hollow counters & bevels)
# --------------------------------------------------------------------------- #
def render_geom_sheet(args, cfg):
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    scene = init_cycles(1920, 810, args.res_pct, transparent=False,
                        max_bounces=2, diffuse_bounces=1, glossy_bounces=2, volume_bounces=0)
    scene.cycles.samples = 32
    setup_world_hdri(scene, args.hdri, strength=0.58, rot_z_deg=20.0)
    mats = make_metal_materials()
    add_area_strip(scene, "Key", (-5, 4, 6), (-32, 0, -30), 10, 2, 130.0)
    add_area_strip(scene, "Rim", (5, -2, 3), (20, 0, 45), 8, 1.5, 75.0)

    keys = ["D", "O", "0", "E", "L", "C", "I", "V", "W", "M", "7"]
    cols = 6
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for i, ch in enumerate(keys):
        w, loops = G.layout(ch)[0][0][1], G.GLYPHS[ch][1]
        # Apply italic shear like layout()
        sheared = [[(px + G.SHEAR * py, py) for px, py in L] for L in loops]
        ob = glyph_object(f"G_{ch}", sheared, mats, depth=0.42, bevel=0.016, unit=0.001)
        row, col = divmod(i, cols)
        ob.location = Vector((-3.6 + col * 1.25, 0.35 - row * 1.45, 0.0))
        bpy.context.view_layer.update()
        eo = ob.evaluated_get(depsgraph)
        me = eo.to_mesh()
        import bmesh
        bm = bmesh.new(); bm.from_mesh(me)
        non_m = sum(1 for e in bm.edges if not e.is_manifold)
        bm.free()
        assert non_m == 0, f"Glyph {ch} has {non_m} non-manifold edges!"
        eo.to_mesh_clear()

    cam = add_camera(scene, lens=28.0)
    aim_camera(cam, (-0.3, -1.6, 5.8), (0.0, 0.0, -0.15))
    dst = out_dir / "geom_sheet.exr"
    scene.render.filepath = str(dst)
    bpy.ops.render.render(write_still=True)
    print(f"[render:geom_sheet] ALL 11 GLYPHS MANIFOLD CLOSED -> {dst.name}", flush=True)


def main():
    args = parse_args()
    cfg = json.loads(Path(args.config).read_text())
    if args.mode == "text":
        render_text(args, cfg, mask_mode=False)
    elif args.mode == "mask":
        render_text(args, cfg, mask_mode=True)
    elif args.mode == "smoke":
        render_smoke(args, cfg)
    elif args.mode.startswith("cloud_"):
        render_cloud_basis(args, cfg, args.mode.split("_")[1])
    elif args.mode == "watermark":
        render_watermark(args, cfg)
    elif args.mode == "geom_sheet":
        render_geom_sheet(args, cfg)


if __name__ == "__main__":
    main()
