"""
tutorial_prepare.py — Étape 1 des tutoriels faciles (style "tutorial" du moteur piano).

Usage : python engines/piano/tutorial_prepare.py <job.json> [--mode song|medley|code|hands|levels|guess] [--theme city]

Formats :
  song    16:9, ~2 min  : une chanson en version facile, deux mains, décor selon son ambiance
  medley  16:9, ~3 min  : 5 chansons très connues, un décor par chanson
  code    9:16, 9-15 s  : la mélodie avec quelques touches numérotées (« 5 5 4 2... »), à un doigt
  hands   9:16, 11-18 s : la phrase la plus connue à deux mains
  levels  9:16, 17-27 s : la même phrase en 3 niveaux (un doigt, deux mains, pro)
  guess   9:16, 10-16 s : devine la chanson, titre révélé à la fin
Les Shorts bouclent : la dernière image s'enchaîne avec la première.

Le choix (chanson(s), format, décor) vient de job["resources"]["tutorial"] (app/tutorials.py) :
  {"mode", "theme", "songs": [{"file", "title", "artist", "start"}]}
Le son est exactement ce que l'on voit : aucune note cachée.
"""
import argparse
import json
import re
import shutil
import sys
import time
import zlib
from pathlib import Path

import numpy as np

import piano_audio
import piano_midi
import tutorial_arrange
import tutorial_themes
from prepare import FONT_DIR, clean_names, is_white

NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
LONG = ("song", "medley")
# secondes de notes visibles, haut de la zone de chute (u), durées de phrase (Shorts)
LAYOUT = {
    "song": {"lookahead": 2.9, "head": 108}, "medley": {"lookahead": 2.9, "head": 108},
    "code": {"lookahead": 2.0, "head": 590, "span": (8.5, 15.5)},
    "hands": {"lookahead": 2.3, "head": 380, "span": (10.5, 18.5)},
    "levels": {"lookahead": 2.1, "head": 500, "span": (5.4, 9.4)},
    "guess": {"lookahead": 2.1, "head": 450, "span": (9.5, 16.5)},
}
HOOKS = {
    "hands": ["IMPRESS EVERYONE WITH THIS", "SOUNDS HARD. IT'S EASY.", "YOU CAN PLAY THIS"],
    "levels": ["WHICH LEVEL CAN YOU PLAY?"],
    "guess": ["CAN YOU GUESS THE SONG?"],
}
LEVEL_THEMES = ("aurora", "gold", "city")
MEDLEY_THEMES = ("aurora", "sunset", "ocean", "city", "space", "forest", "gold")


def log(msg):
    print(f"      [TUTO] {msg}", flush=True)


def write_txt(path, rows):
    path.write_text("".join(f"{r}\n" for r in rows), encoding="utf-8")


def rgb(c):
    return ",".join(map(str, c))


def clean(v):
    return re.sub(r"[\r\n\t=]", " ", v or "").strip()


# --------------------------------------------------------------------------- #
# Clavier
# --------------------------------------------------------------------------- #
def key_range(notes, min_whites=17):
    """Clavier ajusté au morceau, terminé proprement (do ou fa à gauche, mi ou si à droite)."""
    lo, hi = min(n.pitch for n in notes), max(n.pitch for n in notes)
    while lo % 12 not in (0, 5):
        lo -= 1
    while hi % 12 not in (4, 11):
        hi += 1
    while sum(is_white(p) for p in range(lo, hi + 1)) < min_whites:
        hi += 1
        while hi % 12 not in (4, 11):
            hi += 1
    return lo, hi


def tight_range(notes, min_whites=8):
    """Shorts à une main : seulement les touches utiles, centrées."""
    lo, hi = min(n.pitch for n in notes), max(n.pitch for n in notes)
    lo -= not is_white(lo)
    hi += not is_white(hi)
    side = 0
    while sum(is_white(p) for p in range(lo, hi + 1)) < min_whites:
        if side % 2:
            lo -= 1 if is_white(lo - 1) else 2
        else:
            hi += 1 if is_white(hi + 1) else 2
        side += 1
    return lo, hi


# --------------------------------------------------------------------------- #
# Contenu : liste de parties (début, Easy, décor, titre, artiste, badge)
# --------------------------------------------------------------------------- #
def load_songs(spec):
    songs = []
    for s in spec["songs"]:
        title, artist = s.get("title"), s.get("artist", "")
        if not title:
            title, artist = clean_names(Path(s["file"]).stem, "artist_title")
        title = re.sub(r"\s*\([^)]*\)", "", title).strip() or title      # « (Star Wars) » : inutile à l'écran
        songs.append({**s, "title": clean(title), "artist": clean(artist),
                      "midi": piano_midi.load_song(str(s["file"])), "start": s.get("start", "auto")})
    return songs


