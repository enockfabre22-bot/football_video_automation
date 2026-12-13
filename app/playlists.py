"""
playlists.py — Jeux musicaux "playlist" (tiktok_ItPiano) : choix automatique du concept, saison, historique, textes.

  data/playlists/hooks.json            passages connus : identifiant -> fichier MIDI, début exact du refrain, nom affiché...
  data/playlists/concepts/<id>.json    un jeu = un titre, une fin, une liste de passages (format : data/playlists/README.md)

Choix (choose) : jamais deux fois le même concept (puis les plus anciens après `repeat_days`) ; en saison, les concepts
de saison passent devant dans `season_share` des cas ; on évite les types ("kind") des dernières vidéos et les concepts qui
reprennent les mêmes chansons ; puis tirage pondéré par "priority" (1 à 3) et par data/playlists/settings.json.
Réglages par animation (config.json) : "playlist": {"season_share": 0.7, "repeat_days": 150}.
"""
import json
import random
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "playlists"
CONCEPTS_DIR = DATA_DIR / "concepts"
HISTORY = BASE_DIR / "data" / "playlist_history.json"        # état du VPS (gitignoré)
LOW_STOCK = 14                                               # ~2 semaines : avertissement dans le journal
MAX_FAILURES = 2


def _read(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def hooks():
    return _read(DATA_DIR / "hooks.json", {})


def load_concepts():
    out = []
    for path in sorted(CONCEPTS_DIR.glob("*.json")):
        try:
            out.append(dict(json.loads(path.read_text(encoding="utf-8")), id=path.stem))
        except ValueError as e:
            print(f"[PLAYLIST] Concept illisible ignoré : {path.name} ({e})")
    return out


def get_concept(cid):
    return next((c for c in load_concepts() if c["id"] == cid), None)


def songs_of(concept):
    """Chansons complètes d'un concept : chaque entrée ("hook" ou {"hook", "label", "name", "sec"...}) complétée par hooks.json."""
    base, out = hooks(), []
    for s in concept["songs"]:
        s = {"hook": s} if isinstance(s, str) else dict(s)
        h = dict(base[s["hook"]]) if "hook" in s else {}
        if concept.get("show") == "by" and h:
            h["name"] = h["by"]
        if "sec" in concept:                                 # passage plus court (jeu de vitesse) ou plus long pour tous
            h["sec"] = concept["sec"]
        if "reveal" in concept:
            h["reveal"] = concept["reveal"]
        out.append({**h, **s})
    return out


def keys_of(concept):
    return [s if isinstance(s, str) else s.get("hook", s.get("file")) for s in concept["songs"]]


def in_season(concept, day):
    """"season": ["11-20", "12-25"] (mois-jour, peut passer le Nouvel An) ; "until": "2027-01-10" = plus jamais après."""
    if concept.get("until") and day.isoformat() > concept["until"]:
        return False
    if not concept.get("season"):
        return True
    (a, b), now = concept["season"], day.strftime("%m-%d")
    return a <= now <= b if a <= b else now >= a or now <= b


# --------------------------------------------------------------------------- #
# Historique
# --------------------------------------------------------------------------- #
def history(account):
    return _read(HISTORY, {}).get(account, [])


def _write(hist):
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(hist, indent=1, ensure_ascii=False), encoding="utf-8")


def remember(account, concept, day=None):
    hist = _read(HISTORY, {})
    hist[account] = (hist.get(account, []) + [{"id": concept["id"], "kind": concept["kind"], "date": str(day or date.today())[:10]}])[-1000:]
    _write(hist)


def concept_of(job):
    return (((job or {}).get("match") or {}).get("resources") or {}).get("playlist_concept")


