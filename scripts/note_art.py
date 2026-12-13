"""
note_art.py — Gestion de la bibliothèque des concepts "note art" (data/note_art/concepts/*.json).

Usage (depuis la racine du projet) :
  python scripts/note_art.py stock [compte]           # combien de vidéos d'avance, par format et par mécanique
  python scripts/note_art.py list [short|long]        # tous les concepts (état, saison, mécanique, titre)
  python scripts/note_art.py check [id...]            # valide les fichiers (à lancer avant chaque git push)
  python scripts/note_art.py sheet [id...] [-o fichier.png]   # planches des images, sans aucun rendu vidéo
  python scripts/note_art.py plan <compte> [jours]    # simule les choix des prochains jours
Vidéo complète d'un concept (PC, sans Docker) : python engines/piano/local_test.py --concept <id>
"""
import argparse
import json
import random
import re
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(BASE_DIR / "app"), str(BASE_DIR / "engines" / "piano")]
sys.stdout.reconfigure(encoding="utf-8")

import note_art  # noqa: E402

REQUIRED = ("mechanic", "format", "title", "description", "question", "header", "music", "finale", "tags")


def problems(c):
    """Erreurs d'un concept, détectées sans rendu (textes, emojis inconnus, musique, composition complète)."""
    from noteart_music import TUNES
    from noteart_prepare import THEMES, compose
    out = [f"champ manquant : {k}" for k in REQUIRED if not c.get(k)]
    if out:
        return out, None
    if len(c["title"]) > 90:
        out.append(f"titre trop long ({len(c['title'])} caractères, 90 maximum)")
    if "piano" not in c["title"].lower() and not c.get("published"):
        out.append("titre sans « Piano » : presque toutes les vidéos du genre qui marchent ont « on Piano » (voir README)")
    if len(c["tags"]) > 8:
        out.append("8 tags maximum (les génériques sont ajoutés tout seuls)")
    if len(c["header"]) != 2:
        out.append("header : 2 lignes attendues")
    if c.get("theme", "night") not in THEMES:
        out.append(f"theme inconnu : {c['theme']}")
    for t in c["music"] if isinstance(c["music"], list) else [c["music"]]:
        if t not in TUNES:
            out.append(f"air inconnu : {t}")
    for s in [c.get("season")] if c.get("season") else []:
        if len(s) != 2 or not all(re.fullmatch(r"\d\d-\d\d", x) for x in s):
            out.append('season : ["MM-JJ", "MM-JJ"] attendu')
    out += [f"emoji absent de la police : {e}" for e in missing_emoji(c)]
    if c["format"] == "long" and not c.get("thumb"):
        out.append("thumb manquant (miniature des vidéos longues)")
    if out:
        return out, None
    try:
        m = compose(c)
    except Exception as e:                                   # tout défaut de contenu doit être signalé, pas planter
        return [f"composition impossible : {type(e).__name__} {e}"], None
    lo, hi = (9, 30) if c["format"] == "short" else (60, 240)
    if not lo <= m["duration"] <= hi:
        out.append(f"durée {m['duration']:.0f} s (attendu {lo}-{hi})")
    return out, m


_CMAP = None


def missing_emoji(c):
    global _CMAP
    if _CMAP is None:
        from fontTools.ttLib import TTFont
        _CMAP = set(TTFont(str(BASE_DIR / "assets" / "fonts" / "NotoColorEmoji.ttf")).getBestCmap())
    visual = {k: v for k, v in c.items() if k not in ("title", "description", "question", "tags", "hashtags")}
    chars = set(json.dumps(visual, ensure_ascii=False))
    return sorted(ch for ch in chars if ord(ch) > 0x2100 and ch not in "\ufe0f→−" and ord(ch) not in _CMAP)


def selected(ids):
    found = note_art.load_concepts()
    if ids:
        unknown = set(ids) - {c["id"] for c in found}
        if unknown:
            sys.exit(f"Concept inconnu : {', '.join(sorted(unknown))}")
        found = [c for c in found if c["id"] in ids]
    return found


def cmd_check(a):
    bad, total = 0, selected(a.ids)
    files = {p.stem for p in note_art.CONCEPTS_DIR.glob("*.json")}
    broken = files - {c["id"] for c in note_art.load_concepts()}
    titles = Counter(c.get("title", "").lower() for c in note_art.load_concepts())
    for c in total:
        errs, m = problems(c)
        if titles[c.get("title", "").lower()] > 1:
            errs.append("titre déjà utilisé par un autre concept")
        if errs:
            bad += 1
            print(f"❌ {c['id']} : " + " | ".join(errs))
        elif a.verbose:
            print(f"✅ {c['id']:28} {m['duration']:6.1f} s")
    print(f"\n{len(total) - bad}/{len(total)} concepts valides" + (f", {len(broken)} fichier(s) illisible(s)" if broken else ""))
    sys.exit(1 if bad or broken else 0)


