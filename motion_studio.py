# -*- coding: utf-8 -*-
"""Sovereign Motion Studio - mesin rig & animasi karakter manusia 2D.

Modul khusus pembuat animasi/gerakan: kerangka (rig) tubuh manusia penuh dengan
sendi bahu/siku/pinggul/lutut, perpustakaan klip gerakan (idle, jalan masuk,
bicara dengan gerakan tangan, melambai, menunjuk, mendengar), interpolasi
keyframe halus, shading cel, dan penyesuaian warna per tema visual.
"""
import hashlib
import math

from PIL import Image, ImageDraw, ImageEnhance, ImageOps

# ------------------------------------------------------------------ math helpers

def _clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def _smooth(x):
    x = _clamp(x)
    return x * x * (3.0 - 2.0 * x)


def _ease_out(x):
    x = _clamp(x)
    return 1.0 - (1.0 - x) ** 3


def _h32(name):
    return int(hashlib.md5(("sovereign:" + str(name or "").strip().lower()).encode("utf-8")).hexdigest()[:8], 16)


def _mixc(a, b, t):
    return (int(round(a[0] + (b[0] - a[0]) * t)), int(round(a[1] + (b[1] - a[1]) * t)),
            int(round(a[2] + (b[2] - a[2]) * t)))


def _dark(c, amt=0.25):
    return _mixc(c, (10, 8, 14), amt)


def _light(c, amt=0.22):
    return _mixc(c, (255, 255, 255), amt)


# ------------------------------------------------------------------ actor look

_SKINS = [(247, 214, 184), (242, 204, 170), (232, 188, 148), (214, 168, 128), (250, 224, 198), (222, 178, 140)]
_HAIRS = [(26, 22, 22), (44, 32, 26), (60, 42, 30), (32, 30, 36), (78, 54, 38), (18, 18, 20)]
_SHIRTS = [(40, 72, 128), (22, 118, 118), (146, 48, 62), (198, 142, 42), (60, 112, 72), (76, 84, 108),
           (112, 64, 132), (34, 94, 152), (178, 76, 46), (54, 60, 76)]
_PANTS = [(42, 48, 68), (54, 58, 64), (66, 54, 46), (38, 46, 60), (72, 76, 88)]
_SHOES = [(38, 32, 30), (60, 42, 32), (32, 34, 40), (140, 130, 120)]

_PROF_CACHE = {}


def actor_profile(actor, idx=0):
    name = actor.get("name") if isinstance(actor, dict) else str(actor or "")
    gender = str((actor.get("gender") if isinstance(actor, dict) else "") or "").strip().lower()
    key = ((name or "").strip().lower(), gender)
    hit = _PROF_CACHE.get(key)
    if hit:
        return hit
    h = _h32(name or ("actor%d" % idx))
    female = gender in ("wanita", "perempuan", "female", "f", "w")
    if female:
        hair_style = "long" if ((h >> 5) % 3) else "bun"
        build = {"shoulder": 0.90, "waist": 0.90, "hip": 1.07}
    else:
        hair_style = "short"
        build = {"shoulder": 1.03, "waist": 1.00, "hip": 0.96}
    prof = {
        "name": name or "Tokoh", "female": female,
        "skin": _SKINS[h % len(_SKINS)],
        "hair": _HAIRS[(h >> 3) % len(_HAIRS)],
        "hair_style": hair_style,
        "shirt": _SHIRTS[(h >> 7) % len(_SHIRTS)],
        "pants": _PANTS[(h >> 11) % len(_PANTS)],
        "shoes": _SHOES[(h >> 13) % len(_SHOES)],
        "sleeve": "short" if ((h >> 15) % 2) else "long",
        "scale": 0.965 + ((h >> 17) % 5) * 0.016,
        "build": build,
        "seed": h % 997,
    }
    _PROF_CACHE[key] = prof
    return prof


# ------------------------------------------------------------------ theme grading

_STYLE_TABLE = {
    #            sat  bright contrast gray  tint             outline            grow
    "horror":   (0.92, 0.84, 1.06, False, (0.98, 0.84, 0.84), (212, 32, 42), 0.0032),
    "cinematic": (1.02, 1.00, 1.04, False, (1.04, 1.00, 0.94), (255, 214, 150), 0.0022),
    "stickman": (0.28, 1.16, 0.94, False, (1.00, 1.00, 1.00), (44, 44, 52), 0.0030),
    "anime":    (1.14, 1.05, 1.00, False, (1.00, 1.00, 1.00), (34, 28, 56), 0.0030),
    "cyber":    (1.04, 0.98, 1.06, False, (0.88, 0.96, 1.12), (0, 240, 255), 0.0042),
    "synth":    (0.96, 1.00, 1.03, False, (1.06, 0.90, 1.08), (255, 84, 186), 0.0042),
    "noir":     (0.00, 0.94, 1.12, True,  (1.00, 1.00, 1.00), None, 0.0),
    "sepia":    (0.32, 0.99, 1.02, False, (1.08, 0.98, 0.82), None, 0.0),
    "fairy":    (1.04, 1.02, 1.00, False, (1.01, 1.00, 1.03), (255, 208, 110), 0.0028),
    "cartoon":  (1.10, 1.04, 1.00, False, (1.00, 1.00, 1.00), (255, 255, 255), 0.0036),
    "hud":      (0.82, 0.98, 1.05, False, (0.82, 1.00, 1.05), (54, 224, 255), 0.0036),
    "chalk":    (0.55, 1.14, 0.95, False, (0.96, 1.02, 0.96), (244, 244, 232), 0.0028),
    "burst":    (1.04, 1.02, 1.06, False, (1.06, 1.00, 0.90), (255, 196, 0), 0.0036),
    "news":     (1.00, 1.00, 1.03, False, (1.00, 1.00, 1.00), (255, 255, 255), 0.0028),
    "space":    (0.95, 0.96, 1.03, False, (0.90, 0.94, 1.10), (140, 150, 255), 0.0038),
    "gold":     (1.00, 1.00, 1.03, False, (1.08, 1.00, 0.86), (255, 196, 60), 0.0036),
    "matrix":   (0.34, 0.90, 1.05, False, (0.62, 1.10, 0.72), (0, 255, 130), 0.0038),
    "pastel":   (0.96, 1.06, 0.98, False, (1.00, 1.00, 1.00), (255, 255, 255), 0.0036),
    "minimal":  (0.96, 1.02, 1.02, False, (1.00, 1.00, 1.00), None, 0.0),
    "nature":   (1.02, 1.00, 1.02, False, (0.97, 1.03, 0.96), None, 0.0),
    "sunset":   (1.05, 1.00, 1.02, False, (1.08, 0.95, 0.90), None, 0.0),
    "comic":    (1.12, 1.04, 1.08, False, (1.00, 1.00, 1.00), (24, 24, 32), 0.0042),
    "koran":    (0.16, 1.00, 1.06, False, (1.04, 0.98, 0.88), (44, 38, 32), 0.0026),
    "steampunk": (0.95, 1.00, 1.03, False, (1.06, 0.97, 0.86), (228, 152, 64), 0.0032),
}
_STYLE_CACHE = {}


