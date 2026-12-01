"""Tanimundo Kid -> 2D pixel sprites for the game (character-sheet version).

Builds the model with tanimundo_kid_build.py, poses it for every animation on the sheet
(idle, walk, run, jump, hurt, attack, sleep, dizzy, death, climb (back view), front view),
renders each pose and turns it into 32x32 pixel art:
  - 8x8 supersampling per pixel, part ids from a flat-colour render
  - each part gets a fixed colour ramp from the game palette (PPAL), picked by brightness
  - 1px dark outline outside the silhouette and between overlapping skin parts
The face is left out (the game paints eyes/mouth per expression at the anchors written here).
For the gameplay frames the front arm is a separate layer, so the game can swap it for an
aimed punching arm.

  blender --background --factory-startup --python tanimundo_kid_sprites.py -- tanimundo_kid_build.py out_dir
Writes out_dir/kid_data.js (paste between KID-DATA-BEGIN/END in the game) and a preview PNG.
"""
import bpy, sys, os, json, math
import numpy as np
from mathutils import Vector, Matrix
from bpy_extras.object_utils import world_to_camera_view

args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
BUILD, OUT = args[0], args[1]
os.makedirs(OUT, exist_ok=True)

N, SS = 32, 8            # sprite size, supersampling
R = N * SS
PX = 0.07                # world units per sprite pixel

# ---------------------------------------------------------------- build the model
argv_saved = sys.argv
sys.argv = [sys.argv[0], '--']
exec(compile(open(BUILD, encoding='utf-8').read(), BUILD, 'exec'), {'__name__': '__tk_build__'})
sys.argv = argv_saved

scene = bpy.context.scene
for name in ('DirtBlock', 'MossTop', 'Camera'):
    ob = bpy.data.objects.get(name)
    if ob:
        bpy.data.objects.remove(ob, do_unlink=True)

root = bpy.data.objects['Tanimundo Kid']
root.rotation_mode = 'XYZ'
char = [o for o in bpy.data.collections['Tanimundo Kid'].objects if o.type == 'MESH']
OBJ = {o.name: o for o in char}
for o in char:
    for m in o.modifiers:
        if m.type == 'SOLIDIFY':
            m.show_render = False
FACE_OBJS = {'Eye.L', 'Eye.R', 'EyeShine.L', 'EyeShine.R', 'Mouth'}
ARMF_OBJS = {'Arm.L', 'Hand.L'}

GROUPS = {
    'head':  ['Head', 'Ear.L', 'Ear.R', 'EarInner.L', 'EarInner.R', 'Eye.L', 'Eye.R', 'EyeShine.L', 'EyeShine.R', 'Mouth'],
    'torso': ['Neck', 'Shoulders', 'TankTop', 'Strap.L', 'Strap.R'],
    'hips':  ['Shorts', 'ShortsLeg.L', 'ShortsLeg.R'],
    'armF':  ['Arm.L', 'Hand.L'],      # -X side: nearest the camera in the 3/4 view
    'armB':  ['Arm.R', 'Hand.R'],
    'legF':  ['Leg.L', 'Foot.L'],
    'legB':  ['Leg.R', 'Foot.R'],
}
PIVOTS = {'hipF': (-0.135, 0, 0.36), 'hipB': (0.135, 0, 0.36), 'shF': (-0.35, 0, 0.85), 'shB': (0.35, 0, 0.85),
          'hipC': (0, 0, 0.42), 'headC': (0, 0, 1.42)}
HEAD_RZ = 0.50

cam_data = bpy.data.cameras.new('SpriteCam')
cam_data.type = 'ORTHO'
cam_data.ortho_scale = N * PX
cam = bpy.data.objects.new('SpriteCam', cam_data)
scene.collection.objects.link(cam)
cam.location = (0.0, -10.0, -PX * 1.0 + N * PX / 2)   # ground sits 1px above the bottom (room for outline)
cam.rotation_euler = (math.radians(90), 0, 0)
scene.camera = cam

scene.render.resolution_x = scene.render.resolution_y = R
scene.render.resolution_percentage = 100
scene.render.film_transparent = True
scene.render.image_settings.file_format = 'PNG'
scene.render.image_settings.color_mode = 'RGBA'
try:
    scene.view_settings.view_transform = 'Standard'
except Exception:
    pass

# ---------------------------------------------------------------- rest pose per facing
bpy.context.view_layer.update()
BASE = {o.name: o.matrix_basis.copy() for o in char}
REST = {}

