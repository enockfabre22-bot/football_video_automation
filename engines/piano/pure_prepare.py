"""
pure_prepare.py — Préparation du style "pure" : tutoriel « notes qui tombent » pur, sans mains ni décor (TikTok).

Usage : python engines/piano/pure_prepare.py <job.json> [--max-seconds 105] [--look mono|duo|liquid|paper]
                                            [--framing close|wide] [--start 0] [--fps 60]

Construction (étude des gros comptes, 2026-12-13) :
  1. le passage le plus connu, tout de suite, la MÉLODIE SEULE, clavier en gros plan ;
  2. le même passage à DEUX MAINS, la caméra s'élargit d'un cran, puis la chanson continue.
Début du passage : data/playlists/hooks.json (vérifié à la main) sinon piano_midi.choose_excerpt.
Cadrage : plans FIXES (shots), changés sur une barre de mesure seulement quand la musique l'exige ; "wide" = un seul plan large.

Écrit dans <work_dir>/piano/ : scene.txt, notes.txt, shots.txt, bars.txt, names.png, label_*.png, font.ttf, audio.wav,
video.json, meta.json. Dessin : scene/pure_scene.cpp.
"""
import argparse
import copy
import json
import random
import shutil
import sys
import time
import zlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import piano_audio
import piano_midi
from hands import key_x
from prepare import FONT_DIR, clean_names, detect_key_fifths
from tutorial_arrange import extract_melody

BASE = Path(__file__).resolve().parents[2]
HOOKS = BASE / "data" / "playlists" / "hooks.json"
W, H = 1080, 1920
LEAD = 1.25                       # 1re note : les notes sont déjà visibles, la caméra finit de s'approcher
RING = 2.2                        # résonance finale
CLOSE, WIDE_MAX = 15.0, 33.0      # touches blanches à l'écran : au plus près, au plus large
SIDE = 1.3                        # marge (touches) de chaque côté des notes
SOLO = (6.5, 15.0)                # durée de la mélodie seule
SHOT_MIN, SHOT_COST = 7.0, 4.0    # durée minimale d'un plan (s), prix d'un changement (plus haut = moins de zooms)
OPEN = 1.5                        # la caméra s'élargit juste avant l'arrivée de la 2e main
NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B", "Db", "Eb", "Gb", "Ab", "Bb"]

# (main droite, main gauche) ; fond noir pur sauf "paper"
LOOKS = {
    "mono": [((255, 122, 28), None), ((255, 44, 214), None), ((255, 212, 0), None), ((0, 214, 255), None), ((60, 230, 90), None),
             ((255, 58, 70), None), ((150, 96, 255), None)],
    "duo": [((0, 208, 255), (255, 64, 160)), ((90, 235, 80), (40, 140, 255)), ((255, 196, 0), (255, 70, 60)), ((255, 92, 200), (130, 100, 255)),
            ((255, 140, 30), (0, 200, 190))],
    "liquid": [((255, 84, 60), (60, 120, 255)), ((60, 215, 255), (190, 80, 255)), ((255, 190, 40), (255, 70, 110)), ((90, 240, 150), (40, 150, 255))],
    "paper": [((232, 58, 56), (255, 255, 255)), ((122, 84, 226), (255, 208, 64)), ((28, 138, 226), (255, 132, 60)), ((20, 160, 110), (255, 176, 196))],
}
LOOK_WEIGHTS = {"mono": 4, "duo": 4, "paper": 2, "liquid": 1}     # liquid : rendu deux fois plus long


def log(msg):
    print(f"      [PURE] {msg}", flush=True)


# --------------------------------------------------------------------------- #
# Musique
# --------------------------------------------------------------------------- #
def hook_start(midi, song):
    """Début du passage connu : (secondes, vérifié à la main ?)."""
    try:
        rel = midi.resolve().relative_to((BASE / "assets" / "library").resolve()).as_posix()
        found = [h["start"] for h in json.loads(HOOKS.read_text(encoding="utf-8")).values()
                 if isinstance(h, dict) and h.get("file") == rel and "start" in h]
    except (OSError, ValueError):
        found = []
    if found:
        return float(found[0]), True
    return float(piano_midi.choose_excerpt(song, 60.0)[0]), False


def solo_length(song, s0, notes):
    """Longueur de la mélodie seule : 4 ou 8 mesures de préférence, là où la phrase respire."""
    j = min(range(len(song.bars)), key=lambda i: abs(song.bars[i] - s0))
    best = None
    starts = np.array([n.start for n in notes])
    for k in range(1, len(song.bars) - j):
        length = song.bars[j + k] - song.bars[j]
        if length > SOLO[1]:
            break
        if length < SOLO[0]:
            continue
        before = starts[(starts > s0 - 0.03) & (starts < s0 + length - 0.05)]
        gap = (s0 + length - before.max()) if len(before) else 0
        score = (1.0 if k % 4 == 0 else 0.45 if k % 2 == 0 else 0) + 0.25 * min(gap, 1.5) - 0.05 * abs(length - 10)
        if best is None or score > best[0]:
            best = (score, length)
    return best[1] if best else None


