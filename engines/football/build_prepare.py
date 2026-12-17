"""
build_prepare.py — Préparation d'une vidéo longue « Build your team » (format build, 16:9).

Usage : python engines/football/build_prepare.py <job.json> [--picks 3] [--fps 30] [--no-history]

À chaque poste, 5 pochettes fermées : le spectateur en choisit une avant la fin du chrono, elles s'ouvrent l'une après
l'autre, il additionne les points de ses cartes (1 à 10). Entre les postes : « garder ou échanger » et une question bonus.
- tire les joueurs (data/build_team/cards.json) : une star, une bonne carte, des cartes moyennes et un flop par poste ;
- calcule tout le minutage -> <work_dir>/football/build.txt, que la scène raylib (format=build) suit à la lettre ;
- calcule les niveaux de la fin en simulant 40 000 équipes tirées au hasard avec CES pochettes ;
- écrit titre, description (chapitres, crédits photo) et tags dans <work_dir>/metadata_override.json.
"""
import argparse
import json
import random
import shutil
import sys
import zlib
from datetime import datetime
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
BASE_DIR = ENGINE.parents[1]
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(BASE_DIR / "app"))
import build_art as art  # noqa: E402
import football_data  # noqa: E402
from prepare import FONTS, ICONS, _icon, rgb_str  # noqa: E402

CARDS = BASE_DIR / "data" / "build_team" / "cards.json"
HISTORY = BASE_DIR / "data" / "build_team_history.json"
FLAGS = BASE_DIR / "assets" / "quiz" / "flags"
NAMES = {"GK": "Goalkeeper", "RB": "Right-back", "CB": "Centre-back", "LB": "Left-back", "CDM": "Holding midfielder", "CM": "Midfielder",
         "CAM": "Playmaker", "RW": "Right winger", "LW": "Left winger", "ST": "Striker", "SUB": "Super sub", "COACH": "Manager"}
ORDER = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]                 # postes de art.SLOTS, du gardien à l'avant-centre

# minutage (secondes)
INTRO, SHOW_POS, PACKS_IN, COUNT, SUM, BEST, OUTRO = 7.0, 2.6, 0.9, 6.0, 3.6, 13.0, 13.0
ZOOM, SHAKE, SHAKE_LAST, RISE, FLIP, HOLD, HOLD_LAST, BACK, OVERLAP = 0.40, 0.55, 1.65, 0.42, 0.38, 0.95, 1.9, 0.40, 0.30
BONUS = 3
# stars que tout le monde connaît : tirées plus souvent, mises en avant (intro, titre, miniature) dans cet ordre
HOT = ["Messi", "Ronaldo", "Mbappé", "Yamal", "Haaland", "Neymar", "Vini Jr", "Bellingham", "Ronaldinho", "Salah", "R9", "Zidane", "Maradona", "Pelé",
       "Lewandowski", "Kane", "Dembélé", "De Bruyne", "Modrić", "Beckham", "Ibrahimović", "Henry", "Kaká", "Raphinha", "Pedri", "Van Dijk", "S. Ramos"]
PLAIN = str.maketrans("ČčĘęĆć", "CcEeCc")               # lettres absentes de la police LilitaOne


def log(msg):
    print(f"      [BUILD] {msg}", flush=True)


def open_len(last):
    return ZOOM + (SHAKE_LAST if last else SHAKE) + RISE + FLIP + (HOLD_LAST if last else HOLD) + BACK


def draw_five(pool, used, recent, rng):
    """Cinq cartes d'un poste, points étalés : une star (9-10), une très bonne, deux moyennes, un flop."""
    def take(lo, hi):
        c = [x for x in pool if x["qid"] not in used and lo <= x["pts"] <= hi]
        c = [x for x in c if x["qid"] not in recent] or c
        if not c:
            return None
        x = rng.choices(c, [5 if v["short"] in HOT[:14] else 2 if v["short"] in HOT else 1 for v in c])[0]
        used.add(x["qid"])
        return x
    out = []
    for wanted in ([(9, 10), (8, 10), (7, 10)], [(7, 8), (6, 9)], [(5, 7), (4, 8)], [(4, 6), (3, 7)], [(1, 4), (1, 5), (1, 7)]):
        x = next((v for v in (take(*w) for w in wanted + [(1, 10)]) if v), None)
        if x is None:
            raise SystemExit("pas assez de joueurs à ce poste")
        out.append(x)
    return out


def opening_order(five, rng):
    """Ordre d'ouverture : du moins bon au meilleur (une pochette encore fermée = espoir), avec parfois un piège."""
    idx = sorted(range(5), key=lambda i: (five[i]["pts"], rng.random()))
    k = rng.random()
    if k < 0.22:
        idx[3], idx[4] = idx[4], idx[3]          # la star sort avant-dernière, la dernière pochette déçoit
        idx[0], idx[4] = idx[4], idx[0]
    elif k < 0.55:
        j = rng.randint(1, 2)
        idx[j], idx[3] = idx[3], idx[j]
    return idx


