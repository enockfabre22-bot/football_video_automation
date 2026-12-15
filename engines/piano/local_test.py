"""
local_test.py — Teste le moteur piano en local, SANS Docker ni publication
(Windows avec w64devkit/raylib, ou Linux avec raylib installé).

Usage (depuis la racine du projet) :
    python engines/piano/local_test.py [--midi "assets/library/pop/Adele - Skyfall.mid"]
        [--format portrait|landscape] [--max-seconds 58] [--excerpt auto|full] [--names artist_title]
    python engines/piano/local_test.py --concept xmas_tree [--frames 0,300,900]   # style note art
    python engines/piano/local_test.py --mode code|hands|levels|guess|song|medley --song "Last Christmas"   # tutoriels

Résultat : output/tests/piano_<horodatage>/ (vidéo finale, miniature, fichiers intermédiaires).
"""
import argparse
import json
import os
import random
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
ENGINE = Path(__file__).resolve().parent
RUNTIME = BASE_DIR / "sandbox" / "profiles" / "raylib_box2d" / "runtime"
RAYLIB_SRC = Path(os.environ.get("RAYLIB_DIR", "C:/raylib/raylib/src"))


def run(cmd, **kw):
    print("  $", " ".join(str(c) for c in cmd)[:220])
    res = subprocess.run([str(c) for c in cmd], **kw)
    if res.returncode != 0:
        sys.exit(f"Échec (code {res.returncode})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--midi")
    ap.add_argument("--bg")
    ap.add_argument("--format", default="portrait")
    ap.add_argument("--max-seconds", default="58")
    ap.add_argument("--excerpt", default="auto")
    ap.add_argument("--names", default=None)
    ap.add_argument("--style", default="falling")
    ap.add_argument("--scale", type=float, default=1.0, help="2 = rendu 4K d'une vidéo 1920x1080")
    ap.add_argument("--lead", default=None, help="secondes avant la 1re note (défaut : selon le style)")
    ap.add_argument("--concept", help="style note art : id d'un concept de data/note_art/concepts/")
    ap.add_argument("--mode", default="song", help="style tutorial : song|medley|code|hands|levels|guess (medley : --midi a;b;c)")
    ap.add_argument("--song", help="style tutorial : choix comme en production (partie du nom, ou \"\" = tirage)")
    ap.add_argument("--theme", help="style tutorial : décor (engines/piano/tutorial_themes.py)")
    ap.add_argument("--look", help="style pure : mono|duo|liquid|paper ; style hands3d : blanc|couleur")
    ap.add_argument("--framing", help="style pure : close|wide")
    ap.add_argument("--color", help="style pure : numéro de couleur du look")
    ap.add_argument("--start", help="style tutorial : début du passage dans le MIDI (s)")
    ap.add_argument("--frames", help="aperçu rapide : numéros d'images à exporter en PNG (ex. 0,300,900)")
    a = ap.parse_args()

    portrait = a.format == "portrait"
    midis = [Path(m) for m in a.midi.split(";")] if a.midi else []
    midi = midis[0] if midis else random.choice(list((BASE_DIR / "assets" / "library").rglob("*.mid")))
    bg_dir = BASE_DIR / "assets" / ("jpg_portrait" if portrait else "jpg")
    bg = Path(a.bg) if a.bg else random.choice(list(bg_dir.glob("*.jpg")))
    names = a.names or "artist_title"          # bibliothèque : "Artiste - Titre"

    job_id = f"piano_{datetime.now():%Y%m%d_%H%M%S}"
    work = BASE_DIR / "output" / "tests" / job_id
    work.mkdir(parents=True)
    job = {
        "job_id": job_id,
        "metadata": {"song_title": midi.stem},
        "resources": {"midi_file": str(midi.resolve()), "bg_image": str(bg.resolve())},
        "work_dir": str(work),
        "output_video": str(work / "video.mp4"),
    }
    if len(midis) > 1:
        job["resources"]["tutorial"] = {"songs": [{"file": str(m.resolve())} for m in midis]}
    if a.song is not None:
        sys.path.insert(0, str(BASE_DIR / "app"))
        import tutorials
        spec = tutorials.choose("test", {"modes": {a.mode: 1}}, mode=a.mode, song=a.song or None)
        if not spec:
            sys.exit("Chanson introuvable ou inadaptée à ce format (python scripts/tutorials.py list)")
        texts = tutorials.texts(spec)
        a.style, job["resources"]["tutorial"] = "tutorial", spec
        job["metadata"].update(title=texts["tu_title"], description=texts["tu_description"])
        print(f"TITRE : {texts['tu_title']}\n{texts['tu_description']}\nCLÉS : {texts}")
    job_file = work / "job.json"
    job_file.write_text(json.dumps(job, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"MIDI : {midi.name}\nFond : {bg.name}\nDossier : {work}")

    py = sys.executable
    if a.style == "tutorial":
        run([py, ENGINE / "tutorial_prepare.py", job_file, "--mode", a.mode]
            + (["--start", a.start] if a.start else []) + (["--theme", a.theme] if a.theme else []))
    elif a.style == "hands":
        run([py, ENGINE / "hands_prepare.py", job_file, "--max-seconds", a.max_seconds, "--excerpt", "full" if a.excerpt == "full" else "chorus"]
            + (["--start", a.start] if a.start else []) + (["--theme", a.theme] if a.theme else []))
    elif a.style == "hands3d":
        run([py, ENGINE / "hands3d_prepare.py", job_file, "--max-seconds", a.max_seconds, "--excerpt", "full" if a.excerpt == "full" else "chorus"]
            + (["--start", a.start] if a.start else []) + (["--look", a.look] if a.look else []))
    elif a.style == "pure":
        run([py, ENGINE / "pure_prepare.py", job_file, "--max-seconds", a.max_seconds] + (["--start", a.start] if a.start else [])
            + (["--look", a.look] if a.look else []) + (["--framing", a.framing] if a.framing else [])
            + (["--color", a.color] if a.color else []))
    elif a.style == "playlist":
        run([py, ENGINE / "playlist_prepare.py", job_file, "--concept", a.concept])
    elif a.concept:
        run([py, ENGINE / "noteart_prepare.py", job_file, "--concept", a.concept])
    else:
        run([py, ENGINE / "prepare.py", job_file, "--format", a.format, "--max-seconds", a.max_seconds,
             "--excerpt", a.excerpt, "--names", names, "--style", a.style]
            + (["--lead", a.lead] if a.lead else []))

    exe = work / ("anim.exe" if os.name == "nt" else "anim")
    libs = ["-lraylib", "-lopengl32", "-lgdi32", "-lwinmm"] if os.name == "nt" else \
           ["-lraylib", "-lGL", "-lm", "-lpthread", "-ldl", "-lrt", "-lX11"]
    run(["g++", "-O2", "-std=c++17", f"-I{RUNTIME}", f"-I{RAYLIB_SRC}", RUNTIME / "anim_runtime.cpp",
         *sorted((ENGINE / "scene").glob("*.cpp")), "-o", exe, f"-L{RAYLIB_SRC}"] + libs)

    video = json.loads((work / "piano" / "video.json").read_text(encoding="utf-8"))
    out_dir = work / "sandbox_out"
    out_dir.mkdir()
    cfg = {
        "mode": "preview" if a.frames else "final", "render_width": int(video["width"] * a.scale), "render_height": int(video["height"] * a.scale),
        "logical_width": video["width"], "logical_height": video["height"], "fps": video["fps"],
        "duration": video["duration_s"], "seed": 42, "crf": 18,
        "out_dir": out_dir.as_posix(), "sounds_dir": "",
    }
    if a.frames:
        cfg["capture_frames"] = a.frames
    (work / "sandbox_job.txt").write_text("".join(f"{k}={v}\n" for k, v in cfg.items()), encoding="utf-8")
    env = dict(os.environ, PIANO_DIR=(work / "piano").as_posix())
    run([exe, work / "sandbox_job.txt"], env=env)
    if a.frames:
        print(f"\n[OK] Images : {out_dir}")
        return
    shutil.copy2(out_dir / "video.mp4", work / "video.mp4")

    run([py, ENGINE / "finalize.py", job_file, "--thumbnail"])
    metrics = json.loads((out_dir / "metrics.json").read_text(encoding="utf-8"))
    print(f"\n[OK] Vidéo : {work / 'video.mp4'}  (rendu {metrics['render_seconds']:.0f} s pour "
          f"{metrics['frames']} images)")


if __name__ == "__main__":
    main()
