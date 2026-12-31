"""Blender 4.5 LTS Cycles: hero frames 1-334 and the 3D watermark loop.
blender -b --factory-startup --python-exit-code 1 -P pipeline/render_3d.py -- --build build [...]
"""
import argparse, math, os, random, sys
from pathlib import Path
import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C

ap = argparse.ArgumentParser()
ap.add_argument("--build", default="build")
ap.add_argument("--shard", type=int)
ap.add_argument("--shards", type=int, default=C.SHARDS)
ap.add_argument("--frames", default="")
ap.add_argument("--watermark", default="", help="'all' or comma list of loop indices")
ap.add_argument("--smoke", action="store_true")
A = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
BUILD = Path(A.build).resolve()

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.edit.keyframe_new_interpolation_type = "LINEAR"
S = bpy.context.scene
R = S.render
FONT = bpy.data.fonts.load(str(BUILD / "Anton-Regular.ttf"))


def link(obj):
    S.collection.objects.link(obj)
    return obj


def setup_engine():
    R.engine = "CYCLES"
    device = "CPU"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = kind
            prefs.get_devices()
            if any(d.type == kind for d in prefs.devices):
                for d in prefs.devices:
                    d.use = d.type == kind
                device = "GPU"
                break
        except Exception as e:
            print(f"[render] {kind} unavailable: {e}")
    c = S.cycles
    c.device = device
    c.samples = 32 if device == "GPU" else 20
    c.use_adaptive_sampling, c.adaptive_threshold = True, 0.04
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces = 4, 1, 2
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    R.film_transparent = True
    R.use_persistent_data = True
    R.use_motion_blur, R.motion_blur_shutter = True, 0.62
    R.resolution_x, R.resolution_y, R.fps = C.W, C.H, C.FPS
    R.image_settings.file_format, R.image_settings.color_mode = "PNG", "RGBA"
    S.view_settings.view_transform = "AgX"
    S.view_settings.look = "AgX - High Contrast"
    print(f"[render] device={device} samples={c.samples}")


def steel(name="steel"):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.72, 0.72, 0.72, 1)
    bsdf.inputs["Metallic"].default_value = 0.92
    bsdf.inputs["Roughness"].default_value = 0.28
    bsdf.inputs["Anisotropic"].default_value = 0.75
    bsdf.inputs["Anisotropic Rotation"].default_value = 0.125
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    rot = nt.nodes.new("ShaderNodeMapping")
    rot.inputs["Rotation"].default_value = (0, 0, math.radians(-45))
    stretch = nt.nodes.new("ShaderNodeMapping")
    stretch.inputs["Scale"].default_value = (1.2, 55, 4)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 1.0
    noise.inputs["Detail"].default_value = 3
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.22
    bump.inputs["Distance"].default_value = 0.04
    for a, b in ((geo.outputs["Position"], rot.inputs["Vector"]), (rot.outputs[0], stretch.inputs["Vector"]),
                 (stretch.outputs[0], noise.inputs["Vector"]), (noise.outputs["Fac"], bump.inputs["Height"]),
                 (bump.outputs["Normal"], bsdf.inputs["Normal"])):
        nt.links.new(a, b)
    return m


