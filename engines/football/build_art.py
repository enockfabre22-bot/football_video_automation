"""
build_art.py — Images de « Build your team » : cartes de joueurs, pochettes, fonds colorés et terrain.

Tout est dessiné ici (aucune marque, aucune carte du commerce). Les photos sont les bustes détourés de
assets/build_team/players (licences libres, voir scripts/build_team.py).
"""
import colorsys
import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

BASE_DIR = Path(__file__).resolve().parents[2]
FONTS = BASE_DIR / "assets" / "fonts"
PHOTOS = BASE_DIR / "assets" / "build_team" / "players"
CW, CH = 560, 784                 # carte
PW, PH = 560, 800                 # pochette
STRIP = 112                       # hauteur du bandeau arraché à l'ouverture

# niveau : (points minimum, libellé, cadre clair, cadre foncé, fond clair, fond foncé, texte, halo)
TIERS = [
    (10, "LEGEND", (255, 232, 150), (176, 112, 18), (116, 40, 190), (18, 6, 44), (255, 226, 130), (255, 196, 60)),
    (8, "ELITE", (214, 246, 255), (36, 116, 214), (30, 132, 240), (6, 22, 84), (255, 255, 255), (70, 180, 255)),
    (6, "GOLD", (255, 240, 170), (190, 128, 24), (255, 204, 70), (168, 98, 10), (72, 38, 0), (255, 206, 70)),
    (4, "SILVER", (250, 252, 255), (118, 130, 150), (206, 214, 226), (96, 108, 130), (28, 34, 48), (214, 226, 244)),
    (0, "BRONZE", (246, 196, 156), (122, 66, 34), (206, 134, 88), (94, 46, 24), (60, 26, 8), (226, 140, 90)),
]
PACKS = [((255, 62, 78), (140, 6, 34)), ((44, 138, 255), (8, 40, 150)), ((255, 190, 34), (190, 88, 0)),
         ((38, 206, 112), (0, 96, 62)), ((176, 82, 255), (74, 10, 150))]
GOLD_PACK = ((255, 226, 120), (182, 108, 8))
BACKS = [((34, 190, 92), (4, 92, 50)), ((150, 64, 240), (66, 10, 140)), ((255, 150, 28), (206, 66, 0)), ((24, 148, 255), (4, 54, 170)),
         ((240, 52, 92), (134, 4, 52)), ((0, 184, 190), (0, 78, 108))]


def tier(pts):
    return next(t for t in TIERS if pts >= t[0])


@lru_cache(maxsize=None)
def font(name, size):
    return ImageFont.truetype(str(FONTS / name), size)


def vgrad(w, h, top, bottom):
    t = np.linspace(0, 1, h)[:, None, None]
    a = np.array(top, float) * (1 - t) + np.array(bottom, float) * t
    return Image.fromarray(np.broadcast_to(a, (h, w, 3)).astype(np.uint8), "RGB").convert("RGBA")


def rmask(w, h, r, inset=0):
    m = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle([inset * 2, inset * 2, (w - inset) * 2 - 1, (h - inset) * 2 - 1], r * 2, fill=255)
    return m.resize((w, h), Image.LANCZOS)


