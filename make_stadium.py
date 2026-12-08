"""
แผนที่ 3 มิติ: อาคารปฏิบัติการด้านวิทยาศาสตร์การกีฬา มจพ. + อาคารรอบ ๆ  → stadium_kmutnb.glb

ข้อมูลจริงที่ใช้ (จาก OpenStreetMap ในโฟลเดอร์ data/ — ดาวน์โหลดใหม่ได้ด้วย fetch_osm.py)
  - รูปทรงผัง (footprint) ของทุกอาคาร, ชื่อไทย/อังกฤษ, จำนวนชั้น (ถ้ามีใน OSM)
  - ตำแหน่งและทิศของสนามฟุตบอลบนหลังคา, ลู่วิ่ง (กว้าง 5.4 ม.), ถนน, คลอง
ส่วนที่ OSM ไม่มี (ความสูงบางอาคาร, รายละเอียดตัวสนาม) ประมาณจากรูปถ่าย และระบุไว้ใน metadata

สเปก: หน่วยเมตร, Y-up, -Z = ทิศเหนือ, +X = ทิศตะวันออก, ทุก node มีชื่อ
       ข้อมูลอาคารเก็บใน node "extras" (three.js อ่านเป็น object.userData) → ใช้ทำแผนที่กดดูรายละเอียด

วิธีใช้:  python make_stadium.py
ข้อมูลแผนที่ © OpenStreetMap contributors (ODbL)
"""
import json
import math
import os
import random
import re
import struct

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")

STADIUM_WAY, PITCH_WAY, TRACK_WAY = 1338567120, 1337961438, 1337961439
RADIUS = 230.0          # รัศมี (ม.) ที่จะดึงอาคารรอบ ๆ มาแสดง
GROUND_HALF = 270.0     # ขนาดพื้น (ครึ่งหนึ่งของด้าน)
FLOOR_H = 3.5

# ---- ตัวสนาม (ประมาณจากรูปถ่าย) ----
# ชั้นเดียว: ใต้สนามเป็นลานจอดรถ + ฟิตเนส, ดาดฟ้าเป็นสนาม มีผนังกระจกรอบสนามก่อนถึงหลังคาโครงเหล็ก
H_PARKING, H_SLAB, H_SCREEN, H_CURB = 4.5, 1.5, 4.0, 0.5
LANES, TRACK_WIDTH_OSM = 5, 5.4
CANOPY_REACH, CANOPY_RISE = (7.0, 11.0), (10.0, 13.0)   # (ทั่วไป, ฝั่งอัฒจันทร์)
LIGHT_H = 24.0

Y_SLAB_BOTTOM = H_PARKING
Y_DECK = H_PARKING + H_SLAB
Y_SCREEN_TOP = Y_DECK + H_SCREEN
Y_TRACK, Y_GRASS, Y_LINE = Y_DECK + 0.02, Y_DECK + 0.04, Y_DECK + 0.05

# ---- ความสูงอาคารที่ OSM ไม่มีจำนวนชั้น: ประมาณจากรูปถ่าย/แผนที่มหาลัย ----
LEVEL_ESTIMATES = {
    986219918: 10,   # วิทยาลัยนานาชาติ (เห็นใน Street View ข้างสนาม)
    986219919: 8,    # อาคาร 88
    986219920: 10,   # อาคาร 86
    985826916: 12,   # หอพักนักศึกษาชาย
    985826917: 12,   # หอพักนักศึกษาหญิง
    985826915: 5,    # โรงเรียนเตรียมวิศวกรรมศาสตร์ไทย-เยอรมัน
    986168002: 6,    # คณะพัฒนาธุรกิจและอุตสาหกรรม
    986219917: 2,    # โรงอาหาร
    1561314830: 3,   # Document Storage Building
}
DEFAULT_LEVELS = {"university": 4, "dormitory": 8, "school": 4, "commercial": 3, "industrial": 2,
                  "house": 2, "carport": 1, "temple": 1, "yes": 2}
TYPE_TH = {"university": "อาคารมหาวิทยาลัย", "dormitory": "หอพักนักศึกษา", "school": "โรงเรียน",
           "commercial": "อาคารพาณิชย์", "industrial": "อาคารอุตสาหกรรม", "house": "บ้านพักอาศัย",
           "carport": "โรงจอดรถ", "temple": "ศาสนสถาน", "yes": "อาคาร"}

# หมายเหตุ: baseColorFactor ใน glTF เป็นค่า linear (ไม่ใช่ sRGB) — สีรอบ ๆ แปลงด้วย gamma 2.2 แล้ว
MATERIALS = {
    "Mat_Ground":     {"color": [0.260, 0.340, 0.150, 1], "rough": 1.0},     # สนามหญ้า/ดินในวิทยาเขต
    "Mat_Road":       {"color": [0.090, 0.090, 0.100, 1], "rough": 0.92},    # ยางมะตอย
    "Mat_Footway":    {"color": [0.570, 0.510, 0.420, 1], "rough": 0.95},    # ทางเท้าปูกระเบื้อง
    "Mat_RoadLine":   {"color": [0.95, 0.94, 0.88, 1], "rough": 0.7},
    "Mat_Trunk":      {"color": [0.130, 0.070, 0.040, 1], "rough": 1.0},
    "Mat_Leaf_A":     {"color": [0.070, 0.220, 0.040, 1], "rough": 1.0},
    "Mat_Leaf_B":     {"color": [0.150, 0.300, 0.055, 1], "rough": 1.0},
    "Mat_Leaf_C":     {"color": [0.040, 0.150, 0.040, 1], "rough": 1.0},
    "Mat_PoleDark":   {"color": [0.30, 0.32, 0.34, 1], "rough": 0.5, "metal": 0.6},
    "Mat_StreetLamp": {"color": [1.0, 0.95, 0.85, 1], "rough": 0.3, "emissive": [0.15, 0.13, 0.1]},
    "Mat_BldgBeige":  {"color": [0.690, 0.570, 0.390, 1], "rough": 0.85},
    "Mat_BldgBrick":  {"color": [0.450, 0.150, 0.080, 1], "rough": 0.9},
    "Mat_BldgBlueGrey": {"color": [0.340, 0.450, 0.570, 1], "rough": 0.8},
    "Mat_BldgSand":   {"color": [0.670, 0.480, 0.270, 1], "rough": 0.85},
    "Mat_Water":      {"color": [0.30, 0.52, 0.62, 1], "rough": 0.15},
    "Mat_Park":       {"color": [0.150, 0.300, 0.070, 1], "rough": 1.0},
    "Mat_Concrete":   {"color": [0.72, 0.71, 0.68, 1], "rough": 0.9},
    "Mat_ParkFloor":  {"color": [0.35, 0.36, 0.36, 1], "rough": 0.9},
    "Mat_GreenCol":   {"color": [0.25, 0.62, 0.35, 1], "rough": 0.6},
    "Mat_Walkway":    {"color": [0.55, 0.55, 0.55, 1], "rough": 0.95},
    "Mat_Track":      {"color": [0.62, 0.20, 0.15, 1], "rough": 0.85},
    "Mat_Grass":      {"color": [0.13, 0.42, 0.15, 1], "rough": 0.95},
    "Mat_Line":       {"color": [0.95, 0.95, 0.95, 1], "rough": 0.8},
    "Mat_White":      {"color": [0.97, 0.97, 0.97, 1], "rough": 0.4},
    "Mat_Stand":      {"color": [0.70, 0.70, 0.72, 1], "rough": 0.8},
    "Mat_Steel":      {"color": [0.92, 0.92, 0.94, 1], "rough": 0.35, "metal": 0.6},
    "Mat_GlassL2":    {"color": [0.25, 0.35, 0.42, 0.6], "rough": 0.1, "blend": True},
    "Mat_CanopyGlass": {"color": [0.85, 0.92, 0.95, 0.18], "rough": 0.1, "blend": True},
    "Mat_Net":        {"color": [0.95, 0.95, 0.95, 0.3], "rough": 0.7, "blend": True},
    "Mat_SignRed":    {"color": [0.80, 0.12, 0.10, 1], "rough": 0.5},
    "Mat_Screen":     {"color": [0.05, 0.05, 0.06, 1], "rough": 0.3, "emissive": [0.05, 0.07, 0.1]},
    "Mat_Lamp":       {"color": [1.0, 1.0, 0.9, 1], "rough": 0.3, "emissive": [1.0, 1.0, 0.85]},
    "Mat_BldgWhite":  {"color": [0.90, 0.90, 0.88, 1], "rough": 0.8},
    "Mat_BldgGrey":   {"color": [0.520, 0.540, 0.550, 1], "rough": 0.8},
    "Mat_BldgCream":  {"color": [0.850, 0.750, 0.570, 1], "rough": 0.8},
    "Mat_BldgIndustrial": {"color": [0.62, 0.64, 0.66, 1], "rough": 0.7, "metal": 0.3},
    "Mat_Accent":     {"color": [0.85, 0.40, 0.25, 1], "rough": 0.7},
    "Mat_Window":     {"color": [0.16, 0.23, 0.30, 1], "rough": 0.12, "metal": 0.7},
    "Mat_RoofFlat":   {"color": [0.200, 0.200, 0.185, 1], "rough": 0.9},
    "Mat_RoofTile":   {"color": [0.72, 0.35, 0.22, 1], "rough": 0.8},
    "Mat_RoofMetal":  {"color": [0.45, 0.55, 0.62, 1], "rough": 0.5, "metal": 0.4},
    "Mat_Hedge":      {"color": [0.18, 0.42, 0.16, 1], "rough": 1.0},
    "Mat_TreeCrown":  {"color": [0.22, 0.48, 0.2, 1], "rough": 1.0},
    "Mat_Grass2":     {"color": [0.16, 0.48, 0.18, 1], "rough": 0.95},
    "Mat_Rubber":     {"color": [0.17, 0.19, 0.22, 1], "rough": 0.95},
    "Mat_Equip":      {"color": [0.12, 0.12, 0.13, 1], "rough": 0.5, "metal": 0.3},
    "Mat_EquipAccent": {"color": [0.78, 0.14, 0.12, 1], "rough": 0.5},
    "Mat_Mirror":     {"color": [0.85, 0.88, 0.90, 1], "rough": 0.05, "metal": 1.0},
    "Mat_Wood":       {"color": [0.62, 0.45, 0.30, 1], "rough": 0.7},
    "Mat_Locker":     {"color": [0.30, 0.42, 0.55, 1], "rough": 0.6, "metal": 0.4},
    "Mat_LightPanel": {"color": [1.0, 1.0, 1.0, 1], "rough": 0.3, "emissive": [0.95, 0.97, 1.0]},
    "Mat_Flag":       {"color": [0.98, 0.80, 0.10, 1], "rough": 0.6},
    "Mat_FitWall":    {"color": [0.86, 0.30, 0.17, 1], "rough": 0.7},
    "Mat_Tyre":       {"color": [0.06, 0.06, 0.06, 1], "rough": 0.9},
    "Mat_CarGlass":   {"color": [0.10, 0.14, 0.18, 1], "rough": 0.1, "metal": 0.5},
    "Mat_Car_White":  {"color": [0.92, 0.92, 0.92, 1], "rough": 0.3, "metal": 0.2},
    "Mat_Car_Silver": {"color": [0.70, 0.72, 0.74, 1], "rough": 0.3, "metal": 0.6},
    "Mat_Car_Black":  {"color": [0.07, 0.07, 0.08, 1], "rough": 0.3, "metal": 0.3},
    "Mat_Car_Red":    {"color": [0.62, 0.08, 0.07, 1], "rough": 0.3, "metal": 0.3},
    "Mat_Car_Blue":   {"color": [0.12, 0.22, 0.45, 1], "rough": 0.3, "metal": 0.3},
}
CAR_COLORS = [("White", 0.32), ("Silver", 0.25), ("Black", 0.22), ("Red", 0.1), ("Blue", 0.11)]
# ผังชั้นล่างตามภาพที่ผู้ใช้วาดทับภาพดาวเทียม (local: +X = ทิศตะวันออกเฉียงใต้, +Z = ตะวันตกเฉียงใต้)
#   ใต้อัฒจันทร์ (+Z) แบ่ง 3 ห้อง จากปลาย -X (ตะวันตกเฉียงเหนือ) → +X: ห้องเก็บของ | ฟิตเนส | ห้องกิจกรรม
#   บันไดขึ้นสนามที่ปลายอัฒจันทร์ทั้งสองข้าง, ทางรถเข้า-ออกที่ด้านสั้นทั้งสองด้าน, ลานจอดรถใต้สนามหญ้า
WALK_W = 3.0            # ความกว้างทางเดินเท้ารอบลานจอด
WALK_Y = 0.30           # ทางเดินเท้ายกสูงจากพื้นลานจอด
ENT_Z = 4.0             # แนวกึ่งกลางทางรถเข้า-ออก (local z) ที่ปลายทั้งสองด้าน
SPIRAL_AT = (72.0, 29.0)  # ตำแหน่งบันไดวนนอกอาคาร (local) จากภาพที่ผู้ใช้วาด
CAR_FILL = 0.35         # สัดส่วนช่องจอดที่มีรถ
MAT_INDEX = {name: i for i, name in enumerate(MATERIALS)}

# ============================================================================
# Vector / polygon helpers
# ============================================================================
def add(a, b): return tuple(x + y for x, y in zip(a, b))
def sub(a, b): return tuple(x - y for x, y in zip(a, b))
def mul(a, s): return tuple(x * s for x in a)
def dot(a, b): return sum(x * y for x, y in zip(a, b))
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def norm(a):
    length = math.sqrt(dot(a, a))
    return a if length < 1e-12 else mul(a, 1 / length)


UP = (0.0, 1.0, 0.0)


def area2(poly):
    return sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
               for i in range(len(poly)))


def pip(pt, poly):
    x, z = pt
    inside = False
    for i in range(len(poly)):
        (x1, z1), (x2, z2) = poly[i], poly[(i + 1) % len(poly)]
        if (z1 > z) != (z2 > z) and x < x1 + (z - z1) * (x2 - x1) / (z2 - z1):
            inside = not inside
    return inside