def rest(facing):
    if facing not in REST:
        for o in char:
            o.matrix_basis = BASE[o.name]
        root.rotation_euler = (0, 0, math.radians(facing))
        side_view = facing not in (0, 180)
        for side, tag in ((-1, 'L'), (1, 'R')):
            # sprite cheat: in the 3/4 view the feet point where the kid looks; front/back: a bit outward
            turn = math.radians(45) if side_view else math.radians(side * 12)
            fdir = Vector((math.sin(turn), -math.cos(turn), 0.0))
            foot = OBJ[f'Foot.{tag}']
            foot.rotation_mode = 'XYZ'
            foot.rotation_euler = (0, 0, turn)
            foot.location = Vector((side * 0.135, 0.0, 0.075)) + fdir * (0.09 if side_view else 0.05)
        bpy.context.view_layer.update()
        REST[facing] = ({o.name: o.matrix_basis.copy() for o in char}, {o.name: o.matrix_world.copy() for o in char})
    return REST[facing]

def Rs(c, a):
    """Rotation in the screen plane about c; positive tilts 'up' toward screen-right."""
    return Matrix.Translation(c) @ Matrix.Rotation(math.radians(a), 4, 'Y') @ Matrix.Translation(-c)

def T(x=0.0, z=0.0):
    return Matrix.Translation((x * PX, 0, z * PX))

def apply_pose(P):
    f = P.get('facing', 30)
    basis, rest_w = rest(f)
    root.rotation_euler = (0, 0, math.radians(f))
    for o in char:
        o.matrix_basis = basis[o.name]
    bpy.context.view_layer.update()
    W = root.matrix_world.copy()
    piv = {k: W @ Vector(v) for k, v in PIVOTS.items()}
    upper = T(z=P.get('body', 0)) @ Rs(piv['hipC'], P.get('lean', 0))
    lie = P.get('lie', 0)
    whole = T(*P.get('shift', (0, 0))) @ Rs(Vector((0, 0, 0)), lie)
    mats = {}
    for g, names in GROUPS.items():
        if g == 'legF':
            M = T(z=P.get('liftF', 0)) @ Rs(piv['hipF'], -P.get('legF', 0))
        elif g == 'legB':
            M = T(z=P.get('liftB', 0)) @ Rs(piv['hipB'], -P.get('legB', 0))
        elif g == 'armF':
            # armFdx: sprite cheat — move the near arm toward the front so a reach shows past the body
            M = upper @ T(x=P.get('armFdx', 0)) @ Rs(piv['shF'], -P.get('armF', 0))
        elif g == 'armB':
            M = upper @ Rs(piv['shB'], -P.get('armB', 0))
        elif g == 'head':
            hc = upper @ piv['headC']
            tilt = 0 if P.get('upright') else P.get('headTilt', 0)   # lying: tilt is applied after standing the head up
            M = T(z=P.get('head', 0)) @ Rs(hc, tilt) @ upper
        else:
            M = upper
        if g in ('legF', 'legB') and P.get('legsFollow'):
            M = T(z=P.get('body', 0)) @ M
        M = whole @ M
        if g == 'head' and P.get('upright'):
            hc2 = M @ piv['headC']
            M = T(*P.get('headShift', (0, 0))) @ Rs(hc2, -lie + P.get('headTilt', 0)) @ M
        if g in ('torso', 'hips', 'armF', 'armB') and P.get('breath'):
            M = T(z=P['breath']) @ M
        mats[g] = M
        for n in names:
            OBJ[n].matrix_world = M @ rest_w[n]
    bpy.context.view_layer.update()
    return mats, piv

def bbox(names):
    xs, zs = [], []
    for n in names:
        o = OBJ[n]
        mw = o.matrix_world
        for v in o.data.vertices:
            w = mw @ v.co
            xs.append(w.x)
            zs.append(w.z)
    return min(xs), max(xs), min(zs), max(zs)

def pose(P):
    """Lying poses: rest the body on the ground, rest the head beside it, centre the figure."""
    if not P.get('lie'):
        return apply_pose(P)
    P = dict(P)
    body_names = [n for g in ('torso', 'hips', 'armF', 'armB', 'legF', 'legB') for n in GROUPS[g]]
    head_names = ['Head', 'Ear.L', 'Ear.R']
    apply_pose(P)
    x0, x1, z0, z1 = bbox(body_names)
    P['shift'] = (0, -z0 / PX)
    apply_pose(P)
    _, _, hz0, _ = bbox(['Head'])
    P['headShift'] = (P.get('headShift', (0, 0))[0], -hz0 / PX + 0.2)
    apply_pose(P)
    x0, x1, _, _ = bbox(body_names + head_names)
    P['shift'] = (-(x0 + x1) / 2 / PX, P['shift'][1])
    return apply_pose(P)

