"""
barrace_prepare.py — Course en barres (format barrace du moteur foot), dans le style des grands comptes TikTok de stats :
3 à 5 joueurs (ou clubs, sélections), une barre chacun qui grandit saison après saison (ou âge après âge), drapeau à
gauche, visage rond au bout de la barre, gain de la saison dans une bulle, classement qui se réordonne en direct.
VRAIS chiffres : même bibliothèque que la course historique (app/timelines.py, resources.timeline).

Usage : python engines/football/barrace_prepare.py <job.json>

Écrit <work_dir>/football/ :
    race.txt   S|t|libellé|totaux après l'étape (v0,v1...)|gains de l'étape     une ligne par étape (saison, âge, année)
               F|couloir|flags/NN.png                                          drapeau à gauche de la barre
    scene.txt, teams.txt, logos/, flags/, bg.png, fonts/, icons/, music.wav, video.json, meta.json
Les étapes sont calées sur la musique (un nombre entier de temps par étape) ; la dernière se fait attendre.
"""
import argparse
import json
import random
import shutil
import sys
import zlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

BASE_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(BASE_DIR / "app"))
sys.path.append(str(BASE_DIR / "engines" / "piano"))       # après : il contient aussi un prepare.py
import football_data  # noqa: E402
import prepare as fb  # noqa: E402
import timeline_prepare as tp  # noqa: E402

MAX_STEPS = 30               # au-delà, les premières étapes sont réunies en une seule (« 1888-1980 »)
SUSPENSE = 4                 # temps d'attente (roulement de tambour) avant la dernière étape
FIRST = 0.5                  # première étape : tout est déjà affiché à l'image 0 (accroche)
FLAG_DIRS = [BASE_DIR / "assets" / "quiz" / "flags", BASE_DIR / "assets" / "flags"]
NATION_ISO = {
    "france": "fr", "brazil": "br", "england": "gb-eng", "spain": "es", "argentina": "ar", "netherlands": "nl", "germany": "de",
    "portugal": "pt", "italy": "it", "belgium": "be", "croatia": "hr", "uruguay": "uy", "sweden": "se", "cote divoire": "ci",
    "senegal": "sn", "colombia": "co", "cameroon": "cm", "usa": "us", "norway": "no", "egypt": "eg", "morocco": "ma", "chile": "cl",
    "nigeria": "ng", "bosnia herzegovina": "ba", "mexico": "mx", "turkey": "tr", "poland": "pl", "wales": "gb-wls", "algeria": "dz",
    "south korea": "kr", "ghana": "gh", "japan": "jp", "switzerland": "ch", "serbia": "rs", "ukraine": "ua", "australia": "au",
    "canada": "ca", "iran": "ir", "scotland": "gb-sct", "denmark": "dk", "austria": "at", "czech republic": "cz", "ireland": "ie",
    "northern ireland": "gb-nir", "hungary": "hu", "greece": "gr", "russia": "ru", "ecuador": "ec", "paraguay": "py", "peru": "pe",
}
NAME_ISO = {"Berbatov": "bg", "Gerd Müller": "de", "Aubameyang": "ga", "Giggs": "gb-wls", "Turan": "tr"}   # fiches sans sélection
# fonds : (haut, bas, couleur des bulles de lumière) — sombres et saturés, les barres de couleur ressortent
BACKDROPS = [((22, 54, 140), (4, 10, 38), (80, 140, 255)), ((132, 18, 40), (30, 4, 12), (255, 90, 110)),
             ((70, 24, 140), (14, 5, 36), (170, 110, 255)), ((10, 92, 104), (2, 18, 26), (60, 220, 210)),
             ((24, 30, 48), (5, 6, 12), (120, 140, 190))]
PLAYER_COLORS = [((47, 139, 255), (255, 255, 255), (79, 163, 255)), ((255, 59, 78), (255, 209, 102), (255, 90, 106)),
                 ((255, 194, 46), (122, 62, 0), (255, 209, 92)), ((46, 212, 122), (11, 93, 59), (91, 232, 154)),
                 ((176, 104, 255), (255, 255, 255), (190, 140, 255))]


def flag_file(iso):
    return next((d / f"{iso}.png" for d in FLAG_DIRS if (d / f"{iso}.png").exists()), None) if iso else None


