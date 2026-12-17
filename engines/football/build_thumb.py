"""
build_thumb.py — Miniature YouTube (1280 x 720) de « Build your team ».

Trois compositions tirées selon le job (A/B naturel d'une semaine à l'autre) :
- packs  : 5 colonnes colorées, une pochette numérotée par colonne, une star qui sort de la pochette du milieu ;
- choice : deux cartes de stars face à face et une pochette mystère au centre (« WHO DO YOU PICK? ») ;
- cards  : 5 cartes de stars en éventail, la plus forte cachée (« ? »).
Appelé par finalize.py --build-thumbnail. Essai : python engines/football/build_thumb.py <work_dir> [packs|choice|cards]
"""
import json
import sys
import zlib
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

import build_art as art

W, H = 1280, 720
INK, SUN, RED = (18, 16, 34), (255, 222, 50), (236, 34, 58)
KINDS = ["packs", "choice", "cards"]


def fun(img, xy, s, size, fill, stroke=12, max_w=0, anchor="mm"):
    f = art.fit("LilitaOne-Regular.ttf", s, size, max_w or 10 ** 6, stroke)
    art.text(img, (xy[0], xy[1] + round(f.size * 0.06)), s, f, INK, anchor, stroke, INK)
    art.text(img, xy, s, f, fill, anchor, stroke, INK)


def paste(img, im, cx, cy, h, rot=0, shadow=0.6):
    """Image centrée en (cx, cy), hauteur h, tournée (degrés), avec ombre portée."""
    im = im.resize((round(im.width * h / im.height), h), Image.LANCZOS).rotate(rot, expand=True, resample=Image.BICUBIC)
    x, y = round(cx - im.width / 2), round(cy - im.height / 2)
    if shadow:
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        a = Image.new("L", img.size, 0)
        a.paste(im.getchannel("A").point(lambda v: int(v * shadow)), (x + 8, y + 12))
        sh.putalpha(a.filter(ImageFilter.GaussianBlur(9)))
        img.alpha_composite(sh)
    lay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    lay.paste(im, (x, y))
    img.alpha_composite(lay)


