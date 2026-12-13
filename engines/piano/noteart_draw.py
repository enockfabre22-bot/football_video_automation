"""
noteart_draw.py — Dessins en pixels du style "note art" (1 pixel = 1 note) : emojis, textes, sapin, batterie,
Père Noël, horloge, drapeaux. Toutes les fonctions renvoient une image RGBA à alpha tout ou rien.
"""
import colorsys
import math
import random
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parents[2]
FONT_DIR = BASE_DIR / "assets" / "fonts"
FLAG_DIR = BASE_DIR / "assets" / "flags"      # drapeaux flagcdn.com (domaine public), <iso>.png


# ------------------------------------------------------------------ dessins en pixels (RGBA, sans dégradé d'alpha)
def hard(img):
    """Alpha tout ou rien : un pixel est une note, ou rien."""
    a = np.array(img.convert("RGBA"))
    a[..., 3] = np.where(a[..., 3] > 110, 255, 0)
    return Image.fromarray(a)


@lru_cache(maxsize=1024)
def emoji(ch, size):
    ch = ch.replace("\ufe0f", "")                            # sélecteur de variante : sans effet sur cette police
    font = ImageFont.truetype(str(FONT_DIR / "NotoColorEmoji.ttf"), 109)
    im = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((10, 10), ch, font=font, embedded_color=True)
    im = im.crop(im.getbbox())
    k = size / max(im.size)
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    a = np.array(im).astype(np.float32)                    # couleurs un peu plus vives : fond noir, petites images
    grey = a[..., :3].mean(axis=2, keepdims=True)
    a[..., :3] = np.clip(grey + (a[..., :3] - grey) * 1.18, 0, 255)
    return hard(Image.fromarray(a.astype(np.uint8)))


def text_img(txt, height, color=None, colors=None, max_w=None):
    """Texte en pixels (Anton). `colors` = une couleur par colonne (fonction x 0..1 -> RGB)."""
    size = int(height * 1.2)
    while True:
        font = ImageFont.truetype(str(FONT_DIR / "Anton-Regular.ttf"), size)
        box = font.getbbox(txt)
        if (box[3] - box[1] <= height and (not max_w or box[2] - box[0] <= max_w)) or size < 6:
            break
        size -= 1
    w, h = box[2] - box[0], box[3] - box[1]
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).text((-box[0], -box[1]), txt, font=font, fill=255)
    m = np.array(mask) > 120
    out = np.zeros((h, w, 4), np.uint8)
    for x in range(w):
        out[:, x, :3] = colors(x / max(1, w - 1)) if colors else color
    out[..., 3] = m * 255
    return Image.fromarray(out)


def name_img(txt, height, color, max_w):
    """Petit texte très lisible : chaque lettre est réduite séparément, avec toujours un espace net entre elles."""
    font = ImageFont.truetype(str(FONT_DIR / "Poppins-Bold.ttf"), 200)
    top, bottom = font.getbbox("H")[1], font.getbbox("H")[3]
    glyphs = []
    for c in txt:
        box = font.getbbox(c)
        low = box[3] if c == "Q" else bottom                     # garder la queue du Q
        m = Image.new("L", (max(1, box[2] - box[0]), low - top), 0)
        ImageDraw.Draw(m).text((-box[0], -top), c, font=font, fill=255)
        glyphs.append(None if c == " " else m)
    natural = height / (bottom - top)
    widths = [60 if g is None else g.width for g in glyphs]
    gap = 2 if sum(widths) * natural + 2 * len(txt) <= max_w else 1
    k = min(natural, (max_w - gap * (len(txt) - 1)) / sum(widths))
    cells = []
    for g, w in zip(glyphs, widths):
        w = max(2, int(w * k + 0.35))
        cell = np.zeros((height, w), bool) if g is None else np.array(g.resize((w, height), Image.BOX)) > 112
        cells.append(np.pad(cell, ((0, 0), (0, gap))))
    m = np.concatenate(cells, axis=1)[:, :-gap][:, :max_w + 2]
    out = np.zeros((*m.shape, 4), np.uint8)
    out[m] = (*color, 255)
    return Image.fromarray(out)


def hsv(h, s=0.85, v=1.0):
    return tuple(int(255 * c) for c in colorsys.hsv_to_rgb(h % 1, s, v))


def ramp(p):
    """rouge -> orange -> jaune -> vert"""
    return hsv(0.0 + 0.36 * p, 0.82, 1.0)


BAUBLES = [(255, 60, 70), (255, 205, 60), (70, 170, 255), (255, 110, 200), (90, 240, 240), (255, 140, 40)]


