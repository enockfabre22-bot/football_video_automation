"""
noteart_stories.py — Les MÉCANIQUES du style "note art". Un concept (data/note_art/concepts/<id>.json) = une mécanique
+ son contenu ; une mécanique transforme ce contenu en « histoire » que noteart_prepare.py compose :

  format    : "portrait" (Short) | "landscape" (16:9)       rpb : lignes du rouleau par temps de musique
  beats     : longueur en temps                             melody_shift : couloir doré (0 = droite, -12 = centre)
  rows      : [(temps, [(image, x, hauteur au-dessus de la ligne)])] ; le BAS de l'image touche le clavier sur ce temps
  finale    : {"big": image, "texts": [images], "trail": emojis de la frise}, finale_speed (lignes/s)
  fx        : [(temps début, temps fin, "storm" | "turbo")]
  thumb     : [dessins] mis en avant sur la miniature       far_rows : profondeur visible (courte = pas de spoiler)

Le clavier fait 132 colonnes. Couloir de la mélodie : 73-97 (zones libres 0-71 et 99-131), ou 55-79 avec
melody_shift = -12 (zones 0-53 et 80-131, symétriques : duels, choix, grilles).
Le format des fichiers JSON est décrit dans data/note_art/README.md.
"""
import math
import random
import zlib

import numpy as np
from PIL import Image

from noteart_draw import (caption, center_picture, clock, emoji, flag, framed, grey, hsv, label_of, layer, mosaic,
                          picture, ramp, rgb, santa, stack, text_img, token, tree, two_lines)

COLS = 132
RED, GOLD, ICE, WHITE, GREEN = (255, 66, 72), (255, 208, 70), (120, 220, 255), (255, 255, 255), (90, 255, 110)
BLUE = (80, 170, 255)
LEFT, RIGHT = (0, 71), (99, 131)                             # zones libres, mélodie à droite
DUO_L, DUO_R = (0, 53), (80, 131)                            # zones libres, mélodie au centre


