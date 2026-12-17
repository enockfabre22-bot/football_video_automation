"""
timeline_prepare.py — Prépare une « course historique » (format timeline du moteur foot) : de VRAIS résultats
défilent dans l'ordre, chaque équipe avale les siens. Aucune simulation.

Usage : python engines/football/timeline_prepare.py <job.json>

Lit resources.timeline (course complète construite par app/timelines.py, ou chemin d'un JSON) :
    lanes    concurrents : {"team": clé de data/teams.json} ou {"players": [QID...], "name": "Messi"} (+ "colors")
    start    année à partir de laquelle chaque événement est montré ; avant : un seul bloc compté d'un coup
    events   [{"year": 2012, "lane": 0.. | -1 (nul), "score": "2-1", "value": 1, "big": bool, "note": "", "img": "team:<clé>"
             | "player:<QID>", "axis": "AGE 24"}] — tout l'historique
    expect   totaux attendus (contrôle : la vidéo n'est PAS rendue si les données ne tombent pas juste)
et écrit <work_dir>/football/ : timeline.txt, scene.txt, teams.txt, logos, cartes, fond, polices, music.wav.

Les instants sont calés sur la musique : un événement par temps ; les derniers ralentissent (suspense).
"""
import argparse
import colorsys
import json
import math
import random
import shutil
import sys
import tempfile
import zlib
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw
from scipy.io import wavfile

BASE_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(BASE_DIR / "app"))
sys.path.append(str(BASE_DIR / "engines" / "piano"))       # après : il contient aussi un prepare.py
import football_data  # noqa: E402
import prepare as fb  # noqa: E402

SR = 48000
BLOCK = (0.12, 1.9)          # le bloc « avant » est compté entre ces deux instants
SLOW = [2, 2, 3, 6]          # durée (en temps) des derniers intervalles : le dernier résultat se fait attendre
# suites d'accords (basse, trois notes) + accord final ; une par vidéo, transposée de -3 à +3 demi-tons
MOODS = [
    ([(38, (62, 65, 69)), (34, (58, 62, 65)), (41, (60, 65, 69)), (36, (60, 64, 67))], (29, 41, 53, 57, 60, 65, 69, 72, 77)),   # rém sib fa do
    ([(33, (57, 60, 64)), (41, (57, 60, 65)), (36, (60, 64, 67)), (43, (59, 62, 67))], (24, 36, 48, 55, 60, 64, 67, 72, 76)),   # lam fa do sol
    ([(40, (59, 64, 67)), (36, (60, 64, 67)), (43, (59, 62, 67)), (38, (62, 66, 69))], (31, 43, 55, 59, 62, 67, 71, 74, 79)),   # mim do sol ré
    ([(36, (60, 63, 67)), (32, (60, 63, 68)), (39, (58, 63, 67)), (34, (58, 62, 65))], (27, 39, 51, 55, 58, 63, 67, 70, 75)),   # dom lab mib sib
]
FACES = BASE_DIR / "assets" / "football_timelines" / "players"
PLAYER_COLORS = [((47, 139, 255), (255, 255, 255)), ((255, 59, 78), (255, 209, 102)), ((255, 194, 46), (122, 62, 0)),
                 ((46, 212, 122), (11, 93, 59)), ((161, 92, 255), (255, 255, 255))]
SPARE = [(255, 200, 40), (60, 200, 255), (255, 255, 255), (60, 220, 130), (255, 120, 40), (200, 110, 255)]


def step_for(n):
    """Secondes par carte : vidéo de ~20 à ~45 s quel que soit le nombre de cartes."""
    return round(min(0.62, max(0.36, 0.30 + 11.0 / max(1, n) if n < 80 else 35.0 / n)), 3)


def schedule(n, step, first):
    """Instant de chaque événement affiché : un par temps, sauf les derniers."""
    gaps = [1] * max(0, n - 1)
    for i, g in enumerate(SLOW[-len(gaps):] if gaps else []):
        gaps[len(gaps) - min(len(SLOW), len(gaps)) + i] = g
    beats = [0]
    for g in gaps:
        beats.append(beats[-1] + g)
    return [first + b * step for b in beats]


