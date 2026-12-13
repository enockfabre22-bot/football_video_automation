"""
tutorials.py — Tutoriels faciles (style "tutorial" du moteur piano) : choix automatique de la chanson, du format
et du décor, historique par compte, titres / descriptions / tags.

Catalogue : data/tutorials/songs.json, construit sur le PC par `python scripts/tutorials.py build` à partir de la
bibliothèque MIDI (chaque chanson est arrangée et notée pour chaque format ; corrections à la main dans
data/tutorials/overrides.json). Le choix d'une vidéo est posé dans match["resources"]["tutorial"] :
  {"mode", "theme", "songs": [{"file", "title", "artist", "start"}]}   (lu par engines/piano/tutorial_prepare.py)

Réglages par animation (config.json) : "tutorial": {"modes": {"code": 3, "hands": 3, "levels": 2, "guess": 2},
  "repeat_days": 365, "song_gap_days": 12, "season_share": 0.6}.
"""
import json
import random
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

from midi_library import CREDITS, LIBRARY_DIR

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "tutorials"
SONGS = DATA_DIR / "songs.json"
HISTORY = BASE_DIR / "data" / "tutorial_history.json"        # état du VPS (gitignoré)
POPULARITY = {3: 8.0, 2: 1.5, 1: 0.4}
MAX_FAILURES = 2
MEDLEY_SIZE = 5
THEMES = {                                                    # décors possibles par catégorie (tutorial_themes.py)
    "pop": ("aurora", "sunset", "city", "ocean", "space", "gold"), "film": ("space", "gold", "forest", "ocean", "sunset"),
    "anime": ("forest", "sunset", "aurora", "ocean"), "game": ("space", "forest", "city", "aurora"),
    "tv": ("city", "gold", "space", "aurora"), "classical": ("gold", "aurora", "forest", "ocean"),
    "modern_piano": ("ocean", "aurora", "sunset", "forest"), "holiday": ("winter",),
}
GROUPS = {                                                    # medleys : nom dans le titre, catégories
    "pop": ("Pop Songs", ("pop",)), "screen": ("Movie & TV Songs", ("film", "tv", "anime", "game")),
    "classical": ("Classical Songs", ("classical",)), "holiday": ("Christmas Songs", ("holiday",)),
}
SCREEN = ("film", "tv", "anime", "game")


def _read(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def catalog():
    return [s for s in _read(SONGS, {}).get("songs", []) if (LIBRARY_DIR / s["file"]).exists()]


def in_season(song, day):
    """Chansons de Noël du 15 novembre au 26 décembre (ou "season": ["12-27", "01-02"] dans overrides.json)."""
    season = song.get("season") or (["11-15", "12-26"] if song["category"] == "holiday" else None)
    if not season:
        return True
    now, (a, b) = day.strftime("%m-%d"), season
    return a <= now <= b if a <= b else now >= a or now <= b


# --------------------------------------------------------------------------- #
# Historique
# --------------------------------------------------------------------------- #
def history(account):
    return _read(HISTORY, {}).get(account, [])


def _write(hist):
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(hist, indent=1, ensure_ascii=False), encoding="utf-8")


def key_of(spec):
    return f"{spec['mode']}:" + "|".join(s["id"] for s in spec["songs"])


def remember(account, spec, day=None):
    hist = _read(HISTORY, {})
    hist[account] = (hist.get(account, []) + [{"key": key_of(spec), "mode": spec["mode"], "theme": spec.get("theme", ""),
                                               "songs": [s["id"] for s in spec["songs"]], "date": str(day or date.today())[:10]}])[-1000:]
    _write(hist)


def spec_of(job):
    return (((job or {}).get("match") or {}).get("resources") or {}).get("tutorial")


def release(account, spec, failed=False):
    """Vidéo non publiée : la chanson redevient disponible. failed = rendu échoué (écartée après 2 échecs)."""
    if not spec:
        return
    hist, key = _read(HISTORY, {}), key_of(spec)
    items = hist.get(account, [])
    for i in range(len(items) - 1, -1, -1):
        if items[i]["key"] == key:
            del items[i]
            break
    if failed:
        fails = hist.setdefault("_failed", {})
        fails[key] = fails.get(key, 0) + 1
        print(f"  -> [TUTORIEL] Rendu échoué pour « {key} » ({fails[key]}/{MAX_FAILURES} avant mise à l'écart)")
    _write(hist)