def short_phrase(song, mode):
    shortest, longest = LAYOUT[mode]["span"]
    easy = tutorial_arrange.arrange(song["midi"], max_seconds=longest * 1.9, min_seconds=longest, start=song["start"], double=song.get("double", False),
                                    ending=False, gentle=False)
    cut, score = tutorial_arrange.phrase(easy, shortest, longest, 9 if mode == "code" else 99)
    if cut is None:
        raise ValueError(f"pas de phrase utilisable pour le format {mode}")
    if mode in ("code", "guess"):                                        # la mélodie seule, calée sur sa 1re note
        mel = [n for n in cut.notes if n.hand == 0]
        t0 = mel[0].start
        for n in mel:
            n.start, n.end = n.start - t0, n.end - t0
        cut.notes = mel
        cut.bars = [b - t0 for b in cut.bars if b - t0 > -0.01]
        cut.chords = [(max(0, a - t0), b - t0, r, k) for a, b, r, k in cut.chords if b > t0]
    return cut, score


def code_lines(mel, labels):
    """La mélodie en lignes de 4 à 8 signes, coupées aux respirations."""
    gaps = [b.start - a.start for a, b in zip(mel, mel[1:])]
    med = float(np.median(gaps))
    lines, cur = [], []
    for i, n in enumerate(mel):
        cur.append(n)
        if i < len(gaps) and (len(cur) >= 8 or (len(cur) >= 4 and gaps[i] >= 1.7 * med)):
            lines.append(cur)
            cur = []
    if cur:
        if lines and len(cur) < 3 and len(lines[-1]) + len(cur) <= 10:
            lines[-1] += cur
        else:
            lines.append(cur)
    return [(n, k, labels[n.pitch]) for k, line in enumerate(lines) for n in line]


# --------------------------------------------------------------------------- #
# Miniature (vidéos longues)
# --------------------------------------------------------------------------- #
def thumb_scene(folder, easy, scene, theme):
    """Trois notes de la mélodie qui tombent en escalier à DROITE (le titre est à gauche), sur 9 touches géantes."""
    folder.mkdir()
    mel = [n.pitch for n in easy.notes if n.hand == 0]
    best = (-1, [64, 65, 67])
    for i in range(len(mel) - 2):
        p = mel[i:i + 3]
        if len(set(p)) == 3 and max(p) - min(p) <= 5 and all(is_white(q) for q in p):
            climb = 2 * (p[0] < p[1] < p[2]) + (p[0] != max(p))
            best = max(best, (climb + (max(p) - min(p)) / 12 - i * 0.01, p))
    p = best[1]
    whites = [q for q in range(21, 109) if is_white(q)]
    top = whites.index(max(p)) + (0 if max(p) % 12 in (4, 11) else 1)
    shot, step, rows = 1.0, 0.66, []
    for i, q in enumerate(p):
        t = shot - 0.08 + i * step
        rows.append(f"{t:.3f} {t + step * 0.93:.3f} {q} 100 0")
    write_txt(folder / "notes.txt", rows)
    for name in ("font.ttf", "font2.ttf", "bg_0.png"):
        shutil.copy2(folder.parent / name, folder / name)
    write_txt(folder / "sections.txt", [f"0\t1e9\t0\t{rgb(theme['right'])}\t{rgb(theme['left'])}\tdust\t\t\t"])
    cfg = dict(scene, thumb=1, key_lo=whites[top - 8], key_hi=whites[top], hit=0.60, lookahead=2.0, shot=shot,
               duration=60, end_t=1e6)
    write_txt(folder / "scene.txt", [f"{k}={v}" for k, v in cfg.items()])