def theme_style(theme):
    pat = theme.get("pattern") or ""
    st = _STYLE_CACHE.get(pat)
    if st:
        return st
    row = _STYLE_TABLE.get(pat, (1.0, 1.0, 1.0, False, (1.0, 1.0, 1.0), None, 0.0))
    st = {"sat": row[0], "bright": row[1], "contrast": row[2], "gray": row[3], "tint": row[4],
          "outline": row[5], "grow": row[6]}
    _STYLE_CACHE[pat] = st
    return st


def _grade(sprite, style):
    if not (style["sat"] != 1.0 or style["bright"] != 1.0 or style["contrast"] != 1.0 or style["gray"]
            or style["tint"] != (1.0, 1.0, 1.0)):
        return sprite
    r, g, b, a = sprite.split()
    rgb = Image.merge("RGB", (r, g, b))
    if style["gray"] or style["sat"] <= 0.001:
        rgb = ImageOps.grayscale(rgb).convert("RGB")
    if style["sat"] > 0.001 and style["sat"] != 1.0:
        rgb = ImageEnhance.Color(rgb).enhance(style["sat"])
    if style["bright"] != 1.0:
        rgb = ImageEnhance.Brightness(rgb).enhance(style["bright"])
    if style["contrast"] != 1.0:
        rgb = ImageEnhance.Contrast(rgb).enhance(style["contrast"])
    tint = style["tint"]
    if tint != (1.0, 1.0, 1.0):
        out = []
        for band, f in zip(rgb.split(), tint):
            if f == 1.0:
                out.append(band)
            else:
                out.append(band.point([min(255, int(v * f + 0.5)) for v in range(256)]))
        rgb = Image.merge("RGB", tuple(out))
    return Image.merge("RGBA", tuple(rgb.split()) + (a,))


# ------------------------------------------------------------------ gesture library

_TALK_G = [
    (0.50, 1.30, 0.50, 1.30),   # dua tangan terbuka di depan dada
    (0.22, 0.36, 0.52, 0.95),   # tangan kanan menunjuk ke sisi
    (0.52, 0.95, 0.22, 0.36),   # tangan kiri menunjuk ke sisi
    (0.34, 1.72, 0.32, 0.80),   # kiri di depan dada, kanan sedikit angkat
    (0.78, 0.95, 0.78, 0.95),   # kedua tangan membuka
    (0.70, 1.15, 0.22, 0.34),   # tangan kanan menekankan
    (0.22, 0.34, 0.70, 1.15),   # tangan kiri menekankan
    (0.36, 0.90, 0.52, 1.30),   # kiri ke dada, kanan mengangkat
]
_HOST_G = [
    (0.22, 0.36, 0.50, 0.92),   # telapak kanan terbuka mempersilakan
    (0.40, 1.20, 0.40, 1.20),   # dua telapak terbuka
    (0.50, 0.92, 0.22, 0.36),
    (0.26, 0.40, 0.66, 1.12),
    (0.74, 0.90, 0.74, 0.90),
    (0.80, 1.00, 0.28, 0.50),
]
_WAVE_G = [
    (0.22, 0.34, 0.95, 2.00),   # melambai di samping kepala
    (0.42, 1.18, 0.42, 1.18),
    (0.50, 0.92, 0.22, 0.36),
    (0.24, 0.36, 0.95, 2.00),   # melambai lagi
    (0.74, 0.90, 0.74, 0.90),
]


def _gest(gestures, t, t0, seed, dur, blend=0.28):
    x = (t - t0) / dur + ((seed % 89) / 89.0)
    k = int(math.floor(x))
    u = x - k
    n = len(gestures)
    g0 = gestures[(k - 1 + seed) % n]
    g1 = gestures[(k + seed) % n]
    w = _smooth(_clamp(u / blend))
    return tuple(g0[i] * (1.0 - w) + g1[i] * w for i in range(4))