def is_convex(poly):
    s = 0
    for i in range(len(poly)):
        a, b, c = poly[i - 1], poly[i], poly[(i + 1) % len(poly)]
        cr = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if abs(cr) < 1e-6:
            continue
        if s == 0:
            s = 1 if cr > 0 else -1
        elif (cr > 0) != (s > 0):
            return False
    return True


def triangulate(poly):
    """ear clipping → list of index triples (รองรับรูปเว้า)"""
    n = len(poly)
    if n < 3:
        return []
    if is_convex(poly):
        return [(0, i, i + 1) for i in range(1, n - 1)]
    idx = list(range(n))
    if area2(poly) < 0:
        idx.reverse()

    def cr(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def in_tri(p, a, b, c):
        return cr(a, b, p) >= 0 and cr(b, c, p) >= 0 and cr(c, a, p) >= 0

    tris = []
    while len(idx) > 3:
        m = len(idx)
        for i in range(m):
            ia, ib, ic = idx[i - 1], idx[i], idx[(i + 1) % m]
            a, b, c = poly[ia], poly[ib], poly[ic]
            if cr(a, b, c) <= 1e-9:
                if abs(cr(a, b, c)) <= 1e-9:      # จุดเรียงตรง → ตัดทิ้งได้
                    idx.pop(i)
                    break
                continue
            if any(in_tri(poly[j], a, b, c) for j in idx if j not in (ia, ib, ic)):
                continue
            tris.append((ia, ib, ic))
            idx.pop(i)
            break
        else:
            break                                   # เผื่อข้อมูลเพี้ยน: หยุดแทนวนไม่จบ
    if len(idx) == 3:
        tris.append(tuple(idx))
    return tris


def dist_seg(p, a, b):
    dx, dz = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dz * dz or 1e-9
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dz) / l2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dz)


def inside_inset(p, d, poly):
    """อยู่ใน polygon และห่างขอบอย่างน้อย d เมตร"""
    return pip(p, poly) and all(dist_seg(p, poly[i], poly[(i + 1) % len(poly)]) >= d for i in range(len(poly)))


def clip_x(poly, x0, keep_greater):
    """ตัด polygon ด้วยเส้น x = x0 (Sutherland–Hodgman)"""
    out = []
    inside = (lambda p: p[0] >= x0) if keep_greater else (lambda p: p[0] <= x0)
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        if inside(a):
            out.append(a)
        if inside(a) != inside(b):
            t = (x0 - a[0]) / (b[0] - a[0])
            out.append((x0, a[1] + t * (b[1] - a[1])))
    return out


def clip_z(poly, z0, keep_greater):
    swapped = [(p[1], p[0]) for p in poly]
    return [(p[1], p[0]) for p in clip_x(swapped, z0, keep_greater)]


def span_z(poly, x):
    zs = []
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        if a[0] != b[0] and (a[0] - x) * (b[0] - x) <= 0:
            zs.append(a[1] + (x - a[0]) / (b[0] - a[0]) * (b[1] - a[1]))
    return (min(zs), max(zs)) if zs else (0.0, 0.0)


def frange(a, b, step):
    while a <= b + 1e-9:
        yield a
        a += step


def footprint(poly):
    """ขนาดผังจริง: กรอบสี่เหลี่ยมเล็กสุดที่หมุนตามขอบอาคาร → (ยาว, กว้าง, พื้นที่ ตร.ม.)"""
    best = None
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        length = math.dist(a, b)
        if length < 1e-6:
            continue
        ux, uz = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        us = [p[0] * ux + p[1] * uz for p in poly]
        vs = [-p[0] * uz + p[1] * ux for p in poly]
        w, h = max(us) - min(us), max(vs) - min(vs)
        if best is None or w * h < best[0] * best[1]:
            best = (w, h)
    w, h = sorted(best, reverse=True)
    return round(w), round(h), round(abs(area2(poly)) / 2)


def edge_normal(a, b, poly):
    """normal ของขอบ a→b ที่ชี้ออกนอก polygon"""
    dx, dz = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dz) or 1
    n = (dz / length, -dx / length)
    mid = ((a[0] + b[0]) / 2 + n[0] * 0.05, (a[1] + b[1]) / 2 + n[1] * 0.05)
    return (-n[0], -n[1]) if pip(mid, poly) else n


# ============================================================================
# Geometry builder
# ============================================================================
class Mesh:
    def __init__(self, material):
        self.material = material
        self.pos, self.nrm, self.idx = [], [], []

    def poly(self, pts, hint):
        n = cross(sub(pts[1], pts[0]), sub(pts[2], pts[0]))
        if dot(n, n) < 1e-14 and len(pts) == 4:
            n = cross(sub(pts[2], pts[0]), sub(pts[3], pts[0]))
        if dot(n, n) < 1e-14:
            return
        n = norm(n)
        if dot(n, hint) < 0:
            pts = list(reversed(pts))
            n = mul(n, -1)
        base = len(self.pos)
        self.pos += [tuple(p) for p in pts]
        self.nrm += [n] * len(pts)
        self.idx += [base, base + 1, base + 2] + ([base, base + 2, base + 3] if len(pts) == 4 else [])

    def beam(self, p0, p1, side, w0, d0, w1=None, d1=None):
        w1 = w0 if w1 is None else w1
        d1 = d0 if d1 is None else d1
        axis = norm(sub(p1, p0))
        t = norm(sub(side, mul(axis, dot(side, axis))))
        u = cross(axis, t)
        signs = [(1, 1), (-1, 1), (-1, -1), (1, -1)]
        c0 = [add(add(p0, mul(t, a * w0 / 2)), mul(u, b * d0 / 2)) for a, b in signs]
        c1 = [add(add(p1, mul(t, a * w1 / 2)), mul(u, b * d1 / 2)) for a, b in signs]
        for k in range(4):
            j = (k + 1) % 4
            self.poly([c0[k], c0[j], c1[j], c1[k]],
                      add(mul(t, signs[k][0] + signs[j][0]), mul(u, signs[k][1] + signs[j][1])))
        self.poly(c0, mul(axis, -1))
        self.poly(c1, axis)

    def box(self, c, s, side=(1, 0, 0)):
        self.beam((c[0], c[1] - s[1] / 2, c[2]), (c[0], c[1] + s[1] / 2, c[2]), side, s[0], s[2])

    def rect(self, cx, y, cz, sx, sz, hint=UP):
        x0, x1, z0, z1 = cx - sx / 2, cx + sx / 2, cz - sz / 2, cz + sz / 2
        self.poly([(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)], hint)

    def cylinder(self, cx, y0, cz, r, h, seg=10):
        for i in range(seg):
            a0, a1 = 2 * math.pi * i / seg, 2 * math.pi * (i + 1) / seg
            p0 = (cx + r * math.cos(a0), cz + r * math.sin(a0))
            p1 = (cx + r * math.cos(a1), cz + r * math.sin(a1))
            am = (a0 + a1) / 2
            self.poly([(p0[0], y0, p0[1]), (p1[0], y0, p1[1]), (p1[0], y0 + h, p1[1]), (p0[0], y0 + h, p0[1])],
                      (math.cos(am), 0, math.sin(am)))

    def ring(self, cx, y, cz, r_in, r_out, a_start=0.0, a_end=2 * math.pi, seg=48):
        for i in range(seg):
            a0 = a_start + (a_end - a_start) * i / seg
            a1 = a_start + (a_end - a_start) * (i + 1) / seg
            self.poly([(cx + r * math.cos(a), y, cz + r * math.sin(a))
                       for r, a in ((r_out, a0), (r_in, a0), (r_in, a1), (r_out, a1))], UP)

    def loft(self, ring_a, ring_b, hints):
        n = len(ring_a)
        for i in range(n):
            j = (i + 1) % n
            self.poly([ring_a[i], ring_a[j], ring_b[j], ring_b[i]], hints[i])

    def fill(self, poly2d, y, hint=UP):
        for a, b, c in triangulate(poly2d):
            self.poly([(poly2d[k][0], y, poly2d[k][1]) for k in (a, b, c)], hint)

    def ribbon(self, pts2d, width, y):
        for (x0, z0), (x1, z1) in zip(pts2d, pts2d[1:]):
            dx, dz = x1 - x0, z1 - z0
            length = math.hypot(dx, dz)
            if length < 0.01:
                continue
            nx, nz = -dz / length * width / 2, dx / length * width / 2
            ex, ez = dx / length * width / 4, dz / length * width / 4     # ต่อปลายเล็กน้อยให้รอยต่อไม่ขาด
            self.poly([(x0 - ex + nx, y, z0 - ez + nz), (x1 + ex + nx, y, z1 + ez + nz),
                       (x1 + ex - nx, y, z1 + ez - nz), (x0 - ex - nx, y, z0 - ez - nz)], UP)

    @property
    def empty(self):
        return not self.idx


# ============================================================================
# Load OSM + projection (เมตร, จุดกำเนิด = กึ่งกลางอาคารสนาม)
# ============================================================================
def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)["elements"]


BUILD_ELS = load("osm_buildings.json")
CTX_ELS = load("osm_context.json")
BY_ID = {e["id"]: e for e in BUILD_ELS}
_g = BY_ID[STADIUM_WAY]["geometry"][:-1]
LAT0 = sum(p["lat"] for p in _g) / len(_g)
LON0 = sum(p["lon"] for p in _g) / len(_g)
KX, KZ = 111320 * math.cos(math.radians(LAT0)), 110540


def proj(p):
    return ((p["lon"] - LON0) * KX, -(p["lat"] - LAT0) * KZ)


def poly_of(e):
    pts = [proj(p) for p in e["geometry"]]
    if len(pts) > 2 and math.dist(pts[0], pts[-1]) < 0.01:
        pts = pts[:-1]
    clean = [pts[0]]
    for p in pts[1:]:
        if math.dist(p, clean[-1]) > 0.05:
            clean.append(p)
    return clean


# ============================================================================
# Stadium local frame: แกน X ตามขอบตรงของสนาม (จาก OSM), +Z = ฝั่งโค้ง
# ============================================================================
S_WORLD = poly_of(BY_ID[STADIUM_WAY])
PITCH_WORLD = poly_of(BY_ID[PITCH_WAY])
TRACK_WORLD = poly_of(BY_ID[TRACK_WAY])

_edges = [(PITCH_WORLD[i], PITCH_WORLD[(i + 1) % len(PITCH_WORLD)]) for i in range(len(PITCH_WORLD))]
_a, _b = max(_edges, key=lambda e: math.dist(*e))
T_ORIGIN = (sum(p[0] for p in S_WORLD) / len(S_WORLD), sum(p[1] for p in S_WORLD) / len(S_WORLD))
_u = norm(sub(_b, _a))
_v = (-_u[1], _u[0])
if dot(sub(T_ORIGIN, _a), _v) < 0:
    _u = mul(_u, -1)
    _v = (-_u[1], _u[0])
THETA = math.atan2(-_u[1], _u[0])
COS_T, SIN_T = math.cos(THETA), math.sin(THETA)


def to_local(p):
    dx, dz = p[0] - T_ORIGIN[0], p[1] - T_ORIGIN[1]
    return (dx * COS_T - dz * SIN_T, dx * SIN_T + dz * COS_T)


assert math.dist(to_local(add(T_ORIGIN, mul(_u, 10))), (10, 0)) < 1e-6
assert math.dist(to_local(add(T_ORIGIN, mul(_v, 10))), (0, 10)) < 1e-6

BPOLY = [to_local(p) for p in S_WORLD]
PITCH = [to_local(p) for p in PITCH_WORLD]
TRACK = [to_local(p) for p in TRACK_WORLD]
LOCAL_EAST = (COS_T, SIN_T)
Z_STRAIGHT = to_local(_a)[1]


def make_path(poly, step=6.0):
    """densify polygon → (x, z, nx, nz) พร้อม normal ชี้ออก"""
    n = len(poly)
    en = [edge_normal(poly[i], poly[(i + 1) % n], poly) for i in range(n)]
    pts = []
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        vn = norm((en[i - 1][0] + en[i][0], en[i - 1][1] + en[i][1]))
        pts.append((a[0], a[1], vn[0], vn[1]))
        m = max(1, round(math.dist(a, b) / step))
        for j in range(1, m):
            f = j / m
            pts.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, en[i][0], en[i][1]))
    return pts


def ring_at(path, d, y):
    return [(x + nx * d, y, z + nz * d) for x, z, nx, nz in path]


def xz(ring):
    return [(p[0], p[2]) for p in ring]


def outward(path):
    return [(a[2] + b[2], 0.0, a[3] + b[3]) for a, b in zip(path, path[1:] + path[:1])]


def tangent(p):
    return (-p[3], 0.0, p[2])


def fit_field():
    """หาสนามขนาดมาตรฐานที่ใหญ่ที่สุดที่อยู่ในพื้นหญ้าจริง (OSM pitch)"""
    xs = [p[0] for p in PITCH]
    cx = (min(xs) + max(xs)) / 2
    length, width, z0 = 105.0, 68.0, Z_STRAIGHT + 1.0
    while length > 60:
        corners = [(cx - length / 2, z0), (cx + length / 2, z0), (cx - length / 2, z0 + width),
                   (cx + length / 2, z0 + width)]
        if all(pip(c, PITCH) for c in corners):
            break
        length -= 1.0
        width -= 0.65
    return cx, z0 + width / 2, length, width


FX, FZ, FIELD_L, FIELD_W = fit_field()
ROOM_Z = FZ + FIELD_W / 2 + 4.5      # แนวผนังหน้าห้องใต้อัฒจันทร์ (ติดทางเดินหน้าลานจอด)


def stand_cores():
    """บันไดขึ้นสนาม 2 จุด ที่ปลายอัฒจันทร์ทั้งสองข้าง (กรอบสีดำในภาพของผู้ใช้)"""
    cores = []
    for s in (-1, 1):
        for k in range(160):
            cx, cz = s * (80 - k * 0.5), ROOM_Z + 4.0
            if inside_inset((cx, cz), 4.4, BPOLY):
                cores.append((cx, cz))
                break
    return sorted(cores)