def flag_png(src, dst, w=132, h=88):
    """Drapeau 3:2 aux coins arrondis avec un liseré clair (dessiné ici : rien à faire dans la scène)."""
    S = 3
    im = Image.open(src).convert("RGBA")
    k = max(w * S / im.width, h * S / im.height)
    im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    x, y = (im.width - w * S) // 2, (im.height - h * S) // 2
    im = im.crop((x, y, x + w * S, y + h * S))
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * S - 1, h * S - 1), radius=14 * S, fill=255)
    im.putalpha(mask)
    ImageDraw.Draw(im).rounded_rectangle((1, 1, w * S - 2, h * S - 2), radius=14 * S, outline=(255, 255, 255, 150), width=3 * S)
    im.resize((w, h), Image.LANCZOS).save(dst)


def backdrop(path, W, H, seed):
    """Dégradé profond + bulles de lumière floues (bokeh) + vignette."""
    rng = np.random.default_rng(seed)
    top, bot, glow = BACKDROPS[seed % len(BACKDROPS)]
    v = np.linspace(0, 1, H)[:, None, None] ** 0.9
    img = np.array(top, np.float32) * (1 - v) + np.array(bot, np.float32) * v
    img = np.broadcast_to(img, (H, W, 3)).copy()
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    img += (1 - np.clip(np.hypot((xx - W * 0.5) / W, (yy - H * 0.30) / H) * 1.6, 0, 1))[..., None] * np.array(glow, np.float32) * 0.16
    base = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).convert("RGBA")
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(22):
        r = rng.uniform(0.02, 0.09) * W
        x, y = rng.uniform(-0.05, 1.05) * W, rng.uniform(0.0, 1.0) * H
        a = int(rng.uniform(18, 60))
        d.ellipse((x - r, y - r, x + r, y + r), fill=glow + (a,))
    layer = layer.filter(ImageFilter.GaussianBlur(W * 0.012))
    base.alpha_composite(layer)
    arr = np.asarray(base.convert("RGB"), np.float32)
    vig = 1 - 0.55 * np.clip(np.hypot((xx - W / 2) / (W * 0.75), (yy - H / 2) / (H * 0.62)) - 0.35, 0, 1)
    arr = arr * vig[..., None] + rng.normal(0, 1.6, arr.shape)
    Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).save(path)