def solo_notes(song, s0, length):
    """La voix que tout le monde reconnaît, seule : ligne du dessus de la main droite (ou le riff de la gauche si elle joue seule)."""
    beat = float(np.median(np.diff(song.beats))) if len(song.beats) > 2 else 0.5
    inside = [copy.copy(n) for n in song.notes if s0 - 0.03 <= n.start < s0 + length - 0.05]
    right = [n for n in inside if n.hand == 0]
    if len(right) < 0.9 * length and len(inside) > 1.5 * len(right):     # riff à la main gauche : on garde tout le passage tel quel
        right = inside
    mel = extract_melody(right, beat)
    if len(mel) < 0.7 * length:
        mel = right
    for a, b in zip(mel, mel[1:]):
        if b.start > a.start + 0.02:
            a.end = min(max(a.end, min(b.start, a.start + 0.9 * beat)), b.start) if b.pitch != a.pitch else min(a.end, b.start - 0.03)
    for n in mel:
        n.end, n.hand = min(n.end, s0 + length + 0.05), 0
        n.velocity = int(np.clip(n.velocity + 16, 70, 112))
    return mel


def fold(notes):
    """Basses trop éloignées remontées d'une octave : les touches restent assez larges pour lire les notes."""
    top = np.percentile([key_x(n.pitch) for n in notes], 99.5)
    limit, moved = WIDE_MAX - 2 * SIDE, 0
    for n in notes:
        while top - key_x(n.pitch) > limit and n.pitch < 60:
            n.pitch += 12
            moved += 1
        while key_x(n.pitch) > top + 1 and key_x(n.pitch) - top > 3 and n.pitch > 84:
            n.pitch -= 12
            moved += 1
    last, out = {}, []
    for n in sorted(notes, key=lambda n: (n.start, -n.velocity)):
        p = last.get(n.pitch)
        if p is not None and n.start - p.start < 0.03:
            p.end = max(p.end, n.end)
            continue
        if p is not None and p.end > n.start - 0.02:
            p.end = max(p.start + 0.04, n.start - 0.02)
        last[n.pitch] = n
        out.append(n)
    return out, moved


def build(song, midi, max_seconds, start=None):
    """Assemble la vidéo : (notes, pédale, mesures, instant où la 2e main arrive ou 0, fin de la dernière note)."""
    s0, checked = (start, True) if start is not None else hook_start(midi, song)
    first = next((n.start for n in song.notes if n.start >= s0 - 0.03), song.notes[0].start)
    s0 = first
    right = [n for n in song.notes if n.hand == 0]
    length = solo_length(song, s0, right)
    notes, pedal, bars = [], [], []
    t = LEAD
    low = [n.start for n in song.notes if n.hand == 1 and n.start >= s0 - 0.03]
    if length and (not low or sum(x < s0 + length for x in low) < 4 or low[0] > s0 + 0.5 * length):
        length = None                                                # le morceau commence déjà par la mélodie seule
    if length:
        solo = solo_notes(song, s0, length)
        for n in solo:
            n.start, n.end = n.start - s0 + t, n.end - s0 + t
        notes += solo
        pedal += [(p - s0 + t, v) for p, v in song.pedal if s0 - 0.01 <= p < s0 + length - 0.05] + [(t + length - 0.03, 0)]
        bars += [b - s0 + t for b in song.bars if s0 - 0.01 <= b < s0 + length - 0.05]
        t += length
    both = t if length else t + low[0] - s0 if low and low[0] - s0 > 4 else 0.0
    s1 = min(song.length, s0 + max_seconds - t)
    if s1 < song.length - 1.0:                                       # coupe propre : fin d'une phrase de 4 mesures si possible
        j = min(range(len(song.bars)), key=lambda i: abs(song.bars[i] - s0))
        ends = [(b, (i - j) % 4 == 0) for i, b in enumerate(song.bars) if s0 + 12 < b <= s1]
        four = [b for b, f in ends if f and b > s1 - 14]
        s1 = four[-1] if four else ends[-1][0] if ends else s1
    cut = s1 < song.length - 1.0
    rest = [copy.copy(n) for n in song.notes if s0 - 0.03 <= n.start < s1 + (0.06 if cut else 0.1)]
    if cut:                                                          # l'accord du temps suivant est gardé, tenu : la phrase se pose
        for n in rest:
            if n.start > s1 - 0.06:
                n.end = max(n.end, n.start + 1.6)
            else:
                n.end = min(n.end, s1 + 0.4)
    for n in rest:
        n.start, n.end = n.start - s0 + t, n.end - s0 + t
    notes += rest
    pedal += [(p - s0 + t, v) for p, v in song.pedal if s0 - 0.01 <= p < s1 + 0.2]
    bars += [b - s0 + t for b in song.bars if s0 - 0.01 <= b <= s1 + 0.1]
    notes, moved = fold(notes)
    log(f"Départ à {s0:.1f} s{' (passage vérifié)' if checked else ''}, mélodie seule {length or 0:.1f} s, {moved} notes d'extrémité rapprochées")
    return notes, sorted(pedal, key=lambda p: p[0]), bars, both, max(n.end for n in notes)