CORES = stand_cores()
STAND_X0, STAND_X1 = CORES[0][0] + 3.0, CORES[1][0] - 3.0


# ============================================================================
# Metadata (เก็บใน extras → แสดงในแผนที่)
# ============================================================================
STADIUM_INFO = {
    "kind": "building",
    "name_th": "อาคารปฏิบัติการด้านวิทยาศาสตร์การกีฬา",
    "name_en": "Sports Science Laboratory Building",
    "type_th": "อาคารกีฬา: ลานจอดรถ + ฟิตเนส ชั้นล่าง, สนามฟุตบอลบนหลังคา",
    "levels": "ชั้นเดียว: ใต้สนามเป็นลานจอดรถ, ใต้อัฒจันทร์เป็นห้องเก็บของ / ฟิตเนส / ห้องกิจกรรม; ดาดฟ้าเป็นสนามฟุตบอลและลู่วิ่ง",
    "levels_count": 1,
    "height_m": round(Y_DECK, 1),
    "height_source": "ประมาณจากรูปถ่าย (OSM ไม่มีข้อมูลความสูง)",
    "facts": [
        "สนามฟุตบอลหญ้าเทียมอยู่บนหลังคาอาคาร (OSM: leisure=pitch, location=roof, surface=artificial_turf)",
        f"ลู่วิ่ง {LANES} ลู่ กว้างรวม {TRACK_WIDTH_OSM} ม. (OSM: width=5.4)",
        f"สนามในโมเดล {FIELD_L:.0f} x {FIELD_W:.0f} ม. (ปรับให้พอดีพื้นหญ้าตามผังจริงจาก OSM)",
        "หลังคาโครงเหล็กโค้งคลุมรอบสนาม, ชั้นล่างเป็นลานจอดรถเสาคอนกรีตเอียง",
        "อัฒจันทร์ยาวตลอดด้านตะวันตกเฉียงใต้ ใต้อัฒจันทร์แบ่ง 3 ห้อง: ห้องเก็บของ (ปลายตะวันตกเฉียงเหนือ), KMUTNB Fitness Center (กลาง), ห้องโล่งทำกิจกรรม (ปลายตะวันออกเฉียงใต้)",
        "บันไดขึ้นสนามอยู่ที่ปลายอัฒจันทร์ทั้งสองข้าง",
        "ทางรถเข้า-ออก (มีไม้กั้น) อยู่ที่ด้านสั้นของอาคารทั้งสองด้าน ใต้สนามหญ้าเป็นลานจอดรถ ล้อมด้วยทางเดินเท้า",
        "ด้านหน้าอาคาร (มุมตะวันออก) มีบันไดขึ้นทางเดินเท้า และมีบันไดวนรูปตัว U ผนังขาวล้อมสนามหญ้าเล็กด้านนอก เป็นจุดถ่ายรูปยอดนิยมของนักศึกษา",
        "ผังชั้นล่างจากภาพที่ผู้ใช้งานจริงวาดทับภาพดาวเทียม; ขนาดห้อง อุปกรณ์ และจำนวนช่องจอดเป็นค่าประมาณ",
        "กดปุ่ม 'ชั้นล่าง' ด้านบนเพื่อดูภายในใต้สนาม",
        "ป้ายหน้าอาคาร: Sports Science Laboratory Building",
    ],
    "osm_id": STADIUM_WAY,
    "source": "รูปทรงผังและตำแหน่ง: OpenStreetMap / รายละเอียดอาคาร: ประมาณจากรูปถ่าย",
}
PART_LABELS = {
    "Parking": "ลานจอดรถชั้นล่าง", "Facade": "เสาและผนังอาคาร", "Slab": "พื้น/คานคอนกรีต",
    "Glass_Level2": "ผนังกระจกชั้น 2", "Glass_Mullions": "ครีบกระจกชั้น 2", "Parapet": "ขอบกันตกดาดฟ้า",
    "Sign": "ป้ายชื่ออาคาร", "Track": "ลู่วิ่ง (5 ลู่)", "Field_Grass": "สนามหญ้าเทียม",
    "Field_Lines": "เส้นสนาม (ขนาดมาตรฐาน FIFA)", "Goal": "ประตูฟุตบอล", "Stand": "อัฒจันทร์",
    "Canopy": "หลังคาโครงเหล็กโค้ง", "Scoreboard": "สกอร์บอร์ด", "Floodlight": "เสาไฟส่องสนาม",
    "Spiral": "บันไดวน (จุดถ่ายรูปยอดนิยม)", "Steps_Front": "บันไดขึ้นทางเดินเท้า หน้าอาคาร",
}


def part_label(name):
    for key, label in PART_LABELS.items():
        if name.startswith(key):
            return label
    return name


# ระดับชั้นของแต่ละชิ้น (ใช้ในแผนที่: ดูทีละชั้น)  0=พื้นดิน 1=ชั้น1 1.5=พื้นชั้น2 2=ชั้น2 2.5=พื้นดาดฟ้า 3=ดาดฟ้า 4=หลังคา
LEVEL_BY_PREFIX = [("Spiral", 0), ("Steps_", 0), ("Parking_Floor", 1), ("Facade_Columns", 1), ("L1_", 1), ("Slab_Roof", 1.5),
                   ("Front_", 0), ("Canopy", 4)]


def level_of(name):
    for key, lv in LEVEL_BY_PREFIX:
        if name.startswith(key):
            return lv
    return 3