def metal(w, h, light, dark, seed=0):
    """Dégradé métallique en bandes diagonales (cadre)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(float)
    u = (xx / w + yy / h) / 2
    k = 0.5 + 0.5 * np.sin(u * 2 * math.pi * 2.2 + seed) * 0.9
    k = np.clip(k ** 1.3, 0, 1)[..., None]
    a = np.array(dark, float) * (1 - k) + np.array(light, float) * k
    return Image.fromarray(a.astype(np.uint8), "RGB").convert("RGBA")


def text(img, xy, s, f, fill, anchor="mm", stroke=0, stroke_fill=(0, 0, 0), shadow=0):
    d = ImageDraw.Draw(img, "RGBA")
    if shadow:
        d.text((xy[0], xy[1] + shadow), s, font=f, fill=(0, 0, 0, 130), anchor=anchor, stroke_width=stroke, stroke_fill=(0, 0, 0, 130))
    d.text(xy, s, font=f, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=stroke_fill)


def fit(name, s, size, max_w, stroke=0):
    while size > 14 and font(name, size).getlength(s) + 2 * stroke > max_w:
        size -= 2
    return font(name, size)


def facets(w, h, light, dark, rainbow, seed):
    """Fond de carte : rayons depuis le joueur + triangles de cristal."""
    yy, xx = np.mgrid[0:h, 0:w].astype(float)
    cx, cy = w / 2, h * 0.42
    ang, rad = np.arctan2(yy - cy, xx - cx), np.hypot(xx - cx, yy - cy)
    rays = (np.sin(ang * 14 + seed) > 0) * 0.14
    base = np.clip(1.05 - rad / (h * 0.72), 0, 1) + rays * np.clip(rad / (h * 0.5), 0, 1)
    k = np.clip(base, 0, 1)[..., None]
    a = np.array(dark, float) * (1 - k) + np.array(light, float) * k
    if rainbow:
        hue = (ang / (2 * math.pi) + 0.5 + rad / h * 0.5) % 1.0
        rb = np.stack([np.clip(np.abs((hue * 6 + o) % 6 - 3) - 1, 0, 1) for o in (0, 4, 2)], -1) * 255
        m = (np.sin(ang * 14 + seed) > 0)[..., None] * np.clip(rad / (h * 0.4), 0, 1)[..., None] * 0.30
        a = a * (1 - m) + rb * m
    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    rng, lay = np.random.default_rng(seed + 5), Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for _ in range(46):
        x, y, s = rng.uniform(0, w), rng.uniform(0, h), rng.uniform(30, 120)
        t = rng.uniform(0, 6.28)
        d.polygon([(x + math.cos(t + i * 2.1) * s, y + math.sin(t + i * 2.1) * s) for i in range(3)], fill=(255, 255, 255, int(rng.uniform(4, 22))))
    return Image.alpha_composite(img, lay)


def contain(img, w, h):
    k = min(w / img.width, h / img.height)
    return img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.LANCZOS)


def card(c, logo=None, flag=None, pos="", seed=0):
    """Carte d'un joueur : photo, nom, points (1 à 10), niveau, drapeau, écusson."""
    _, label, fl, fd, bl, bd, ink, glow = tier(c["pts"])
    legend = c["pts"] >= 10
    out = metal(CW, CH, fl, fd, seed % 7)
    inner = facets(CW, CH, bl, bd, legend, seed % 97)
    # joueur : halo, puis photo fondue dans le bas
    p = Image.open(PHOTOS / f"{c['qid']}.webp").convert("RGBA")
    k = (CW + 10) / p.width
    p = p.resize((round(p.width * k), round(p.height * k)), Image.LANCZOS)
    px, py = (CW - p.width) // 2 + 18, 46
    al = Image.new("L", (CW, CH), 0)
    al.paste(p.getchannel("A"), (px, py))
    for blur, col, op in ((26, glow, 0.95), (7, (255, 255, 255), 0.65)):
        lay = Image.new("RGBA", (CW, CH), tuple(col) + (0,))
        lay.putalpha(al.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(blur)).point(lambda v, o=op: int(v * o)))
        inner.alpha_composite(lay)
    pl = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
    pl.paste(p, (px, py), p)
    inner = Image.alpha_composite(inner, pl)
    # plaque du nom
    plate = vgrad(CW, 210, tuple(int(v * 0.95) for v in bd), tuple(int(v * 0.45) for v in bd))
    m = Image.new("L", (CW, 210), 0)
    ImageDraw.Draw(m).polygon([(0, 46), (CW / 2, 0), (CW, 46), (CW, 210), (0, 210)], fill=255)
    inner.paste(plate, (0, CH - 210), m.filter(ImageFilter.GaussianBlur(0.8)))
    d = ImageDraw.Draw(inner, "RGBA")
    d.line([(0, CH - 164), (CW / 2, CH - 210), (CW, CH - 164)], fill=tuple(fl) + (255,), width=6)
    name = c["short"].upper()
    text(inner, (CW / 2, CH - 118), name, fit("Anton-Regular.ttf", name, 88, CW - 90), (255, 255, 255), shadow=4)
    d.rounded_rectangle([CW / 2 - 92, CH - 62, CW / 2 + 92, CH - 26], 18, fill=tuple(fl) + (255,))
    text(inner, (CW / 2, CH - 44), label, font("Poppins-Bold.ttf", 26), (30, 20, 10))
    # colonne de gauche : points, poste, drapeau, écusson
    x = 88
    d.polygon([(x - 62, 28), (x + 62, 28), (x + 62, 158), (x, 192), (x - 62, 158)], fill=tuple(int(v * 0.5) for v in bd) + (235,),
              outline=tuple(fl) + (255,), width=5)
    text(inner, (x, 90), str(c["pts"]), font("LilitaOne-Regular.ttf", 104 if c["pts"] < 10 else 92), (255, 255, 255), shadow=3)
    text(inner, (x, 152), "PTS", font("Poppins-Bold.ttf", 26), tuple(fl))
    y = 214
    if pos:
        text(inner, (x, y + 10), pos, font("Anton-Regular.ttf", 40), (255, 255, 255), stroke=3, stroke_fill=tuple(int(v * 0.4) for v in bd))
        y += 46
    if flag and Path(flag).exists():
        f = contain(Image.open(flag).convert("RGBA"), 82, 60)
        d.rectangle([x - f.width / 2 - 3, y - 3, x + f.width / 2 + 2, y + f.height + 2], fill=(255, 255, 255, 235))
        inner.alpha_composite(f, (round(x - f.width / 2), round(y)))
        y += f.height + 16
    if logo and Path(logo).exists():
        im = Image.open(logo).convert("RGBA")
        bb = im.getchannel("A").point(lambda v: 255 if v > 12 else 0).getbbox()
        im = contain(im.crop(bb) if bb else im, 84, 88)
        sh = Image.new("RGBA", (im.width + 16, im.height + 16), (255, 255, 255, 0))
        sa = Image.new("L", sh.size, 0)
        sa.paste(im.getchannel("A"), (8, 8))
        sh.putalpha(sa.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(1.5)))
        inner.alpha_composite(sh, (round(x - im.width / 2) - 8, round(y) - 8))
        inner.alpha_composite(im, (round(x - im.width / 2), round(y)))
    out.paste(inner, (0, 0), rmask(CW, CH, 30, 13))
    ImageDraw.Draw(out, "RGBA").rounded_rectangle([12, 12, CW - 13, CH - 13], 30, outline=(255, 255, 255, 150), width=2)
    out.putalpha(rmask(CW, CH, 40))
    return out