# --------------------------------------------------------------------------- #
# Cadrage : une suite de plans fixes
# --------------------------------------------------------------------------- #
def shots(notes, bars, duration, framing, look_s, both):
    """[(début, bord gauche, touches visibles)] : programmation dynamique sur les mesures (peu de plans, le plus serrés possible)."""
    x = np.array([key_x(n.pitch) for n in notes])
    a = np.array([n.start for n in notes])
    e = np.array([n.end for n in notes])

    def frame(t0, t1, ahead=0.55):
        m = (a < t1 + ahead * look_s) & (e > t0)                     # ce qui est joué, et l'essentiel de ce qui arrive
        if not m.any():
            return None
        lo, hi = x[m].min() - SIDE, x[m].max() + SIDE
        keys = float(np.clip(hi - lo, CLOSE, 52))
        return float(np.clip((lo + hi) / 2 - keys / 2, 0, 52 - keys)), keys
    if framing == "wide":
        lo, keys = frame(0, duration)
        keys2 = max(keys, 24.0)
        return [(0.0, float(np.clip(lo + keys / 2 - keys2 / 2, 0, 52 - keys2)), keys2)]
    solo = []
    if both > 0:                                                     # la mélodie seule a toujours son gros plan
        solo = [(0.0, *frame(0, both - 0.05, 0))]
        both -= OPEN
    cuts = [max(0.0, both)] + [b for b in bars if max(LEAD + 1, both + SHOT_MIN) < b < duration - 4] + [duration]
    best = [(0.0, None, None)] + [(1e9, None, None)] * (len(cuts) - 1)
    for j in range(1, len(cuts)):
        for i in range(j):
            if cuts[j] - cuts[i] < SHOT_MIN and not (i == 0 and j == len(cuts) - 1):
                continue
            f = frame(cuts[i], cuts[j])
            if f is None or best[i][0] > 1e8:
                continue
            cost = best[i][0] + (cuts[j] - cuts[i]) * np.log(f[1] / CLOSE) + (SHOT_COST if i else 0)
            if cost < best[j][0]:
                best[j] = (cost, i, f)
    out, j = [], len(cuts) - 1
    while j > 0:
        _, i, f = best[j]
        out.append((cuts[i], *f))
        j = i
    return solo + out[::-1]


