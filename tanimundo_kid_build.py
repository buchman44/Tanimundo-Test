"""Tanimundo Kid - builds the standard Tanimundo character in Blender.

Inside Blender: Scripting tab > Open this file > Run Script.
  Adds the character (collection "Tanimundo Kid") to the open scene.

Headless (makes a ready .blend with stage, camera, lights and renders):
  blender --background --factory-startup --python tanimundo_kid_build.py -- out.blend render_dir

Colors match the in-game palette (PPAL) of Tanimundo.
The dark outline is a Solidify "inverted hull"; it needs Backface Culling on in the
viewport (this script turns it on), otherwise Solid view shows the character dark.
"""
import bpy, bmesh, math, sys, os
from mathutils import Vector, Quaternion

# ---------------------------------------------------------------- palette
PAL = {
    'skin':   '#f5c49a',  # S
    'skin_d': '#dea078',  # s
    'top':    '#f6f8fa',  # T  tank top
    'shorts': '#dde3ea',  # U
    'eye':    '#1d1a24',  # E
    'mouth':  '#9a4a40',  # M
    'line':   '#2b2135',  # K  outline
    'dirt':   '#8a5a35',
    'dirt_d': '#6b4226',
    'moss':   '#5fb547',
    'sky':    '#9ad8ff',
}

def srgb_to_lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

def hexcol(h, a=1.0):
    h = h.lstrip('#')
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return (srgb_to_lin(r), srgb_to_lin(g), srgb_to_lin(b), a)

# ---------------------------------------------------------------- materials
def _node_tree(idblock):
    try:
        idblock.use_nodes = True
    except Exception:
        pass
    return idblock.node_tree

def _set(node, names, value):
    for n in names:
        if n in node.inputs:
            node.inputs[n].default_value = value
            return

