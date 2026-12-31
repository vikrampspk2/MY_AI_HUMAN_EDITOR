"""Build, gate and pack devi_70mm_master.blend (Blender 4.5 LTS). Animation is baked per frame."""
import argparse
import math
import random
import sys
from pathlib import Path

import bmesh
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Quaternion, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import FPS, HEIGHT, HERO, SIGNATURE, WATERMARK, WELCOME, WIDTH, clamp, read_json, write_json

ap = argparse.ArgumentParser()
ap.add_argument("--build", required=True, type=Path)
BUILD = ap.parse_args(sys.argv[sys.argv.index("--") + 1:]).build.resolve()
BM = read_json(BUILD / "beat_map.json")
INFO = read_json(BUILD / "facade_info.json")
F, H, ACT = BM["total_frames"], BM["drop_frame"], BM["acts"]
IMPACTS = BM["impacts"]
FACADE, SIG = ACT["facade"][0], ACT["signature"][0]
CUTS = sorted(set(BM["cuts"] + [ACT[k][0] for k in ("hero", "facade", "signature")]))
FRAME_H = 18 * HEIGHT / WIDTH  # visible world height at camera distance 25, 50 mm lens

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
EDIT = bpy.context.preferences.edit
rng = random.Random(70070)
rad = math.radians


def key(target, path, frame, hold=False):
    EDIT.keyframe_new_interpolation_type = "CONSTANT" if hold else "LINEAR"
    target.keyframe_insert(data_path=path, frame=frame)


def show(obj, *intervals):
    merged = []
    for a, b in sorted((max(1, a), min(F, b)) for a, b in intervals):
        if b < a:
            continue
        if merged and a <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    events = {1: True}
    for a, b in merged:
        events[a] = False
        if b < F:
            events[b + 1] = True
    for frame, hidden in sorted(events.items()):
        obj.hide_render = obj.hide_viewport = hidden
        key(obj, "hide_render", frame, True)
        key(obj, "hide_viewport", frame, True)


def link(name, data):
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    return obj


def sock(node, name):
    found = node.inputs.get(name)
    if found is None:
        raise RuntimeError(f"{node.bl_idname} lacks '{name}': {[i.name for i in node.inputs]}")
    return found