def tree(p, w, h, phase=0):
    """Sapin qui se décore : contour sombre -> branches -> guirlandes -> boules -> cadeaux -> étoile."""
    im = np.zeros((h, w, 4), np.uint8)
    cx = (w - 1) / 2
    star_h = max(5, int(h * 0.13))
    trunk_h = max(3, int(h * 0.09))
    top, bottom = star_h - 1, h - trunk_h
    tiers = 4
    grown = min(1.0, 0.06 + p / 0.40)                        # le feuillage pousse de bas en haut
    rng = random.Random(5)

    def half_width(y):
        u = (y - top) / (bottom - top)                       # 0 en haut, 1 en bas
        k = min(tiers - 1, int(u * tiers))
        f = u * tiers - k
        return (w * 0.5) * (0.16 + 0.84 * (k + 1) / tiers) * (0.40 + 0.60 * f) if k else (w * 0.5) * 0.37 * f + 0.6

    for y in range(bottom, h):                               # tronc
        for x in range(w):
            if abs(x - cx) <= w * 0.065:
                im[y, x] = (*((150, 92, 48) if x < cx else (112, 66, 34)), 255)
    for y in range(top, bottom):
        hw = half_width(y)
        u = (y - top) / (bottom - top)
        f = u * tiers % 1
        lit = (1 - u) <= grown
        for x in range(w):
            d = x - cx
            if abs(d) > hw:
                continue
            edge = abs(d) > hw - 1.2
            if not lit:                                      # partie à venir : contour discret
                if edge:
                    im[y, x] = (46, 84, 66, 255)
                continue
            g = 1.10 - 0.34 * f - 0.16 * (d / max(1, hw)) + rng.uniform(-0.06, 0.06)
            im[y, x] = (int(34 * g), int(min(255, 178 * g)), int(80 * g), 255)
            drip = 0.90 - 0.20 * (((x * 5) % 7) / 6) * min(1.0, abs(d) / max(1, hw) + 0.35)
            if p > 0.30 and f > drip:                        # neige irrégulière au bord des branches
                im[y, x] = (228, 243, 255, 255)
    s = w / 40.0
    # guirlandes dorées : arcs successifs
    n_g = 4
    for k in range(n_g):
        q = (p - 0.34 - 0.07 * k) / 0.08
        if q <= 0:
            continue
        y0 = bottom - (bottom - top) * (0.16 + 0.21 * k)
        hw = half_width(int(y0))
        for x in range(w):
            u = (x - cx) / max(1, hw)
            if abs(u) > 0.94 or (u + 1) / 2 > q:
                continue
            y = int(y0 + (1 - u * u) * 3.2 * s + u * 2.0 * s)
            for yy in range(y, y + max(1, round(s * 0.9))):
                if top <= yy < bottom and im[yy, x, 3]:
                    im[yy, x] = (255, 214, 90, 255)
    # boules / lumières qui clignotent (la couleur tourne d'une image à l'autre)
    n_b, r = 13, 1.75 * s
    for k in range(n_b):
        if p < 0.46 + 0.040 * k:
            break
        u = 0.10 + 0.84 * ((k * 0.6180) % 1) ** 0.75
        y = bottom - 3 * s - (bottom - top - 6 * s) * (1 - u)
        x = cx + half_width(int(y)) * 0.74 * (((k * 0.754877) % 1) * 2 - 1)
        c = BAUBLES[(k + phase) % len(BAUBLES)]
        for yy in range(int(y - r), int(y + r) + 2):
            for xx in range(int(x - r), int(x + r) + 2):
                if 0 <= xx < w and 0 <= yy < h and (xx - x) ** 2 + (yy - y) ** 2 <= r * r + 0.4:
                    im[yy, xx] = (*c, 255)
        hx, hy = int(x - r * 0.4), int(y - r * 0.4)
        im[hy, hx] = (255, 255, 255, 255)
    img = Image.fromarray(im)
    d = ImageDraw.Draw(img)
    # cadeaux au pied
    for k, (gx, c, rib) in enumerate([(0.17, (235, 50, 70), (255, 225, 120)), (0.83, (70, 130, 255), (255, 255, 255)),
                                      (0.34, (170, 80, 240), (255, 225, 120)), (0.68, (255, 170, 40), (220, 40, 60))]):
        if p < 0.66 + 0.07 * k:
            break
        g = (3.4 if k < 2 else 2.6) * s
        x0, x1, y1, y0 = w * gx - g, w * gx + g, h - 1, h - 1 - 2 * g
        d.rectangle([x0, y0, x1, y1], fill=(*c, 255))
        d.rectangle([w * gx - s * 0.5, y0, w * gx + s * 0.5, y1], fill=(*rib, 255))
    if p >= 0.985:                                           # étoile
        st = emoji("⭐", int(star_h * 2.1))
        img.paste(st, (int(cx - st.width / 2 + 0.5), 0), st)
    return img