def ts(s):
    return f"{int(s) // 60}:{int(s) % 60:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--width", type=int, default=1920)
    ap.add_argument("--height", type=int, default=1080)
    ap.add_argument("--picks", type=int, help="tests : nombre de postes")
    ap.add_argument("--no-history", action="store_true")
    a = ap.parse_args()
    job = json.loads(Path(a.job).read_text(encoding="utf-8"))
    work = Path(job["work_dir"])
    out = work / "football"
    shutil.rmtree(out, ignore_errors=True)
    for sub in ("icons", "fonts", "cards", "packs", "bg", "photos"):
        (out / sub).mkdir(parents=True)
    seed = zlib.crc32(job.get("job_id", "").encode("utf-8"))
    rng = random.Random(seed)
    cards = [c for c in json.loads(CARDS.read_text(encoding="utf-8")).values() if (art.PHOTOS / f"{c['qid']}.webp").exists()]
    hist = json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else {"videos": []}
    recent = {q for v in hist["videos"][-2:] for q in v["players"]}

    # --- tirage ---
    slots = ORDER if not a.picks else [0, 3, 10, 9, 8, 5, 7, 1, 4, 6, 2][:a.picks]
    rounds = [{"kind": "PICK", "slot": i, "code": art.SLOTS[i][0]} for i in slots]
    if not a.picks or a.picks > 11:
        rounds += [{"kind": "PICK", "slot": -1, "code": "SUB"} for _ in range(3)] + [{"kind": "PICK", "slot": -1, "code": "COACH"}]
    used = set()
    for r in sorted((r for r in rounds), key=lambda r: r["code"] == "SUB"):      # les remplaçants : ce qui reste
        pool = [c for c in cards if (r["code"] in c["pos"]) or (r["code"] == "SUB" and not {"GK", "COACH"} & set(c["pos"]))]
        five = draw_five(pool, used, recent, rng)
        rng.shuffle(five)
        r["five"], r["open"] = five, opening_order(five, rng)
    field = [c for c in cards if not {"COACH"} & set(c["pos"])]
    extra = []
    for n, r in enumerate(rounds, 1):                                              # intermèdes
        extra.append(r)
        if (n % 3 == 1 if not a.picks else n == 1):
            free = [c for c in field if c["qid"] not in used and c["pts"] >= 7]
            if len(free) >= 4:
                q = [rng.choice(free)]                                  # les fausses réponses lui ressemblent : même poste, même époque
                year = lambda c: int(c["birth"] or 1985)                # noqa: E731
                near = sorted((c for c in field if c["pts"] >= 6 and c["short"] != q[0]["short"]),
                              key=lambda c: (12 * (not set(c["pos"]) & set(q[0]["pos"])) + abs(year(c) - year(q[0])) + rng.uniform(0, 5)))
                q += near[:3]
                used.add(q[0]["qid"])
                names = [x["short"] for x in q]
                rng.shuffle(names)
                extra.append({"kind": "QUIZ", "card": q[0], "names": names, "answer": names.index(q[0]["short"])})
        if (n % 3 == 0 and n < len(rounds) if not a.picks else n == 2):
            free = [c for c in field if c["qid"] not in used and (c["pts"] >= 9 if rng.random() < 0.5 else c["pts"] <= 5)] \
                or [c for c in field if c["qid"] not in used]
            c = rng.choice(free)
            used.add(c["qid"])
            extra.append({"kind": "SWAP", "card": c})
    rounds = extra
    n_picks = sum(r["kind"] == "PICK" for r in rounds)

    # --- niveaux de la fin : 40 000 équipes tirées au hasard avec ces pochettes (une fois sur deux on échange / on trouve) ---
    sim, totals = random.Random(seed + 1), []
    for _ in range(40000):
        tot = last = 0
        for r in rounds:
            if r["kind"] == "PICK":
                last = sim.choice(r["five"])["pts"]
                tot += last
            elif r["kind"] == "QUIZ":
                tot += BONUS * (sim.random() < 0.6)
            elif sim.random() < 0.5:
                tot += r["card"]["pts"] - last
        totals.append(tot)
    totals.sort()
    at = lambda p: totals[int(p * len(totals))]                                    # noqa: E731
    best = sum(max(c["pts"] for c in r["five"]) for r in rounds if r["kind"] == "PICK")
    cuts = [at(0.15), at(0.45), at(0.75), at(0.95)]
    for i in range(1, 4):
        cuts[i] = max(cuts[i], cuts[i - 1] + 2)
    top = sum(t >= cuts[3] for t in totals) / len(totals)

    # --- cartes, pochettes, fonds ---
    lines, index = [], {}

    def card_id(c, code=""):
        if c["qid"] in index:
            return index[c["qid"]]
        i = index[c["qid"]] = len(index)
        logo = football_data.team_info(c["club"])["logo"] if c.get("club") else None
        pos = code if code not in ("SUB", "", "COACH") else ("" if code == "COACH" else c["pos"][0])
        art.card(c, logo, FLAGS / f"{c['iso']}.png", pos, i).save(out / "cards" / f"{i:03d}.png", compress_level=1)
        t = art.tier(c["pts"])
        lines.append(f"D|{i}|cards/{i:03d}.png|{c['pts']}|{rgb_str(t[7])}|{c['short']}|{t[1]}")
        return i
    for k, cs in enumerate(art.PACKS + [art.GOLD_PACK]):
        up, body = art.pack(cs, title=("MYSTERY", "PACK") if k == 5 else ("DREAM", "TEAM"), seed=k)
        up.save(out / "packs" / f"{k}_top.png", compress_level=1)
        body.save(out / "packs" / f"{k}_body.png", compress_level=1)
    art.card_back().save(out / "cards" / "back.png", compress_level=1)
    for k, cs in enumerate(art.BACKS):
        art.background(cs, a.width, a.height, k).save(out / "bg" / f"{k}.png", compress_level=1)
    field_img, pos = art.pitch()
    field_img.save(out / "pitch.png", compress_level=1)
    lines += [f"S|{x:.1f}|{y:.1f}" for x, y in pos]

    # --- minutage ---
    t, num, mean, chapters, last_code = INTRO, 0, 0.0, [("0:00", "How to play")], ""
    lines.append(f"T|intro|0|{INTRO:.3f}")
    bonus_n = 0
    for k, r in enumerate(rounds):
        bg = k % len(art.BACKS)
        if r["kind"] == "PICK":
            num += 1
            t0, t_pack = t, t + SHOW_POS
            t_count = t_pack + PACKS_IN
            u = t_count + COUNT
            opens = []
            for j, i in enumerate(r["open"]):
                opens.append((i, u, u + open_len(j == 4), j == 4))
                u += open_len(j == 4) - (OVERLAP if j < 4 else 0)
            t = u + SUM
            name = NAMES[r["code"]]
            lines.append(f"R|PICK|{bg}|{t0:.3f}|{t:.3f}|{num}|{n_picks}|{name}|{r['code']}|{r['slot']}|{t_pack:.3f}|{t_count:.3f}|{t_count + COUNT:.3f}|{u:.3f}|{mean:.0f}")
            for i, o0, o1, last in sorted(opens):
                lines.append(f"K|{i}|{card_id(r['five'][i], r['code'])}|{o0:.3f}|{o1:.3f}|{int(last)}")
            mean += sum(c["pts"] for c in r["five"]) / 5
            if name != last_code:
                chapters.append((ts(t0), name))
            last_code = name
        elif r["kind"] == "SWAP":
            t0, t_count = t, t + 2.4
            t_open = t_count + COUNT
            t_sum = t_open + open_len(True)
            t = t_sum + 2.2
            lines.append(f"R|SWAP|{bg}|{t0:.3f}|{t:.3f}|{t_count:.3f}|{t_open:.3f}|{t_sum:.3f}|{card_id(r['card'])}")
            chapters.append((ts(t0), "Keep or swap?"))
        else:
            bonus_n += 1
            t0, t_count = t, t + 2.0
            t_rev = t_count + COUNT
            t = t_rev + 3.2
            c = r["card"]
            p = art.Image.open(art.PHOTOS / f"{c['qid']}.webp").convert("RGBA")
            p.save(out / "photos" / f"{c['qid']}.png")
            m = art.Image.new("RGBA", p.size, (255, 255, 255, 0))
            m.putalpha(p.getchannel("A"))
            m.save(out / "photos" / f"{c['qid']}_mask.png")
            lines.append(f"R|QUIZ|{bg}|{t0:.3f}|{t:.3f}|{t_count:.3f}|{t_rev:.3f}|photos/{c['qid']}.png|{r['answer']}|{BONUS}|" + "|".join(n.translate(PLAIN) for n in r["names"]))
            chapters.append((ts(t0), f"Bonus question {bonus_n}"))
    lines.append(f"T|best|{t:.3f}|{t + BEST:.3f}")
    chapters.append((ts(t), "The perfect team"))
    t += BEST
    lines.append(f"T|outro|{t:.3f}|{t + OUTRO:.3f}")
    chapters.append((ts(t), "Your rank"))
    total = t + OUTRO
    labels = ["RELEGATED", "MID-TABLE", "EUROPE", "CHAMPIONS", "GOAT TEAM"]
    rng_txt = [f"0 - {cuts[0] - 1}"] + [f"{cuts[i]} - {cuts[i + 1] - 1}" for i in range(3)] + [f"{cuts[3]}+"]
    lines += [f"L|{x}|{y}" for x, y in zip(rng_txt, labels)]
    stars = sorted((c for r in rounds if r["kind"] == "PICK" for c in r["five"]), key=lambda c: (HOT.index(c["short"]) if c["short"] in HOT else 99, -c["pts"]))
    lines.append("H|" + "|".join(str(index[c["qid"]]) for c in stars[:6]))          # cartes montrées dans l'intro
    pct = max(1, round(top * 100))
    lines.append(f"X|{n_picks}|{cuts[3]}|{pct}|{best}|{BONUS}")
    (out / "build.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    (out / "teams.txt").write_text("", encoding="utf-8")
    for name in FONTS + ["LilitaOne-Regular.ttf"]:
        shutil.copy2(BASE_DIR / "assets" / "fonts" / name, out / "fonts" / name)
    for name, fn in ICONS.items():
        _icon(fn).save(out / "icons" / f"{name}.png")
    (out / "scene.txt").write_text("format=build\naccent=255,200,60\nglow=0.75\ntitle1=Build your\ntitle2=dream team\n", encoding="utf-8")
    (out / "video.json").write_text(json.dumps({"width": a.width, "height": a.height, "fps": a.fps, "duration_s": round(total + 1, 2), "crf": 20}), encoding="utf-8")

    # --- métadonnées YouTube ---
    shown = [c for c in cards if c["qid"] in index or any(r["kind"] == "QUIZ" and r["card"] is c for r in rounds)]
    by = {}                                                                        # crédits regroupés par photographe (description limitée à 5000 octets)
    for c in shown:
        by.setdefault((" ".join((c["credit"]["author"] or "unknown").replace("Unknown authorUnknown author", "unknown author").split())[:50], c["credit"]["license"]), []).append(c["short"])
    credits = [f"{', '.join(v)}: {a} ({lic})" for (a, lic), v in by.items()]
    hearts = " ".join(f"{c['short']}{h}" for c, h in zip(stars[:3], ("💙", "❤️", "💛")))
    title = rng.choice([f"BUILD YOUR DREAM TEAM ⚽ Pick a Pack & Reveal Your Player 🏆 {hearts} | Football Quiz",
                        f"PICK A PACK ⚽ BUILD YOUR ULTIMATE TEAM 🏆 {hearts} | Football Quiz",
                        f"CHOOSE YOUR PACK & BUILD YOUR TEAM ⚽🏆 Reach {cuts[3]} Points! {hearts}"])
    title = title if len(title) <= 100 else title.replace(" | Football Quiz", "")[:100]
    desc = (f"Build your dream team: pick one pack for each position, reveal your player and add up your points! ⚽\n"
            f"Only {pct}% of random teams reach {cuts[3]} points. What is your total? Comment it below 👇\n\n"
            + "\n".join(f"{x} {y}" for x, y in chapters) +
            "\n\n🔔 Subscribe for a new football quiz every week!\n\nPoints are our own opinion, just for fun. "
            "Player photos: Wikimedia Commons (cropped, background removed):\n" + "\n".join(credits))
    if len(desc.encode("utf-8")) > 4500:                                           # place gardée pour le crédit des musiques
        raise SystemExit("description trop longue")
    (work / "metadata_override.json").write_text(json.dumps({
        "title": title, "description": desc, "hashtags": ["#footballquiz", "#buildyourteam", "#football", "#dreamteam", "#soccer"],
        "youtube_tags": ["build your team", "football quiz", "build your dream team", "pick a pack football", "choose your team", "football challenge",
                         "reveal your player", "guess the player", "football quiz 2026", "ultimate team", "pack opening", "soccer quiz", "football"]},
        indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "meta.json").write_text(json.dumps({"format": "build", "bed": "", "duration": total, "top": cuts[3], "pct": pct, "stars": [c["qid"] for c in stars[:8]]},
                                              indent=1), encoding="utf-8")
    if not a.no_history:
        hist["videos"] = (hist["videos"] + [{"date": datetime.now().strftime("%Y-%m-%d"), "players": sorted(used)}])[-30:]
        HISTORY.write_text(json.dumps(hist, indent=1), encoding="utf-8")
    log(f"{n_picks} postes, {len(index)} cartes, durée {ts(total)} ; meilleur total {best}, seuils {cuts}, {pct} % des équipes au hasard à {cuts[3]}+")
    return 0


if __name__ == "__main__":
    sys.exit(main())