def build_pose(t, idx, seed, active, energy, host, listen_dir, walk, wphase, seg_t, is_cover=False):
    ph = (seed % 628) / 100.0
    breath = math.sin(t * 1.75 + ph)
    sway = 0.009 * math.sin(t * 0.82 + ph * 1.3) + 0.004 * math.sin(t * 1.9 + ph)
    lean = 0.0
    mouth = 0.0
    brow = 0.2
    nod = 0.0
    tilt = 0.0
    hdx = 0.0
    look = 0.0
    per = 3.1 + (seed % 7) * 0.22
    bt = (t + ph * 0.7) % per
    blink = 0.0
    if bt < 0.16:
        blink = _clamp((1.0 - abs(bt - 0.08) / 0.08) * 1.25)
    idle_a1 = 0.14 + 0.02 * math.sin(t * 1.05 + ph)
    idle_a2 = 0.16 + 0.03 * math.sin(t * 1.35 + ph + 0.8)
    aL1, aL2, aR1, aR2 = idle_a1, idle_a2, idle_a1, idle_a2
    if not active:
        np = 1.9 + (seed % 5) * 0.17
        nt = (t + ph * 0.4) % np
        if nt < 0.55:
            k = math.sin(math.pi * nt / 0.55)
            nod = -0.011 * k
            tilt += 0.028 * k * (1 if listen_dir >= 0 else -1)
        tilt += listen_dir * 0.055
        hdx = listen_dir * 0.007
        look = listen_dir * 0.8
        lean = -listen_dir * 0.010
    if energy > 0.01 and (active or host):
        if host and is_cover:
            gest = _gest(_WAVE_G, t, 0.0, 0, 1.9)
        elif host:
            gest = _gest(_HOST_G, t, seg_t, seed, 1.7)
        else:
            gest = _gest(_TALK_G, t, seg_t, seed, 1.45)
        aL1 = idle_a1 + (gest[0] - idle_a1) * energy
        aL2 = idle_a2 + (gest[1] - idle_a2) * energy
        aR1 = idle_a1 + (gest[2] - idle_a1) * energy
        aR2 = idle_a2 + (gest[3] - idle_a2) * energy
        if aL2 > 0.9:
            aL2 += 0.08 * math.sin(t * 7.2 + ph) * energy
        if aR2 > 0.9:
            aR2 += 0.08 * math.sin(t * 7.6 + ph + 1.1) * energy
        if is_cover and host and aR1 > 0.80:
            aR2 += 0.30 * math.sin(t * 9.0)
        if active:
            syl = max(0.0, math.sin(t * 2 * math.pi * 3.9 + 0.9 * math.sin(t * 2 * math.pi * 1.27 + ph)))
            gate = 0.55 + 0.45 * math.sin(t * 2 * math.pi * 0.83 + ph * 1.9)
            mouth = energy * (0.12 + 0.88 * (syl ** 0.75)) * (0.50 + 0.50 * _clamp(gate * 1.6))
            brow = 0.2 + energy * (0.45 + 0.35 * max(0.0, math.sin(t * 2 * math.pi * 1.45 + ph)))
            nod = energy * 0.007 * math.sin(t * 2 * math.pi * 2.3 + ph) + energy * 0.004 * math.sin(t * 2 * math.pi * 0.95)
            tilt += energy * (0.045 * math.sin(t * 1.85 + ph) + 0.02 * math.sin(t * 4.1 + ph))
            lean = energy * 0.022
            hdx += energy * 0.004
        else:
            brow = 0.3 + 0.2 * math.sin(t * 1.3 + ph)
            tilt += 0.03 * math.sin(t * 1.6 + ph)
            lean = 0.012
    wb = 0.0
    if walk > 0.001:
        wb = 0.010 * abs(math.sin(wphase)) * walk
        sw = math.sin(wphase) * 0.24 * walk
        aL1 += sw
        aR1 -= sw
        aL2 += 0.18 * walk
        aR2 += 0.22 * walk
        tilt += 0.02 * walk * math.sin(wphase * 2)
    rise = 0.0035 * (0.5 + 0.5 * breath)
    return {"sway": sway, "lean": lean, "bob": wb, "rise": rise, "walk": walk, "wphase": wphase,
            "aL1": aL1, "aL2": aL2, "aR1": aR1, "aR2": aR2, "mouth": mouth, "blink": blink,
            "brow": _clamp(brow, 0.0, 1.0), "nod": nod, "tilt": tilt, "hdx": hdx, "look": look}


# ------------------------------------------------------------------ drawing primitives

def _ell(d, cx, cy, rx, ry, fill):
    rx = max(0.5, rx)
    ry = max(0.5, ry)
    d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=fill)


def _limb(d, p0, p1, r0, r1, col):
    dx = p1[0] - p0[0]
    dy = p1[1] - p0[1]
    ln = math.hypot(dx, dy) or 1e-6
    nx = -dy / ln
    ny = dx / ln
    d.polygon([(p0[0] + nx * r0, p0[1] + ny * r0), (p1[0] + nx * r1, p1[1] + ny * r1),
               (p1[0] - nx * r1, p1[1] - ny * r1), (p0[0] - nx * r0, p0[1] - ny * r0)], fill=col)
    rr0 = max(1, int(round(r0)))
    rr1 = max(1, int(round(r1)))
    d.ellipse([p0[0] - rr0, p0[1] - rr0, p0[0] + rr0, p0[1] + rr0], fill=col)
    d.ellipse([p1[0] - rr1, p1[1] - rr1, p1[0] + rr1, p1[1] + rr1], fill=col)


def _limb_shaded(d, p0, p1, r0, r1, base, hi, sh):
    _limb(d, p0, p1, r0, r1, base)
    g = max(1.2, r0 * 0.20)
    _limb(d, (p0[0] + g * 0.9, p0[1] + g * 0.9), (p1[0] + g * 0.9, p1[1] + g * 0.9), r0 * 0.48, r1 * 0.48, sh)
    _limb(d, (p0[0] - g * 1.15, p0[1] - g * 1.15), (p1[0] - g * 1.15, p1[1] - g * 1.15), r0 * 0.34, r1 * 0.34, hi)


def _stroke(d, pts, col, w):
    w = max(1, int(round(w)))
    d.line(pts, fill=col, width=w, joint="curve")
    r = w / 2.0
    for p in (pts[0], pts[-1]):
        d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=col)