def build_interior(put):
    """ชั้นล่าง (ชั้นเดียว): ลานจอดรถตรงกลาง ล้อมด้วยทางเดินเท้า, KMUTNB Fitness Center ใต้ฝั่งอัฒจันทร์,
    ทางเข้ามีไม้กั้นรถ + รายละเอียดบนดาดฟ้า  (ผังภายในประมาณจากคำบอกเล่าและรูปถ่าย)"""
    rnd = random.Random(7)
    P = make_path(BPOLY)
    xs, zs = [p[0] for p in BPOLY], [p[1] for p in BPOLY]
    xmin, xmax, zmin, zmax = min(xs), max(xs), min(zs), max(zs)
    yf = 0.03

    # ---- ใต้อัฒจันทร์ (+Z): ห้องเก็บของ | ฟิตเนส | ห้องกิจกรรม (เรียงจากปลาย -X) ----
    e = 1
    z_wall = ROOM_Z
    band = clip_z(xz(ring_at(P, -0.4, 0)), z_wall, True)
    cuts = [STAND_X0 + (STAND_X1 - STAND_X0) * f for f in (0, 1 / 3, 2 / 3, 1)]
    rooms = [clip_x(clip_x(band, cuts[i], True), cuts[i + 1], False) for i in range(3)]
    store, room, act = rooms
    z_top = max(p[1] for p in room)
    rx_in, rx_out = cuts[1], cuts[2]          # ผนังฟิตเนสฝั่งห้องเก็บของ / ฝั่งห้องกิจกรรม

    def in_room(x, z, pad=0.0):
        offs = [(0, 0)] + ([(ox, oz) for ox in (-pad, pad) for oz in (-pad, pad)] if pad > 0 else [])
        return any(pip((x + ox, z + oz), r) for r in rooms for ox, oz in offs)

    # ---- ทางรถเข้า-ออก 2 ทาง ที่ด้านสั้นทั้งสองด้าน (กรอบฟ้าในภาพของผู้ใช้) ----
    ents = []
    for s in (1, -1):
        x = s * 90.0
        while not pip((x, ENT_Z), BPOLY):
            x -= s * 0.5
        ents.append(((x, ENT_Z), (-float(s), 0.0)))

    def near_entrance(x, z, r=5.0):
        for (ex, ez), (nx, nz) in ents:
            along = (x - ex) * nx + (z - ez) * nz
            lat = (x - ex) * -nz + (z - ez) * nx
            if -2 < along < 14 and abs(lat) < r:
                return True
        return False

    # ---- บันไดขึ้นสนาม 2 จุด ที่ปลายอัฒจันทร์ (กรอบดำ) ----
    cores = CORES

    def in_core(x, z, pad=1.0):
        return any(abs(x - cx) < 2.5 + pad and abs(z - cz) < 3.5 + pad for cx, cz in cores)

    for (y0, y1), prefix, lv_label in (((0, H_PARKING), "L1", ""), ((Y_DECK, Y_DECK + 3.2), "Roof", " (ทางออกสู่สนาม)")):
        m, door = Mesh("Mat_Concrete"), Mesh("Mat_GlassL2")
        for cx, cz in cores:
            m.box((cx, (y0 + y1) / 2, cz), (5.0, y1 - y0, 7.0))
            door.box((cx, y0 + 1.1, cz - 3.52), (1.8, 2.2, 0.05))
            if prefix == "Roof":
                m.box((cx, y1 + 0.15, cz), (5.6, 0.3, 7.6))
        put("Structure", f"{prefix}_Stair_Lift_Core", m, "บันไดขึ้นสนาม (ปลายอัฒจันทร์)" + lv_label)
        put("Structure", f"{prefix}_Stair_Lift_Doors", door, "ประตูบันไดขึ้นสนาม")

    # ---- ทางเดินเท้ารอบลานจอด (กรอบน้ำเงิน) ยกสูง WALK_Y ----
    walk = Mesh("Mat_Footway")
    o_ring, i_ring = ring_at(P, -0.3, WALK_Y), ring_at(P, -WALK_W - 0.5, WALK_Y)
    o_low, i_low = ring_at(P, -0.3, 0), ring_at(P, -WALK_W - 0.5, yf)
    for i in range(len(P)):
        j = (i + 1) % len(P)
        mx, mz = (o_ring[i][0] + i_ring[j][0]) / 2, (o_ring[i][2] + i_ring[j][2]) / 2
        if in_room(mx, mz) or near_entrance(mx, mz, 4.0) or in_core(mx, mz, 0.0):
            continue
        walk.poly([o_ring[i], o_ring[j], i_ring[j], i_ring[i]], UP)
        walk.poly([i_low[i], i_low[j], i_ring[j], i_ring[i]], (-P[i][2], 0, -P[i][3]))
        walk.poly([o_low[i], o_low[j], o_ring[j], o_ring[i]], (P[i][2], 0, P[i][3]))
    # ทางเดินหน้าห้องใต้อัฒจันทร์ (ตามรูป: ทางเดินมีหลังคา เสากลมสีส้ม)
    wx0, wx1 = cores[0][0] - 2.5, cores[1][0] + 2.5
    walk.box(((wx0 + wx1) / 2, WALK_Y / 2, z_wall - WALK_W / 2), (wx1 - wx0, WALK_Y, WALK_W))
    put("Level1_Walkways", "L1_Walkways", walk, "ทางเดินเท้ารอบลานจอดรถ")

    # ---- เสา ----
    X0 = xmin + ((xmax - xmin) % 8) / 2
    Z0 = zmin + 9.0
    cols = Mesh("Mat_GreenCol")
    for x in frange(X0, xmax, 8):
        for z in frange(Z0, zmax, 16):
            if inside_inset((x, z), 3.0, BPOLY) and not in_core(x, z, 0.5) and not in_room(x, z, 1.0) \
                    and not near_entrance(x, z, 4.0) and z < z_wall - WALK_W - 0.5:
                cols.cylinder(x, 0, z, 0.35, H_PARKING, seg=8)
    put("Structure", "L1_Columns", cols, "เสาลานจอดรถ")

    # ---- ลานจอดรถใต้สนามหญ้า (กรอบเขียว) ----
    def car(body, glass, tyre, x, z, y, facing):
        body.box((x, y + 0.62, z), (1.8, 0.62, 4.4))
        glass.box((x, y + 1.18, z - facing * 0.25), (1.6, 0.5, 2.2))
        body.box((x, y + 1.45, z - facing * 0.25), (1.5, 0.06, 1.9))
        for dz in (1.4, -1.4):
            tyre.box((x, y + 0.32, z + dz), (1.9, 0.62, 0.62))

    lines, lights = Mesh("Mat_Line"), Mesh("Mat_LightPanel")
    bodies = {c: Mesh(f"Mat_Car_{c}") for c, _ in CAR_COLORS}
    glass, tyre = Mesh("Mat_CarGlass"), Mesh("Mat_Tyre")
    n_stalls = n_cars = 0
    for xc in frange(X0, xmax - 8, 8):
        for zc in frange(Z0, zmax, 16):
            for side in (1, -1):
                for j in range(3):
                    sx, sz = xc + 0.5 + 1.25 + 2.5 * j, zc + side * 2.6
                    corners = [(sx + ox, sz + oz) for ox in (-1.25, 1.25) for oz in (-2.5, 2.5)]
                    if not all(inside_inset(c, WALK_W + 1.0, BPOLY) for c in corners):
                        continue
                    if any(in_core(a, b) or in_room(a, b, 0.5) or near_entrance(a, b) or b > z_wall - WALK_W - 0.3
                           for a, b in corners):
                        continue
                    n_stalls += 1
                    for lx in (sx - 1.25, sx + 1.25):
                        lines.rect(lx, yf + 0.01, sz, 0.1, 5.0)
                    lines.rect(sx, yf + 0.01, zc + side * 5.1, 2.6, 0.1)
                    if rnd.random() < CAR_FILL:
                        r, acc = rnd.random(), 0.0
                        for cname, w in CAR_COLORS:
                            acc += w
                            if r <= acc:
                                break
                        car(bodies[cname], glass, tyre, sx, sz, yf, side)
                        n_cars += 1
    for zc in frange(Z0 + 8, zmax, 16):
        for x in frange(xmin, xmax, 4.0):
            if inside_inset((x, zc), 3.0, BPOLY) and not in_core(x, zc) and not in_room(x, zc, 1.0):
                lights.rect(x, H_PARKING - 0.08, zc, 1.2, 0.18, mul(UP, -1))   # หันลงอย่างเดียว
    put("Level1_Parking", "L1_Parking_Stalls", lines, f"ลานจอดรถใต้สนาม ({n_stalls} ช่อง)")
    put("Level1_Parking", "L1_Parking_Lights", lights, "ไฟเพดานลานจอดรถ")
    for cname, _ in CAR_COLORS:
        put("Level1_Parking", f"L1_Cars_{cname}", bodies[cname], f"รถยนต์ที่จอดอยู่ ({n_cars} คัน)")
    put("Level1_Parking", "L1_Cars_Glass", glass, "รถยนต์ที่จอดอยู่")
    put("Level1_Parking", "L1_Cars_Tyres", tyre, "รถยนต์ที่จอดอยู่")

    # ---- ไม้กั้นรถ ที่ทางเข้า-ออกทั้งสองด้าน ----
    gate_box, booth, lane = Mesh("Mat_Flag"), Mesh("Mat_BldgWhite"), Mesh("Mat_Line")
    for ent, n_in in ents:
        gid = "E" if n_in[0] < 0 else "W"                       # ทางเข้าฝั่ง +X (ตะวันออกเฉียงใต้) / -X
        t_lat = (-n_in[1], n_in[0])
        gc = (ent[0] + n_in[0] * 7.0, ent[1] + n_in[1] * 7.0)

        def at(c, a, b):          # a = ตามแนวเข้า, b = ด้านข้าง
            return (c[0] + n_in[0] * a + t_lat[0] * b, c[1] + n_in[1] * a + t_lat[1] * b)

        for s in (1, -1):
            bx, bz = at(gc, 0, s * 3.6)
            gate_box.beam((bx, yf, bz), (bx, yf + 1.1, bz), (n_in[0], 0, n_in[1]), 0.35, 0.35)
            # แขนไม้กั้นลายแดงขาว: แยกเป็น node ของแต่ละแขน พร้อมจุดหมุน (pivot) + แกนหมุน (axis)
            # ให้หน้าเว็บสร้าง THREE.Group เป็นข้อต่อแล้วยกแขนขึ้นได้จริง
            arm_r, arm_w = Mesh("Mat_SignRed"), Mesh("Mat_White")
            for k in range(6):
                p0, p1 = at(gc, 0, s * (3.4 - k * 0.55)), at(gc, 0, s * (3.4 - (k + 1) * 0.55))
                (arm_r if k % 2 == 0 else arm_w).beam((p0[0], yf + 1.0, p0[1]), (p1[0], yf + 1.0, p1[1]),
                                                      UP, 0.09, 0.09)
            d = (-s * t_lat[0], -s * t_lat[1])                      # ทิศของแขนจากเสาเข้าหากลางช่อง
            joint = {"gate": gid, "pivot": [round(bx, 3), round(yf + 1.0, 3), round(bz, 3)],
                     "axis": [round(-d[1], 4), 0, round(d[0], 4)], "entry_dir": [round(n_in[0], 4), 0, round(n_in[1], 4)],
                     "gate_center": [round(gc[0], 3), 0, round(gc[1], 3)]}
            side = "L" if s > 0 else "R"
            for mesh_, col in ((arm_r, "Red"), (arm_w, "White")):
                put("Entrance", f"L1_Entrance_Gate_{gid}{side}_Arm_{col}", mesh_,
                    f"ไม้กั้นรถทางเข้า-ออก ฝั่ง{'ตะวันออกเฉียงใต้' if gid == 'E' else 'ตะวันตกเฉียงเหนือ'} (กดเพื่อเปิด/ปิด)", joint)
        kx, kz = at(gc, -0.5, 0)
        booth.beam((kx, yf, kz), (kx, yf + 2.4, kz), (t_lat[0], 0, t_lat[1]), 1.2, 1.4)
        for a in frange(-2.0, 12.0, 1.0):                         # เส้นแบ่งช่องเข้า/ออก
            p0 = at(ent, a, 0)
            lane.rect(p0[0], yf + 0.012, p0[1], 0.15, 0.15)
    put("Entrance", "L1_Entrance_Barrier_Posts", gate_box, "ไม้กั้นรถทางเข้า-ออก (ด้านสั้นทั้งสองด้าน)")
    put("Entrance", "L1_Entrance_Guard_Booth", booth, "ป้อมยาม/ตู้ควบคุมไม้กั้น")
    put("Entrance", "L1_Entrance_Lane_Marks", lane, "เส้นแบ่งช่องทางเข้า-ออก")

    # ---- ผนังห้องใต้อัฒจันทร์ (สีส้มแดงตามรูป) ----
    yr = WALK_Y + 0.02
    for r, gname, label in ((store, "Level1_Storage", "ห้องเก็บของ"), (room, "Level1_Fitness", "KMUTNB Fitness Center"),
                            (act, "Level1_Activity", "ห้องโล่งสำหรับทำกิจกรรม")):
        wall = Mesh("Mat_FitWall")
        for i in range(len(r)):
            a, b = r[i], r[(i + 1) % len(r)]
            nx, nz = edge_normal(a, b, r)
            q = [(a[0], 0, a[1]), (b[0], 0, b[1]), (b[0], H_PARKING, b[1]), (a[0], H_PARKING, a[1])]
            wall.poly(q, (nx, 0, nz))
            wall.poly(q, (-nx, 0, -nz))                           # สองหน้า: มองจากข้างในก็เห็น
        key = gname.split("_")[1]
        put(gname, f"L1_{key}_Walls", wall, f"{label} · ผนัง")
    floor = Mesh("Mat_Rubber")
    floor.fill(room, yr)
    put("Level1_Fitness", "L1_Fitness_Floor", floor, "KMUTNB Fitness Center · พื้นยาง")

    # ห้องเก็บของ: พื้นปูน ประตูม้วนเหล็ก ชั้นวางของ
    sfloor, roll, shelf, boxes = Mesh("Mat_Concrete"), Mesh("Mat_Steel"), Mesh("Mat_Steel"), Mesh("Mat_Wood")
    sfloor.fill(store, yr)
    sx_mid = (cuts[0] + cuts[1]) / 2
    roll.box((sx_mid, 1.5, z_wall - 0.06), (4.0, 3.0, 0.1))
    roll.box((sx_mid, 3.15, z_wall - 0.12), (4.4, 0.4, 0.3))
    s_top = max(p[1] for p in store)
    for x in frange(cuts[0] + 2.0, cuts[1] - 2.0, 3.0):
        zr = s_top - 1.4
        if inside_inset((x, zr), 0.9, store):
            for h in (0.4, 1.2, 2.0):
                shelf.box((x, yr + h, zr), (2.6, 0.05, 0.9))
            for ox in (-1.25, 1.25):
                shelf.box((x + ox, yr + 1.1, zr), (0.06, 2.2, 0.9))
            for k, h in enumerate((0.4, 1.2, 2.0)):
                boxes.box((x - 0.6 + (k % 2) * 1.1, yr + h + 0.25, zr), (0.8, 0.45, 0.6))
    put("Level1_Storage", "L1_Storage_Floor", sfloor, "ห้องเก็บของ · พื้น")
    put("Level1_Storage", "L1_Storage_RollerDoor", roll, "ห้องเก็บของ · ประตูม้วน")
    put("Level1_Storage", "L1_Storage_Shelves", shelf, "ห้องเก็บของ · ชั้นวางอุปกรณ์กีฬา")
    put("Level1_Storage", "L1_Storage_Boxes", boxes, "ห้องเก็บของ · กล่องอุปกรณ์")

    # ห้องกิจกรรม: พื้นไม้ ผนังกระจกด้านหน้า กระจกเงา เบาะ
    afloor, afront, amirror, mats = Mesh("Mat_Wood"), Mesh("Mat_GlassL2"), Mesh("Mat_Mirror"), Mesh("Mat_EquipAccent")
    afloor.fill(act, yr)
    ax_mid = (cuts[2] + cuts[3]) / 2
    a_len = cuts[3] - cuts[2]
    afront.box((ax_mid, 2.0, z_wall - 0.06), (a_len - 4.0, 3.2, 0.05))
    for x in frange(cuts[2] + 2.0, cuts[3] - 2.0, (a_len - 4.0) / 6):
        roll.box((x, 2.0, z_wall - 0.1), (0.12, 3.2, 0.12))
    a_top = max(p[1] for p in act)
    m_lo, m_hi = span_z(act, cuts[3] - 0.2)
    if m_hi - m_lo > 3:
        amirror.box((cuts[3] - 0.15, yr + 1.4, (m_lo + m_hi) / 2), (0.04, 2.2, (m_hi - m_lo) - 2.0))
    for x in frange(cuts[2] + 4.0, cuts[3] - 4.0, 2.4):
        for z in (z_wall + 3.0, z_wall + 5.2):
            if inside_inset((x, z), 1.2, act):
                mats.box((x, yr + 0.03, z), (1.8, 0.05, 0.9))
    put("Level1_Activity", "L1_Activity_Floor", afloor, "ห้องโล่งสำหรับทำกิจกรรม · พื้นไม้")
    put("Level1_Activity", "L1_Activity_GlassFront", afront, "ห้องโล่งสำหรับทำกิจกรรม · ผนังกระจกหน้า")
    put("Level1_Activity", "L1_Activity_Mirror", amirror, "ห้องโล่งสำหรับทำกิจกรรม · กระจกเงา")
    put("Level1_Activity", "L1_Activity_Mats", mats, "ห้องโล่งสำหรับทำกิจกรรม · เบาะ")

    # ประตูกระจกกรอบดำ + ป้าย ฟิตเนส (ผนังด้านหน้า ติดทางเดิน)
    frame, dglass, sign, sign_w = Mesh("Mat_Equip"), Mesh("Mat_GlassL2"), Mesh("Mat_SignRed"), Mesh("Mat_White")
    fxa, fxb = rx_in, rx_out
    door_x = (fxa + fxb) / 2
    zf = z_wall - 0.06
    frame.box((door_x, 1.6, zf), (2.7, 3.2, 0.1))
    dglass.box((door_x, 1.35, zf - 0.04), (2.3, 2.6, 0.05))
    sign.box((door_x, 3.75, zf), (2.7, 1.1, 0.12))
    sign_w.beam((door_x - 1.1, 3.35, zf - 0.07), (door_x + 0.6, 4.15, zf - 0.07), (0, 0, 1), 0.25, 0.02)
    for k, off in enumerate((-9.0, -6.5, 6.5, 9.0)):          # หน้าต่างกระจกแนวเอียง
        wx = door_x + off
        if fxa + 1 < wx < fxb - 1:
            frame.beam((wx - 0.3, 0.3, zf), (wx + 0.3, 3.4, zf), (1, 0, 0), 0.55, 0.08)
            dglass.beam((wx - 0.3, 0.4, zf - 0.04), (wx + 0.3, 3.3, zf - 0.04), (1, 0, 0), 0.42, 0.04)
    put("Level1_Fitness", "L1_Fitness_Door_Frame", frame, "ประตูทางเข้าฟิตเนส (กรอบดำ) และหน้าต่างเอียง")
    put("Level1_Fitness", "L1_Fitness_Door_Glass", dglass, "ประตูกระจกทางเข้าฟิตเนส")
    put("Level1_Fitness", "L1_Fitness_Sign", sign, "ป้าย KMUTNB FITNESS CENTER")
    put("Level1_Fitness", "L1_Fitness_Sign_Stripe", sign_w, "ป้าย KMUTNB FITNESS CENTER")
    put("Level1_Activity", "L1_Activity_Mullions", roll, "ประตูม้วน/กรอบกระจก")

    # เสากลมสีส้มริมทางเดินหน้าห้อง + ถังขยะ
    ocol, bin_ = Mesh("Mat_FitWall"), Mesh("Mat_Flag")
    for x in frange(cuts[0] + 3, cuts[3] - 3, 8.0):
        ocol.cylinder(x, WALK_Y, z_wall - WALK_W + 0.4, 0.4, H_PARKING - WALK_Y, seg=10)
    bin_.box((door_x - 4.0, WALK_Y + 0.4, z_wall - 0.5), (0.5, 0.8, 0.5))
    put("Level1_Fitness", "L1_Fitness_Walkway_Columns", ocol, "เสาริมทางเดินหน้าห้องใต้อัฒจันทร์")
    put("Level1_Fitness", "L1_Fitness_Bin", bin_, "ถังขยะ")

    # อุปกรณ์ภายใน
    y = yr
    zl, zh = z_wall, z_top

    def fits(x, z, inset=1.4):
        return inside_inset((x, z), inset, room)

    def xs_row(step, inset=1.6):
        a, b = sorted((rx_in, rx_out))
        return frange(a + inset, b - inset, step)

    desk, lockers, mirror = Mesh("Mat_Wood"), Mesh("Mat_Locker"), Mesh("Mat_Mirror")
    if fits(door_x + 3.5, zl + 1.6):
        desk.box((door_x + 3.5, y + 0.55, zl + 1.6), (4.0, 1.1, 0.9))
    for k in range(10):                                       # ล็อกเกอร์ชิดผนังด้านหน้า ข้างประตู
        lx = door_x - 2.5 - k * 0.62
        if fits(lx, zl + 0.6, 0.3):
            lockers.box((lx, y + 1.0, zl + 0.6), (0.58, 2.0, 0.5))
    m_lo, m_hi = span_z(room, rx_in + e * 0.15)                # กระจกเงาบนผนังด้านใน (ผนังตรง)
    if m_hi - m_lo > 3:
        mirror.box((rx_in + e * 0.15, y + 1.4, (m_lo + m_hi) / 2), (0.04, 2.2, (m_hi - m_lo) - 2.0))
    put("Level1_Fitness", "L1_Fitness_Reception", desk, "ฟิตเนส · เคาน์เตอร์ต้อนรับ")
    put("Level1_Fitness", "L1_Fitness_Lockers", lockers, "ฟิตเนส · ตู้ล็อกเกอร์")
    put("Level1_Fitness", "L1_Fitness_MirrorWall", mirror, "ฟิตเนส · ผนังกระจกเงา")

    tread, bikes = Mesh("Mat_Equip"), Mesh("Mat_EquipAccent")
    racks, benches, dumb = Mesh("Mat_Steel"), Mesh("Mat_Equip"), Mesh("Mat_Equip")
    n_tm = n_bk = 0
    for x in xs_row(1.3):                                     # ลู่วิ่ง ชิดผนังด้านนอก หันออก
        z = zh - 2.4
        if fits(x, z):
            tread.box((x, y + 0.15, z), (0.85, 0.3, 2.0))
            for dx in (-0.38, 0.38):
                tread.box((x + dx, y + 0.8, z + 0.9), (0.06, 1.0, 0.06))
            tread.box((x, y + 1.32, z + 0.95), (0.85, 0.12, 0.3))
            n_tm += 1
    for x in xs_row(1.3):                                     # จักรยาน
        z = zh - 5.4
        if fits(x, z):
            bikes.box((x, y + 0.35, z), (0.4, 0.25, 1.1))
            bikes.box((x, y + 0.75, z - 0.35), (0.06, 0.6, 0.06))
            bikes.box((x, y + 1.05, z - 0.35), (0.22, 0.06, 0.3))
            bikes.box((x, y + 0.85, z + 0.4), (0.06, 0.9, 0.06))
            bikes.box((x, y + 1.3, z + 0.45), (0.45, 0.05, 0.2))
            n_bk += 1
    for x in xs_row(4.5, 3.0):                                # แร็คสควอท
        z = zl + 5.5
        if fits(x, z, 2.0) and abs(x - door_x) > 5:
            for ox in (-0.7, 0.7):
                for oz in (-0.6, 0.6):
                    racks.box((x + ox, y + 1.15, z + oz), (0.08, 2.3, 0.08))
            for ox in (-0.7, 0.7):
                racks.box((x + ox, y + 2.3, z), (0.08, 0.08, 1.28))
            racks.box((x, y + 1.4, z - 0.2), (2.2, 0.04, 0.04))
            for ox in (-1.0, 1.0):
                dumb.box((x + ox, y + 1.4, z - 0.2), (0.06, 0.45, 0.45))
    for x in xs_row(2.6, 2.5):                                # ม้านั่ง
        z = zl + 8.3
        if fits(x, z):
            benches.box((x, y + 0.45, z), (0.35, 0.1, 1.2))
            benches.box((x, y + 0.2, z), (0.15, 0.4, 0.9))
    dx_ = rx_out - e * 1.0                                    # ชั้นดัมเบลชิดผนังกระจกเงา
    for zz in frange(zl + 2.5, zh - 2.5, 7.5):
        if fits(dx_, zz + 3, 0.6) and fits(dx_, zz - 3, 0.6):
            dumb.box((dx_, y + 0.45, zz), (0.6, 0.9, 6.5))
            for k in range(11):
                dumb.box((dx_, y + 0.98, zz - 3.0 + k * 0.6), (0.35, 0.16, 0.16))
    put("Level1_Fitness", "L1_Fitness_Treadmills", tread, f"ฟิตเนส · ลู่วิ่งไฟฟ้า ({n_tm} เครื่อง)")
    put("Level1_Fitness", "L1_Fitness_Bikes", bikes, f"ฟิตเนส · จักรยานปั่นออกกำลังกาย ({n_bk} เครื่อง)")
    put("Level1_Fitness", "L1_Fitness_PowerRacks", racks, "ฟิตเนส · แร็คสควอท/บาร์เบล")
    put("Level1_Fitness", "L1_Fitness_Benches", benches, "ฟิตเนส · ม้านั่งยกน้ำหนัก")
    put("Level1_Fitness", "L1_Fitness_Dumbbells", dumb, "ฟิตเนส · ดัมเบลและแผ่นน้ำหนัก")

    fl = Mesh("Mat_LightPanel")
    for x in xs_row(3.0, 1.5):
        for z in frange(zl + 1.5, zh - 1.5, 3.0):
            if fits(x, z, 1.0):
                fl.rect(x, H_PARKING - 0.06, z, 0.6, 0.6, mul(UP, -1))
    put("Level1_Fitness", "L1_Fitness_Lights", fl, "ฟิตเนส · ไฟเพดาน")

    # ---- รายละเอียดบนดาดฟ้า ----
    stripes = Mesh("Mat_Grass2")
    n_str = 14
    sw = FIELD_L / n_str
    for k in range(0, n_str, 2):
        stripes.rect(FX - FIELD_L / 2 + sw * (k + 0.5), Y_GRASS + 0.005, FZ, sw, FIELD_W)
    put("Roof_Details", "Roof_Field_MowStripes", stripes, "ลายหญ้าสลับสี")

    poles, flags = Mesh("Mat_White"), Mesh("Mat_Flag")
    for sx in (1, -1):
        for sz in (1, -1):
            fx, fz = FX + sx * FIELD_L / 2, FZ + sz * FIELD_W / 2
            poles.cylinder(fx, Y_GRASS, fz, 0.025, 1.5, seg=6)
            flags.box((fx, Y_GRASS + 1.35, fz + 0.2), (0.01, 0.3, 0.4))
    put("Roof_Details", "Roof_Corner_Flag_Poles", poles, "ธงมุมสนาม")
    put("Roof_Details", "Roof_Corner_Flags", flags, "ธงมุมสนาม")

    shell, seats = Mesh("Mat_Net"), Mesh("Mat_EquipAccent")
    zb = FZ + FIELD_W / 2 + 1.6
    for sx in (1, -1):
        bx = FX + sx * 12
        shell.box((bx, Y_DECK + 1.1, zb + 0.7), (6.0, 2.2, 0.05))
        shell.box((bx, Y_DECK + 2.2, zb), (6.0, 0.05, 1.5))
        for ex in (-3.0, 3.0):
            shell.box((bx + ex, Y_DECK + 1.1, zb), (0.05, 2.2, 1.5))
        for k in range(10):
            seats.box((bx - 2.7 + k * 0.6, Y_DECK + 0.45, zb + 0.35), (0.48, 0.08, 0.45))
    put("Roof_Details", "Roof_Team_Bench_Shelters", shell, "ม้านั่งสำรองนักกีฬา (ซุ้มโปร่งแสง)")
    put("Roof_Details", "Roof_Team_Bench_Seats", seats, "ม้านั่งสำรองนักกีฬา")

    lane_w = TRACK_WIDTH_OSM / LANES
    ax_, bx_ = sorted((to_local(_a)[0], to_local(_b)[0]))
    start = Mesh("Mat_Line")
    for lx in (ax_ + 4.0, bx_ - 4.0):
        start.rect(lx, Y_LINE, Z_STRAIGHT - 0.3 - TRACK_WIDTH_OSM / 2, 0.08, TRACK_WIDTH_OSM)
    for k in range(LANES):                       # ลูกศรบอกลู่ (ลายเส้นสั้นตามแบบในรูป)
        zc = Z_STRAIGHT - 0.3 - lane_w * (k + 0.5)
        for lx in (ax_ + 8.0, bx_ - 8.0):
            start.rect(lx, Y_LINE, zc, 0.6, 0.08)
            start.rect(lx - 0.3, Y_LINE, zc + 0.15, 0.08, 0.3)
            start.rect(lx - 0.3, Y_LINE, zc - 0.15, 0.08, 0.3)
    put("Roof_Details", "Roof_Track_Markings", start, "เส้นสตาร์ทและเครื่องหมายลู่วิ่ง")


