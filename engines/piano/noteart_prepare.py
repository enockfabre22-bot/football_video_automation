"""
noteart_prepare.py — Préparation du style "note art" : des images en pixels faites de notes tombent en
perspective sur un piano, au rythme d'une mélodie jouée par des notes dorées visibles.

Usage : python engines/piano/noteart_prepare.py <job.json> [--concept ID] [--fps 60]

Concepts : data/note_art/concepts/<id>.json (voir data/note_art/README.md et noteart_stories.py). En production, l'id
est choisi par app/note_art.py et transmis dans job.json (resources.note_art_concept).

Toute la vidéo est UNE longue image (1 colonne = 1 pixel-note, enregistrée par morceaux roll_<i>.png) que
noteart_scene.cpp fait défiler selon scroll.txt. Le SON vient de ce rouleau : chaque suite de pixels qui touche une
touche joue une note (accordée sur l'harmonie du moment), et les notes dorées jouent la mélodie.
Sorties dans <work_dir>/piano/, assemblées par finalize.py.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.io import wavfile

import piano_audio
from noteart_draw import FONT_DIR, emoji
from noteart_music import Medley
from noteart_stories import COLS, build
import noteart_thumb
from piano_midi import Note

BASE_DIR = Path(__file__).resolve().parents[2]
CONCEPTS = BASE_DIR / "data" / "note_art" / "concepts"
LEAD = 0.14           # la 1re image touche le clavier à cet instant (s)
FIRST = 20            # ligne du rouleau correspondant au temps 0
LO, HI = 21, 108      # piano complet, 88 touches
HZ = 240              # échantillonnage de scroll.txt
PART = 8000           # lignes par morceau de rouleau (identique dans la scène)
GOLD_EDGE, GOLD_CORE = (255, 176, 32), (255, 240, 176)

# Cadrage : focale (px), recul, hauteur, horizon (px), profondeur des touches, étirement des lignes, visibilité
CAMERA = {
    "portrait": {"size": (1080, 1920), "cam_f": 1190, "cam_d": 150, "cam_h": 118, "horizon": 330, "key_len": 30,
                 "stretch": 1.30, "far_rows": 700},
    "landscape": {"size": (1920, 1080), "cam_f": 2140, "cam_d": 150, "cam_h": 70, "horizon": -215, "key_len": 22,
                  "stretch": 1.75, "far_rows": 460},
}

# Ambiances : ciel au début et à la fin de la vidéo, halo à l'horizon, particules (couleur, mouvement)
THEMES = {
    "night": ((9, 14, 34), (9, 14, 34), (60, 90, 190), "stars"),
    "snow": ((9, 14, 34), (9, 14, 34), (60, 90, 190), "snow"),
    "ocean": ((2, 34, 62), (2, 22, 46), (20, 130, 190), "bubbles"),
    "rise": ((2, 30, 58), (14, 4, 36), (50, 110, 200), "stars"),
    "space": ((12, 6, 34), (20, 4, 40), (110, 60, 210), "stars"),
    "fire": ((38, 10, 8), (52, 8, 4), (230, 90, 30), "embers"),
    "forest": ((6, 30, 24), (8, 34, 18), (40, 150, 90), "fireflies"),
    "candy": ((44, 10, 40), (36, 10, 52), (230, 80, 170), "confetti"),
    "gold": ((34, 22, 6), (46, 28, 4), (220, 160, 50), "fireflies"),
    "love": ((46, 6, 26), (54, 4, 22), (240, 70, 110), "petals"),
    "sunrise": ((10, 12, 40), (70, 30, 24), (240, 140, 70), "none"),
}


def load_concept(cid):
    path = CONCEPTS / f"{cid}.json"
    if not path.exists():
        raise FileNotFoundError(f"concept inconnu : {cid}")
    return dict(json.loads(path.read_text(encoding="utf-8")), id=cid)


def log(msg):
    print(f"      [NOTE ART] {msg}", flush=True)


def key_columns():
    """Colonnes du rouleau couvertes par chaque touche (même disposition que la scène)."""
    ww = COLS / sum(1 for p in range(LO, HI + 1) if p % 12 not in (1, 3, 6, 8, 10))
    out, wi = {}, 0
    for p in range(LO, HI + 1):
        if p % 12 in (1, 3, 6, 8, 10):
            out[p] = (wi * ww - ww * 0.3, wi * ww + ww * 0.3)
        else:
            out[p] = (wi * ww, (wi + 1) * ww)
            wi += 1
    return out


# ------------------------------------------------------------------ le rouleau
def put(roll, img, x, bottom_row):
    """Pose une image dont le BAS touche le clavier quand le rouleau atteint bottom_row."""
    a = np.array(img)[::-1]
    h, w = a.shape[:2]
    x0, x1 = max(0, x), min(COLS, x + w)
    r0, r1 = max(0, bottom_row), min(len(roll), bottom_row + h)
    if x1 <= x0 or r1 <= r0:
        return
    src = a[r0 - bottom_row:r1 - bottom_row, x0 - x:x1 - x]
    dst = roll[r0:r1, x0:x1]
    dst[src[..., 3] > 0] = src[src[..., 3] > 0]


def build_roll(story, medley, keys):
    """-> (rouleau complet, rouleau des images seules, ligne du final, ligne du texte, ligne de fin)"""
    rpb, fin = story["rpb"], story["finale"]
    fin_row = int(FIRST + rpb * medley.beats + 12)
    total = fin_row + fin["big"].height + 20 + sum(t.height + 10 for t in fin["texts"]) + 1000
    pictures = np.zeros((total, COLS, 4), np.uint8)
    for beat, items in story["rows"]:
        for img, x, dy in items:
            put(pictures, img, x, int(round(FIRST + rpb * beat)) + dy)
    put(pictures, fin["big"], (COLS - fin["big"].width) // 2, fin_row)
    text_row = r = fin_row + fin["big"].height + 20
    for t in reversed(fin["texts"]):                         # la 1re ligne doit se lire au-dessus
        put(pictures, t, (COLS - t.width) // 2, r)
        r += t.height + 10
    end_row, trail = r, list(fin["trail"])
    for k, row in enumerate(range(r + 8, total - 30, 34)):   # frise jusqu'à l'horizon : jamais de vide à la fin
        for j in range(4):
            put(pictures, emoji(trail[(j + k) % len(trail)], 24), 5 + j * 33, row)

    # notes dorées : la mélodie, sur ses vraies touches, détourée pour rester lisible
    gold, core = np.zeros((total, COLS), bool), np.zeros((total, COLS), bool)
    for b, d, p in medley.melody:
        c = int(round(sum(keys[p]) / 2 - 1.5))
        r0, r1 = int(round(FIRST + rpb * b)), int(round(FIRST + rpb * (b + d))) - 3
        gold[r0:r1, c:c + 3] = True
        core[r0:r1, c + 1] = True
    pictures[gold | np.roll(gold, 1, axis=1) | np.roll(gold, -1, axis=1)] = 0
    roll = pictures.copy()
    roll[gold] = (*GOLD_EDGE, 255)
    roll[core] = (*GOLD_CORE, 255)
    return roll, pictures, fin_row, text_row, end_row


# ------------------------------------------------------------------ défilement
def build_scroll(story, medley, fin_row, text_row, end_row):
    """Position du rouleau à HZ, calée sur la musique puis final majestueux -> (positions, durée, t final, t texte)"""
    rpb, tb = story["rpb"], np.array(medley.times)
    v0, v1 = rpb / (tb[1] - tb[0]), rpb / (tb[-1] - tb[-2])
    vf, t_last = story["finale_speed"], tb[-1]
    pos, t, scroll, marks = FIRST - v0 * LEAD, 0.0, [], {}
    while pos < end_row + 40:
        scroll.append(pos)
        t += 1 / HZ
        if t <= LEAD:
            pos = FIRST - v0 * (LEAD - t)
        elif t <= t_last:
            pos = FIRST + rpb * float(np.interp(t, tb, np.arange(len(tb))))
        else:
            k = min(1.0, (t - t_last) / 0.45)
            pos += (v1 + (vf - v1) * (1 - (1 - k) ** 2)) / HZ
        for name, row in (("finale", fin_row), ("text", text_row)):
            if name not in marks and pos >= row:
                marks[name] = t
    return np.array(scroll), round(t, 3), marks["finale"], marks["text"]


# ------------------------------------------------------------------ le son = les notes qui touchent le clavier
def picture_notes(pictures, scroll, medley, keys, text_t):
    """Chaque suite verticale de pixels sous une touche = une note, jouée à l'instant exact du contact."""
    grid, tb = np.arange(len(scroll)) / HZ, np.array(medley.times)
    raw = []
    for p, (x0, x1) in keys.items():
        col = (pictures[:, max(0, int(x0)):max(int(x0) + 1, int(x1)), 3] > 0).mean(axis=1) >= 0.5
        edge = np.flatnonzero(np.diff(np.r_[0, col.astype(np.int8), 0]))
        a, b = edge[::2], edge[1::2]
        ok = a < scroll[-1]
        raw += zip(np.interp(a[ok], scroll, grid), np.interp(b[ok], scroll, grid), [p] * int(ok.sum()))
    raw.sort()
    notes, last = [], {}
    for t0, t1, p in raw:
        root, tones = medley.tones_at(np.searchsorted(tb, t0 + 0.02) - 1)
        if p < 40:                                           # graves : fondamentale et quinte, sinon c'est boueux
            tones = [root, (root + 7) % 12]
        q = min((x for x in range(24, HI + 1) if x % 12 in tones), key=lambda x: (abs(x - p), x))
        if t0 - last.get(q, -1) < 0.045:
            continue
        last[q] = t0
        vel = 58 if t0 < tb[-1] else 70 if t0 < text_t else 96
        notes.append(Note(float(t0), float(max(t1, t0 + 0.12)), q, vel, 0, 0))
    return notes