# ------------------------------------------------------------------ skeleton / geometry

L_THIGH = 0.235
L_CALF = 0.212
L_UPPER = 0.150
L_FORE = 0.138
L_HAND = 0.072
HIP_Y = 0.485
SH_Y = 0.790
HEAD_CY = 0.916
HEAD_RX = 0.0575
HEAD_RY = 0.0705


def _actor_geo(prof, pose, unit, ox, oy):
    b = prof["build"]
    sw = 0.096 * b["shoulder"]
    ww = 0.060 * b["waist"]
    hw = 0.080 * b["hip"]
    hip_x = 0.044 * b["hip"]
    sway = pose["sway"]
    lean = pose["lean"]
    bobw = pose["bob"]
    rise = pose["rise"]
    walk = pose["walk"]
    wphase = pose["wphase"]

    def P(x, y, up=True):
        return (ox + x * unit, oy - y * unit)

    def T(x, y):
        up = rise if y > 0.60 else 0.0
        return (ox + (x + sway + lean * (y - 0.47)) * unit, oy - (y + bobw + up) * unit)

    legs = []
    for s in (-1, 1):
        lp = wphase + (0.0 if s < 0 else math.pi)
        swing = math.sin(lp) * walk
        lift = max(0.0, math.sin(lp + 0.35)) * 0.052 * walk
        th = s * 0.030 + swing * 0.035
        hx = s * hip_x + sway * 0.45
        kx = hx + math.sin(th) * L_THIGH + s * 0.010
        ky = HIP_Y - math.cos(th) * L_THIGH * 0.995 + lift * 0.40
        tc = th - s * 0.012 + swing * 0.12
        ax = kx + math.sin(tc) * L_CALF + s * 0.004
        ay = ky - math.cos(tc) * L_CALF * 0.985 + lift * 0.60
        legs.append({"hip": P(hx, HIP_Y + bobw), "knee": P(kx, ky + bobw), "ankle": P(ax, ay + bobw),
                     "shoe": P(ax + s * 0.008, ay - 0.024 + bobw, up=False)})

    torso_local = [
        (-0.036, 0.828), (-sw * 0.86, 0.812), (-sw, 0.787), (-sw * 0.96, 0.735), (-sw * 0.80, 0.675),
        (-ww - 0.006, 0.600), (-ww, 0.575), (-hw + 0.004, 0.548), (-hw + 0.006, 0.538),
        (hw - 0.006, 0.538), (hw - 0.004, 0.548), (ww, 0.575), (ww + 0.006, 0.600), (sw * 0.80, 0.675),
        (sw * 0.96, 0.735), (sw, 0.787), (sw * 0.86, 0.812), (0.036, 0.828),
    ]
    torso = [T(x, y) for x, y in torso_local]
    shade_local = [(0.010, 0.822), (sw * 0.84, 0.808), (sw * 0.97, 0.787), (sw * 0.93, 0.735), (sw * 0.77, 0.675),
                   (ww + 0.004, 0.600), (ww - 0.002, 0.575), (hw - 0.010, 0.545), (0.014, 0.545)]
    shade = [T(x, y) for x, y in shade_local]
    hi_local = [(-0.030, 0.818), (-sw * 0.62, 0.806), (-sw * 0.66, 0.760), (-ww * 0.55, 0.620), (-0.026, 0.598),
                (-0.010, 0.600), (-0.016, 0.760)]
    hi = [T(x, y) for x, y in hi_local]
    shoulders_fill = [T(-(sw - 0.012), 0.790), T(sw - 0.012, 0.790)]
    vneck = [T(-0.028, 0.826), T(0.028, 0.826), T(0.0, 0.782)]
    neck = (T(0.0, 0.862), T(0.0, 0.802))

    px0 = opt_x(ox, sway * 0.45 - hw - 0.006, unit)
    px1 = opt_x(ox, sway * 0.45 + hw + 0.006, unit)
    py0 = oy - (0.548 + bobw) * unit
    py1 = oy - (0.452 + bobw) * unit
    bx0 = opt_x(ox, sway * 0.45 - hw - 0.002, unit)
    bx1 = opt_x(ox, sway * 0.45 + hw + 0.002, unit)
    by0 = oy - (0.540 + bobw) * unit
    by1 = oy - (0.512 + bobw) * unit

    arms = []
    for s, a1, a2 in ((-1, pose["aL1"], pose["aL2"]), (1, pose["aR1"], pose["aR2"])):
        sh = T(s * (sw - 0.006), SH_Y)
        elbow = (sh[0] + s * math.sin(a1) * L_UPPER * unit, sh[1] + math.cos(a1) * L_UPPER * unit)
        a12 = a1 + a2
        wrist = (elbow[0] + s * math.sin(a12) * L_FORE * unit, elbow[1] + math.cos(a12) * L_FORE * unit)
        hand = (wrist[0] + s * math.sin(a12) * L_HAND * 0.52 * unit, wrist[1] + math.cos(a12) * L_HAND * 0.52 * unit)
        arms.append({"s": s, "sh": sh, "elbow": elbow, "wrist": wrist, "hand": hand, "a12": a12})

    head = (T(0.0, HEAD_CY)[0] + pose["hdx"] * unit, T(0.0, HEAD_CY)[1] - pose["nod"] * unit)
    return {"legs": legs, "torso": torso, "shade": shade, "hi": hi, "shoulders": shoulders_fill, "vneck": vneck,
            "neck": neck, "pelvis": (px0, py0, px1, py1), "belt": (bx0, by0, bx1, by1), "arms": arms,
            "head": head, "hw": HEAD_RX * unit, "hh": HEAD_RY * unit, "shirt_hem": T(0.0, 0.548)}


def opt_x(ox, x, unit):
    return ox + x * unit