def release(account, cid, failed=False):
    """Vidéo non publiée : le concept redevient disponible. failed = rendu échoué (écarté après MAX_FAILURES échecs)."""
    if not cid:
        return
    hist = _read(HISTORY, {})
    items = hist.get(account, [])
    for i in range(len(items) - 1, -1, -1):
        if items[i]["id"] == cid:
            del items[i]
            break
    if failed:
        fails = hist.setdefault("_failed", {})
        fails[cid] = fails.get(cid, 0) + 1
        print(f"  -> [PLAYLIST] Rendu échoué pour « {cid} » ({fails[cid]}/{MAX_FAILURES} avant mise à l'écart)")
    _write(hist)


# --------------------------------------------------------------------------- #
# Choix
# --------------------------------------------------------------------------- #
def available(account, day, repeat_days=150):
    """-> (jamais publiés, publiés il y a plus de repeat_days), dans leur saison."""
    last = {h["id"]: h["date"] for h in history(account)}
    limit = (day - timedelta(days=repeat_days)).isoformat()
    failed = _read(HISTORY, {}).get("_failed", {})
    fresh, old = [], []
    for c in load_concepts():
        if not c.get("enabled", True) or c.get("published") or not in_season(c, day) or failed.get(c["id"], 0) >= MAX_FAILURES:
            continue
        if c.get("after") and c["after"] not in last:        # 2e partie : seulement après la 1re
            continue
        if c["id"] not in last:
            fresh.append(c)
        elif last[c["id"]] < limit:
            old.append(c)
    return fresh, old


def choose(account, settings=None, day=None, rng=None):
    """Retourne un concept, ou None si la bibliothèque est épuisée."""
    settings, rng = settings or {}, rng or random
    day = datetime.strptime(day, "%Y-%m-%d").date() if isinstance(day, str) else (day or date.today())
    fresh, old = available(account, day, int(settings.get("repeat_days", 150)))
    pool = fresh or old
    if not pool:
        return None
    seasonal, others = [c for c in pool if c.get("season")], [c for c in pool if not c.get("season")]
    if seasonal and others:
        pool = seasonal if rng.random() < float(settings.get("season_share", 0.7)) else others
    past, by_id = history(account), {c["id"]: c for c in load_concepts()}
    for k in (3, 2, 1):                                      # variété : pas le type des dernières vidéos
        kinds = {h["kind"] for h in past[-k:]}
        varied = [c for c in pool if c["kind"] not in kinds]
        if varied:
            pool = varied
            break
    recent = Counter(s for h in past[-3:] if h["id"] in by_id for s in keys_of(by_id[h["id"]]))
    weights = _read(DATA_DIR / "settings.json", {}).get("kind_weights", {})

    def weight(c):
        keys = keys_of(c)
        same = sum(min(recent[s], 2) for s in keys) / len(keys)                     # part de chansons déjà entendues ces jours-ci
        return max(0.01, float(weights.get(c["kind"], 1)) * int(c.get("priority", 1)) * max(0.03, 1 - 1.6 * same))
    return rng.choices(pool, [weight(c) for c in pool])[0]


def placeholders(concept):
    """Repères de config.json : {pl_title} {pl_caption} {pl_tag1..3}"""
    out = {"pl_title": " ".join(concept["title"]), "pl_caption": concept["caption"]}
    tags = concept.get("hashtags", [])
    for i in range(3):
        out[f"pl_tag{i + 1}"] = tags[i].lstrip("#") if i < len(tags) else ""
    return out


def pick_for_job(account, anim_config, match_data, day=None, concept_id=None, keep=True):
    """Choisit (ou impose) le concept, le pose dans match_data["resources"]["playlist_concept"], retourne les repères de texte."""
    settings = anim_config.get("playlist", {})
    concept = get_concept(concept_id) if concept_id else choose(account, settings, day)
    if not concept:
        return None
    if keep:
        remember(account, concept, day)
        left = len(available(account, date.today())[0])
        print(f"  -> Concept playlist : {concept['id']} ({concept['kind']}) ; {left} inédit(s) restant(s)")
        if left <= LOW_STOCK:
            print("  -> [PLAYLIST] ⚠ Stock bas : ajoute des concepts dans data/playlists/concepts/")
    match_data["resources"]["playlist_concept"] = concept["id"]
    return placeholders(concept)