def melody_notes(medley):
    def at(b):
        return float(np.interp(b, np.arange(len(medley.times)), medley.times))
    return [Note(at(b), at(b + d) - 0.02, p, 112 if b % 2 == 0 else 104, 0, 0) for b, d, p in medley.melody]


def render_audio(out, pictures, melody, duration, melody_db=3.0):
    """Deux rendus séparés, pour que la mélodie dorée ressorte toujours pareil au-dessus des images."""
    font = piano_audio.find_soundfont()
    if not font:
        raise RuntimeError("SoundFont introuvable (bash scripts/setup_piano.sh)")
    stems = []
    for name, notes in (("pictures", pictures), ("melody", melody)):
        piano_audio.write_render_midi(out / f"{name}.mid", notes, [], 0.0)
        piano_audio.render_fluidsynth(out / f"{name}.mid", out / f"{name}.wav", font, gain=0.2)
        stems.append(piano_audio._read_wav(out / f"{name}.wav"))
        (out / f"{name}.wav").unlink(missing_ok=True)
    n = int((duration + 1) * piano_audio.SR)
    stems = [np.concatenate([s, np.zeros((max(0, n - len(s)), 2), np.float32)])[:n] for s in stems]
    until = int(melody[-1].end * piano_audio.SR)
    rms = [max(1e-6, float(np.sqrt(np.mean(s[:until] ** 2)))) for s in stems]
    mix = stems[0] + stems[1] * (rms[0] / rms[1]) * 10 ** (melody_db / 20)
    mix = (mix / max(1e-6, float(np.abs(mix).max())) * 0.8).astype(np.float32)
    wavfile.write(out / "dry.wav", piano_audio.SR, mix)
    piano_audio.process(out / "dry.wav", out / "audio.wav", duration, fade_out=0.45, wet=0.15, work_dir=out)
    (out / "dry.wav").unlink(missing_ok=True)