# --------------------------------------------------------------------------- #
# Choix
# --------------------------------------------------------------------------- #
def _song_spec(s):
    # à l'écran, une musique de film est signée du film (« Titanic ») plutôt que de l'interprète
    out = {"id": s["file"], "file": str(LIBRARY_DIR / s["file"]), "title": s["title"], "artist": _place(s) or s["artist"]}
    out.update({k: s[k] for k in ("start", "double") if k in s})
    return out


def _weight(s):
    return POPULARITY.get(s.get("popularity", 2), 1.0) * float(s.get("weight", 1))


def _draw(rng, pool, k=1):
    pool, out = list(pool), []
    while pool and len(out) < k:
        s = rng.choices(pool, [_weight(x) for x in pool])[0]
        pool.remove(s)
        out.append(s)
    return out


def choose(account, settings=None, day=None, rng=None, mode=None, song=None):
    """Retourne le choix complet d'une vidéo (dict), ou None si plus rien ne convient."""
    settings, rng = settings or {}, rng or random
    day = datetime.strptime(day, "%Y-%m-%d").date() if isinstance(day, str) else (day or date.today())
    modes = dict(settings.get("modes") or {"song": 1})
    songs = [s for s in catalog() if in_season(s, day)]
    if song:
        songs = [s for s in songs if song.lower() in s["file"].lower()]
    past = history(account)
    failed = _read(HISTORY, {}).get("_failed", {})
    limit = (day - timedelta(days=int(settings.get("repeat_days", 365)))).isoformat()
    near = (day - timedelta(days=int(settings.get("song_gap_days", 12)))).isoformat()
    done = {h["key"] for h in past if h["date"] > limit}
    recent = {f for h in past if h["date"] > near and h["mode"] != "medley" for f in h["songs"]} if not song else set()
    last_modes = [h["mode"] for h in past if h["mode"] in modes][-2:]

    options = {}
    for m in [mode] if mode else modes:
        if m == "medley":
            used = {f for h in past if h["mode"] == "medley" for f in h["songs"][:]} if not song else set()
            for g, (_, cats) in GROUPS.items():
                pool = [s for s in songs if s["category"] in cats and s.get("popularity", 2) >= 3 - (g == "holiday")
                        and "song" in s["modes"] and s["modes"]["song"].get("compact")]
                fresh = [s for s in pool if s["file"] not in used]
                if len(fresh) >= MEDLEY_SIZE:
                    options.setdefault("medley", {})[g] = fresh
            continue
        pool = [s for s in songs if m in s["modes"] and f"{m}:{s['file']}" not in done and s["file"] not in recent
                and failed.get(f"{m}:{s['file']}", 0) < MAX_FAILURES]
        if pool:
            options[m] = pool
    if not options:
        return None

    names = [m for m in options if len(options) == 1 or m not in last_modes[-1:]] or list(options)      # pas deux fois le même format de suite
    m = rng.choices(names, [float(modes.get(n, 1)) for n in names])[0]
    share = float(settings.get("season_share", 0.6))
    if m == "medley":
        groups = list(options[m])
        g = "holiday" if "holiday" in groups and rng.random() < share else rng.choice([x for x in groups if x != "holiday"] or groups)
        picked = _draw(rng, options[m][g], MEDLEY_SIZE)
        spec = {"mode": m, "group": g, "label": GROUPS[g][0], "songs": [_song_spec(s) for s in picked]}
    else:
        pool = options[m]
        season = [s for s in pool if s["category"] == "holiday"]
        rest = [s for s in pool if s["category"] != "holiday"]
        if season and rest:
            pool = season if rng.random() < share else rest
        picked = _draw(rng, pool)
        spec = {"mode": m, "songs": [_song_spec(picked[0])]}
    themes = picked[0].get("themes") or THEMES.get(picked[0]["category"], ("aurora",))
    seen = [h.get("theme") for h in past[-3:]]
    spec["theme"] = rng.choice([t for t in themes if t not in seen] or list(themes))
    return spec


