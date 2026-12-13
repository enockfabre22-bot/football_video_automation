"""
playlists.py — Gestion des jeux musicaux "playlist" (data/playlists/, compte tiktok_ItPiano).

Usage (depuis la racine du projet) :
  python scripts/playlists.py check [id...]          # valide les concepts et les passages (à lancer avant chaque git push)
  python scripts/playlists.py list                   # tous les concepts : type, saison, durée, titre
  python scripts/playlists.py hooks [mot]            # passages disponibles (identifiant, année, genre) et nombre d'utilisations
  python scripts/playlists.py melody <partie du nom>  # lettres de la mélodie toutes les ~5 s : trouver le début d'un refrain
  python scripts/playlists.py plan <compte> [jours]  # simule les choix des prochains jours
Vidéo complète (PC, sans Docker) : python engines/piano/local_test.py --style playlist --concept <id>
"""
import argparse
import random
import re
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(BASE_DIR / "app"), str(BASE_DIR / "engines" / "piano")]
sys.stdout.reconfigure(encoding="utf-8")

import playlists  # noqa: E402

KINDS = ("years", "test", "duel", "quiz", "levels", "percent", "pick", "grid", "sign")


def problems(c, base, deep=True):
    """Erreurs d'un concept, sans rendu : champs, longueur des textes, chansons, durée."""
    from playlist_prepare import PANEL, excerpt, fit, name_lines
    out = [f"champ manquant : {k}" for k in ("kind", "title", "end", "caption", "hashtags", "songs") if not c.get(k)]
    if out:
        return out, 0
    if c["kind"] not in KINDS:
        out.append(f"kind inconnu : {c['kind']} ({', '.join(KINDS)})")
    for k in ("title", "end"):
        if len(c[k]) != 2:
            out.append(f"{k} : 2 lignes attendues")
        out += [f"{k} trop long, écrit trop petit : « {x} »" for x in c[k] if fit(x, "Anton-Regular.ttf", 104, 960).size < 62]
        out += [f"{k} : « {ch} » n'existe pas dans la police" for x in c[k] for ch in x if ord(ch) > 0x2bf]
    if len(c["hashtags"]) != 3 or any(not re.fullmatch(r"#[a-z0-9]+", h) for h in c["hashtags"]):
        out.append("hashtags : 3 mots en minuscules précédés de #")
    if c.get("season") and (len(c["season"]) != 2 or not all(re.fullmatch(r"\d\d-\d\d", x) for x in c["season"])):
        out.append('season : ["MM-JJ", "MM-JJ"] attendu')
    unknown = [k for k in playlists.keys_of(c) if k not in base and not str(k).endswith(".mid")]
    if unknown:
        return out + [f"passage absent de hooks.json : {k}" for k in unknown], 0
    out += [f"chanson en double : {k}" for k, n in Counter(playlists.keys_of(c)).items() if n > 1]
    two, n = bool(c.get("columns")) or c.get("layout") == "grid", len(c["songs"])
    if two and n % 2:
        out.append("duel / grille : nombre pair de chansons attendu")
    if not 4 <= n <= (12 if two else 10):
        out.append(f"{n} chansons (4 à {12 if two else 10})")
    rows = (n + 1) // 2 if two else n
    h = max(58, min(92, (600 - (92 if c.get("columns") else 0)) // rows)) - 10
    total = 2.0
    for i, s in enumerate(playlists.songs_of(c)):
        width = (PANEL[2] - PANEL[0] - 3 * PANEL[3]) // 2 - 178 if two else 700
        if name_lines(s["name"], h, width, two)[1].size < 23:
            out.append(f"nom trop long : « {s['name']} » (raccourcir avec \"name\")")
        if not (playlists.BASE_DIR / "assets" / "library" / s["file"]).exists():
            out.append(f"fichier absent : {s['file']}")
        elif deep:
            total += excerpt(s)[2] + 0.16
        else:
            total += s["sec"]
    if not 28 <= total <= 92:
        out.append(f"durée {total:.0f} s (28 à 92 s)")
    return out, total


def season(c):
    return (" → ".join(c["season"]) if c.get("season") else "") + (f" (jusqu'au {c['until']})" if c.get("until") else "")


def cmd_check(ids):
    base, bad = playlists.hooks(), 0
    concepts = [c for c in playlists.load_concepts() if not ids or c["id"] in ids]
    for c in concepts:
        errors, total = problems(c, base)
        bad += bool(errors)
        for e in errors:
            print(f"✗ {c['id']} : {e}")
        if ids and not errors:
            print(f"✓ {c['id']} ({total:.0f} s)")
    print(f"{len(concepts)} concepts vérifiés, {bad} à corriger")
    return bad


def cmd_list():
    base = playlists.hooks()
    for c in sorted(playlists.load_concepts(), key=lambda c: (c["kind"], c["id"])):
        _, total = problems(c, base, deep=False)
        print(f"{c['kind']:8} {c['id']:24} {len(c['songs']):2} chansons {total:3.0f} s  P{c.get('priority', 1)} {season(c):16} {' '.join(c['title'])}")


def cmd_hooks(word):
    used = Counter(k for c in playlists.load_concepts() for k in playlists.keys_of(c))
    for k, h in sorted(playlists.hooks().items(), key=lambda x: x[1]["year"]):
        line = f"{k:18} {h['year']} {h['name']} — {h['by']}  [{', '.join(h['tags'])}]  ×{used[k]}"
        if not word or word.lower() in line.lower():
            print(line)


def cmd_melody(word):
    import piano_midi
    names = "C C# D Eb E F F# G Ab A Bb B".split()
    for path in sorted((playlists.BASE_DIR / "assets" / "library").glob("*/*.mid")):
        if word.lower() not in path.name.lower():
            continue
        song = piano_midi.load_song(str(path))
        print(f"\n# {path.parent.name}/{path.name}")
        bars = [0.0] + [b for b in song.bars if b > 0]
        step = max(1, round(5 / (bars[2] - bars[1]))) if len(bars) > 2 else 1
        cuts = bars[::step] + [song.length]
        for a, b in zip(cuts, cuts[1:]):
            line, last = [], -1.0
            for n in sorted((n for n in song.notes if a - 0.03 <= n.start < b - 0.03 and n.hand == 0), key=lambda n: (round(n.start, 2), -n.pitch)):
                if n.start - last > 0.04:
                    line.append(names[n.pitch % 12])
                    last = n.start
            print(f"{a:7.2f}  {' '.join(line)[:100]}")


def cmd_plan(account, days):
    """Simulation : l'historique réel n'est pas modifié."""
    hist = {account: list(playlists.history(account))}
    playlists._write = lambda h: hist.update(h)
    real = playlists._read
    playlists._read = lambda p, d: hist if p == playlists.HISTORY else real(p, d)
    rng = random.Random(1)
    for i in range(days):
        day = date.today() + timedelta(days=i)
        c = playlists.choose(account, {}, day, rng)
        print(f"{day:%a %d/%m}  " + (f"{c['kind']:8} {c['id']:24} {c['caption']}" if c else "— plus rien —"))
        if c:
            playlists.remember(account, c, day)
    print(f"Inédits restants après {days} jours : {len(playlists.available(account, date.today() + timedelta(days=days))[0])}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "list", "hooks", "melody", "plan"])
    ap.add_argument("args", nargs="*")
    a = ap.parse_args()
    if a.cmd == "check":
        sys.exit(1 if cmd_check(a.args) else 0)
    elif a.cmd == "list":
        cmd_list()
    elif a.cmd == "hooks":
        cmd_hooks(a.args[0] if a.args else "")
    elif a.cmd == "melody":
        cmd_melody(" ".join(a.args) or sys.exit("Donne une partie du nom de la chanson"))
    else:
        cmd_plan(a.args[0] if a.args else "tiktok_ItPiano", int(a.args[1]) if len(a.args) > 1 else 30)