# ------------------------------------------------------------------ titre
def make_header(path, story, size):
    """Portrait : 2 lignes centrées. Paysage : bloc en haut à gauche, à côté des images lointaines."""
    portrait = story["format"] == "portrait"
    max_w = size[0] - 130 if portrait else 490
    lines = [(story["header"][0], 100 if portrait else 88, (255, 255, 255)),
             (story["header"][1], 112 if portrait else 94, (255, 214, 64))]
    if story.get("badge"):
        lines.append((story["badge"], 46, (190, 210, 255)))

    def font_at(s):
        return ImageFont.truetype(str(FONT_DIR / "Anton-Regular.ttf"), s)

    fitted = []
    for k, (txt, s, col) in enumerate(lines):
        limit = 425 if k == 2 and not portrait else max_w    # le badge, plus bas, est près des images
        while font_at(s).getlength(txt) > limit:
            s -= 2
        fitted.append((txt, s, col))
    w = size[0] if portrait else max_w + 30
    im = Image.new("RGBA", (w, int(sum(s * 1.2 for _, s, _ in fitted)) + 30), (0, 0, 0, 0))
    d, y = ImageDraw.Draw(im), 10
    for txt, s, col in fitted:
        d.text((w / 2 if portrait else 12, y), txt, font=font_at(s), fill=(*col, 255),
               anchor="mt" if portrait else "lt", stroke_width=7, stroke_fill=(0, 0, 0, 255))
        y += int(s * 1.18)
    im.save(path)