# ============================================================================
# Scene
# ============================================================================
def build_stadium(parts):
    """ตัวสนาม — สร้างในพิกัด local แล้วหมุน/เลื่อนด้วย node transform"""
    G = "Stadium_Complex"
    P = make_path(BPOLY)
    OUT = outward(P)
    IN = [mul(h, -1) for h in OUT]

    def put(sub_group, name, m, label=None, extra=None):
        if not m.empty:
            parts.append((f"{G}/{sub_group}", name, m,
                          {"part_th": label or part_label(name), "level": level_of(name), **(extra or {})}))

    def slab(name, mat, y0, y1, d=0.0):
        m = Mesh(mat)
        top, bot = ring_at(P, d, y1), ring_at(P, d, y0)
        m.fill(xz(top), y1, UP)
        m.fill(xz(bot), y0, mul(UP, -1))
        m.loft(bot, top, OUT)
        put("Building", name, m)

    def best(direction):
        return max(P, key=lambda p: p[2] * direction[0] + p[3] * direction[1])

    # ---- บันไดวนรูปตัว U ล้อมสนามหญ้าเล็ก (กรอบเหลือง: จุดถ่ายรูปยอดนิยม) ----
    # ตามภาพมุมสูง: แถบบันไดโค้งครึ่งวงกลม ผนังขาวทึบด้านนอก ปลายทั้งสองข้างชนตัวอาคาร
    # เริ่มจากพื้นดินที่ปลายหนึ่ง วนครึ่งรอบขึ้นไปถึงระดับสนามที่อีกปลาย
    q = min(P, key=lambda p: math.dist((p[0], p[1]), SPIRAL_AT))
    n_ = (q[2], q[3])
    t_ = (-n_[1], n_[0])
    R_IN, R_OUT, WALL_H = 5.5, 8.5, 1.1
    rc = (q[0] + n_[0] * 0.3, q[1] + n_[1] * 0.3)
    n_st = int(Y_DECK / 0.17)
    rise = Y_DECK / n_st

    def at(r, a, y):
        return (rc[0] + r * (t_[0] * math.cos(a) + n_[0] * math.sin(a)), y,
                rc[1] + r * (t_[1] * math.cos(a) + n_[1] * math.sin(a)))

    tread, wall, lawn = Mesh("Mat_Concrete"), Mesh("Mat_White"), Mesh("Mat_Grass")
    for k in range(n_st):
        a0, a1 = math.pi * k / n_st, math.pi * (k + 1) / n_st
        y = rise * (k + 1)
        top = [at(R_IN + 0.25, a0, y), at(R_OUT - 0.25, a0, y), at(R_OUT - 0.25, a1, y), at(R_IN + 0.25, a1, y)]
        tread.poly(top, UP)
        tread.poly([top[0], top[1], add(top[1], (0, -rise, 0)), add(top[0], (0, -rise, 0))],
                   (-(t_[0] * -math.sin(a0) + n_[0] * math.cos(a0)), 0, -(t_[1] * -math.sin(a0) + n_[1] * math.cos(a0))))
        tread.poly([add(p, (0, -0.35, 0)) for p in top], mul(UP, -1))
        # ผนังขาว: ด้านนอกทึบถึงพื้น, ด้านในเป็นราวกันตก
        for r, y_bot, sgn in ((R_OUT, 0.0, 1), (R_OUT - 0.25, y - 0.35, -1), (R_IN, y - 0.35, -1), (R_IN + 0.25, y - 0.35, 1)):
            pa, pb = at(r, a0, y_bot), at(r, a1, y_bot)
            qa, qb = at(r, a0, y + WALL_H), at(r, a1, y + WALL_H)
            am = (a0 + a1) / 2
            rad = (t_[0] * math.cos(am) + n_[0] * math.sin(am), 0, t_[1] * math.cos(am) + n_[1] * math.sin(am))
            wall.poly([pa, pb, qb, qa], mul(rad, sgn))
        for r0, r1 in ((R_OUT - 0.25, R_OUT), (R_IN, R_IN + 0.25)):      # สันผนัง
            wall.poly([at(r0, a0, y + WALL_H), at(r1, a0, y + WALL_H), at(r1, a1, y + WALL_H), at(r0, a1, y + WALL_H)], UP)
    # ใต้บันไดด้านใน: ผนังขาวลงถึงพื้นรอบสนามหญ้า
    for k in range(n_st):
        a0, a1 = math.pi * k / n_st, math.pi * (k + 1) / n_st
        am = (a0 + a1) / 2
        rad = (t_[0] * math.cos(am) + n_[0] * math.sin(am), 0, t_[1] * math.cos(am) + n_[1] * math.sin(am))
        y = rise * (k + 1) - 0.35
        wall.poly([at(R_IN, a0, 0), at(R_IN, a1, 0), at(R_IN, a1, y), at(R_IN, a0, y)], mul(rad, -1))
    lawn.fill([(p[0], p[2]) for p in [at(R_IN - 0.05, math.pi * i / 24, 0) for i in range(25)]], 0.06)
    put("Exterior_Stairs", "Spiral_Stair_Treads", tread, "บันไดวนรูปตัว U (จุดถ่ายรูปยอดนิยมของนักศึกษา)")
    put("Exterior_Stairs", "Spiral_Stair_Walls", wall, "บันไดวน · ผนังขาวโค้ง")
    put("Exterior_Stairs", "Spiral_Stair_Lawn", lawn, "บันไดวน · สนามหญ้าตรงกลาง")

    # ---- บันไดขึ้นทางเดินเท้า หน้าอาคาร (กรอบม่วง) ----
    fp = best(LOCAL_EAST)
    steps = Mesh("Mat_Concrete")
    n_k = 3
    for k in range(n_k):
        d = 0.2 + 0.35 * k
        ytop = WALK_Y * (n_k - k) / n_k
        cx, cz = fp[0] + fp[2] * d, fp[1] + fp[3] * d
        steps.beam((cx, 0, cz), (cx, ytop, cz), tangent(fp), 8.0, 0.36)
    put("Exterior_Stairs", "Steps_Front_Footway", steps)

    # ---- รอบอาคาร: ถนนวน, กระบะต้นไม้บนทางเดิน, สนามหญ้า+ต้นไม้ด้านหน้า, ทางม้าลายสีเหลือง (ตามรูปถ่ายด้านหน้า) ----
    ROAD_W, LAWN_W = 6.5, 6.0
    stair_c = rc
    road = Mesh("Mat_Road")
    r0, r1 = ring_at(P, 0.0, 0.055), ring_at(P, ROAD_W, 0.055)
    for i in range(len(P)):
        j = (i + 1) % len(P)
        mid = ((r0[i][0] + r1[j][0]) / 2, (r0[i][2] + r1[j][2]) / 2)
        if math.dist(mid, stair_c) < R_OUT + 1.0:
            continue
        road.poly([r0[i], r0[j], r1[j], r1[i]], UP)
    put("Surroundings", "Front_Road_Loop", road, "ถนนวนรอบอาคาร")

    def front_side(p):            # ด้านหน้า = ฝั่งตะวันออกเฉียงเหนือ (-Z) และมุมตะวันออก (ป้ายชื่อ)
        return p[3] < -0.6 or (p[2] * LOCAL_EAST[0] + p[3] * LOCAL_EAST[1]) > 0.85

    box_m, hedge = Mesh("Mat_Concrete"), Mesh("Mat_Hedge")
    lawn, trunk, crown = Mesh("Mat_Park"), Mesh("Mat_Wood"), Mesh("Mat_TreeCrown")
    l0, l1 = ring_at(P, ROAD_W, 0.06), ring_at(P, ROAD_W + LAWN_W, 0.06)
    last_box = last_tree = None
    for i, p in enumerate(P):
        if not front_side(p):
            continue
        j = (i + 1) % len(P)
        if front_side(P[j]):
            lawn.poly([l0[i], l0[j], l1[j], l1[i]], UP)
        x, z, nx, nz = p
        if (last_box is None or math.dist(last_box, (x, z)) > 11) and math.dist((x, z), stair_c) > R_OUT + 3:
            last_box = (x, z)
            c = (x - nx * 1.0, WALK_Y, z - nz * 1.0)
            box_m.beam(c, add(c, (0, 0.55, 0)), tangent(p), 4.5, 0.9)
            hedge.beam(add(c, (0, 0.55, 0)), add(c, (0, 1.05, 0)), tangent(p), 4.3, 0.75)
        if last_tree is None or math.dist(last_tree, (x, z)) > 9:
            last_tree = (x, z)
            tx, tz = x + nx * (ROAD_W + LAWN_W / 2), z + nz * (ROAD_W + LAWN_W / 2)
            trunk.cylinder(tx, 0, tz, 0.15, 2.4, seg=6)
            crown.cylinder(tx, 2.2, tz, 1.7, 2.4, seg=8)
            crown.fill([(tx + 1.7 * math.cos(a), tz + 1.7 * math.sin(a)) for a in
                        [2 * math.pi * k / 8 for k in range(8)]], 4.6)
    put("Surroundings", "Front_Walkway_Planters", box_m, "กระบะต้นไม้บนทางเดินด้านหน้า")
    put("Surroundings", "Front_Walkway_Hedges", hedge, "พุ่มไม้ในกระบะ")
    put("Surroundings", "Front_Lawn", lawn, "สนามหญ้าด้านหน้าอาคาร")
    put("Surroundings", "Front_Trees_Trunks", trunk, "ต้นไม้ด้านหน้าอาคาร")
    put("Surroundings", "Front_Trees_Crowns", crown, "ต้นไม้ด้านหน้าอาคาร")

    zebra = Mesh("Mat_Flag")
    for s in (1, -1):
        x = s * 90.0
        while not pip((x, ENT_Z), BPOLY):
            x -= s * 0.5
        for k in range(9):
            zz = ENT_Z - 4.0 + k * 1.0
            zebra.rect(x + s * (ROAD_W / 2 + 0.2), 0.065, zz, ROAD_W - 0.6, 0.5)
    put("Surroundings", "Front_Crossing_Yellow", zebra, "ทางม้าลายสีเหลืองหน้าทางรถเข้า-ออก")

    # ---- ตัวอาคาร (ชั้นเดียว + สนามบนหลังคา) ----
    m = Mesh("Mat_ParkFloor")
    m.fill(xz(ring_at(P, 0, 0.03)), 0.03)
    put("Building", "Parking_Floor", m, "พื้นลานจอดรถ")

    build_interior(put)

    cols, pil, mull = Mesh("Mat_Concrete"), Mesh("Mat_Concrete"), Mesh("Mat_Steel")
    last = None
    for p in P:
        x, z, nx, nz = p
        t = tangent(p)
        mull.beam((x - nx * 0.55, Y_DECK + H_CURB, z - nz * 0.55), (x - nx * 0.55, Y_SCREEN_TOP, z - nz * 0.55),
                  t, 0.08, 0.12)
        if last and math.dist(last, (x, z)) < 8:
            continue
        last = (x, z)
        cols.beam((x - nx * 2.5, 0, z - nz * 2.5), (x - nx * 0.4, Y_SLAB_BOTTOM, z - nz * 0.4), t, 0.6, 0.6, 1.0, 0.8)
        pil.beam((x - nx * 0.35, Y_DECK, z - nz * 0.35), (x - nx * 0.35, Y_SCREEN_TOP, z - nz * 0.35), t, 0.8, 0.7)
    put("Building", "Facade_Columns_Slanted", cols, "เสาคอนกรีตเอียงรอบอาคาร")
    slab("Slab_Roof_Deck", "Mat_Walkway", Y_SLAB_BOTTOM, Y_DECK)

    m = Mesh("Mat_Concrete")
    o0, o1 = ring_at(P, 0, Y_DECK), ring_at(P, 0, Y_DECK + H_CURB)
    i0, i1 = ring_at(P, -0.7, Y_DECK), ring_at(P, -0.7, Y_DECK + H_CURB)
    m.loft(o0, o1, OUT)
    m.loft(i0, i1, IN)
    m.loft(i1, o1, [UP] * len(P))
    put("Building", "Parapet_Roof", m, "ขอบคอนกรีตรอบสนาม")

    m = Mesh("Mat_GlassL2")
    m.loft(ring_at(P, -0.6, Y_DECK + H_CURB), ring_at(P, -0.6, Y_SCREEN_TOP), OUT)
    put("Building", "Screen_Glass", m, "ผนังกระจกรอบสนาม (กันลม/กันลูกบอล)")
    put("Building", "Screen_Mullions", mull, "ครีบกระจกรอบสนาม")
    put("Building", "Screen_Posts", pil, "เสาโครงผนังกระจกรอบสนาม")

    m = Mesh("Mat_Concrete")
    b0, b1 = ring_at(P, 0, Y_SCREEN_TOP), ring_at(P, 0, Y_SCREEN_TOP + 0.6)
    c0, c1 = ring_at(P, -0.9, Y_SCREEN_TOP), ring_at(P, -0.9, Y_SCREEN_TOP + 0.6)
    m.loft(b0, b1, OUT)
    m.loft(c0, c1, IN)
    m.loft(c1, b1, [UP] * len(P))
    m.loft(c0, b0, [mul(UP, -1)] * len(P))
    put("Building", "Screen_Top_Beam", m, "คานรับหลังคาโครงเหล็ก")

    sp = best(LOCAL_EAST)
    # ป้ายแดงอยู่ระดับผนังกระจก เหนือคานพื้นสนาม ตรงมุมโค้งด้านหน้า (ตามรูปถ่าย)
    m, txt = Mesh("Mat_SignRed"), Mesh("Mat_White")
    base = (sp[0] + sp[2] * 0.2, Y_DECK + 0.7, sp[1] + sp[3] * 0.2)
    m.beam(base, add(base, (0, 2.3, 0)), tangent(sp), 16, 0.3)
    f = (sp[0] + sp[2] * 0.38, sp[1] + sp[3] * 0.38)
    txt.beam((f[0], Y_DECK + 1.75, f[1]), (f[0], Y_DECK + 2.45, f[1]), tangent(sp), 13, 0.04)
    txt.beam((f[0], Y_DECK + 1.05, f[1]), (f[0], Y_DECK + 1.35, f[1]), tangent(sp), 10, 0.04)
    put("Building", "Sign_SportsScienceLab", m, "ป้ายชื่ออาคาร (Sports Science Laboratory Building)")
    put("Building", "Sign_SportsScienceLab_Text", txt, "ป้ายชื่ออาคาร (Sports Science Laboratory Building)")

    # ---- สนาม (ผังจริงจาก OSM) ----
    m = Mesh("Mat_Track")
    m.fill(TRACK, Y_TRACK)
    put("Sports_Field", "Track_Running", m)
    m = Mesh("Mat_Grass")
    m.fill(PITCH, Y_GRASS)
    put("Sports_Field", "Field_Grass", m)

    lane_w = TRACK_WIDTH_OSM / LANES
    m = Mesh("Mat_Line")
    ax, bx = sorted((to_local(_a)[0], to_local(_b)[0]))
    for k in range(LANES + 1):
        m.rect((ax + bx) / 2, Y_LINE, Z_STRAIGHT - 0.3 - k * lane_w, (bx - ax) - 6, 0.06)
    put("Sports_Field", "Track_Lane_Lines", m)

    m = Mesh("Mat_Line")
    hl, hw, t, y = FIELD_L / 2, FIELD_W / 2, 0.12, Y_LINE
    m.rect(FX, y, FZ + hw - t / 2, FIELD_L, t)
    m.rect(FX, y, FZ - hw + t / 2, FIELD_L, t)
    m.rect(FX + hl - t / 2, y, FZ, t, FIELD_W)
    m.rect(FX - hl + t / 2, y, FZ, t, FIELD_W)
    m.rect(FX, y, FZ, t, FIELD_W)
    m.ring(FX, y, FZ, 9.15 - t, 9.15)
    m.ring(FX, y, FZ, 0, 0.2, seg=12)
    for s in (1, -1):
        for depth, width in ((16.5, 40.32), (5.5, 18.32)):
            m.rect(FX + s * (hl - depth), y, FZ, t, width)
            m.rect(FX + s * (hl - depth / 2), y, FZ + width / 2, depth, t)
            m.rect(FX + s * (hl - depth / 2), y, FZ - width / 2, depth, t)
        spot = FX + s * (hl - 11)
        m.ring(spot, y, FZ, 0, 0.2, seg=12)
        a = math.acos(5.5 / 9.15)
        mid = math.pi if s > 0 else 0.0
        m.ring(spot, y, FZ, 9.15 - t, 9.15, mid - a, mid + a, seg=16)
    put("Sports_Field", "Field_Lines", m)

    for name, s in (("Goal_East", 1), ("Goal_West", -1)):
        g = Mesh("Mat_White")
        x = FX + s * (FIELD_L / 2 + 0.06)
        for dz in (3.66, -3.66):
            g.cylinder(x, Y_GRASS, FZ + dz, 0.06, 2.44)
        g.box((x, Y_GRASS + 2.44, FZ), (0.12, 0.12, 7.44))
        put("Sports_Field", name, g)
        net = Mesh("Mat_Net")
        xb = x + s * 1.5
        net.box((xb, Y_GRASS + 1.22, FZ), (0.02, 2.44, 7.32))
        net.box(((x + xb) / 2, Y_GRASS + 2.44, FZ), (1.5, 0.02, 7.32))
        for dz in (3.66, -3.66):
            net.box(((x + xb) / 2, Y_GRASS + 1.22, FZ + dz), (1.5, 2.44, 0.02))
        put("Sports_Field", name + "_Net", net)

    # อัฒจันทร์ยาวตลอดด้านตะวันตกเฉียงใต้ (+Z) ระหว่างบันไดขึ้นสนามทั้งสองข้าง
    z_front = FZ + FIELD_W / 2 + 2.5
    xs_s = list(frange(STAND_X0, STAND_X1, 2.0)) + [STAND_X1]
    depth = min(8.0, min(span_z(BPOLY, x)[1] for x in xs_s) - 1.5 - z_front)
    if depth > 2.0:
        length = STAND_X1 - STAND_X0
        xc = (STAND_X0 + STAND_X1) / 2
        steps = max(2, int(depth / 0.9))
        m, rail = Mesh("Mat_Stand"), Mesh("Mat_Steel")
        step_d = depth / steps
        for i in range(steps):
            h = 0.42 * (i + 1)
            m.box((xc, Y_DECK + h / 2, z_front + step_d * (i + 0.5)), (length, h, step_d))
        for x in frange(STAND_X0 + 10, STAND_X1 - 5, 20.0):    # ทางเดินขึ้นอัฒจันทร์ + ราวจับ
            rail.beam((x, Y_DECK + 1.0, z_front), (x, Y_DECK + 0.42 * steps + 1.0, z_front + depth), (1, 0, 0),
                      0.05, 0.05)
        put("Sports_Field", "Stand_Main", m, f"อัฒจันทร์ ({length:.0f} ม. x {steps} ขั้น)")
        put("Sports_Field", "Stand_Handrails", rail, "ราวจับอัฒจันทร์")

    # ---- หลังคาโค้ง ----
    STEPS, TH_MAX = 8, math.radians(80)
    y0 = Y_SCREEN_TOP + 0.6

    def profile(p, k):
        x, z, nx, nz = p
        s = max(0.0, nz) ** 2
        reach = CANOPY_REACH[0] + (CANOPY_REACH[1] - CANOPY_REACH[0]) * s
        rise = CANOPY_RISE[0] + (CANOPY_RISE[1] - CANOPY_RISE[0]) * s
        th = TH_MAX * k / STEPS
        d = -0.2 - reach * (1 - math.cos(th))
        return (x + nx * d, y0 + rise * math.sin(th), z + nz * d)

    rings = [[profile(p, k) for p in P] for k in range(STEPS + 1)]
    glass, ribs, purl = Mesh("Mat_CanopyGlass"), Mesh("Mat_Steel"), Mesh("Mat_Steel")
    for k in range(STEPS):
        glass.loft(rings[k], rings[k + 1], IN)
    for i, p in enumerate(P):
        for k in range(STEPS):
            ribs.beam(rings[k][i], rings[k + 1][i], tangent(p), 0.25, 0.4)
    for k in (0, 3, 6, STEPS):
        for i in range(len(P)):
            purl.beam(rings[k][i], rings[k][(i + 1) % len(P)], UP, 0.15, 0.15)
    put("Canopy", "Canopy_Ribs", ribs)
    put("Canopy", "Canopy_Purlins", purl)
    put("Canopy", "Canopy_Glass", glass)

    # ---- อุปกรณ์ ----
    cp = best((0.7, 0.7))
    sbx, sbz = cp[0] - cp[2] * 6, cp[1] - cp[3] * 6
    f = norm((FX - sbx, 0, FZ - sbz))
    side = (-f[2], 0, f[0])
    frame, screen = Mesh("Mat_Steel"), Mesh("Mat_Screen")
    for sgn in (1, -1):
        b0 = add((sbx, Y_DECK, sbz), mul(side, sgn * 4))
        frame.beam(b0, add(b0, (0, 10.5, 0)), side, 0.4, 0.4)
    screen.beam((sbx, Y_DECK + 6, sbz), (sbx, Y_DECK + 10.5, sbz), side, 9, 0.5)
    put("Equipment", "Scoreboard_Frame", frame)
    put("Equipment", "Scoreboard_Screen", screen)

    for i, (dx, dz) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1)), start=1):
        p = best((dx, dz))
        px, pz = p[0] - p[2] * 1.5, p[1] - p[3] * 1.5
        pole, lamp = Mesh("Mat_Steel"), Mesh("Mat_Lamp")
        pole.cylinder(px, Y_DECK, pz, 0.4, LIGHT_H, seg=10)
        lamp.box((px - p[2], Y_DECK + LIGHT_H + 1.0, pz - p[3]), (3.0, 2.0, 3.0))
        put("Equipment", f"Floodlight_{i:02d}_Pole", pole)
        put("Equipment", f"Floodlight_{i:02d}_Lamp", lamp)