def stock(account, settings, day=None):
    """Nombre de vidéos inédites possibles par format."""
    day = day or date.today()
    done = {h["key"] for h in history(account)}
    songs = [s for s in catalog() if in_season(s, day)]
    return {m: sum(m in s["modes"] and f"{m}:{s['file']}" not in done for s in songs)
            for m in settings.get("modes", {}) if m != "medley"}


# --------------------------------------------------------------------------- #
# Textes (référencement : l'expression cherchée d'abord, « Easy Piano Tutorial » toujours présent)
# --------------------------------------------------------------------------- #
def _plain(text):
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))       # « Für » -> « Fur »


def _tag(text):
    return "".join(ch for ch in _plain(text).title() if ch.isalnum() and ch.isascii())


def _short(title):
    name = title.split(" (")[0].strip()
    words = name.split()
    if len(words) > 1 and sum(w[0].islower() for w in words) > len(words) / 2:      # « She's like the wind »
        name = " ".join(w[0].upper() + w[1:] for w in words)
    return name


def _place(s):
    """Film, série ou jeu dont vient la musique : « My Heart Will Go On (Titanic) » -> « Titanic »."""
    return s["title"][len(s["title"].split(" (")[0]):].strip(" ()") if s.get("category") in SCREEN and "(" in s["title"] else ""


def _first_artist(artist):
    return artist.split(",")[0].split(" ft.")[0].strip()


