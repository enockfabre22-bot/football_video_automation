"""
tutorial_themes.py — Décors des tutoriels : 8 paysages entièrement dessinés par le code (aucune image
extérieure, aucun droit d'auteur), sombres et doux pour que les notes restent la star.

Chaque thème : couleurs (main droite, main gauche), ambiance animée par la scène (dust, snow, bubbles,
fireflies, stars, embers) et un décor peint à la taille demandée, composé AU-DESSUS du clavier (`horizon`).

Aperçu : python engines/piano/tutorial_themes.py <dossier>
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

THEMES = {
    #            main droite       main gauche       ambiance      humeurs
    "aurora": {"right": (168, 242, 60), "left": (72, 184, 255), "ambience": "dust", "moods": ("pop", "calm", "modern_piano")},
    "sunset": {"right": (255, 214, 74), "left": (255, 112, 160), "ambience": "embers", "moods": ("love", "pop", "calm")},
    "ocean": {"right": (78, 245, 214), "left": (96, 160, 255), "ambience": "bubbles", "moods": ("calm", "modern_piano", "film")},
    "space": {"right": (255, 130, 222), "left": (92, 214, 255), "ambience": "stars", "moods": ("film", "game", "epic")},
    "forest": {"right": (212, 255, 84), "left": (74, 226, 176), "ambience": "fireflies", "moods": ("film", "anime", "game", "calm")},
    "winter": {"right": (255, 92, 96), "left": (76, 222, 138), "ambience": "snow", "moods": ("holiday",)},
    "gold": {"right": (255, 204, 78), "left": (126, 190, 255), "ambience": "embers", "moods": ("film", "epic", "love", "tv")},
    "city": {"right": (255, 92, 160), "left": (70, 222, 255), "ambience": "dust", "moods": ("pop", "tv", "epic")},
}


# --------------------------------------------------------------------------- #
# Outils de peinture
# --------------------------------------------------------------------------- #
def _noise(rng, w, h, cells_x, cells_y, octaves=5, gain=0.5):
    """Bruit fractal lisse 0..1."""
    out, amp, total = np.zeros((h, w), np.float32), 1.0, 0.0
    for o in range(octaves):
        cx, cy = max(2, int(cells_x * 2 ** o)), max(2, int(cells_y * 2 ** o))
        g = Image.fromarray(rng.random((min(cy, h) + 3, min(cx, w) + 3)).astype(np.float32))
        out += amp * np.asarray(g.resize((w, h), Image.BICUBIC))
        total += amp
        amp *= gain
    return out / total


def _ridge(rng, w, cells, octaves=6, gain=0.5):
    """Ligne de crête : valeurs 0..1 sur la largeur."""
    r = _noise(rng, w, 3, cells, 1, octaves, gain)[1]
    return (r - r.min()) / max(1e-6, r.max() - r.min())


def _grad(h, stops):
    """Dégradé vertical ; stops = [(position 0..1, couleur), ...]."""
    y = np.linspace(0, 1, h)
    pos = [p for p, _ in stops]
    return np.stack([np.interp(y, pos, [c[k] for _, c in stops]) for k in range(3)], 1).astype(np.float32)


class Canvas:
    def __init__(self, w, h, horizon, seed):
        self.w, self.h, self.hz = w, h, int(h * horizon)
        self.tall = h > w                                             # Short : lune / soleil SOUS le titre
        self.rng = np.random.default_rng(seed)
        self.u = min(w / 1920, h / 1080) if w > h else w / 1080
        self.img = np.zeros((h, w, 3), np.float32)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        self.x, self.y = xx, yy

    def noise(self, cells_x, cells_y, octaves=5, gain=0.5):
        """Même grain en paysage et en portrait (cellules comptées sur un écran 1920x1080)."""
        return _noise(self.rng, self.w, self.h, cells_x * self.w / (1920 * self.u), cells_y * self.h / (1080 * self.u), octaves, gain)

    def sky(self, stops):
        g = np.concatenate([_grad(self.hz, stops), np.repeat(np.array(stops[-1][1], np.float32)[None] * 0.5, self.h - self.hz, 0)])
        self.img[:] = g[:, None, :]

    def add(self, mask, color, k=1.0):
        self.img += mask[..., None] * np.array(color, np.float32) * k

    def blend(self, mask, color):
        m = np.clip(mask, 0, 1)[..., None]
        self.img = self.img * (1 - m) + np.array(color, np.float32) * m

    def blob(self, cx, cy, sx, sy):
        return np.exp(-(((self.x - cx) / sx) ** 2 + ((self.y - cy) / sy) ** 2))

    def stars(self, n, y_max, k=1.0):
        layer = Image.new("L", (self.w, self.h))
        d = ImageDraw.Draw(layer)
        for _ in range(int(n * self.w * self.h / (1920 * 1080))):
            x, y, r = self.rng.uniform(0, self.w), self.rng.uniform(0, y_max * self.hz), self.rng.random() ** 4 * 1.8 * self.u + 0.5
            d.ellipse([x - r, y - r, x + r, y + r], fill=int(60 + 190 * self.rng.random() ** 2))
        a = np.asarray(layer, np.float32) / 255
        glow = np.asarray(layer.filter(ImageFilter.GaussianBlur(3 * self.u)), np.float32) / 255
        self.add(a + glow * 1.2, (200, 214, 255), k)

    def disc(self, cx, cy, r, color, halo, halo_k=0.5, crater=False):
        d = np.hypot(self.x - cx, self.y - cy)
        self.add(np.exp(-np.maximum(0, d - r) / (r * 1.6)), halo, halo_k)
        self.add(np.exp(-np.maximum(0, d - r) / (r * 0.35)), halo, halo_k * 0.6)
        m = np.clip(r - d + 0.5, 0, 1)
        col = np.array(color, np.float32)
        tex = 1.0
        if crater:
            tex = (0.86 + 0.24 * self.noise(60, 34, 4))[..., None]
        self.img = self.img * (1 - m[..., None]) + col * tex * m[..., None]

    def hills(self, base, amp, cells, top_col, low_col, trees=0, fade=0.22, gain=0.5):
        """Relief en silhouette : arête nette, plus clair vers le bas (brume)."""
        line = self.hz * base - amp * self.hz * _ridge(self.rng, self.w, cells * self.w / (1920 * self.u) ** 0.5 / 1920 ** 0.5, 6, gain)
        line = np.clip(line, 0, self.h)
        mask = np.clip(self.y - line[None, :] + 0.5, 0, 1)
        if trees:
            layer = Image.new("L", (self.w, self.h))
            d = ImageDraw.Draw(layer)
            x = -20.0
            while x < self.w + 20:
                th = trees * self.hz * self.rng.uniform(0.55, 1.15)
                y = float(line[int(np.clip(x, 0, self.w - 1))]) + th * 0.10
                half = th * 0.21
                for k in range(5):                              # sapin : étages de plus en plus larges
                    top, bot = y - th * (1 - 0.17 * k), y - th * (0.62 - 0.155 * k)
                    ww = half * (0.36 + 0.16 * k)
                    d.polygon([(x, top), (x - ww, bot), (x - ww * 0.35, bot - th * 0.02), (x + ww * 0.35, bot - th * 0.02), (x + ww, bot)], fill=255)
                d.rectangle([x - th * 0.015, y - th * 0.06, x + th * 0.015, y + 4], fill=255)
                x += half * self.rng.uniform(0.75, 2.2)
            mask = np.maximum(mask, np.asarray(layer.filter(ImageFilter.GaussianBlur(0.5)), np.float32) / 255)
        t = np.clip((self.y - line[None, :]) / (fade * self.hz), 0, 1)[..., None]
        col = np.array(top_col, np.float32) * (1 - t) + np.array(low_col, np.float32) * t
        self.img = self.img * (1 - mask[..., None]) + col * mask[..., None]

    def finish(self, level=1.0, vignette=0.45):
        v = 1 - vignette * np.clip(np.hypot((self.x / self.w - 0.5) * 1.1, (self.y / self.hz - 0.5) * 0.8) * 1.15, 0, 1) ** 2
        out = self.img * v[..., None] * level
        floor = out[max(0, self.hz - 12):self.hz].mean((0, 1)) * 0.42 + 3               # sous le clavier : sol uni et sombre
        down = np.linspace(1, 0.45, self.h - self.hz)[:, None, None]
        out[self.hz:] = floor * down
        out += self.rng.normal(0, 1.2, (self.h, self.w, 1))                # grain fin : pas de bandes dans les dégradés
        return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


# --------------------------------------------------------------------------- #
# Les décors
# --------------------------------------------------------------------------- #
def aurora(c):
    c.sky([(0, (7, 9, 30)), (0.55, (12, 26, 62)), (1, (20, 52, 84))])
    c.stars(420, 0.8, 0.75)
    for k, (col, base, s) in enumerate((((46, 232, 140), 0.44, 0.20), ((120, 84, 240), 0.30, 0.24), ((40, 160, 230), 0.54, 0.12))):
        fold = _noise(c.rng, c.w, 3, 22 * c.w / (1920 * c.u), 1, 4)[1][None, :]
        line = (base + 0.30 * (c.noise(3, 1.2, 4) - 0.5)) * c.hz
        d = (line - c.y) / (s * c.hz)                               # rideaux de lumière qui montent
        a = np.where(d > 0, np.exp(-d * 1.5), np.exp(d * 12)) * (0.35 + 1.3 * fold ** 2)
        c.add(a, col, 0.34)
    c.hills(0.97, 0.26, 4, (20, 42, 78), (26, 62, 96))
    c.hills(1.0, 0.17, 6, (10, 22, 46), (13, 32, 58))
    c.hills(1.02, 0.07, 5, (5, 11, 26), (6, 14, 30), trees=0.085)
    return c.finish(0.92)


def sunset(c):
    c.sky([(0, (32, 18, 66)), (0.42, (104, 36, 96)), (0.72, (206, 84, 84)), (1, (250, 150, 88))])
    clouds = np.clip(c.noise(3, 14, 5) * 2.4 - 1.12, 0, 1) * np.clip(1 - c.y / (c.hz * 0.95), 0, 1)
    c.blend(clouds * 0.55, (150, 56, 112))
    c.disc(c.w * 0.5, c.hz * 0.70, min(c.hz * 0.12, c.w * 0.17), (440, 372, 240), (255, 130, 70), 0.42)
    c.hills(0.92, 0.22, 3, (142, 52, 92), (186, 84, 96))
    c.hills(0.98, 0.18, 4, (88, 32, 78), (124, 48, 84))
    c.hills(1.03, 0.13, 5, (42, 16, 50), (62, 24, 58), trees=0.06)
    return c.finish(0.56)


def ocean(c):
    c.sky([(0, (14, 92, 124)), (0.35, (8, 58, 100)), (1, (4, 20, 52))])
    ang = (c.x - c.w * 0.42) / (c.y + c.hz * 0.45)                     # rayons venus de la surface
    beams = np.interp(ang, np.linspace(-2.2, 2.2, 600), _noise(c.rng, 600, 3, 26, 1, 4)[1])
    c.add(np.clip(beams * 2.2 - 0.95, 0, 1) * np.exp(-c.y / (c.hz * 0.62)), (90, 220, 225), 0.62)
    surf = c.noise(10, 30, 4)
    c.add(np.clip(surf * 2.6 - 1.2, 0, 1) * np.exp(-c.y / (c.hz * 0.10)), (170, 250, 250), 0.45)
    c.hills(0.98, 0.15, 4, (8, 44, 78), (6, 36, 70))
    c.hills(1.02, 0.12, 7, (4, 24, 50), (4, 20, 46), gain=0.6)
    layer = Image.new("L", (c.w, c.h))                                # algues
    d = ImageDraw.Draw(layer)
    for _ in range(int(26 * c.w / 1920) + 8):
        x = c.rng.choice([c.rng.uniform(0, 0.22), c.rng.uniform(0.78, 1)]) * c.w
        hh, ph, w0 = c.hz * c.rng.uniform(0.10, 0.34), c.rng.uniform(0, 6), c.rng.uniform(4, 9) * c.u
        pts = [(x + np.sin(ph + s * 5) * 16 * c.u * s, c.hz - hh * s, w0 * (1 - s) + 1) for s in np.linspace(0, 1, 26)]
        d.polygon([(a - b, y) for a, y, b in pts] + [(a + b, y) for a, y, b in pts[::-1]], fill=255)
    c.blend(np.asarray(layer.filter(ImageFilter.GaussianBlur(1)), np.float32) / 255 * 0.85, (4, 30, 52))
    return c.finish(0.86)


def space(c):
    c.sky([(0, (9, 7, 28)), (0.6, (20, 12, 50)), (1, (30, 16, 62))])
    n1, n2 = c.noise(3, 2, 6, 0.56), c.noise(4, 3, 6, 0.56)
    band = np.exp(-(((c.y / c.hz - 0.46) + 0.34 * (c.x / c.w - 0.5)) / 0.30) ** 2)
    c.add(np.clip(n1 * 2.5 - 0.95, 0, 1) ** 1.5 * band, (150, 58, 200), 0.80)
    c.add(np.clip(n2 * 2.6 - 1.10, 0, 1) ** 1.5 * band, (50, 110, 230), 0.80)
    c.add(np.clip(n1 * n2 * 4.4 - 1.05, 0, 1) ** 2 * band, (255, 150, 200), 0.55)
    c.stars(1100, 1.0, 0.95)
    px, py, r = c.w * 0.80, c.hz * (0.58 if c.tall else 0.36), min(c.hz * 0.135, c.w * 0.11)                   # planète à anneau
    lx = (c.x - px) / r
    ly = (c.y - py) / r
    rot = (lx * 0.94 + ly * 0.34, -lx * 0.34 + ly * 0.94)
    rr = np.hypot(rot[0], rot[1] / 0.26)
    ring = np.clip((rr - 1.35) * 24, 0, 1) * np.clip((2.15 - rr) * 24, 0, 1) * (0.55 + 0.45 * np.sin(rr * 34))
    disc = np.clip((1 - np.hypot(lx, ly)) * r, 0, 1)
    shade = np.clip(0.75 - 0.62 * lx - 0.42 * ly, 0.10, 1.25) * (0.92 + 0.10 * np.sin(rot[1] * 15 + 2 * n1))
    c.blend(ring * (rot[1] < 0) * 0.75, (196, 170, 226))
    c.img = c.img * (1 - disc[..., None]) + np.array((214, 138, 196), np.float32) * shade[..., None] * disc[..., None]
    c.blend(ring * (rot[1] >= 0) * 0.75, (196, 170, 226))
    return c.finish(0.82)


def forest(c):
    c.sky([(0, (10, 34, 40)), (0.5, (30, 78, 70)), (1, (92, 148, 104))])
    c.disc(c.w * 0.66, c.hz * (0.53 if c.tall else 0.30), c.hz * 0.07, (330, 360, 300), (130, 190, 140), 0.36, crater=True)
    c.hills(0.80, 0.20, 3, (48, 104, 88), (84, 140, 106), trees=0.10, fade=0.3)
    c.hills(0.90, 0.16, 4, (28, 74, 66), (54, 108, 84), trees=0.15, fade=0.3)
    c.hills(0.98, 0.12, 4, (13, 44, 44), (26, 68, 56), trees=0.22, fade=0.3)
    c.hills(1.06, 0.08, 5, (5, 20, 24), (7, 28, 28), trees=0.30, fade=0.3)
    return c.finish(0.66)


def winter(c):
    c.sky([(0, (8, 14, 44)), (0.55, (22, 44, 98)), (1, (70, 104, 160))])
    c.stars(380, 0.7, 0.8)
    c.disc(c.w * 0.22, c.hz * (0.58 if c.tall else 0.31), c.hz * 0.085, (300, 306, 324), (120, 150, 220), 0.40, crater=True)
    c.hills(0.86, 0.22, 3, (62, 92, 148), (92, 124, 176))
    c.hills(0.94, 0.12, 3, (34, 58, 104), (74, 104, 152), trees=0.12)
    c.hills(1.03, 0.08, 4, (12, 24, 52), (28, 46, 84), trees=0.20)
    return c.finish(0.72)


def gold(c):
    c.sky([(0, (16, 11, 16)), (0.55, (40, 25, 22)), (1, (84, 48, 26))])
    c.add(c.blob(c.w * 0.5, c.hz * 1.0, c.w * 0.55, c.hz * 0.60), (190, 106, 40), 0.42)
    for blur, n, k, size in ((14, 30, 0.22, 46), (5, 34, 0.24, 26), (2, 46, 0.34, 11)):      # lumières floues (bokeh)
        layer = Image.new("L", (c.w, c.h))
        d = ImageDraw.Draw(layer)
        for _ in range(int(n * (c.w * c.h) / (1920 * 1080)) + 6):
            r = size * c.u * c.rng.uniform(0.5, 1.3)
            x, y = c.rng.uniform(0, c.w), c.hz * (1 - abs(c.rng.normal(0, 0.42)))
            v = int(c.rng.uniform(40, 150))
            d.ellipse([x - r, y - r, x + r, y + r], fill=v, outline=min(255, v + 60), width=max(1, int(1.6 * c.u)))
        c.add(np.asarray(layer.filter(ImageFilter.GaussianBlur(blur * c.u * 0.5)), np.float32) / 255, (255, 176, 80), k)
    return c.finish(0.80)


def city(c):
    c.sky([(0, (14, 10, 38)), (0.5, (44, 20, 82)), (1, (164, 56, 132))])
    c.stars(220, 0.5, 0.6)
    c.disc(c.w * 0.36, c.hz * (0.63 if c.tall else 0.46), min(c.hz * 0.16, c.w * 0.2), (330, 190, 210), (255, 70, 160), 0.32)
    for depth, (base, var, body, wins) in enumerate(((0.52, 0.22, (74, 32, 104), 0.0), (0.44, 0.26, (40, 20, 74), 0.30),
                                                     (0.26, 0.26, (16, 10, 38), 0.42))):
        x = 0.0
        layer, lights = Image.new("L", (c.w, c.h)), Image.new("RGB", (c.w, c.h))
        d, l = ImageDraw.Draw(layer), ImageDraw.Draw(lights)
        while x < c.w:
            bw = c.u * c.rng.uniform(70, 170) * (0.8 + 0.25 * depth)
            top = c.hz * (1 - base - var * (c.rng.random() - 0.5)) if depth < 2 else c.hz * (1 - base * c.rng.uniform(0.5, 1.4))
            d.rectangle([x, top, x + bw, c.h], fill=255)
            if c.rng.random() < 0.3:
                d.line([x + bw / 2, top - 40 * c.u, x + bw / 2, top], fill=255, width=max(1, int(3 * c.u)))
            gx, gy = 15 * c.u, 22 * c.u
            for wy in np.arange(top + gy * 0.8, c.hz, gy):
                for wx in np.arange(x + gx * 0.7, x + bw - gx, gx):
                    if c.rng.random() < wins:
                        col = [(255, 200, 120), (255, 120, 190), (110, 210, 255)][int(c.rng.choice(3, p=[.6, .22, .18]))]
                        k = c.rng.uniform(0.25, 0.9)
                        l.rectangle([wx, wy, wx + gx * 0.5, wy + gy * 0.45], fill=tuple(int(v * k) for v in col))
            x += bw + c.u * c.rng.uniform(-6, 12)
        c.blend(np.asarray(layer, np.float32) / 255, body)
        a = np.asarray(lights, np.float32)
        g = np.asarray(lights.filter(ImageFilter.GaussianBlur(5 * c.u)), np.float32)
        c.img += a * 0.55 + g * 0.8
        c.add(np.clip(c.y / c.hz, 0, 1) ** 5 * (c.y <= c.hz), (120, 40, 110), 0.26)             # brume de néon entre les plans
    return c.finish(0.70)


PAINTERS = {"aurora": aurora, "sunset": sunset, "ocean": ocean, "space": space, "forest": forest,
            "winter": winter, "gold": gold, "city": city}


def paint(theme, w, h, horizon, seed=7):
    return PAINTERS[theme](Canvas(w, h, horizon, seed))


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for name in THEMES:
        paint(name, 1280, 720, 0.655).save(out / f"{name}_l.png")
        paint(name, 540, 960, 0.60).save(out / f"{name}_p.png")