def new_mat(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.node_tree.nodes.clear()
    return mat, mat.node_tree.nodes, mat.node_tree.links


def metal(name, color, rough):
    mat, n, l = new_mat(name)
    out, bsdf = n.new("ShaderNodeOutputMaterial"), n.new("ShaderNodeBsdfPrincipled")
    for socket, value in (("Base Color", (*color, 1)), ("Metallic", 1.0), ("Roughness", rough),
                          ("Anisotropic", 0.65), ("Coat Weight", 0.3)):
        sock(bsdf, socket).default_value = value
    coords, mapping = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeMapping")
    noise, bump = n.new("ShaderNodeTexNoise"), n.new("ShaderNodeBump")
    sock(mapping, "Scale").default_value = (1.5, 55.0, 1.5)
    sock(noise, "Scale").default_value = 3.0
    sock(noise, "Detail").default_value = 3.0
    sock(bump, "Strength").default_value = 0.25
    sock(bump, "Distance").default_value = 0.01
    l.new(coords.outputs["Object"], sock(mapping, "Vector"))
    l.new(mapping.outputs["Vector"], sock(noise, "Vector"))
    l.new(noise.outputs["Fac"], sock(bump, "Height"))
    l.new(bump.outputs["Normal"], sock(bsdf, "Normal"))
    l.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def emit(name, color, strength):
    mat, n, l = new_mat(name)
    out, em = n.new("ShaderNodeOutputMaterial"), n.new("ShaderNodeEmission")
    sock(em, "Color").default_value = (*color, 1)
    sock(em, "Strength").default_value = strength
    l.new(em.outputs["Emission"], out.inputs["Surface"])
    return mat


def volume(name, color, density, noisy=False):
    mat, n, l = new_mat(name)
    out, vol = n.new("ShaderNodeOutputMaterial"), n.new("ShaderNodeVolumePrincipled")
    sock(vol, "Color").default_value = (*color, 1)
    sock(vol, "Density").default_value = density
    sock(vol, "Anisotropy").default_value = 0.35
    l.new(vol.outputs["Volume"], out.inputs["Volume"])
    if noisy:
        coords, mapping = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeMapping")
        noise, remap = n.new("ShaderNodeTexNoise"), n.new("ShaderNodeMapRange")
        sock(noise, "Scale").default_value = 0.55
        sock(noise, "Detail").default_value = 4.0
        for socket, value in (("From Min", 0.48), ("From Max", 0.72), ("To Min", 0.0), ("To Max", density)):
            sock(remap, socket).default_value = value
        l.new(coords.outputs["Object"], sock(mapping, "Vector"))
        l.new(mapping.outputs["Vector"], sock(noise, "Vector"))
        l.new(noise.outputs["Fac"], sock(remap, "Value"))
        l.new(remap.outputs["Result"], sock(vol, "Density"))
        location = sock(mapping, "Location")
        for frame, value in ((1, (0, 0, 0)), (F, (3.0, 0.5, 1.2))):
            location.default_value = value
            key(location, "default_value", frame)
    return mat


def mesh(name, verts, faces, mat=None):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    data.update()
    if mat:
        data.materials.append(mat)
    return link(name, data)


def box(name, half, center, mat):
    verts = [(x * half[0], y * half[1], z * half[2]) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    obj = mesh(name, verts, faces, mat)
    obj.location = center
    return obj


def wall(name, w, h, y, mat):
    obj = mesh(name, [(-w / 2, 0, -h / 2), (w / 2, 0, -h / 2), (w / 2, 0, h / 2), (-w / 2, 0, h / 2)], [(0, 1, 2, 3)], mat)
    obj.location.y = y
    uv = obj.data.uv_layers.new(name="UVMap")
    for loop in obj.data.loops:
        uv.data[loop.index].uv = [(0, 0), (1, 0), (1, 1), (0, 1)][loop.vertex_index]
    return obj


def torus(name, minor, mat, y, segments=96, sides=8):
    verts, faces = [], []
    for i in range(segments):
        a = 2 * math.pi * i / segments
        for j in range(sides):
            b = 2 * math.pi * j / sides
            r = 1 + minor * math.cos(b)
            verts.append((r * math.cos(a), minor * math.sin(b), r * math.sin(a)))
    for i in range(segments):
        for j in range(sides):
            p, q = i * sides, ((i + 1) % segments) * sides
            faces.append((p + j, q + j, q + (j + 1) % sides, p + (j + 1) % sides))
    obj = mesh(name, verts, faces, mat)
    obj.location.y = y
    return obj


def bolt(name, start, end, mat, depth=0.035):
    points, spread = [Vector(start), Vector(end)], 1.2
    for _ in range(5):
        refined = [points[0]]
        for a, b in zip(points, points[1:]):
            refined += [(a + b) / 2 + Vector((rng.uniform(-spread, spread), 0, rng.uniform(-spread, spread) * 0.35)), b]
        points, spread = refined, spread * 0.55
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions, curve.bevel_depth, curve.bevel_resolution = "3D", depth, 2
    strands = [points]
    for _ in range(3):
        root = points[rng.randrange(6, len(points) - 6)]
        side = rng.choice((-1, 1))
        strands.append([root + Vector((side * i * 0.28 + rng.uniform(-0.12, 0.12), 0, -i * 0.3)) for i in range(6)])
    for index, strand in enumerate(strands):
        spline = curve.splines.new("POLY")
        spline.points.add(len(strand) - 1)
        for i, (point, co) in enumerate(zip(spline.points, strand)):
            point.co = (*co, 1)
            point.radius = (1.0 if index == 0 else 0.5) * (1 - 0.75 * i / len(strand))
    curve.materials.append(mat)
    return link(name, curve)


def aim(src, dst):
    return (Vector(dst) - Vector(src)).to_track_quat("-Z", "Y").to_euler()


def light(name, kind, loc, color, energy, target=(0, 0, 0), size=1.0, size_y=None, spot=18):
    data = bpy.data.lights.new(name, kind)
    data.color, data.energy = color, energy
    if kind == "AREA":
        data.shape, data.size, data.size_y = "RECTANGLE", size, size_y or size
    elif kind == "SPOT":
        data.spot_size, data.spot_blend = rad(spot), 0.6
    obj = link(name, data)
    obj.location, obj.rotation_euler = loc, aim(loc, target)
    return obj


FONT = bpy.data.fonts.load(str(BUILD / "title.ttf"))


def text3d(name, body, group, order, mat, extrude=0.14, bevel=0.012):
    curve = bpy.data.curves.new(name, "FONT")
    curve.body, curve.font, curve.size = body, FONT, 1.0
    curve.align_x, curve.align_y = "CENTER", "CENTER"
    curve.extrude, curve.bevel_depth, curve.bevel_resolution, curve.resolution_u = extrude, bevel, 4, 16
    curve.materials.append(mat)
    obj = link(name, curve)
    obj["devi_group"], obj["devi_order"] = group, order
    obj.rotation_euler = (rad(90), 0, 0)
    return obj


def width_of(obj):
    bpy.context.view_layer.update()
    return obj.dimensions.x


def pose(obj, frame, loc, rot, scale):
    obj.location, obj.rotation_euler, obj.scale = loc, rot, (scale, scale, scale)
    for path in ("location", "rotation_euler", "scale"):
        key(obj, path, frame)


def ease_out(t):
    return 1 - (1 - t) ** 3


def back(t):
    return 1 + 2.70158 * (t - 1) ** 3 + 1.70158 * (t - 1) ** 2


world = bpy.data.worlds.new("Sapphire")
world.use_nodes = True
background = world.node_tree.nodes["Background"]
sock(background, "Color").default_value = (0.0025, 0.004, 0.011, 1)
sock(background, "Strength").default_value = 1.0
scene.world = world

# Shared atmosphere and lights (welcome + signature)
shared = ((1, H - 1), (SIG, F))
haze = box("haze", (22, 5, 8), (0, 5.2, 0), volume("haze", (0.55, 0.65, 1.0), 0.011))
show(haze, (1, FACADE - 1), (SIG, F))
for name, loc, tgt, color, energy, size in (
        ("key", (0, -10, 6), (0, 0, 0), (1.0, 0.9, 0.78), 1400, 8),
        ("rim_teal", (-11, 1.5, 2), (0, 0, 0), (0.08, 0.7, 0.85), 1100, 5),
        ("rim_crimson", (11, 1.5, -1), (0, 0, 0), (1.0, 0.16, 0.12), 1100, 5)):
    show(light(name, "AREA", loc, color, energy, tgt, size), *shared)
for name, x, color in (("beam_teal", -10, (0.1, 0.65, 1.0)), ("beam_amber", 10, (1.0, 0.55, 0.15))):
    show(light(name, "SPOT", (x, 7, 8), color, 9000, (x * 0.2, 3, -3)), *shared)

# WELCOME: staggered angled metallic letters
gold = metal("champagne_gold", (1.0, 0.58, 0.20), 0.24)
letters = [text3d(f"welcome_{i}", ch, WELCOME, i, gold) for i, ch in enumerate(WELCOME)]
widths = [width_of(o) for o in letters]
total_w = sum(widths) + 0.07 * (len(letters) - 1)
size = 13.0 / total_w
cursor = -total_w / 2
for i, (obj, w) in enumerate(zip(letters, widths)):
    hx = (cursor + w / 2) * size
    cursor += w + 0.07
    sign = 1 if i % 2 else -1
    home = Vector((hx, 0, -hx * math.tan(rad(4)) + 0.2 * sign))
    enter = BM["letters"][i]
    show(obj, (enter, H - 1))
    for frame in range(enter, H):
        t = clamp((frame - enter) / 14, 0, 1)
        e, o = back(t), ease_out(t)
        leave = clamp((frame - (H - 10)) / 9, 0, 1) ** 3
        pos = (home.x + (i - 3) * 1.6 * (1 - e) + home.x * 1.4 * leave,
               -17 * (1 - o) - 16 * leave,
               home.z + 4 * sign * (1 - o))
        pose(obj, frame, pos, (rad(90), rad(4), rad(11) * sign + rad(95) * (1 - e) + rad(50) * sign * leave), size)

# DEVI 70MM: brushed steel hero slam on the drop frame
steel = metal("brushed_steel", (0.62, 0.68, 0.80), 0.27)
hero = text3d("hero", HERO, HERO, 0, steel, 0.2, 0.014)
hero_size = 14.2 / width_of(hero)
show(hero, (H - 5, FACADE - 1))
for frame in range(H - 5, FACADE):
    d = frame - H
    if d < 0:
        y, scale = -17 * (1 - ((d + 5) / 5) ** 3), hero_size
    else:
        y, scale = 0.9 * math.exp(-d / 5) * math.sin(d * 1.1), hero_size * (1 + 0.06 * math.exp(-d / 4))
    pose(hero, frame, (0, y, 0.25), (rad(90), 0, rad(3.5) * math.sin(max(d, 0) / 40)), scale)
hero_span = (H - 5, FACADE - 1)
for name, loc, color, energy, size_ in (
        ("hero_key", (0, -9, 7), (0.85, 0.9, 1.0), 1700, 10),
        ("hero_teal", (-12, 0.3, 0), (0.05, 0.75, 0.9), 1500, 4),
        ("hero_crimson", (12, 0.3, -1), (1.0, 0.12, 0.10), 1500, 4),
        ("hero_amber", (0, -3, -4.5), (1.0, 0.55, 0.12), 450, 6)):
    show(light(name, "AREA", loc, color, energy, (0, 0, 0), size_), hero_span)

sweeps = [(H + 8, min(H + 44, FACADE - 1), hero_span), (SIG + 24, F, (SIG, F))]
for index, (a, b, _) in enumerate(sweeps):
    strip = light(f"sweep_{index}", "AREA", (-12, -3.5, 0.5), (1.0, 0.95, 0.85), 700, (-12, 0, 0), 0.35, 7)
    show(strip, (a, b))
    for frame in range(a, b + 1):
        x = -12 + 24 * (frame - a) / max(1, b - a)
        strip.location = (x, -3.5, 0.5)
        key(strip, "location", frame)

smoke = box("smoke", (13, 2.2, 1.7), (0, 0.6, -3.4), volume("smoke", (0.45, 0.5, 0.75), 0.45, noisy=True))
show(smoke, (H, FACADE - 1), (SIG, F))

electric = emit("electric", (0.55, 0.75, 1.0), 30)
flash = light("flash", "POINT", (0, 2.0, 2.0), (0.6, 0.75, 1.0), 0)
hero_hits = sorted({H, H + 9, H + 17} | {i for i in IMPACTS if H < i < FACADE})
facade_hits = [i for i in IMPACTS if FACADE <= i < SIG] or [FACADE]
for prefix, hits, y, count in (("hero_bolt", hero_hits, 2.6, 6), ("facade_bolt", facade_hits, 4.0, 4)):
    spans = [[] for _ in range(count)]
    for hit in hits:
        for index in rng.sample(range(count), 2 if count == 4 else 3):
            end = FACADE - 1 if prefix == "hero_bolt" else SIG - 1
            spans[index].append((hit, min(hit + 2, end)))
    for index in range(count):
        x = -8.5 + 17 * index / (count - 1) + rng.uniform(-1, 1)
        obj = bolt(f"{prefix}_{index}", (x, y, 5.5), (x + rng.uniform(-3, 3), y, -2.5), electric)
        show(obj, *spans[index])
energy_keys = {1: 0.0}
for hit in hero_hits + facade_hits:
    energy_keys.update({max(1, hit - 1): energy_keys.get(hit - 1, 0.0), hit: 4500.0, min(F, hit + 3): 0.0})
for frame, value in sorted(energy_keys.items()):
    flash.data.energy = value
    key(flash.data, "energy", frame)

ring_mat = emit("shock", (1.0, 0.55, 0.15), 8)
ring = torus("shockwave", 0.008, ring_mat, 0.8)
show(ring, (H, min(H + 20, FACADE - 1)))
for frame in range(H, min(H + 21, FACADE)):
    s = 0.6 + 12.4 * ease_out((frame - H) / 20)
    ring.scale = (s, 1, s * 0.55)
    key(ring, "scale", frame)

ico_data = bpy.data.meshes.new("ico")
bm_ = bmesh.new()
bmesh.ops.create_icosphere(bm_, subdivisions=1, radius=1.0)
bm_.to_mesh(ico_data)
bm_.free()
shard_data, mote_data = ico_data, ico_data.copy()
shard_data.materials.append(metal("shard", (0.8, 0.55, 0.3), 0.3))
mote_data.materials.append(emit("mote", (1.0, 0.75, 0.45), 3))
for n in range(90):
    shard = link(f"shard_{n}", shard_data)
    p = Vector((rng.uniform(-7, 7), rng.uniform(-0.5, 0.8), -1.2))
    v = Vector((p.x * 0.02 + rng.uniform(-0.12, 0.12), rng.uniform(-0.4, 0.1), rng.uniform(0.03, 0.28)))
    shape = (rng.uniform(0.03, 0.12), rng.uniform(0.02, 0.05), rng.uniform(0.02, 0.08))
    show(shard, (H, min(H + 40, FACADE - 1)))
    for frame in range(H, min(H + 41, FACADE)):
        t = frame - H
        shard.location = p + v * t + Vector((0, 0, -0.006 * t * t))
        shard.rotation_euler = (t * v.z, t * v.x, t * 0.2)
        shard.scale = shape
        for path in ("location", "rotation_euler", "scale"):
            key(shard, path, frame)
for n in range(220):
    mote = link(f"mote_{n}", mote_data)
    mote.scale = (rng.uniform(0.007, 0.018),) * 3
    start = Vector((rng.uniform(-10, 10), rng.uniform(-4, 6), rng.uniform(-4, 4)))
    mote.location = start
    key(mote, "location", 1)
    mote.location = start + Vector((rng.uniform(-1.5, 1.5), 0, rng.uniform(0.2, 2.0)))
    key(mote, "location", F)

# Real theatre facade: native aspect plane, 3D storm sky and searchlights behind it
aspect = INFO["aspect"]
ph, pw = FRAME_H, FRAME_H * aspect
if pw > 18:
    pw, ph = 18.0, 18.0 / aspect
image = bpy.data.images.load(str(BUILD / "facade_rgba.png"))
mat, n, l = new_mat("facade")
out, bsdf, tex = n.new("ShaderNodeOutputMaterial"), n.new("ShaderNodeBsdfPrincipled"), n.new("ShaderNodeTexImage")
tex.image, tex.extension = image, "CLIP"
for socket in ("Base Color", "Emission Color"):
    l.new(tex.outputs["Color"], sock(bsdf, socket))
l.new(tex.outputs["Alpha"], sock(bsdf, "Alpha"))
sock(bsdf, "Emission Strength").default_value = 0.9
sock(bsdf, "Roughness").default_value = 1.0
sock(bsdf, "Specular IOR Level").default_value = 0.0
l.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
facade_span = (FACADE, SIG - 1)
show(wall("facade", pw, ph, 0.0, mat), facade_span)

mat, n, l = new_mat("storm_sky")
out, em = n.new("ShaderNodeOutputMaterial"), n.new("ShaderNodeEmission")
coords, mapping = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeMapping")
noise, ramp = n.new("ShaderNodeTexNoise"), n.new("ShaderNodeValToRGB")
sock(noise, "Scale").default_value = 0.11
sock(noise, "Detail").default_value = 7.0
sock(noise, "Roughness").default_value = 0.62
elements = ramp.color_ramp.elements
elements[0].position, elements[0].color = 0.38, (0.004, 0.006, 0.028, 1)
elements[1].position, elements[1].color = 0.72, (0.30, 0.09, 0.07, 1)
elements.new(0.55).color = (0.025, 0.045, 0.17, 1)
l.new(coords.outputs["Object"], sock(mapping, "Vector"))
l.new(mapping.outputs["Vector"], sock(noise, "Vector"))
l.new(noise.outputs["Fac"], ramp.inputs["Fac"])
l.new(ramp.outputs["Color"], sock(em, "Color"))
l.new(em.outputs["Emission"], out.inputs["Surface"])
for frame, value in ((FACADE, (0, 0, 0)), (SIG - 1, (4.0, 0, 1.0))):
    sock(mapping, "Location").default_value = value
    key(sock(mapping, "Location"), "default_value", frame)
show(wall("sky", 60, 30, 9.0, mat), facade_span)
show(box("facade_haze", (16, 2.5, 7), (0, 5, 0), volume("facade_haze", (0.6, 0.65, 1.0), 0.018)), facade_span)
for index, (x, color) in enumerate(((-6, (0.2, 0.7, 1.0)), (6, (1.0, 0.65, 0.25)))):
    beam = light(f"search_{index}", "SPOT", (x, 5, -5), color, 3500, (x * 0.2, 5, 6), spot=13)
    show(beam, facade_span)
    for frame in range(FACADE, SIG):
        beam.rotation_euler = aim((x, 5, -5), (x * 0.2 + 5 * math.sin((frame - FACADE) / 22 + index * 2), 5, 6))
        key(beam, "rotation_euler", frame)
    show(light(f"front_{index}", "SPOT", (x, -7, -4), color, 500, (x * 0.4, 0, 0), spot=30), facade_span)

# VIKKY finale
signature_gold = metal("signature_gold", (1.0, 0.68, 0.26), 0.19)
sign_obj = text3d("signature", SIGNATURE, SIGNATURE, 0, signature_gold, 0.2, 0.016)
sign_size = 9.0 / width_of(sign_obj)
show(sign_obj, (SIG, F))
for frame in range(SIG, F + 1):
    t = clamp((frame - SIG) / 22, 0, 1)
    yaw = rad(-38) * (1 - back(t)) + rad(2) * math.sin((frame - SIG) / 30)
    pose(sign_obj, frame, (0, 0, -1.4 * (1 - ease_out(t))), (rad(90), 0, yaw), sign_size * (0.9 + 0.1 * ease_out(t)))
halo = torus("halo", 0.004, emit("halo", (1.0, 0.6, 0.2), 2.5), 1.4)
halo.scale = (6.2, 1, 2.7)
show(halo, (SIG, F))

# Camera: cuts, dolly, whips, reference-velocity shake and impact recoil
cam_data = bpy.data.cameras.new("cam")
cam_data.lens, cam_data.sensor_width, cam_data.sensor_fit = 50, 36, "HORIZONTAL"
cam = link("camera", cam_data)
scene.camera = cam
cover = max(18 / pw, FRAME_H / ph)
push = 1 + (min(cover, 1.6) - 1) * 0.5 + 0.05
previous, whip, roll_sign = None, {}, {c: (1 if i % 2 else -1) for i, c in enumerate(CUTS)}
for frame in range(1, F + 1):
    act = next(k for k, (a, b) in ACT.items() if a <= frame <= b)
    a, b = ACT[act]
    starts = [a] + [c for c in CUTS if a < c <= b]
    shot = max(i for i, s in enumerate(starts) if s <= frame)
    end = starts[shot + 1] - 1 if shot + 1 < len(starts) else b
    p = (frame - starts[shot]) / max(1, end - starts[shot])
    q = p * p * (3 - 2 * p)
    if act == "welcome":
        x, z, d, roll = ((-2.6, -0.4, 26, -3), (2.8, 0.5, 25.5, 2.5), (0, 0, 27, 0), (-1.5, 0.9, 26, -1.5))[shot % 4]
        x, d = x * (1 - 0.35 * p), d - 2 * p
    elif act == "hero":
        x, z, d, roll = ((0, 0, 26, 0), (-3.0, -1.1, 25, -2), (3.0, 0.9, 25.5, 2), (0, -0.6, 24.5, 0))[shot % 4]
        d -= 1.5 * p
    elif act == "facade":
        near = 25 / push
        x, z, d, roll = ((0, -0.2, 25 + (near - 25) * q, 0), (-0.8, 0.3, near, 0), (0.8, 0.2, near + (25 - near) * q * 0.5, 0))[shot % 3]
    else:
        x, z, d, roll = 0, 0, 26 - 4 * q, 0
    blur = 0.0
    for cut in CUTS:
        if 0 <= frame - cut < 5:
            w = (1 - (frame - cut) / 5) ** 2
            x, blur = x - roll_sign[cut] * 2.6 * w, max(blur, 0.07 * w)
        elif 0 < cut - frame <= 4:
            w = (1 - (cut - frame - 1) / 4) ** 2
            x, blur = x + roll_sign[cut] * 2.0 * w, max(blur, 0.07 * w)
    shake = 0.012 + 0.06 * BM["velocity"][frame - 1]
    x += shake * (math.sin(frame * 1.7) + 0.6 * math.sin(frame * 3.1 + 1)) / 1.6
    z += shake * (math.sin(frame * 2.3 + 2) + 0.6 * math.sin(frame * 0.9)) / 1.6
    for hit in IMPACTS:
        t = frame - hit
        if 0 <= t < 12:
            amp = (0.6 if hit == H else 0.2) * math.exp(-t / 3.2)
            x += amp * math.sin(t * 2.6 + hit)
            z += amp * math.cos(t * 2.1)
            roll += amp * 2.5 * math.sin(t * 1.9)
    whip[frame] = blur
    target = (x, 0, z) if act == "facade" else (x * 0.15, 0, z * 0.15)
    quat = (Vector(target) - Vector((x, -d, z))).to_track_quat("-Z", "Y") @ Quaternion((0, 0, 1), rad(roll))
    previous = quat.to_euler("XYZ", previous) if previous else quat.to_euler("XYZ")
    cam.location, cam.rotation_euler = (x, -d, z), previous
    cam_data.lens = 50 - (6 * math.exp(-(frame - H) / 4) if frame >= H else 0)
    hold = (frame + 1) in CUTS
    key(cam, "location", frame, hold)
    key(cam, "rotation_euler", frame, hold)
    key(cam_data, "lens", frame, hold)

# Render settings
r = scene.render
r.engine = "CYCLES"
r.resolution_x, r.resolution_y, r.resolution_percentage = WIDTH, HEIGHT, 100
r.fps, r.fps_base = FPS, 1.0
r.image_settings.file_format, r.image_settings.color_mode, r.image_settings.color_depth = "PNG", "RGB", "8"
r.use_motion_blur, r.motion_blur_shutter, r.motion_blur_position = True, 0.5, "START"
r.use_persistent_data, r.use_compositing, r.use_sequencer = True, True, False
c = scene.cycles
c.samples, c.use_adaptive_sampling, c.adaptive_threshold = 48, True, 0.02
c.use_denoising, c.denoiser = True, "OPENIMAGEDENOISE"
c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces = 6, 2, 4, 2
c.transparent_max_bounces, c.volume_bounces = 8, 0
c.volume_step_rate, c.volume_max_steps = 3.0, 96
c.sample_clamp_indirect, c.blur_glossy = 8.0, 0.8
scene.frame_start, scene.frame_end = 1, F
scene.view_settings.view_transform = "AgX"
for look in ("AgX - Medium High Contrast", "Medium High Contrast"):
    try:
        scene.view_settings.look = look
        break
    except TypeError:
        continue

# Native compositor: directional/zoom blur, bloom, anamorphic streaks, dispersion, grade
scene.use_nodes = True
tree = scene.node_tree
tree.nodes.clear()
chain = [tree.nodes.new(k) for k in (
    "CompositorNodeRLayers", "CompositorNodeDBlur", "CompositorNodeGlare", "CompositorNodeGlare",
    "CompositorNodeLensdist", "CompositorNodeColorBalance", "CompositorNodeComposite")]
_, dblur, bloom, streaks, lens, grade, _ = chain
for src, dst in zip(chain, chain[1:]):
    tree.links.new(src.outputs["Image"], sock(dst, "Image"))
defaults = {}


def nparam(node, value, sockets, prop=None, frame=None):
    """Set a compositor parameter, whether this 4.x build exposes it as socket or property."""
    vector = isinstance(value, tuple)
    for name in sockets:
        s = node.inputs.get(name)
        if s is not None and s.enabled and hasattr(s.default_value, "__len__") == vector:
            s.default_value = (*value, 1.0)[:len(s.default_value)] if vector else type(s.default_value)(value)
            if frame:
                key(s, "default_value", frame)
            return
    if prop and hasattr(node, prop):
        setattr(node, prop, value)
        if frame:
            key(node, prop, frame)
        return
    raise RuntimeError(f"{node.bl_idname}: no {sockets}/{prop}; inputs={[i.name for i in node.inputs]}")


def relative(node, delta, sockets, prop, frame):
    """Offset from the node's own default (zoom 0 as property, scale 1 as socket)."""
    if (node.name, prop) not in defaults:
        s = next((node.inputs.get(n) for n in sockets if node.inputs.get(n) is not None), None)
        defaults[(node.name, prop)] = s.default_value if s is not None else getattr(node, prop)
    nparam(node, defaults[(node.name, prop)] + delta, sockets, prop, frame)


bloom.glare_type, streaks.glare_type = "FOG_GLOW", "STREAKS"
bloom.quality, streaks.quality = "MEDIUM", "MEDIUM"
nparam(bloom, 1.6, ("Threshold", "Highlights Threshold"), "threshold")
nparam(bloom, 0.35, ("Strength",))
nparam(streaks, 6.0, ("Threshold", "Highlights Threshold"), "threshold")
nparam(streaks, 0.12, ("Strength",))
nparam(streaks, 2, ("Streaks",), "streaks")
nparam(streaks, 0.0, ("Streaks Angle",), "angle_offset")
nparam(lens, 0.006, ("Dispersion",))
if hasattr(grade, "correction_method"):
    grade.correction_method = "LIFT_GAMMA_GAIN"
nparam(grade, (0.985, 0.997, 1.025), ("Color Lift", "Lift"), "lift")
nparam(grade, (1.06, 1.015, 0.97), ("Color Gain", "Gain"), "gain")
nparam(dblur, 4, ("Samples", "Iterations"), "iterations")

for frame in range(1, F + 1):
    exposure = 0.25 * (BM["luma"][frame - 1] - 0.5)
    if frame < 12:
        exposure -= 1.2 * (1 - frame / 12)
    if frame in (H - 2, H - 1):
        exposure -= 0.9
    for hit in IMPACTS:
        t = frame - hit
        if 0 <= t < 8:
            exposure += (1.5 if hit == H else 0.4) * math.exp(-t / 2.2)
    scene.view_settings.exposure = exposure
    key(scene.view_settings, "exposure", frame)
    zoom = 0.12 * math.exp(-(frame - H) / 3) if H <= frame < H + 12 else 0.0
    relative(dblur, whip[frame], ("Amount", "Translation Amount", "Distance"), "distance", frame)
    relative(dblur, zoom, ("Scale", "Zoom"), "zoom", frame)

bpy.ops.file.pack_all()


def clean_frame(lo, hi):
    for frame in range(lo, hi + 1):
        if all(not -6 < c_ - frame < 6 for c_ in CUTS) and all(not 0 <= frame - i < 12 for i in IMPACTS):
            return frame
    return (lo + hi) // 2


def gate():
    """Pre-render gate: exact strings, packed assets, 4K spec and unclipped titles."""
    groups = {}
    for obj in bpy.data.objects:
        if obj.type == "FONT":
            groups.setdefault(obj.get("devi_group"), []).append(obj)
    assert set(groups) == {WELCOME, HERO, SIGNATURE}, f"Unexpected text groups {set(groups)}"
    for expected, objs in groups.items():
        actual = "".join(o.data.body for o in sorted(objs, key=lambda o: o["devi_order"]))
        assert actual == expected, f"Text mismatch {actual!r} != {expected!r}"
    assert len(groups[HERO]) == 1 and len(groups[SIGNATURE]) == 1
    assert WATERMARK == "mr_vikky_07"
    for img in bpy.data.images:
        if img.source == "FILE":
            assert img.packed_file is not None and img.size[0] > 0, f"Missing texture {img.name}"
    for font in bpy.data.fonts:
        assert font.filepath == "<builtin>" or font.packed_file is not None, f"Unpacked font {font.name}"
    assert (r.resolution_x, r.resolution_y, r.fps) == (3840, 1620, 24)
    checks = {WELCOME: clean_frame(H - 22, H - 11), HERO: clean_frame(H + 14, FACADE - 8),
              SIGNATURE: clean_frame(SIG + 26, F - 6)}
    for group, frame in checks.items():
        scene.frame_set(frame)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        for obj in groups[group]:
            assert not obj.hide_render, f"{obj.name} hidden at frame {frame}"
            shaped = obj.evaluated_get(depsgraph)
            for corner in shaped.bound_box:
                uv = world_to_camera_view(scene, cam, shaped.matrix_world @ Vector(corner))
                assert 0.002 <= uv.x <= 0.998 and 0.002 <= uv.y <= 0.998, \
                    f"{obj.name} clipped at frame {frame}: {uv.x:.3f},{uv.y:.3f}"
    return checks


checked = gate()
scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(BUILD / "devi_70mm_master.blend"))
facade_mid = (FACADE + SIG) // 2
write_json(BUILD / "smoke.json", {"frames": [checked[WELCOME], H + 2, facade_mid, checked[SIGNATURE]],
                                  "title_frames": checked})
print(f"PRE_RENDER_GATE_PASS frames={F} title_frames={checked}")
