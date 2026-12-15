"""
hands3d_prepare.py — Préparation du style "hands3d" : une chanson jouée par deux vraies mains 3D.

Usage : python engines/piano/hands3d_prepare.py <job.json> [--excerpt full|chorus] [--max-seconds 240] [--start 0] [--look blanc]
Même musique, même doigté et mêmes trajectoires de doigts que le style "hands" (hands.py) ; hands3d.py en déduit la posture
complète des mains (25 articulations par main et par image).

Écrit dans <work_dir>/piano/ : scene.txt, notes.txt, bars.txt, hand.bin (maillage), rest.bin, pose.bin, names.png, label_title.png,
font.ttf, audio.wav, video.json, meta.json. Dessin : scene/hands3d_scene.cpp.
"""
import argparse
import json
import shutil
import sys
import time
import zlib
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d, maximum_filter1d, median_filter

import hands3d
import piano_audio
import piano_midi
from hands_prepare import HIT, LEAD, LOOKAHEAD, camera, perform, select
from prepare import FONT_DIR, clean_names, detect_key_fifths
from pure_prepare import label, names_atlas

W, H = 1080, 1920
PULP = np.array([0.30, 0.25, 0.25, 0.25, 0.22])            # rayon du bout des doigts
DEEP = 1.25                                                # avancée de la main quand le pouce joue une touche noire
LOOKS = {                                                  # peau droite / gauche, ombre de la peau, tissu, notes droite / gauche, fond
    "blanc": ((232, 226, 219), (232, 226, 219), (176, 138, 158), (30, 32, 44), (255, 122, 28), (0, 190, 255), (0, 0, 0), (9, 9, 14)),
    "couleur": ((255, 138, 60), (40, 176, 255), (150, 92, 120), (26, 27, 36), (255, 122, 28), (0, 190, 255), (0, 0, 0), (9, 9, 14)),
}


def log(msg):
    print(f"      [MAINS 3D] {msg}", flush=True)


def smooth(a, b, x):
    u = np.clip((x - a) / (b - a), 0, 1)
    return u * u * (3 - 2 * u)


def cavity(hand):
    """Creux du maillage (0 = pli profond, 1 = plat ou bombé), pour assombrir les plis et l'espace entre les doigts."""
    v, f = hand.V, hand.F
    n = hand.normals()
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    e = np.concatenate([e, e[:, ::-1]])
    deg = np.bincount(e[:, 0], minlength=len(v))[:, None]

    def mean(x):
        out = np.zeros_like(x)
        np.add.at(out, e[:, 0], x[e[:, 1]])
        return out / deg
    s, c = v, np.zeros(len(v))
    for i in range(24):
        s = mean(s)
        if i in (3, 10, 23):
            c += np.maximum(0, ((s - v) * n).sum(1)) / {3: 0.012, 10: 0.035, 23: 0.08}[i] * 0.30
    c = c[:, None]
    for _ in range(3):
        c = 0.5 * c + 0.5 * mean(c)
    return np.clip(1 - 0.75 * c[:, 0], 0.15, 1)


def write_hand(hand, out):
    top = np.argsort(-hand.W, axis=1)[:, :4]
    w = np.take_along_axis(hand.W, top, 1)
    w /= w.sum(1, keepdims=True)
    rec = np.zeros(len(top), dtype=[("j", "<i4", 4), ("w", "<f4", 4)])
    rec["j"], rec["w"] = top, w
    with open(out / "hand.bin", "wb") as f:
        f.write(np.array([len(hand.V), len(hand.F)], "<i4").tobytes())
        f.write(hand.V.astype("<f4").tobytes() + cavity(hand).astype("<f4").tobytes() + hand.nail.astype("<f4").tobytes() + rec.tobytes() + hand.F.astype("<u2").tobytes())
    (out / "rest.bin").write_bytes(hand.P.astype("<f4").tobytes())