# --------------------------------------------------------------------------- #
# Programme
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job")
    ap.add_argument("--mode", choices=LAYOUT)
    ap.add_argument("--theme", choices=tutorial_themes.THEMES)
    ap.add_argument("--start", type=float)
    ap.add_argument("--max-seconds", type=float, default=110.0)
    ap.add_argument("--fps", type=int, default=60)
    a = ap.parse_args()

    t_start = time.time()
    job = json.loads(Path(a.job).read_text(encoding="utf-8"))
    res = job.get("resources") or {}
    spec = dict(res.get("tutorial") or {"songs": [{"file": res.get("midi_file")}]})
    mode = a.mode or spec.get("mode", "song")
    if a.start is not None:
        spec["songs"][0]["start"] = a.start
    soundfont = piano_audio.find_soundfont()
    if not soundfont:
        log("ERREUR : aucun SoundFont dans assets/soundfonts/ (voir scripts/setup_piano.sh)")
        return 1
    out = Path(job["work_dir"]) / "piano"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    seed = zlib.crc32(str(job.get("job_id", "")).encode())
    rng = np.random.default_rng(seed)
    songs = load_songs(spec)
    first = songs[0]
    holiday = "/holiday/" in Path(first["file"]).as_posix()
    theme = a.theme or spec.get("theme") or ("winter" if holiday else "aurora")
    conf, long_video = LAYOUT[mode], mode in LONG
    lead = 0.8 if long_video else 0.35

    # --- les parties de la vidéo
    parts, cursor = [], lead                                             # (début, easy, décor, couleurs, titre, artiste, badge)
    themes = tutorial_themes.THEMES
    if mode == "song":
        easy = tutorial_arrange.arrange(first["midi"], max_seconds=a.max_seconds, start=first["start"], double=first.get("double", False))
        badge = "ONLY WHITE KEYS" if easy.black_ratio == 0 else "EASY VERSION"
        parts.append((cursor, easy, theme, theme, first["title"], first["artist"], badge))
        cursor += easy.length
    elif mode == "medley":
        order = [t for t in MEDLEY_THEMES]
        k0 = int(rng.integers(len(order)))
        for i, s in enumerate(songs):
            easy = tutorial_arrange.arrange(s["midi"], max_seconds=s.get("seconds", 30), min_seconds=20, start=s["start"], double=s.get("double", False), gentle=False)
            th = "winter" if "/holiday/" in Path(s["file"]).as_posix() and len({Path(x["file"]).parent for x in songs}) > 1 \
                else order[(k0 + i) % len(order)]
            parts.append((cursor, easy, th, th, s["title"], s["artist"], f"SONG {i + 1} OF {len(songs)}"))
            cursor += easy.length + 0.5
        cursor -= 0.5
    else:
        easy, score = short_phrase(first, mode)
        log(f"Phrase de {easy.length:.1f} s (qualité {score:.2f})")
        if mode == "levels":
            one = tutorial_arrange.Easy(**{**easy.__dict__, "notes": [n for n in easy.notes if n.hand == 0]})
            names = ("LEVEL 1: ONE FINGER", "LEVEL 2: TWO HANDS", "LEVEL 3: PRO")
            for e, color, badge in zip((one, easy, tutorial_arrange.pro_version(easy)), LEVEL_THEMES, names):
                parts.append((cursor, e, "winter" if holiday else color, color, first["title"], first["artist"], badge))
                cursor += e.length
        else:
            parts.append((cursor, easy, theme, theme, first["title"], first["artist"], ""))
            cursor += easy.length
    end = cursor
    notes = [(t0, n) for t0, e, *_ in parts for n in e.notes]
    black = float(np.mean([not is_white(n.pitch) for _, n in notes]))

    # --- son
    if long_video:
        duration = round(end + 3.0, 3)
    else:
        duration = round((end - lead) * a.fps) / a.fps                   # boucle exacte : la fin reprend au début
    all_notes = [piano_midi.Note(t0 + n.start, t0 + n.end, n.pitch, n.velocity, 0, n.hand) for t0, n in notes]
    pedal = sorted((t0 + t, v) for t0, e, *_ in parts for t, v in tutorial_arrange.pedal_for(e))
    piano_audio.write_render_midi(out / "render.mid", [n for n in all_notes if n.start < duration - 0.02], pedal, 0.0)
    piano_audio.render_fluidsynth(out / "render.mid", out / "dry.wav", soundfont)
    piano_audio.process(out / "dry.wav", out / "audio.wav", duration, fade_out=1.2 if long_video else 0.08, wet=0.24, work_dir=out)
    (out / "dry.wav").unlink(missing_ok=True)

    # --- image
    w, h = (2560, 1440) if long_video else (1080, 1920)
    horizon = 0.655 if long_video else 0.583
    decors = []
    for part in parts:
        if part[2] not in decors:
            decors.append(part[2])
    for i, name in enumerate(decors):
        tutorial_themes.paint(name, w, h, horizon, seed=3 + (seed + i) % 5).save(out / f"bg_{i}.png", compress_level=1)
    shutil.copy2(FONT_DIR / "Poppins-Bold.ttf", out / "font.ttf")
    shutil.copy2(FONT_DIR / "Poppins-SemiBold.ttf", out / "font2.ttf")

    pitches = sorted({n.pitch for n in all_notes})
    if long_video:
        lo, hi = key_range(all_notes)
    elif mode in ("code", "guess"):
        lo, hi = tight_range(all_notes)
    else:
        lo, hi = tight_range(all_notes, 13)
    scene = {
        "style": "tutorial", "mode": mode, "duration": duration, "lookahead": conf["lookahead"], "head": conf["head"],
        "hit": horizon, "end_t": round(end + 0.2, 3) if long_video else 1e6, "key_lo": lo, "key_hi": hi,
    }
    hook = ""
    if mode == "song":
        scene["outro"] = "WHICH SONG NEXT? COMMENT!"
    elif mode == "medley":
        scene.update(outro="COMMENT YOUR FAVORITE!", outro_title=f"{len(songs)} Easy Songs")
    elif mode == "code":
        hook = f"ONLY {len(pitches)} KEYS"
        labels = {p: str(i + 1) for i, p in enumerate(pitches)}
        write_txt(out / "labels.txt", [f"{p} {v}" for p, v in labels.items()])
        write_txt(out / "code.txt", [f"{lead + n.start:.4f} {k} {lab} {n.hand}" for n, k, lab in code_lines(parts[0][1].notes, labels)])
    else:
        hook = HOOKS[mode][int(rng.integers(len(HOOKS[mode])))]
    if mode == "guess":
        mel = parts[0][1].notes
        later = [n.start for n in mel if n.start >= 0.66 * parts[0][1].length]
        scene["reveal_t"] = round(lead + (later[0] if later else 0.66 * parts[0][1].length) - 0.02, 3)
    scene["hook"] = hook

    write_txt(out / "scene.txt", [f"{k}={v}" for k, v in scene.items()])
    write_txt(out / "sections.txt", ["\t".join([
        f"{max(0.0, t0 - 0.01):.3f}" if i else "0", f"{t0 + e.length:.3f}", str(decors.index(bg)), rgb(themes[col]["right"]), rgb(themes[col]["left"]),
        themes[bg]["ambience"], title, artist, badge]) for i, (t0, e, bg, col, title, artist, badge) in enumerate(parts)])
    rows = [(n.start, n.end, n.pitch, n.velocity, n.hand) for n in all_notes]
    if not long_video:                                                   # les notes du début reviennent en haut de l'écran : boucle
        rows += [(s + duration, e + duration, p, v, hd) for s, e, p, v, hd in rows if s < conf["lookahead"] + 1.5]
    write_txt(out / "notes.txt", [f"{s:.4f} {e:.4f} {p} {v} {hd}" for s, e, p, v, hd in rows])
    write_txt(out / "chords.txt", [f"{t0 + s:.3f} {t0 + e:.3f} {NAMES[r]}{k}" for t0, ez, *_ in parts for s, e, r, k in ez.chords])
    bars = [t0 + b for t0, e, *_ in parts for b in e.bars]
    if not long_video:
        bars += [b + duration for b in bars if b < conf["lookahead"] + 1]
    write_txt(out / "bars.txt", [f"{b:.3f}" for b in bars])
    if long_video:
        thumb_scene(out / "thumb", parts[0][1], scene, themes[parts[0][3]])
    (out / "video.json").write_text(json.dumps({"width": w, "height": h, "fps": a.fps, "duration_s": duration}), encoding="utf-8")
    meta = {
        "title": f"{len(songs)} {spec.get('label', 'Songs')}" if mode == "medley" else first["title"], "artist": first["artist"],
        "format": "landscape" if long_video else "portrait", "style": "tutorial", "mode": mode, "tutorial_thumb": long_video,
        "badge": "ONLY WHITE KEYS" if black == 0 else "", "theme": theme, "duration": duration,
        "thumb_time": round(duration * 0.35, 2), "keys": [lo, hi], "black_ratio": black, "notes": len(all_notes), "used_keys": len(pitches),
        "parts": [{"t": round(t0, 2), "title": title, "artist": artist, "bpm": round(e.bpm), "transpose": e.transpose, **e.info}
                  for t0, e, _, _, title, artist, _ in parts],
    }
    desc = (job.get("metadata") or {}).get("description", "")
    if "[[CHAPTERS]]" in desc:                                           # chapitres YouTube du medley (repris à la publication)
        lines = [f"{int(t) // 60}:{int(t) % 60:02d} {title}" for t, title in
                 [(0 if i == 0 else t0, title) for i, (t0, _, _, _, title, *_) in enumerate(parts)]]
        (Path(job["work_dir"]) / "metadata_override.json").write_text(
            json.dumps({"description": desc.replace("[[CHAPTERS]]", "\n".join(lines))}, ensure_ascii=False), encoding="utf-8")
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"{mode} « {meta['title']} » : {len(all_notes)} notes, {duration:.1f} s, touches {lo}-{hi}, noires {black:.0%}, "
        f"décor {'+'.join(decors)} (préparé en {time.time() - t_start:.0f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
