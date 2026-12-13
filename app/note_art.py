"""
note_art.py — Bibliothèque des concepts "note art" : choix automatique du concept du jour, saison, historique, stock.

Un concept = un fichier data/note_art/concepts/<id>.json (format : data/note_art/README.md). Choix (choose_concept) :
  1. filtres : bon format (short / long), "enabled", pas "published" (déjà publié à la main), dans sa saison ;
  2. jamais deux fois le même sur un compte (puis, stock épuisé, reprise des plus anciens après `repeat_days`) ;
  3. les concepts de saison passent avant les autres dans `season_share` des cas (ils périment) ;
  4. on évite les mécaniques des dernières vidéos, puis tirage pondéré par data/note_art/settings.json
     ("mechanic_weights" : à régler d'après les statistiques) et par la "priority" du concept (1 à 3).
Réglages par animation (config.json) : "note_art": {"format": "short", "season_share": 0.75, "repeat_days": 180}.
"""
import json
import random
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "note_art"
CONCEPTS_DIR = DATA_DIR / "concepts"
SETTINGS = DATA_DIR / "settings.json"
HISTORY = BASE_DIR / "data" / "note_art_history.json"        # état du VPS (gitignoré)
LOW_STOCK = {"short": 14, "long": 4}                        # en dessous (~1 à 2 semaines) : avertissement dans le journal
MAX_FAILURES = 2


def _read(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load_concepts():
    out = []
    for path in sorted(CONCEPTS_DIR.glob("*.json")):
        try:
            out.append(dict(json.loads(path.read_text(encoding="utf-8")), id=path.stem))
        except ValueError as e:
            print(f"[NOTE ART] Concept illisible ignoré : {path.name} ({e})")   # un fichier cassé n'arrête pas la chaîne
    return out


def get_concept(cid):
    return next((c for c in load_concepts() if c["id"] == cid), None)


def in_season(concept, day=None):
    """"season": ["12-01", "12-25"] (mois-jour, peut passer le Nouvel An) ; absent = toute l'année.
    "until": "2027-01-15" = jamais après cette date (concept lié à une année précise)."""
    if concept.get("until") and (day or date.today()).isoformat() > concept["until"]:
        return False
    if not concept.get("season"):
        return True
    start, end = concept["season"]
    now = (day or date.today()).strftime("%m-%d")
    return start <= now <= end if start <= end else (now >= start or now <= end)


def history(account):
    return _read(HISTORY, {}).get(account, [])


def _save(account, items):
    hist = _read(HISTORY, {})
    hist[account] = items[-1000:]
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(hist, indent=1, ensure_ascii=False), encoding="utf-8")


def remember(account, concept, day=None):
    _save(account, history(account) + [{"id": concept["id"], "mechanic": concept["mechanic"],
                                        "date": day or date.today().isoformat()}])


def forget(account, cid):
    """Vidéo non publiée (rendu échoué, créneau sauté, job repris avec un autre concept) : le concept redevient disponible."""
    items = history(account)
    for i in range(len(items) - 1, -1, -1):
        if items[i]["id"] == cid:
            del items[i]
            _save(account, items)
            return


def concept_of(job):
    return (((job or {}).get("match") or {}).get("resources") or {}).get("note_art_concept")


