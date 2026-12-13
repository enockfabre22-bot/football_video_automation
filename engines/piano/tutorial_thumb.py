"""
tutorial_thumb.py — Miniature des tutoriels faciles : touches et notes géantes (rendues par la scène,
piano/thumb_raw.png) à droite, « EASY » + titre de la chanson en très grand à gauche.
Aucun personnage ni photo : seulement nos propres images (pas de droits d'auteur).
"""
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from prepare import FONT_DIR

W, H = 1280, 720
LIME, GOLD, INK = (170, 245, 60), (255, 211, 77), (10, 14, 26)


def _font(name, size):
    return ImageFont.truetype(str(FONT_DIR / name), size)


def _lines(title, max_w, max_h):
    """Titre sur 1 à 3 lignes, dans la plus grande taille possible."""
    words, best = title.upper().split(), None
    n = len(words)
    splits = [[words]] + [[words[:i], words[i:]] for i in range(1, n)] + \
             [[words[:i], words[i:j], words[j:]] for i in range(1, n - 1) for j in range(i + 1, n)]
    for s in splits:
        lines = [" ".join(w) for w in s]
        size = 190
        while size > 40:
            f = _font("Anton-Regular.ttf", size)
            if max(f.getlength(t) for t in lines) <= max_w and size * 1.16 * len(lines) <= max_h:
                break
            size -= 4
        if best is None or size > best[0]:
            best = (size, lines)
    return best


def finish(raw, meta, out):
    im = Image.open(raw).convert("RGB").resize((W, H), Image.LANCZOS)
    # voile sombre à gauche : le texte reste lisible même en tout petit
    veil = Image.new("L", (W, 1))
    for x in range(W):
        veil.putpixel((x, 0), int(205 * max(0.0, min(1.0, (760 - x) / 330))))
    veil = veil.resize((W, H))
    ImageDraw.Draw(veil).rectangle([0, 428, W, H], fill=0)
    im.paste(Image.new("RGB", (W, H), (5, 7, 18)), (0, 0), veil)

    text = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(text)
    size, lines = _lines(meta["title"], 640, 236)
    easy = _font("Anton-Regular.ttf", 128)
    d.rounded_rectangle([40, 30, 40 + easy.getlength("EASY") + 56, 30 + 146], 26, fill=LIME)
    d.text((68, 30 + 72), "EASY", font=easy, fill=INK, anchor="lm")
    if meta.get("badge") == "ONLY WHITE KEYS":
        x = 40 + easy.getlength("EASY") + 56 + 26
        f = _font("Poppins-Bold.ttf", 46)
        for k, t in enumerate(("ONLY", "WHITE KEYS")):
            d.text((x, 74 + 56 * k), t, font=f, fill=GOLD, anchor="lm")
    f = _font("Anton-Regular.ttf", size)
    y = 190
    for t in lines:
        d.text((40, y + size * 0.58), t, font=f, fill=(255, 255, 255), anchor="lm")
        y += size * 1.16
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow.putalpha(text.getchannel("A").filter(ImageFilter.GaussianBlur(9)).point(lambda a: min(255, int(a * 1.1))))
    im = Image.alpha_composite(Image.alpha_composite(im.convert("RGBA"), shadow), text)
    im.convert("RGB").save(out, quality=94)