def texts(spec, rng=None):
    """Repères de config.json : {tu_title} {tu_description} {tu_tag1..4} {tu_kw1..12}"""
    rng = rng or random
    by_id = {s["file"]: s for s in catalog()}
    entries = [by_id.get(s["id"], s) for s in spec["songs"]]
    s, mode = entries[0], spec["mode"]
    info = (s.get("modes") or {}).get(mode, {})
    name, artist, cat = _short(s["title"]), _first_artist(s["artist"]), s.get("category", "pop")
    place = _place(s)
    full = f"{name} ({place})" if place else f"{name} - {artist}" if artist and artist != "Traditional" else name
    label = full if len(full) <= 34 else name                    # « Hello » seul ne dit pas de quelle chanson il s'agit
    letters = s.get("letters", "")
    white = info.get("black", 1) == 0
    notes_line = f"🎼 Right hand notes: {letters}\n\n" if letters else ""
    kw = [f"{name} piano", f"{name} easy piano", f"{name} piano tutorial", f"how to play {name} on piano", f"{name} piano notes",
          f"{place or artist} piano"] + ([f"{_plain(name)} easy piano"] if _plain(name) != name else [])
    tags = [_tag(name), "pianotutorial", "easypiano", _tag(place or artist)]

    if mode == "song":
        title = f"{full} | EASY Piano Tutorial" + (" (Only White Keys)" if white else " (Slow + Note Names)")
        desc = (f"Learn to play {full} on piano: easy piano tutorial for beginners, slow, with the note names on every key.\n\n"
                + ("✅ Only white keys, no black key in the whole song.\n" if white else "")
                + "🟢 One note at a time for the right hand, 🔵 simple chords for the left hand.\n"
                "💡 Too fast? Set the playback speed to 0.75x and follow the lights.\n\n" + notes_line
                + "💬 Which song should be next? Tell me in the comments!")
    elif mode == "medley":
        group = GROUPS[spec["group"]][0]
        ranked = sorted(entries, key=lambda e: (-e.get("popularity", 2), not _place(e), len(_place(e) or _short(e["title"]))))
        two = ", ".join(_place(e) or _short(e["title"]).split(" - ")[0] for e in ranked[:2])      # les plus connues
        title = f"{len(entries)} EASY {group} on Piano for Beginners 🎹 {two} & More"
        listing = "\n".join(f"• {_short(e['title'])}" + (f" - {_first_artist(e['artist'])}" if e["artist"] != "Traditional" else "") for e in entries)
        desc = (f"{len(entries)} easy piano songs everyone knows, slow and with the note names on every key. Perfect for beginners!\n\n"
                f"[[CHAPTERS]]\n\n🎹 In this video:\n{listing}\n\n💬 Which one is your favorite? Which song should be in the next video?")
        kw = [f"easy {group.lower()} on piano", "easy piano songs", "easy piano songs for beginners", "beginner piano songs",
              "piano songs everyone knows"] + [f"{_short(e['title'])} piano" for e in entries]
        tags = ["easypianosongs", "pianotutorial", "easypiano", _tag(group)]
    elif mode == "code":
        n = info.get("keys", 0)
        title = rng.choice([f"{label} with ONLY {n} KEYS 🎹 Easy Piano Tutorial", f"{label} EASY Piano Tutorial (Only {n} Keys) 🎹"])
        desc = (f"Play {full} on piano with only {n} keys and one finger! Follow the numbers: easy piano tutorial for beginners.\n\n" + notes_line
                + "💬 Did it work? Which song do you want next?")
    elif mode == "hands":
        title = rng.choice([f"{label} | TOO EASY Piano Tutorial 🎹 You Can Play This", f"{label} EASY Piano Tutorial 🎹 Impress Everyone"])
        desc = (f"{full}: easy piano tutorial with both hands. It sounds hard, but it is easy: follow the lights!\n\n" + notes_line
                + "💬 Which song should be next?")
    elif mode == "levels":
        title = rng.choice([f"{label} EASY to PRO 🎹 Which Level Can You Play?", f"{label} Piano Tutorial: EASY vs PRO 😳"])
        desc = (f"{full} on piano in 3 levels: one finger, two hands, pro. Which level can you play?\n\n" + notes_line
                + "💬 Comment 1, 2 or 3!")
        kw.insert(3, f"{name} easy to hard piano")
    else:
        kind = {"pop": "Song", "film": "Movie Song", "holiday": "Christmas Song", "classical": "Classical Song", "game": "Game Song",
                "tv": "TV Song", "anime": "Anime Song"}.get(cat, "Song")
        title = rng.choice([f"Guess The {kind} on Piano 🎵 How Many Notes Do You Need?", f"Can You GUESS The {kind}? 🤔 Piano Quiz",
                            f"Guess The {kind} Before The Answer 🎹 Piano Quiz", f"Can You Guess This {kind} in 5 NOTES? 🎹",
                            f"Guess This Famous {kind} 🎵 Only Piano Notes"])
        desc = (f"Guess the {kind.lower()} on piano! The answer is at the end of the video. How many notes did you need?\n\n"
                "💬 Comment your number of notes (no cheating!)")
        kw = [f"guess the {kind.lower()}", "guess the song", "guess the song piano", "piano quiz", "music quiz", "guess the song challenge"]
        tags = ["guessthesong", "pianoquiz", "musicquiz", "piano"]
    credits = sorted({c for e in entries for k, c in CREDITS.items() if k in (e.get("source") or "")})
    if credits:
        desc += "\n\n" + "\n".join(credits)
    out = {"tu_title": title if len(title) <= 95 else title.split(" (Only")[0].split(" (Slow")[0][:95], "tu_description": desc}
    for i in range(4):
        out[f"tu_tag{i + 1}"] = tags[i] if i < len(tags) else ""
    for i in range(12):
        out[f"tu_kw{i + 1}"] = kw[i] if i < len(kw) else ""
    return out


def pick_for_job(account, anim_config, match_data, day=None, keep=True, mode=None, song=None):
    """Choisit la vidéo, la pose dans match_data["resources"]["tutorial"] et retourne les repères de texte (ou None)."""
    settings = anim_config.get("tutorial", {})
    spec = choose(account, settings, day, mode=mode, song=song)
    if not spec:
        return None
    if keep:
        remember(account, spec, day)
    match_data["resources"]["tutorial"] = spec
    print(f"  -> Tutoriel : {spec['mode']} — {' + '.join(_short(s['title']) for s in spec['songs'])} (décor {spec['theme']})")
    return texts(spec)
