"""고창의 마블 3D 모델을 Blender로 만들어 models/gochang.glb로 내보냅니다.

실행 (Blender 5.x 또는 pip의 bpy 모듈):
    blender -b -P blender/build_models.py
    # 또는
    python -m venv bl && bl/bin/pip install bpy && bl/bin/python blender/build_models.py

좌표: 게임 기준으로 적습니다. x=가로, y=위, z=바깥쪽(칸의 바깥 가장자리 쪽).
  건물은 가로 1.2, 깊이 0.9 안에 들어가야 합니다. 바닥은 y=0입니다.
재질 이름 "OWN"은 게임에서 땅 주인의 색으로 바뀝니다.
그림자 느낌(AO)은 Cycles로 구워 정점 색(COLOR_0)에 넣습니다.
"""
import bpy, bmesh, math, os, random, sys
from mathutils import Vector, Matrix, noise

HERE = os.path.dirname(os.path.abspath(__file__))
FAST = "--fast" in sys.argv  # AO 굽기를 건너뜀 (모양만 빨리 볼 때)
HQ = "--hq" in sys.argv      # 고급(실사) 모드용 명소 고해상도 모델 → models/gochang_hq.glb
OUT = os.path.join(HERE, "..", "models", "gochang_hq.glb" if HQ else "gochang.glb")
random.seed(7)

# ---------------------------------------------------------------- 기본 도구
def G(x, y, z):
    """게임 좌표 → Blender 좌표 (Blender는 z가 위, -y가 앞)."""
    return Vector((x, -z, y))

def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

MATS = {}
def mat(name, hexcol, rough=0.6, metal=0.0, emit=None, coat=0.0):
    if name in MATS:
        return MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    r, g, bl = ((hexcol >> 16) & 255) / 255, ((hexcol >> 8) & 255) / 255, (hexcol & 255) / 255
    b.inputs["Base Color"].default_value = (srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(bl), 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if coat:
        b.inputs["Coat Weight"].default_value = coat
        b.inputs["Coat Roughness"].default_value = 0.08
    if emit is not None:
        er, eg, eb = ((emit >> 16) & 255) / 255, ((emit >> 8) & 255) / 255, (emit & 255) / 255
        b.inputs["Emission Color"].default_value = (srgb_to_linear(er), srgb_to_linear(eg), srgb_to_linear(eb), 1)
        b.inputs["Emission Strength"].default_value = 1.0
    MATS[name] = m
    return m

class Asset:
    """부품(bmesh 조각)을 모아 재질별로 하나의 메시로 합칩니다."""
    def __init__(self, name):
        self.name = name
        self.bm = bmesh.new()
        self.mats = []
        self.extra = []  # 따로 움직이는 부품 (풍차 날개 등)

    def mi(self, m):
        if m not in self.mats:
            self.mats.append(m)
        return self.mats.index(m)

    def add(self, bm_part, m, smooth=False):
        idx = self.mi(m)
        for f in bm_part.faces:
            f.material_index = idx
            f.smooth = smooth
        tmp = bpy.data.meshes.new("tmp")
        bm_part.to_mesh(tmp)
        bm_part.free()
        self.bm.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)

    def build(self):
        me = bpy.data.meshes.new(self.name + "_mesh")
        self.bm.to_mesh(me)
        self.bm.free()
        for m in self.mats:
            me.materials.append(m)
        ob = bpy.data.objects.new(self.name, me)
        bpy.context.scene.collection.objects.link(ob)
        for ex in self.extra:
            ex.parent = ob
        return ob

def subdivide_long(bm, sizes, step):
    """AO가 정점에 잘 담기도록 큰 면을 평면으로 잘라 고른 격자로 만듦. sizes=(Blender X, Y, Z 길이)."""
    if step <= 0:
        return
    for axis, L in enumerate(sizes):
        n = min(12, int(L / step))
        no = Vector((0, 0, 0)); no[axis] = 1
        for k in range(1, n + 1):
            co = Vector((0, 0, 0)); co[axis] = -L / 2 + k * L / (n + 1)
            bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co, plane_no=no)

