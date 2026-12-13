"""
playlist_prepare.py — Préparation du style "playlist" : un jeu musical. Plusieurs chansons très connues s'enchaînent,
un panneau se remplit : le titre de chacune est caché quelques secondes (« ? ? ? »), puis révélé.

Usage : python engines/piano/playlist_prepare.py <job.json> [--concept guess_movie] [--fps 60]

Concept = data/playlists/concepts/<id>.json (format : data/playlists/README.md), chansons = data/playlists/hooks.json.
Trois mises en page : liste, duel ("columns" : les chansons alternent gauche, droite...), grille ("layout": "grid", 12 chansons).

Écrit dans <work_dir>/piano/ : scene.txt, notes.txt, songs.txt (une ligne par chanson), cell_<i>_{a,b}.png (caché / révélé),
title.png, end.png, cols.png, font.ttf, audio.wav, video.json, meta.json. Dessin : scene/playlist_scene.cpp.
"""
import argparse
import colorsys
import copy
import json
import shutil
import sys
import time
import zlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy.io import wavfile

sys.path.append(str(Path(__file__).resolve().parents[2] / "app"))
import piano_audio
import piano_midi
import playlists
from hands import key_x
from prepare import FONT_DIR, detect_key_fifths

BASE = Path(__file__).resolve().parents[2]
LIBRARY = BASE / "assets" / "library"
W, H = 1080, 1920
LEAD, LAST_RING = 0.40, 1.6
SECONDS, REVEAL = 7.0, 2.6             # durée visée d'une chanson, instant où son titre apparaît
MIN_KEYS, MAX_KEYS = 17.0, 27.0        # touches blanches à l'écran
PANEL = (50, 372, 1030, 24)            # gauche, haut, droite, marge intérieure
HUES = [348, 22, 45, 130, 172, 205, 258, 305]


def log(msg):
    print(f"      [PLAYLIST] {msg}", flush=True)


def rgb(h, s=0.80, v=1.0):
    return tuple(int(255 * c) for c in colorsys.hsv_to_rgb((h % 360) / 360, s, v))


def hexa(s):
    return tuple(int(s.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))


# --------------------------------------------------------------------------- #
# Musique
# --------------------------------------------------------------------------- #
def excerpt(entry):
    """Passage connu d'une chanson : notes (temps à partir de 0), pédale, durée. Coupé sur les mesures."""
    path = LIBRARY / entry["file"]
    song = piano_midi.load_song(str(path))
    if song.flat_velocity:
        piano_midi.humanize_velocities(song, path.stem)
    if not song.has_pedal:
        piano_midi.auto_pedal(song)
    want = float(entry.get("sec", SECONDS))
    s0 = float(entry["start"]) if "start" in entry else piano_midi.choose_excerpt(song, 30.0)[0]
    ends = [b for b in list(song.bars) + [song.length] if s0 + want - 2.2 <= b <= s0 + want + 2.2]
    s1 = min(ends, key=lambda b: abs(b - s0 - want)) if ends else s0 + want
    notes = [copy.copy(n) for n in song.notes if s0 - 0.03 <= n.start < s1 - 0.06]
    if not notes:
        raise ValueError(f"aucune note dans {entry['file']} à {s0:.1f} s")
    t0 = notes[0].start
    for n in notes:
        n.start, n.end = n.start - t0, min(n.end, s1 + 0.10) - t0
    pedal = [(max(0.0, t - t0), v) for t, v in song.pedal if s0 - 0.3 <= t < s1 - 0.05]
    return notes, pedal, s1 - t0