# --------------------------------------------------------------------------- #
# Textes
# --------------------------------------------------------------------------- #
def names_atlas(path, ink):
    """Noms des notes, blancs à contour noir (lisibles sur toutes les couleurs) : une case de 160x120 par nom."""
    img = Image.new("RGBA", (160 * len(NAMES), 120), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(str(FONT_DIR / "Poppins-Bold.ttf"), 84)
    for i, name in enumerate(NAMES):
        d.text((160 * i + 80, 60), name, font=f, anchor="mm", fill=(255, 255, 255, 255), stroke_width=11, stroke_fill=ink + (255,))
    img.save(path)


def label(text, path, size, fg, bg, width=820):
    """Étiquette arrondie façon TikTok."""
    f = ImageFont.truetype(str(FONT_DIR / "Poppins-Bold.ttf"), size)
    while f.getlength(text) > width and size > 24:
        size -= 2
        f = ImageFont.truetype(str(FONT_DIR / "Poppins-Bold.ttf"), size)
    w, h = int(f.getlength(text) + size * 1.1), int(size * 1.62)
    k = 3
    big = Image.new("RGBA", (w * k, h * k), bg + (0,))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=int(h * k * 0.30), fill=bg + (255,))
    img = big.resize((w, h), Image.LANCZOS)
    ImageDraw.Draw(img).text((w / 2, h / 2 + size * 0.02), text, font=f, fill=fg + (255,), anchor="mm")
    img.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job")
    ap.add_argument("--max-seconds", type=float, default=105.0)
    ap.add_argument("--look", choices=LOOKS)
    ap.add_argument("--color", type=int)
    ap.add_argument("--framing", choices=("close", "wide"))
    ap.add_argument("--start", type=float)
    ap.add_argument("--fps", type=int, default=60)
    a = ap.parse_args()
    t_start = time.time()
    job = json.loads(Path(a.job).read_text(encoding="utf-8"))
    res, meta = job.get("resources") or {}, job.get("metadata") or {}
    midi = Path(res["midi_file"])
    soundfont = piano_audio.find_soundfont()
    if not soundfont:
        log("ERREUR : aucun SoundFont dans assets/soundfonts/ (voir scripts/setup_piano.sh)")
        return 1
    out = Path(job["work_dir"]) / "piano"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    rng = random.Random(zlib.crc32(str(job.get("job_id", "")).encode()))
    look = a.look or rng.choices(list(LOOK_WEIGHTS), list(LOOK_WEIGHTS.values()))[0]
    right, left = LOOKS[look][(a.color if a.color is not None else rng.randrange(99)) % len(LOOKS[look])]
    left = left or right

    song = piano_midi.load_song(str(midi))
    if song.flat_velocity:
        piano_midi.humanize_velocities(song, midi.stem)
    if not song.has_pedal:
        piano_midi.auto_pedal(song)
    notes, pedal, bars, both, end = build(song, midi, a.max_seconds, a.start)
    duration = round(end + RING, 3)

    piano_audio.write_render_midi(out / "render.mid", notes, pedal, 0.0)
    piano_audio.render_fluidsynth(out / "render.mid", out / "dry.wav", soundfont)
    piano_audio.process(out / "dry.wav", out / "audio.wav", duration, fade_out=1.6, work_dir=out)
    (out / "dry.wav").unlink(missing_ok=True)

    # --- vitesse de chute : calme (~430 px/s en gros plan), un peu plus vite si les notes sont serrées
    rh = sorted({round(n.start, 2) for n in notes if n.hand == 0})
    tight = float(np.percentile(np.diff(rh), 25)) if len(rh) > 8 else 0.3
    speed = float(np.clip(64 / max(tight, 0.05), 400, 560))
    rate = len(notes) / max(1.0, end - LEAD)
    framing = a.framing or ("wide" if rng.random() < (0.70 if rate > 9 else 0.20) else "close")
    plan = shots(notes, bars, duration, framing, 1275 / speed, both)

    title, artist = clean_names(meta.get("song_title") or midi.stem, "artist_title")
    paper = look == "paper"
    fg, bg = ((255, 255, 255), (24, 22, 30)) if paper else ((12, 12, 18), (255, 255, 255))
    label(title, out / "label_title.png", 58, fg, bg)
    label("Melody", out / "label_a.png", 40, fg, bg)
    label("Both hands", out / "label_b.png", 40, fg, bg)
    label("Which song next?", out / "label_c.png", 40, fg, bg)
    names_atlas(out / "names.png", (20, 18, 26) if paper else (0, 0, 0))
    rgb = lambda c: ",".join(map(str, c))
    scene = {"style": "pure", "look": look, "duration": duration, "both": round(both, 3), "speed": round(speed, 1),
             "flats": int(detect_key_fifths(notes) < 0), "right": rgb(right), "left": rgb(left), "zoom_in": int(framing == "close")}
    write = lambda name, rows: (out / name).write_text("".join(f"{r}\n" for r in rows), encoding="utf-8")
    write("scene.txt", [f"{k}={v}" for k, v in scene.items()])
    write("notes.txt", [f"{n.start:.4f} {n.end:.4f} {n.pitch} {n.velocity} {n.hand}" for n in notes])
    write("shots.txt", [f"{t:.3f} {x:.3f} {k:.3f}" for t, x, k in plan])
    write("bars.txt", [f"{b:.3f}" for b in bars])
    shutil.copy2(FONT_DIR / "Poppins-SemiBold.ttf", out / "font.ttf")
    (out / "video.json").write_text(json.dumps({"width": W, "height": H, "fps": a.fps, "duration_s": duration}), encoding="utf-8")
    (out / "meta.json").write_text(json.dumps(
        {"title": title, "artist": artist, "format": "portrait", "style": "pure", "look": look, "framing": framing, "duration": duration,
         "thumb_time": min(both + 3.0, duration / 2), "shots": plan, "notes_per_s": round(rate, 1)}, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"« {title} » : {duration:.1f} s, look {look}, cadrage {framing}, plans "
        + " ".join(f"{t:.0f}s:{k:.0f}" for t, _, k in plan) + f" touches, {rate:.1f} notes/s (préparé en {time.time() - t_start:.0f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
