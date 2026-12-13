"""
tutorials.py — Gestion des tutoriels faciles (data/tutorials/).

    python scripts/tutorials.py build             # (re)construit data/tutorials/songs.json depuis la bibliothèque MIDI (PC, ~5 min)
    python scripts/tutorials.py build --only "Let It Be"   # une seule chanson (après un import ou une correction)
    python scripts/tutorials.py list [texte]      # chansons utilisables, formats, premières notes
    python scripts/tutorials.py plan youtube_piano [30]    # simule les prochaines vidéos (titres compris), sans rien écrire

Après `scripts/midi_library.py import ...`, lancer `build --only` pour que la chanson serve aux tutoriels.
Corrections à la main : data/tutorials/overrides.json, par nom de fichier (ou une partie) :
    {"start": 12.4}  début du passage dans le MIDI (s)      {"enabled": false}  jamais utilisée
    {"modes": ["song"]}  formats autorisés                  {"themes": ["space"]}  décors        {"weight": 3}  plus souvent
    {"force": true}  garder les formats Shorts malgré une note moyenne
    {"double": true}  mélodie en doubles croches (Für Elise)
"""
import argparse
import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE_DIR / "app"))
sys.path.insert(0, str(BASE_DIR / "engines" / "piano"))

import tutorials  # noqa: E402
from midi_library import LIBRARY_DIR, load_catalog  # noqa: E402

OVERRIDES = tutorials.DATA_DIR / "overrides.json"
NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
MIN_QUALITY = {"code": 0.42, "hands": 0.42, "levels": 0.44, "guess": 0.44}


def override_for(file, overrides):
    out = {}
    for key, val in overrides.items():
        if not key.startswith("_") and key.lower() in file.lower():
            out.update(val)
    return out


def analyse(entry, fix):
    """Arrange la chanson dans chaque format et garde ceux qui sont jouables et agréables."""
    import piano_midi
    import tutorial_arrange as ta
    import tutorial_prepare as tp
    path = str(LIBRARY_DIR / entry["file"])
    start, double, modes, letters = fix.get("start", "auto"), fix.get("double", False), {}, ""

    easy = ta.arrange(piano_midi.load_song(path), start=start, double=double)
    nps = len(easy.notes) / easy.length
    lo, hi = min(n.pitch for n in easy.notes), max(n.pitch for n in easy.notes)
    mel = [n for n in easy.notes if n.hand == 0]
    hole = max(b.start - a.start for a, b in zip(mel, mel[1:]))
    if easy.black_ratio <= 0.06 and easy.grid_ok and nps <= 4.0 and easy.length >= 50 and hi - lo <= 38 and hole < 9:
        modes["song"] = {"black": round(easy.black_ratio, 3), "sec": round(easy.length), "compact": lo >= 48 and hi <= 84}
    for mode, floor in MIN_QUALITY.items():
        song = {"midi": piano_midi.load_song(path), "start": start, "double": double}
        try:
            cut, q = tp.short_phrase(song, mode)
        except ValueError:
            continue
        pitches = {n.pitch for n in cut.notes}
        if (q < floor or cut.black_ratio > 0.10) and not fix.get("force") or not cut.grid_ok or max(pitches) - min(pitches) > (16 if mode in ("code", "guess") else 33):
            continue
        if mode in ("code", "guess") and (len(pitches) < 4 or len(cut.notes) < 10):
            continue
        modes[mode] = {"q": round(q, 2), "sec": round(cut.length, 1), "keys": len(pitches), "black": round(cut.black_ratio, 3)}
        if mode == "code":
            lines = tp.code_lines(cut.notes, {p: NAMES[p % 12] for p in pitches})
            letters = " | ".join(" ".join(x for _, k, x in lines if k == i) for i in range(lines[-1][1] + 1))
    if entry.get("popularity", 2) < 3:
        modes.pop("guess", None)                              # une devinette n'a de sens qu'avec un tube
        modes = {m: v for m, v in modes.items() if v.get("q", 1) >= 0.55}
    if fix.get("modes"):
        modes = {m: v for m, v in modes.items() if m in fix["modes"]}
    return modes, letters