# ---------------------------------------------------------------- frames
# name, params, front-arm layer (True = rendered separately so the game can swap it)
A = []
def add(anim, params, layer):
    A.append((anim, params, layer))

for p in (dict(), dict(body=-1, armF=-3, armB=3), dict(body=-1, armF=-6, armB=6), dict(armF=-2, armB=2)):
    add('idle', p, True)
for p in (dict(legF=24, legB=-22, armF=-22, armB=20),
          dict(liftB=1, body=1, armF=-6, armB=6),
          dict(legF=-22, legB=24, armF=22, armB=-20),
          dict(liftF=1, body=1, armF=6, armB=-6)):
    add('walk', p, True)
for p in (dict(legF=40, legB=-36, armF=-50, armB=45, lean=8),
          dict(legF=6, legB=-12, liftB=2, body=1, armF=-12, armB=12, lean=8),
          dict(legF=-36, legB=40, armF=45, armB=-50, lean=8),
          dict(legF=-12, legB=6, liftF=2, body=1, armF=12, armB=-12, lean=8)):
    add('run', p, True)
for p in (dict(body=-2, legF=12, legB=-12, armF=-25, armB=-25),
          dict(legF=-8, legB=28, liftB=2, armF=-35, armB=150),
          dict(legF=28, legB=20, liftF=2, liftB=3, armF=-70, armB=110),
          dict(legF=12, legB=-14, armF=-140, armB=140)):
    add('jump', p, True)
for p in (dict(lean=-14, armF=-120, armB=130, legF=18, legB=-8),
          dict(lean=-18, armF=-140, armB=150, legF=22, legB=-12, body=1),
          dict(lean=-12, armF=-110, armB=120, legF=14, legB=-6),
          dict(lean=-16, armF=-130, armB=140, legF=20, legB=-10, body=1)):
    add('hurt', p, True)
for p in (dict(lean=-6, armB=25, legF=14, legB=-14),
          dict(lean=10, armB=-40, legF=18, legB=-18),
          dict(lean=8, armB=-35, legF=18, legB=-18),
          dict(lean=3, armB=-10, legF=10, legB=-10)):
    add('attack', p, None)          # None = body only; the game draws the aimed punching arm
for p in (dict(lie=90, upright=True, armF=8, armB=-8, legF=4, legB=-4),
          dict(lie=90, upright=True, armF=8, armB=-8, legF=4, legB=-4, breath=1)):
    add('sleep', p, False)
for p in (dict(legF=82, legB=76, legsFollow=True, body=-4, lean=-8, armF=-35, armB=45, headTilt=-8),
          dict(legF=78, legB=82, legsFollow=True, body=-4, lean=-3, armF=-28, armB=38, headTilt=8)):
    add('dizzy', p, False)
add('death', dict(lie=90, upright=True, headTilt=28, armF=165, armB=150, legF=8, legB=-10), False)
for p in (dict(facing=180, armF=165, armB=-130, liftF=2),
          dict(facing=180, armF=130, armB=-165, liftB=2)):
    add('climb', p, False)
add('front', dict(facing=0), False)
# pagtatanim (8 frames): hawak ang buto → abot pasulong → yuko at hulog sa lupa → balik sa tayo
for p in (dict(armF=15, armFdx=3),
          dict(armF=35, armFdx=4, lean=2),
          dict(armF=80, armFdx=6, lean=6),
          dict(armF=50, armFdx=7, lean=14, body=-1),
          dict(armF=25, armFdx=7, lean=22, body=-2, legF=6, legB=-6),
          dict(armF=12, armFdx=5, lean=16, body=-1, legF=4, legB=-4),
          dict(armF=6, armFdx=2, lean=6),
          dict(armF=2)):
    add('plant', p, True)

# ---------------------------------------------------------------- part ids
PARTS = [  # name, objects, colour class, draw priority (higher = in front)
    ('armB',   GROUPS['armB'],                          'skin',   1),
    ('legB',   GROUPS['legB'],                          'skin',   2),
    ('head',   ['Head', 'Neck', 'Shoulders'],           'skin',   5),
    ('ear',    ['Ear.L', 'Ear.R'],                      'skin',   6),
    ('earin',  ['EarInner.L', 'EarInner.R'],            'skind',  7),
    ('top',    ['TankTop', 'Strap.L', 'Strap.R'],       'top',    6),
    ('shorts', ['Shorts', 'ShortsLeg.L', 'ShortsLeg.R'], 'shorts', 6),
    ('legF',   GROUPS['legF'],                          'skin',   8),
    ('armF',   GROUPS['armF'],                          'skin',   9),
]
ID_COLS = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, 0, 1), (0, 1, 1), (1, 0.5, 0), (0.5, 0, 1), (1, 1, 1)]