def release(account, cid, failed=False):
    """Comme forget ; failed = le rendu a échoué : après MAX_FAILURES échecs, le concept n'est plus choisi (à corriger)."""
    if not cid:
        return
    forget(account, cid)
    if failed:
        hist = _read(HISTORY, {})
        fails = hist.setdefault("_failed", {})
        fails[cid] = fails.get(cid, 0) + 1
        HISTORY.write_text(json.dumps(hist, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"  -> [NOTE ART] Rendu échoué pour « {cid} » ({fails[cid]}/{MAX_FAILURES} avant mise à l'écart)")


def available(account, fmt, day=None, repeat_days=180):
    """-> (jamais publiés, déjà publiés il y a plus de repeat_days), dans leur saison au jour donné."""
    day = day or date.today()
    last = {h["id"]: h["date"] for h in history(account)}
    limit = (day - timedelta(days=repeat_days)).isoformat()
    failed = _read(HISTORY, {}).get("_failed", {})
    fresh, old = [], []
    for c in load_concepts():
        if c.get("format", "short") != fmt or not c.get("enabled", True) or c.get("published") or not in_season(c, day):
            continue
        if failed.get(c["id"], 0) >= MAX_FAILURES:
            continue
        if c["id"] not in last:
            fresh.append(c)
        elif last[c["id"]] < limit:
            old.append(c)
    return fresh, old


def choose_concept(account, settings=None, day=None, rng=None):
    """Retourne un concept, ou None si la bibliothèque est épuisée pour ce format."""
    settings, rng = settings or {}, rng or random
    day = datetime.strptime(day, "%Y-%m-%d").date() if isinstance(day, str) else (day or date.today())
    fresh, old = available(account, settings.get("format", "short"), day, int(settings.get("repeat_days", 180)))
    pool = fresh or old
    if not pool:
        return None
    seasonal, others = [c for c in pool if c.get("season")], [c for c in pool if not c.get("season")]
    if seasonal and others:
        pool = seasonal if rng.random() < float(settings.get("season_share", 0.75)) else others
    recent = [h["mechanic"] for h in history(account)[-3:]]
    for k in (3, 2, 1):                                      # variété : pas la mécanique des dernières vidéos
        varied = [c for c in pool if c["mechanic"] not in recent[-k:]]
        if varied:
            pool = varied
            break
    weights = _read(SETTINGS, {}).get("mechanic_weights", {})
    return rng.choices(pool, [max(0.01, float(weights.get(c["mechanic"], 1)) * int(c.get("priority", 1))) for c in pool])[0]


def stock(account, fmt, per_day, day=None):
    """-> (concepts inédits utilisables aujourd'hui, jours d'autonomie au rythme per_day)"""
    fresh, _ = available(account, fmt, day)
    return len(fresh), len(fresh) / per_day if per_day else 0.0


def placeholders(concept):
    """Repères des textes de config.json : {na_title} {na_topic} {na_description} {na_question} {na_music} {na_tag1..3} {na_kw1..8}"""
    sys.path.insert(0, str(BASE_DIR / "engines" / "piano"))
    from noteart_music import TUNES
    tunes = concept["music"] if isinstance(concept["music"], list) else [concept["music"]]
    # le titre sans emojis (1re ligne de la description) ; un emoji au milieu du titre servait de séparation
    parts = [p.strip() for p in re.split(r"[^\x20-\x7e→’é]+", concept["title"]) if p.strip()]
    topic = "".join(p if not k else (" " if re.match(r"(on|in) |\(", p) else " - ") + p for k, p in enumerate(parts))
    out = {"na_title": concept["title"], "na_topic": topic,
           "na_description": concept["description"], "na_question": concept["question"],
           "na_music": ", ".join(dict.fromkeys(TUNES[t]["name"] for t in tunes))}
    tags, words = concept.get("hashtags", []), concept.get("tags", [])
    for i in range(3):
        out[f"na_tag{i + 1}"] = tags[i].lstrip("#") if i < len(tags) else ""
    for i in range(8):
        out[f"na_kw{i + 1}"] = words[i] if i < len(words) else ""
    return out


def pick_for_job(account, anim_config, match_data, day=None, concept_id=None, keep=True):
    """
    Choisit (ou impose) le concept d'une vidéo et le pose dans match_data["resources"]["note_art_concept"].
    Retourne les repères de texte, ou None si aucun concept n'est disponible.
    """
    settings = anim_config.get("note_art", {})
    concept = get_concept(concept_id) if concept_id else choose_concept(account, settings, day)
    if not concept:
        return None
    if keep:
        remember(account, concept, day)
        left, _ = stock(account, settings.get("format", "short"), 1)
        print(f"  -> Concept note art : {concept['id']} ({concept['mechanic']}) ; {left} inédit(s) restant(s) pour ce format")
        if left <= LOW_STOCK.get(settings.get("format", "short"), 14):
            print(f"  -> [NOTE ART] ⚠ Stock bas ({settings.get('format', 'short')}) : ajoute des concepts dans data/note_art/concepts/")
    match_data["resources"]["note_art_concept"] = concept["id"]
    return placeholders(concept)
