"""
noteart_thumb.py — Miniature des vidéos longues "note art" : on doit voir les images TOMBER SUR LE PIANO.

1. noteart_prepare.py appelle write_scene() : une mini-scène fixe (une rangée : image, visage, image) dans piano/thumb/.
2. noteart_scene.cpp la rend en 3D à la fin de la vidéo (mêmes lumières, mêmes touches) -> piano/thumb_raw.png.
3. finalize.py appelle finish() : grand texte jaune en haut -> thumbnail_source.jpg.

Concept : "thumb": {"text": "YOUR COUNTRY?", "center": "santa:😱", "left": ["flag:us", "flag:br"], "right": [...]}
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from noteart_draw import FONT_DIR, flag, token

ROW = 400                                # ligne du rouleau posée sur le clavier
SECONDS = 1.5
CAMERA = {"cam_h": 100, "horizon": round(790 - 2140 * 100 / 150, 1), "stretch": 1.35, "key_len": 26}


def _picture(name, size):
    if name.startswith("flag:"):
        return flag(name[5:], 40, 27)
    return token(name, size)


def write_scene(folder, thumb, scene, put, cols=132):
    """thumb = champ "thumb" du concept ; scene = réglages de la vidéo (ambiance reprise) ; put = pose d'image."""
    folder.mkdir(parents=True, exist_ok=True)
    roll = np.zeros((ROW + 400, cols, 4), np.uint8)
    for x0, names in ((1, thumb["left"]), (cols - 41, thumb["right"])):
        for k, name in enumerate(names[:2]):
            im = _picture(name, 32)
            put(roll, im, x0 + (40 - im.width) // 2, ROW + 5 + 32 * k + (27 - im.height) // 2)
    face = np.array(_picture(thumb["center"], 46).convert("RGBA"))
    k = np.interp(np.arange(len(face)), [0, len(face) * 0.4, len(face) - 1], [0.92, 0.86, 0.72])   # le halo des touches éclaircit le bas
    face[..., :3] = (face[..., :3] * k[:, None, None]).astype(np.uint8)
    put(roll, Image.fromarray(face), (cols - face.shape[1]) // 2, ROW - 3)
    roll[roll[..., 3] == 0] = 0
    Image.fromarray(roll).save(folder / "roll_0.png")
    (folder / "scroll.txt").write_text("\n".join(f"{ROW + 70 * (i / 240 - SECONDS):.3f}" for i in range(int(SECONDS * 240) + 120)),
                                       encoding="utf-8")
    cfg = dict(scene, duration=60, finale_t=1e6, text_t=1e6, roll_parts=1, shot=SECONDS, **CAMERA)
    (folder / "scene.txt").write_text("".join(f"{a}={b}\n" for a, b in cfg.items()), encoding="utf-8")


def finish(raw, text, out):
    im = Image.open(raw).convert("RGBA").resize((1280, 720), Image.LANCZOS)
    shade = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(shade)
    for y in range(190):
        d.line([0, y, 1280, y], fill=(3, 4, 14, int(235 * min(1, (190 - y) / 60))))
    im = Image.alpha_composite(im, shade)
    d, size = ImageDraw.Draw(im), 170

    def font():
        return ImageFont.truetype(str(FONT_DIR / "Anton-Regular.ttf"), size)

    while font().getlength(text) > 1180:
        size -= 2
    d.text((640, 16 + (170 - size) // 3), text, font=font(), fill=(255, 214, 64), anchor="mt", stroke_width=10,
           stroke_fill=(0, 0, 0))
    im.convert("RGB").save(out, quality=93)