def emit_mat(name, col):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    em = nt.nodes.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*col, 1.0)
    em.inputs['Strength'].default_value = 1.0
    nt.links.new(em.outputs[0], out.inputs['Surface'])
    return m

ID_MATS = [emit_mat(f'ID_{p[0]}', c) for p, c in zip(PARTS, ID_COLS)]
real_mats = {o.name: o.data.materials[0] for o in char}
part_of = {n: i for i, p in enumerate(PARTS) for n in p[1]}

def use_ids(on):
    for o in char:
        if o.name in part_of:
            o.data.materials[0] = ID_MATS[part_of[o.name]] if on else real_mats[o.name]

def set_visible(names):
    for o in char:
        o.hide_render = o.name not in names

def render(path, ids):
    use_ids(ids)
    try:
        scene.eevee.taa_render_samples = 1 if ids else 32
    except Exception:
        pass
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    use_ids(False)

def load(path):
    img = bpy.data.images.load(path, check_existing=False)
    a = np.array(img.pixels[:], dtype=np.float32).reshape(img.size[1], img.size[0], 4)[::-1]
    bpy.data.images.remove(img)
    return a

def cells(a):
    rest_ = a.shape[2:]
    return a.reshape(N, SS, N, SS, *rest_).swapaxes(1, 2).reshape(N, N, SS * SS, *rest_)

# ---------------------------------------------------------------- pixelate
RAMPS = {'skin': 'hSsk', 'skind': 'sskk', 'top': 'TTtq', 'shorts': 'UUuv'}
PALETTE = {'K': '#2b2135', 'h': '#ffe1c4', 'S': '#f5c49a', 's': '#dea078', 'k': '#b8805a',
           'T': '#f6f8fa', 't': '#c9d0d8', 'q': '#9aa4b1', 'U': '#dde3ea', 'u': '#a7b1bd', 'v': '#7f8a99'}
ref_lum = {}
I_TOP = [i for i, p in enumerate(PARTS) if p[0] == 'top'][0]
I_SH = [i for i, p in enumerate(PARTS) if p[0] == 'shorts'][0]

def pixelate(shaded, ids):
    alpha = shaded[..., 3]
    lum = shaded[..., 0] * 0.299 + shaded[..., 1] * 0.587 + shaded[..., 2] * 0.114
    cols = np.array(ID_COLS, dtype=np.float32)
    pid = ((ids[..., None, :3] - cols[None, None]) ** 2).sum(-1).argmin(-1)
    ca, cp, cl = cells(alpha), cells(pid), cells(lum)
    part = np.full((N, N), -1, int)
    plum = np.zeros((N, N), np.float32)
    for y in range(N):
        for x in range(N):
            a = ca[y, x]
            if a.mean() < 0.45:
                continue
            sel = a > 0.5
            k = int(np.bincount(cp[y, x][sel], minlength=len(PARTS)).argmax())
            part[y, x] = k
            plum[y, x] = cl[y, x][sel & (cp[y, x] == k)].mean()
    if not ref_lum:
        for cls in RAMPS:
            m = np.isin(part, [i for i, p in enumerate(PARTS) if p[2] == cls])
            if m.any():
                ref_lum[cls] = float(np.median(plum[m]))
    grid = [['.'] * N for _ in range(N)]
    for y in range(N):
        for x in range(N):
            k = part[y, x]
            if k < 0:
                continue
            cls = PARTS[k][2]
            f = plum[y, x] / max(1e-4, ref_lum.get(cls, plum[y, x]))
            grid[y][x] = RAMPS[cls][0 if f > 1.07 else 1 if f > 0.9 else 2 if f > 0.74 else 3]
    nb = ((1, 0), (-1, 0), (0, 1), (0, -1))
    lines = []
    for y in range(N):
        for x in range(N):
            a = part[y, x]
            if a < 0:
                continue
            for dx, dy in nb:
                X, Y = x + dx, y + dy
                if not (0 <= X < N and 0 <= Y < N):
                    continue
                b = part[Y, X]
                if b < 0 or b == a:
                    continue
                PA, PB = PARTS[a], PARTS[b]
                if PA[2] == 'skin' and PB[2] == 'skin' and PA[3] < PB[3] and {PA[0], PB[0]} != {'ear', 'earin'}:
                    lines.append((x, y))
                    break
    for x, y in lines:
        grid[y][x] = 'K'
    for y in range(1, N):
        for x in range(N):
            if part[y, x] == I_SH and part[y - 1, x] == I_TOP:
                grid[y][x] = 'u'
    out = [row[:] for row in grid]
    for y in range(N):
        for x in range(N):
            if grid[y][x] != '.':
                continue
            for dx, dy in nb:
                X, Y = x + dx, y + dy
                if 0 <= X < N and 0 <= Y < N and grid[Y][X] != '.':
                    out[y][x] = 'K'
                    break
    return [''.join(r) for r in out]