# --------------------------------------------------------------------------- #
# Musique : une note de piano par événement (aigu = équipe 0, médium = équipe 1), rythme calé dessus
# --------------------------------------------------------------------------- #
def add(buf, t, x, gain=1.0):
    i = int(t * SR)
    if i >= len(buf) or i < 0:
        return
    k = min(len(x), len(buf) - i)
    buf[i:i + k] += x[:k] * gain


def kick():
    t = np.arange(int(0.30 * SR)) / SR
    f = 46 + 110 * np.exp(-t * 34)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 11)


def hat(rng, length=0.05):
    t = np.arange(int(length * SR)) / SR
    x = rng.normal(0, 1, len(t))
    return np.diff(x, prepend=0) * np.exp(-t * 85) * 0.5


def clap(rng):
    t = np.arange(int(0.18 * SR)) / SR
    x = rng.normal(0, 1, len(t))
    x = np.convolve(x, [0.25, 0.5, -0.5, -0.25], "same")
    return x * (np.exp(-t * 26) + 0.6 * np.exp(-np.abs(t - 0.012) * 300))


def saw_pad(freqs, dur, cutoff=9):
    t = np.arange(int(dur * SR)) / SR
    out = np.zeros_like(t)
    for f in freqs:
        for det in (0.996, 1.004):
            for h in range(1, cutoff):
                out += np.sin(2 * np.pi * f * det * h * t + h * 1.3 * det) / (h * h ** 0.5)
    env = np.clip(t / 0.06, 0, 1) * np.clip((dur - t) / 0.12, 0, 1)
    return out * env / len(freqs)


def midi_hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def piano(notes, total):
    """Notes -> vrai piano (FluidSynth + Salamander) ; à défaut, petites cordes pincées de synthèse."""
    n = int(total * SR)
    try:
        import piano_audio as pa
        sf = pa.find_soundfont()
        with tempfile.TemporaryDirectory() as d:
            mid, wav = Path(d) / "n.mid", Path(d) / "n.wav"
            pa.write_render_midi(mid, [SimpleNamespace(start=t, end=t + dur, pitch=p, velocity=v)
                                       for t, dur, p, v in notes], [], 0.0)
            pa.render_fluidsynth(mid, wav, sf, gain=0.6)
            _, x = wavfile.read(wav)
        x = np.asarray(x, np.float64)
        x = x if x.ndim == 2 else np.stack([x, x], 1)
        out = np.zeros((n, 2))
        out[:min(n, len(x))] = x[:n]
        return out / max(1e-6, np.abs(out).max())
    except Exception as e:
        fb.log(f"Piano échantillonné indisponible ({e}) : cordes pincées de synthèse")
        out = np.zeros(n)
        for t, dur, p, v in notes:
            s = np.arange(int(1.2 * SR)) / SR
            f = midi_hz(p)
            add(out, t, sum(np.sin(2 * np.pi * f * h * s) * np.exp(-s * (4 + 2.5 * h)) / h for h in range(1, 7)), v / 127)
        out /= max(1e-6, np.abs(out).max())
        return np.stack([out, out], 1)