# ------------------------------------------------------------------ head drawing

def _head_fill(hd, prof, hw, hh, expr, cx, cy):
    skin = prof["skin"]
    hair = prof["hair"]
    hs = prof["hair_style"]
    skin_sh = _dark(skin, 0.11)
    skin_dk = _mixc(skin, (120, 72, 62), 0.42)
    hair_sh = _dark(hair, 0.30)
    hair_hi = _light(hair, 0.20)
    mouth = float(expr.get("mouth") or 0.0)
    blink = float(expr.get("blink") or 0.0)
    brow = float(expr.get("brow") or 0.0)
    look = float(expr.get("look") or 0.0)

    # rambut belakang (hanya yang memang terlihat di belakang kepala)
    if hs == "long":
        _ell(hd, cx, cy + hh * 0.42, hw * 1.22, hh * 1.55, hair_sh)
        _ell(hd, cx - hw * 0.74, cy + hh * 0.38, hw * 0.30, hh * 1.32, hair)
        _ell(hd, cx + hw * 0.74, cy + hh * 0.36, hw * 0.30, hh * 1.26, hair)
    elif hs == "bun":
        _ell(hd, cx, cy + hh * 1.06, hh * 0.44, hh * 0.42, hair_sh)
        _ell(hd, cx - hw * 0.10, cy + hh * 1.14, hh * 0.25, hh * 0.23, hair)

    # telinga
    _ell(hd, cx - hw * 1.00, cy + hh * 0.08, hw * 0.16, hh * 0.20, skin_sh)
    _ell(hd, cx + hw * 1.00, cy + hh * 0.08, hw * 0.16, hh * 0.20, skin_sh)

    # wajah
    _ell(hd, cx, cy, hw, hh, skin)
    _ell(hd, cx + hw * 0.86, cy + hh * 0.18, hw * 0.15, hh * 0.66, skin_sh)

    # rambut atas + garis rambut (dahi diukir ulang di atas rambut)
    _ell(hd, cx, cy - hh * 0.66, hw * 1.07, hh * 0.60, hair)
    _ell(hd, cx, cy + hh * 0.02, hw * 0.94, hh * 0.90, skin)
    _ell(hd, cx + hw * 0.86, cy + hh * 0.18, hw * 0.13, hh * 0.60, skin_sh)
    if hs == "long":
        _ell(hd, cx - hw * 1.05, cy + hh * 0.26, hw * 0.25, hh * 1.05, hair)
        _ell(hd, cx + hw * 1.05, cy + hh * 0.26, hw * 0.25, hh * 1.05, hair)
        _ell(hd, cx - hw * 0.32, cy - hh * 0.70, hw * 0.62, hh * 0.27, hair)
        _ell(hd, cx + hw * 0.36, cy - hh * 0.72, hw * 0.58, hh * 0.25, hair)
        _ell(hd, cx - hw * 1.06, cy + hh * 0.06, hw * 0.06, hh * 0.55, hair_hi)
    else:
        _ell(hd, cx - hw * 0.96, cy - hh * 0.34, hw * 0.16, hh * 0.32, hair)
        _ell(hd, cx + hw * 0.96, cy - hh * 0.34, hw * 0.16, hh * 0.32, hair)
        _ell(hd, cx - hw * 0.32, cy - hh * 0.70, hw * 0.60, hh * 0.26, hair)
        _ell(hd, cx + hw * 0.38, cy - hh * 0.69, hw * 0.52, hh * 0.24, hair)

    # alis
    eye_y = cy - hh * 0.02
    eye_dx = hw * 0.42
    by = cy - hh * (0.355 + 0.09 * brow)
    bw = max(1.5, hh * 0.09)
    _stroke(hd, [(cx - eye_dx - hw * 0.22, by + hh * 0.02), (cx - eye_dx + hw * 0.20, by - hh * 0.02)], hair_sh, bw)
    _stroke(hd, [(cx + eye_dx - hw * 0.20, by - hh * 0.02), (cx + eye_dx + hw * 0.22, by + hh * 0.02)], hair_sh, bw)

    # mata
    if blink < 0.82:
        o = 1.0 - 0.86 * blink
        for s in (-1, 1):
            ex = cx + s * eye_dx
            _ell(hd, ex, eye_y, hw * 0.205, hh * 0.128 * o, (252, 250, 248))
            ix = ex + look * hw * 0.055
            _ell(hd, ix, eye_y + hh * 0.004, hw * 0.114 * (1.0 - 0.35 * blink), hh * 0.114 * (1.0 - 0.35 * blink), (58, 38, 26))
            _ell(hd, ix, eye_y + hh * 0.004, hw * 0.057, hh * 0.057, (16, 12, 12))
            _ell(hd, ix - hw * 0.038, eye_y - hh * 0.034, hw * 0.032, hh * 0.032, (255, 255, 255))
    else:
        for s in (-1, 1):
            ex = cx + s * eye_dx
            _stroke(hd, [(ex - hw * 0.20, eye_y + hh * 0.02), (ex, eye_y + hh * 0.06), (ex + hw * 0.20, eye_y + hh * 0.02)], hair_sh, max(1.5, hh * 0.085))

    # hidung
    _stroke(hd, [(cx + hw * 0.022, cy + hh * 0.04), (cx - hw * 0.012, cy + hh * 0.21)], skin_dk, max(1.5, hh * 0.065))

    # mulut
    my = cy + hh * 0.55
    lipcol = _mixc(skin, (158, 78, 82), 0.58)
    if mouth > 0.07:
        rx = hw * (0.23 + 0.15 * mouth)
        ry = hh * (0.05 + 0.24 * mouth)
        hd.ellipse([cx - rx, my - ry, cx + rx, my + ry], fill=(74, 26, 30))
        if mouth > 0.30:
            tr = ry * 0.50
            tw = rx * 0.66
            hd.rounded_rectangle([cx - tw, my - ry * 0.86, cx + tw, my - ry * 0.86 + tr], radius=max(1, int(tr * 0.4)), fill=(246, 243, 236))
        if mouth > 0.52:
            _ell(hd, cx, my + ry * 0.52, rx * 0.52, ry * 0.36, (178, 72, 80))
        hd.ellipse([cx - rx, my - ry, cx + rx, my + ry], outline=lipcol, width=max(1, int(hh * 0.055)))
    else:
        _stroke(hd, [(cx - hw * 0.24, my - hh * 0.035), (cx - hw * 0.11, my + hh * 0.03), (cx + hw * 0.11, my + hh * 0.03), (cx + hw * 0.24, my - hh * 0.035)], lipcol, max(2, int(hh * 0.07)))