def rle(rows):
    s = ''.join(rows)
    out, i = [], 0
    while i < len(s):
        j = i
        while j < len(s) and s[j] == s[i]:
            j += 1
        n = j - i
        out.append((str(n) if n > 1 else '') + s[i])
        i = j
    return ''.join(out)

def to_px(co):
    v = world_to_camera_view(scene, cam, co)
    return [round(v.x * N, 2), round((1 - v.y) * N, 2)]

ALL = [o.name for o in char]
frames, anims, previews = [], {}, []
for idx, (anim, P, layer) in enumerate(A):
    mats, piv = pose(P)
    body_vis = set(ALL) - FACE_OBJS - (ARMF_OBJS if layer is not False else set())
    set_visible(body_vis)
    sp, ip = os.path.join(OUT, '_shaded.png'), os.path.join(OUT, '_ids.png')
    render(sp, False)
    render(ip, True)
    body = pixelate(load(sp), load(ip))
    arm = None
    if layer:
        set_visible(ARMF_OBJS)
        render(sp, False)
        render(ip, True)
        arm = pixelate(load(sp), load(ip))
    back = P.get('facing', 30) == 180
    fr = {
        'b': rle(body), 'a': rle(arm) if arm else None,
        'eyes': None if back else [to_px(OBJ['Eye.L'].matrix_world.translation), to_px(OBJ['Eye.R'].matrix_world.translation)],
        'mouth': None if back else to_px(OBJ['Mouth'].matrix_world.translation),
        'head': to_px(OBJ['Head'].matrix_world.translation),
        'sh': to_px(mats['armF'] @ piv['shF']),
        'hand': to_px(OBJ['Hand.L'].matrix_world.translation),
    }
    anims.setdefault(anim, []).append(idx)
    frames.append(fr)
    previews.append((body, arm))
    print('FRAME', idx, anim, 'arm' if arm else '')

with open(os.path.join(OUT, 'kid_data.js'), 'w', encoding='utf-8') as f:
    f.write('// KID-DATA-BEGIN — generated by tanimundo_kid_sprites.py from the Blender model (do not edit by hand)\n')
    f.write('const KID = {\n')
    f.write('  pal: ' + json.dumps(PALETTE) + ',\n')
    f.write('  anims: ' + json.dumps(anims) + ',\n')
    f.write('  frames: [\n')
    for fr in frames:
        f.write('    ' + json.dumps(fr, separators=(',', ':')) + ',\n')
    f.write('  ],\n};\n// KID-DATA-END\n')

# preview: all frames, arm layer on top, 6x
Z, PER = 6, 8
rows_n = (len(previews) + PER - 1) // PER
img = np.zeros((rows_n * N * Z, PER * N * Z, 4), np.float32)
img[..., :3] = (0.55, 0.78, 0.95)
img[..., 3] = 1
def hx(h):
    h = h.lstrip('#')
    return [int(h[j:j + 2], 16) / 255 for j in (0, 2, 4)]
for i, (body, arm) in enumerate(previews):
    ox, oy = (i % PER) * N, (i // PER) * N
    for layer_rows in (body, arm):
        if not layer_rows:
            continue
        for y, row in enumerate(layer_rows):
            for x, ch in enumerate(row):
                if ch in PALETTE:
                    img[(oy + y) * Z:(oy + y + 1) * Z, (ox + x) * Z:(ox + x + 1) * Z, :3] = hx(PALETTE[ch])
pv = bpy.data.images.new('preview', img.shape[1], img.shape[0], alpha=True)
pv.pixels = img[::-1].ravel()
pv.filepath_raw = os.path.join(OUT, 'kid_preview.png')
pv.file_format = 'PNG'
pv.save()
print('DONE', len(frames))