def safe_name(s):
    s = re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")
    return s[:40] or "Unnamed"


def building_meta(e, levels, estimated):
    t = e.get("tags", {})
    btype = t.get("building", "yes")
    name_th = t.get("name:th") or t.get("name") or ""
    name_en = t.get("name:en") or t.get("alt_name:en") or ""
    m = re.search(r"อาคาร\s*(\d+)", name_th)
    if m:
        node = f"Bldg_{m.group(1)}"
    elif name_en:
        node = safe_name(name_en)
    elif t.get("amenity") == "food_court":
        node = "Canteen"
    else:
        node = f"Building_{e['id']}"
    name_th = name_th or name_en
    facts = []
    for key, label in (("amenity", "สิ่งอำนวยความสะดวก"), ("leisure", "ประเภทกีฬา"), ("operator", "ผู้ดูแล"),
                       ("shop", "ร้านค้า"), ("office", "สำนักงาน"), ("grades", "ระดับชั้น")):
        if key in t:
            facts.append(f"{label}: {t[key]}")
    if "addr:street" in t:
        facts.append(f"ที่อยู่: {t.get('addr:housenumber', '')} {t['addr:street']}".strip())
    info = {
        "kind": "building",
        "name_th": name_th or TYPE_TH.get(btype, "อาคาร") + " (ไม่มีชื่อใน OSM)",
        "name_en": name_en,
        "type_th": TYPE_TH.get(btype, btype),
        "levels": levels,
        "height_m": None,
        "height_source": "ประมาณจากรูปถ่าย/แผนที่มหาลัย" if estimated else "OpenStreetMap (building:levels)",
        "facts": facts,
        "osm_id": e["id"],
        "source": "รูปทรงผัง ชื่อ และตำแหน่ง: OpenStreetMap",
    }
    return node, info, btype