def cmd_list(a):
    for c in note_art.load_concepts():
        if a.format and c["format"] != a.format:
            continue
        state = "publié" if c.get("published") else "off" if not c.get("enabled", True) else ""
        print(f"{c['id']:30} {c['format']:6} {c['mechanic']:10} {'/'.join(c.get('season', [])):12} {state:7} {c['title']}")


def cmd_stock(a):
    for fmt in ("short", "long"):
        fresh, old = note_art.available(a.account, fmt)
        later = [c for c in note_art.load_concepts() if c["format"] == fmt and c.get("season") and not note_art.in_season(c)
                 and not c.get("published")]
        print(f"\n{fmt.upper()} : {len(fresh)} inédit(s) publiable(s) aujourd'hui, {len(later)} en attente de leur saison, "
              f"{len(old)} réutilisable(s)")
        print("  " + ", ".join(f"{k} {v}" for k, v in Counter(c["mechanic"] for c in fresh).most_common()))


def cmd_plan(a):
    """Simulation : l'historique réel est lu mais jamais modifié."""
    hist, rng = note_art.history(a.account), random.Random(1)
    note_art.history = lambda account: hist
    configs = {}                                             # les vraies animations et les vrais créneaux du compte
    for path in (BASE_DIR / "animations").glob("*/config.json"):
        cfg = json.loads(path.read_text(encoding="utf-8"))
        if "note_art" in cfg.get("inputs", []):
            configs[cfg["name"]] = cfg["note_art"]
    slots = [s for s in json.loads((BASE_DIR / "accounts" / a.account / "config.json").read_text(encoding="utf-8"))
             ["schedule_slots"] if s.get("target_animation") in configs]
    for d in range(a.days):
        day = date.today() + timedelta(days=d + 1)
        for slot in slots:
            if slot.get("days") and ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][day.weekday()] not in slot["days"]:
                continue
            cfg = configs[slot["target_animation"]]
            fmt, c = cfg["format"], note_art.choose_concept(a.account, cfg, day, rng)
            if c:
                hist = hist + [{"id": c["id"], "mechanic": c["mechanic"], "date": day.isoformat()}]
            print(f"{day:%a %d/%m} {fmt:6} " + (f"{c['mechanic']:10} {c['title']}" if c else "— épuisé (animation de secours)"))


def cmd_sheet(a):
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype(str(BASE_DIR / "assets" / "fonts" / "Poppins-Bold.ttf"), 15)
    tiles = []
    for c in selected(a.ids):
        errs, m = problems(c)
        if not m:
            print(f"❌ {c['id']} : {' | '.join(errs)}")
            continue
        roll = m["roll"][:m["fin_row"] + 190][::-1]
        hgt = a.rows
        cols = max(1, -(-len(roll) // hgt))
        tile = Image.new("RGB", (cols * 138 + 8, hgt + 26), (8, 10, 22))
        for k in range(cols):                                # colonnes de gauche à droite, chacune lue de bas en haut
            end = len(roll) - k * hgt
            part = roll[max(0, end - hgt):end]
            im = Image.fromarray(part)
            tile.paste(im, (k * 138 + 4, 24 + hgt - im.height), im)
        ImageDraw.Draw(tile).text((6, 2), f"{c['id']} · {c['mechanic']} · {m['duration']:.0f}s · {' / '.join(c['header'])}",
                                  font=font, fill=(255, 214, 64))
        tiles.append(tile)
    if not tiles:
        sys.exit(1)
    width, x, y, line, pos = a.width, 0, 0, 0, []
    for t in tiles:
        if x and x + t.width > width:
            x, y, line = 0, y + line + 6, 0
        pos.append((x, y))
        x, line = x + t.width + 6, max(line, t.height)
    sheet = Image.new("RGB", (max(p[0] + t.width for p, t in zip(pos, tiles)), y + line), (30, 34, 50))
    for p, t in zip(pos, tiles):
        sheet.paste(t, p)
    out = Path(a.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    print(f"{len(tiles)} concept(s) -> {out} {sheet.size}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check"); p.add_argument("ids", nargs="*"); p.add_argument("-v", "--verbose", action="store_true")
    p = sub.add_parser("list"); p.add_argument("format", nargs="?", choices=["short", "long"])
    p = sub.add_parser("stock"); p.add_argument("account", nargs="?", default="youtube_piano")
    p = sub.add_parser("plan"); p.add_argument("account"); p.add_argument("days", nargs="?", type=int, default=14)
    p = sub.add_parser("sheet"); p.add_argument("ids", nargs="*")
    p.add_argument("-o", "--output", default=str(BASE_DIR / "output" / "tests" / "note_art_sheet.png"))
    p.add_argument("--rows", type=int, default=560); p.add_argument("--width", type=int, default=1900)
    a = ap.parse_args()
    {"check": cmd_check, "list": cmd_list, "stock": cmd_stock, "plan": cmd_plan, "sheet": cmd_sheet}[a.cmd](a)


if __name__ == "__main__":
    main()