def compose(concept):
    """Tout ce qui se calcule sans rendu : histoire, musique, rouleau, défilement, notes."""
    story, keys = build(concept), key_columns()
    medley = Medley(story["sections"], LEAD, story["melody_shift"])
    roll, pictures, fin_row, text_row, end_row = build_roll(story, medley, keys)
    scroll, duration, finale_t, text_t = build_scroll(story, medley, fin_row, text_row, end_row)
    return {"story": story, "medley": medley, "keys": keys, "roll": roll, "pictures": pictures, "scroll": scroll,
            "duration": duration, "finale_t": finale_t, "text_t": text_t, "fin_row": fin_row}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job")
    ap.add_argument("--concept")
    ap.add_argument("--fps", type=int, default=60)
    ap.add_argument("--ss", type=int, default=2, help="suréchantillonnage du rendu 3D (1 = deux fois plus rapide, arêtes moins lisses)")
    a = ap.parse_args()
    job = json.loads(Path(a.job).read_text(encoding="utf-8"))
    cid = a.concept or job.get("resources", {}).get("note_art_concept")
    try:
        concept = load_concept(cid)
    except (OSError, ValueError) as e:
        log(f"ERREUR : {e}")
        return 1
    out = Path(job["work_dir"]) / "piano"
    out.mkdir(parents=True, exist_ok=True)

    m = compose(concept)
    story, medley, roll, scroll, duration = m["story"], m["medley"], m["roll"], m["scroll"], m["duration"]
    finale_t, text_t = m["finale_t"], m["text_t"]
    cam = dict(CAMERA[story["format"]])
    W, H = cam.pop("size")
    if story.get("far_rows"):
        cam["far_rows"] = story["far_rows"]                  # réponse cachée au loin jusqu'au dernier moment
    pics, melody = picture_notes(m["pictures"], scroll, medley, m["keys"], text_t), melody_notes(medley)
    render_audio(out, pics, melody, duration)

    # --- fichiers de la scène
    roll[roll[..., 3] == 0] = 0                              # alpha 0/255 : déjà « prémultiplié »
    parts = range(0, len(roll), PART)
    for i, r in enumerate(parts):
        Image.fromarray(roll[r:r + PART]).save(out / f"roll_{i}.png")
    (out / "scroll.txt").write_text("\n".join(f"{p:.4f}" for p in scroll), encoding="utf-8")
    tb, hits = medley.times, {int(b) for b, _ in story["rows"]}
    beats = [f"{tb[b]:.4f} {0.5 + 0.5 * b / medley.beats if b in hits else 0.3:.3f}" for b in range(medley.beats)]
    beats += [f"{finale_t:.4f} 1.6", f"{text_t:.4f} 2.0"]
    (out / "beats.txt").write_text("\n".join(beats), encoding="utf-8")
    (out / "fx.txt").write_text("".join(f"{tb[b0]:.3f} {tb[min(b1, medley.beats)]:.3f} {kind}\n"
                                        for b0, b1, kind in story["fx"]), encoding="utf-8")
    make_header(out / "title.png", story, (W, H))
    sky0, sky1, glow, particles = THEMES[concept.get("theme", "night")]
    scene = {"style": "noteart", "layout": story["format"], "duration": duration, "cols": COLS, "key_lo": LO,
             "key_hi": HI, "finale_t": f"{finale_t:.3f}", "text_t": f"{text_t:.3f}", "roll_parts": len(parts),
             "ss": a.ss, "particles": particles, "sky0": "{} {} {}".format(*sky0), "sky1": "{} {} {}".format(*sky1),
             "glow": "{} {} {}".format(*glow), **cam}
    (out / "scene.txt").write_text("".join(f"{k}={v}\n" for k, v in scene.items()), encoding="utf-8")
    (out / "video.json").write_text(json.dumps({"width": W, "height": H, "fps": a.fps, "duration_s": duration}),
                                    encoding="utf-8")
    if concept.get("thumb") and story["format"] == "landscape":
        noteart_thumb.write_scene(out / "thumb", concept["thumb"], dict(scene, ss=2), put)
    meta = {"title": " ".join(story["header"]), "format": story["format"], "concept": cid, "style": "noteart",
            "thumb_text": concept.get("thumb", {}).get("text", ""), "thumb_time": tb[int(medley.beats * 0.8)]}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    log(f"« {cid} » ({concept['mechanic']}) : {duration:.1f} s (final à {finale_t:.1f} s), {len(story['rows'])} rangées, "
        f"{len(pics)} notes + {len(melody)} dorées")
    return 0


if __name__ == "__main__":
    sys.exit(main())