def emitter(strength):
    m = bpy.data.materials.new(f"emit{strength}")
    m.use_nodes = True
    nt = m.node_tree
    e = nt.nodes.new("ShaderNodeEmission")
    e.inputs["Strength"].default_value = strength
    nt.links.new(e.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


def text(body, height, mat, shear=0.0):
    cu = bpy.data.curves.new(body, "FONT")
    cu.body, cu.font, cu.shear = body, FONT, shear
    cu.align_x, cu.align_y = "CENTER", "CENTER"
    cu.materials.append(mat)
    ob = link(bpy.data.objects.new(body, cu))
    bpy.context.view_layer.update()
    k = height / max(ob.dimensions.y, 1e-3)
    cu.size *= k
    cu.extrude, cu.bevel_depth, cu.bevel_resolution = height * 0.07, height * 0.012, 3
    bpy.context.view_layer.update()
    return ob


def area(name, loc, energy, size, size_y=None):
    li = bpy.data.lights.new(name, "AREA")
    li.energy, li.size = energy, size
    if size_y:
        li.shape, li.size_y = "RECTANGLE", size_y
    ob = link(bpy.data.objects.new(name, li))
    ob.location = loc
    ob.rotation_euler = (-Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    return ob


def studio_world():
    """Never seen by the camera (transparent film); gives the metal bands to reflect."""
    w = bpy.data.worlds.new("studio")
    S.world = w
    w.use_nodes = True
    nt = w.node_tree
    coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.5, 5, 1.5)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.42, 0.68
    bg = nt.nodes["Background"]
    bg.inputs["Strength"].default_value = 0.55
    for a, b in ((coord.outputs["Generated"], mapping.inputs["Vector"]), (mapping.outputs[0], noise.inputs["Vector"]),
                 (noise.outputs["Fac"], ramp.inputs["Fac"]), (ramp.outputs["Color"], bg.inputs["Color"])):
        nt.links.new(a, b)


def camera():
    cam = bpy.data.cameras.new("cam")
    cam.lens, cam.sensor_width = 50, 36
    ob = link(bpy.data.objects.new("cam", cam))
    S.camera = ob
    return ob


def glare():
    """FOG_GLOW on the linear float buffer; alpha forced to 1 so bloom survives over black."""
    S.use_nodes = True
    nt = S.node_tree
    nt.nodes.clear()
    rl = nt.nodes.new("CompositorNodeRLayers")
    g = nt.nodes.new("CompositorNodeGlare")
    g.glare_type, g.quality = "FOG_GLOW", "HIGH"
    for socket, attr, value, legacy in (("Threshold", "threshold", 1.1, 1.1), ("Size", "size", 0.6, 8),
                                        ("Strength", "mix", 0.8, -0.2)):
        if socket in g.inputs:
            g.inputs[socket].default_value = value
        else:
            setattr(g, attr, legacy)
    sa = nt.nodes.new("CompositorNodeSetAlpha")
    sa.mode = "REPLACE_ALPHA"
    sa.inputs["Alpha"].default_value = 1.0
    out = nt.nodes.new("CompositorNodeComposite")
    nt.links.new(rl.outputs["Image"], g.inputs["Image"])
    nt.links.new(g.outputs["Image"], sa.inputs["Image"])
    nt.links.new(sa.outputs["Image"], out.inputs["Image"])


def bolt(rng, start, end, mat, radius=0.035):
    cu = bpy.data.curves.new("bolt", "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution = "3D", radius, 1
    cu.materials.append(mat)

    def path(a, b, depth, jag):
        pts = [a, b]
        for _ in range(depth):
            nxt = [pts[0]]
            for p, q in zip(pts, pts[1:]):
                mid = (p + q) / 2 + Vector((rng.uniform(-jag, jag), rng.uniform(-jag, jag) * 0.5, 0))
                nxt += [mid, q]
            pts, jag = nxt, jag * 0.55
        return pts

    def spline(pts, width):
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        for i, p in enumerate(pts):
            sp.points[i].co = (*p, 1)
            sp.points[i].radius = width * (1 - 0.8 * i / (len(pts) - 1))

    main = path(start, end, 6, 1.1)
    spline(main, 1.0)
    for _ in range(6):
        i = rng.randrange(5, len(main) - 10)
        tip = main[i] + Vector((rng.uniform(-2.5, 2.5), rng.uniform(-2.2, 0.3), 0))
        spline(path(main[i], tip, 4, 0.45), 0.5)
    return link(bpy.data.objects.new("bolt", cu))


def show(obj, first, last):
    """Visible only on frames first..last."""
    for f, hidden in ((1, first > 1), (first, False), (last + 1, True)):
        obj.hide_render = hidden
        obj.keyframe_insert("hide_render", frame=f)


def ease(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def build_hero():
    beats = C.load_beats(BUILD)
    slams, strikes = C.slam_frames(beats), C.strike_frames(beats)
    mat, rng = steel(), random.Random(7)
    studio_world()
    area("key", (-7, 6, 14), 2200, 9, 5)
    area("fill", (9, -3, 13), 700, 6)
    area("rim_l", (-12, 2, -2), 1500, 1.2, 8)
    area("rim_r", (12, 3, -2), 1500, 1.2, 8)
    area("back", (0, 9, -5), 900, 12, 1)
    sweep = area("sweep", (-14, 1, 7), 900, 0.7, 10)

    welcome = text("WELCOME", 4.4, mat, shear=0.25)
    show(welcome, 1, 95)
    devi = text("DEVI", 3.0, mat)
    devi.location = (0, 0.75, 0)
    show(devi, 96, C.HERO_END)

    letters = [text(ch, 1.6, mat) for ch in "70MM"]
    widths = [o.dimensions.x for o in letters]
    gaps = [0.16, 0.6, 0.16]
    x = -(sum(widths) + sum(gaps)) / 2
    for i, (o, hit) in enumerate(zip(letters, slams)):
        home = x + widths[i] / 2
        x += widths[i] + (gaps[i] if i < 3 else 0)
        for f in range(hit - 6, C.HERO_END + 1):
            t = min((f - hit + 6) / 6, 1.0)
            bounce = -0.35 * math.sin(math.pi * min(max((f - hit) / 4, 0), 1))
            o.location = (home, -1.85, 13 * (1 - t ** 3) + bounce)
            o.keyframe_insert("location", frame=f)
        show(o, max(228, hit - 6), C.HERO_END)

    cam = camera()
    ww = welcome.dimensions.x
    dw = devi.dimensions.x
    for f in range(1, C.HERO_END + 1):
        if f <= 91:
            d, y = 15.0, 0.0
            x = -ww / 2 + 3.8 + (ww - 7.6) * (f - 1) / 90
        elif f <= 95:
            d, y, x = 15.0, 0.0, ww / 2 - 3.8 + (f - 91) * 1.6
        elif f <= 100:
            d, y, x = 9.5, 0.75, -dw / 2 - (101 - f) * 1.4
        elif f <= 182:
            d, y = 9.5, 0.75
            x = -dw / 2 + (dw * 0.9) * (f - 101) / 81
        elif f <= 221:
            t = 1 - (1 - min((f - 183) / 26, 1)) ** 4
            d, y, x = 9.5 + 10.5 * t, 0.75, (-dw / 2 + dw * 0.9) * (1 - t)
        else:
            d, x = 20.0, 0.0
            y = 0.75 * (1 - ease((f - 224) / 12))
        if f >= 320:
            d -= 12 * ((f - 320) / 14) ** 2
        for hit in slams:
            if 0 <= f - hit < 7:
                amp = 0.14 * (1 - (f - hit) / 7)
                x += rng.uniform(-amp, amp)
                y += rng.uniform(-amp, amp)
        cam.location = (x, y, d)
        cam.keyframe_insert("location", frame=f)
        sweep.location.x = -14 + 28 * ((f % 90) / 90)
        sweep.keyframe_insert("location", frame=f)

    hot = emitter(35)
    for n, f in enumerate(strikes):
        for side in (-1, 1) if f >= 228 else (rng.choice((-1, 1)),):
            top = Vector((side * rng.uniform(2, 6.5), 4.2, -1.6))
            low = Vector((side * rng.uniform(0.3, 4), rng.uniform(-2.8, -0.5), -1.6))
            show(bolt(rng, top, low, hot), f, min(f + (4 if n else 7), C.HERO_END))

    spark = emitter(9)
    for first, last, span in ((1, 95, ww), (96, 182, dw)):
        for _ in range(100):
            me = bpy.data.meshes.new("spark")
            ln, th = rng.uniform(0.04, 0.22), rng.uniform(0.004, 0.012)
            me.from_pydata([(-ln, 0, 0), (0, th, 0), (ln, 0, 0), (0, -th, 0)], [], [(0, 1, 2, 3)])
            me.materials.append(spark)
            o = link(bpy.data.objects.new("spark", me))
            p = Vector((rng.uniform(-span / 2 - 4, span / 2 + 4), rng.uniform(-3, 4), rng.uniform(-3, 2.5)))
            v = Vector((rng.uniform(0.03, 0.14), rng.uniform(-0.03, 0.03), 0))
            o.rotation_euler.z = math.atan2(v.y, v.x)
            for f in (first, last):
                o.location = p + v * (f - first)
                o.keyframe_insert("location", frame=f)
            show(o, first, last)
    glare()


def build_watermark():
    R.resolution_x, R.resolution_y = 560, 120
    R.use_motion_blur = False
    studio_world()
    t = text("mr_vikky__07", 1.0, steel())
    cam = camera()
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = max(t.dimensions.x * 1.08, t.dimensions.y * 1.25 * 560 / 120)
    cam.location = (0, 0, 10)
    area("key", (-3, 3, 6), 220, 5)
    area("fill", (4, -1, 6), 90, 4)
    sweep = area("sweep", (-8, 0.5, 2), 260, 0.35, 3)
    for i in range(C.WM_N):
        sweep.location.x = -8 + 16 * i / (C.WM_N - 1)
        sweep.keyframe_insert("location", frame=i + 1)


def render(frame, dest):
    if dest.exists() and dest.stat().st_size > 1000:
        return
    S.frame_set(frame)
    tmp = dest.with_name("tmp_" + dest.name)
    R.filepath = str(tmp)
    bpy.ops.render.render(write_still=True)
    os.replace(tmp, dest)
    print(f"[render] wrote {dest.name}", flush=True)


def main():
    setup_engine()
    if A.watermark:
        build_watermark()
        idx = range(C.WM_N) if A.watermark == "all" else [int(i) for i in A.watermark.split(",")]
        out = BUILD / "wm"
        out.mkdir(parents=True, exist_ok=True)
        for i in idx:
            render(i + 1, out / f"wm_{i:02d}.png")
        return
    build_hero()
    if A.smoke:  # API gate: exercises text, lightning, glare and denoise at low cost
        R.resolution_percentage, S.cycles.samples = 25, 2
        out, frames = BUILD / "smoke", [C.strike_frames(C.load_beats(BUILD))[-1]]
    else:
        out = BUILD / "frames"
        if A.frames:
            frames = [int(f) for f in A.frames.split(",")]
        else:
            frames = C.shard_frames(A.shard, A.shards)
    out.mkdir(parents=True, exist_ok=True)
    for f in frames:
        render(f, out / f"hero_{f:04d}.png")


main()