def _head_outline(hd, prof, hw, hh, oc, gp, cx, cy):
    hs = prof["hair_style"]
    g = gp
    if hs == "long":
        _ell(hd, cx, cy + hh * 0.42, hw * 1.22 + g, hh * 1.55 + g, oc)
        _ell(hd, cx - hw * 0.74, cy + hh * 0.38, hw * 0.30 + g, hh * 1.32 + g, oc)
        _ell(hd, cx + hw * 0.74, cy + hh * 0.36, hw * 0.30 + g, hh * 1.26 + g, oc)
        _ell(hd, cx, cy, hw + g, hh + g, oc)
        _ell(hd, cx - hw * 1.05, cy + hh * 0.26, hw * 0.25 + g, hh * 1.05 + g, oc)
        _ell(hd, cx + hw * 1.05, cy + hh * 0.26, hw * 0.25 + g, hh * 1.05 + g, oc)
    elif hs == "bun":
        _ell(hd, cx, cy + hh * 1.06, hh * 0.44 + g, hh * 0.42 + g, oc)
        _ell(hd, cx, cy, hw + g, hh + g, oc)
        _ell(hd, cx - hw * 0.96, cy - hh * 0.34, hw * 0.16 + g, hh * 0.32 + g, oc)
        _ell(hd, cx + hw * 0.96, cy - hh * 0.34, hw * 0.16 + g, hh * 0.32 + g, oc)
    else:
        _ell(hd, cx, cy, hw + g, hh + g, oc)
        _ell(hd, cx - hw * 0.96, cy - hh * 0.34, hw * 0.16 + g, hh * 0.32 + g, oc)
        _ell(hd, cx + hw * 0.96, cy - hh * 0.34, hw * 0.16 + g, hh * 0.32 + g, oc)
    _ell(hd, cx - hw * 1.00, cy + hh * 0.08, hw * 0.16 + g, hh * 0.20 + g, oc)
    _ell(hd, cx + hw * 1.00, cy + hh * 0.08, hw * 0.16 + g, hh * 0.20 + g, oc)
    _ell(hd, cx, cy - hh * 0.66, hw * 1.07 + g, hh * 0.60 + g, oc)


# ------------------------------------------------------------------ actor rendering

def _paint_outline(d, G, prof, oc, gp, unit):
    # kaos/badan
    torso = G["torso"]
    d.polygon(torso, fill=oc)
    d.line(torso + [torso[0]], fill=oc, width=max(2, int(round(2 * gp))), joint="curve")
    for sx, sy in G["shoulders"]:
        _ell(d, sx, sy, 0.034 * unit + gp, 0.034 * unit + gp, oc)
    # leher
    _limb(d, G["neck"][0], G["neck"][1], 0.025 * unit + gp, 0.026 * unit + gp, oc)
    # pinggul
    x0, y0, x1, y1 = G["pelvis"]
    r = int(0.024 * unit + gp)
    d.rounded_rectangle([x0 - gp, y0 - gp, x1 + gp, y1 + gp], radius=max(1, r), fill=oc)
    # kaki
    for lg in G["legs"]:
        _limb(d, lg["hip"], lg["knee"], 0.043 * unit + gp, 0.034 * unit + gp, oc)
        _limb(d, lg["knee"], lg["ankle"], 0.032 * unit + gp, 0.025 * unit + gp, oc)
        sx, sy = lg["shoe"]
        _ell(d, sx, sy, 0.040 * unit + gp, 0.025 * unit + gp, oc)
    # lengan
    for arm in G["arms"]:
        _limb(d, arm["sh"], arm["elbow"], 0.036 * unit + gp, 0.031 * unit + gp, oc)
        _limb(d, arm["elbow"], arm["wrist"], 0.030 * unit + gp, 0.024 * unit + gp, oc)
        _ell(d, arm["hand"][0], arm["hand"][1], 0.028 * unit + gp, 0.034 * unit + gp, oc)