BLDG_PALETTE = ["Mat_BldgWhite", "Mat_BldgCream", "Mat_BldgGrey", "Mat_BldgBeige", "Mat_BldgWhite",
                "Mat_BldgBlueGrey", "Mat_BldgSand", "Mat_BldgBrick", "Mat_BldgCream"]
BLDG_POLYS = []          # ผังอาคารรอบ ๆ (world) ไว้กันไม่ให้ปลูกต้นไม้ทับ
ROAD_SEGS = []           # (a, b, ครึ่งความกว้าง, ประเภท) ไว้กันต้นไม้ลงถนน + วางเสาไฟ


def build_surroundings(parts):
    used = set()
    for e in BUILD_ELS:
        t = e.get("tags", {})
        if "building" not in t or e["id"] == STADIUM_WAY or len(e.get("geometry", [])) < 4:
            continue
        poly = poly_of(e)
        cx, cz = sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)
        if math.hypot(cx, cz) > RADIUS or len(poly) < 3:
            continue
        btype = t.get("building", "yes")
        if "building:levels" in t:
            levels, est = int(float(t["building:levels"])), False
        elif e["id"] in LEVEL_ESTIMATES:
            levels, est = LEVEL_ESTIMATES[e["id"]], True
        else:
            levels, est = DEFAULT_LEVELS.get(btype, 2), True
        node, info, btype = building_meta(e, levels, est)
        while node in used:
            node += "_b"
        used.add(node)
        if btype == "industrial":
            h, body_mat, roof_mat = levels * 4.5, "Mat_BldgIndustrial", "Mat_RoofMetal"
        elif btype == "carport":
            h, body_mat, roof_mat = 4.0, "Mat_BldgGrey", "Mat_RoofMetal"
        elif btype in ("house", "temple"):
            h, body_mat, roof_mat = levels * 3.2 + (3 if btype == "temple" else 0), "Mat_BldgCream", "Mat_RoofTile"
        elif btype == "dormitory":
            h, body_mat, roof_mat = levels * FLOOR_H, "Mat_BldgCream", "Mat_RoofFlat"
        else:
            h = levels * FLOOR_H + 0.8
            body_mat = BLDG_PALETTE[e["id"] % len(BLDG_PALETTE)]
            roof_mat = "Mat_RoofFlat"
        info["height_m"] = round(h, 1)
        BLDG_POLYS.append(poly)
        info["footprint_m"] = footprint(poly)
        grp = f"Surroundings/{node}"

        body, roof, win = Mesh(body_mat), Mesh(roof_mat), Mesh("Mat_Window")
        n = len(poly)
        for i in range(n):
            a, b = poly[i], poly[(i + 1) % n]
            nx, nz = edge_normal(a, b, poly)
            body.poly([(a[0], 0, a[1]), (b[0], 0, b[1]), (b[0], h, b[1]), (a[0], h, a[1])], (nx, 0, nz))
            elen = math.dist(a, b)
            if levels >= 2 and btype not in ("industrial", "carport", "house", "temple") and elen > 4:
                ux, uz = (b[0] - a[0]) / elen, (b[1] - a[1]) / elen
                a2 = (a[0] + ux * 0.8 + nx * 0.05, a[1] + uz * 0.8 + nz * 0.05)
                b2 = (b[0] - ux * 0.8 + nx * 0.05, b[1] - uz * 0.8 + nz * 0.05)
                for f in range(levels):
                    y0, y1 = f * FLOOR_H + 1.0, f * FLOOR_H + 2.5
                    if y1 > h - 0.4:
                        break
                    win.poly([(a2[0], y0, a2[1]), (b2[0], y0, b2[1]), (b2[0], y1, b2[1]), (a2[0], y1, a2[1])],
                             (nx, 0, nz))
        roof.fill(poly, h)
        parts.append((grp, f"{node}_Body", body, None))
        parts.append((grp, f"{node}_Roof", roof, None))
        if not win.empty:
            parts.append((grp, f"{node}_Windows", win, None))
        if btype == "dormitory":
            acc = Mesh("Mat_Accent")
            for i in range(n):
                a, b = poly[i], poly[(i + 1) % n]
                nx, nz = edge_normal(a, b, poly)
                acc.poly([(a[0] + nx * 0.08, h - 2.5, a[1] + nz * 0.08), (b[0] + nx * 0.08, h - 2.5, b[1] + nz * 0.08),
                          (b[0] + nx * 0.08, h, b[1] + nz * 0.08), (a[0] + nx * 0.08, h, a[1] + nz * 0.08)],
                         (nx, 0, nz))
            parts.append((grp, f"{node}_RoofBand", acc, None))
        GROUP_META[grp] = {"extras": info}


PARK_POLYS = []


def offset_run(run, d):
    out = []
    for i, p in enumerate(run):
        a, b = run[max(i - 1, 0)], run[min(i + 1, len(run) - 1)]
        l = math.dist(a, b) or 1.0
        out.append((p[0] - (b[1] - a[1]) / l * d, p[1] + (b[0] - a[0]) / l * d))
    return out


def dashes(m, run, width, dash, period, y):
    """เส้นประตามแนว run: ยาว dash ทุก ๆ period เมตร"""
    s = 0.0
    for a, b in zip(run, run[1:]):
        l = math.dist(a, b)
        t = (-s) % period
        while t < l:
            t1 = min(t + dash, l)
            p0 = (a[0] + (b[0] - a[0]) * t / l, a[1] + (b[1] - a[1]) * t / l)
            p1 = (a[0] + (b[0] - a[0]) * t1 / l, a[1] + (b[1] - a[1]) * t1 / l)
            if t1 - t > 0.3:
                m.ribbon([p0, p1], width, y)
            t += period
        s += l


def build_context(parts):
    m = Mesh("Mat_Ground")
    m.rect(0, 0, 0, 2 * GROUND_HALF, 2 * GROUND_HALF)
    parts.append(("Site", "Ground", m, None))

    def inside(p):
        return abs(p[0]) < GROUND_HALF - 1 and abs(p[1]) < GROUND_HALF - 1

    roads, foot, water, park = Mesh("Mat_Road"), Mesh("Mat_Footway"), Mesh("Mat_Water"), Mesh("Mat_Park")
    lines = Mesh("Mat_RoadLine")
    widths = {"primary": 10.5, "primary_link": 6.0, "secondary": 9.0, "tertiary": 8.0, "residential": 6.0,
              "service": 4.5, "unclassified": 6.0}
    for e in CTX_ELS:
        t = e.get("tags", {})
        pts = [proj(p) for p in e.get("geometry", [])]
        pts_in = [p for p in pts if inside(p)]
        if len(pts_in) < 2:
            continue
        # ตัดเฉพาะช่วงที่อยู่ในกรอบ (แบ่งเป็นท่อน ๆ)
        runs, cur = [], []
        for p in pts:
            if inside(p):
                cur.append(p)
            else:
                if len(cur) > 1:
                    runs.append(cur)
                cur = []
        if len(cur) > 1:
            runs.append(cur)
        hw = t.get("highway")
        for run in runs:
            if hw in ("footway", "path", "pedestrian", "steps", "cycleway"):
                foot.ribbon(run, 1.8, 0.05)
                ROAD_SEGS.extend((a, b, 0.9, "foot") for a, b in zip(run, run[1:]))
            elif hw:
                w = widths.get(hw, 4.5)
                if t.get("service") in ("driveway", "parking_aisle"):
                    w = 3.5
                if "lanes" in t and hw == "primary":
                    w = int(t["lanes"]) * 3.3
                roads.ribbon(run, w, 0.04)
                ROAD_SEGS.extend((a, b, w / 2, hw) for a, b in zip(run, run[1:]))
                if hw in ("primary", "secondary", "tertiary", "residential", "unclassified") and w >= 6:
                    dashes(lines, run, 0.15, 3.0, 9.0, 0.06)                 # เส้นประกึ่งกลางถนน
                    if hw in ("primary", "secondary"):
                        for side in (-1, 1):
                            lines.ribbon(offset_run(run, side * (w / 2 - 0.5)), 0.15, 0.06)   # เส้นขอบทาง
            elif t.get("waterway") in ("canal", "river", "stream", "drain", "ditch"):
                ww = 8.0 if t.get("waterway") == "canal" else 3.0
                water.ribbon(run, ww, 0.03)
                ROAD_SEGS.extend((a, b, ww / 2, "water") for a, b in zip(run, run[1:]))
        if (t.get("natural") == "water" or t.get("leisure") == "park" or t.get("landuse") == "grass") and \
                len(pts) > 3 and all(inside(p) for p in pts):
            poly = pts[:-1] if math.dist(pts[0], pts[-1]) < 0.01 else pts
            (water if t.get("natural") == "water" else park).fill(poly, 0.02)
            if t.get("natural") != "water":
                PARK_POLYS.append(poly)
    for name, m in (("Roads", roads), ("Road_Markings", lines), ("Footways", foot), ("Water_Canals", water),
                    ("Parks", park)):
        if not m.empty:
            parts.append(("Site", name, m, None))


GROUP_META = {}
INSTANCED = []
GREENERY = []           # (group, name, [Mesh ...], [(x, y, z, yaw, sxz, sy) ...]) → EXT_mesh_gpu_instancing


class Grid:
    """ตารางค้นหาเชิงพื้นที่แบบง่าย (cell 20 ม.)"""
    def __init__(self, cell=20.0):
        self.cell, self.cells = cell, {}

    def keys(self, x0, z0, x1, z1):
        c = self.cell
        for i in range(int(math.floor(x0 / c)), int(math.floor(x1 / c)) + 1):
            for j in range(int(math.floor(z0 / c)), int(math.floor(z1 / c)) + 1):
                yield (i, j)

    def add(self, item, x0, z0, x1, z1):
        for k in self.keys(x0, z0, x1, z1):
            self.cells.setdefault(k, []).append(item)

    def near(self, x, z):
        return self.cells.get((int(math.floor(x / self.cell)), int(math.floor(z / self.cell))), ())