def badge(img, cx, cy, r, s):
    S = 4
    b = Image.new("RGBA", (2 * r * S, 2 * r * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(b)
    d.ellipse([0, 0, 2 * r * S - 1, 2 * r * S - 1], fill=(255, 255, 255, 255))
    m = r * S * 0.12
    d.ellipse([m, m, 2 * r * S - m, 2 * r * S - m], fill=RED + (255,))
    b = b.resize((2 * r, 2 * r), Image.LANCZOS)
    img.alpha_composite(b, (round(cx - r), round(cy - r)))
    fun(img, (cx, cy), s, round(r * 1.5), (255, 255, 255), 3)


def glow(img, cx, cy, r, color, a):
    lay = Image.new("RGBA", img.size, tuple(color) + (0,))
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).ellipse([cx - r, cy - r, cx + r, cy + r], fill=a)
    lay.putalpha(m.filter(ImageFilter.GaussianBlur(r * 0.35)))
    img.alpha_composite(lay)


def bust(img, photo, cx, bottom, h, color, clip):
    """Joueur détouré avec liseré blanc et halo ; clip = (y, demi-largeur) : sous cette ligne il est dans la pochette."""
    p = Image.open(photo).convert("RGBA")
    p = p.resize((round(p.width * h / p.height), h), Image.LANCZOS)
    lay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    lay.paste(p, (round(cx - p.width / 2), bottom - h))
    al = lay.getchannel("A")
    ImageDraw.Draw(al).rectangle([0, clip[0], cx - clip[1], H], fill=0)
    ImageDraw.Draw(al).rectangle([cx + clip[1], clip[0], W, H], fill=0)
    lay.putalpha(al)
    for size, blur, col in ((9, 14, color), (9, 1.5, (255, 255, 255))):
        g = Image.new("RGBA", img.size, tuple(col) + (0,))
        g.putalpha(al.filter(ImageFilter.MaxFilter(size)).filter(ImageFilter.GaussianBlur(blur)))
        img.alpha_composite(g)
    img.alpha_composite(lay)


def band(img, h, a, b):
    """Bandeau rouge du haut avec le titre en deux couleurs."""
    ImageDraw.Draw(img).rectangle([0, h, W, h + 10], fill=(255, 255, 255, 255))
    img.paste(art.vgrad(W, h, (250, 44, 66), (178, 8, 40)), (0, 0))
    f = art.font("LilitaOne-Regular.ttf", 128)
    while f.getlength(a + " " + b) > W - 70:
        f = art.font("LilitaOne-Regular.ttf", f.size - 2)
    x = (W - f.getlength(a + " " + b)) / 2
    for s, col in ((a, (255, 255, 255)), (b, SUN)):
        fun(img, (x, h / 2), s, f.size, col, 9, anchor="lm")
        x += f.getlength(s + " ")


def full_pack(fb, k):
    """Pochette fermée : bandeau + corps recollés."""
    body = Image.open(fb / "packs" / f"{k}_body.png").convert("RGBA")
    body.alpha_composite(Image.open(fb / "packs" / f"{k}_top.png").convert("RGBA"))
    return body


def make(work, out_path, kind=None):
    work = Path(work)
    fb = work / "football"
    meta = json.loads((fb / "meta.json").read_text(encoding="utf-8"))
    kind = kind or KINDS[zlib.crc32(work.name.encode()) % len(KINDS)]
    stars = meta["stars"]                                    # qid des meilleures cartes, de la plus forte à la moins forte
    card = {}
    for line in (fb / "build.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("H|"):
            card = dict(zip(stars, (Image.open(fb / "cards" / f"{int(i):03d}.png").convert("RGBA") for i in line.split("|")[1:])))
    photo = lambda q: art.PHOTOS / f"{q}.webp"               # noqa: E731
    img = art.background(art.BACKS[1], W, H, 2).convert("RGBA")

    if kind == "packs":
        top = 150
        for k in range(5):
            a, b = art.PACKS[k]
            x0, x1 = round(k * W / 5), round((k + 1) * W / 5)
            light = tuple(int(v + (255 - v) * 0.45) for v in a)
            img.paste(art.vgrad(x1 - x0, H, light, b), (x0, 0))
            if k:
                ImageDraw.Draw(img).rectangle([x0 - 4, 0, x0 + 3, H], fill=(255, 255, 255, 255))
        for k in (0, 1, 3, 4):
            cx = (k + 0.5) * W / 5
            glow(img, cx, 420, 130, (255, 255, 255), 120)
            paste(img, full_pack(fb, k), cx, 408, 340, (-3, 3, 0, -3, 3)[k])
        cx = W / 2                                            # pochette du milieu ouverte : la star en sort
        glow(img, cx, 400, 190, SUN, 230)
        bust(img, photo(stars[0]), cx, 575, 410, SUN, (400, 118))
        paste(img, art.pack(art.PACKS[2], title=("DREAM", " "), seed=2)[1], cx, 530, 400, 0)
        band(img, top, "BUILD YOUR", "TEAM")
        for k in range(5):
            badge(img, (k + 0.5) * W / 5, 648, 56, str(k + 1))
    elif kind == "choice":
        for k, (cx, rot) in enumerate(((238, 5), (1042, -5))):
            glow(img, cx, 440, 250, SUN if k else (90, 190, 255), 190)
            paste(img, card[stars[k]], cx, 440, 520, rot)
        glow(img, W / 2, 440, 200, (255, 255, 255), 200)
        up, body = art.pack(art.GOLD_PACK, title=(" ", " "), seed=5)
        body.alpha_composite(up)
        paste(img, body, W / 2, 448, 470, 0)
        fun(img, (W / 2, 440), "?", 330, (255, 255, 255), 16)
        band(img, 150, "WHO DO YOU", "PICK?")
    else:
        glow(img, W / 2, 470, 360, SUN, 150)
        order = [(3, 150, 26, 468, 13), (4, 1130, 0, 468, -13), (1, 385, 0, 440, 6), (2, 895, 0, 440, -6)]
        for i, cx, _, cy, rot in order:
            paste(img, card[stars[i]], cx, cy, 430, rot)
        paste(img, art.card_back(("", "")), W / 2, 428, 500, 0)
        fun(img, (W / 2, 425), "?", 360, SUN, 18)
        band(img, 150, "BUILD YOUR", "TEAM")
        fun(img, (W / 2, 668), f"ONLY {meta['pct']}% REACH {meta['top']} POINTS", 74, (255, 255, 255), 12)
    img.convert("RGB").save(out_path, quality=93)
    return kind


if __name__ == "__main__":
    w = Path(sys.argv[1])
    for kd in sys.argv[2:] or KINDS:
        print(make(w, w / f"thumb_{kd}.jpg", kd))