def centered(img, zone):
    return zone[0] + max(0, (zone[1] - zone[0] + 1 - img.width) // 2)


def xmas(u):
    return hsv(0.97 + 0.16 * u, 0.8)


def rainbow(u):
    return hsv(u * 0.8)


def rng_of(c):
    return random.Random(zlib.crc32(c["id"].encode()) + int(c.get("seed", 0)))


def fields(card, n):
    """'🐌 ; SNAIL ; 0.05 km/h' -> ['🐌', 'SNAIL', '0.05 km/h'] (complété par des vides)"""
    parts = [p.strip() for p in card.split(";")]
    return (parts + [""] * n)[:n]


def spread(seq, i, n):
    """Élément d'une courte liste étirée sur n cartes."""
    return seq[min(len(seq) - 1, i * len(seq) // max(1, n))]


def faces_of(c, default):
    return [f for f in (c.get("faces") or default) if f != "️"]


class Sheet:
    """Gabarits communs aux Shorts (cartes hautes) et aux 16:9 (cartes plus basses, perspective plus rasante)."""

    def __init__(self, c, step=2):
        self.c, self.long = c, c.get("format") == "long"
        self.card = c.get("card_rows") or (62 if self.long else 106)
        self.pic, self.name_h = (36, 13) if self.long else (60, 17)
        self.step = step
        self.rpb = round(self.card / step)
        self.rows = []

    def add(self, beat, *items):
        self.rows.append((beat, [i for i in items if i[0] is not None]))

    def put_in(self, img, zone, dy=0):
        return (img, centered(img, zone), dy)

    def story(self, beats, **kw):
        c = self.c
        fin = c["finale"]
        texts = fin["text"] if isinstance(fin["text"], list) else [fin["text"]]
        colors = xmas if c.get("theme") == "snow" else rainbow
        big = finale_picture(fin["picture"], 80 if self.long else 112)
        out = {"format": "landscape" if self.long else "portrait", "header": c["header"], "badge": c.get("badge"),
               "rpb": self.rpb, "rows": self.rows, "beats": beats, "melody_shift": 0, "fx": [],
               "finale": {"big": big, "texts": [text_img(t, 34 if self.long else 40, colors=colors, max_w=124) for t in texts],
                          "trail": fin.get("trail", "⭐")},
               "finale_speed": 52 if self.long else 100}
        out.update(kw)
        return out


def finale_picture(spec, size):
    if spec == "tree":
        return tree(1.0, round(size * 1.02), round(size * 1.2))
    names = spec.split()
    return picture(spec, 126, size if len(names) == 1 else 62)


# ---------------------------------------------------------------- compteur : 0 -> 100 %, 1 $ -> 1 000 000 $...
def counter(c):
    """label : "percent" ou {from, to, prefix, suffix} ; ou `values` : textes imposés (ex. bloqué à « 99% »)."""
    values = c.get("values")
    n = len(values) if values else int(c.get("steps", 32))
    s = Sheet(c, 1)
    s.card = s.rpb = 53
    moods = faces_of(c, "😐🙂😀🤩")
    for i in range(n):
        p = i / (n - 1)
        colors = (lambda u, i=i: hsv(u * 0.8 + i * 0.05)) if i == n - 1 else None
        txt = values[i] if values else label_of(c["label"], p)
        if values and txt.endswith("%"):
            p = min(1.0, float(txt[:-1]) / 100)
        lab = text_img(txt, 22, color=ramp(p), colors=colors, max_w=35)
        face = token(spread(moods, i, n), 33)
        s.add(i, (lab, 35 - lab.width, 11), (center_picture(c["center"], p, i), 37, 0), (face, 98, 6))
    return s.story(n, fx=[(n * 5 // 8, n, "turbo")], thumb=[moods[0], moods[-1]])


# ---------------------------------------------------------------- mission : N objets avant la fin du temps
def mission(c):
    """Ça avance, un obstacle bloque tout, on repart à fond, et le dernier se joue à la dernière seconde."""
    n, total, win = 32, int(c["count"]), c.get("win", True)
    curve = [1 - 0.42 * i / 8 for i in range(8)] + [0.58] * 4 + [0.57 - 0.24 * i / 8 for i in range(8)] + \
            [0.33 - 0.30 * i / 8 for i in range(8)] + [0.01] * 3 + [0 if win else 0.01]
    values = [max(1 if i < 31 or not win else 0, round(total * v)) for i, v in enumerate(curve)]
    values[31] = 0 if win else 1
    faces = faces_of(c, "🙂😄🥶😟😰😤🤪😱")
    if len(faces) < 9:
        faces = faces + ["🤩" if win else "😭"]
    s = Sheet(c, 1)
    s.card = s.rpb = 53
    obstacle = c["obstacle"]
    for i, g in enumerate(values):
        p = i / 31
        stuck, last = 8 <= i < 12, 28 <= i < 31
        col = ICE if stuck else RED if last else GREEN if g == 0 else ramp(1 - 0.75 * p)
        left = stack(text_img(str(g), 25, color=col, max_w=35), emoji(obstacle if stuck else c["icon"], 20))
        face = faces[8] if i == 31 else faces[i // 4]
        hero = santa(face, 35) if c.get("hero") == "santa" else \
            stack(token(c["hero"], 24), emoji(face, 20), gap=0) if c.get("hero") else emoji(face, 35)
        s.add(i, (left, centered(left, (0, 36)), 0), (hero, 37, 4), (clock(p, 32, done=win and i == 31), 99, 5))
    storm = [(8, 12, "storm")] if c.get("theme") == "snow" else []
    return s.story(32, fx=storm + [(20, 28, "turbo")], thumb=[c["icon"], faces[7]])


# ---------------------------------------------------------------- frise : évolution, échelle, voyage, histoire
def timeline(c):
    """cards : « dessin(s) ; NOM ; valeur ». grow : [début, fin] = taille des dessins en part de la place disponible."""
    cards, step = c["cards"], int(c.get("step", 2))
    s, n = Sheet(c, step), len(cards)
    g0, g1 = c.get("grow", [1.0, 1.0])
    faces = faces_of(c, "🙂😯😮😲🤯")
    for i, card in enumerate(cards):
        pic, name, value = fields(card, 3)
        p = i / max(1, n - 1)
        k = g0 + (g1 - g0) * p
        img = picture(pic, round(72 * max(k, min(1, 0.5 * len(pic.split())))), round(s.pic * k))
        left = stack(img, caption(name, s.name_h, WHITE, 71), gap=3) if name else img
        face = token(spread(faces, i, n), 26 if s.long else 32)
        val = two_lines(value, 33, 13 if s.long else 16, hsv(0.14 - 0.14 * p, 0.8)) if value else None
        right = stack(val, face, gap=3) if val else face
        s.add(i * step, s.put_in(left, LEFT), s.put_in(right, RIGHT, 3))
    beats = n * step
    fx = [(a * step, b * step, k) for k, a, b in c.get("fx", [])] or ([(beats * 3 // 4, beats, "turbo")] if not s.long else [])
    return s.story(beats, fx=fx, thumb=[fields(cards[0], 1)[0], fields(cards[-1], 1)[0]])


# ---------------------------------------------------------------- duel : manches avec une vraie raison de gagner
def versus(c):
    """rounds : « emoji ; CRITÈRE ; valeur A ; valeur B ; A|B|= ». Le gagnant de la manche grandit et prend la couronne."""
    s = Sheet(c, int(c.get("step", 4)))
    (pa, na), (pb, nb) = fields(c["a"], 2), fields(c["b"], 2)
    z = 30 if s.long else 46
    zones, score, beat = (DUO_L, DUO_R), [0, 0], 0

    def side(pic, name, value, state, pts, col):
        size = {"win": z, "lose": round(z * 0.62), "draw": round(z * 0.8), "ready": z}[state]
        img = token(pic, size)
        if state == "lose":
            img = grey(img, 0.6)
        parts = [emoji("👑", round(z * 0.36))] if state == "win" else []
        parts.append(img)
        parts.append(caption(value or name, s.name_h - 3, col if state != "lose" else (150, 155, 170), 51, 1))
        return stack(*parts, gap=1)

    s.add(0, *(s.put_in(side(p, n, "", "ready", 0, col), zo) for p, n, col, zo in
               ((pa, na, RED, DUO_L), (pb, nb, BLUE, DUO_R))))
    beat += s.step // 2
    for r in c["rounds"]:
        icon, name, va, vb, who = fields(r, 5)
        wa, wb = who in "A=", who in "B="
        score[0] += wa
        score[1] += wb
        states = ("draw", "draw") if who == "=" else ("win", "lose") if who == "A" else ("lose", "win")
        half = s.step // 2
        s.add(beat, s.put_in(caption(name, s.name_h, GOLD, 53), DUO_L, 4), s.put_in(emoji(icon, round(s.card * 0.42)), DUO_R, 2))
        s.add(beat + half, *(s.put_in(side(p, n, v, st, 0, col), zo) for p, n, v, st, col, zo in
                             ((pa, na, va, states[0], RED, DUO_L), (pb, nb, vb, states[1], BLUE, DUO_R))))
        s.add(beat + half * 2, *(s.put_in(text_img(str(v), round(s.card * 0.36), color=col, max_w=50), zo, 4)
                                 for v, col, zo in ((score[0], RED, DUO_L), (score[1], BLUE, DUO_R))))
        beat += half * 3
    s.rpb = round(s.card / (s.step // 2))
    if "picture" not in c.get("finale", {}):
        raise ValueError("versus : finale.picture manquant")
    return s.story(beat, melody_shift=-12, thumb=[pa, pb])


# ---------------------------------------------------------------- « tu préfères ? »
def choice(c):
    """pairs : « dessin ; NOM | dessin ; NOM »"""
    step = int(c.get("step", 4))
    s = Sheet(c, step)
    for i, pair in enumerate(c["pairs"]):
        for (pic, name), zone, col in zip((fields(x, 2) for x in pair.split("|")), (DUO_L, DUO_R), (RED, BLUE)):
            img = stack(picture(pic, 50, s.pic - 8), caption(name, s.name_h, col, 51), gap=3)
            s.rows.append((i * step, [s.put_in(img, zone)]))
    return s.story(len(c["pairs"]) * step, melody_shift=-12, far_rows=None if s.long else 420,
                   thumb=[fields(x, 1)[0] for x in c["pairs"][0].split("|")])


# ---------------------------------------------------------------- l'intrus
def odd_one(c):
    """puzzles : « 🍎 🍏 » (commun, intrus). La grille tombe, puis la même grille avec l'intrus encadré."""
    s, rng = Sheet(c, 8), rng_of(c)
    cell, lines = (20, 2) if s.long else (25, 4)
    s.rpb = 18 if s.long else 29
    xs = ([1, 22, 85, 106] if s.long else [1, 28, 80, 106])
    for i, puz in enumerate(c["puzzles"]):
        common, odd = puz.split()
        nl = lines if s.long else min(5, 3 + (i + 1) // 2)
        k = rng.randrange(nl * 4)
        for part, beat in ((0, 8 * i + 2), (1, 8 * i + 7)):
            items = []
            for j in range(nl * 4):
                img = token(odd if j == k else common, cell - 3)
                if part:
                    img = framed(img, GREEN) if j == k else grey(img, 0.35)
                items.append((img, xs[j % 4], (j // 4) * cell * (1 if part == 0 else 0.86)))
            s.add(beat, *((im, x, int(y)) for im, x, y in items))
    return s.story(8 * len(c["puzzles"]) + 2, melody_shift=-12, far_rows=110 if s.long else 190,
                   thumb=c["puzzles"][0].split())


# ---------------------------------------------------------------- devinettes (emojis, drapeaux, image cachée)
def quiz(c):
    """questions : « indices ; RÉPONSE[ ; dessin de la réponse] ». Indice « mosaic:🦊 » = image de plus en plus nette."""
    s, hold = Sheet(c, 8), int(c.get("hold", 12 if c.get("format") == "long" else 8))
    s.rpb = 17 if s.long else 27
    for i, q in enumerate(c["questions"]):
        clue, answer, pic = fields(q, 3)
        b, ask = i * hold + 2, hold - 2                        # 2 temps d'avance : le temps de lire la 1re question
        if clue.startswith("mosaic:"):
            full = token(clue[7:], 44 if not s.long else 34)
            for k, cells in enumerate((5, 8, 12)):
                s.add(b + 2 * k, s.put_in(mosaic(full, cells), LEFT, 2),
                      s.put_in(text_img(str(3 - k), 26 if not s.long else 18, color=ramp(1 - k / 2.0), max_w=30), RIGHT, 10))
            shown = full
        else:
            first = s.put_in(picture(clue, 71, 76 if not s.long else 44), LEFT, 2)
            s.add(b, first, s.put_in(text_img("?", 44 if not s.long else 30, color=GOLD, max_w=30), RIGHT, 4))
            for k in range(3):
                s.add(b + ask - 3 + k, s.put_in(text_img(str(3 - k), 20 if not s.long else 13, color=ramp(1 - k / 2.0), max_w=20), RIGHT, 2))
            shown = picture(pic, 71, 26 if not s.long else 18) if pic else None
        name = caption(answer, 17 if not s.long else 12, GREEN, 71, 2 if shown is None else 1)
        s.add(b + ask, s.put_in(stack(shown, name, gap=2) if shown else name, LEFT, 1),
              s.put_in(emoji("✅", 24 if not s.long else 18), RIGHT, 3))
    return s.story(len(c["questions"]) * hold + 2, far_rows=125 if s.long else 175, thumb=["❓", "🤔"])


# ---------------------------------------------------------------- poursuite
def chase(c):
    """events : « numéro de carte ; emoji ; TEXTE ; + ou - » (+ : l'écart grandit, - : il fond)."""
    n = int(c.get("steps", 18))
    s = Sheet(c, 2)
    events = {}
    for e in c["events"]:
        k, icon, txt, sign = fields(e, 4)
        events[int(k)] = (icon, txt, 1 if sign == "+" else -1)
    gap, caught = 34.0, c.get("caught", False)
    for i in range(n):
        if i in events:
            gap += 15 * events[i][2]
        gap = max(3, min(36, gap - 2.2))
        if i == n - 1:
            gap = 0 if caught else 36
        runner, hunter = token(c["runner"], 30), token(c["hunter"], 30)
        x = round(gap / 36 * 41)
        duo = Image.new("RGBA", (72, 32), (0, 0, 0, 0))
        duo.paste(runner, (41 - x, 32 - runner.height), runner)   # les emojis d'animaux regardent à gauche
        duo.paste(hunter, (72 - hunter.width, 32 - hunter.height), hunter)
        if i in events:
            icon, txt, sign = events[i]
            top = stack(emoji(icon, 26), caption(txt, 14, GREEN if sign > 0 else RED, 71, 1), gap=2)
        else:
            top = text_img(f"{max(0, round(gap / 2))} M", 30, color=ramp(gap / 36), max_w=66)
        fear = "😱" if gap < 8 else "😰" if gap < 16 else "😅" if gap < 26 else "😎"
        s.add(2 * i, s.put_in(stack(top, duo, gap=4), LEFT), s.put_in(emoji(fear, 33), RIGHT, 4))
    return s.story(2 * n, fx=[(2 * n - 10, 2 * n, "turbo")], thumb=[c["hunter"], c["runner"]])


# ---------------------------------------------------------------- tour du monde
def tour(c):
    """stops : « iso NOM[ ; emoji ou texte] » ou "countries" (les 144 arrêts) ; inserts : « position ; emoji ; TEXTE ; couleur »."""
    from noteart_draw import BASE_DIR, beside
    stops = c["stops"]
    if stops == "countries":
        text = (BASE_DIR / "data" / "note_art" / "countries.txt").read_text(encoding="utf-8")
        stops = [line for line in text.splitlines() if line and line[0] != "#"]
    step = int(c.get("step", 2))
    s = Sheet(c, step)
    faces = faces_of(c, "🙂😀😄😋😎🤩")
    cards = list(stops)
    for ins in sorted(c.get("inserts", []), key=lambda x: -int(x.split(";")[0])):
        cards.insert(int(ins.split(";")[0]), "!" + ins.split(";", 1)[1])
    storm = None
    for i, card in enumerate(cards):
        face = spread(faces, i, len(cards))
        if card[0] == "!":
            icon, txt, kind = fields(card[1:], 3)
            left = beside(emoji(icon, 24), text_img(txt, 26, color=ICE if kind == "storm" else GOLD, max_w=45), gap=2)
            right = None
            if kind == "storm":
                storm = i
        else:
            place, extra = fields(card, 2)
            iso, name = place.split(" ", 1)
            img = flag(iso, 34 if s.long else 52, 23 if s.long else 35)
            left = stack(img, caption(name, 14 if s.long else s.name_h, WHITE, 71), gap=3)
            right = None
            if extra and extra.isascii() is False and len(extra.replace("️", "")) <= 2:
                right = emoji(extra, 32)
            elif extra:
                right = caption(extra, 12, GOLD, 33, 2)
        if right is None:
            right = santa(face, 32) if c.get("hero") == "santa" else emoji(face, 32)
        s.add(i * step, s.put_in(left, LEFT), s.put_in(right, RIGHT, 3))
    beats = len(cards) * step
    fx = [(beats * 5 // 6, beats, "turbo")] + ([(storm * step, (storm + 8) * step, "storm")] if storm else [])
    return s.story(beats, fx=fx, thumb=[f"flag:{x.split()[0]}" for x in stops[:4]])


# ---------------------------------------------------------------- compte à rebours
def countdown(c):
    """De `from` à 1 (ou liste `values`) : un grand chiffre par carte, accompagné d'un dessin différent."""
    values = c.get("values") or list(range(int(c["from"]), 0, -1))
    step, pics = int(c.get("step", 2)), c["pics"]
    s = Sheet(c, step)
    n = len(values)
    for i, v in enumerate(values):
        p = i / max(1, n - 1)
        big = text_img(str(v), round(s.card * 0.72), color=hsv(0.55 + 0.45 * p, 0.8), max_w=66)
        s.add(i * step, s.put_in(big, LEFT, 4), s.put_in(token(pics[i % len(pics)], 33), RIGHT, 6))
    return s.story(n * step, fx=[(n * step * 2 // 3, n * step, "turbo")], thumb=[pics[0], pics[-1]])


# ---------------------------------------------------------------- objet sans fin : chat, serpent, train, écharpe...
def endless(c):
    """Un corps continu qui ondule sur les touches (il joue des gammes) : on attend la tête. `stickers` : ce qu'il croise."""
    n, s, rng = int(c.get("steps", 32)), Sheet(c, 1), rng_of(c)
    s.card = s.rpb = 53 if not s.long else 31
    body = c["body"]
    colors = [rgb(x) for x in body["colors"]]
    width, amp, wave = int(body.get("width", 30)), float(body.get("amp", 18)), float(body.get("wave", 4))
    stripe = int(body.get("stripe", 13))
    total = n * s.rpb + 12
    img = np.zeros((total, 80 + 52, 4), np.uint8)              # ligne 0 = en bas
    for r in range(total):
        beat = r / s.rpb
        fade = min(1.0, beat / 1.5) * min(1.0, max(0.0, (n + 0.2 - beat) / 2.5))
        cx = 35.5 + amp * math.sin(2 * math.pi * beat / wave) * fade
        end = max(0.0, (beat - (n - 2)) / 2.2)                 # le corps rejoint la tête, au centre de l'image
        cx += (65.5 - 35.5) * min(1.0, end) ** 2 * (3 - 2 * min(1.0, end))
        taper = min(1.0, 0.25 + beat / 1.2) if body.get("taper", True) else 1.0
        w = width * taper
        x0, x1 = int(round(cx - w / 2)), int(round(cx + w / 2))
        if r % s.rpb == 0 and r:
            continue                                           # coupure d'une ligne : tout l'accord est rejoué
        for x in range(max(0, x0), min(132, x1)):
            u = (x - cx) / (w / 2)
            k = (r // stripe) % len(colors)
            col = colors[k] if abs(u) < 0.98 else colors[0]
            if body.get("belly") and abs(u) < 0.38:
                col = rgb(body["belly"])
            g = 1.08 - 0.42 * u * u
            img[r, x] = (*(int(min(255, v * g)) for v in col), 255)
    s.rows.append((0, [(Image.fromarray(img[::-1]), 0, 0)]))
    stickers = c.get("stickers", [])
    for i in range(0, n - 2):
        if stickers and i % 2 == 1:
            side = 35.5 + amp * math.sin(2 * math.pi * (i + 0.3) / wave)
            free = 56 if side < 36 else 0
            s.add(i, (token(stickers[(i // 2) % len(stickers)], 16), free, 8))
        if i % 2 == 0:
            p = i / n
            val = label_of(c["label"], p)
            s.add(i, s.put_in(two_lines(val, 33, 20 if not s.long else 14, hsv(0.5 - 0.5 * p, 0.75)), RIGHT, 4))
        else:
            faces = faces_of(c, "🙂😯😮😲🤯")
            s.add(i, s.put_in(token(spread(faces, i, n), 30 if not s.long else 22), RIGHT, 4))
    return s.story(n, fx=[(n * 3 // 4, n, "turbo")], thumb=[c["finale"]["picture"]])


# ---------------------------------------------------------------- tour : burger, gâteau, bonhomme de neige géant
def tower(c):
    """layers : « NOM ; #couleur ; forme[ ; hauteur en temps] » répétés en motif ; bottom / top : étages uniques."""
    n, s = int(c.get("steps", 32)), Sheet(c, 1)
    s.card = s.rpb = 40 if not s.long else 30
    width, faces = int(c.get("width", 66)), faces_of(c, "🙂😋😮😳🤯")
    spec, pattern = [c["bottom"]], c["layers"]
    used = float(fields(c["bottom"], 4)[3] or 1) + float(fields(c["top"], 4)[3] or 1)
    k = 0
    while used < n - 0.01:
        lay = pattern[k % len(pattern)]
        h = float(fields(lay, 4)[3] or 0.5)
        spec.append(lay)
        used += h
        k += 1
    spec.append(c["top"])
    beat = 0.0
    for i, lay in enumerate(spec):
        name, color, kind, h = fields(lay, 4)
        h = float(h or (1 if i in (0, len(spec) - 1) else 0.5))
        kind, _, seeds = kind.partition(" ")
        below = rgb(fields(spec[i - 1], 2)[1]) if i else None  # une ligne vide entre les étages : l'accord est rejoué
        img = layer(width, round(h * s.rpb) - 1, rgb(color), kind or "flat", rgb(seeds) if seeds else None, below)
        s.rows.append((beat, [s.put_in(img, LEFT)]))
        beat += h
    beats = math.ceil(beat - 1e-6)
    for i in range(0, beats, 2):
        p = i / beats
        s.add(i, s.put_in(two_lines(label_of(c["label"], p), 33, 18, hsv(0.5 - 0.5 * p, 0.75)), RIGHT, 2))
        s.add(i + 1, s.put_in(token(spread(faces, i, beats), 28), RIGHT, 4))
    return s.story(beats, fx=[(beats * 3 // 4, beats, "turbo")], thumb=[c["finale"]["picture"]])


MECHANICS = {"counter": counter, "mission": mission, "timeline": timeline, "versus": versus, "choice": choice,
             "odd_one": odd_one, "quiz": quiz, "chase": chase, "tour": tour, "countdown": countdown,
             "endless": endless, "tower": tower}

DEFAULT_BPM = {"counter": (150, 255), "mission": (152, 262), "timeline": (128, 190), "versus": (138, 172),
               "choice": (122, 150), "odd_one": (126, 146), "quiz": (126, 146), "chase": (150, 235), "tour": (150, 190),
               "countdown": (120, 200), "endless": (140, 235), "tower": (140, 225)}


def sections(c, story):
    """Répartit la musique du concept (un ou plusieurs airs) sur la durée, avec une accélération continue."""
    tunes = c["music"] if isinstance(c["music"], list) else [c["music"]]
    total, b = story["beats"], c.get("bpm") or DEFAULT_BPM[c["mechanic"]]
    cuts = [round(total * k / len(tunes) / 4) * 4 for k in range(len(tunes))] + [total]
    out = []
    for k, tune in enumerate(tunes):
        u0, u1 = cuts[k] / total, cuts[k + 1] / total
        out.append({"tune": tune, "beats": cuts[k + 1] - cuts[k],
                    "bpm": [b[0] * (b[1] / b[0]) ** u0, b[0] * (b[1] / b[0]) ** u1]})
    return out


def build(c):
    story = MECHANICS[c["mechanic"]](c)
    story["sections"] = sections(c, story)
    return story
