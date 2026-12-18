"""
timelines.py — Courses historiques (animation fb_timeline) : sujets, textes, mise à jour des chiffres, choix automatique.

  data/football_timelines/facts.json      les faits vérifiés (scripts/timelines.py build, sur le PC)
  data/football_timelines/subjects.json   les sujets retenus : identifiant, type, concurrents, priorité
  data/football_timelines/custom/*.json   sujets écrits à la main (déjà complets, ex. tous les Clásicos)

Types (kind) : duel_clubs, duel_nations (tous les matchs entre les deux), goals_clubs (buts en championnat, saison par
saison), world_cup, titles (palmarès), duel_players, stars (3 à 5 joueurs), teams_players (« Messi + Ronaldo contre... »).

Choix (pick_for_job) : un sujet jamais publié sur le compte (puis les plus anciens après `repeat_days`), pas le type ni les
vedettes des dernières vidéos ; si les deux équipes se rencontrent dans les 2 jours (data/matches_api.json), leur duel passe
en premier. Les chiffres sont remis à jour (refresh) ; un sujet dont les données ne sont plus sûres est laissé de côté.
"""
import json
import random
import re
import zlib
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import football_data
import timeline_facts as F

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "football_timelines"
FACTS_FILE, SUBJECTS_FILE = DATA_DIR / "facts.json", DATA_DIR / "subjects.json"
CUSTOM_DIR = DATA_DIR / "custom"
HISTORY = BASE_DIR / "data" / "timeline_history.json"        # état du VPS (gitignoré)
FIXTURES = BASE_DIR / "data" / "matches_api.json"
MAX_FAILURES, LOW_STOCK = 2, 15
MAX_SHOWN = 78                                               # cartes montrées une par une (le reste : bloc de départ)

DERBIES = {
    frozenset(("real madrid", "barcelona")): "El Clásico", frozenset(("manchester united", "manchester city")): "Manchester Derby",
    frozenset(("ac milan", "inter")): "Milan Derby", frozenset(("arsenal", "tottenham")): "North London Derby",
    frozenset(("liverpool", "everton")): "Merseyside Derby", frozenset(("real madrid", "atletico madrid")): "Madrid Derby",
    frozenset(("bayern munchen", "borussia dortmund")): "Der Klassiker", frozenset(("paris saint germain", "marseille")): "Le Classique",
    frozenset(("juventus", "inter")): "Derby d'Italia", frozenset(("as roma", "lazio")): "Rome Derby",
    frozenset(("juventus", "torino")): "Turin Derby", frozenset(("sevilla", "real betis")): "Seville Derby",
    frozenset(("borussia dortmund", "fc schalke 04")): "Revierderby", frozenset(("newcastle", "sunderland")): "Tyne-Wear Derby",
    frozenset(("athletic club", "real sociedad")): "Basque Derby", frozenset(("hamburger sv", "werder bremen")): "Nordderby",
    frozenset(("argentina", "brazil")): "Superclásico of the Americas", frozenset(("england", "scotland")): "The oldest rivalry",
    frozenset(("belgium", "netherlands")): "Low Countries Derby",
    frozenset(("argentina", "uruguay")): "Clásico del Río de la Plata", frozenset(("portugal", "spain")): "Iberian Derby",
}
LEAGUE_NAME = {"england": "English league", "spain": "LaLiga", "italy": "Serie A", "germany": "Bundesliga", "france": "Ligue 1"}
LEAGUE_TAG = {"england": "PremierLeague", "spain": "LaLiga", "italy": "SerieA", "germany": "Bundesliga", "france": "Ligue1"}
ACCENTS = ["#3B4CCA", "#7B2FF7", "#0E9F8E", "#C2185B", "#E8590C", "#1A8CFF", "#2E7D32", "#B8860B"]
PLAYER_COLORS = [("#2F8BFF", "#FFFFFF", "#4FA3FF"), ("#FF3B4E", "#FFD166", "#FF5A6A"), ("#FFC22E", "#7A3E00", "#FFD15C"),
                 ("#2ED47A", "#0B5D3B", "#5BE89A"), ("#A15CFF", "#FFFFFF", "#B985FF")]