def card_back(title=("DREAM", "TEAM")):
    out = metal(CW, CH, (255, 226, 130), (160, 96, 14), 1)
    inner = facets(CW, CH, (40, 70, 190), (8, 12, 50), False, 3)
    ball(inner, CW // 2, CH // 2, 150)
    text(inner, (CW / 2, 130), title[0], font("LilitaOne-Regular.ttf", 92), (255, 255, 255), shadow=5)
    text(inner, (CW / 2, CH - 130), title[1], font("LilitaOne-Regular.ttf", 110), (255, 212, 60), shadow=5)
    out.paste(inner, (0, 0), rmask(CW, CH, 30, 13))
    out.putalpha(rmask(CW, CH, 40))
    return out


def ball(img, cx, cy, r, dark=(16, 20, 40), light=(255, 255, 255)):
    """Ballon dessiné en 4x : icosaèdre tronqué projeté (pentagones noirs, coutures)."""
    S = int(r * 4)
    im = Image.new("RGBA", (S * 2 + 8, S * 2 + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = S + 4
    d.ellipse([4, 4, 4 + 2 * S, 4 + 2 * S], fill=light)
    phi = (1 + 5 ** 0.5) / 2
    V = [np.array(v, float) / math.hypot(1, phi) for a in (-1, 1) for b in (-phi, phi) for v in ((0, a, b), (a, b, 0), (b, 0, a))]
    z = np.array([0.15, -0.25, 1.0])
    z /= np.linalg.norm(z)
    ex = np.cross([0, 1, 0], z)
    ex /= np.linalg.norm(ex)
    ey = np.cross(z, ex)
    pr = lambda p: (c + float(p @ ex) * S, c - float(p @ ey) * S)      # noqa: E731
    for v in V:
        if v @ z < -0.25:
            continue
        near = sorted((w for w in V if w is not v), key=lambda w: np.linalg.norm(w - v))[:5]
        near = [w for w in near if np.linalg.norm(w - v) > 1e-6]
        a = np.cross(v, [0.3, 0.9, 0.2])
        a /= np.linalg.norm(a)
        b = np.cross(v, a)
        near.sort(key=lambda w: math.atan2(float(w @ b), float(w @ a)))
        pts = [v + (w - v) / 3 for w in near]
        pts = [p / np.linalg.norm(p) for p in pts]
        if min(p @ z for p in pts) > -0.1:
            d.polygon([pr(p) for p in pts], fill=dark)
        for w, p in zip(near, pts):
            q = w + (v - w) / 3
            q /= np.linalg.norm(q)
            if p @ z > 0.02 and q @ z > 0.02:
                d.line([pr(p), pr(q)], fill=dark, width=max(3, S // 28))
    m = Image.new("L", im.size, 0)
    ImageDraw.Draw(m).ellipse([4, 4, 4 + 2 * S, 4 + 2 * S], fill=255)
    yy, xx = np.mgrid[0:im.height, 0:im.width].astype(float)
    sh = np.clip(1.30 - np.hypot(xx - c + S * 0.35, yy - c + S * 0.4) / (S * 1.75), 0.35, 1)
    a = np.asarray(im).astype(float)
    a[..., :3] *= sh[..., None]
    im = Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA")
    im.putalpha(ImageChops.multiply(m, im.getchannel("A")))
    im = im.resize((2 * r + 2, 2 * r + 2), Image.LANCZOS)
    img.alpha_composite(im, (cx - r - 1, cy - r - 1))


def pack(colors, logo=None, title=("DREAM", "TEAM"), seed=1):
    """Pochette fermée, en deux morceaux (bandeau du haut arraché, corps) -> (haut, corps)."""
    light, dark = colors
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:PH, 0:PW].astype(float)
    k = np.clip(1.1 - np.hypot((xx - PW / 2) / (PW * 0.72), (yy - PH * 0.46) / (PH * 0.62)), 0, 1)
    a = np.array(dark, float) * (1 - k[..., None]) + np.array(light, float) * k[..., None]
    # aluminium froissé : plis doux + reflets verticaux du sachet gonflé
    n = rng.normal(0, 1, (PH // 46 + 2, PW // 46 + 2))
    fold = np.asarray(Image.fromarray(n.astype(np.float32), "F").resize((PW, PH), Image.BICUBIC))
    gx, gy = np.gradient(fold)[1], np.gradient(fold)[0]
    a += ((gx * 420 + gy * 300) * np.clip(0.18 + np.abs(xx - PW / 2) / PW * 1.5, 0, 1))[..., None]
    a += (64 * np.exp(-((xx - PW * 0.12) / 22) ** 2) + 44 * np.exp(-((xx - PW * 0.90) / 14) ** 2))[..., None]
    a *= (1 - 0.42 * np.clip(np.abs(xx - PW / 2) / (PW / 2), 0, 1) ** 5)[..., None]
    img = Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGB").convert("RGBA")
    # bandes obliques claires
    lay = Image.new("RGBA", (PW, PH), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for x0, w, al in ((-260, 120, 34), (-60, 46, 46), (90, 190, 24), (420, 70, 34)):
        d.polygon([(x0, PH), (x0 + w, PH), (x0 + w + 380, 0), (x0 + 380, 0)], fill=(255, 255, 255, al))
    img = Image.alpha_composite(img, lay)
    d = ImageDraw.Draw(img, "RGBA")
    # étiquette centrale
    if logo and Path(logo).exists():
        im = Image.open(logo).convert("RGBA")
        bb = im.getchannel("A").point(lambda v: 255 if v > 12 else 0).getbbox()
        im = contain(im.crop(bb) if bb else im, 330, 330)
        g = Image.new("RGBA", (PW, PH), (255, 255, 255, 0))
        ga = Image.new("L", (PW, PH), 0)
        ga.paste(im.getchannel("A"), ((PW - im.width) // 2, 395 - im.height // 2))
        g.putalpha(ga.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(5)))
        img.alpha_composite(g)
        img.alpha_composite(im, ((PW - im.width) // 2, 395 - im.height // 2))
    else:
        g = Image.new("RGBA", (PW, PH), (0, 0, 0, 0))
        ImageDraw.Draw(g).ellipse([PW / 2 - 168, 232, PW / 2 + 168, 568], fill=(255, 255, 255, 150))
        img.alpha_composite(g.filter(ImageFilter.GaussianBlur(26)))
        ball(img, PW // 2, 400, 138)
    ink = tuple(int(v * 0.28) for v in dark)
    text(img, (PW / 2, 180), title[0], fit("LilitaOne-Regular.ttf", title[0], 104, PW - 90, 8), (255, 255, 255), stroke=8, stroke_fill=ink, shadow=6)
    text(img, (PW / 2, 622), title[1], fit("LilitaOne-Regular.ttf", title[1], 124, PW - 90, 8), (255, 222, 60), stroke=8, stroke_fill=ink, shadow=6)
    # soudures crantées en haut et en bas
    lay = Image.new("RGBA", (PW, PH), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for y0, y1 in ((0, 60), (PH - 60, PH)):
        for x in range(0, PW, 12):
            d.rectangle([x, y0, x + 5, y1], fill=(255, 255, 255, 70))
            d.rectangle([x + 6, y0, x + 11, y1], fill=(0, 0, 0, 46))
        d.rectangle([0, y1 if y0 == 0 else y0 - 4, PW, y1 + 4 if y0 == 0 else y0], fill=(0, 0, 0, 60))
    img = Image.alpha_composite(img, lay)
    m = Image.new("L", (PW * 2, PH * 2), 0)
    top = [(x, 0 if i % 2 else 22) for i, x in enumerate(range(0, PW * 2 + 1, 20))]
    bot = [(x, PH * 2 if i % 2 else PH * 2 - 22) for i, x in enumerate(range(PW * 2, -1, -20))]
    ImageDraw.Draw(m).polygon(top + bot, fill=255)
    img.putalpha(m.resize((PW, PH), Image.LANCZOS))
    # ligne de déchirure irrégulière
    cut = [(x, STRIP + int(rng.integers(-11, 11))) for x in range(0, PW + 20, 20)]
    up = Image.new("L", (PW, PH), 0)
    ImageDraw.Draw(up).polygon([(0, 0)] + [(x, y) for x, y in cut][::1] + [(PW, 0)], fill=255)
    up = up.filter(ImageFilter.GaussianBlur(0.7))
    hi, lo = img.copy(), img.copy()
    hi.putalpha(ImageChops.multiply(img.getchannel("A"), up))
    lo.putalpha(ImageChops.multiply(img.getchannel("A"), ImageChops.invert(up)))
    return hi.crop((0, 0, PW, STRIP + 14)), lo


def background(colors, W, H, seed=0):
    """Fond vif : dégradé radial + motif discret (ballons, étoiles, maillots)."""
    light, dark = colors
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    k = np.clip(1.08 - np.hypot((xx - W / 2) / (W * 0.62), (yy - H * 0.47) / (H * 0.80)), 0, 1) ** 1.1
    a = np.array(dark, np.float32) * (1 - k[..., None]) + np.array(light, np.float32) * k[..., None]
    lay = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(lay)
    s, rng = W / 1920, np.random.default_rng(seed)
    for j in range(-1, 8):
        for i in range(-1, 12):
            x, y, r = (i * 180 + (j % 2) * 90) * s, j * 160 * s, 30 * s
            kind = (i + 2 * j) % 3
            if kind == 0:
                d.ellipse([x - r, y - r, x + r, y + r], outline=255, width=int(5 * s))
                d.polygon([(x + math.cos(t * 2 * math.pi / 5 - math.pi / 2) * r * 0.45, y + math.sin(t * 2 * math.pi / 5 - math.pi / 2) * r * 0.45)
                           for t in range(5)], fill=255)
            elif kind == 1:
                d.polygon([(x + math.cos(t * math.pi / 5 - math.pi / 2) * r * (1.15 if t % 2 == 0 else 0.5),
                            y + math.sin(t * math.pi / 5 - math.pi / 2) * r * (1.15 if t % 2 == 0 else 0.5)) for t in range(10)], fill=255)
            else:
                q = [(-.5, -1), (-1.2, -.6), (-.95, -.1), (-.62, -.25), (-.62, 1), (.62, 1), (.62, -.25), (.95, -.1), (1.2, -.6), (.5, -1), (.2, -.8), (-.2, -.8)]
                d.polygon([(x + u * r * 0.95, y + v * r * 0.95) for u, v in q], fill=255)
    m = np.asarray(lay.rotate(-12, resample=Image.BICUBIC)).astype(np.float32)[..., None] / 255
    a = a * (1 - m * 0.11) + np.array([255, 255, 255], np.float32) * m * 0.11
    a += rng.normal(0, 1.0, a.shape[:2])[..., None]
    return Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGB")


# 4-3-3 : poste -> position sur le terrain (x 0..1 de gauche à droite, y 0 = but adverse, 1 = notre but)
SLOTS = [("GK", 0.50, 0.91), ("RB", 0.86, 0.70), ("CB", 0.63, 0.76), ("CB", 0.37, 0.76), ("LB", 0.14, 0.70),
         ("CDM", 0.50, 0.56), ("CM", 0.28, 0.44), ("CAM", 0.71, 0.38), ("RW", 0.85, 0.19), ("LW", 0.15, 0.19), ("ST", 0.50, 0.12)]


def pitch(w=1000, h=900, top=0.70):
    """Terrain en perspective -> (image RGBA, positions des 11 postes en pixels)."""
    TW, TH = 900, 1180
    t = Image.new("RGB", (TW, TH))
    d = ImageDraw.Draw(t)
    for i in range(10):
        d.rectangle([0, i * TH / 10, TW, (i + 1) * TH / 10], fill=(58, 176, 72) if i % 2 else (44, 156, 60))
    L, m = (255, 255, 255), 34
    d.rectangle([m, m, TW - m, TH - m], outline=L, width=8)
    d.line([(m, TH / 2), (TW - m, TH / 2)], fill=L, width=8)
    d.ellipse([TW / 2 - 120, TH / 2 - 120, TW / 2 + 120, TH / 2 + 120], outline=L, width=8)
    for y0, s in ((m, 1), (TH - m, -1)):
        for bw, bh in ((250, 170), (120, 66)):
            d.rectangle([TW / 2 - bw, min(y0, y0 + s * bh), TW / 2 + bw, max(y0, y0 + s * bh)], outline=L, width=8)
    q = [(w * (1 - top) / 2, 20), (w * (1 + top) / 2, 20), (w - 12, h - 46), (12, h - 46)]
    src = [(0, 0), (TW, 0), (TW, TH), (0, TH)]

    def homo(frm, to):
        A, b = [], []
        for (x, y), (u, v) in zip(frm, to):
            A += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
            b += [u, v]
        return np.linalg.solve(np.array(A, float), np.array(b, float))
    im = t.transform((w, h), Image.PERSPECTIVE, homo(q, src), Image.BICUBIC).convert("RGBA")
    mask = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(mask).polygon([(x * 2, y * 2) for x, y in q], fill=255)
    im.putalpha(mask.resize((w, h), Image.LANCZOS))
    base = Image.new("RGBA", (w, h), (0, 0, 0, 0))       # tranche de terre sous le bord avant
    ImageDraw.Draw(base).polygon([q[3], q[2], (q[2][0] - 8, h - 8), (q[3][0] + 8, h - 8)], fill=(20, 84, 34, 255))
    im = Image.alpha_composite(base, im)
    f = homo(src, q)
    pos = []
    for _, x, y in SLOTS:
        X, Y = x * TW, y * TH
        z = f[6] * X + f[7] * Y + 1
        pos.append(((f[0] * X + f[1] * Y + f[2]) / z, (f[3] * X + f[4] * Y + f[5]) / z))
    return im, pos


def hue_shift(rgb, k):
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    return tuple(int(c * 255) for c in colorsys.hsv_to_rgb((h + k) % 1, s, v))
