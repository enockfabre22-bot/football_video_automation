"""
hands_prepare.py — Préparation du style "hands" : une chanson (presque) complète jouée par deux mains dessinées.

Usage : python engines/piano/hands_prepare.py <job.json> [--excerpt full|chorus] [--max-seconds 240] [--theme sky]
                                             [--start 0] [--fps 60]
  full = la chanson depuis le début ; chorus = version courte, directement sur le refrain.
Chansons jouables proprement : data/hands/songs.json (scripts/hands_catalog.py, mêmes fonctions select / perform).

Écrit dans <work_dir>/piano/ : scene.txt, notes.txt, bars.txt, anim.bin (caméra + mains, une ligne par image,
voir struct Frame dans hands_scene.cpp), polices, audio.wav, video.json, meta.json. Le mouvement vient de hands.py ;
la préparation échoue si un doigt tombe à côté de sa touche (jamais de vidéo fausse publiée).
"""
import argparse
import copy
import json
import shutil
import sys
import time
import zlib
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d, maximum_filter1d, minimum_filter1d

import hands
import piano_audio
import piano_midi
from prepare import FONT_DIR, clean_names, detect_key_fifths

W, H = 1080, 1920
LEAD = 0.9                     # temps avant la 1re note : les notes tombent déjà, les mains se placent
LOOKAHEAD = 2.5
HIT = 0.60
MIN_KEYS, MARGIN = 15.0, 2.0   # zoom maximal (touches blanches visibles), marge autour des notes
SKIN = {"skin": (255, 214, 184), "shade": (232, 160, 132), "lite": (255, 238, 222)}
THEMES = {                     # fond haut / bas, encre, main droite, main gauche, touches
    "sky": ((214, 229, 255), (241, 232, 255), (38, 32, 72), (255, 92, 122), (58, 124, 255), (255, 253, 248)),
    "mint": ((208, 243, 232), (236, 250, 232), (22, 50, 58), (255, 112, 84), (0, 150, 136), (255, 254, 248)),
    "lilac": ((231, 219, 255), (255, 232, 244), (50, 30, 80), (236, 72, 153), (124, 92, 246), (255, 253, 250)),
    "lemon": ((255, 243, 196), (255, 229, 205), (62, 38, 36), (239, 83, 80), (38, 132, 190), (255, 254, 248)),
    "night": ((24, 26, 60), (48, 38, 92), (12, 12, 34), (255, 122, 144), (92, 160, 255), (246, 244, 255)),
}


def log(msg):
    print(f"      [MAINS] {msg}", flush=True)


def camera(notes, anim, frames, fps):
    """Largeur de touche et bord gauche par image : toutes les notes visibles ET les mains tiennent dans le cadre."""
    lo, hi = np.full(frames, np.inf), np.full(frames, -np.inf)
    for n in notes:
        a, b = int((n.start - LOOKAHEAD * 0.9) * fps), int((n.end + 0.3) * fps)
        x = hands.key_x(n.pitch)
        a, b = max(0, a), min(frames, b)
        lo[a:b] = np.minimum(lo[a:b], x)
        hi[a:b] = np.maximum(hi[a:b], x)
    lo, hi = np.where(np.isinf(lo), 1e3, lo), np.where(np.isinf(hi), -1e3, hi)
    wide, smooth = int(3.6 * fps), 0.9 * fps
    lo = minimum_filter1d(lo, 2 * wide + 1, mode="nearest") - MARGIN
    hi = maximum_filter1d(hi, 2 * wide + 1, mode="nearest") + MARGIN
    need = np.maximum(hi - lo, MIN_KEYS)
    mid = 0.5 * (lo + hi)
    need, mid = gaussian_filter1d(need, smooth, mode="nearest"), gaussian_filter1d(mid, smooth, mode="nearest")
    need = np.clip(need, MIN_KEYS, 52)
    left = np.clip(mid - need / 2, 0, 52 - need)
    return W / need, left


def intro_start(song, longest=5.5):
    """Début du morceau, ou plus loin (sur une mesure) si l'accompagnement joue seul trop longtemps avant la mélodie."""
    first = song.notes[0].start
    melody = next((n.start for n in song.notes if n.hand == 0), first)
    if melody - first <= longest:
        return first
    bars = [b for b in song.bars if melody - longest <= b < melody - 1.0]
    return bars[0] if bars else first