def poses(hand, anim, fps):
    """Positions des doigts (hands.animate) -> posture complète : tableau [images, 2, 313] lu par la scène, erreur des doigts."""
    n = len(anim)
    out, worst = np.zeros((n, 2, 313), np.float32), 0.0
    for k in (0, 1):
        a, sign = anim[:, k], -1.0 if k else 1.0
        if a[:, 18].max() < 0.5:
            continue
        tips = a[:, :15].reshape(n, 5, 3).astype(float)
        x, depth, lift = tips[..., 0] * sign, tips[..., 1], tips[..., 2]
        z = 6 - depth
        black = smooth(2.25, 2.60, depth)
        dip = np.clip(1 - lift / 0.12, 0, 1) * z * (0.062 + 0.013 * black)
        y = 0.50 * black + PULP + np.maximum(0, lift - 0.12) * 1.6 - dip
        touch = np.clip((0.30 - lift) / 0.16, 0, 1)                           # doigt posé, ou sur le point de l'être
        touch = gaussian_filter1d(maximum_filter1d(touch, int(0.06 * fps) | 1, axis=0), 0.035 * fps, axis=0)[..., None]
        weight = np.array([2.5, 8.0, 2.0]) * (1 - touch) + 70.0 * touch
        # pouce ou auriculaire sur une touche noire : toute la main avance vers le fond, les autres doigts jouent entre les noires
        deep = np.maximum(black[:, 0] * touch[:, 0, 0], 0.75 * black[:, 4] * touch[:, 4, 0])
        deep = DEEP * gaussian_filter1d(maximum_filter1d(deep, int(0.22 * fps) | 1), 0.05 * fps)
        z[:, 1:4] = np.maximum(z - 1.7 * deep[:, None] * (1 - black), np.minimum(z, 1.2))[:, 1:4]
        hop = gaussian_filter1d(a[:, 17].astype(float), 0.03 * fps)
        goal = np.stack([x, y, z], -1)
        palm = np.stack([a[:, 15] * sign - 0.10, 7.10 - a[:, 16] - deep], -1).astype(float)
        R, P, err, q = np.zeros((n, 25, 3, 3)), np.zeros((n, 25, 3)), np.zeros((n, 5)), np.zeros((n, 23))
        guide = None
        for _ in range(3):                                                   # passages suivants : guidés par le mouvement lissé du précédent
            for i in range(0, n, 2000):
                s = slice(i, i + 2000)
                R[s], P[s], err[s], q[s] = hands3d.solve(hand, goal[s], palm[s], weight[s], lift=0.5 * hop[s], iters=14 if guide is None else 7,
                                                         guide=None if guide is None else guide[s])
            guide = gaussian_filter1d(median_filter(q, (int(0.15 * fps) | 1, 1), mode="nearest"), 0.045 * fps, axis=0, mode="nearest")
        soft = gaussian_filter1d(q, 0.07 * fps, axis=0, mode="nearest")      # doigts en l'air : aucun à-coup (les doigts posés ne bougent pas)
        for f in range(5):
            cols = slice(18, 23) if f == 0 else slice(3 + 3 * f, 6 + 3 * f)
            q[:, cols] += (soft - q)[:, cols] * (1 - smooth(0, 0.5, touch[:, f]))
        R, P = hands3d.fk(hand, q)
        err = np.linalg.norm(P[:, hands3d.TIPS] - goal, axis=-1)
        worst = max(worst, float((err * (touch[..., 0] > 0.97)).max()))
        T = P - np.einsum("njab,jb->nja", R, hand.P)
        M = np.concatenate([R, T[..., None]], -1).reshape(n, 300)
        back = R[:, 0] @ np.array([0, 0, 1.0])
        arm = np.stack([np.full(n, 0.13), np.full(n, -0.04), np.ones(n)], -1)
        d = 0.45 * back + 0.55 * arm / np.linalg.norm(arm, axis=1, keepdims=True)
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        side = R[:, 0] @ np.array([1.0, 0, 0])
        side -= (side * d).sum(1, keepdims=True) * d
        side /= np.linalg.norm(side, axis=1, keepdims=True)
        c = P[:, 0] + (R[:, 0] @ np.array([0.02, -0.10, 0.28]))
        out[:, k, 0] = 1
        out[:, k, 1:301] = M
        out[:, k, 301:304], out[:, k, 304:307], out[:, k, 307:310] = c, d, side
        out[:, k, 310:313] = (1.34, 0.98, 12.0)
    return out, worst


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job")
    ap.add_argument("--look", choices=LOOKS)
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
    look = a.look or list(LOOKS)[zlib.crc32(str(job.get("job_id", "")).encode()) % len(LOOKS)]

    song = piano_midi.load_song(str(midi))
    if song.flat_velocity:
        piano_midi.humanize_velocities(song, midi.stem)
    if not song.has_pedal:
        piano_midi.auto_pedal(song)
    src, s0, s1, _ = select(song, a.max_seconds, a.excerpt, a.start)
    off = LEAD - s0
    for n in src:
        n.start, n.end = n.start + off, n.end + off
    duration = round(max(n.end for n in src) + 1.7, 3)
    pedal = [(t + off, v) for t, v in song.pedal if s0 - 0.01 <= t < s1]
    piano_audio.write_render_midi(out / "render.mid", src, pedal, 0.0)
    piano_audio.render_fluidsynth(out / "render.mid", out / "dry.wav", soundfont)
    piano_audio.process(out / "dry.wav", out / "audio.wav", duration, fade_out=1.4, work_dir=out)
    (out / "dry.wav").unlink(missing_ok=True)

    notes, anim, report, error = perform(src, duration, a.fps)
    if error:
        log(f"ERREUR : {error} {report}")
        return 1
    hand = hands3d.Hand()
    write_hand(hand, out)
    pose, worst = poses(hand, anim, a.fps)
    w, left = camera(notes, anim, len(anim), a.fps)
    data = np.concatenate([(W / w)[:, None], left[:, None], pose.reshape(len(pose), -1)], 1).astype("<f4")
    data.tofile(out / "pose.bin")

    title, artist = clean_names(meta.get("song_title") or midi.stem, "artist_title")
    skin, skin_l, under, cloth, right, lft, bg0, bg1 = LOOKS[look]
    label(title, out / "label_title.png", 58, (12, 12, 18), (255, 255, 255))
    names_atlas(out / "names.png", (0, 0, 0))
    rgb = lambda c: ",".join(map(str, c))
    scene = {"style": "hands3d", "duration": duration, "lookahead": LOOKAHEAD, "hit": HIT, "flats": int(detect_key_fifths(src) < 0),
             "skin": rgb(skin), "skin_left": rgb(skin_l), "under": rgb(under), "cloth": rgb(cloth), "right": rgb(right), "left": rgb(lft),
             "bg0": rgb(bg0), "bg1": rgb(bg1)}
    write = lambda name, rows: (out / name).write_text("".join(f"{r}\n" for r in rows), encoding="utf-8")
    write("scene.txt", [f"{k}={v}" for k, v in scene.items()])
    write("notes.txt", [f"{n.start:.4f} {n.end:.4f} {n.pitch} {n.velocity} {n.hand}" for n in notes])
    write("bars.txt", [f"{b + off:.3f}" for b in song.bars if s0 - 0.01 <= b <= s1 + 0.1])
    shutil.copy2(FONT_DIR / "Poppins-SemiBold.ttf", out / "font.ttf")
    (out / "video.json").write_text(json.dumps({"width": W, "height": H, "fps": a.fps, "duration_s": duration}), encoding="utf-8")
    (out / "meta.json").write_text(json.dumps({"title": title, "artist": artist, "format": "portrait", "style": "hands3d", "look": look,
                                               "duration": duration, "thumb_time": 2.5, "erreur_doigts": worst}, ensure_ascii=False), encoding="utf-8")
    log(f"« {title} » : {duration:.1f} s, look {look}, écart maximal doigt / touche {worst:.3f} (préparé en {time.time() - t_start:.0f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