def _paint_body(d, G, prof, unit):
    skin = prof["skin"]
    hair_shirt_ok = prof["shirt"]
    pants = prof["pants"]
    shoes = prof["shoes"]
    skin_sh = _dark(skin, 0.14)
    skin_hi = _light(skin, 0.10)
    shirt_sh = _dark(prof["shirt"], 0.26)
    shirt_hi = _light(prof["shirt"], 0.20)
    shirt_dk = _dark(prof["shirt"], 0.46)
    pants_sh = _dark(pants, 0.28)
    pants_hi = _light(pants, 0.14)
    shoes_sh = _dark(shoes, 0.30)
    shoes_hi = _light(shoes, 0.30)

    # sepatu + kaki
    for lg in G["legs"]:
        _limb_shaded(d, lg["hip"], lg["knee"], 0.043 * unit, 0.034 * unit, pants, pants_hi, pants_sh)
        _limb_shaded(d, lg["knee"], lg["ankle"], 0.032 * unit, 0.025 * unit, pants, pants_hi, pants_sh)
        sx, sy = lg["shoe"]
        _ell(d, sx, sy, 0.040 * unit, 0.025 * unit, shoes)
        _ell(d, sx, sy + 0.010 * unit, 0.038 * unit, 0.011 * unit, shoes_sh)
        _ell(d, sx - 0.010 * unit, sy - 0.008 * unit, 0.018 * unit, 0.008 * unit, shoes_hi)

    # pinggul / celana
    x0, y0, x1, y1 = G["pelvis"]
    rr = max(2, int(0.022 * unit))
    d.rounded_rectangle([x0, y0, x1, y1], radius=rr, fill=pants)
    d.rounded_rectangle([(x0 + x1) / 2.0 - 0.004 * unit, y0 + rr * 0.3, x1, y1], radius=max(1, int(rr * 0.6)), fill=pants_sh)
    hx_mid = (x0 + x1) / 2.0
    _stroke(d, [(hx_mid, y0 + 0.010 * unit), (hx_mid, y1 - 0.006 * unit)], pants_sh, max(1, 0.006 * unit))

    # kaos / torso
    torso = G["torso"]
    d.polygon(torso, fill=prof["shirt"])
    d.polygon(G["shade"], fill=shirt_sh)
    d.polygon(G["hi"], fill=shirt_hi)
    for sx, sy in G["shoulders"]:
        _ell(d, sx, sy, 0.029 * unit, 0.029 * unit, prof["shirt"])
        _ell(d, sx - 0.004 * unit, sy - 0.007 * unit, 0.012 * unit, 0.010 * unit, shirt_hi if sx < (x0 + x1) / 2 else shirt_sh)
    # garis kerah V + leher baju
    d.polygon(G["vneck"], fill=skin_sh)
    _stroke(d, [G["vneck"][0], G["vneck"][2], G["vneck"][1]], shirt_dk, max(1.5, 0.008 * unit))
    # garis kancing
    hem = G["shirt_hem"]
    _stroke(d, [(hem[0], hem[1] + 0.030 * unit), (hem[0], hem[1] - 0.150 * unit)], shirt_dk, max(1, 0.005 * unit))

    # sabuk
    bx0, by0, bx1, by1 = G["belt"]
    d.rounded_rectangle([bx0, by0, bx1, by1], radius=max(1, int(0.006 * unit)), fill=_dark((34, 30, 30), 0.1))
    d.rounded_rectangle([(bx0 + bx1) / 2.0 - 0.016 * unit, by0 + 0.002 * unit, (bx0 + bx1) / 2.0 + 0.016 * unit, by1 - 0.002 * unit],
                        radius=max(1, int(0.004 * unit)), fill=(168, 140, 78))

    # leher
    ntop, nbot = G["neck"]
    _limb_shaded(d, ntop, nbot, 0.026 * unit, 0.028 * unit, skin, skin_hi, skin_sh)

    # lengan (kiri lalu kanan agar yang di depan menimpa)
    sleeve_long = prof["sleeve"] == "long"
    for arm in G["arms"]:
        sh, el, wr, hd = arm["sh"], arm["elbow"], arm["wrist"], arm["hand"]
        _limb_shaded(d, sh, el, 0.036 * unit, 0.031 * unit, prof["shirt"], shirt_hi, shirt_sh)
        if sleeve_long:
            _limb_shaded(d, el, wr, 0.031 * unit, 0.025 * unit, prof["shirt"], shirt_hi, shirt_sh)
            _ell(d, wr[0], wr[1], 0.0265 * unit, 0.0265 * unit, shirt_sh)
        else:
            _limb_shaded(d, el, wr, 0.028 * unit, 0.023 * unit, skin, skin_hi, skin_sh)
            # garis lengan baju pendek
            mxp = el[0] + (wr[0] - el[0]) * 0.10
            myp = el[1] + (wr[1] - el[1]) * 0.10
            _ell(d, mxp, myp, 0.0285 * unit, 0.0285 * unit, prof["shirt"])
        _ell(d, hd[0], hd[1], 0.027 * unit, 0.033 * unit, skin)
        _ell(d, hd[0] - 0.006 * unit, hd[1] - 0.009 * unit, 0.011 * unit, 0.014 * unit, _light(skin, 0.10))


def _render_actor(prof, pose, h_px, style, ss=2):
    unit = h_px * ss
    W = int(round(0.92 * unit))
    HH = int(round(1.20 * unit))
    ox = 0.46 * unit
    oy = 1.15 * unit
    G = _actor_geo(prof, pose, unit, ox, oy)
    outline = style.get("outline")
    gp = max(1.0, style.get("grow", 0.0) * unit) if outline else 0.0

    canvas = Image.new("RGBA", (W, HH), (0, 0, 0, 0))
    if outline and gp > 0:
        oc = outline + (255,)
        ol = Image.new("RGBA", (W, HH), (0, 0, 0, 0))
        od = ImageDraw.Draw(ol)
        _paint_outline(od, G, prof, oc, gp, unit)

    body = Image.new("RGBA", (W, HH), (0, 0, 0, 0))
    _paint_body(ImageDraw.Draw(body), G, prof, unit)

    # kepala
    hw = G["hw"]
    hh = G["hh"]
    cw = int(hw * 1.62)
    top = int(hh * 1.60)
    bot = int(hh * 2.62)
    hcx, hcy = cw, top
    hx_px, hy_px = G["head"]
    tilt_deg = -math.degrees(pose["tilt"])
    hleft = int(round(hx_px - cw))
    htop = int(round(hy_px - top))
    expr = {"mouth": pose["mouth"], "blink": pose["blink"], "brow": pose["brow"], "look": pose["look"]}

    if outline and gp > 0:
        ho = Image.new("RGBA", (2 * cw, top + bot), (0, 0, 0, 0))
        _head_outline(ImageDraw.Draw(ho), prof, hw, hh, outline + (255,), gp, hcx, hcy)
        if abs(tilt_deg) > 0.05:
            ho = ho.rotate(tilt_deg, resample=Image.BICUBIC, center=(hcx, hcy))
        canvas.paste(ol, (0, 0), ol)
        canvas.paste(ho, (hleft, htop), ho)

    canvas.paste(body, (0, 0), body)

    hf = Image.new("RGBA", (2 * cw, top + bot), (0, 0, 0, 0))
    _head_fill(ImageDraw.Draw(hf), prof, hw, hh, expr, hcx, hcy)
    if abs(tilt_deg) > 0.05:
        hf = hf.rotate(tilt_deg, resample=Image.BICUBIC, center=(hcx, hcy))
    canvas.paste(hf, (hleft, htop), hf)

    w2 = max(1, int(round(0.92 * h_px)))
    h2 = max(1, int(round(1.20 * h_px)))
    sprite = canvas.resize((w2, h2), Image.LANCZOS)
    return _grade(sprite, style)