def build(only=None):
    import warnings
    warnings.filterwarnings("ignore")
    overrides = json.loads(OVERRIDES.read_text(encoding="utf-8")) if OVERRIDES.exists() else {}
    old = {s["file"]: s for s in json.loads(tutorials.SONGS.read_text(encoding="utf-8"))["songs"]} if tutorials.SONGS.exists() else {}
    out, errors = {}, 0
    for e in load_catalog()["songs"]:
        file, fix = e["file"], override_for(e["file"], overrides)
        if only and only.lower() not in file.lower():
            if file in old:
                out[file] = old[file]
            continue
        if not e.get("enabled", True) or fix.get("enabled") is False or e.get("popularity", 2) < 2 or not (LIBRARY_DIR / file).exists():
            continue
        try:
            modes, letters = analyse(e, fix)
        except Exception as x:                                # un MIDI inexploitable n'arrête pas la construction
            errors += 1
            print(f"  ignoré : {file} ({x})")
            continue
        if not modes:
            continue
        item = {k: e.get(k) for k in ("file", "title", "artist", "category", "popularity", "source")}
        item.update({k: fix[k] for k in ("start", "double", "themes", "weight", "season") if k in fix}, letters=letters, modes=modes)
        out[file] = item
    tutorials.DATA_DIR.mkdir(parents=True, exist_ok=True)
    rows = ",\n".join("  " + json.dumps(s, ensure_ascii=False) for s in sorted(out.values(), key=lambda s: s["file"]))
    tutorials.SONGS.write_text('{"_aide": "Généré par scripts/tutorials.py build : ne pas modifier à la main (voir overrides.json)",\n "songs": [\n'
                               + rows + "\n ]}\n", encoding="utf-8")
    count = {m: sum(m in s["modes"] for s in out.values()) for m in ("song", *MIN_QUALITY)}
    print(f"{len(out)} chansons utilisables ({errors} erreurs) ; par format : {count}")


def listing(text):
    for s in tutorials.catalog():
        if text.lower() in s["file"].lower():
            modes = " ".join(f"{m}{'' if m == 'song' else ':' + str(v['q'])}" for m, v in s["modes"].items())
            print(f"[{s['popularity']}] {s['category'][:8]:8} {s['title'][:38]:38} {modes}\n      {s.get('letters', '')}")


def plan(account, days):
    cfg = json.loads((BASE_DIR / "accounts" / account / "config.json").read_text(encoding="utf-8"))
    anims = {}
    for f in (BASE_DIR / "animations").glob("*/config.json"):
        c = json.loads(f.read_text(encoding="utf-8"))
        anims[c.get("name")] = c
    saved = tutorials.HISTORY.read_text(encoding="utf-8") if tutorials.HISTORY.exists() else None
    rng = random.Random(1)
    try:
        for k in range(days):
            day = date.today() + timedelta(days=k + 1)
            for slot in cfg["schedule_slots"]:
                anim = anims.get(slot.get("target_animation"), {})
                if "tutorial" not in anim.get("inputs", []) or (slot.get("days") and day.strftime("%a").lower() not in slot["days"]):
                    continue
                spec = tutorials.choose(account, anim.get("tutorial"), day, rng)
                if not spec:
                    print(day, slot["id"], "RIEN DE DISPONIBLE")
                    continue
                tutorials.remember(account, spec, day)
                print(f"{day:%a %d/%m} {spec['mode']:6} {spec['theme']:7} {tutorials.texts(spec, rng)['tu_title']}")
    finally:                                                  # simulation : l'historique réel est remis tel quel
        if saved is None:
            tutorials.HISTORY.unlink(missing_ok=True)
        else:
            tutorials.HISTORY.write_text(saved, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--only")
    sub.add_parser("list").add_argument("text", nargs="?", default="")
    p = sub.add_parser("plan")
    p.add_argument("account")
    p.add_argument("days", nargs="?", type=int, default=30)
    a = ap.parse_args()
    if a.cmd == "build":
        build(a.only)
    elif a.cmd == "list":
        listing(a.text)
    else:
        plan(a.account, a.days)


if __name__ == "__main__":
    main()