def make_music(path, times, lanes, step, total, seed):
    rng = np.random.default_rng(seed)
    chords, final = MOODS[seed % len(MOODS)]
    up = (seed // 7) % 7 - 3
    chords = [(b + up, tuple(p + up for p in tri)) for b, tri in chords]
    final = tuple(p + up for p in final)
    n = int(total * SR)
    end, hold = times[-1], times[-2] if len(times) > 1 else times[-1]
    origin = times[0]
    beat = lambda t: int(round((t - origin) / step))
    chord = lambda t: chords[(beat(t) // 4) % 4]
    notes = []
    for i, (t, l) in enumerate(zip(times, lanes)):
        root, tri = chord(t)
        if i == len(times) - 1:                                # accord final (majeur, plein)
            notes += [(t, 4.0, p, 112) for p in final]
            continue
        p = tri[(i * 2 + l) % 3]
        if l == 0 or l == 2:
            notes += [(t, step * 1.6, p + 12, 100), (t, step * 1.6, p + 24, 62)]
        elif l > 0:
            notes += [(t, step * 1.6, p, 104), (t, step * 1.6, p - 12, 70)]
        else:
            notes.append((t, step, root + 12, 60))
    pno = piano(notes, total)

    drums, pad, bass = np.zeros(n), np.zeros(n), np.zeros(n)
    k, h, c = kick(), hat(rng), clap(rng)
    nb = beat(hold)
    for b in range(-int(origin / step), nb + 1):
        t = origin + b * step
        root, tri = chords[(b // 4) % 4]
        if b >= 8:                                            # le rythme entre après 8 résultats
            add(drums, t, k, 0.95)
            add(drums, t + step / 2, h, 0.35)
            if b % 2:
                add(drums, t, c, 0.22)
        elif b % 4 == 0 and t >= 0:
            add(drums, t, k, 0.7)
        for e in range(2):
            s = np.arange(int(step * 0.46 * SR)) / SR
            f = midi_hz(root)
            x = (np.sin(2 * np.pi * f * s) + 0.35 * np.sin(4 * np.pi * f * s)) * np.exp(-s * 5)
            if t >= 0 and (b >= 4 or e == 0):
                add(bass, t + e * step / 2, x, 0.5 if e else 0.62)
        if b % 4 == 0 and t >= 0:
            add(pad, t, saw_pad([midi_hz(p) for p in tri], step * 4), 0.16 + 0.10 * min(1, b / 40))
    # dernière attente : montée de bruit + battements de coeur, puis l'accord final
    s = np.arange(int((end - hold) * SR)) / SR
    if len(s):
        rise = np.convolve(rng.normal(0, 1, len(s)), np.ones(6) / 6, "same") * (s / s[-1]) ** 2.5
        add(drums, hold, rise, 0.28)
        for b in range(0, beat(end) - beat(hold)):
            add(drums, hold + b * step, k, 0.6)
            add(drums, hold + b * step + 0.16, k, 0.4)
    add(drums, end, k, 1.2)
    add(pad, end, saw_pad([midi_hz(p) for p in final[1:6]], min(4.0, total - end)), 0.36)

    mono = drums * 0.55 + bass * 0.42 + pad * 0.9
    mix = mono[:, None] + pno * 0.95
    mix *= np.clip((total - np.arange(n) / SR) / 0.5, 0, 1)[:, None]
    mix = np.tanh(mix * 1.1) * 0.8
    wavfile.write(path, SR, mix.astype(np.float32))



# --------------------------------------------------------------------------- #
# Images et couleurs
# --------------------------------------------------------------------------- #
def face_disc(qids, color, dst, size=384):
    """Jeton rond : le visage (ou jusqu'à quatre visages) sur un fond de la couleur du couloir."""
    S = size * 2
    top, bot = tuple(int(c * 0.95 + 10) for c in color), tuple(int(c * 0.42) for c in color)
    k = np.linspace(0, 1, S)[:, None, None]
    bg = Image.fromarray(np.broadcast_to(np.array(top) * (1 - k) + np.array(bot) * k, (S, S, 3)).astype(np.uint8)).convert("RGBA")
    faces = [Image.open(FACES / f"{q}.webp").convert("RGBA") for q in qids[:4]]
    n = len(faces)
    if n == 1:
        cells = [(0, 0, S, S)]
    elif n == 2:
        cells = [(0, 0, S // 2, S), (S // 2, 0, S // 2, S)]
    elif n == 3:
        cells = [(0, 0, S // 2, S // 2), (S // 2, 0, S // 2, S // 2), (0, S // 2, S, S // 2)]
    else:
        cells = [(x, y, S // 2, S // 2) for y in (0, S // 2) for x in (0, S // 2)]
    for f, (x, y, w, h) in zip(faces, cells):
        side = round(max(w, h) * (1.0 if n != 2 else 0.80)) if n != 3 or w == h else round(w * 0.66)
        im, cell = f.resize((side, side), Image.LANCZOS), Image.new("RGBA", (w, h), (0, 0, 0, 0))
        cell.alpha_composite(im, ((w - side) // 2, 0) if side <= w else (0, 0), ((side - w) // 2 if side > w else 0, 0, side, side)) \
            if n != 2 else cell.paste(im, ((w - side) // 2, round(h * 0.16)), im)
        if n == 2:                                           # bas du buste prolongé jusqu'au bord du disque
            pass
        bg.alpha_composite(cell, (x, y))
    d = ImageDraw.Draw(bg)
    if n > 1:
        for (x, y, w, h) in cells[1:]:
            d.line((x, y, x, y + h), fill=(255, 255, 255, 235), width=S // 90)
            if y:
                d.line((x, y, x + w, y), fill=(255, 255, 255, 235), width=S // 90)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse((2, 2, S - 3, S - 3), fill=255)
    bg.putalpha(mask)
    bg.resize((size, size), Image.LANCZOS).save(dst)


def card_image(ref, dst):
    """Image d'une carte : écusson d'équipe ou visage de joueur."""
    kind, key = ref.split(":", 1)
    if kind == "player":
        Image.open(FACES / f"{key}.webp").convert("RGBA").resize((256, 256), Image.LANCZOS).save(dst)
    else:
        fb.prepare_logo(football_data.team_info(key)["logo"], dst, 256)


def _far(a, b):
    """Écart visible entre deux couleurs (teinte surtout)."""
    ha, sa, va = colorsys.rgb_to_hsv(*(c / 255 for c in a))
    hb, sb, vb = colorsys.rgb_to_hsv(*(c / 255 for c in b))
    if min(sa, sb) < 0.2:
        return abs(sa - sb) > 0.35
    return min(abs(ha - hb), 1 - abs(ha - hb)) > 0.085


def lane_colors(lanes):
    """(couleur 1, couleur 2, halo) de chaque couloir ; les halos (rubans, courbe) restent toujours distincts."""
    out = []
    for i, lane in enumerate(lanes):
        if lane.get("colors"):
            c = tuple(fb.hex_rgb(x) for x in lane["colors"])
        elif "team" in lane:
            c1, c2, glow = fb.team_colors(football_data.team_info(lane["team"])["colors"])
            second = fb.display_color(c2)
            options = [(c1, c2, glow)] + ([(second, c1, second)] if second else [])
            if len(lanes) == 2:                              # à deux, la courbe exige deux couleurs bien différentes
                options += [(x, c1, x) for x in SPARE]
            c = next((o for o in options if all(_far(o[2], q[2]) for q in out)), options[0])
        else:
            a, b = PLAYER_COLORS[i % len(PLAYER_COLORS)]
            c = (a, b, a)
        out.append(c)
    return out


# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job")
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=1920)
    ap.add_argument("--fps", type=int, default=60)
    ap.add_argument("--crf", type=int, default=17)
    ap.add_argument("--step", type=float, help="secondes par résultat (défaut : selon le nombre de cartes)")
    ap.add_argument("--outro", type=float, default=4.2)
    a = ap.parse_args()
    job = json.loads(Path(a.job).read_text(encoding="utf-8"))
    work, out = Path(job["work_dir"]), Path(job["work_dir"]) / "football"
    tl = job["resources"]["timeline"]
    if isinstance(tl, str):
        tl = json.loads((BASE_DIR / tl).read_text(encoding="utf-8"))
    if out.exists():
        shutil.rmtree(out)
    for sub in ("logos", "cards", "icons", "fonts"):
        (out / sub).mkdir(parents=True)
    seed = zlib.crc32(job.get("job_id", "").encode("utf-8"))

    lanes = [{"team": x} if isinstance(x, str) else x for x in tl["lanes"]]
    n, events = len(lanes), tl["events"]
    count = lambda evs: [sum(e.get("value", 1) for e in evs if e["lane"] == i) for i in range(n)]
    if count(events) != tl["expect"]["wins"] or len(events) != tl["expect"]["events"]:
        fb.log(f"ERREUR : données incohérentes ({count(events)}, {len(events)} événements), attendu {tl['expect']}")
        return 1
    before = [e for e in events if e["year"] < tl["start"]]
    shown = [e for e in events if e["year"] >= tl["start"]]
    base, step = count(before), a.step or step_for(len(shown))
    block = BLOCK if before else (0.0, 0.05)                 # rien avant : la première carte arrive tout de suite
    times = schedule(len(shown), step, BLOCK[1] + step if before else 1.15)
    total = times[-1] + a.outro

    clean = lambda x: str(x).replace("|", "/").replace("\n", " ")
    images, lines = {}, [f"B|{block[0]}|{block[1]}|{clean(tl.get('block_label', '') if before else '')}|{','.join(map(str, base))}"]
    for t, e in zip(times, shown):
        img = -1
        if e.get("img"):
            if e["img"] not in images:
                images[e["img"]] = len(images)
                card_image(e["img"], out / f"cards/{images[e['img']]:02d}.png")
            img = images[e["img"]]
        lines.append(f"E|{t:.4f}|{e['lane']}|{clean(e.get('axis', e['year']))}|{clean(e['score'])}|{int(bool(e.get('big')))}"
                     f"|{clean(e.get('note', ''))}|{e.get('value', 1)}|{img}")
    lines += [f"I|cards/{i:02d}.png" for i in images.values()]
    (out / "timeline.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    rows = []
    for i, (lane, (c1, c2, glow)) in enumerate(zip(lanes, lane_colors(lanes))):
        logo, qids = out / f"logos/{i:02d}.png", lane.get("players") or ([lane["player"]] if "player" in lane else None)
        if qids:
            face_disc(qids, glow, logo)
            name, short, kind = lane["name"], lane["name"], "photo"
        else:
            t = football_data.team_info(lane["team"])
            fb.prepare_logo(t["logo"], logo)
            name, short, kind = lane.get("name") or t["name"], t["short"], ""
        rows.append("|".join([clean(name), clean(short), fb.rgb_str(c1), fb.rgb_str(c2), fb.rgb_str(glow), f"logos/{i:02d}.png", kind]))
    (out / "teams.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    for name in fb.FONTS:
        shutil.copy2(BASE_DIR / "assets" / "fonts" / name, out / "fonts" / name)
    for name, fn in fb.ICONS.items():
        fb._icon(fn).save(out / "icons" / f"{name}.png")
    accent = fb.hex_rgb(tl.get("accent", "#2F6BFF"))
    fb.make_background(out / "bg.png", a.width, a.height, accent, seed)

    scene = {"format": "timeline", "accent": fb.rgb_str(accent), "start_time": 0.0, "outro": a.outro, "glow": 0.9,
             "title1": tl["title1"], "title2": tl["title2"], "chip": tl.get("chip", ""),
             "win_line": tl["win_line"], "cta": tl["cta"], "last_label": tl.get("last_label", "The latest").upper(),
             "lead_verb": tl.get("lead_verb", "take the lead").upper(), "speed": round(min(520, 189 / step))}
    (out / "scene.txt").write_text("".join(f"{k}={v}\n" for k, v in scene.items()), encoding="utf-8")
    video = {"width": a.width, "height": a.height, "fps": a.fps, "duration_s": round(total + 1, 2), "crf": a.crf}
    (out / "video.json").write_text(json.dumps(video, indent=2), encoding="utf-8")
    beds = sorted(p.name for p in fb.BEDS_DIR.glob("*.ogg"))
    (out / "meta.json").write_text(json.dumps({"format": "timeline", "bed": random.Random(seed).choice(beds) if beds else ""}),
                                   encoding="utf-8")
    make_music(out / "music.wav", times, [e["lane"] for e in shown], step, total + 0.5, seed)
    fb.log(f"Course historique : {len(before)} résultats en bloc {base}, {len(shown)} un par un ({step} s), {total:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