def make_mat(name, hexc, rough=0.6, spec=0.15, emit=0.0):
    m = bpy.data.materials.new(name)
    nt = _node_tree(m)
    nodes = nt.nodes
    out = next((n for n in nodes if n.type == 'OUTPUT_MATERIAL'), None) or nodes.new('ShaderNodeOutputMaterial')
    bsdf = next((n for n in nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if bsdf is None:
        bsdf = nodes.new('ShaderNodeBsdfPrincipled')
        nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    col = hexcol(hexc)
    _set(bsdf, ['Base Color'], col)
    _set(bsdf, ['Roughness'], rough)
    _set(bsdf, ['Specular IOR Level', 'Specular'], spec)
    if emit:
        _set(bsdf, ['Emission Color', 'Emission'], col)
        _set(bsdf, ['Emission Strength'], emit)
    m.diffuse_color = col
    return m

def make_outline_mat(name, hexc):
    """Inverted-hull outline: dark on the far side of the shell, see-through on the near side."""
    m = bpy.data.materials.new(name)
    nt = _node_tree(m)
    nodes = nt.nodes
    for n in list(nodes):
        nodes.remove(n)
    out = nodes.new('ShaderNodeOutputMaterial')
    geo = nodes.new('ShaderNodeNewGeometry')
    em = nodes.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = hexcol(hexc)
    em.inputs['Strength'].default_value = 1.0
    tr = nodes.new('ShaderNodeBsdfTransparent')
    mix = nodes.new('ShaderNodeMixShader')
    nt.links.new(geo.outputs['Backfacing'], mix.inputs[0])
    nt.links.new(em.outputs[0], mix.inputs[1])
    nt.links.new(tr.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs['Surface'])
    m.use_backface_culling = True
    if hasattr(m, 'surface_render_method'):
        m.surface_render_method = 'DITHERED'
    elif hasattr(m, 'blend_method'):
        m.blend_method = 'CLIP'
    if hasattr(m, 'use_transparent_shadow'):
        m.use_transparent_shadow = True
    elif hasattr(m, 'shadow_method'):
        m.shadow_method = 'NONE'
    m.diffuse_color = hexcol(hexc)
    return m

# ---------------------------------------------------------------- scene prep
BACKGROUND = bpy.app.background
CHAR_NAME = 'Tanimundo Kid'

def remove_collection(name):
    col = bpy.data.collections.get(name)
    if not col:
        return
    for ob in list(col.all_objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    bpy.data.collections.remove(col)

if BACKGROUND:
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
remove_collection(CHAR_NAME)
remove_collection('Tanimundo Stage')

scene = bpy.context.scene
COLL = bpy.data.collections.new(CHAR_NAME)
scene.collection.children.link(COLL)

ROOT = bpy.data.objects.new(CHAR_NAME, None)
ROOT.empty_display_type = 'PLAIN_AXES'
ROOT.empty_display_size = 0.5
COLL.objects.link(ROOT)

M = {
    'skin':   make_mat('TK_Skin', PAL['skin'], rough=0.55),
    'skin_d': make_mat('TK_SkinShade', PAL['skin_d'], rough=0.6),
    'top':    make_mat('TK_TankTop', PAL['top'], rough=0.8, spec=0.05),
    'shorts': make_mat('TK_Shorts', PAL['shorts'], rough=0.8, spec=0.05),
    'eye':    make_mat('TK_Eye', PAL['eye'], rough=0.25, spec=0.5),
    'shine':  make_mat('TK_EyeShine', '#ffffff', rough=0.3, emit=1.0),
    'mouth':  make_mat('TK_Mouth', PAL['mouth'], rough=0.6),
}
OUTLINE = make_outline_mat('TK_Outline', PAL['line'])
LINE = 0.012

# ---------------------------------------------------------------- mesh helpers
def mesh_obj(name, bm, coll=None, parent=True):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    (coll or COLL).objects.link(ob)
    if parent:
        ob.parent = ROOT
    return ob

def shade_smooth(ob):
    me = ob.data
    try:
        me.polygons.foreach_set('use_smooth', [True] * len(me.polygons))
        me.update()
    except Exception:
        me.shade_smooth()

def finish(ob, mat, outline=True, subd=1, smooth=True, line=LINE):
    ob.data.materials.append(mat)
    if outline:
        ob.data.materials.append(OUTLINE)
    if smooth:
        shade_smooth(ob)
    if subd:
        s = ob.modifiers.new('Subdivision', 'SUBSURF')
        s.levels = subd
        s.render_levels = subd
    if outline:
        o = ob.modifiers.new('Outline', 'SOLIDIFY')
        o.thickness = line
        o.offset = 1.0
        o.use_flip_normals = True
        o.use_rim = False
        o.material_offset = 1
    return ob

def ellipsoid(name, loc, radii, mat, rot=None, outline=True, seg=32, rings=16, subd=1, line=LINE):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, radius=1.0)
    bmesh.ops.scale(bm, vec=Vector(radii), verts=bm.verts)
    ob = mesh_obj(name, bm)
    ob.location = loc
    if rot is not None:
        ob.rotation_mode = 'QUATERNION'
        ob.rotation_quaternion = rot
    return finish(ob, mat, outline, subd, line=line)

def lathe(name, profile, loc, mat, sx=1.0, sy=1.0, seg=40, outline=True, subd=1):
    """Spin a (radius, z) profile around Z. Profile should start and end at radius 0."""
    bm = bmesh.new()
    vs = [bm.verts.new((r, 0.0, z)) for r, z in profile]
    es = [bm.edges.new((vs[i], vs[i + 1])) for i in range(len(vs) - 1)]
    bmesh.ops.spin(bm, geom=vs + es, cent=(0, 0, 0), axis=(0, 0, 1), dvec=(0, 0, 0),
                   angle=2 * math.pi, steps=seg, use_merge=True, use_duplicate=False)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.scale(bm, vec=(sx, sy, 1.0), verts=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    ob = mesh_obj(name, bm)
    ob.location = loc
    return finish(ob, mat, outline, subd)

def strap(name, loc, ry, rz, half_w, half_t, mat, steps=48):
    """A flat band looping in the YZ plane (a tank-top strap over the shoulder)."""
    bm = bmesh.new()
    rings = []
    for i in range(steps):
        t = 2 * math.pi * i / steps
        c = Vector((0.0, ry * math.cos(t), rz * math.sin(t)))
        n = Vector((0.0, math.cos(t) / ry, math.sin(t) / rz)).normalized()
        side = Vector((1.0, 0.0, 0.0))
        rings.append([bm.verts.new(c + side * (a * half_w) + n * (b * half_t))
                      for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    for i in range(steps):
        a, b = rings[i], rings[(i + 1) % steps]
        for k in range(4):
            bm.faces.new((a[k], a[(k + 1) % 4], b[(k + 1) % 4], b[k]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    ob = mesh_obj(name, bm)
    ob.location = loc
    return finish(ob, mat, True, 1)

# ---------------------------------------------------------------- head
# Proportions follow the user's character sheet: very wide head, chunky arms, big fists and feet.
HEAD_C = Vector((0.0, 0.0, 1.42))
HA, HB, HC = 0.60, 0.52, 0.50          # head radii (x, y, z)

def on_head(x, dz, sink=0.004):
    """Point on the front (-Y) of the head ellipsoid, and a rotation facing outward."""
    k = 1.0 - (x / HA) ** 2 - (dz / HC) ** 2
    y = -HB * math.sqrt(max(0.0, k))
    p = Vector((x, y, dz))
    n = Vector((x / HA ** 2, y / HB ** 2, dz / HC ** 2)).normalized()
    return HEAD_C + p - n * sink, n.to_track_quat('-Y', 'Z')

ellipsoid('Head', HEAD_C, (HA, HB, HC), M['skin'], seg=48, rings=24, line=0.014)
for side in (-1, 1):
    tag = 'R' if side > 0 else 'L'
    ellipsoid(f'Ear.{tag}', (side * 0.585, 0.03, 1.33), (0.07, 0.09, 0.115), M['skin'])
    ellipsoid(f'EarInner.{tag}', (side * 0.635, 0.025, 1.33), (0.02, 0.055, 0.07), M['skin_d'], outline=False)

    # eyes: tall black ovals with a white shine at the upper left
    p, q = on_head(side * 0.2, -0.04)
    ellipsoid(f'Eye.{tag}', p, (0.075, 0.03, 0.13), M['eye'], rot=q, outline=False, seg=24, rings=12)
    shine = p + q @ Vector((-0.024, -0.024, 0.05))
    ellipsoid(f'EyeShine.{tag}', shine, (0.024, 0.012, 0.034), M['shine'], rot=q, outline=False, seg=16, rings=8)

p, q = on_head(0.0, -0.22)
ellipsoid('Mouth', p, (0.065, 0.022, 0.018), M['mouth'], rot=q, outline=False, seg=16, rings=8)

# ---------------------------------------------------------------- body
ellipsoid('Neck', (0, 0, 0.95), (0.12, 0.10, 0.12), M['skin'], outline=False)
ellipsoid('Shoulders', (0, 0, 0.875), (0.30, 0.15, 0.09), M['skin'])

lathe('TankTop', [(0.0, 0.0), (0.335, 0.0), (0.345, 0.04), (0.33, 0.12), (0.305, 0.20),
                  (0.275, 0.26), (0.21, 0.29), (0.0, 0.295)],
      (0, 0, 0.60), M['top'], sy=0.72)
for side in (-1, 1):
    tag = 'R' if side > 0 else 'L'
    strap(f'Strap.{tag}', (side * 0.17, 0.0, 0.86), ry=0.12, rz=0.105, half_w=0.04, half_t=0.012, mat=M['top'])

lathe('Shorts', [(0.0, 0.0), (0.28, 0.0), (0.32, 0.04), (0.325, 0.12), (0.31, 0.19),
                 (0.29, 0.22), (0.0, 0.225)],
      (0, 0, 0.40), M['shorts'], sy=0.75)

ARM_TILT = math.radians(10)
for side in (-1, 1):
    tag = 'R' if side > 0 else 'L'
    ellipsoid(f'ShortsLeg.{tag}', (side * 0.14, 0.0, 0.41), (0.14, 0.13, 0.09), M['shorts'])
    ellipsoid(f'Leg.{tag}', (side * 0.135, 0.0, 0.23), (0.10, 0.10, 0.14), M['skin'])
    ellipsoid(f'Foot.{tag}', (side * 0.14, -0.05, 0.075), (0.12, 0.17, 0.075), M['skin'])

    shoulder = Vector((side * 0.35, 0.0, 0.85))
    d = Vector((side * math.sin(ARM_TILT), 0.0, -math.cos(ARM_TILT)))
    rot = Quaternion((0.0, 1.0, 0.0), -side * ARM_TILT)
    ellipsoid(f'Arm.{tag}', shoulder + d * 0.14, (0.10, 0.10, 0.18), M['skin'], rot=rot)
    ellipsoid(f'Hand.{tag}', shoulder + d * 0.34, (0.13, 0.12, 0.13), M['skin'])

# ---------------------------------------------------------------- stage (headless build only)
def build_stage():
    stage = bpy.data.collections.new('Tanimundo Stage')
    scene.collection.children.link(stage)

    dirt = make_mat('Stage_Dirt', PAL['dirt'], rough=0.9, spec=0.05)
    moss = make_mat('Stage_Moss', PAL['moss'], rough=0.85, spec=0.05)

    def block(name, size, loc, mat):
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=Vector(size), verts=bm.verts)
        ob = mesh_obj(name, bm, coll=stage, parent=False)
        ob.location = loc
        return finish(ob, mat, outline=True, subd=0, smooth=False, line=0.015)

    block('DirtBlock', (1.4, 1.4, 0.6), (0, 0, -0.38), dirt)
    block('MossTop', (1.44, 1.44, 0.1), (0, 0, -0.05), moss)

    # world: sky blue for the camera, neutral light for the model (keeps whites white)
    world = scene.world or bpy.data.worlds.new('World')
    scene.world = world
    wnt = _node_tree(world)
    for n in list(wnt.nodes):
        wnt.nodes.remove(n)
    wout = wnt.nodes.new('ShaderNodeOutputWorld')
    sky = wnt.nodes.new('ShaderNodeBackground')
    sky.inputs['Color'].default_value = hexcol(PAL['sky'])
    sky.inputs['Strength'].default_value = 1.0
    fill = wnt.nodes.new('ShaderNodeBackground')
    fill.inputs['Color'].default_value = hexcol('#fff4e8')
    fill.inputs['Strength'].default_value = 0.75
    lp = wnt.nodes.new('ShaderNodeLightPath')
    mix = wnt.nodes.new('ShaderNodeMixShader')
    wnt.links.new(lp.outputs['Is Camera Ray'], mix.inputs[0])
    wnt.links.new(fill.outputs[0], mix.inputs[1])
    wnt.links.new(sky.outputs[0], mix.inputs[2])
    wnt.links.new(mix.outputs[0], wout.inputs['Surface'])

    def aim(ob, target):
        ob.rotation_mode = 'QUATERNION'
        ob.rotation_quaternion = (Vector(target) - ob.location).to_track_quat('-Z', 'Y')

    sun_data = bpy.data.lights.new('Sun', 'SUN')
    sun_data.energy = 2.6
    sun_data.angle = math.radians(8)
    sun = bpy.data.objects.new('Sun', sun_data)
    stage.objects.link(sun)
    sun.location = (2.5, -3.5, 5.0)
    aim(sun, (0, 0, 0.6))

    rim_data = bpy.data.lights.new('Rim', 'AREA')
    rim_data.energy = 120
    rim_data.size = 2.0
    rim = bpy.data.objects.new('Rim', rim_data)
    stage.objects.link(rim)
    rim.location = (-2.5, 2.5, 2.5)
    aim(rim, (0, 0, 1.0))

    cam_data = bpy.data.cameras.new('Camera')
    cam_data.lens = 50
    cam = bpy.data.objects.new('Camera', cam_data)
    stage.objects.link(cam)
    scene.camera = cam
    return cam, aim

def fix_viewports():
    """The outline shell only looks right with backface culling; without it Solid view shows a dark blob."""
    try:
        scene.display.shading.show_backface_culling = True
    except Exception:
        pass
    for scr in bpy.data.screens:
        for area in scr.areas:
            if area.type != 'VIEW_3D':
                continue
            for sp in area.spaces:
                if sp.type == 'VIEW_3D':
                    sp.shading.show_backface_culling = True

fix_viewports()

def set_engine():
    for e in ('BLENDER_EEVEE', 'BLENDER_EEVEE_NEXT'):
        try:
            scene.render.engine = e
            return e
        except TypeError:
            pass
    scene.render.engine = 'CYCLES'
    return 'CYCLES'

if BACKGROUND:
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    blend_path = argv[0] if len(argv) > 0 else None
    render_dir = argv[1] if len(argv) > 1 else None

    cam, aim = build_stage()
    engine = set_engine()
    try:
        scene.eevee.taa_render_samples = 48
    except Exception:
        pass
    scene.render.resolution_x = 1000
    scene.render.resolution_y = 1000
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    try:
        scene.view_settings.view_transform = 'Standard'
        scene.view_settings.look = 'None'
    except Exception:
        pass

    target = Vector((0.0, 0.0, 0.85))
    shots = [('3-4', target + Vector((0.45, -1.0, 0.2)).normalized() * 4.6),
             ('front', target + Vector((0.0, -1.0, 0.05)).normalized() * 4.6)]
    if render_dir:
        os.makedirs(render_dir, exist_ok=True)
        for tag, pos in shots:
            cam.location = pos
            aim(cam, target)
            scene.render.filepath = os.path.join(render_dir, f'Tanimundo Kid - {tag}.png')
            bpy.ops.render.render(write_still=True)
    cam.location = shots[0][1]
    aim(cam, target)
    print('ENGINE', engine)
    if blend_path:
        bpy.ops.wm.save_as_mainfile(filepath=blend_path, check_existing=False, compress=True)
        print('SAVED', blend_path)