def tidy(notes):
    """Volume égal entre les chansons, et notes trop graves remontées d'une octave : le clavier reste gros et lisible."""
    k = 86 / np.mean(sorted((n.velocity for n in notes), reverse=True)[:max(4, len(notes) // 2)])
    top = max(n.pitch for n in notes)
    for n in notes:
        n.velocity = int(np.clip(n.velocity * k, 30, 118))
    for _ in range(3):
        lo = min(n.pitch for n in notes)
        if key_x(top) - key_x(lo) <= MAX_KEYS - 2.6:
            break
        for n in notes:
            if key_x(top) - key_x(n.pitch) > MAX_KEYS - 2.6:
                n.pitch += 12
    seen, out = {}, []
    for n in sorted(notes, key=lambda n: (n.start, -n.velocity)):       # deux notes identiques après transposition
        if n.pitch in seen and n.start - seen[n.pitch].start < 0.03:
            continue
        if n.pitch in seen and seen[n.pitch].end > n.start - 0.02:
            seen[n.pitch].end = max(seen[n.pitch].start + 0.04, n.start - 0.02)
        seen[n.pitch] = n
        out.append(n)
    return out


def even_out(wav, rows):
    """Même volume perçu pour toutes les chansons (une ballade de 12 notes sonne bien moins fort qu'un tube)."""
    data = piano_audio._read_wav(wav)
    sr = piano_audio.SR
    spans = [(int(r["t0"] * sr), int(r["t1"] * sr)) for r in rows]

    def level(a, b):                                             # moyenne des passages forts, sans les silences
        x = data[a:b].reshape(b - a, -1).mean(axis=1)
        e = np.sqrt(np.array([np.mean(x[i:i + sr // 5] ** 2) for i in range(0, max(1, len(x) - sr // 5), sr // 10)]) + 1e-12)
        return 20 * np.log10(np.mean(np.sort(e)[len(e) // 3:]))
    levels = np.array([level(a, min(b, len(data))) for a, b in spans])
    gains = np.clip(np.median(levels) - levels, -6, 8)
    at, db = [0.0], [gains[0]]
    for i in range(1, len(rows)):                                # changement de gain pendant la respiration entre deux chansons
        at += [rows[i]["t0"] - 0.13, rows[i]["t0"] - 0.01]
        db += [gains[i - 1], gains[i]]
    g = 10 ** (np.interp(np.arange(len(data)) / sr, at, db) / 20)
    data = data * (g if data.ndim == 1 else g[:, None])
    wavfile.write(str(wav), sr, (data / max(1.0, float(np.abs(data).max()) / 0.98)).astype(np.float32))
    log("Volumes égalisés : " + ", ".join(f"{x:+.1f}" for x in gains) + " dB")


def window(notes):
    """Cadrage du clavier pour une chanson : (bord gauche, nombre de touches blanches)."""
    xs = [key_x(n.pitch) for n in notes]
    keys = float(np.clip(max(xs) - min(xs) + 2.6, MIN_KEYS, 52))
    return float(np.clip((max(xs) + min(xs)) / 2 - keys / 2, 0, 52 - keys)), keys


# --------------------------------------------------------------------------- #
# Textes (dessinés ici : contours, ombres, émojis)
# --------------------------------------------------------------------------- #
def font(name, size):
    return ImageFont.truetype(str(FONT_DIR / name), int(size))


def fit(text, name, size, width):
    f = font(name, size)
    while f.getlength(text) > width and size > 16:
        size -= 1
        f = font(name, size)
    return f


def draw_text(img, xy, text, f, fill, anchor="lm", stroke=0, glow=None):
    if glow:
        layer = Image.new("RGBA", img.size, glow + (0,))
        ImageDraw.Draw(layer).text(xy, text, font=f, fill=glow + (170,), anchor=anchor, stroke_width=stroke)
        img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(12)))
    ImageDraw.Draw(img).text(xy, text, font=f, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=(6, 6, 14, 255))


def header(lines, color, path, size=104):
    """Grand titre sur 1 ou 2 lignes, la dernière en couleur."""
    img = Image.new("RGBA", (W, 250), color + (0,))
    ys = [66, 178] if len(lines) > 1 else [122]
    for i, (line, y) in enumerate(zip(lines, ys)):
        f = fit(line, "Anton-Regular.ttf", size, W - 120)
        last = i == len(lines) - 1
        draw_text(img, (W / 2, y), line, f, (color if last else (255, 255, 255)) + (255,), "mm", 7, color if last else None)
    img.save(path)


def name_lines(text, h, width, narrow):
    """Nom d'une chanson : sur une ligne, ou sur deux si cela permet de l'écrire plus gros."""
    one, words = fit(text, "Poppins-Bold.ttf", h * (0.60 if not narrow else 0.50), width), text.split()
    best = ([text], one)
    for k in range(1, len(words)):
        pair = [" ".join(words[:k]), " ".join(words[k:])]
        f = fit(max(pair, key=one.getlength), "Poppins-Bold.ttf", h * 0.40, width)
        if f.size > best[1].size * 1.05 or (len(best[0]) == 2 and f.size > best[1].size):
            best = (pair, f)
    return best


def cell(size, label, text, color, path, narrow, indent):
    w, h = size
    img = Image.new("RGBA", (w, h), color + (0,))
    x = 26
    if label:
        f = fit(label, "Anton-Regular.ttf", h * 0.64, 250)
        draw_text(img, (x, h * 0.48), label, f, color + (255,), "lm", 3)
        x = indent if not narrow else x + f.getlength(label) + 22
    if text:
        lines, f = name_lines(text, h, w - x - (72 if narrow else 100), narrow)       # place de l'égaliseur à droite
        for k, line in enumerate(lines):
            draw_text(img, (x, h * (0.50 if len(lines) == 1 else 0.275 + 0.44 * k)), line, f, (255, 255, 255, 255), "lm", 3)
    else:
        f = font("Poppins-Bold.ttf", h * 0.52)
        ImageDraw.Draw(img).text((x, h * 0.50), "? ? ?", font=f, fill=(255, 255, 255, 150), anchor="lm")
    img.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job")
    ap.add_argument("--concept")
    ap.add_argument("--fps", type=int, default=60)
    a = ap.parse_args()
    t_start = time.time()
    job = json.loads(Path(a.job).read_text(encoding="utf-8"))
    cid = a.concept or (job.get("resources") or {}).get("playlist_concept")
    concept = playlists.get_concept(cid)
    if not concept:
        log(f"ERREUR : concept introuvable : {cid}")
        return 1
    soundfont = piano_audio.find_soundfont()
    if not soundfont:
        log("ERREUR : aucun SoundFont dans assets/soundfonts/ (voir scripts/setup_piano.sh)")
        return 1
    out = Path(job["work_dir"]) / "piano"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    # --- chansons bout à bout
    songs, cols = playlists.songs_of(concept), concept.get("columns")
    two = bool(cols) or concept.get("layout") == "grid"
    t, notes, pedal, rows = LEAD, [], [], []
    for i, e in enumerate(songs):
        ns, ped, length = excerpt(e)
        ns = tidy(ns)
        last = i == len(songs) - 1
        flats = int(detect_key_fifths(ns) < 0)
        for n in ns:
            n.start, n.end = n.start + t, n.end + t
            if not last:
                n.end = min(n.end, t + length + 0.02)
            notes.append((n, i))
        pedal += [(p + t, v) for p, v in ped] + ([(t + length - 0.04, 0)] if not last else [])
        x0, keys = window(ns)
        rows.append({"t0": t, "t1": t + length, "x0": x0, "keys": keys, "flats": flats})
        t += length + (0.16 if not last else 0)
    duration = round(max(t, max(n.end for n, _ in notes)) + LAST_RING, 3)

    piano_audio.write_render_midi(out / "render.mid", [n for n, _ in notes], sorted(pedal, key=lambda p: p[0]), 0.0)
    piano_audio.render_fluidsynth(out / "render.mid", out / "dry.wav", soundfont)
    even_out(out / "dry.wav", rows)
    piano_audio.process(out / "dry.wav", out / "audio.wav", duration, fade_out=1.2, work_dir=out)
    (out / "dry.wav").unlink(missing_ok=True)

    # --- panneau
    x0, y0, x1, pad = PANEL
    n_rows = len(songs) if not two else (len(songs) + 1) // 2
    head = 92 if cols else 0
    row_h = int(np.clip((600 - head) / n_rows, 58, 92))
    shift = zlib.crc32(str(job.get("job_id", "")).encode()) % len(HUES) if concept.get("shuffle_colors") else 0
    lines = []
    texts = [str(e.get("label", i // 2 + 1 if cols else i + 1)) for i, e in enumerate(songs)]
    f = font("Anton-Regular.ttf", (row_h - 10) * 0.64)           # les titres commencent tous au même endroit, juste après l'étiquette
    indent = 26 + min(250, max(f.getlength(x) for x in texts)) + 30
    for i, (e, r) in enumerate(zip(songs, rows)):
        color = hexa(cols[i % 2]["color"]) if cols else rgb(HUES[(i * len(HUES) // max(len(songs), len(HUES)) + shift) % len(HUES)])
        if two:
            half = (x1 - x0 - 3 * pad) // 2
            rect = (x0 + pad + (i % 2) * (half + pad), y0 + pad + head + (i // 2) * row_h, half, row_h - 10)
        else:
            rect = (x0 + pad, y0 + pad + i * row_h, x1 - x0 - 2 * pad, row_h - 10)
        for name, text in (("a", None), ("b", e["name"])):
            cell(rect[2:], texts[i], text, color, out / f"cell_{i}_{name}.png", two, indent)
        h, s, v = colorsys.rgb_to_hsv(*[c / 255 for c in color])
        left = rgb(h * 360 + 34, min(1.0, s * 0.92), 0.92)
        reveal = min(r["t0"] + float(e.get("reveal", REVEAL)), r["t1"] - 1.0)
        lines.append(" ".join(map(str, [f"{r['t0']:.3f}", f"{r['t1']:.3f}", f"{reveal:.3f}", f"{r['x0']:.3f}", f"{r['keys']:.3f}", r["flats"],
                                        *rect, *color, *left])))
    accent = hexa(concept.get("accent", "#ffd23f"))
    header(concept["title"], accent, out / "title.png")
    header(concept.get("end", ["HOW MANY DID YOU KNOW?", "COMMENT YOUR SCORE"]), accent, out / "end.png", 96)
    if cols:
        img = Image.new("RGBA", (W, head), (0, 0, 0, 0))
        half = (x1 - x0 - 3 * pad) // 2
        for k, c in enumerate(cols):
            f = fit(c["name"], "Anton-Regular.ttf", 66, half - 20)
            draw_text(img, (x0 + pad + k * (half + pad) + half / 2, head * 0.46), c["name"], f, hexa(c["color"]) + (255,), "mm", 5, hexa(c["color"]))
        img.save(out / "cols.png")
    write = lambda name, ls: (out / name).write_text("".join(f"{x}\n" for x in ls), encoding="utf-8")
    write("songs.txt", lines)
    write("notes.txt", [f"{n.start:.4f} {n.end:.4f} {n.pitch} {n.velocity} {n.hand + 2 * i}" for n, i in notes])
    write("scene.txt", ["style=playlist", f"duration={duration}", f"panel_x0={x0}", f"panel_y0={y0}", f"panel_x1={x1}",
                        f"panel_y1={y0 + 2 * pad + head + n_rows * row_h - 10}", f"cols_y={y0 + pad - 6}"])
    shutil.copy2(FONT_DIR / "Poppins-Bold.ttf", out / "font.ttf")
    (out / "video.json").write_text(json.dumps({"width": W, "height": H, "fps": a.fps, "duration_s": duration}), encoding="utf-8")
    (out / "meta.json").write_text(json.dumps({"title": " ".join(concept["title"]), "artist": "", "format": "portrait", "style": "playlist",
                                               "duration": duration, "thumb_time": rows[min(2, len(rows) - 1)]["t0"] + 3.5}), encoding="utf-8")
    log(f"« {' '.join(concept['title'])} » : {len(songs)} chansons, {duration:.1f} s (préparé en {time.time() - t_start:.0f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
