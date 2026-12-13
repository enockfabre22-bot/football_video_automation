"""
hands_catalog.py — Chansons que les mains dessinées (style "hands") jouent proprement -> data/hands/songs.json.

Usage (sur le PC) :
  python scripts/hands_catalog.py build [--only "Love Story"] [--workers 3]   # après un import de MIDI : --only, puis commit
  python scripts/hands_catalog.py list [full|chorus] [--rejected]

Pour chaque chanson de la bibliothèque (notoriété >= 2) et chaque version (full = chanson complète, chorus = version
courte sur le refrain), les mains jouent tout le passage et on mesure : notes retirées, mains superposées, doigts
croisés, nombre de touches à l'écran. Seules les versions dans "modes" sont tirées par les animations
("library": {"playable": "full"}, voir app/midi_library.py).
"""
import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(BASE_DIR / "app"), str(BASE_DIR / "engines" / "piano")]
import midi_library  # noqa: E402

OUT = BASE_DIR / "data" / "hands" / "songs.json"
MODES = {"full": 240.0, "chorus": 45.0}          # durée maximale : la même que "--max-seconds" des animations
MIN_SECONDS = {"full": 62.0, "chorus": 24.0}
LIMITS = {"removed": 0.03, "overlap": 0.012, "crossed": 0.004, "speed": 130.0, "keys": 46.0}


def measure(entry):
    import numpy as np
    import hands_prepare as hp
    import piano_midi
    out = {}
    try:
        song = piano_midi.load_song(str(midi_library.LIBRARY_DIR / entry["file"]))
    except Exception as e:
        return entry["file"], {"error": str(e)[:120]}
    for mode, seconds in MODES.items():
        try:
            src, s0, s1, total = hp.select(song, seconds, mode)
            off = hp.LEAD - s0
            for n in src:
                n.start, n.end = n.start + off, n.end + off
            duration = round(max(n.end for n in src) + 1.7, 3)
            notes, anim, rep, error = hp.perform(src, duration, 60)
            w, _ = hp.camera(notes, anim, len(anim), 60)
            both = len({n.hand for n in notes}) == 2
            m = {"duration": round(duration, 1), "notes": len(notes), "removed": round(1 - len(src) / max(total, 1), 4),
                 "overlap": round(rep["images_mains_superposees"] / len(anim), 4), "crossed": round(rep["images_doigts_croises"] / len(anim), 4),
                 "speed": rep["vitesse_max"], "keys": round(float(hp.W / np.median(w)), 1), "both": both}
            if error:
                m["error"] = error
        except Exception as e:
            m = {"error": f"{type(e).__name__}: {e}"[:120]}
        out[mode] = m
    return entry["file"], out


def problems(mode, m):
    if "error" in m:
        return [m["error"]]
    bad = [f"{k} {m[k]}" for k, limit in LIMITS.items() if m[k] > limit]
    if m["duration"] < MIN_SECONDS[mode]:
        bad.append(f"trop court ({m['duration']} s)")
    if not m["both"]:
        bad.append("une seule main")
    return bad


def load():
    try:
        return json.loads(OUT.read_text(encoding="utf-8"))["songs"]
    except (OSError, ValueError, KeyError):
        return {}


def save(songs):
    for e in songs.values():
        e["modes"] = [k for k in MODES if k in e["measures"] and not problems(k, e["measures"][k])]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"songs": dict(sorted(songs.items()))}, indent=1, ensure_ascii=False), encoding="utf-8")


def build(a):
    entries = [e for e in midi_library.load_catalog()["songs"] if e.get("enabled", True) and e.get("popularity", 2) >= 2]
    songs = {f: s for f, s in load().items() if f in {e["file"] for e in entries}}
    todo = [e for e in entries if not a.only or a.only.lower() in e["file"].lower()]
    if a.resume:
        todo = [e for e in todo if e["file"] not in songs]
    with ProcessPoolExecutor(a.workers) as pool:
        jobs = [pool.submit(measure, e) for e in todo]
        for i, j in enumerate(as_completed(jobs), 1):
            f, m = j.result()
            songs[f] = {"measures": m if "error" not in m else {k: m for k in MODES}}
            if i % 20 == 0 or i == len(jobs):
                save(songs)
                print(f"{i}/{len(jobs)}", flush=True)
    save(songs)
    for mode in MODES:
        print(f"{mode} : {sum(mode in s['modes'] for s in songs.values())} chansons sur {len(songs)}")


def show(a):
    for f, s in load().items():
        m = s["measures"][a.mode]
        bad = problems(a.mode, m)
        if bool(bad) == a.rejected:
            print(f"{f}  {m.get('duration', 0)} s, {m.get('keys', 0)} touches" + (f"  -> {', '.join(bad)}" if bad else ""))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--only")
    b.add_argument("--resume", action="store_true", help="seulement les chansons pas encore mesurées")
    b.add_argument("--workers", type=int, default=3)
    l = sub.add_parser("list")
    l.add_argument("mode", nargs="?", choices=list(MODES), default="full")
    l.add_argument("--rejected", action="store_true")
    args = ap.parse_args()
    build(args) if args.cmd == "build" else show(args)
