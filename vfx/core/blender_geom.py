"""Closed, chamfer-beveled letter solids from glyph polygons. Front faces +Z."""
import bpy, bmesh, math
from mathutils import Vector
from mathutils.geometry import tessellate_polygon

def glyph_object(name, loops, mats, depth=0.42, bevel=0.016, unit=0.001):
    rings = [[Vector((x*unit, y*unit, 0.0)) for x, y in L] for L in loops]
    flat = [p for r in rings for p in r]
    bm = bmesh.new()
    front = [bm.verts.new(p) for p in flat]
    back = [bm.verts.new(p - Vector((0, 0, depth))) for p in flat]
    for t in tessellate_polygon(rings):
        bm.faces.new([front[i] for i in t]); bm.faces.new([back[i] for i in reversed(t)])
    base = 0
    for r in rings:
        for i in range(len(r)):
            a, b = base + i, base + (i + 1) % len(r)
            bm.faces.new([front[a], back[a], back[b], front[b]])
        base += len(r)
    assert all(e.is_manifold for e in bm.edges), f"{name}: mesh not closed"
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(1), verts=bm.verts[:], edges=bm.edges[:])
    bm.normal_update()
    for f in bm.faces:
        f.material_index = 0 if f.normal.z > 0.99 else 1
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    for m in mats:                      # [face silver, dark side wall, bright chamfer]
        me.materials.append(m)
    ob = bpy.data.objects.new(name, me); bpy.context.scene.collection.objects.link(ob)
    mod = ob.modifiers.new("chamfer", "BEVEL")
    mod.width, mod.segments, mod.limit_method = bevel, 1, "ANGLE"
    mod.angle_limit, mod.material = math.radians(30), 2
    mod.loop_slide = False
    mod.use_clamp_overlap = True
    return ob