# ------------------------------------------------------------------ stage

_SPREAD = {1: (0.5,), 2: (0.30, 0.70), 3: (0.20, 0.50, 0.80), 4: (0.13, 0.38, 0.62, 0.87)}
_DEFAULT_ACTORS = [{"name": "Budi", "gender": "pria"}, {"name": "Siti", "gender": "wanita"}]


def _actors_list(info):
    acts = info.get("actors")
    if not acts:
        acts = info.get("cast")
    out = []
    for a in (acts or [])[:4]:
        if isinstance(a, dict):
            nm = str(a.get("name") or "").strip()
            if nm and nm.lower() not in ("narator", "narrator"):
                out.append({"name": nm, "gender": a.get("gender") or ""})
        elif isinstance(a, str) and a.strip():
            out.append({"name": a.strip(), "gender": ""})
    if not out:
        for a in _DEFAULT_ACTORS:
            out.append(dict(a))
    return out


def draw_stage(img, w, h, t, info, layout, style, ss=2):
    actors = _actors_list(info)
    n = len(actors)
    clear = bool(info.get("is_cover"))
    speaker = info.get("speaker")
    cap = info.get("caption") or {}
    t0 = cap.get("t0")
    t1 = cap.get("t1")
    seg_start = float(info.get("seg_start") or 0.0)
    frac_h = layout["actor_h"]
    feet_y = layout["feet_y"]
    stage_x0, stage_x1 = layout["stage_x0"], layout["stage_x1"]
    stage_w = max(10.0, stage_x1 - stage_x0)
    fracs = _SPREAD[n]
    seg_t = max(0.0, t - seg_start)

    talk_idx = None
    host_idx = None
    if not clear:
        if speaker:
            lk = str(speaker).strip().lower()
            talk_idx = 0
            for i, a in enumerate(actors):
                if a["name"].strip().lower() == lk:
                    talk_idx = i
                    break
        else:
            host_idx = 0

    if t0 is not None and t1 is not None:
        env = _smooth(_clamp((t - float(t0)) / 0.16)) * _smooth(_clamp((float(t1) - t) / 0.16))
    else:
        env = 1.0
    if not clear:
        env *= _smooth(_clamp((seg_t - 0.30) / 0.30))

    xs = [stage_x0 + fracs[i] * stage_w for i in range(n)]
    if talk_idx is not None:
        ref_x = xs[talk_idx]
    elif host_idx is not None:
        ref_x = xs[host_idx]
    else:
        ref_x = None

    painter = None
    masks = []
    for i, act in enumerate(actors):
        prof = actor_profile(act, i)
        h_i = frac_h * prof["scale"]
        en = 1.0 if clear else _clamp((t - seg_start - 0.10 * i) / 0.78)
        walk = 1.0 - _smooth(en)
        wphase = 2.0 * math.pi * 2.25 * max(0.0, t - seg_start - 0.10 * i)
        entry = 1.0 - _ease_out(en)
        dx = 0.0
        dy = 0.0
        if entry > 0.0005:
            if layout["side"]:
                dx = -entry * (xs[i] - stage_x0 + frac_h * 0.36 + 70)
            else:
                dy = entry * (h - feet_y + frac_h * 0.24)
        cx = xs[i] + dx
        feet = feet_y + dy

        active = (talk_idx == i) and env > 0.02
        host = False
        energy = 0.0
        if clear:
            if i == 0:
                host = True
                energy = 0.92
        elif active:
            energy = env
        elif host_idx == i:
            host = True
            energy = 0.62 * env
        if ref_x is not None and i != talk_idx and i != host_idx:
            ldir = 0.0 if abs(ref_x - xs[i]) < 1.0 else (1.0 if ref_x > xs[i] else -1.0)
        else:
            ldir = 0.0
        if not active and not host and ldir == 0.0 and ref_x is not None and i != talk_idx and i != host_idx:
            ldir = 0.0

        pose = build_pose(t, i, prof["seed"], active, energy, host, ldir, walk, wphase, seg_t, is_cover=clear)
        sprite = _render_actor(prof, pose, h_i, style, ss=ss)
        left = int(round(cx - 0.46 * h_i))
        top = int(round(feet - 1.15 * h_i))
        masks.append((sprite, left, top, cx, feet, h_i))

    sd = ImageDraw.Draw(img, "RGBA")
    for sprite, left, top, cx, feet, h_i in masks:
        sh_rx = h_i * 0.155
        sh_ry = max(3.0, h_i * 0.024)
        sy = feet + 2.0
        sd.ellipse([cx - sh_rx, sy - sh_ry, cx + sh_rx, sy + sh_ry], fill=(0, 0, 0, 66))
    for sprite, left, top, cx, feet, h_i in masks:
        img.paste(sprite, (left, top), sprite)