def _read(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def facts():
    return _read(FACTS_FILE, {})


def subjects():
    out = [dict(s) for s in _read(SUBJECTS_FILE, {}).get("subjects", []) if s.get("enabled", True)]
    for f in sorted(CUSTOM_DIR.glob("*.json")):
        d = _read(f, None)
        if d:
            out.insert(0, {"id": f.stem, "kind": d.get("kind", "duel_clubs"), "lanes": [x["team"] for x in d["lanes"]], "priority": d.get("priority", 3),
                           "custom": f"data/football_timelines/custom/{f.name}", "until": d.get("until"),
                           "enabled": d.get("enabled", True)})
    return [s for s in out if s.get("enabled", True)]


def get_subject(sid):
    return next((s for s in subjects() if s["id"] == sid), None)


# --------------------------------------------------------------------------- #
# Outils
# --------------------------------------------------------------------------- #
def totals(events, n, start=None):
    t = [0] * n
    for e in events:
        if e["lane"] >= 0 and (start is None or e["year"] < start):
            t[e["lane"]] += e.get("value", 1)
    return t


def leaders(events, n):
    """Leader net après chaque événement (-1 = égalité)."""
    t, out = [0] * n, []
    for e in events:
        if e["lane"] >= 0:
            t[e["lane"]] += e.get("value", 1)
        m = max(t)
        out.append(t.index(m) if t.count(m) == 1 else -1)
    return out


def drama(events, n):
    """Suspense : moment du dernier changement de leader (0 à 1), nombre de changements, écart final relatif."""
    cur, changes, last = -1, 0, 0.0
    for i, l in enumerate(leaders(events, n)):
        if l >= 0 and l != cur:
            if cur >= 0:
                changes, last = changes + 1, (i + 1) / len(events)
            cur = l
    t = sorted(totals(events, n), reverse=True)
    gap = (t[0] - t[1]) / max(1, t[0])
    return {"changes": changes, "last": round(last, 3), "gap": round(gap, 4),
            "score": round(1.2 * last + 1.0 * max(0, 1 - gap * 5) + 0.12 * min(5, changes), 3)}


def start_year(events, limit=MAX_SHOWN):
    """Première année montrée en détail : le plus possible, sans dépasser `limit` cartes."""
    if len(events) <= limit:
        return events[0]["year"]
    years = sorted({e["year"] for e in events})
    return next(y for y in years if sum(e["year"] >= y for e in events) <= limit)


def _num(v):
    return f"{v:,}"


def _pick(options, sid):
    return options[zlib.crc32(sid.encode()) % len(options)]


def _span(events, start):
    """Libellé du bloc de départ « 1902 - 1999 » ('' si tout est montré)."""
    first = events[0]["year"]
    if start <= first:
        return ""
    last = max(e["year"] for e in events if e["year"] < start)
    return f"{first} - {last}" if last > first else str(first)


def _month(day):
    return datetime.strptime(day, "%Y-%m-%d").strftime("%b %Y").upper()


def _names(keys):
    return [football_data.team_info(k)["name"] for k in keys]


SHORTER = {"manchester united": "Man United", "manchester city": "Man City", "paris saint germain": "PSG",
           "borussia monchengladbach": "Gladbach", "borussia dortmund": "Dortmund"}


def _lanes(keys):
    """Couloirs d'équipes ; à 3 et plus, nom court (il est écrit sur le ruban)."""
    tiny = {"manchester united": "Man Utd", "manchester city": "Man City", "paris saint germain": "PSG", "atletico madrid": "Atlético",
            "bayern munchen": "Bayern", "athletic club": "Athletic"}
    return [{"team": k, **({"name": tiny[k]} if len(keys) > 2 and k in tiny else {})} for k in keys]


def _versus(keys):
    """« Man United vs Man City » : noms raccourcis seulement si la ligne de titre est trop longue."""
    txt = " vs ".join(_names(keys))
    return txt if len(txt) <= 31 else " vs ".join(SHORTER.get(k, n) for k, n in zip(keys, _names(keys)))


def _finish(s, d):
    """Champs communs : contrôle des totaux, couleur, identifiants."""
    n = len(d["lanes"])
    d.update({"id": s["id"], "kind": s["kind"], "accent": s.get("accent") or _pick(ACCENTS, s["id"])})
    d.setdefault("start", start_year(d["events"]))
    d.setdefault("block_label", _span(d["events"], d["start"]))
    d["expect"] = {"wins": totals(d["events"], n), "events": len(d["events"])}
    return d


def _lead_texts(names, tot, single=False, done=False, unit=""):
    """Phrase finale : qui est devant, et de combien."""
    best = max(tot)
    if tot.count(best) > 1:
        return f"Dead level: {_num(best)} each!" if len(tot) == 2 else f"Level at the top: {_num(best)} each!"
    i, second = tot.index(best), sorted(tot)[-2]
    gap = _num(best - second)
    verb = ("wins" if single else "win") if done else ("leads" if single else "lead")
    if len(tot) > 2:
        line = f"{names[i]} {'is' if single else 'are'} on top with {_num(best)}"
        return line if len(line) <= 34 else f"{names[i]} on top: {_num(best)}"
    return f"{names[i]} {verb} by {gap}{unit}"


# --------------------------------------------------------------------------- #
# Construction : faits -> course complète (événements + textes à l'écran + titre, description, mots-clés)
# --------------------------------------------------------------------------- #
CUPS = {"FIFA World Cup": "World Cup", "UEFA Euro": "Euro", "Copa América": "Copa América", "African Cup of Nations": "AFCON",
        "UEFA Nations League": "Nations League", "Confederations Cup": "Confed Cup", "Gold Cup": "Gold Cup"}


def build_duel(s, fa):
    """Tous les matchs entre deux équipes (clubs : championnat ; sélections : matchs officiels et amicaux)."""
    nations = s["kind"] == "duel_nations"
    a, b = s["lanes"]
    ms = fa["nations" if nations else "clubs"][f"{a}|{b}"]
    ev = []
    for d, lane, score, comp, *_ in ms:
        cup, note = CUPS.get(comp) if lane >= 0 else None, ""
        if cup:
            note = f"{cup} {d[:4]}"
        hi, lo = (int(x) for x in score.split("-"))
        if not note and lane >= 0 and hi - lo >= 4:
            note = f"{hi}-{lo}!"
        ev.append({"year": int(d[:4]), "lane": lane, "score": score, "big": bool(cup in ("World Cup", "Euro", "Copa América", "AFCON")),
                   "note": note.upper(), "date": d})
    names, tot = _names((a, b)), totals(ev, 2)
    derby = DERBIES.get(frozenset((a, b)))
    draws = len(ev) - sum(tot)
    league = None if nations else F.CLUBS[a][0]
    what = "match" if nations else {"england": "league match"}.get(league, f"{LEAGUE_NAME[league]} match")
    tie = tot[0] == tot[1]
    d = {"lanes": [{"team": a}, {"team": b}], "events": ev,
         "title1": _versus(s["lanes"]), "title2": f"Every {what} ever",
         "chip": f"{ev[0]['year']} - {ev[-1]['year']} · {len(ev)} matches",
         "win_line": _lead_texts(names, tot), "last_label": "The latest",
         "cta": "Who breaks the tie?" if tie else _pick(["Who wins the next one?", "Who wins the next match?"], s["id"])}
    tags = [football_data.team_info(k)["tag"] for k in (a, b)]
    hook = _pick(["Who Is Really Ahead?", "Who Has Won More?", "Year by Year", "The Full Story"], s["id"] + "h")
    scope = "Match" if nations else ("League Match" if league == "england" else f"{LEAGUE_NAME[league]} Match")
    d["meta"] = {"title": f"{names[0]} vs {names[1]}: Every {scope} Ever | {hook} {'🤯' if tie else '👀'}",
                 "topic": f"{names[0]} vs {names[1]}: every {what} in history, from {ev[0]['year']} to {ev[-1]['year']}.",
                 "facts": f"{len(ev)} matches · {names[0]} {tot[0]} wins · {names[1]} {tot[1]} wins · {draws} draws"
                          + (" (matches decided on penalties count as draws)" if nations else ""),
                 "question": f"Who wins the next {derby or (names[0] + ' vs ' + names[1])}? 👇",
                 "tags": tags + [re.sub(r"[^0-9A-Za-z]", "", football_data.hashtag(derby or ""))] if derby else tags,
                 "kw": [f"{names[0]} vs {names[1]}", f"{names[1]} vs {names[0]}", f"{names[0]} vs {names[1]} history",
                        f"{names[0]} vs {names[1]} head to head", f"{names[0]} vs {names[1]} all matches"]
                       + ([derby] if derby else []) + names + ([] if nations else [LEAGUE_NAME[league]])}
    d["source"] = "martj42/international_results (public domain)" if nations else "engsoccerdata + football-data.co.uk"
    return _finish(s, d)


def build_goals_clubs(s, fa):
    """Buts (ou victoires) en championnat, saison par saison : 2 à 4 clubs du même pays."""
    metric = s.get("metric", "goals")
    col, league = (0 if metric == "goals" else 1), F.CLUBS[s["lanes"][0]][0]
    since = s.get("since", 0)
    data = {k: {int(y): v[col] for y, v in fa["club_seasons"][k].items() if int(y) >= since} for k in s["lanes"]}
    ev = _by_year(data, s["lanes"])
    names, tot, n = _names(s["lanes"]), totals(ev, len(s["lanes"])), len(s["lanes"])
    what = "goal" if metric == "goals" else "win"
    comp = "Premier League" if league == "england" and since >= 1993 else {"england": "top-flight"}.get(league, LEAGUE_NAME[league])
    first = ev[0]["year"] - 1
    era = f"since {first}" if since else "in history"
    d = {"lanes": _lanes(s["lanes"]), "events": ev,
         "title1": _versus(s["lanes"]) if n == 2 else f"{comp} {what}s", "title2": f"Every {comp} {what}" if n == 2 else f"Every season {era}",
         "chip": f"{first} - {_month(fa['as_of'])}", "win_line": _lead_texts(names, tot, unit=f" {what}s"),
         "cta": "Comment your club", "last_label": "Now", "start": start_year(ev, MAX_SHOWN)}
    d["meta"] = {"title": (f"{names[0]} vs {names[1]}: Every {comp} {what.title()} Ever | Who Has More? 🤯" if n == 2 else
                           f"{' vs '.join(names)}: Most {comp} {what.title()}s {'Since ' + str(first) if since else 'Ever'} 🤯"),
                 "topic": f"{' vs '.join(names)}: every {comp} {what} {era}, season by season.",
                 "facts": " · ".join(f"{a} {_num(t)}" for a, t in zip(names, tot)) + f" (league matches only, up to {_month(fa['as_of']).title()})",
                 "question": "Who will be ahead in 5 years? 👇",
                 "tags": [football_data.team_info(k)["tag"] for k in s["lanes"][:3]] + [LEAGUE_TAG[league]],
                 "kw": [" vs ".join(names[:2]), f"most {comp} {what}s", f"{comp} history", f"{comp} stats"] + names}
    d["source"] = "engsoccerdata + football-data.co.uk"
    return _finish(s, d)


def _leader_first(cards, n):
    """Dans une même année, le leader du moment passe d'abord : tout dépassement affiché est donc un vrai dépassement."""
    t, out = [0] * n, []
    for y in sorted({c["year"] for c in cards}):
        group = [c for c in cards if c["year"] == y]
        for lane in sorted({c["lane"] for c in group}, key=lambda i: (-t[i], i)):
            mine = [c for c in group if c["lane"] == lane]
            out += mine
            t[lane] += sum(c["value"] for c in mine)
    return out


def _by_year(data, order):
    """{concurrent: {année: valeur}} -> événements."""
    ev = _leader_first([{"year": y, "lane": order.index(k), "score": _num(v), "value": v, "big": False, "note": ""}
                        for k in order for y, v in data[k].items() if v], len(order))
    _mark_records(ev)
    return ev


def _mark_records(ev):
    """Annonce la meilleure année de la course (carte dorée)."""
    if len(ev) > 6:
        best = max(ev, key=lambda e: e["value"])
        if best["value"] >= 4:
            best["big"] = True


def build_world_cup(s, fa):
    """Coupe du monde : buts ou victoires par sélection, ou buts par joueur, édition par édition."""
    metric = s["metric"]
    if metric == "scorers":
        players = [fa["players"][q] for q in s["lanes"]]
        data = {q: {int(y): g for y, g in fa["world_cup"]["scorers"][q].items()} for q in s["lanes"]}
        names = [p["short"] for p in players]
        lanes = [{"player": q, "name": n} for q, n in zip(s["lanes"], names)]
    else:
        names = _names(s["lanes"])
        data = {k: {int(y): v[0 if metric == "goals" else 1] for y, v in fa["world_cup"]["nations"][k].items()} for k in s["lanes"]}
        lanes = _lanes(s["lanes"])
    ev = _by_year(data, s["lanes"])
    n, tot = len(lanes), totals(ev, len(lanes))
    what = "goal" if metric != "wins" else "win"
    last = max(e["year"] for e in ev)
    d = {"lanes": lanes, "events": ev, "title1": f"World Cup {what}s", "chip": f"World Cup {ev[0]['year']} - {fa['world_cup']['last']}",
         "title2": f"{names[0]} vs {names[1]}" if n == 2 else ("The top scorers ever" if metric == "scorers" else f"Most {what}s in history"),
         "win_line": _lead_texts(names, tot, single=metric == "scorers", unit=f" {what}s" if n == 2 else ""),
         "lead_verb": "takes the lead" if metric == "scorers" else "take the lead", "last_label": str(last),
         "cta": "Who is next?" if metric == "scorers" else "Comment your country"}
    tags = ["WorldCup"] + ([re.sub(r"[^0-9A-Za-z]", "", football_data.hashtag(x)) for x in names[:3]] if metric == "scorers"
                           else [football_data.team_info(k)["tag"] for k in s["lanes"][:3]])
    d["meta"] = {"title": f"{names[0]} vs {names[1]}: Every World Cup {what.title()} Ever 🏆" if n == 2 else
                          (f"{names[0]} vs {names[1]} vs {names[2]}: World Cup Goals, Year by Year 🏆" if metric == "scorers"
                           else f"Most World Cup {what.title()}s Ever by Country (1930 - {fa['world_cup']['last']}) 🏆"),
                 "topic": f"World Cup {what}s, tournament by tournament: {', '.join(names)}.",
                 "facts": " · ".join(f"{a} {t}" for a, t in zip(names, tot)) + (" (penalty shoot-outs count as draws)" if metric == "wins" else ""),
                 "question": "Who will be on top after the next World Cup? 👇", "tags": tags,
                 "kw": ["world cup goals" if what == "goal" else "world cup wins", "world cup history", "world cup top scorers"
                        if metric == "scorers" else "most world cup wins", "world cup stats"] + names}
    d["source"] = "martj42/international_results (public domain)"
    return _finish(s, d)


def build_titles(s, fa):
    """Palmarès : un trophée par carte."""
    t = fa["titles"][s["titles"]]
    ev = [{"year": y, "lane": s["lanes"].index(k), "score": t["card"], "value": 1, "big": False, "note": ""}
          for y, k in t["events"] if k in s["lanes"]]
    names, n = _names(s["lanes"]), len(s["lanes"])
    tot = totals(ev, n)
    two = n == 2
    d = {"lanes": _lanes(s["lanes"]), "events": ev, "title1": _versus(s["lanes"]) if two else t["title1"],
         "title2": t["two"] if two else t["title2"], "chip": f"{t['from']} - {t['to']}", "win_line": _lead_texts(names, tot),
         "last_label": "The latest", "cta": t.get("cta", "Comment your club")}
    d["meta"] = {"title": (f"{names[0]} vs {names[1]}: {t['yt_two']}" if two else t["yt"]) + " 🏆",
                 "topic": f"{' vs '.join(names) if two else ', '.join(names)}: {t['topic']}",
                 "facts": " · ".join(f"{a} {x}" for a, x in zip(names, tot)), "question": "Who wins the next one? 👇",
                 "tags": t["tags"] + [football_data.team_info(k)["tag"] for k in s["lanes"][:2]], "kw": t["kw"] + names}
    d["source"] = "Wikipedia"
    return _finish(s, d)


METRIC = {"career": ("career goals", "Every Career Goal", "club + country"), "club": ("club goals", "Every Club Goal", "clubs only"),
          "nation": ("international goals", "Every International Goal", "country only")}


@lru_cache(maxsize=None)
def _club_key(name):
    return football_data.resolve_key(CLUB_ALIASES.get(name, name))


def _player_cards(p, metric, axis, merge=False):
    """[(année ou âge, valeur, image)] d'un joueur."""
    out = []
    for part in ("club", "nation"):
        if metric in ("career", part):
            for y, g, team in p[part] or []:
                key = _club_key(team) if part == "club" else p.get("team")
                out.append([y - p["birth"] if axis == "age" else y, g, f"team:{key}" if key else None, 0 if part == "club" else 1])
    if merge:
        acc = {}
        for x, g, _, _ in out:
            acc[x] = acc.get(x, 0) + g
        return [(x, g, None, 0) for x, g in acc.items()]
    return out


CLUB_ALIASES = {
    "Bayern Munich": "bayern munchen", "Internazionale": "inter", "Inter Milan": "inter", "Milan": "ac milan", "Roma": "as roma",
    "Monaco": "monaco", "AS Monaco": "monaco", "Atlético Madrid": "atletico madrid", "Paris Saint-Germain": "paris saint germain",
    "Manchester City": "manchester city", "Manchester United": "manchester united", "Sporting CP": "sporting cp", "Ajax": "Ajax",
    "PSV Eindhoven": "PSV", "PSV": "PSV", "Feyenoord": "Feyenoord", "Porto": "Porto", "Benfica": "Benfica", "Celtic": "Celtic FC",
    "Galatasaray": "galatasaray", "Fenerbahçe": "Fenerbahçe", "Inter Miami": "Inter Miami", "Flamengo": "Flamengo",
    "Barcelona": "barcelona", "Tottenham Hotspur": "tottenham", "Athletic Bilbao": "athletic club", "Hamburg": "hamburger sv",
    "West Ham United": "west ham", "Newcastle United": "newcastle", "Leeds United": "leeds", "Schalke 04": "fc schalke 04",
    "Köln": "1 fc koln", "1. FC Köln": "1 fc koln", "VfB Stuttgart": "vfb stuttgart", "Deportivo La Coruña": "deportivo la coruna",
    "Wolverhampton Wanderers": "wolves", "Shakhtar Donetsk": "Shakhtar", "Olympiacos": "Olympiacos", "Olympique Lyonnais": "lyon",
    "Sunderland": "sunderland", "Nottingham Forest": "nottingham forest", "Betis": "real betis", "Real Betis": "real betis",
    "Bolton Wanderers": "Bolton", "Stoke City": "Stoke", "VfL Wolfsburg": "vfl wolfsburg", "TSG Hoffenheim": "1899 hoffenheim",
}


def player_events(groups, fa, metric, axis):
    """groups = [[qid...], ...] (un joueur ou une équipe de joueurs par couloir) -> événements dans l'ordre du temps."""
    multi = any(len(g) > 1 for g in groups)
    merge = multi or len(groups) > 2
    cards = []
    for lane, g in enumerate(groups):
        for q in g:
            for x, v, img, part in _player_cards(fa["players"][q], metric, axis, merge):
                cards.append({"year": x, "lane": lane, "score": _num(v), "value": v, "big": False, "note": "",
                              "img": f"player:{q}" if multi else img, "_p": part})
    cards.sort(key=lambda e: (e["year"], e["_p"]))
    cards = _leader_first(cards, len(groups))
    for e in cards:
        e.pop("_p")
    _mark_records(cards)
    return cards


def best_axis(groups, fa, metric):
    """Années réelles si les carrières se chevauchent, sinon âge ; on garde l'axe qui donne le plus de suspense."""
    births = [fa["players"][q]["birth"] for g in groups for q in g]
    axes = ["age"] + (["year"] if max(births) - min(births) <= 7 else [])
    return max(axes, key=lambda x: (drama(player_events(groups, fa, metric, x), len(groups))["score"] + (0.15 if x == "year" else 0)))


def build_players(s, fa):
    metric, P = s["metric"], fa["players"]
    groups = [g if isinstance(g, list) else [g] for g in s["lanes"]]
    same_age = s.get("same_age")
    axis = "age" if same_age else s.get("axis") or best_axis(groups, fa, metric)
    ev = player_events(groups, fa, metric, axis)
    if same_age:                                             # dernière saison TERMINÉE du plus jeune : comparaison équitable
        done = int(fa["as_of"][:4]) - (0 if fa["as_of"][5:7] >= "07" else 1)
        limit = min(done - P[q]["birth"] for g in groups for q in g)
        ev = _leader_first([dict(e, big=False) for e in ev if e["year"] <= limit], len(groups))
        _mark_records(ev)
    multi = any(len(g) > 1 for g in groups)
    names = []
    for g in groups:
        short = [P[q]["short"] for q in g]
        names.append(" + ".join(short) if len(short) <= 2 else f"{len(short)} legends")
    n, tot = len(groups), totals(ev, len(groups))
    allp = [P[q] for g in groups for q in g]
    active = any(p["active"] for p in allp)
    label, yt, scope = METRIC[metric]
    if axis == "age":
        for e in ev:
            e["axis"] = f"AGE {e['year']}"
    vs = " vs ".join(names)
    d = {"lanes": [{"players": g, "name": nm, **({"flag": P[g[0]].get("team")} if len(g) == 1 and P[g[0]].get("team") else {})}
                   for g, nm in zip(groups, names)], "events": ev, "start": ev[0]["year"],
         "title1": vs if n == 2 else label, "title2": f"Every {label[:-1]}" if n == 2 else (s.get("theme") or "Who is on top?"),
         "chip": (f"{scope} · " if metric == "career" else "") + (f"up to {_month(fa['as_of'])}" if active else f"{sum(tot):,} goals"),
         "win_line": _lead_texts(names, tot, single=not multi, done=not active, unit=" goals"),
         "lead_verb": "take the lead" if multi else "takes the lead", "last_label": "Now" if active else "The last one",
         "cta": "Who is better?" if n == 2 and not multi else "Comment your favourite"}
    if same_age:
        d.update({"chip": f"{scope} · up to age {limit}", "title2": f"Goals at age {limit}", "last_label": f"Age {limit}",
                  "win_line": _lead_texts(names, tot, single=True, unit=" goals"), "cta": "Who ends up higher?"})
    full = [p["name"] for p in allp]
    what = {"career": "Career Goals", "club": "Club Goals", "nation": "International Goals"}[metric]
    by = "Age by Age" if axis == "age" else "Year by Year"
    if multi and len(groups[1]) > 2:
        them = " + ".join(P[q]["short"] for q in groups[1])
        title = f"{names[0]} vs {them}: Who Has More Goals? 🤯"
        if len(title) > 98:
            title = f"{names[0]} vs {len(groups[1])} Legends Combined: {what} 🤯"
        d["title1"], d["title2"] = f"{names[0]} vs {len(groups[1])} legends", them if len(them) <= 40 else f"{label} combined"
    elif n > 2:
        title = f"{vs}: {what}, {by} ⚽"
        d["title2"] = s.get("theme") or f"{names[0]}, {names[1]}... who is on top?"
    else:
        title = f"{vs}: {yt}, {by} {_pick(['🐐', '🤯', '⚽', '👀'], s['id'])}"
    if same_age:
        title = f"{vs}: Who Had More Goals at Age {limit}? {_pick(['🤯', '👀', '🐐'], s['id'])}"
    if len(title) > 98:
        title = title.replace(f", {by}", "")
    note = ("Season 2011/12 is shown as 2012 and international goals count in their calendar year. " if axis == "year" else
            "Goals are compared at the same age. ") + "Senior official goals" + (", friendlies with the national team included" if metric != "club" else "") + "."
    d["meta"] = {"title": title, "topic": f"{vs}: {label} ({scope}), {by.lower()}." + (f" {' · '.join(full)}." if multi else ""),
                 "facts": " · ".join(f"{a} {_num(t)}" for a, t in zip(names, tot))
                          + (f" (up to age {limit})" if same_age else f" (up to {_month(fa['as_of']).title()})" if active else "") + f"\n{note}",
                 "question": "Who is better? Tell us 👇" if n == 2 else "Who is your favourite? 👇",
                 "tags": [re.sub(r"[^0-9A-Za-z]", "", football_data.hashtag(p["short"])) for p in allp[:3]],
                 "kw": [vs, f"{vs} goals", f"{allp[0]['short']} goals", f"{label} comparison"] + full[:6],
                 "credits": [f"{p['name']}: {p['credit']}" for p in allp if p.get("credit")]}
    d["source"] = "Wikipedia career statistics (CC BY-SA)"
    return _finish(s, d)


def _vs_title(names, tail, emoji, limit=98):
    """« A vs B vs C: tail » ; trop long : « A, B, C...: tail »."""
    for k in range(len(names), 1, -1):
        head = " vs ".join(names) if k == len(names) else ", ".join(names[:k]) + "..."
        if len(f"{head}: {tail} {emoji}") <= limit:
            return f"{head}: {tail} {emoji}"
    return f"{tail} {emoji}"


def build_club_scorers(s, fa):
    """Buts pour un même club (toutes compétitions, tableaux de Wikipédia), saison par saison : 3 à 5 joueurs.
    Axe : années réelles si les joueurs sont de la même époque, sinon « saison N au club » (tout le monde part ensemble)."""
    P, club = fa["players"], s["club"]
    rows = {q: [(y, g) for y, g, team in P[q]["club"] or [] if _club_key(team) == club] for q in s["lanes"]}
    if any(not r for r in rows.values()):
        raise ValueError("joueur sans saison au club")
    firsts = [min(y for y, _ in r) for r in rows.values()]
    axis = s.get("axis") or ("year" if s.get("now") or max(firsts) - min(firsts) <= 6 else "season")
    data = {}
    for q, r in rows.items():
        seasons = sorted({y for y, _ in r})
        acc = {}
        for y, g in r:
            x = y if axis == "year" else seasons.index(y) + 1
            acc[x] = acc.get(x, 0) + g
        data[q] = acc
    ev = _by_year(data, s["lanes"])
    if axis == "season":
        for e in ev:
            e["axis"] = f"SEASON {e['year']}"
    names = [P[q]["short"] for q in s["lanes"]]
    tot, cname = totals(ev, len(names)), football_data.team_info(club)["name"]
    active = any(P[q]["active"] for q in s["lanes"])
    by = "Season by Season" if axis == "season" else "Year by Year"
    d = {"lanes": [{"players": [q], "name": P[q]["short"], **({"flag": P[q]["team"]} if P[q].get("team") else {})} for q in s["lanes"]],
         "events": ev, "start": ev[0]["year"], "club": club,
         "title1": f"{SHORTER.get(club, cname)} goals", "title2": "The current squad" if s.get("now") else by.lower().capitalize(),
         "chip": "All competitions" + (f" · up to {_month(fa['as_of'])}" if active else ""),
         "win_line": _lead_texts(names, tot, single=True, done=not active, unit=" goals"),
         "lead_verb": "takes the lead", "last_label": "Now" if active else "The last one",
         "cta": "Who is the best of them?" if not s.get("now") else "Who scores the most this season?"}
    d["meta"] = {"title": _vs_title(names, f"Goals for {cname}, {by}", "⚽"),
                 "topic": f"{' vs '.join(names)}: every goal for {cname}, {by.lower()}.",
                 "facts": " · ".join(f"{a} {_num(t)}" for a, t in zip(names, tot))
                          + f" (all competitions{', up to ' + _month(fa['as_of']).title() if active else ''})"
                          + ("\nSeason 2011/12 is shown as 2012." if axis == "year" else "\nSeason 1 = each player's first season at the club."),
                 "question": f"Who is the best {cname} player of them? 👇",
                 "tags": [football_data.team_info(club)["tag"]] + [re.sub(r"[^0-9A-Za-z]", "", football_data.hashtag(n)) for n in names[:3]],
                 "kw": [f"{cname} top scorers", f"{cname} goals", f"{' vs '.join(names[:2])}", f"{cname} history"] + [P[q]["name"] for q in s["lanes"]],
                 "credits": [f"{P[q]['name']}: {P[q]['credit']}" for q in s["lanes"] if P[q].get("credit")]}
    d["source"] = "Wikipedia career statistics (CC BY-SA)"
    return _finish(s, d)


def build_age_race(s, fa):
    """3 à 5 joueurs, buts en carrière âge par âge (same_age : arrêt au dernier âge complet du plus jeune)."""
    d = build_players(dict(s, axis="age", theme=s.get("theme") or "Age by age"), fa)
    P = fa["players"]
    names = [P[q]["short"] for q in s["lanes"]]
    if s.get("same_age"):
        limit = d["last_label"].split()[-1]
        d["title1"], d["title2"] = "Career goals", f"Who had more at {limit}?"
        d["meta"]["title"] = _vs_title(names, f"Who Had More Goals at Age {limit}?", "🤯")
    else:
        d["title1"], d["title2"] = "Career goals", "Age by age"
        d["meta"]["title"] = _vs_title(names, "Career Goals by Age", "⚽")
    return d


BUILDERS = {"duel_clubs": build_duel, "duel_nations": build_duel, "goals_clubs": build_goals_clubs, "world_cup": build_world_cup,
            "titles": build_titles, "duel_players": build_players, "stars": build_players, "teams_players": build_players,
            "club_scorers": build_club_scorers, "age_race": build_age_race}


def build(s, fa=None):
    """Course complète d'un sujet, prête pour engines/football/timeline_prepare.py."""
    if s.get("custom"):
        return dict(json.loads((BASE_DIR / s["custom"]).read_text(encoding="utf-8")), kind=s["kind"])
    return BUILDERS[s["kind"]](s, fa or facts())


def people(s):
    """Vedettes d'un sujet (équipes et joueurs), pour la variété."""
    return {x for g in s["lanes"] for x in (g if isinstance(g, list) else [g])}


# --------------------------------------------------------------------------- #
# Mise à jour des chiffres le jour du rendu
# --------------------------------------------------------------------------- #
class Stale(Exception):
    """Données qu'on ne peut plus garantir : le sujet est laissé de côté."""


def refresh(s, fa, day=None):
    """Remet à jour, dans `fa`, les faits utilisés par le sujet. Stale si un résultat récent manque sûrement."""
    day = day or date.today()
    today = day.isoformat()
    kind = s["kind"]
    if s.get("until") and today > s["until"]:
        raise Stale(f"données valables jusqu'au {s['until']} : relancer scripts/timelines.py build")
    if s.get("custom") or kind == "world_cup":
        return fa
    if kind == "titles":
        until = fa["titles"][s["titles"]]["until"]
        if today > until:
            raise Stale(f"palmarès valable jusqu'au {until} : relancer scripts/timelines.py build")
        return fa
    if kind == "duel_nations":
        a, b = (F.nation_source_name(k, football_data.team_info(k)["name"]) for k in s["lanes"])
        played, pending = F.nation_results()
        if any({h, v} == {a, b} and d < today for d, h, v in pending):
            raise Stale("match joué dont le score n'est pas encore connu")
        new = F.pair_matches(played, a, b)
        old = fa["nations"]["|".join(s["lanes"])]
        if len(new) < len(old):
            raise Stale(f"la source a perdu des matchs ({len(new)} contre {len(old)})")
        fa["nations"]["|".join(s["lanes"])] = new
    elif kind in ("duel_clubs", "goals_clubs"):
        league = F.CLUBS[s["lanes"][0]][0]
        recent = F.recent_league(league)
        limit = (day - timedelta(days=12)).isoformat()
        if day.month in (9, 10, 11, 12, 2, 3, 4, 5) and max(m[0] for m in recent) < limit:
            raise Stale("résultats récents du championnat indisponibles")
        if kind == "duel_clubs":
            key = "|".join(s["lanes"])
            old = [m for m in fa["clubs"][key] if m[0] < f"{F.FD_FIRST}-07-01"]
            fa["clubs"][key] = old + F.club_pair(recent, *s["lanes"])
        else:
            for k in s["lanes"]:
                fa["club_seasons"][k].update({str(y): v for y, v in F.club_seasons(recent, k).items()})
        fa["as_of"] = today
    else:
        for q in people(s):
            p = fa["players"][q]
            if not p["active"]:
                continue
            g = F.player_goals(p["wiki"])
            for part in ("club", "nation"):
                new, old = g[part], p[part]
                if not new:
                    raise Stale(f"{p['name']} : tableau illisible ({'; '.join(g['why'])})")
                if sum(x[1] for x in new) < sum(x[1] for x in old) or sum(x[1] for x in new) > sum(x[1] for x in old) + 90:
                    raise Stale(f"{p['name']} : total douteux")
                p[part] = new
        fa["as_of"] = today
    return fa


# --------------------------------------------------------------------------- #
# Historique
# --------------------------------------------------------------------------- #
def history(account):
    return _read(HISTORY, {}).get(account, [])


def _write(hist):
    HISTORY.write_text(json.dumps(hist, indent=1, ensure_ascii=False), encoding="utf-8")


def remember(account, s, day=None):
    hist = _read(HISTORY, {})
    hist[account] = (hist.get(account, []) + [{"id": s["id"], "kind": s["kind"], "who": sorted(people(s)), "date": str(day or date.today())[:10]}])[-1000:]
    _write(hist)


def subject_of(job):
    tl = (((job or {}).get("match") or {}).get("resources") or {}).get("timeline")
    return tl.get("id") if isinstance(tl, dict) else None


def release(account, sid, failed=False):
    """Vidéo non publiée : le sujet redevient disponible. failed = rendu échoué (écarté après MAX_FAILURES échecs)."""
    if not sid:
        return
    hist = _read(HISTORY, {})
    items = hist.get(account, [])
    for i in range(len(items) - 1, -1, -1):
        if items[i]["id"] == sid:
            del items[i]
            break
    if failed:
        fails = hist.setdefault("_failed", {})
        fails[sid] = fails.get(sid, 0) + 1
        print(f"  -> [TIMELINE] Rendu échoué pour « {sid} » ({fails[sid]}/{MAX_FAILURES} avant mise à l'écart)")
    _write(hist)


# --------------------------------------------------------------------------- #
# Choix
# --------------------------------------------------------------------------- #
def upcoming_pairs(day, days=2):
    """Paires d'équipes qui se rencontrent entre `day` et `day` + days (calendrier de l'API foot)."""
    a, b = day.isoformat(), (day + timedelta(days=days)).isoformat()
    return {frozenset((m["home"], m["away"])) for m in _read(FIXTURES, {}).get("matches", []) if a <= m.get("date", "") <= b}


def available(account, day, repeat_days=240):
    last = {h["id"]: h["date"] for h in history(account)}
    limit = (day - timedelta(days=repeat_days)).isoformat()
    failed = _read(HISTORY, {}).get("_failed", {})
    fresh, old = [], []
    for s in subjects():
        if failed.get(s["id"], 0) >= MAX_FAILURES or (s.get("until") and day.isoformat() > s["until"]):
            continue
        if s["id"] not in last:
            fresh.append(s)
        elif last[s["id"]] < limit:
            old.append(s)
    return fresh, old


def ranked(account, settings=None, day=None, rng=None):
    """Sujets possibles, du meilleur au moins bon (tirage pondéré) ; [] si la bibliothèque est épuisée."""
    settings, rng = settings or {}, rng or random
    day = datetime.strptime(day, "%Y-%m-%d").date() if isinstance(day, str) else (day or date.today())
    weights = settings.get("kind_weights", {})
    ok = lambda s: float(weights.get(s["kind"], 1)) > 0 and len(s["lanes"]) >= int(settings.get("min_lanes", 1))
    fresh, old = (list(filter(ok, x)) for x in available(account, day, int(settings.get("repeat_days", 240))))
    pool = fresh or old
    past, soon = history(account), upcoming_pairs(day)
    playing = set().union(*soon) if soon else set()
    kinds = [h["kind"] for h in past[-2:]]
    who = {x for h in past[-5:] for x in h["who"]}

    def weight(s):
        w = float(weights.get(s["kind"], 1)) * 3.5 ** (int(s.get("priority", 2)) - 1)
        w *= 0.35 + 0.5 * s.get("suspense", {}).get("score", 1.5)           # une fin serrée d'abord
        if frozenset(x for x in people(s)) in soon and s["kind"].startswith("duel_"):
            return w * 400                                   # ils se rencontrent dans les 2 jours : c'est le moment
        if s["kind"] in kinds:
            w *= 0.12
        if who & people(s):
            w *= 0.08
        if playing & people(s):
            w *= 2.5
        return w
    return sorted(pool, key=lambda s: rng.random() ** (1.0 / max(1e-6, weight(s))), reverse=True)


def placeholders(tl):
    """Repères de config.json : {tl_title} {tl_description} {tl_tag1..4} {tl_kw1..12}"""
    m = tl["meta"]
    desc = [m["topic"], "", m["facts"], "", m["question"], "", "🔔 Subscribe for a new football race every day!",
            "", f"Data: {tl['source']}. Real results, no simulation."]
    if m.get("credits"):
        desc += ["", "Photos (Wikimedia Commons):"] + m["credits"]
    out = {"tl_title": m["title"], "tl_description": "\n".join(desc)}
    for i in range(4):
        out[f"tl_tag{i + 1}"] = m["tags"][i] if i < len(m["tags"]) else ""
    for i in range(12):
        out[f"tl_kw{i + 1}"] = m["kw"][i] if i < len(m["kw"]) else ""
    return out


def pick_for_job(account, anim_config, match_data, day=None, subject_id=None, keep=True):
    """Choisit (ou impose) le sujet, met ses chiffres à jour, pose la course complète dans match_data["resources"]["timeline"]."""
    settings = anim_config.get("timeline", {})
    if subject_id:
        s = get_subject(subject_id)
        candidates = [s] if s else []
    else:
        candidates = ranked(account, settings, day)
    for s in candidates[:12]:
        try:
            tl = build(s, refresh(s, facts()))
            d = drama(tl["events"], len(tl["lanes"]))
            if not subject_id and s["kind"] == "teams_players" and d["gap"] > 0.06:
                raise Stale(f"plus assez serré (écart {d['gap']:.0%})")
        except Exception as e:                               # source indisponible, données douteuses : sujet suivant
            print(f"  -> [TIMELINE] Sujet « {s['id']} » laissé de côté : {e}")
            continue
        if keep:
            remember(account, s, day)
            left = len(available(account, date.today())[0])
            print(f"  -> Course historique : {s['id']} ({s['kind']}) ; {left} sujet(s) inédit(s) restant(s)")
            if left <= LOW_STOCK:
                print("  -> [TIMELINE] ⚠ Stock bas : relance scripts/timelines.py build sur le PC")
        match_data["resources"]["timeline"] = tl
        return placeholders(tl)
    return None