def icosa(m, cx, cy, cz, r, sy=1.0):
    t = (1 + 5 ** 0.5) / 2
    v = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
         (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    k = r / math.hypot(1, t)
    v = [(cx + x * k, cy + y * k * sy, cz + z * k) for x, y, z in v]
    faces = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2),
             (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11),
             (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    for f in faces:
        pts = [v[i] for i in f]
        c = tuple(sum(q[i] for q in pts) / 3 for i in range(3))
        m.poly(pts, sub(c, (cx, cy, cz)))


def build_greenery(parts):
    """ต้นไม้ริมถนน/สวน/พื้นที่ว่าง + เสาไฟถนน (instanced)"""
    rnd = random.Random(42)
    # กรอบตัวสนาม + ลานหน้าอาคาร (local) ห้ามปลูก
    lx0 = lz0 = 1e9
    lx1 = lz1 = -1e9
    for g, _, m, _ in parts:
        if g.startswith("Stadium_Complex"):
            for x, _, z in m.pos:
                lx0, lx1, lz0, lz1 = min(lx0, x), max(lx1, x), min(lz0, z), max(lz1, z)

    def in_stadium(p, pad):
        x, z = to_local(p)
        return lx0 - pad < x < lx1 + pad and lz0 - pad < z < lz1 + pad

    roads, bldgs, taken = Grid(), Grid(), Grid(8.0)
    for seg in ROAD_SEGS:
        (a, b, hw, _) = seg
        r = hw + 3
        roads.add(seg, min(a[0], b[0]) - r, min(a[1], b[1]) - r, max(a[0], b[0]) + r, max(a[1], b[1]) + r)
    for poly in BLDG_POLYS:
        xs, zs = [q[0] for q in poly], [q[1] for q in poly]
        bldgs.add(poly, min(xs) - 4, min(zs) - 4, max(xs) + 4, max(zs) + 4)

    def clear(p, road_pad, bldg_pad, spacing):
        if max(abs(p[0]), abs(p[1])) > GROUND_HALF - 6 or in_stadium(p, 4):
            return False
        for a, b, hw, _ in roads.near(*p):
            if dist_seg(p, a, b) < hw + road_pad:
                return False
        for poly in bldgs.near(*p):
            if pip(p, poly) or min(dist_seg(p, poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly))) < bldg_pad:
                return False
        for q in taken.near(*p):
            if math.dist(p, q) < spacing:
                return False
        return True

    trees = []

    def plant(p, road_pad=1.2, bldg_pad=3.0, spacing=4.5):
        if clear(p, road_pad, bldg_pad, spacing):
            taken.add(p, p[0] - 5, p[1] - 5, p[0] + 5, p[1] + 5)
            trees.append(p)

    lamps = []
    # 1) ริมถนน (สองข้าง) ทุก ~11 ม. + เสาไฟถนนทุก ~32 ม. บนถนนสายหลัก
    for (a, b, hw, kind) in ROAD_SEGS:
        if kind in ("foot", "water"):
            continue
        l = math.dist(a, b)
        if l < 2:
            continue
        ux, uz = (b[0] - a[0]) / l, (b[1] - a[1]) / l
        t = rnd.uniform(0, 11)
        while t < l:
            for side in (-1, 1):
                off = hw + rnd.uniform(2.2, 3.5)
                plant((a[0] + ux * t - uz * off * side, a[1] + uz * t + ux * off * side), road_pad=1.6)
            t += rnd.uniform(9, 13)
        if kind != "service" or hw >= 2.2:
            t = 16.0
            while t < l:
                side = 1 if int(t // 32) % 2 else -1
                off = hw + 0.8
                p = (a[0] + ux * t - uz * off * side, a[1] + uz * t + ux * off * side)
                if not in_stadium(p, 2) and max(abs(p[0]), abs(p[1])) < GROUND_HALF - 4:
                    lamps.append((p, (uz * side, -ux * side)))       # หันหัวโคมเข้าหาถนน
                t += 32.0
    # 2) สวน/สนามหญ้าใน OSM: ปลูกถี่
    for poly in PARK_POLYS:
        xs, zs = [q[0] for q in poly], [q[1] for q in poly]
        for x in frange(min(xs), max(xs), 9.0):
            for z in frange(min(zs), max(zs), 9.0):
                p = (x + rnd.uniform(-3, 3), z + rnd.uniform(-3, 3))
                if pip(p, poly) and rnd.random() < 0.7:
                    plant(p)
    # 3) พื้นที่ว่างทั่วไป: กระจายห่าง ๆ แบบสุ่ม (ลักษณะวิทยาเขตที่มีต้นไม้แทรก)
    for x in frange(-GROUND_HALF, GROUND_HALF, 16.0):
        for z in frange(-GROUND_HALF, GROUND_HALF, 16.0):
            if rnd.random() < 0.42:
                plant((x + rnd.uniform(-6, 6), z + rnd.uniform(-6, 6)), road_pad=2.0, bldg_pad=4.0, spacing=6.0)

    # ต้นไม้ 3 แบบ (สีใบต่างกัน) — เรขาคณิตชุดเดียว วางซ้ำด้วย instancing
    for k, leaf in enumerate(("Mat_Leaf_A", "Mat_Leaf_B", "Mat_Leaf_C")):
        trunk, crown = Mesh("Mat_Trunk"), Mesh(leaf)
        trunk.cylinder(0, 0, 0, 0.2, 2.6, seg=6)
        if k == 2:                                       # ทรงสูงชะลูด
            icosa(crown, 0, 3.6, 0, 1.5, sy=1.6)
            icosa(crown, 0, 5.2, 0, 1.0, sy=1.4)
        else:                                            # ทรงพุ่มกว้าง (ก้ามปู/หูกวาง)
            icosa(crown, 0, 3.4, 0, 2.1, sy=0.8)
            icosa(crown, 0.9, 4.1, 0.4, 1.5, sy=0.85)
            icosa(crown, -0.8, 4.0, -0.6, 1.4, sy=0.85)
        inst = [(p[0], 0.0, p[1], rnd.uniform(0, 2 * math.pi), rnd.uniform(0.8, 1.45), rnd.uniform(0.85, 1.25))
                for i, p in enumerate(trees) if i % 3 == k]
        INSTANCED.append(("Site", f"Trees_{'ABC'[k]}", [trunk, crown], inst))
    pole, head = Mesh("Mat_PoleDark"), Mesh("Mat_StreetLamp")
    pole.cylinder(0, 0, 0, 0.09, 7.5, seg=6)
    pole.box((0.9, 7.45, 0), (1.8, 0.1, 0.1))
    head.box((1.75, 7.35, 0), (0.7, 0.16, 0.32))
    INSTANCED.append(("Site", "Street_Lamps", [pole, head],
                      [(p[0], 0.0, p[1], math.atan2(-d[1], d[0]), 1.0, 1.0) for p, d in lamps]))
    return len(trees), len(lamps)


def build_scene():
    parts = []
    build_context(parts)
    build_surroundings(parts)
    build_stadium(parts)
    GREENERY.extend(build_greenery(parts))
    STADIUM_INFO["footprint_m"] = footprint(S_WORLD)
    half = THETA / 2
    GROUP_META["Stadium_Complex"] = {
        "translation": [T_ORIGIN[0], 0.0, T_ORIGIN[1]],
        "rotation": [0.0, math.sin(half), 0.0, math.cos(half)],
        "extras": STADIUM_INFO,
    }
    return parts


# ============================================================================
# glTF 2.0 binary (.glb) writer
# ============================================================================
def write_glb(parts, path):
    bin_data = bytearray()
    buffer_views, accessors, meshes, nodes = [], [], [], []
    group_nodes, top_groups = {}, []

    def add_view(data, target):
        while len(bin_data) % 4:
            bin_data.append(0)
        buffer_views.append({"buffer": 0, "byteOffset": len(bin_data), "byteLength": len(data), "target": target})
        bin_data.extend(data)
        return len(buffer_views) - 1

    def get_group(gpath):
        if gpath in group_nodes:
            return group_nodes[gpath]
        node = {"name": gpath.split("/")[-1], "children": []}
        meta = GROUP_META.get(gpath, {})
        for k in ("translation", "rotation", "extras"):
            if k in meta:
                node[k] = meta[k]
        nodes.append(node)
        idx = len(nodes) - 1
        group_nodes[gpath] = idx
        if "/" in gpath:
            nodes[get_group(gpath.rsplit("/", 1)[0])]["children"].append(idx)
        else:
            top_groups.append(idx)
        return idx

    for group, name, m, extras in parts:
        if m.empty:
            continue
        flat_p = [c for p in m.pos for c in p]
        flat_n = [c for n in m.nrm for c in n]
        vp = add_view(struct.pack(f"<{len(flat_p)}f", *flat_p), 34962)
        vn = add_view(struct.pack(f"<{len(flat_n)}f", *flat_n), 34962)
        vi = add_view(struct.pack(f"<{len(m.idx)}I", *m.idx), 34963)
        accessors.append({"bufferView": vp, "componentType": 5126, "count": len(m.pos), "type": "VEC3",
                          "min": [min(p[i] for p in m.pos) for i in range(3)],
                          "max": [max(p[i] for p in m.pos) for i in range(3)]})
        accessors.append({"bufferView": vn, "componentType": 5126, "count": len(m.nrm), "type": "VEC3"})
        accessors.append({"bufferView": vi, "componentType": 5125, "count": len(m.idx), "type": "SCALAR"})
        a = len(accessors)
        meshes.append({"name": name, "primitives": [{"attributes": {"POSITION": a - 3, "NORMAL": a - 2},
                                                     "indices": a - 1, "material": MAT_INDEX[m.material]}]})
        node = {"name": name, "mesh": len(meshes) - 1}
        if extras:
            node["extras"] = extras
        nodes.append(node)
        mesh_node = len(nodes) - 1
        nodes[get_group(group)]["children"].append(mesh_node)

    for group, name, prims, inst in INSTANCED:
        if not inst:
            continue
        prim_list = []
        for m in prims:
            flat_p = [c for p in m.pos for c in p]
            flat_n = [c for n in m.nrm for c in n]
            vp = add_view(struct.pack(f"<{len(flat_p)}f", *flat_p), 34962)
            vn = add_view(struct.pack(f"<{len(flat_n)}f", *flat_n), 34962)
            vi = add_view(struct.pack(f"<{len(m.idx)}I", *m.idx), 34963)
            accessors.append({"bufferView": vp, "componentType": 5126, "count": len(m.pos), "type": "VEC3",
                              "min": [min(p[i] for p in m.pos) for i in range(3)],
                              "max": [max(p[i] for p in m.pos) for i in range(3)]})
            accessors.append({"bufferView": vn, "componentType": 5126, "count": len(m.nrm), "type": "VEC3"})
            accessors.append({"bufferView": vi, "componentType": 5125, "count": len(m.idx), "type": "SCALAR"})
            a = len(accessors)
            prim_list.append({"attributes": {"POSITION": a - 3, "NORMAL": a - 2}, "indices": a - 1,
                              "material": MAT_INDEX[m.material]})
        meshes.append({"name": name, "primitives": prim_list})
        attrs = {}
        for key, typ, vals in (
                ("TRANSLATION", "VEC3", [c for x, y, z, *_ in inst for c in (x, y, z)]),
                ("ROTATION", "VEC4", [c for *_, yaw, _, _ in inst
                                      for c in (0.0, math.sin(yaw / 2), 0.0, math.cos(yaw / 2))]),
                ("SCALE", "VEC3", [c for *_, sxz, sy in inst for c in (sxz, sxz * sy, sxz)])):
            v = add_view(struct.pack(f"<{len(vals)}f", *vals), None)
            buffer_views[v].pop("target")
            accessors.append({"bufferView": v, "componentType": 5126, "count": len(inst), "type": typ})
            attrs[key] = len(accessors) - 1
        nodes.append({"name": name, "mesh": len(meshes) - 1, "extras": {"instances": len(inst)},
                      "extensions": {"EXT_mesh_gpu_instancing": {"attributes": attrs}}})
        nodes[get_group(group)]["children"].append(len(nodes) - 1)

    nodes.append({"name": "KMUTNB_SportsScience_Area", "children": top_groups,
                  "extras": {"origin_lat": LAT0, "origin_lon": LON0, "axes": "X=east, Y=up, -Z=north, metres",
                             "attribution": "Map data © OpenStreetMap contributors (ODbL)"}})

    materials = []
    for name, d in MATERIALS.items():
        mat = {"name": name, "pbrMetallicRoughness": {"baseColorFactor": d["color"],
                                                      "metallicFactor": d.get("metal", 0.0),
                                                      "roughnessFactor": d["rough"]}}
        if d.get("blend"):
            mat["alphaMode"] = "BLEND"
            mat["doubleSided"] = True
        if "emissive" in d:
            mat["emissiveFactor"] = d["emissive"]
        materials.append(mat)

    gltf = {"asset": {"version": "2.0", "generator": "make_stadium.py",
                      "copyright": "Map data © OpenStreetMap contributors (ODbL)"},
            "scene": 0, "scenes": [{"name": "KMUTNB_SportsScience_Area", "nodes": [len(nodes) - 1]}],
            "nodes": nodes, "meshes": meshes, "materials": materials,
            "accessors": accessors, "bufferViews": buffer_views, "buffers": [{"byteLength": len(bin_data)}]}
    if any(inst for *_, inst in INSTANCED):
        gltf["extensionsUsed"] = ["EXT_mesh_gpu_instancing"]
    json_bytes = json.dumps(gltf, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    json_bytes += b" " * ((4 - len(json_bytes) % 4) % 4)
    while len(bin_data) % 4:
        bin_data.append(0)
    total = 12 + 8 + len(json_bytes) + 8 + len(bin_data)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total))
        f.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
        f.write(json_bytes)
        f.write(struct.pack("<II", len(bin_data), 0x004E4942))
        f.write(bin_data)
    return total


if __name__ == "__main__":
    parts = build_scene()
    size = write_glb(parts, os.path.join(HERE, "stadium_kmutnb.glb"))
    tris = sum(len(m.idx) // 3 for *_, m, _ in [(p[0], p[1], p[2], p[3]) for p in parts])
    nb = sum(1 for g in GROUP_META if g.startswith("Surroundings/"))
    print(f"stadium_kmutnb.glb: {len(parts)} mesh nodes, {tris:,} triangles, {size / 1024:.0f} KB")
    print(f"อาคารรอบ ๆ จาก OSM: {nb} หลัง (รัศมี {RADIUS:.0f} ม.)")
    print(f"ต้นไม้ {GREENERY[0]} ต้น, เสาไฟถนน {GREENERY[1]} ต้น (instanced)")
    print(f"สนามหมุน {math.degrees(THETA):.1f}° | สนามหญ้า {FIELD_L:.0f}x{FIELD_W:.0f} ม. | "
          f"อาคารสนาม convex={is_convex(BPOLY)}")