def select(song, max_seconds, excerpt="full", start=None):
    """Passage joué (début, fin dans le morceau) et ses notes, sans celles que deux mains ne peuvent pas jouer."""
    if excerpt == "chorus" and start is None:
        start = piano_midi.choose_excerpt(song, max_seconds)[0]
    s0 = start if start is not None else intro_start(song)
    s1 = min(song.length, s0 + max_seconds)
    if s1 < song.length - 0.5:                                   # coupe propre : sur un début de mesure
        s1 = max([b for b in song.bars if s0 + 5 < b <= s1] or [s1])
    src = [copy.copy(n) for n in song.notes if s0 - 0.01 <= n.start < s1 - 0.02]
    total = len(src)
    src = hands.playable(src)
    s0 = src[0].start if start is not None else min(s0, src[0].start)
    return src, s0, s1, total


def perform(src, duration, fps):
    """Les mains jouent : (notes raccourcies et doigtées, mouvement, mesures, message d'erreur ou None)."""
    notes = [copy.copy(n) for n in src]
    anim, info = hands.animate(notes, duration, fps)
    report = hands.check(notes, anim, fps)
    bad = report["attaques_a_cote"] + report["attaques_mal_posees"] > 0 or info["non_jouees"] > 0.04 * len(notes)
    return notes, anim, {**info, **report}, "morceau injouable proprement par les mains" if bad else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job")
    ap.add_argument("--theme", choices=THEMES)
    ap.add_argument("--excerpt", choices=("full", "chorus"), default="full")
    ap.add_argument("--max-seconds", type=float, default=240.0)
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
    seed = zlib.crc32(str(job.get("job_id", "")).encode())
    theme = a.theme or list(THEMES)[seed % len(THEMES)]

    song = piano_midi.load_song(str(midi))
    if song.flat_velocity:
        piano_midi.humanize_velocities(song, midi.stem)
    if not song.has_pedal:
        piano_midi.auto_pedal(song)
    src, s0, s1, total = select(song, a.max_seconds, a.excerpt, a.start)
    log(f"{total - len(src)} notes injouables retirées sur {total}")
    off = LEAD - s0
    for n in src:
        n.start, n.end = n.start + off, n.end + off
    end = max(n.end for n in src)
    duration = round(end + 1.7, 3)

    # --- son : les vraies durées du fichier
    pedal = [(t + off, v) for t, v in song.pedal if s0 - 0.01 <= t < s1]
    piano_audio.write_render_midi(out / "render.mid", src, pedal, 0.0)
    piano_audio.render_fluidsynth(out / "render.mid", out / "dry.wav", soundfont)
    piano_audio.process(out / "dry.wav", out / "audio.wav", duration, fade_out=1.4, work_dir=out)
    (out / "dry.wav").unlink(missing_ok=True)

    # --- mains
    notes, anim, report, error = perform(src, duration, a.fps)
    log(f"Mains : {report}")
    if error:
        log(f"ERREUR : {error}")
        return 1
    frames = len(anim)
    w, left = camera(notes, anim, frames, a.fps)
    data = np.concatenate([w[:, None], left[:, None], anim.reshape(frames, -1)], axis=1).astype(np.float32)
    data.tofile(out / "anim.bin")

    title, artist = clean_names(meta.get("song_title") or midi.stem, "artist_title")
    bg0, bg1, ink, right, lft, key = THEMES[theme]
    fifths = detect_key_fifths(src)
    scene = {"style": "hands", "duration": duration, "lookahead": LOOKAHEAD, "hit": HIT, "flats": int(fifths < 0),
             "title": title.replace("=", " "), "artist": artist.replace("=", " "), "bg0": bg0, "bg1": bg1, "ink": ink, "right": right,
             "left": lft, "key": key, **SKIN}
    write = lambda name, rows: (out / name).write_text("".join(f"{r}\n" for r in rows), encoding="utf-8")
    write("scene.txt", [f"{k}={','.join(map(str, v)) if isinstance(v, tuple) else v}" for k, v in scene.items()])
    write("notes.txt", [f"{n.start:.4f} {n.end:.4f} {n.pitch} {n.velocity} {n.hand}" for n in notes])
    write("bars.txt", [f"{b + off:.3f}" for b in song.bars if s0 - 0.01 <= b <= s1 + 0.1])
    shutil.copy2(FONT_DIR / "Poppins-Bold.ttf", out / "font.ttf")
    shutil.copy2(FONT_DIR / "Poppins-SemiBold.ttf", out / "font2.ttf")
    (out / "video.json").write_text(json.dumps({"width": W, "height": H, "fps": a.fps, "duration_s": duration}), encoding="utf-8")
    (out / "meta.json").write_text(json.dumps(
        {"title": title, "artist": artist, "format": "portrait", "style": "hands", "theme": theme, "duration": duration,
         "thumb_time": 2.5, "hands": report, "keys_visible": [round(float(W / w.max()), 1), round(float(W / w.min()), 1)]},
        ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"« {title} » : {duration:.1f} s, décor {theme}, {W / w.max():.0f} à {W / w.min():.0f} touches visibles (préparé en {time.time() - t_start:.0f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