def steps_of(events, n):
    """Événements -> étapes [(libellé, gains par couloir)], dans l'ordre ; trop d'étapes : les premières en un bloc."""
    order, gains, labels = [], {}, {}
    for e in events:
        x = e["year"]
        if x not in gains:
            order.append(x)
            gains[x], labels[x] = [0] * n, str(e.get("axis", x))
        if e["lane"] >= 0:
            gains[x][e["lane"]] += e.get("value", 1)
    steps = [(labels[x], gains[x]) for x in order]
    if len(steps) > MAX_STEPS:
        cut = len(steps) - MAX_STEPS + 1
        first, last = steps[0][0], steps[cut - 1][0]
        head = first.rsplit(" ", 1)[0] + " " if " " in first else ""
        label = f"{head}{first.split()[-1]}-{last.split()[-1]}"
        steps = [(label, [sum(g[i] for _, g in steps[:cut]) for i in range(n)])] + steps[cut:]
    return steps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job")
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=1920)
    ap.add_argument("--fps", type=int, default=60)
    ap.add_argument("--crf", type=int, default=17)
    ap.add_argument("--race-seconds", type=float, default=46.0, help="durée visée de la course (hors fin)")
    ap.add_argument("--outro", type=float, default=5.0)
    a = ap.parse_args()
    job = json.loads(Path(a.job).read_text(encoding="utf-8"))
    out = Path(job["work_dir"]) / "football"
    tl = job["resources"]["timeline"]
    if isinstance(tl, str):
        tl = json.loads((BASE_DIR / tl).read_text(encoding="utf-8"))
    if out.exists():
        shutil.rmtree(out)
    for sub in ("logos", "flags", "icons", "fonts"):
        (out / sub).mkdir(parents=True)
    seed = zlib.crc32(job.get("job_id", "").encode("utf-8"))

    lanes = [{"team": x} if isinstance(x, str) else x for x in tl["lanes"]]
    n, events = len(lanes), tl["events"]
    total = [sum(e.get("value", 1) for e in events if e["lane"] == i) for i in range(n)]
    if total != tl["expect"]["wins"] or len(events) != tl["expect"]["events"]:
        fb.log(f"ERREUR : données incohérentes ({total}, {len(events)} événements), attendu {tl['expect']}")
        return 1
    steps = steps_of(events, n)
    if len(steps) < 3:
        fb.log(f"ERREUR : {len(steps)} étape(s), trop peu pour une course")
        return 1

    # tempo : un nombre entier de temps (~0,5 s) par étape, course de ~46 s quel que soit le nombre d'étapes
    k = len(steps)
    step_s = min(3.2, max(1.3, a.race_seconds / k))
    per = max(2, round(step_s / 0.5))
    beat = step_s / per
    times = [FIRST + i * step_s for i in range(k - 1)] + [FIRST + ((k - 1) * per + SUSPENSE) * beat]
    grow = round(min(1.15, step_s * 0.62), 3)
    end = times[-1] + grow
    dur = end + a.outro

    clean = lambda x: str(x).replace("|", "/").replace("\n", " ")
    acc, lines = [0] * n, []
    for t, (label, gain) in zip(times, steps):
        acc = [x + g for x, g in zip(acc, gain)]
        lines.append(f"S|{t:.4f}|{clean(label)}|{','.join(map(str, acc))}|{','.join(map(str, gain))}")
    assert acc == total

    rows, colors = [], tp.lane_colors(lanes)
    players = any(lane.get("players") or lane.get("player") for lane in lanes)
    for i, lane in enumerate(lanes):
        logo, qids = out / f"logos/{i:02d}.png", lane.get("players") or ([lane["player"]] if "player" in lane else None)
        if qids:
            c1, c2, glow = PLAYER_COLORS[i % len(PLAYER_COLORS)]
            tp.face_disc(qids, glow, logo)
            name, short, kind = lane["name"], lane["name"], "photo"
            iso = NATION_ISO.get(lane.get("flag")) or NAME_ISO.get(lane["name"])
        else:
            c1, c2, glow = colors[i]
            info = football_data.team_info(lane["team"])
            fb.prepare_logo(info["logo"], logo)
            name, short, kind = lane.get("name") or info["name"], info["short"], ""
            iso = NATION_ISO.get(lane["team"]) if info.get("kind") == "nation" else None
        src = flag_file(iso)
        if src:
            flag_png(src, out / f"flags/{i:02d}.png")
            lines.append(f"F|{i}|flags/{i:02d}.png")
        elif players:
            fb.log(f"Pas de drapeau pour {name} ({lane.get('flag')})")
        rows.append("|".join([clean(name), clean(short), fb.rgb_str(c1), fb.rgb_str(c2), fb.rgb_str(glow), f"logos/{i:02d}.png", kind]))
    (out / "race.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "teams.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
    for name in fb.FONTS:
        shutil.copy2(BASE_DIR / "assets" / "fonts" / name, out / "fonts" / name)
    for name, fn in fb.ICONS.items():
        fb._icon(fn).save(out / "icons" / f"{name}.png")
    backdrop(out / "bg.png", a.width, a.height, seed)

    scene = {"format": "barrace", "start_time": 0.0, "outro": a.outro, "glow": 0.8, "grow": grow, "step": round(step_s, 4),
             "accent": fb.rgb_str(BACKDROPS[seed % len(BACKDROPS)][2]), "title1": tl["title1"], "title2": tl["title2"],
             "chip": tl.get("chip", ""), "win_line": tl["win_line"], "cta": tl["cta"],
             "lead_verb": tl.get("lead_verb", "takes the lead").upper(), "flags": int(any(l.startswith("F|") for l in lines))}
    (out / "scene.txt").write_text("".join(f"{k}={v}\n" for k, v in scene.items()), encoding="utf-8")
    video = {"width": a.width, "height": a.height, "fps": a.fps, "duration_s": round(dur + 1, 2), "crf": a.crf}
    (out / "video.json").write_text(json.dumps(video, indent=2), encoding="utf-8")
    beds = sorted(p.name for p in fb.BEDS_DIR.glob("*.ogg"))
    (out / "meta.json").write_text(json.dumps({"format": "barrace", "bed": random.Random(seed).choice(beds) if beds else ""}),
                                   encoding="utf-8")
    # musique : une note par temps (arpège sur la suite d'accords), roulement avant la dernière étape, accord final
    grid = [FIRST + j * beat for j in range((k - 1) * per)] + [times[-1]]
    tp.make_music(out / "music.wav", grid, [j % 3 for j in range(len(grid))], beat, dur + 0.5, seed)
    fb.log(f"Course en barres : {n} concurrents, {k} étapes de {step_s:.2f} s ({per} temps), {dur:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