def battery(p, w, h, phase=0):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    y0, y1, cap = int(h * 0.22), int(h * 0.80), max(3, int(w * 0.09))
    d.rounded_rectangle([0, y0, w - cap - 1, y1], radius=4, fill=(240, 244, 250, 255))
    d.rounded_rectangle([w - cap, y0 + (y1 - y0) * 0.28, w - 1, y1 - (y1 - y0) * 0.28], radius=1, fill=(240, 244, 250, 255))
    d.rounded_rectangle([3, y0 + 3, w - cap - 4, y1 - 3], radius=2, fill=(24, 28, 38, 255))
    x_end = 5 + (w - cap - 11) * p
    for x in range(5, int(x_end) + 1):
        c = hsv(x / w + phase * 0.07, 0.75) if p >= 0.995 else ramp(p)
        d.line([x, y0 + 5, x, y1 - 5], fill=(*c, 255))
    return im


def fill(ch, p, size):
    """Emoji gris qui se remplit de couleur de bas en haut : marche avec n'importe quel emoji."""
    im = np.array(emoji(ch, size))
    cut = int(round(im.shape[0] * (1 - p)))
    up = im[:cut].astype(np.float32)
    grey = up[..., :3].mean(axis=2, keepdims=True) * 0.34 + 14
    up[..., :3] = grey * np.array([0.92, 0.98, 1.14])
    im[:cut] = up.astype(np.uint8)
    if 0 < cut < im.shape[0]:
        line = im[cut, :, 3] > 0
        im[cut, line, :3] = 255
    return Image.fromarray(im)


def center_picture(spec, p, i):
    kind = spec["type"]
    if kind == "tree":
        return tree(p, 37, 46, i)
    if kind == "battery":
        return battery(p, 37, 32, i)
    return fill(spec["emoji"], p, 37)