def box(w, h, d, x=0, y=0, z=0, bevel=0.0, seg=2, ry=0.0, step=0.14):
    """가로 w, 높이 h, 깊이 d의 상자. (x, y, z)는 상자의 가운데."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector((w, d, h)), verts=bm.verts)
    subdivide_long(bm, (w, d, h), step)
    if bevel > 0:
        bv = min(bevel, min(w, h, d) * 0.45)
        corner = [e for e in bm.edges if e.is_manifold and abs(e.calc_face_angle(0)) > 1.2]
        bmesh.ops.bevel(bm, geom=corner, offset=bv, segments=seg, profile=0.5, affect='EDGES', clamp_overlap=True)
    bmesh.ops.rotate(bm, verts=bm.verts, cent=Vector(), matrix=Matrix.Rotation(-ry, 3, 'Z'))
    bmesh.ops.translate(bm, vec=G(x, y, z), verts=bm.verts)
    return bm

def cyl(rt, rb, h, x=0, y=0, z=0, seg=16, caps=True, bevel=0.0):
    if HQ and seg >= 8:
        seg = min(64, seg * 2)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=caps, cap_tris=False, segments=seg, radius1=rb, radius2=rt, depth=h)
    if bevel > 0:
        rim = [e for e in bm.edges if e.is_manifold and abs(e.calc_face_angle(0)) > 1.2]
        bmesh.ops.bevel(bm, geom=rim, offset=bevel, segments=2, profile=0.5, affect='EDGES', clamp_overlap=True)
    bmesh.ops.translate(bm, vec=G(x, y + h / 2, z), verts=bm.verts)
    return bm

def sphere(r, x=0, y=0, z=0, sub=2, sx=1, sy=1, sz=1, rough_amt=0.0, nscale=3.0, seed=0.0):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=sub + (1 if HQ and sub == 2 else 0), radius=r)
    for v in bm.verts:
        if rough_amt:
            n = noise.noise(v.co * nscale + Vector((seed, seed * 1.7, seed * 2.3)))
            v.co += v.co.normalized() * n * rough_amt * r
        v.co.x *= sx; v.co.y *= sz; v.co.z *= sy
    bmesh.ops.translate(bm, vec=G(x, y, z), verts=bm.verts)
    return bm

def transform(bm, rx=0, ry=0, rz=0, about=(0, 0, 0)):
    """게임 축 기준 회전 (three.js와 같은 방향). x축 → Blender X, y축(위) → Blender Z, z축 → Blender -Y."""
    c = G(*about)
    if rx:
        bmesh.ops.rotate(bm, verts=bm.verts, cent=c, matrix=Matrix.Rotation(rx, 3, 'X'))
    if rz:
        bmesh.ops.rotate(bm, verts=bm.verts, cent=c, matrix=Matrix.Rotation(-rz, 3, 'Y'))
    if ry:
        bmesh.ops.rotate(bm, verts=bm.verts, cent=c, matrix=Matrix.Rotation(ry, 3, 'Z'))
    return bm

# ---------------------------------------------------------------- 한옥 기와지붕
def roof_h(L, D, H, gx, gz, lift, ripples, tile_pitch, tiles=True):
    """지붕 위 한 점의 높이."""
    ridge = max(0.0, (L - D) / 2)
    sx = max(0.0, abs(gx) - ridge) / (D / 2)     # 옆(합각) 방향 거리
    sz = abs(gz) / (D / 2)                        # 앞뒤 방향 거리
    t = max(0.0, 1 - max(sx, sz))                  # 1=용마루, 0=처마
    h = H * (t ** 1.7)                             # 오목하게 처진 곡선
    ex = min(1.0, abs(gx) / (L / 2)); ez = min(1.0, abs(gz) / (D / 2))
    h += lift * (ex ** 3 * ez ** 3) ** 0.5 * 1.6     # 네 귀퉁이가 하늘로 솟음 (추녀)
    h += lift * 0.35 * (max(ex, ez) ** 4) * (1 - t)  # 처마선 전체가 살짝 휨
    if tiles:
        # 기와 골: 물이 흐르는 방향과 수직으로 줄무늬. 고급은 둥근 수키와가 줄지어 솟은 모양
        along = gx if sz >= sx else gz
        w = abs(math.sin(along / tile_pitch * math.pi))
        if HQ:
            w = w ** 0.3
        h += ripples * (w - 0.5) * (0.4 + 0.6 * (1 - t)) * (1.6 if HQ else 1.0)
    return h

def roof_end_tiles(A, L, D, H, x, y, z, lift, tile_pitch, m):
    """처마 끝의 둥근 막새 기와 (고급 모델)."""
    for side in (-1, 1):
        n = int(L / tile_pitch)
        for k in range(n):
            gx = -L / 2 + (k + 0.5) * L / n
            gz = side * D / 2
            h = roof_h(L, D, H, gx, gz * 0.995, lift, 0, tile_pitch, tiles=False)
            d = cyl(tile_pitch * 0.22, tile_pitch * 0.22, 0.01, 0, -0.005, 0, seg=8)
            transform(d, rx=math.pi / 2)
            bmesh.ops.translate(d, vec=G(x + gx, y + h - 0.012, z + gz + side * 0.004), verts=d.verts)
            A.add(d, m)
        n = int(D / tile_pitch)
        for k in range(n):
            gz = -D / 2 + (k + 0.5) * D / n
            gx = side * L / 2
            h = roof_h(L, D, H, gx * 0.995, gz, lift, 0, tile_pitch, tiles=False)
            d = cyl(tile_pitch * 0.22, tile_pitch * 0.22, 0.01, 0, -0.005, 0, seg=8)
            transform(d, rz=math.pi / 2)
            bmesh.ops.translate(d, vec=G(x + gx + side * 0.004, y + h - 0.012, z + gz), verts=d.verts)
            A.add(d, m)

def hanok_roof(L, D, H, x=0, y=0, z=0, lift=0.09, thick=0.035, ripples=0.012, tile_pitch=0.07):
    """우진각 지붕에 처마 끝이 살짝 들리고 기와 골이 있는 지붕.
    L=가로, D=깊이, H=높이, (x, y, z)=처마 아래 가운데."""
    step = 0.012 if HQ else 0.025
    nu, nv = max(24, int(L / step)), max(12, int(D / step))
    bm = bmesh.new()
    grid = []
    for j in range(nv + 1):
        row = []
        for i in range(nu + 1):
            gx = -L / 2 + L * i / nu
            gz = -D / 2 + D * j / nv
            h = roof_h(L, D, H, gx, gz, lift, ripples, tile_pitch)
            row.append(bm.verts.new(G(x + gx, y + h, z + gz)))
        grid.append(row)
    for j in range(nv):
        for i in range(nu):
            bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
    bm.normal_update()
    # 두께
    ret = bmesh.ops.extrude_face_region(bm, geom=bm.faces[:])
    nv_ = [e for e in ret["geom"] if isinstance(e, bmesh.types.BMVert)]
    bmesh.ops.translate(bm, vec=Vector((0, 0, -thick)), verts=nv_)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm

def roof_ridge(A, L, D, H, x, y, z, m_white, m_dark):
    """용마루(꼭대기 줄)와 양 끝 장식."""
    ridge = max(0.0, (L - D) / 2)
    if ridge <= 0.01:
        A.add(sphere(0.03, x, y + H + 0.005, z, sub=1, sy=0.7), m_dark, smooth=True)
        return
    A.add(box(ridge * 2 + 0.06, 0.035, 0.05, x, y + H - 0.004, z, bevel=0.012), m_dark)
    A.add(box(ridge * 2 + 0.04, 0.008, 0.052, x, y + H - 0.02, z), m_white)
    for s in (-1, 1):
        cap = box(0.03, 0.06, 0.05, x + s * (ridge + 0.03), y + H + 0.012, z, bevel=0.012)
        transform(cap, rz=-s * 0.35, about=(x + s * (ridge + 0.03), y + H, z))
        A.add(cap, m_dark)

# ---------------------------------------------------------------- 재질
WHITE = lambda: mat("WHITE", 0xf7f3ec, 0.7)
CREAM = lambda: mat("CREAM", 0xf4e4c8, 0.85)
OWN = lambda: mat("OWN", 0xe04848, 0.45)
GOLD = lambda: mat("GOLD", 0xf2c14e, 0.25, 1.0)
GLASS = lambda: mat("GLASS", 0x6fa8d6, 0.06, 0.4, emit=0x0d2a44)
GLASS_WARM = lambda: mat("GLASS_WARM", 0xffd89a, 0.2, 0.0, emit=0x6b4a12)
WOOD = lambda: mat("WOOD", 0x8a5a3c, 0.7)
DARKWOOD = lambda: mat("DARKWOOD", 0x5b3a26, 0.7)
STONE = lambda: mat("STONE", 0xc9c2b4, 0.9)
STONE_DARK = lambda: mat("STONE_DARK", 0x9a9384, 0.92)
CONCRETE = lambda: mat("CONCRETE", 0xd8dadf, 0.8)
METAL = lambda: mat("METAL", 0xb8c0c8, 0.35, 0.8)
FRAME = lambda: mat("FRAME", 0x5d6b7a, 0.35, 0.7)
LEAF = lambda: mat("LEAF", 0x4f9a3c, 0.8)
LEAF_DARK = lambda: mat("LEAF_DARK", 0x2f6b34, 0.8)
GRASS = lambda: mat("GRASS", 0x6fae4a, 0.95)
ROOF_TILE = lambda: mat("ROOF_TILE", 0x4b5562, 0.55)
PILLAR = lambda: mat("PILLAR", 0x9c2f22, 0.6)
DANCHEONG = lambda: mat("DANCHEONG", 0x2f8f6a, 0.55)
DANCHEONG_B = lambda: mat("DANCHEONG_B", 0x2a5fa8, 0.55)
BRICK = lambda: mat("BRICK", 0xb5532f, 0.85)
WATER = lambda: mat("WATER", 0x3d9fc0, 0.05, 0.2)
RED = lambda: mat("RED", 0xc0392b, 0.55)
HAY = lambda: mat("HAY", 0xe3c06a, 0.95)
REED = lambda: mat("REED", 0x9bb54a, 0.85)
DARK = lambda: mat("DARK", 0x262b33, 0.5)

def window(A, w, h, x, y, z, frame_m=None, glass_m=None, depth=0.02, mull=True):
    """앞(+z)을 보는 창문: 테두리 + 유리 + 십자 창살."""
    frame_m = frame_m or WHITE(); glass_m = glass_m or GLASS()
    A.add(box(w + 0.03, h + 0.03, depth, x, y, z), frame_m)
    A.add(box(w, h, depth, x, y, z + 0.006), glass_m)
    if mull:
        A.add(box(0.012, h, depth, x, y, z + 0.012), frame_m)
        A.add(box(w, 0.012, depth, x, y, z + 0.012), frame_m)
    A.add(box(w + 0.06, 0.02, 0.04, x, y - h / 2 - 0.02, z + 0.01), frame_m)  # 창턱

def bush(A, x, z, r=0.1, m=None, y=0.0):
    A.add(sphere(r, x, y + r * 0.7, z, sub=2, sy=0.8, rough_amt=0.25, nscale=9, seed=x * 7 + z), m or LEAF(), smooth=True)

# ---------------------------------------------------------------- 1단계: 별장
def build_house():
    A = Asset("B_house")
    A.add(box(0.9, 0.06, 0.66, 0, 0.03, 0, bevel=0.02), STONE())
    A.add(box(0.82, 0.46, 0.58, 0, 0.29, 0, bevel=0.012), CREAM())
    # 모서리 기둥(목재)
    for sx in (-1, 1):
        for sz in (-1, 1):
            A.add(box(0.05, 0.46, 0.05, sx * 0.405, 0.29, sz * 0.285, bevel=0.008), WHITE())
    # 박공지붕: 처마가 튀어나오고 두께 있는 지붕판 두 장
    roof_w, roof_d, rise = 1.02, 0.78, 0.3
    half = roof_d / 2
    slope = math.atan2(rise, half)
    plank = math.hypot(half, rise) + 0.02
    for s in (-1, 1):
        p = box(roof_w, 0.045, plank, 0, 0, 0, bevel=0.012, step=0.1)
        transform(p, rx=s * slope)
        bmesh.ops.translate(p, vec=G(0, 0.52 + rise / 2, s * half / 2), verts=p.verts)
        A.add(p, OWN())
    A.add(box(roof_w + 0.02, 0.04, 0.06, 0, 0.52 + rise + 0.01, 0, bevel=0.015), OWN())
    # 박공 벽 (삼각형)
    for sx in (-1, 1):
        bm = bmesh.new()
        vs = [bm.verts.new(G(sx * 0.41, 0.52, -0.29)), bm.verts.new(G(sx * 0.41, 0.52, 0.29)), bm.verts.new(G(sx * 0.41, 0.52 + rise * 0.74, 0))]
        bm.faces.new(vs if sx > 0 else vs[::-1])
        A.add(bm, CREAM())
    # 굴뚝
    A.add(box(0.1, 0.3, 0.1, 0.25, 0.72, -0.12, bevel=0.01), BRICK())
    A.add(box(0.13, 0.03, 0.13, 0.25, 0.88, -0.12, bevel=0.008), STONE())
    # 현관문 + 차양
    A.add(box(0.2, 0.32, 0.03, 0, 0.22, 0.295, bevel=0.006), WHITE())
    A.add(box(0.16, 0.28, 0.03, 0, 0.2, 0.305, bevel=0.004), DARKWOOD())
    A.add(sphere(0.014, 0.05, 0.2, 0.325, sub=1), GOLD(), smooth=True)
    A.add(box(0.3, 0.025, 0.14, 0, 0.4, 0.36, bevel=0.008), OWN())
    A.add(box(0.26, 0.035, 0.12, 0, 0.0175 + 0.06, 0.37, bevel=0.01), STONE())
    for wx in (-0.25, 0.25):
        window(A, 0.15, 0.15, wx, 0.3, 0.3)
        A.add(box(0.05, 0.17, 0.015, wx - 0.11, 0.3, 0.3), OWN())
        A.add(box(0.05, 0.17, 0.015, wx + 0.11, 0.3, 0.3), OWN())
    for wz in (-0.12, 0.12):
        bm = box(0.02, 0.14, 0.14, 0.41, 0.32, wz); A.add(bm, WHITE())
        A.add(box(0.02, 0.11, 0.11, 0.415, 0.32, wz), GLASS())
    # 정원
    for bx, bz, r in ((-0.43, 0.37, 0.09), (0.43, 0.37, 0.1), (-0.47, -0.25, 0.08), (0.36, 0.42, 0.06)):
        bush(A, bx, bz, r)
    return A.build()

# ---------------------------------------------------------------- 2단계: 빌딩
def build_office():
    A = Asset("B_office")
    W, H, D = 0.86, 1.08, 0.66
    A.add(box(W + 0.06, 0.12, D + 0.06, 0, 0.06, 0, bevel=0.015), CONCRETE())
    A.add(box(W - 0.04, H - 0.12, D - 0.04, 0, 0.12 + (H - 0.12) / 2, 0, step=0.1), GLASS())
    # 유리벽 위의 세로/가로 창살 (커튼월)
    cols, rows = 4, 6
    for k in range(cols + 1):
        xx = -W / 2 + W * k / cols
        A.add(box(0.025, H - 0.12, 0.03, xx, 0.12 + (H - 0.12) / 2, D / 2 - 0.01), FRAME())
        A.add(box(0.025, H - 0.12, 0.03, xx, 0.12 + (H - 0.12) / 2, -D / 2 + 0.01), FRAME())
    for k in range(cols + 1):
        zz = -D / 2 + D * k / cols
        for sx in (-1, 1):
            A.add(box(0.03, H - 0.12, 0.025, sx * (W / 2 - 0.01), 0.12 + (H - 0.12) / 2, zz), FRAME())
    for r in range(rows + 1):
        yy = 0.12 + (H - 0.12) * r / rows
        A.add(box(W + 0.01, 0.03, D + 0.01, 0, yy, 0, bevel=0.006), CONCRETE())
    # 지붕
    A.add(box(W + 0.04, 0.06, D + 0.04, 0, H + 0.03, 0, bevel=0.015), OWN())
    A.add(box(0.26, 0.12, 0.2, -0.18, H + 0.12, -0.08, bevel=0.015), METAL())
    A.add(cyl(0.09, 0.09, 0.14, 0.22, H + 0.06, -0.1, seg=20, bevel=0.01), METAL(), smooth=True)
    for k in range(-3, 4):
        A.add(cyl(0.006, 0.006, 0.07, k * 0.12, H + 0.06, D / 2 - 0.01, seg=6), METAL())
    A.add(box(W, 0.012, 0.012, 0, H + 0.13, D / 2 - 0.01), METAL())
    # 입구 차양과 간판
    A.add(box(0.5, 0.035, 0.18, 0, 0.3, D / 2 + 0.07, bevel=0.01), OWN())
    A.add(box(0.3, 0.24, 0.02, 0, 0.24, D / 2 + 0.005), DARK())
    A.add(box(0.46, 0.08, 0.02, 0, H - 0.1, D / 2 + 0.02, bevel=0.01), GOLD())
    for bx in (-0.5, 0.5):
        bush(A, bx, 0.38, 0.08)
    return A.build()

# ---------------------------------------------------------------- 3단계: 호텔
def build_hotel():
    A = Asset("B_hotel")
    # 로비(저층부)
    A.add(box(1.14, 0.06, 0.84, 0, 0.03, 0.02, bevel=0.015), STONE())
    A.add(box(1.08, 0.36, 0.78, 0, 0.24, 0.02, bevel=0.01), WHITE())
    for k in range(-3, 4):
        window(A, 0.12, 0.2, k * 0.145, 0.22, 0.42, frame_m=FRAME(), glass_m=GLASS_WARM(), mull=False)
    A.add(box(1.14, 0.05, 0.84, 0, 0.445, 0.02, bevel=0.012), OWN())
    # 타워
    tx, tz, TW, TD, TH = -0.16, -0.06, 0.66, 0.56, 1.5
    base = 0.47
    A.add(box(TW, TH, TD, tx, base + TH / 2, tz, bevel=0.01, step=0.1), WHITE())
    floors = 9
    for f in range(floors):
        fy = base + 0.09 + f * (TH - 0.12) / floors
        for k in range(4):
            xx = tx - TW / 2 + 0.09 + k * (TW - 0.18) / 3
            A.add(box(0.11, 0.1, 0.02, xx, fy + 0.05, tz + TD / 2 + 0.005), GLASS())
        A.add(box(TW + 0.02, 0.018, 0.07, tx, fy, tz + TD / 2 + 0.03), CONCRETE())  # 발코니 슬래브
        A.add(box(TW + 0.02, 0.035, 0.006, tx, fy + 0.027, tz + TD / 2 + 0.064), GLASS())  # 유리 난간
        for k in range(3):
            zz = tz - TD / 2 + 0.1 + k * (TD - 0.2) / 2
            A.add(box(0.02, 0.1, 0.1, tx + TW / 2 + 0.005, fy + 0.05, zz), GLASS())
    # 주인 색 세로 띠
    for sx in (-1, 1):
        A.add(box(0.04, TH, 0.04, tx + sx * (TW / 2 + 0.005), base + TH / 2, tz + TD / 2 + 0.005), OWN())
    # 왕관 지붕
    top = base + TH
    A.add(box(TW + 0.06, 0.08, TD + 0.06, tx, top + 0.04, tz, bevel=0.015), OWN())
    A.add(box(TW - 0.12, 0.08, TD - 0.12, tx, top + 0.12, tz, bevel=0.015), WHITE())
    A.add(box(TW - 0.24, 0.04, TD - 0.24, tx, top + 0.18, tz, bevel=0.01), GOLD())
    A.add(cyl(0.008, 0.012, 0.26, tx, top + 0.2, tz, seg=6), METAL())
    A.add(sphere(0.025, tx, top + 0.47, tz, sub=2), mat("LAMP", 0xff4040, 0.3, 0, emit=0xff2020), smooth=True)
    # HOTEL 글자
    cu = bpy.data.curves.new("hotel_text", 'FONT')
    cu.body = "HOTEL"; cu.size = 0.11; cu.extrude = 0.01; cu.align_x = 'CENTER'
    to = bpy.data.objects.new("t", cu); bpy.context.scene.collection.objects.link(to)
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(to.evaluated_get(dg))
    bm = bmesh.new(); bm.from_mesh(me)
    bmesh.ops.rotate(bm, verts=bm.verts, cent=Vector(), matrix=Matrix.Rotation(math.pi / 2, 3, 'X'))
    bmesh.ops.translate(bm, vec=G(tx, top - 0.13, tz + TD / 2 + 0.05), verts=bm.verts)
    A.add(bm, GOLD())
    bpy.data.objects.remove(to); bpy.data.curves.remove(cu)
    A.add(box(0.5, 0.14, 0.02, tx, top - 0.1, tz + TD / 2 + 0.03, bevel=0.01), OWN())
    # 입구 캐노피
    A.add(box(0.46, 0.03, 0.26, 0.18, 0.34, 0.52, bevel=0.01), GOLD())
    for px in (0.0, 0.36):
        A.add(cyl(0.012, 0.012, 0.33, px, 0, 0.62, seg=8), GOLD())
    A.add(box(0.36, 0.012, 0.2, 0.18, 0.006, 0.55), RED())  # 레드카펫
    for bx in (-0.5, 0.5):
        bush(A, bx, 0.44, 0.07, LEAF_DARK())
    return A.build()

# ---------------------------------------------------------------- 4단계: 기본 랜드마크 타워
def build_tower():
    A = Asset("L_tower")
    A.add(cyl(0.44, 0.48, 0.12, 0, 0, 0, seg=32, bevel=0.015), STONE(), smooth=True)
    A.add(cyl(0.34, 0.4, 0.4, 0, 0.12, 0, seg=32, bevel=0.012), WHITE(), smooth=True)
    for k in range(12):
        a = k / 12 * math.pi * 2
        A.add(box(0.04, 0.4, 0.03, math.cos(a) * 0.37, 0.32, math.sin(a) * 0.37, ry=-a + math.pi / 2), OWN())
    A.add(cyl(0.42, 0.42, 0.05, 0, 0.52, 0, seg=32, bevel=0.012), GOLD(), smooth=True)
    A.add(cyl(0.22, 0.3, 0.55, 0, 0.57, 0, seg=32), GLASS(), smooth=True)
    for k in range(8):
        a = k / 8 * math.pi * 2
        A.add(box(0.025, 0.55, 0.025, math.cos(a) * 0.26, 0.845, math.sin(a) * 0.26), FRAME())
    A.add(cyl(0.3, 0.3, 0.05, 0, 1.12, 0, seg=32, bevel=0.012), GOLD(), smooth=True)
    A.add(cyl(0.12, 0.2, 0.22, 0, 1.17, 0, seg=32), OWN(), smooth=True)
    A.add(cyl(0.0, 0.12, 0.55, 0, 1.39, 0, seg=24), GOLD(), smooth=True)
    return A.build()

# ---------------------------------------------------------------- 27 고창읍성 (모양성)
def build_eupseong():
    A = Asset("L_eupseong")
    A.add(box(1.16, 0.05, 0.86, 0, 0.025, 0, bevel=0.015), GRASS())
    # 성벽: 돌 하나하나를 쌓음
    def wall(x0, z0, x1, z1, h=0.38, t=0.16):
        length = math.hypot(x1 - x0, z1 - z0)
        ang = math.atan2(z1 - z0, x1 - x0)
        rows = 9 if HQ else 6
        for r in range(rows):
            sh = h / rows
            off = (r % 2) * 0.05
            pos = -length / 2 - off
            while pos < length / 2:
                sw = 0.07 + random.random() * 0.05
                a0 = max(pos, -length / 2); a1 = min(pos + sw, length / 2)
                if a1 - a0 > 0.01:
                    cx = (a0 + a1) / 2
                    px = (x0 + x1) / 2 + math.cos(ang) * cx
                    pz = (z0 + z1) / 2 + math.sin(ang) * cx
                    b = box(a1 - a0 - 0.006, sh - 0.006, t + random.uniform(-0.01, 0.01), px, 0.05 + sh * r + sh / 2, pz,
                            bevel=0.008, seg=1, ry=ang, step=0)
                    A.add(b, STONE() if random.random() > 0.3 else STONE_DARK())
                pos += sw
        # 여장(성가퀴)
        n = int(length / 0.11)
        for k in range(n):
            if k % 2:
                continue
            cx = -length / 2 + (k + 0.5) * length / n
            px = (x0 + x1) / 2 + math.cos(ang) * cx
            pz = (z0 + z1) / 2 + math.sin(ang) * cx
            A.add(box(length / n - 0.01, 0.07, t * 0.7, px, 0.05 + h + 0.035, pz, bevel=0.008, seg=1, ry=ang, step=0), STONE())
    wall(-0.52, -0.34, 0.52, -0.34)
    wall(-0.52, -0.34, -0.52, 0.12)
    wall(0.52, -0.34, 0.52, 0.12)
    wall(-0.52, 0.12, -0.2, 0.2)
    wall(0.52, 0.12, 0.2, 0.2)
    # 성문 (홍예문) 받침
    A.add(box(0.46, 0.42, 0.3, 0, 0.26, 0.24, bevel=0.012, step=0.08), STONE())
    bm = cyl(0.09, 0.09, 0.32, 0, -0.16, 0, seg=20)
    transform(bm, rx=math.pi / 2)
    bmesh.ops.translate(bm, vec=G(0, 0.27, 0.24), verts=bm.verts)
    A.add(bm, DARK())
    A.add(box(0.18, 0.18, 0.32, 0, 0.14, 0.24), DARK())
    # 문루: 기둥, 난간, 단청, 기와지붕 두 층
    y0 = 0.47
    A.add(box(0.5, 0.03, 0.32, 0, y0, 0.24, bevel=0.008), DARKWOOD())
    for px in (-0.2, -0.07, 0.07, 0.2):
        for pz in (0.12, 0.36):
            A.add(cyl(0.017, 0.017, 0.22, px, y0, pz, seg=10), PILLAR(), smooth=True)
    A.add(box(0.5, 0.04, 0.3, 0, y0 + 0.22, 0.24), DANCHEONG())
    A.add(box(0.5, 0.012, 0.31, 0, y0 + 0.2, 0.24), DANCHEONG_B())
    for pz in (0.1, 0.38):
        A.add(box(0.48, 0.05, 0.012, 0, y0 + 0.05, pz), PILLAR())
    A.add(hanok_roof(0.74, 0.5, 0.16, 0, y0 + 0.24, 0.24, lift=0.06), ROOF_TILE(), smooth=True)
    roof_ridge(A, 0.74, 0.5, 0.16, 0, y0 + 0.24, 0.24, WHITE(), ROOF_TILE())
    # 깃발
    A.add(cyl(0.006, 0.006, 0.4, 0.45, 0.43, -0.34, seg=6), WOOD())
    A.add(box(0.12, 0.08, 0.006, 0.51, 0.78, -0.34), mat("FLAG_Y", 0xf1c40f, 0.6))
    for bx, bz in ((-0.4, -0.05), (0.38, 0.0), (-0.2, -0.15)):
        A.add(sphere(0.1, bx, 0.15, bz, sub=2, rough_amt=0.3, nscale=8, seed=bx), LEAF_DARK(), smooth=True)
        A.add(cyl(0.015, 0.02, 0.1, bx, 0.05, bz, seg=6), WOOD())
    if HQ:
        roof_end_tiles(A, 0.74, 0.5, 0.16, 0, y0 + 0.24, 0.24, 0.06, 0.07, ROOF_TILE())
        # 성 안 소나무
        for bx, bz, hh in ((-0.3, -0.2, 0.3), (0.28, -0.22, 0.26), (0.05, -0.18, 0.22)):
            A.add(cyl(0.01, 0.014, hh * 0.5, bx, 0.05, bz, seg=6), mat("BARK", 0x6e4a33, 0.9))
            for k in range(3):
                A.add(cyl(0.0, 0.08 - k * 0.018, 0.1, bx, 0.05 + hh * 0.35 + k * 0.06, bz, seg=10), mat("PINE", 0x2f7d45, 0.85), smooth=True)
        # 성벽 위 깃발 줄
        for k, (fx, fz) in enumerate(((-0.52, -0.1), (0.52, -0.1), (-0.25, -0.34), (0.25, -0.34))):
            A.add(cyl(0.004, 0.004, 0.22, fx, 0.48, fz, seg=6), WOOD())
            A.add(box(0.07, 0.05, 0.004, fx + 0.035, 0.67, fz), mat("FLAG_R", 0xc0392b, 0.6) if k % 2 else mat("FLAG_B", 0x2a5fa8, 0.6))
    return A.build()

# ---------------------------------------------------------------- 26 고인돌
def rock(r, x, y, z, sx=1, sy=1, sz=1, seed=0.0, amt=0.32):
    return sphere(r, x, y, z, sub=3, sx=sx, sy=sy, sz=sz, rough_amt=amt, nscale=2.4, seed=seed)

def slab(w, h, d, x, y, z, seed=0.0, amt=0.18):
    """각진 바위: 모서리를 깎은 상자를 울퉁불퉁하게."""
    bm = box(w, h, d, 0, 0, 0, bevel=min(w, h, d) * 0.25, seg=2, step=min(w, h, d) / 2.5)
    for v in bm.verts:
        n = noise.noise(v.co * 4.0 + Vector((seed, seed * 2, seed * 3)))
        v.co += v.co.normalized() * n * amt * min(w, h, d)
    bmesh.ops.translate(bm, vec=G(x, y, z), verts=bm.verts)
    return bm

def build_dolmen():
    A = Asset("L_dolmen")
    A.add(sphere(0.62, 0, -0.02, 0, sub=3, sx=0.95, sy=0.16, sz=0.72, rough_amt=0.06, nscale=3), GRASS(), smooth=True)
    A.add(slab(0.14, 0.36, 0.3, -0.25, 0.2, 0.02, seed=1.3), STONE_DARK())
    A.add(slab(0.13, 0.34, 0.28, 0.26, 0.19, -0.02, seed=2.1), STONE_DARK())
    cap = slab(0.98, 0.2, 0.7, 0, 0.47, 0, seed=4.2, amt=0.3)
    transform(cap, rz=0.05, ry=0.22, about=(0, 0.47, 0))
    A.add(cap, mat("CAPSTONE", 0x8f8a80, 0.95))
    for k in range(9):
        a = random.random() * math.pi * 2; d = 0.35 + random.random() * 0.15
        A.add(rock(0.035 + random.random() * 0.03, math.cos(a) * d, 0.07, math.sin(a) * d * 0.8, sy=0.6, seed=k), STONE(), smooth=True)
    # 안내 표지판
    A.add(cyl(0.012, 0.012, 0.18, 0.42, 0.04, 0.36, seg=6), WOOD())
    A.add(box(0.2, 0.1, 0.015, 0.42, 0.2, 0.37, bevel=0.005), DARKWOOD())
    A.add(box(0.16, 0.06, 0.006, 0.42, 0.2, 0.38), CREAM())
    for k in range(10):
        a = random.random() * math.pi * 2; d = 0.45 + random.random() * 0.12
        A.add(sphere(0.012, math.cos(a) * d, 0.08, math.sin(a) * d * 0.75, sub=1),
              mat("FLOWER_Y", 0xffe066, 0.6) if k % 2 else mat("FLOWER_W", 0xffffff, 0.6), smooth=True)
    if HQ:
        for k in range(90):  # 풀포기
            a = random.random() * math.pi * 2; d = 0.3 + random.random() * 0.28
            px, pz = math.cos(a) * d, math.sin(a) * d * 0.72
            for j in range(3):
                bl = cyl(0.0, 0.006, 0.05 + random.random() * 0.04, px + random.uniform(-0.01, 0.01), 0.06, pz + random.uniform(-0.01, 0.01), seg=4, caps=False)
                transform(bl, rx=random.uniform(-0.4, 0.4), rz=random.uniform(-0.4, 0.4), about=(px, 0.06, pz))
                A.add(bl, mat("GRASS_TUFT", 0x5e9a3a, 0.9))
        for k in range(14):
            a = random.random() * math.pi * 2; d = 0.4 + random.random() * 0.15
            A.add(rock(0.02 + random.random() * 0.02, math.cos(a) * d, 0.06, math.sin(a) * d * 0.75, sy=0.6, seed=k + 20), STONE(), smooth=True)
        for k in range(16):
            a = random.random() * math.pi * 2; d = 0.42 + random.random() * 0.14
            A.add(sphere(0.011, math.cos(a) * d, 0.09, math.sin(a) * d * 0.72, sub=1),
                  mat("FLOWER_P", 0xd98ad9, 0.6) if k % 2 else mat("FLOWER_Y", 0xffe066, 0.6), smooth=True)
    return A.build()

# ---------------------------------------------------------------- 25 선운사 (대웅전)
def build_seonunsa():
    A = Asset("L_seonunsa")
    A.add(box(1.12, 0.1, 0.8, 0, 0.05, -0.02, bevel=0.012, step=0.1), STONE())
    A.add(box(0.96, 0.06, 0.64, 0, 0.13, -0.04, bevel=0.01), STONE())
    for k in range(3):  # 계단
        A.add(box(0.3, 0.05, 0.05, 0, 0.025 + k * 0.05, 0.38 - k * 0.04, bevel=0.006), STONE())
    y0 = 0.16
    W, D, Hc = 0.8, 0.46, 0.3
    A.add(box(W - 0.04, Hc, D - 0.04, 0, y0 + Hc / 2, -0.04, step=0.1), CREAM())
    # 기둥과 꽃살문
    xs = [-W / 2, -W / 4, 0, W / 4, W / 2]
    for px in xs:
        for pz in (-0.04 - D / 2, -0.04 + D / 2):
            A.add(cyl(0.02, 0.022, Hc, px, y0, pz, seg=12), PILLAR(), smooth=True)
    for k in range(4):
        cx = (xs[k] + xs[k + 1]) / 2
        A.add(box(0.17, 0.24, 0.012, cx, y0 + 0.13, -0.04 + D / 2 - 0.01), DARKWOOD())
        for gx in range(4):
            A.add(box(0.006, 0.22, 0.016, cx - 0.06 + gx * 0.04, y0 + 0.13, -0.04 + D / 2 - 0.004), mat("LATTICE", 0xd9b38c, 0.7))
        for gy in range(5):
            A.add(box(0.16, 0.006, 0.016, cx, y0 + 0.03 + gy * 0.05, -0.04 + D / 2 - 0.004), mat("LATTICE", 0xd9b38c, 0.7))
    # 단청 창방
    A.add(box(W + 0.06, 0.05, D + 0.06, 0, y0 + Hc + 0.025, -0.04), DANCHEONG())
    A.add(box(W + 0.07, 0.015, D + 0.07, 0, y0 + Hc + 0.005, -0.04), DANCHEONG_B())
    A.add(box(W + 0.1, 0.03, D + 0.1, 0, y0 + Hc + 0.06, -0.04), PILLAR())
    # 큰 기와지붕 (처마가 깊게 나옴)
    A.add(hanok_roof(1.24, 0.82, 0.3, 0, y0 + Hc + 0.075, -0.04, lift=0.1, thick=0.04), ROOF_TILE(), smooth=True)

    roof_ridge(A, 1.24, 0.82, 0.3, 0, y0 + Hc + 0.075, -0.04, WHITE(), ROOF_TILE())
    # 현판
    A.add(box(0.2, 0.07, 0.012, 0, y0 + Hc + 0.02, -0.04 + D / 2 + 0.05), DARK())
    A.add(box(0.17, 0.045, 0.006, 0, y0 + Hc + 0.02, -0.04 + D / 2 + 0.057), GOLD())
    # 석등
    A.add(box(0.07, 0.03, 0.07, 0.3, 0.13, 0.32, bevel=0.006), STONE())
    A.add(cyl(0.015, 0.015, 0.1, 0.3, 0.145, 0.32, seg=8), STONE())
    A.add(box(0.07, 0.06, 0.07, 0.3, 0.27, 0.32, bevel=0.008), STONE())
    A.add(box(0.025, 0.03, 0.072, 0.3, 0.27, 0.32), mat("LANTERN", 0xffd27a, 0.4, 0, emit=0xb36b00))
    A.add(cyl(0.0, 0.06, 0.05, 0.3, 0.3, 0.32, seg=4), STONE())
    # 동백나무 (짙은 잎 + 붉은 꽃)
    for bx, bz in ((-0.5, 0.3), (0.52, -0.3), (-0.52, -0.32)):
        A.add(cyl(0.015, 0.02, 0.1, bx, 0.1, bz, seg=6), WOOD())
        A.add(sphere(0.12, bx, 0.28, bz, sub=2, sy=1.1, rough_amt=0.3, nscale=8, seed=bx * 3), LEAF_DARK(), smooth=True)
        for k in range(7):
            a = random.random() * math.pi * 2; e = random.random() * 1.2 - 0.3
            A.add(sphere(0.02, bx + math.cos(a) * math.cos(e) * 0.11, 0.28 + math.sin(e) * 0.12, bz + math.sin(a) * math.cos(e) * 0.11, sub=1),
                  mat("CAMELLIA", 0xd92e3a, 0.5), smooth=True)
    if HQ:
        ry = y0 + Hc + 0.075
        roof_end_tiles(A, 1.24, 0.82, 0.3, 0, ry, -0.04, 0.1, 0.07, ROOF_TILE())
        # 단청 무늬: 창방 앞뒤에 빨강·초록·파랑·노랑 반복
        cols = [0xc0392b, 0x2f8f6a, 0x2a5fa8, 0xf1c40f]
        n = 24
        for side in (-1, 1):
            for k in range(n):
                px = -(W + 0.06) / 2 + (k + 0.5) * (W + 0.06) / n
                A.add(box((W + 0.06) / n * 0.55, 0.024, 0.004, px, y0 + Hc + 0.025, -0.04 + side * ((D + 0.06) / 2 + 0.002)),
                      mat("DC_%d" % (k % 4), cols[k % 4], 0.55))
        # 네 귀퉁이 풍경(작은 종)
        for sx in (-1, 1):
            for sz in (-1, 1):
                cx, cz = sx * 1.24 / 2 * 0.97, -0.04 + sz * 0.82 / 2 * 0.97
                hy = ry + roof_h(1.24, 0.82, 0.3, sx * 0.6, sz * 0.4, 0.1, 0, 0.07, tiles=False)
                A.add(cyl(0.002, 0.002, 0.05, cx, hy - 0.05, cz, seg=4), DARK())
                A.add(cyl(0.006, 0.014, 0.03, cx, hy - 0.08, cz, seg=12), mat("BRONZE", 0x9a7b3c, 0.35, 0.9), smooth=True)
        # 삼층 석탑
        px, pz, py = -0.3, 0.33, 0.1
        A.add(box(0.11, 0.03, 0.11, px, py + 0.015, pz, bevel=0.004), STONE())
        A.add(box(0.09, 0.02, 0.09, px, py + 0.04, pz, bevel=0.003), STONE())
        yy = py + 0.05
        for k, sz_ in enumerate((0.06, 0.05, 0.042)):
            bh = 0.05 - k * 0.008
            A.add(box(sz_, bh, sz_, px, yy + bh / 2, pz, bevel=0.002), STONE())
            yy += bh
            A.add(box(sz_ + 0.05, 0.012, sz_ + 0.05, px, yy + 0.006, pz, bevel=0.004), STONE_DARK())
            A.add(box(sz_ + 0.03, 0.01, sz_ + 0.03, px, yy + 0.017, pz, bevel=0.003), STONE_DARK())
            yy += 0.022
        A.add(cyl(0.004, 0.004, 0.05, px, yy, pz, seg=6), STONE_DARK())
        A.add(sphere(0.01, px, yy + 0.035, pz, sub=1), STONE_DARK(), smooth=True)
        # 기단 돌 줄눈
        for k in range(13):
            A.add(box(0.004, 0.09, 0.004, -0.54 + k * 0.09, 0.05, 0.38 + 0.001), STONE_DARK())
    return A.build()

# ---------------------------------------------------------------- 24 운곡습지
def build_ungok():
    A = Asset("L_ungok")
    A.add(sphere(0.6, 0, -0.02, 0, sub=3, sx=0.98, sy=0.08, sz=0.74, rough_amt=0.05), GRASS(), smooth=True)
    pond = cyl(0.44, 0.44, 0.02, -0.12, 0.03, 0.04, seg=40)
    for v in pond.verts:
        v.co.y *= 0.78
        v.co.x += noise.noise(v.co * 6) * 0.04
    A.add(pond, WATER(), smooth=True)
    # 연잎
    for k in range(6):
        a = random.random() * math.pi * 2; d = random.random() * 0.28
        A.add(cyl(0.045, 0.045, 0.006, -0.12 + math.cos(a) * d, 0.052, 0.04 + math.sin(a) * d * 0.7, seg=14), mat("LOTUS", 0x5cbf4f, 0.5))
    A.add(sphere(0.02, -0.02, 0.07, 0.1, sub=1, sy=0.8), mat("LOTUS_F", 0xff9ec4, 0.5), smooth=True)
    # 갈대
    for k in range(70):
        a = random.random() * math.pi * 2
        d = 0.42 + random.random() * 0.1
        px = -0.12 + math.cos(a) * d; pz = 0.04 + math.sin(a) * d * 0.78
        if abs(px) > 0.56 or abs(pz) > 0.42:
            continue
        h = 0.14 + random.random() * 0.14
        bl = cyl(0.0, 0.007, h, px, 0.02, pz, seg=4, caps=False)
        transform(bl, rx=random.uniform(-0.25, 0.25), rz=random.uniform(-0.25, 0.25), about=(px, 0.02, pz))
        A.add(bl, REED())
        if k % 3 == 0:
            A.add(sphere(0.012, px, 0.02 + h, pz, sub=1, sy=2.2), mat("REED_TOP", 0xc9a86a, 0.8), smooth=True)
    # 나무 데크 길
    path = [(-0.5, 0.3), (-0.2, 0.12), (0.1, 0.06), (0.32, -0.06)]
    for (x0, z0), (x1, z1) in zip(path, path[1:]):
        L = math.hypot(x1 - x0, z1 - z0); ang = math.atan2(z1 - z0, x1 - x0)
        n = int(L / 0.035)
        for k in range(n):
            t = (k + 0.5) / n
            A.add(box(0.03, 0.015, 0.12, x0 + (x1 - x0) * t, 0.075, z0 + (z1 - z0) * t, ry=ang, step=0), WOOD())
        for s in (-1, 1):
            cx, cz = (x0 + x1) / 2 - math.sin(ang) * 0.06 * s, (z0 + z1) / 2 + math.cos(ang) * 0.06 * s
            A.add(box(L, 0.012, 0.012, cx, 0.14, cz, ry=ang, step=0), DARKWOOD())
        for k in range(3):
            t = k / 2
            for s in (-1, 1):
                A.add(box(0.014, 0.08, 0.014, x0 + (x1 - x0) * t - math.sin(ang) * 0.06 * s, 0.1, z0 + (z1 - z0) * t + math.cos(ang) * 0.06 * s, step=0), DARKWOOD())
    # 전망대
    tx, tz = 0.4, -0.2
    for sx in (-1, 1):
        for sz in (-1, 1):
            A.add(box(0.025, 0.36, 0.025, tx + sx * 0.1, 0.21, tz + sz * 0.1, step=0), DARKWOOD())
    A.add(box(0.27, 0.03, 0.27, tx, 0.39, tz, bevel=0.006), WOOD())
    for sx in (-1, 1):
        A.add(box(0.012, 0.07, 0.26, tx + sx * 0.13, 0.44, tz, step=0), DARKWOOD())
        A.add(box(0.26, 0.07, 0.012, tx, 0.44, tz + sx * 0.13, step=0), DARKWOOD())
    A.add(hanok_roof(0.36, 0.36, 0.12, tx, 0.56, tz, lift=0.04, ripples=0.006), mat("THATCH", 0x8d6e4a, 0.9), smooth=True)
    for sx in (-1, 1):
        for sz in (-1, 1):
            A.add(box(0.02, 0.15, 0.02, tx + sx * 0.12, 0.48, tz + sz * 0.12, step=0), DARKWOOD())
    for k in range(4):  # 사다리
        A.add(box(0.07, 0.012, 0.012, tx, 0.07 + k * 0.08, tz + 0.15, step=0), DARKWOOD())
    if HQ:
        for k in range(130):
            a = random.random() * math.pi * 2
            d = 0.38 + random.random() * 0.16
            px = -0.12 + math.cos(a) * d; pz = 0.04 + math.sin(a) * d * 0.78
            if abs(px) > 0.57 or abs(pz) > 0.43:
                continue
            h = 0.1 + random.random() * 0.16
            bl = cyl(0.0, 0.005, h, px, 0.02, pz, seg=4, caps=False)
            transform(bl, rx=random.uniform(-0.3, 0.3), rz=random.uniform(-0.3, 0.3), about=(px, 0.02, pz))
            A.add(bl, REED())
            if k % 4 == 0:
                A.add(sphere(0.01, px, 0.02 + h, pz, sub=1, sy=2.4), mat("REED_TOP", 0xc9a86a, 0.8), smooth=True)
        for k in range(8):
            a = random.random() * math.pi * 2; d = random.random() * 0.3
            lx, lz = -0.12 + math.cos(a) * d, 0.04 + math.sin(a) * d * 0.7
            A.add(cyl(0.03, 0.03, 0.005, lx, 0.051, lz, seg=14), mat("LOTUS", 0x5cbf4f, 0.5))
            if k % 3 == 0:
                for j in range(5):
                    pa = j / 5 * math.pi * 2
                    A.add(sphere(0.011, lx + math.cos(pa) * 0.008, 0.07, lz + math.sin(pa) * 0.008, sub=1, sx=0.6, sy=1.4), mat("LOTUS_F", 0xff9ec4, 0.5), smooth=True)
    # 백로
    hx, hz = -0.3, -0.05
    A.add(sphere(0.045, hx, 0.15, hz, sub=2, sx=1.5, sy=0.9), WHITE(), smooth=True)
    A.add(cyl(0.012, 0.016, 0.09, hx + 0.05, 0.16, hz, seg=8), WHITE(), smooth=True)
    A.add(sphere(0.018, hx + 0.06, 0.26, hz, sub=1), WHITE(), smooth=True)
    bk = cyl(0.0, 0.006, 0.05, hx + 0.08, 0.255, hz, seg=6); transform(bk, rz=-math.pi / 2, about=(hx + 0.08, 0.255, hz)); A.add(bk, mat("BEAK", 0xf0a020, 0.5))
    for s in (-1, 1):
        A.add(cyl(0.004, 0.004, 0.11, hx + s * 0.01, 0.03, hz, seg=4), DARK())
    return A.build()

# ---------------------------------------------------------------- 23 상하농원
def build_sangha():
    A = Asset("L_sangha")
    A.add(box(1.16, 0.04, 0.86, 0, 0.02, 0, bevel=0.012), GRASS())
    # 빨간 헛간 (경사가 두 번 꺾인 지붕)
    bx0, W, D, Hw = -0.16, 0.56, 0.48, 0.34
    A.add(box(W, Hw, D, bx0, 0.04 + Hw / 2, 0, bevel=0.01, step=0.08), RED())
    for k in range(-5, 6):  # 판자 줄
        A.add(box(0.008, Hw, 0.006, bx0 + k * 0.05, 0.04 + Hw / 2, D / 2 + 0.002), mat("RED_D", 0x962d22, 0.7))
    prof = [(-D / 2 - 0.04, 0), (-D / 2 + 0.03, 0.14), (0, 0.22), (D / 2 - 0.03, 0.14), (D / 2 + 0.04, 0)]
    yb = 0.04 + Hw
    for (z0, h0), (z1, h1) in zip(prof, prof[1:]):
        L = math.hypot(z1 - z0, h1 - h0); ang = math.atan2(h1 - h0, z1 - z0)
        p = box(W + 0.08, 0.03, L + 0.01, 0, 0, 0, bevel=0.008)
        transform(p, rx=-ang)
        bmesh.ops.translate(p, vec=G(bx0, yb + (h0 + h1) / 2, (z0 + z1) / 2), verts=p.verts)
        A.add(p, mat("BARN_ROOF", 0xf2efe8, 0.6))
    for sx in (-1, 1):  # 박공 벽
        bm = bmesh.new()
        vs = [bm.verts.new(G(bx0 + sx * W / 2, yb + h, z)) for z, h in [(-D / 2, 0), (-D / 2 + 0.06, 0.13), (0, 0.21), (D / 2 - 0.06, 0.13), (D / 2, 0)]]
        f = bm.faces.new(vs if sx < 0 else vs[::-1])
        A.add(bm, RED())
    # 흰 테두리 X자 문
    dz = D / 2 + 0.008
    A.add(box(0.22, 0.24, 0.012, bx0, 0.16, dz), RED())
    for s in (-1, 1):
        d = box(0.3, 0.02, 0.014, bx0, 0.16, dz + 0.004); transform(d, rz=s * 0.83, about=(bx0, 0.16, dz)); A.add(d, WHITE())
    A.add(box(0.24, 0.26, 0.01, bx0, 0.17, dz - 0.002), WHITE())
    A.add(box(0.2, 0.22, 0.014, bx0, 0.16, dz + 0.001), RED())
    window(A, 0.1, 0.08, bx0, 0.47, D / 2 + 0.01, glass_m=GLASS_WARM())
    # 사일로
    sx_, sz_ = 0.33, -0.14
    A.add(cyl(0.13, 0.13, 0.62, sx_, 0.04, sz_, seg=28), METAL(), smooth=True)
    for k in range(6):
        A.add(cyl(0.134, 0.134, 0.012, sx_, 0.1 + k * 0.1, sz_, seg=28), mat("METAL_D", 0x8d969f, 0.4, 0.8), smooth=True)
    A.add(sphere(0.135, sx_, 0.66, sz_, sub=3, sy=0.7), RED(), smooth=True)
    # 풍차 (날개는 따로 돌아가는 부품)
    wx, wz = 0.47, 0.2
    A.add(cyl(0.02, 0.045, 0.62, wx, 0.04, wz, seg=10), WHITE(), smooth=True)
    A.add(box(0.06, 0.06, 0.1, wx, 0.68, wz, bevel=0.015), RED())
    blades = Asset("blades")
    for k in range(4):
        b = box(0.045, 0.2, 0.01, 0, 0.12, 0, bevel=0.004)
        transform(b, rz=k * math.pi / 2 + 0.3)
        blades.add(b, WHITE())
    blades.add(cyl(0.022, 0.022, 0.03, 0, -0.015, 0, seg=12), DARK())
    bo = blades.build()
    bo.location = G(wx, 0.68, wz + 0.07)
    A.extra.append(bo)
    # 울타리 + 건초
    for k in range(-5, 6):
        A.add(box(0.02, 0.1, 0.02, k * 0.1, 0.09, 0.4, bevel=0.004), WHITE())
    for yy in (0.08, 0.12):
        A.add(box(1.04, 0.012, 0.012, 0, yy, 0.4), WHITE())
    for hx, hz in ((-0.5, 0.3), (-0.42, 0.24)):
        hb = cyl(0.06, 0.06, 0.09, 0, -0.045, 0, seg=18, bevel=0.01); transform(hb, rx=math.pi / 2)
        bmesh.ops.translate(hb, vec=G(hx, 0.1, hz), verts=hb.verts)
        A.add(hb, HAY(), smooth=True)
    # 젖소
    cx, cz = 0.2, 0.25
    A.add(box(0.14, 0.07, 0.07, cx, 0.12, cz, bevel=0.025), WHITE())
    A.add(sphere(0.022, cx + 0.03, 0.15, cz + 0.036, sub=1, sz=0.3), DARK(), smooth=True)
    A.add(sphere(0.02, cx - 0.04, 0.13, cz - 0.036, sub=1, sz=0.3), DARK(), smooth=True)
    A.add(box(0.05, 0.05, 0.05, cx + 0.09, 0.15, cz, bevel=0.018), WHITE())
    A.add(box(0.025, 0.03, 0.045, cx + 0.12, 0.14, cz, bevel=0.01), mat("PINK", 0xf5a3b5, 0.6))
    for lx in (-0.05, 0.05):
        for lz in (-0.025, 0.025):
            A.add(box(0.015, 0.06, 0.015, cx + lx, 0.07, cz + lz, step=0), WHITE())
    if HQ:
        # 양 두 마리 (복슬복슬한 털)
        for qx, qz in ((-0.02, 0.27), (0.05, 0.31)):
            for k in range(9):
                a = k / 9 * math.pi * 2
                A.add(sphere(0.025, qx + math.cos(a) * 0.03, 0.12 + (k % 2) * 0.012, qz + math.sin(a) * 0.016, sub=1), mat("WOOL", 0xf7f2e6, 0.95), smooth=True)
            A.add(sphere(0.03, qx, 0.125, qz, sub=2, sx=1.4), mat("WOOL", 0xf7f2e6, 0.95), smooth=True)
            A.add(sphere(0.017, qx + 0.05, 0.14, qz, sub=1, sx=1.2), DARK(), smooth=True)
            for lx in (-0.025, 0.025):
                for lz in (-0.012, 0.012):
                    A.add(box(0.008, 0.05, 0.008, qx + lx, 0.075, qz + lz, step=0), DARK())
        # 건초 더미 더
        for hx, hz in ((-0.5, 0.12), (-0.44, 0.06), (-0.47, 0.09)):
            hb = cyl(0.05, 0.05, 0.08, 0, -0.04, 0, seg=18, bevel=0.008); transform(hb, rx=math.pi / 2, ry=0.5)
            bmesh.ops.translate(hb, vec=G(hx, 0.09 if hz != 0.09 else 0.18, hz), verts=hb.verts)
            A.add(hb, HAY(), smooth=True)
        # 울타리 앞 꽃밭
        for k in range(26):
            fx = -0.52 + k * 0.04
            A.add(cyl(0.002, 0.002, 0.04, fx, 0.04, 0.43, seg=4), mat("STEM", 0x4f8a30, 0.8))
            A.add(sphere(0.011, fx, 0.085, 0.43, sub=1), [mat("FLOWER_Y", 0xffe066, 0.6), mat("FLOWER_P", 0xd98ad9, 0.6), mat("FLOWER_R", 0xe8505b, 0.6)][k % 3], smooth=True)
    return A.build()

# ---------------------------------------------------------------- 나무
def build_trees():
    out = []
    # 소나무: 층층이 쌓인 잎 덩어리
    A = Asset("T_pine")
    A.add(cyl(0.1, 0.15, 0.9, 0, 0, 0, seg=8), mat("BARK", 0x6e4a33, 0.9), smooth=True)
    for k, (yy, r) in enumerate(((0.85, 0.78), (1.35, 0.6), (1.8, 0.42))):
        c = cyl(0.0, r, 0.85 - k * 0.12, 0, yy, 0, seg=10)
        for v in c.verts:
            v.co += Vector((noise.noise(v.co * 3 + Vector((k, 0, 0))) * 0.08, noise.noise(v.co * 3 + Vector((0, k, 0))) * 0.08, 0))
        A.add(c, mat("PINE", 0x2f7d45, 0.85), smooth=True)
    out.append(A.build())
    # 둥근 활엽수
    for name, col in (("T_round", 0x5aa845), ("T_blossom", 0xffb3c7)):
        A = Asset(name)
        A.add(cyl(0.09, 0.14, 0.9, 0, 0, 0, seg=8), mat("BARK", 0x6e4a33, 0.9), smooth=True)
        for (bx, by, bz, r) in ((0, 1.35, 0, 0.62), (0.32, 1.15, 0.12, 0.42), (-0.3, 1.2, -0.08, 0.45), (0.05, 1.6, -0.2, 0.4)):
            A.add(sphere(r, bx, by, bz, sub=3, rough_amt=0.22, nscale=4, seed=bx * 9 + by), mat("LEAF_" + name, col, 0.8), smooth=True)
        out.append(A.build())
    return out


# ================================================================ 캐릭터와 풍경 소품
def ell(r, x, y, z, sx=1, sy=1, sz=1, sub=3):
    """부드러운 타원체."""
    return sphere(r, x, y, z, sub=sub, sx=sx, sy=sy, sz=sz)

def torus(R, r, x, y, z, seg=28, segr=10, arc=math.pi * 2, tilt=0.0):
    """바닥과 나란한 도넛 (목도리 등). arc로 일부만 만들 수 있음."""
    bm = bmesh.new()
    full = arc >= math.pi * 2 - 1e-6
    nu = seg if full else seg + 1
    rings = []
    for i in range(nu):
        a = arc * i / seg
        ring = []
        for j in range(segr):
            b = math.pi * 2 * j / segr
            px = (R + r * math.cos(b)) * math.cos(a)
            pz = (R + r * math.cos(b)) * math.sin(a)
            py = r * math.sin(b)
            ring.append(bm.verts.new(G(px, py, pz)))
        rings.append(ring)
    for i in range(seg if full else seg):
        a, b_ = rings[i], rings[(i + 1) % nu]
        for j in range(segr):
            bm.faces.new((a[j], a[(j + 1) % segr], b_[(j + 1) % segr], b_[j]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if tilt:
        transform(bm, rx=tilt)
    bmesh.ops.translate(bm, vec=G(x, y, z), verts=bm.verts)
    return bm

def loft(points, radii, seg=16, squash=(1.0, 1.0)):
    """점들을 따라가는 관(꼬리, 몸통). points는 게임 좌표, radii는 각 점의 반지름."""
    bm = bmesh.new()
    pts = [Vector(p) for p in points]
    rings = []
    for i, p in enumerate(pts):
        t = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
        up = Vector((0, 0, 1)) if abs(t.z) < 0.9 else Vector((1, 0, 0))
        n1 = t.cross(up).normalized(); n2 = t.cross(n1).normalized()
        ring = []
        for j in range(seg):
            a = math.pi * 2 * j / seg
            off = n1 * math.cos(a) * radii[i] * squash[0] + n2 * math.sin(a) * radii[i] * squash[1]
            q = p + off
            ring.append(bm.verts.new(G(q.x, q.y, q.z)))
        rings.append(ring)
    for i in range(len(rings) - 1):
        for j in range(seg):
            bm.faces.new((rings[i][j], rings[i][(j + 1) % seg], rings[i + 1][(j + 1) % seg], rings[i + 1][j]))
    for k, ring in ((0, rings[0]), (-1, rings[-1])):
        c = pts[k]
        cv = bm.verts.new(G(c.x, c.y, c.z))
        for j in range(seg):
            bm.faces.new((ring[j], ring[(j + 1) % seg], cv))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return bm

def eyes(A, ex, ey, ez, r=0.045, sy=1.25, look=0.0, iris=0x6b3a1e):
    if HQ:
        # 애니메이션 영화 같은 눈: 흰자, 홍채, 동공, 반짝이 두 개
        for s in (-1, 1):
            A.add(ell(r, s * ex, ey, ez, sx=0.9, sy=sy, sz=0.7), mat("EYE_W", 0xffffff, 0.2, coat=1.0), smooth=True)
            A.add(ell(r * 0.74, s * ex, ey - r * 0.06, ez + r * 0.5, sx=0.9, sy=sy, sz=0.35), mat("IRIS_%06x" % iris, iris, 0.25, coat=1.0), smooth=True)
            A.add(ell(r * 0.42, s * ex, ey - r * 0.06, ez + r * 0.68, sx=0.9, sy=sy, sz=0.3), mat("EYE", 0x15171c, 0.05, coat=1.0), smooth=True)
            A.add(ell(r * 0.2, s * ex + r * 0.25, ey + r * 0.32, ez + r * 0.84, sub=2), mat("EYE_HI", 0xffffff, 0.2, emit=0xffffff), smooth=True)
            A.add(ell(r * 0.09, s * ex - r * 0.2, ey - r * 0.32, ez + r * 0.82, sub=1), mat("EYE_HI", 0xffffff, 0.2, emit=0xffffff), smooth=True)
        return
    for s in (-1, 1):
        A.add(ell(r, s * ex, ey, ez, sx=0.9, sy=sy, sz=0.7), mat("EYE", 0x15171c, 0.05, coat=1.0), smooth=True)
        A.add(ell(r * 0.32, s * ex + r * 0.3, ey + r * 0.45, ez + r * 0.55, sub=2), mat("EYE_HI", 0xffffff, 0.2, emit=0xffffff), smooth=True)

def fuzz(A, c, R, n, L, pick, skip=None, droop=0.35, w=0.008):
    """털: 타원체 표면에 가는 털 가닥을 심어요 (고급 모델). pick(d)는 방향에 따른 재질."""
    cx, cy, cz = c; rx, ry, rz = R
    bm_by_mat = {}
    for k in range(n):
        u = random.uniform(-1, 1); a = random.random() * math.pi * 2; rr = math.sqrt(1 - u * u)
        d = Vector((rr * math.cos(a), u, rr * math.sin(a)))
        if skip and skip(d):
            continue
        p = Vector((cx + d.x * rx * 0.96, cy + d.y * ry * 0.96, cz + d.z * rz * 0.96))
        nrm = Vector((d.x / rx, d.y / ry, d.z / rz)).normalized()
        ln = L * random.uniform(0.7, 1.2)
        tip = p + nrm * ln + Vector((0, -ln * droop, 0))
        t1 = nrm.orthogonal().normalized(); t2 = nrm.cross(t1).normalized()
        m = pick(d)
        bm = bm_by_mat.setdefault(m.name, (bmesh.new(), m))[0]
        base = [bm.verts.new(G(*(p + (t1 * math.cos(q) + t2 * math.sin(q)) * w))) for q in (0, 2.094, 4.189)]
        tv = bm.verts.new(G(*tip))
        for i in range(3):
            bm.faces.new((base[i], base[(i + 1) % 3], tv))
    for bm, m in bm_by_mat.values():
        A.add(bm, m, smooth=True)

def blush(A, x, y, z, r=0.04):
    for s in (-1, 1):
        A.add(ell(r, s * x, y, z, sy=0.6, sz=0.35, sub=2), mat("BLUSH", 0xff8fa3, 0.6), smooth=True)

def scarf(A, y, R, z=0.0):
    A.add(torus(R, 0.045, 0, y, z, seg=28, segr=10), OWN(), smooth=True)
    tail = box(0.08, 0.16, 0.03, 0.07, y - 0.09, z + R + 0.01, bevel=0.012, step=0)
    transform(tail, rz=-0.25, about=(0.07, y, z + R))
    A.add(tail, OWN())

def build_fox():
    A = Asset("K_fox")
    fur = mat("FOX", 0xf08a3a, 0.5, coat=0.5); white = mat("FUR_W", 0xfff7ee, 0.6, coat=0.3)
    dark = mat("FOX_D", 0x4a2a1c, 0.6, coat=0.3)
    for s in (-1, 1):
        A.add(ell(0.075, s * 0.12, 0.045, 0.1, sy=0.6, sz=1.35), dark, smooth=True)
    A.add(ell(0.26, 0, 0.33, 0, sx=0.95, sy=1.12, sz=0.88), fur, smooth=True)
    A.add(ell(0.17, 0, 0.32, 0.13, sy=1.25, sz=0.55), white, smooth=True)
    for s in (-1, 1):
        A.add(ell(0.065, s * 0.15, 0.27, 0.14, sy=1.9), fur, smooth=True)
        A.add(ell(0.06, s * 0.15, 0.13, 0.17, sy=0.8, sz=1.1), dark, smooth=True)
    scarf(A, 0.56, 0.16)
    A.add(ell(0.24, 0, 0.8, 0.02, sx=1.12, sy=0.95), fur, smooth=True)
    for s in (-1, 1):
        A.add(ell(0.08, s * 0.15, 0.7, 0.13, sy=0.65, sz=0.6), white, smooth=True)
    A.add(ell(0.085, 0, 0.73, 0.21, sy=0.7, sz=1.3), white, smooth=True)
    A.add(ell(0.03, 0, 0.75, 0.32, sy=0.8), mat("NOSE", 0x1b1b1f, 0.15, coat=1.0), smooth=True)
    eyes(A, 0.095, 0.84, 0.235, iris=0xc8781e)
    blush(A, 0.16, 0.76, 0.2)
    if HQ:
        for s in (-1, 1):  # 볼털
            for k in range(4):
                t = cyl(0.0, 0.03, 0.09, 0, 0, 0, seg=6)
                transform(t, rz=-s * (1.9 + k * 0.18))
                bmesh.ops.translate(t, vec=G(s * 0.25, 0.72 - k * 0.025, 0.08 - k * 0.02), verts=t.verts)
                A.add(t, white, smooth=True)
            for k in range(3):  # 수염
                wk = cyl(0.002, 0.003, 0.16, 0, 0, 0, seg=4)
                transform(wk, rz=-s * (1.45 + (k - 1) * 0.15))
                bmesh.ops.translate(wk, vec=G(s * 0.05, 0.73 + (k - 1) * 0.015, 0.3), verts=wk.verts)
                A.add(wk, mat("WHISKER", 0x2b2018, 0.5))
    for s in (-1, 1):
        ear = cyl(0.0, 0.085, 0.2, 0, 0, 0, seg=14)
        transform(ear, rz=-s * 0.35)
        bmesh.ops.translate(ear, vec=G(s * 0.13, 0.93, -0.01), verts=ear.verts)
        A.add(ear, fur, smooth=True)
        inner = cyl(0.0, 0.05, 0.13, 0, 0, 0, seg=12)
        transform(inner, rz=-s * 0.35)
        bmesh.ops.translate(inner, vec=G(s * 0.13, 0.95, 0.03), verts=inner.verts)
        A.add(inner, dark, smooth=True)
    tail_pts = [(0, 0.16, -0.18), (0.05, 0.24, -0.32), (0.13, 0.4, -0.4), (0.18, 0.58, -0.38), (0.19, 0.7, -0.32)]
    A.add(loft(tail_pts, [0.06, 0.11, 0.13, 0.11, 0.0], seg=16), fur, smooth=True)
    A.add(ell(0.075, 0.19, 0.69, -0.33, sy=1.1), white, smooth=True)
    return A.build()

def build_dolphin():
    A = Asset("K_dolphin")
    skin = mat("DOLPHIN", 0x5b9bd5, 0.3, coat=1.0); belly = mat("DOLPHIN_B", 0xeef6ff, 0.35, coat=0.8)
    spine = [(0, 0.02, -0.06), (0, 0.18, -0.03), (0, 0.42, 0.0), (0, 0.66, 0.04), (0, 0.86, 0.08), (0, 1.0, 0.1)]
    A.add(loft(spine, [0.05, 0.15, 0.2, 0.19, 0.16, 0.0], seg=20), skin, smooth=True)
    A.add(loft([(0, 0.88, 0.18), (0, 0.86, 0.27), (0, 0.85, 0.34)], [0.075, 0.05, 0.0], seg=14), skin, smooth=True)
    A.add(ell(0.15, 0, 0.5, 0.145, sy=2.3, sz=0.5, sub=4), belly, smooth=True)
    A.add(ell(0.06, 0, 0.82, 0.225, sx=1.2, sy=0.6, sz=0.8, sub=4), belly, smooth=True)
    fin = cyl(0.0, 0.09, 0.2, 0, 0, 0, seg=12)
    for v in fin.verts:
        v.co.x *= 0.3
    transform(fin, rx=-0.7)
    bmesh.ops.translate(fin, vec=G(0, 0.6, -0.16), verts=fin.verts)
    A.add(fin, skin, smooth=True)
    for s in (-1, 1):
        fl = ell(0.12, 0, 0, 0, sx=0.35, sy=0.18, sz=1.0)
        transform(fl, ry=s * 0.5, rz=s * 0.6)
        bmesh.ops.translate(fl, vec=G(s * 0.2, 0.5, 0.04), verts=fl.verts)
        A.add(fl, skin, smooth=True)
        fk = ell(0.13, 0, 0, 0, sx=1.0, sy=0.15, sz=0.55)
        transform(fk, ry=s * 0.4)
        bmesh.ops.translate(fk, vec=G(s * 0.11, 0.03, 0.06), verts=fk.verts)
        A.add(fk, skin, smooth=True)
    eyes(A, 0.115, 0.92, 0.17, r=0.04, iris=0x2f5a8a)
    if HQ:
        A.add(ell(0.02, 0, 1.0, 0.02, sy=0.4, sz=0.6, sub=2), mat("BLOWHOLE", 0x2a4a70, 0.3, coat=1.0), smooth=True)
    blush(A, 0.14, 0.85, 0.16, r=0.035)
    scarf(A, 0.7, 0.17, 0.04)
    A.add(cyl(0.3, 0.34, 0.06, 0, 0, 0, seg=32, bevel=0.02), mat("WAVE", 0xbfe8ff, 0.2, coat=1.0), smooth=True)
    return A.build()

def build_chick():
    A = Asset("K_chick")
    yel = mat("CHICK", 0xffd23f, 0.55, coat=0.4); orange = mat("BEAK", 0xff9a1f, 0.35, coat=0.8)
    for s in (-1, 1):
        for k in (-1, 0, 1):
            A.add(ell(0.035, s * 0.12 + k * 0.035, 0.02, 0.12 + (0.03 if k == 0 else 0.0), sy=0.5, sz=1.6, sub=2), orange, smooth=True)
    A.add(ell(0.31, 0, 0.36, 0, sy=1.02), yel, smooth=True)
    A.add(ell(0.2, 0, 0.32, 0.15, sy=1.1, sz=0.5), mat("CHICK_B", 0xfff1a8, 0.6), smooth=True)
    for s in (-1, 1):
        w = ell(0.13, 0, 0, 0, sx=0.45, sy=1.0, sz=0.75)
        transform(w, rz=s * 0.45)
        bmesh.ops.translate(w, vec=G(s * 0.29, 0.38, -0.01), verts=w.verts)
        A.add(w, yel, smooth=True)
    A.add(ell(0.23, 0, 0.78, 0.02), yel, smooth=True)
    for k, (dx, h) in enumerate(((-0.04, 0.1), (0.0, 0.14), (0.045, 0.09))):
        t = ell(0.03, dx, 1.0 + h / 2, -0.02, sy=2.2, sub=2)
        transform(t, rz=-dx * 6, about=(dx, 1.0, -0.02))
        A.add(t, yel, smooth=True)
    beak = cyl(0.0, 0.055, 0.1, 0, 0, 0, seg=14)
    transform(beak, rx=math.pi / 2)
    bmesh.ops.translate(beak, vec=G(0, 0.74, 0.24), verts=beak.verts)
    A.add(beak, orange, smooth=True)
    eyes(A, 0.09, 0.82, 0.2, r=0.042, iris=0x5a3a1a)
    if HQ:
        # 머리 위 솜털 몇 가닥
        for k in range(5):
            t = ell(0.012, -0.05 + k * 0.025, 1.08, 0.0, sy=3.0, sub=1)
            transform(t, rz=(k - 2) * 0.25, about=(-0.05 + k * 0.025, 1.02, 0.0))
            A.add(t, yel, smooth=True)
    blush(A, 0.15, 0.74, 0.17)
    for s in (-1, 1):  # 나비넥타이
        b = cyl(0.0, 0.06, 0.1, 0, 0, 0, seg=12)
        transform(b, rz=s * math.pi / 2)
        bmesh.ops.translate(b, vec=G(s * 0.05, 0.6, 0.26), verts=b.verts)
        A.add(b, OWN(), smooth=True)
    A.add(ell(0.03, 0, 0.6, 0.27), OWN(), smooth=True)
    return A.build()

def build_frog():
    A = Asset("K_frog")
    gr = mat("FROG", 0x4fb648, 0.4, coat=0.9); pale = mat("FROG_B", 0xd8f0a8, 0.5, coat=0.5)
    for s in (-1, 1):
        A.add(ell(0.13, s * 0.24, 0.1, -0.02, sx=0.85, sy=0.6, sz=1.35), gr, smooth=True)
        for k in (-1, 0, 1):
            A.add(ell(0.03, s * 0.27 + k * 0.045, 0.02, 0.15 + abs(k) * -0.02, sy=0.45, sz=1.5, sub=2), gr, smooth=True)
    A.add(ell(0.3, 0, 0.3, 0, sx=1.08, sy=0.95), gr, smooth=True)
    A.add(ell(0.22, 0, 0.27, 0.14, sy=1.05, sz=0.5), pale, smooth=True)
    for s in (-1, 1):
        A.add(ell(0.06, s * 0.16, 0.2, 0.2, sy=1.6), gr, smooth=True)
    scarf(A, 0.47, 0.2, 0.02)
    A.add(ell(0.26, 0, 0.63, 0.04, sx=1.25, sy=0.72), gr, smooth=True)
    for s in (-1, 1):
        A.add(ell(0.1, s * 0.15, 0.79, 0.06), gr, smooth=True)
        A.add(ell(0.07, s * 0.15, 0.81, 0.12, sz=0.8), mat("EYE_W", 0xffffff, 0.2, coat=1.0), smooth=True)
    eyes(A, 0.15, 0.81, 0.17, r=0.04, sy=1.1, iris=0xb08a1a)
    if HQ:
        spot = mat("FROG_SPOT", 0x2f7d2c, 0.4, coat=0.9)
        for k in range(14):
            a = random.uniform(-2.6, 2.6); u = random.uniform(-0.2, 0.75)
            dx, dy, dz = math.sin(a) * math.sqrt(1 - u * u), u, -math.cos(a) * math.sqrt(1 - u * u)
            if dz > 0.3:
                continue
            A.add(ell(0.035 + random.random() * 0.02, dx * 0.32, 0.3 + dy * 0.285, dz * 0.3, sub=2, sz=0.4), spot, smooth=True)
    blush(A, 0.2, 0.6, 0.2)
    smile = torus(0.11, 0.012, 0, 0, 0, seg=18, segr=6, arc=math.pi)
    transform(smile, rx=math.pi / 2 + 0.35)
    bmesh.ops.translate(smile, vec=G(0, 0.6, 0.25), verts=smile.verts)
    A.add(smile, mat("MOUTH", 0x2b3344, 0.4), smooth=True)
    return A.build()

# ---------------- 원시인 (관절마다 피벗이 있어 게임에서 움직일 수 있음)
def joint(parent, name, at):
    e = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(e)
    e.parent = parent
    e.location = G(*at)
    return e

def attach(empty, asset):
    ob = asset.build()
    ob.parent = empty
    return ob

def build_caveman():
    skin = mat("SKIN_CM", 0xd99a6c, 0.6, coat=0.2); fur = mat("FUR_CM", 0x8a5a32, 0.85)
    spot = mat("FUR_SPOT", 0x4a2c16, 0.85); hair = mat("HAIR_CM", 0x3a2416, 0.8)
    A = Asset("C_caveman")
    A.add(ell(0.2, 0, 0.47, 0, sx=1.05, sy=1.3, sz=0.82), fur, smooth=True)
    A.add(ell(0.075, 0.13, 0.66, 0.0, sy=0.9), skin, smooth=True)  # 드러난 어깨
    for k, (sx_, sy_) in enumerate(((-0.08, 0.5), (0.06, 0.38), (-0.02, 0.3), (0.1, 0.55), (-0.12, 0.4))):
        A.add(ell(0.03, sx_, sy_, 0.15, sx=1.3, sz=0.3, sub=2), spot, smooth=True)
    A.add(torus(0.17, 0.02, 0, 0.32, 0, seg=24, segr=6), mat("ROPE", 0xc8a46a, 0.9), smooth=True)
    root = A.build()
    # 머리
    H = Asset("cm_head_mesh")
    H.add(ell(0.13, 0, 0.1, 0, sy=1.05), skin, smooth=True)
    H.add(ell(0.12, 0, 0.16, -0.03, sx=1.1, sy=0.8), hair, smooth=True)
    for a in range(7):
        ang = a / 7 * math.pi * 1.6 - 0.8
        H.add(ell(0.05, math.sin(ang) * 0.12, 0.2 + math.cos(ang) * 0.03, -0.05 + math.cos(ang) * -0.03, sub=2), hair, smooth=True)
    H.add(ell(0.1, 0, 0.02, 0.07, sx=1.1, sy=0.9, sz=0.7), hair, smooth=True)  # 수염
    H.add(ell(0.11, 0, 0.16, 0.06, sx=1.0, sy=0.25, sz=0.6), hair, smooth=True)  # 눈썹
    H.add(ell(0.03, 0, 0.1, 0.13, sy=0.9), skin, smooth=True)
    eyes(H, 0.045, 0.13, 0.12, r=0.022)
    attach(joint(root, "cm_head", (0, 0.72, 0)), H)
    # 팔
    for s, nm in ((-1, "cm_armL"), (1, "cm_armR")):
        Ar = Asset(nm + "_mesh")
        Ar.add(ell(0.055, 0, -0.14, 0, sy=2.6), skin, smooth=True)
        Ar.add(ell(0.05, 0, -0.3, 0.02), skin, smooth=True)
        if s > 0:  # 몽둥이
            club = loft([(0, -0.3, 0.0), (0, -0.28, 0.16), (0, -0.25, 0.36)], [0.022, 0.04, 0.0], seg=10)
            Ar.add(club, WOOD(), smooth=True)
            Ar.add(ell(0.065, 0, -0.26, 0.3, sy=0.9, sz=1.3), DARKWOOD(), smooth=True)
        attach(joint(root, nm, (s * 0.2, 0.64, 0)), Ar)
    for s, nm in ((-1, "cm_legL"), (1, "cm_legR")):
        Lg = Asset(nm + "_mesh")
        Lg.add(ell(0.06, 0, -0.12, 0, sy=2.1), skin, smooth=True)
        Lg.add(ell(0.07, 0, -0.27, 0.035, sy=0.6, sz=1.5), fur, smooth=True)
        attach(joint(root, nm, (s * 0.09, 0.3, 0)), Lg)
    return root

# ---------------- 인어 (바위에 앉아 손과 꼬리를 흔듦)
def build_mermaid():
    skin = mat("SKIN_MM", 0xf2c4a0, 0.55, coat=0.2)
    tailm = mat("MM_TAIL", 0x19a99a, 0.25, coat=1.0); fin = mat("MM_FIN", 0x7fe3d0, 0.3, coat=0.8)
    hairm = mat("MM_HAIR", 0x7a4a8c, 0.5, coat=0.3); top = mat("MM_TOP", 0xff8fb1, 0.4, coat=0.6)
    A = Asset("P_mermaid")
    A.add(slab(0.95, 0.42, 0.7, 0, 0.21, 0, seed=3.3, amt=0.25), STONE_DARK())
    for k in range(6):
        A.add(sphere(0.025, -0.3 + k * 0.12, 0.08 + (k % 2) * 0.1, 0.33, sub=1), mat("BARNACLE", 0xe8e0d0, 0.8))
    tail = [(0, 0.5, 0.0), (0.15, 0.48, 0.08), (0.33, 0.46, 0.12), (0.5, 0.36, 0.14), (0.58, 0.2, 0.16)]
    A.add(loft(tail, [0.11, 0.105, 0.09, 0.065, 0.035], seg=18), tailm, smooth=True)
    A.add(torus(0.1, 0.018, 0, 0.5, 0, seg=20, segr=6), fin, smooth=True)
    A.add(ell(0.095, 0, 0.66, 0, sy=1.6, sz=0.8), skin, smooth=True)
    A.add(ell(0.1, 0, 0.66, 0.0, sy=0.42, sz=0.85), top, smooth=True)
    A.add(ell(0.105, 0, 0.92, 0.01), skin, smooth=True)
    eyes(A, 0.04, 0.93, 0.1, r=0.026)
    blush(A, 0.065, 0.9, 0.09, r=0.02)
    A.add(ell(0.012, 0, 0.9, 0.11, sy=0.6, sub=1), mat("LIPS", 0xe0607a, 0.4), smooth=True)
    A.add(ell(0.115, 0, 0.97, -0.02, sx=1.05, sy=0.85), hairm, smooth=True)
    for k in range(5):
        x0 = -0.08 + k * 0.04
        strand = loft([(x0, 0.96, -0.06), (x0 * 1.3, 0.82, -0.1), (x0 * 1.1 + 0.02 * math.sin(k), 0.62, -0.1)], [0.04, 0.035, 0.0], seg=10)
        A.add(strand, hairm, smooth=True)
    star = bmesh.new()
    A.add(ell(0.025, 0.08, 1.02, 0.03, sy=0.5, sub=2), mat("STARFISH", 0xffa64d, 0.5), smooth=True)
    star.free()
    A.add(ell(0.035, -0.12, 0.62, 0.05, sy=2.0), skin, smooth=True)  # 왼팔(바위를 짚음)
    root = A.build()
    R = Asset("mm_armR_mesh")
    R.add(ell(0.032, 0, 0.11, 0, sy=2.6), skin, smooth=True)
    R.add(ell(0.035, 0, 0.23, 0), skin, smooth=True)
    attach(joint(root, "mm_armR", (0.1, 0.74, 0)), R)
    F = Asset("mm_fin_mesh")
    for s in (-1, 1):
        f = ell(0.1, 0, 0, 0, sx=1.0, sy=0.16, sz=0.5)
        transform(f, ry=s * 0.55)
        bmesh.ops.translate(f, vec=G(0.05, 0.0, s * 0.06), verts=f.verts)
        F.add(f, fin, smooth=True)
    attach(joint(root, "mm_fin", (0.6, 0.15, 0.16)), F)
    return root

# ---------------- 조개와 불가사리
def build_shells():
    out = []
    A = Asset("P_scallop")
    for k in range(9):
        a = -0.9 + k * 0.225
        rib = ell(0.05, 0, 0, 0, sx=0.35, sy=0.25, sz=1.0)
        bmesh.ops.translate(rib, vec=G(0, 0, 0.05), verts=rib.verts)
        transform(rib, ry=a)
        A.add(rib, mat("SHELL_P", 0xffb6a6, 0.45, coat=0.6), smooth=True)
    A.add(box(0.06, 0.02, 0.03, 0, 0.0, -0.005, bevel=0.008), mat("SHELL_P", 0xffb6a6, 0.45, coat=0.6))
    out.append(A.build())
    A = Asset("P_conch")
    pts, rad = [], []
    for k in range(14):
        t = k / 13
        a = t * math.pi * 4
        r = 0.05 * (1 - t)
        pts.append((math.cos(a) * r, 0.02 + t * 0.12, math.sin(a) * r)); rad.append(0.045 * (1 - t) + 0.004)
    A.add(loft(pts, rad, seg=12), mat("SHELL_C", 0xf6e3c8, 0.4, coat=0.6), smooth=True)
    out.append(A.build())
    A = Asset("P_starfish")
    for k in range(5):
        arm = loft([(0, 0.015, 0), (0.06, 0.015, 0), (0.12, 0.012, 0)], [0.03, 0.022, 0.0], seg=8, squash=(1.0, 0.5))
        transform(arm, ry=k * math.pi * 2 / 5)
        A.add(arm, mat("STARFISH", 0xffa64d, 0.5), smooth=True)
    out.append(A.build())
    return out

# ---------------- 고인돌 공원
def build_park_props():
    out = []
    A = Asset("P_dolmen_table")  # 탁자식
    A.add(slab(0.18, 0.62, 0.5, -0.32, 0.31, 0, seed=7.1), STONE_DARK())
    A.add(slab(0.17, 0.6, 0.48, 0.32, 0.3, 0.02, seed=8.4), STONE_DARK())
    cap = slab(1.2, 0.22, 0.85, 0, 0.72, 0, seed=9.9, amt=0.3)
    transform(cap, rz=0.04, about=(0, 0.72, 0))
    A.add(cap, mat("CAPSTONE", 0x8f8a80, 0.95))
    out.append(A.build())
    A = Asset("P_dolmen_go")  # 바둑판식
    for k, (x, z) in enumerate(((-0.3, -0.2), (0.32, -0.18), (-0.28, 0.22), (0.3, 0.2))):
        A.add(slab(0.16, 0.12, 0.16, x, 0.06, z, seed=k * 1.7), STONE())
    A.add(slab(1.0, 0.3, 0.8, 0, 0.27, 0, seed=12.3, amt=0.28), mat("CAPSTONE", 0x8f8a80, 0.95))
    out.append(A.build())
    A = Asset("P_fire")
    for k in range(9):
        a = k / 9 * math.pi * 2
        A.add(slab(0.09, 0.07, 0.09, math.cos(a) * 0.2, 0.035, math.sin(a) * 0.2, seed=k), STONE())
    for k in range(3):
        lg = cyl(0.03, 0.03, 0.34, 0, -0.17, 0, seg=8)
        transform(lg, rx=math.pi / 2 - 0.2, ry=k * math.pi / 3)
        bmesh.ops.translate(lg, vec=G(0, 0.06, 0), verts=lg.verts)
        A.add(lg, DARKWOOD(), smooth=True)
    root = A.build()
    Fl = Asset("fire_flame_mesh")
    Fl.add(cyl(0.0, 0.11, 0.32, 0, 0, 0, seg=12), mat("FLAME", 0xffa020, 0.5, emit=0xff7a00), smooth=True)
    Fl.add(cyl(0.0, 0.06, 0.2, 0.0, 0.02, 0.03, seg=10), mat("FLAME_IN", 0xfff06a, 0.5, emit=0xffd000), smooth=True)
    attach(joint(root, "fire_flame", (0, 0.06, 0)), Fl)
    out.append(root)
    return out

# ---------------- 습지 소품
def build_wetland_props():
    out = []
    A = Asset("P_reeds")
    for k in range(26):
        a = random.random() * math.pi * 2; d = random.random() * 0.35
        px, pz = math.cos(a) * d, math.sin(a) * d
        h = 0.45 + random.random() * 0.45
        bl = cyl(0.0, 0.012, h, px, 0, pz, seg=4, caps=False)
        transform(bl, rx=random.uniform(-0.2, 0.2), rz=random.uniform(-0.2, 0.2), about=(px, 0, pz))
        A.add(bl, REED())
        if k % 2 == 0:
            A.add(ell(0.02, px, h * 0.95, pz, sy=3.0, sub=1), mat("REED_TOP", 0x8a6a3a, 0.8), smooth=True)
    out.append(A.build())
    A = Asset("P_heron")
    A.add(ell(0.1, 0, 0.42, 0, sx=0.8, sy=0.85, sz=1.5), WHITE(), smooth=True)
    A.add(loft([(0, 0.46, 0.1), (0, 0.6, 0.12), (0, 0.72, 0.08), (0, 0.78, 0.12)], [0.035, 0.03, 0.03, 0.04], seg=10), WHITE(), smooth=True)
    bk = cyl(0.0, 0.02, 0.14, 0, 0, 0, seg=8); transform(bk, rx=math.pi / 2)
    bmesh.ops.translate(bk, vec=G(0, 0.78, 0.2), verts=bk.verts); A.add(bk, mat("BEAK", 0xf0a020, 0.5), smooth=True)
    eyes(A, 0.03, 0.8, 0.14, r=0.012)
    A.add(ell(0.06, 0, 0.44, -0.15, sx=0.6, sy=0.4, sz=1.2), WHITE(), smooth=True)
    for s in (-1, 1):
        A.add(cyl(0.008, 0.008, 0.34, s * 0.03, 0.0, 0, seg=5), DARK())
    out.append(A.build())
    return out

# ---------------------------------------------------------------- AO 굽기와 내보내기
def bake_ao(objs):
    scn = bpy.context.scene
    scn.render.engine = 'CYCLES'
    scn.cycles.device = 'CPU'
    scn.cycles.samples = 64
    if scn.world is None:
        scn.world = bpy.data.worlds.new("World")
    scn.world.light_settings.distance = 0.25
    ground = bpy.data.objects.new("ground", bpy.data.meshes.new("g"))
    bm = bmesh.new(); bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=3); bm.to_mesh(ground.data); bm.free()
    scn.collection.objects.link(ground)
    for o in objs:
        meshes = [o] + [c for c in o.children_recursive if c.type == 'MESH']
        for m in meshes:
            ca = m.data.color_attributes.new("Color", 'BYTE_COLOR', 'CORNER')
            m.data.color_attributes.active_color = ca
            m.data.attributes.default_color_name = ca.name
            m.data.attributes.active_color_name = ca.name
        others = [x for x in scn.objects if x not in meshes and x is not ground]
        for x in others:
            x.hide_render = True
        bpy.ops.object.select_all(action='DESELECT')
        for m in meshes:
            m.select_set(True)
        bpy.context.view_layer.objects.active = o
        if not FAST:
            bpy.ops.object.bake(type='AO', target='VERTEX_COLORS')
        for x in others:
            x.hide_render = False
        # AO를 너무 진하지 않게 살짝 들어 올림
        for m in meshes:
            ca = m.data.color_attributes["Color"]
            for d in ca.data:
                c = d.color
                k = 0.35 + 0.65 * c[0] if not FAST else 1.0
                d.color = (k, k, k, 1.0)
    bpy.data.objects.remove(ground)

def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if HQ:
        objs = [build_eupseong(), build_dolmen(), build_seonunsa(), build_ungok(), build_sangha(),
                build_fox(), build_dolphin(), build_chick(), build_frog()]
    else:
        objs = [build_house(), build_office(), build_hotel(), build_tower(),
                build_eupseong(), build_dolmen(), build_seonunsa(), build_ungok(), build_sangha()]
        objs += build_trees()
        objs += [build_fox(), build_dolphin(), build_chick(), build_frog(), build_caveman(), build_mermaid()]
        objs += build_shells() + build_park_props() + build_wetland_props()
    # 서로 겹쳐 그늘이 지지 않도록 굽는 동안 멀리 떨어뜨려 둠
    for i, o in enumerate(objs):
        o.location.x = i * 6
    bake_ao(objs)
    for o in objs:
        o.location.x = 0
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.export_scene.gltf(filepath=OUT, export_format='GLB', use_selection=True, export_yup=True,
                              export_vertex_color='ACTIVE', export_all_vertex_colors=False,
                              export_apply=True, export_texcoords=False, export_image_format='NONE',
                              export_cameras=False, export_lights=False)
    tris = sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in bpy.data.objects if o.type == 'MESH')
    print("EXPORTED", os.path.abspath(OUT), os.path.getsize(OUT) // 1024, "KB", tris, "tris")

main()