def label_of(spec, p):
    if spec == "percent":
        return f"{round(100 * p)}%"
    v = spec["from"] + (spec["to"] - spec["from"]) * p
    nice = 10 ** max(0, len(str(int(abs(v)))) - 2)           # 12 345 -> 12 000
    v = spec["to"] if p >= 1 else int(v // nice * nice)
    if spec["to"] >= 100000 and v >= 10000:                  # 640,000 -> 640K : lisible en petit
        unit, name = (1e9, "B") if v >= 1e9 else (1e6, "M") if v >= 1e6 else (1e3, "K")
        v = f"{v / unit:.3g}{name}"
    else:
        v = f"{v:,}"
    return f"{spec.get('prefix', '')}{v}{spec.get('suffix', '')}"


def down(img, w, h):
    """Réduction nette d'un dessin fait en grand."""
    return hard(img.resize((w, h), Image.LANCZOS))


@lru_cache(maxsize=64)
def santa(ch, size=35):
    """N'importe quel visage emoji coiffé d'un bonnet de Père Noël."""
    k, n = 8, size * 8
    face = emoji(ch, int(size * 0.84)).resize((int(n * 0.84), int(n * 0.84)), Image.NEAREST)
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    im.alpha_composite(face, (int(n * 0.04), n - face.height))
    d = ImageDraw.Draw(im)
    u = n / 100
    red, dark, white = (236, 36, 48, 255), (176, 16, 34, 255), (250, 252, 255, 255)
    d.polygon([(7 * u, 35 * u), (20 * u, 13 * u), (44 * u, 2 * u), (68 * u, 4 * u), (90 * u, 22 * u), (94 * u, 44 * u),
               (84 * u, 40 * u), (80 * u, 33 * u)], fill=red)
    d.polygon([(64 * u, 13 * u), (78 * u, 20 * u), (90 * u, 42 * u), (84 * u, 42 * u), (76 * u, 28 * u)], fill=dark)
    d.rounded_rectangle([2 * u, 29 * u, 86 * u, 43 * u], radius=7 * u, fill=white)
    d.ellipse([80 * u, 38 * u, 99 * u, 57 * u], fill=white)
    return down(im, size, size)


def clock(p, size=36, done=False):
    """Compte à rebours : la part de temps restante fond jusqu'à minuit (p = temps écoulé, 0..1)."""
    if done:
        return emoji("\u2705", size)
    n = size * 8
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    u = n / 100
    col = (*ramp(1 - p), 255)
    d.ellipse([2 * u, 2 * u, 98 * u, 98 * u], fill=(255, 58, 64, 255) if p > 0.80 else (245, 247, 252, 255))
    d.ellipse([11 * u, 11 * u, 89 * u, 89 * u], fill=(22, 26, 40, 255))
    if p < 0.995:
        d.pieslice([14 * u, 14 * u, 86 * u, 86 * u], -90 + 360 * p, 270, fill=col)
    for h in range(12):
        a = math.radians(h * 30 - 90)
        r0, r1 = (26, 37) if h % 3 == 0 else (31, 37)
        d.line([50 * u + r0 * u * math.cos(a), 50 * u + r0 * u * math.sin(a),
                50 * u + r1 * u * math.cos(a), 50 * u + r1 * u * math.sin(a)], fill=(245, 247, 252, 255), width=int(4 * u))
    a = math.radians(360 * p - 90)
    d.line([50 * u, 50 * u, 50 * u + 33 * u * math.cos(a), 50 * u + 33 * u * math.sin(a)], fill=(255, 255, 255, 255), width=int(8 * u))
    d.ellipse([43 * u, 43 * u, 57 * u, 57 * u], fill=(255, 255, 255, 255))
    return down(im, size, size)


@lru_cache(maxsize=512)
def flag(iso, w=34, h=23):
    im = Image.open(FLAG_DIR / f"{iso}.png").convert("RGBA").convert("RGB").resize((w - 2, h - 2), Image.LANCZOS)
    out = Image.new("RGBA", (w, h), (226, 230, 240, 255))
    out.paste(im, (1, 1))
    return out


def stack(*imgs, gap=2, align="center"):
    """Empile des dessins de haut en bas."""
    w, h = max(i.width for i in imgs), sum(i.height for i in imgs) + gap * (len(imgs) - 1)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    y = 0
    for i in imgs:
        out.paste(i, ((w - i.width) // 2 if align == "center" else 0, y))
        y += i.height + gap
    return out


def beside(*imgs, gap=3):
    """Aligne des dessins de gauche à droite, centrés verticalement."""
    w, h = sum(i.width for i in imgs) + gap * (len(imgs) - 1), max(i.height for i in imgs)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    x = 0
    for i in imgs:
        out.paste(i, (x, (h - i.height) // 2))
        x += i.width + gap
    return out


# ------------------------------------------------------------------ vocabulaire des concepts (fichiers JSON)
def rgb(spec):
    """'#ffc83c' -> (255, 200, 60)"""
    return tuple(int(spec[i:i + 2], 16) for i in (1, 3, 5))


def grey(img, k=0.45):
    """Version éteinte d'un dessin (perdant, image cachée...)."""
    a = np.array(img).astype(np.float32)
    a[..., :3] = a[..., :3].mean(axis=2, keepdims=True) * k + 12
    return Image.fromarray(a.astype(np.uint8))


def mosaic(img, cells):
    """Dessin réduit à quelques gros carrés : on devine de mieux en mieux quand `cells` augmente."""
    k = cells / max(img.size)
    a = np.array(img).astype(np.float32)
    a[..., :3] *= a[..., 3:] / 255
    w, h = max(1, round(img.width * k)), max(1, round(img.height * k))
    small = np.array(Image.fromarray(a.astype(np.uint8)).resize((w, h), Image.BOX)).astype(np.float32)
    small[..., :3] = np.clip(small[..., :3] * 255 / np.maximum(small[..., 3:], 1), 0, 255)
    small[..., 3] = np.where(small[..., 3] > 90, 255, 0)
    return Image.fromarray(small.astype(np.uint8)).resize(img.size, Image.NEAREST)


def framed(img, color, pad=2):
    out = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad), (*color, 255))
    out.paste(Image.new("RGBA", (img.width + 2, img.height + 2), (14, 16, 26, 255)), (pad - 1, pad - 1))
    out.paste(img, (pad, pad), img)
    return out


def token(spec, size):
    """Un dessin : emoji, « flag:fr », « text:ABC », « santa:😱 », « grey:🍕 », « png:fichier » (data/note_art/images)."""
    kind, _, arg = spec.partition(":")
    if not arg:
        return emoji(spec, size)
    if kind == "flag":
        return flag(arg, size, round(size * 0.68))
    if kind == "text":
        return text_img(arg, round(size * 0.8), color=(255, 255, 255), max_w=size)
    if kind == "santa":
        return santa(arg, size)
    if kind == "grey":
        return grey(token(arg, size))
    if kind == "png":
        im = Image.open(BASE_DIR / "data" / "note_art" / "images" / arg).convert("RGBA")
        k = size / max(im.size)
        return down(im, max(1, round(im.width * k)), max(1, round(im.height * k)))
    raise ValueError(f"dessin inconnu : {spec}")


def picture(spec, w, h):
    """Un ou plusieurs dessins séparés par des espaces, sur une ou deux rangées selon ce qui les rend plus grands."""
    names = spec.split()

    def size(per_row):
        rows = -(-len(names) // per_row)
        return min((h - 2 * (rows - 1)) // rows, (w - 2 * (per_row - 1)) // per_row)

    per_row = max(range(1, len(names) + 1), key=lambda k: (size(k), k)) if len(names) > 2 else len(names)
    k = size(per_row)
    rows = [beside(*(token(n, k) for n in names[i:i + per_row]), gap=2) for i in range(0, len(names), per_row)]
    return stack(*rows) if len(rows) > 1 else rows[0]


def caption(txt, h, color, max_w, lines=2):
    """Texte lisible sur une ou deux lignes selon la place."""
    if lines > 1 and " " in txt and len(txt) * h * 0.82 > max_w * 1.12:
        words = txt.split()
        cut = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
        h2 = max(9, round(h * 0.82))
        return stack(*(name_img(" ".join(ws), h2, color, max_w) for ws in (words[:cut], words[cut:])), gap=3)
    return name_img(txt, h, color, max_w)


def two_lines(txt, w, h, color):
    """Valeur compacte sur deux lignes, le nombre en grand : « 120 km/h », « AGE 32 », « 384,400 KM » -> 384K."""
    def short(m):
        v = int(m.group().replace(",", ""))
        return m.group() if v < 20000 else f"{v // 1000}K"
    txt = re.sub(r"\d{1,3}(?:,\d{3})+", short, txt).replace("°C", " °C").replace("  ", " ")
    a, _, b = txt.partition(" ")
    if not b:
        return text_img(a, h, color=color, max_w=w)
    small = round(h * 0.72)
    ha, hb = (small, h) if b[0].isdigit() and not a[0].isdigit() else (h, small)
    return stack(text_img(a, ha, color=color, max_w=w), text_img(b, hb, color=color, max_w=w), gap=2)


def layer(w, h, color, kind="flat", seeds=None, under=None):
    """Étage d'une tour (burger, gâteau, bonhomme de neige...) ; under = couleur de l'étage du dessous, visible sous les coulures."""
    im = np.zeros((h, w, 4), np.uint8)
    cx, rng = (w - 1) / 2, random.Random(hash((w, h, color)) & 0xffff)
    for x in range(w):
        u = (x - cx) / (w / 2)
        top, bot = 0.0, float(h)
        if kind == "dome":
            top = h * (1 - math.sqrt(max(0.0, 1 - abs(u) ** 2.6)))
        elif kind == "ball":
            e = h / 2 * (1 - math.sqrt(max(0.0, 1 - u * u)))
            top, bot = e, h - e
        elif kind == "base":
            bot = h * (0.55 + 0.45 * math.sqrt(max(0.0, 1 - abs(u) ** 5)))
            top = 0 if abs(u) < 0.99 else 1
        elif kind == "wavy":
            bot = h * (0.80 + 0.20 * math.sin(x * 0.9))
            top = 0 if under else h * 0.12 * (1 + math.sin(x * 0.9 + 1.6))
        elif kind == "drip":
            bot = h * (0.45 + 0.55 * max(0.0, math.sin(x * 0.42 + 1.0)) ** 2)
        for y in range(int(round(top)), min(h, int(round(bot)))):
            g = 1.10 - 0.30 * (y - top) / max(1, bot - top) - 0.16 * u * u + rng.uniform(-0.03, 0.03)
            im[y, x] = (*(int(min(255, c * g)) for c in color), 255)
        if under and kind in ("wavy", "drip"):
            im[max(0, int(round(bot))):, x] = (*(int(c * 0.82) for c in under), 255)
    if kind == "gift":                                        # ruban vertical et bord du carton
        im[:, int(cx) - 4:int(cx) + 5, :3] = seeds or (255, 214, 80)
        im[-2:, :, :3] = (im[-2:, :, :3] * 0.55).astype(np.uint8)
    elif seeds:
        for _ in range(w // 3):
            x, y = rng.randrange(4, w - 4), rng.randrange(2, max(3, h - 3))
            if im[y, x, 3] and im[min(h - 1, y + 1), x, 3]:
                im[y:y + 2, x] = (*seeds, 255)
    return Image.fromarray(im)
