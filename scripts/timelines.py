"""
timelines.py — Bibliothèque des courses historiques (animation fb_timeline). À lancer sur le PC, puis commit + push.

  python scripts/timelines.py players          fiches joueurs : buts vérifiés (Wikipédia) + visage (photo libre de Commons)
  python scripts/timelines.py build            télécharge les faits et choisit les sujets -> facts.json, subjects.json
  python scripts/timelines.py races            refait seulement les sujets du format barres (club_scorers, age_race), sans réseau
  python scripts/timelines.py list [type]      sujets retenus, avec leur suspense
  python scripts/timelines.py check            construit tous les sujets (contrôle des textes et des totaux)
  python scripts/timelines.py show <id>        textes et fin de course d'un sujet
  python scripts/timelines.py plan <compte> [jours] [animation]   simulation des prochaines vidéos (poids de l'animation)

Réglages manuels : data/football_timelines/overrides.json
  "disabled": [identifiants à ne jamais publier]   "priority": {identifiant: 1 à 3}   "players_off": [QID à écarter]
"""
import collections
import io
import itertools
import json
import random
import re
import sys
import time
import urllib.parse
import zlib
from datetime import date, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "app"))
sys.stdout.reconfigure(encoding="utf-8")
import football_data  # noqa: E402
import timeline_facts as F  # noqa: E402
import timelines as T  # noqa: E402

PLAYERS_FILE = T.DATA_DIR / "players.json"                   # fiches joueurs (générées)
EXTRA_FILE = T.DATA_DIR / "players_extra.json"               # joueurs ajoutés à ceux du quiz : nom de page -> notoriété
FACES = BASE_DIR / "assets" / "football_timelines" / "players"
OVERRIDES = T.DATA_DIR / "overrides.json"

# --- clubs : grandes affiches (3 = énorme, 2 = grande, 1 = derby connu) ---------------------------------------
CLUB_DUELS = {
    3: ["real madrid|barcelona", "manchester united|liverpool", "manchester united|manchester city", "arsenal|tottenham",
        "ac milan|inter", "juventus|inter", "real madrid|atletico madrid", "bayern munchen|borussia dortmund",
        "paris saint germain|marseille", "manchester united|arsenal", "liverpool|everton", "arsenal|chelsea", "liverpool|manchester city"],
    2: ["barcelona|atletico madrid", "manchester united|chelsea", "liverpool|chelsea", "liverpool|arsenal", "juventus|ac milan",
        "as roma|lazio", "juventus|napoli", "tottenham|chelsea", "manchester city|arsenal", "manchester city|chelsea",
        "manchester united|tottenham", "inter|napoli", "ac milan|napoli", "sevilla|real betis", "paris saint germain|lyon",
        "manchester city|tottenham", "inter|as roma", "ac milan|as roma", "juventus|as roma", "real madrid|sevilla", "barcelona|valencia",
        "liverpool|tottenham", "real madrid|valencia", "marseille|lyon", "as roma|napoli"],
    1: ["newcastle|sunderland", "manchester united|leeds", "borussia dortmund|fc schalke 04", "hamburger sv|werder bremen",
        "bayern munchen|borussia monchengladbach", "athletic club|real sociedad", "juventus|torino", "paris saint germain|monaco",
        "lille|lens", "real madrid|athletic club", "barcelona|athletic club", "chelsea|west ham", "bayern munchen|bayer leverkusen",
        "manchester united|newcastle", "manchester united|everton", "marseille|monaco", "lyon|monaco", "fiorentina|juventus",
        "atletico madrid|sevilla", "lazio|napoli", "manchester united|aston villa", "arsenal|newcastle", "nantes|rennes"],
}
GOALS_CLUBS = [                                              # (clubs, mesure, depuis, priorité)
    ("real madrid|barcelona", "goals", 0, 3), ("real madrid|barcelona", "wins", 0, 3),
    ("manchester united|liverpool", "goals", 0, 3), ("manchester united|arsenal", "wins", 0, 2), ("liverpool|arsenal", "goals", 0, 2),
    ("ac milan|inter", "goals", 0, 2), ("ac milan|inter", "wins", 0, 2), ("juventus|inter", "goals", 0, 3),
    ("manchester united|liverpool|arsenal|chelsea", "goals", 1993, 3), ("manchester united|liverpool|arsenal|chelsea", "wins", 1993, 3),
    ("manchester united|manchester city", "goals", 1993, 2), ("liverpool|chelsea", "goals", 1993, 2), ("arsenal|chelsea", "wins", 1993, 2),
    ("manchester city|chelsea", "goals", 1993, 1), ("real madrid|barcelona|atletico madrid", "goals", 2000, 2),
    ("juventus|inter|ac milan", "wins", 2000, 3), ("juventus|inter|ac milan|napoli", "goals", 2000, 2),
    ("paris saint germain|lyon|marseille", "goals", 2000, 2), ("marseille|monaco", "goals", 0, 1), ("as roma|lazio", "goals", 0, 2),
    ("tottenham|arsenal", "goals", 0, 2), ("liverpool|everton", "wins", 0, 1), ("bayern munchen|borussia dortmund", "goals", 2000, 1),
    ("borussia monchengladbach|borussia dortmund", "goals", 0, 1), ("werder bremen|hamburger sv", "goals", 0, 1),
    ("chelsea|tottenham", "goals", 0, 1), ("valencia|atletico madrid", "goals", 0, 1),
]
TOP_NATIONS = ["argentina", "brazil", "france", "england", "germany", "spain", "portugal", "italy", "netherlands"]
MID_NATIONS = ["belgium", "croatia", "uruguay", "morocco", "usa", "mexico", "algeria", "senegal", "nigeria", "colombia", "turkey", "egypt",
               "ivory coast", "cameroon", "ghana", "japan", "tunisia", "chile", "sweden", "denmark", "scotland", "poland", "switzerland"]
NATION_DUELS = {"argentina|brazil", "england|scotland", "argentina|uruguay", "belgium|netherlands", "denmark|sweden",
                "portugal|spain", "chile|peru"}              # rivalités gardées même si l'écart est grand


def log(*a):
    print(*a, flush=True)


# --------------------------------------------------------------------------- #
# Joueurs
# --------------------------------------------------------------------------- #
SHORT = {"Cristiano Ronaldo": "Ronaldo", "Ronaldo": "R9", "Vinícius Júnior": "Vini Jr", "Son Heung-min": "Son", "Kevin De Bruyne": "De Bruyne",
         "Robin van Persie": "Van Persie", "Ruud van Nistelrooy": "Van Nistelrooy", "Marco van Basten": "Van Basten",
         "Ángel Di María": "Di María", "Rafael van der Vaart": "Van der Vaart", "Alessandro Del Piero": "Del Piero",
         "Javier Hernández": "Chicharito", "Lamine Yamal": "Yamal", "Lautaro Martínez": "Lautaro", "Gerd Müller": "Gerd Müller",
         "Thomas Müller": "Thomas Müller", "Bruno Fernandes": "Bruno Fernandes", "Luis Suárez": "Suárez", "Hugo Sánchez": "Hugo Sánchez",
         "Bernardo Silva": "Bernardo Silva", "Rafael Leão": "Leão", "Wissam Ben Yedder": "Ben Yedder", "Demba Ba": "Demba Ba",
         "Memphis Depay": "Memphis", "Alfredo Di Stéfano": "Di Stéfano", "David Silva": "David Silva", "Julián Alvarez": "Julián Alvarez",
         "Virgil van Dijk": "Van Dijk", "Hatem Ben Arfa": "Ben Arfa", "Gonçalo Ramos": "Gonçalo Ramos", "Diego Costa": "Diego Costa",
         "Douglas Costa": "Douglas Costa", "Kevin-Prince Boateng": "KP Boateng", "Jérôme Boateng": "J. Boateng", "Nico Williams": "Nico Williams",
         "Gabriel Jesus": "Gabriel Jesus", "Alexis Sánchez": "Alexis Sánchez", "James Rodríguez": "James", "Jonathan David": "Jonathan David",
         "Fernando Torres": "Torres", "Yaya Touré": "Yaya Touré"}


def short_name(name):
    return SHORT.get(name) or name.split()[-1]


def wiki_titles(qids):
    out = {}
    for i in range(0, len(qids), 50):
        part = qids[i:i + 50]
        url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "wbgetentities", "ids": "|".join(part), "props": "sitelinks", "sitefilter": "enwiki", "format": "json"})
        data = json.loads(F.download(url, f"sitelinks_{len(part)}_{part[0]}_{part[-1]}.json", 9999))
        for q, e in data["entities"].items():
            out[q] = e.get("sitelinks", {}).get("enwiki", {}).get("title")
        time.sleep(0.5)
    return out


def face_box(img):
    """Visage le plus sûr (x, y, largeur, hauteur) en pixels ; mediapipe, installé sur le PC."""
    import mediapipe as mp
    import numpy as np
    x = np.array(img.convert("RGB"))
    for model in (1, 0):
        with mp.solutions.face_detection.FaceDetection(model_selection=model, min_detection_confidence=0.3) as fd:
            r = fd.process(x)
        if r.detections:
            b = max(r.detections, key=lambda d: d.score[0]).location_data.relative_bounding_box
            return b.xmin * img.width, b.ymin * img.height, b.width * img.width, b.height * img.height
    return None


def save_face(cut, qid):
    """Visage et épaules, carré transparent 420 x 420."""
    from PIL import Image
    box = face_box(cut)
    if not box or box[3] < 55:
        return False
    cx, cy, s = box[0] + box[2] / 2, box[1] + box[3] / 2, box[3] * 2.05
    out = Image.new("RGBA", (round(s), round(s)), (0, 0, 0, 0))
    out.paste(cut, (round(s / 2 - cx), round(s * 0.52 - cy)))
    FACES.mkdir(parents=True, exist_ok=True)
    out.resize((420, 420), Image.LANCZOS).save(FACES / f"{qid}.webp", quality=90, method=6)
    return True


def commons_photo(claims, qid, Q):
    """Photo libre du joueur (P18) détourée -> (image RGBA, crédit)."""
    for st in claims.get("P18", [])[:2]:
        fname = Q.val(st["mainsnak"])
        info = Q.commons_file_info(fname, 960, False) if fname else {}
        if not info.get("orig") or not Q.FREE_LICENSE.search(info.get("license", "")):
            continue
        img = Q.cutout(Q.shrink(Q.http_bytes(info["orig"] if info.get("size", 0) < 25_000_000 else info["thumb"])))
        time.sleep(2.5)
        if img is not None:
            return img, {"author": info["artist"][:120], "license": info["license"], "url": info["page"]}
    return None, None


def nation_key(name):
    alias = {"United States": "usa", "Republic of Ireland": "ireland", "Türkiye": "turkey", "Turkey": "turkey", "South Korea": "south korea",
             "West Germany": "germany", "Bosnia and Herzegovina": "bosnia herzegovina"}
    return alias.get(name) or football_data.resolve_key(name)


def cmd_players():
    import quiz_build_players as Q
    from PIL import Image
    quiz = json.loads((BASE_DIR / "data" / "quiz" / "players_db.json").read_text(encoding="utf-8"))["players"]
    extra = json.loads(EXTRA_FILE.read_text(encoding="utf-8"))["players"] if EXTRA_FILE.exists() else {}
    off = set(_overrides().get("players_off", []))
    done = json.loads(PLAYERS_FILE.read_text(encoding="utf-8"))["players"] if PLAYERS_FILE.exists() else {}
    titles = wiki_titles(list(quiz))
    todo = [(q, p["name"], titles.get(q), {1: 3, 2: 2, 3: 1, 4: 0}[p["difficulty"]]) for q, p in quiz.items() if p["position"] != "Goalkeeper"]
    pages, wanted = {}, [p for p, fame in extra.items() if fame]
    for i in range(0, len(wanted), 40):
        url = F.WIKI_API + urllib.parse.urlencode({"action": "query", "titles": "|".join(wanted[i:i + 40]), "prop": "pageprops",
                                                   "ppprop": "wikibase_item", "redirects": 1, "format": "json"})
        d = json.loads(F.download(url, f"pageprops_{zlib.crc32(url.encode())}.json", 9999))["query"]
        renamed = {x["from"]: x["to"] for part in ("normalized", "redirects") for x in d.get(part, [])}
        found = {pg["title"]: pg.get("pageprops", {}).get("wikibase_item") for pg in d["pages"].values()}
        for p in wanted[i:i + 40]:
            t = renamed.get(p, p)
            pages[p] = found.get(renamed.get(t, t))
    for page in wanted:
        if not pages.get(page):
            log("✗ page inconnue :", page)
        elif pages[page] not in quiz:
            todo.append((pages[page], re.sub(r"\s*\(.*\)", "", page), page, extra[page]))
    out = {}
    for q, name, page, fame in todo:
        if q in off or not page or fame < 1:
            continue
        cached = (F.CACHE / ("wiki_" + re.sub(r"[^A-Za-z0-9]+", "_", page) + ".json")).exists()
        for attempt in range(4):
            try:
                g = F.player_goals(page, 24 * 5)
                break
            except Exception as e:
                g = None
                if "429" in str(e):
                    log(f"   pause (Wikipédia demande de ralentir) : {name}")
                    time.sleep(60)
                    continue
                log(f"✗ {name} : {e}")
                break
        if not cached:
            time.sleep(3)
        if not g:
            if q in done:
                out[q] = done[q]
            continue
        ent = Q.entities([q])[q]
        born = Q.val(ent["claims"]["P569"][0]["mainsnak"])["time"][1:5]
        starts = [min(x[0] for x in g[part]) - int(born) for part in ("club", "nation") if g[part]]
        if not starts or min(starts) < 14 or min(starts) > 30 and not g["nation"]:
            log(f"✗ {name} : date de naissance douteuse ({born})")
            continue
        if g["club"] and min(x[0] for x in g["club"]) - int(born) > 22:
            g["club"] = None                                 # ex. Pelé : sa page ne détaille que New York (66 buts)
            g["why"].append("clubs : début de carrière absent du tableau")
            if not g["nation"]:
                log(f"✗ {name} : carrière incomplète")
                continue
        credit = (quiz.get(q) or {}).get("credit") or (done.get(q) or {}).get("photo_credit")
        if not (FACES / f"{q}.webp").exists():
            try:
                if q in quiz and quiz[q].get("photo"):
                    im = Image.open(BASE_DIR / "assets" / "quiz" / quiz[q]["photo"]).convert("RGB")
                    a = Image.open(BASE_DIR / "assets" / "quiz" / "players" / f"{q}_alpha.png").convert("L")
                    im.putalpha(a)
                else:
                    im, credit = commons_photo(ent["claims"], q, Q)
                if im is None or not save_face(im, q):
                    log(f"✗ {name} : pas de photo libre exploitable")
                    continue
            except Exception as e:
                log(f"✗ {name} : photo impossible ({e})")
                continue
        last = max([x[0] for part in ("club", "nation") for x in (g[part] or [[0]])])
        teams = [x[2] for x in g["nation"] or []]
        out[q] = {"name": name, "short": short_name(name), "wiki": page, "fame": fame, "birth": int(born),
                  "club": g["club"], "nation": g["nation"], "team": nation_key(teams[-1]) if teams else None,
                  "active": last >= date.today().year and not Q.val((ent["claims"].get("P570") or [{"mainsnak": {}}])[0]["mainsnak"]),
                  "credit": f"{credit['author']}, {credit['license']}, {credit['url']}" if credit else None, "photo_credit": credit}
        log(f"✓ {name:24} {out[q]['short']:16} club {sum(x[1] for x in g['club'] or []):4}  sélection {sum(x[1] for x in g['nation'] or []):4}"
            f"  {'actif' if out[q]['active'] else ''} {'; '.join(g['why'])}")
    _dump(PLAYERS_FILE, {"_doc": "Généré par scripts/timelines.py players : buts vérifiés (somme des saisons = total de Wikipédia).",
                         "as_of": F.today(), "players": out}, "players")
    log(f"{len(out)} joueurs")


# --------------------------------------------------------------------------- #
# Palmarès (Wikipédia), contrôlés avec le total affiché après chaque vainqueur « Liverpool (20) »
# --------------------------------------------------------------------------- #
def _cell(txt):
    txt = re.sub(r"[†‡*§#&]", "", txt).strip()
    m = re.match(r"^(.*?)(?:\s*\((\d+)\))?$", txt)
    return m.group(1).strip(), int(m.group(2)) if m.group(2) else None


def champions(page, names, season_col, win_col, first_table=0, skip_tables=()):
    """[(année, clé)] des équipes de `names` {nom Wikipédia: clé}."""
    ev, count, seen = [], collections.Counter(), set()
    for k, g in enumerate(F.wiki_tables(page, 24 * 5)[0]):
        if k in skip_tables or k < first_table or len(g) < 4 or len(g[0]) <= win_col or not re.match(r"(season|year|ed)", g[0][0].strip(), re.I):
            continue
        for r in g[1:]:
            if len(r) <= win_col:
                continue
            m = re.match(r"^(\d{4})(?:\s*[–-]\s*(\d{2,4}))?", r[season_col])
            name, nth = _cell(r[win_col])
            # pas de numéro = titre retiré ou non officiel (Torino 1927, Juventus 2005)
            if not m or nth is None or name not in names or (r[season_col], name) in seen:
                continue
            seen.add((r[season_col], name))
            key = names[name]
            count[key] += 1
            if nth != count[key]:
                raise ValueError(f"{page} : {name} {r[season_col]} annoncé n°{nth}, compté {count[key]}")
            ev.append([int(m.group(1)) + (1 if m.group(2) else 0), key])
    return ev, count


def titles_facts():
    y = date.today().year + (1 if date.today().month >= 6 else 0)
    league_end, out = f"{y}-04-10", {}

    def league(tid, page, names, scol, wcol, expect, meta, **kw):
        ev, count = champions(page, names, scol, wcol, **kw)
        for k, v in expect.items():
            if count[k] != v:
                log(f"  ⚠ {page} : {k} = {count[k]} (attendu {v} fin 2026, à vérifier si un titre a été gagné depuis)")
        out[tid] = dict(meta, events=sorted(ev, key=lambda e: e[0]), until=league_end, **{"from": min(e[0] for e in ev), "to": max(e[0] for e in ev)})
        log(f"  {tid} : {dict(count)}")

    def meta(t1, t2, two, yt, yt_two, topic, tags, kw, card="CUP", cta="Comment your club"):
        return {"title1": t1, "title2": t2, "two": two, "yt": yt, "yt_two": yt_two, "topic": topic, "tags": tags, "kw": kw, "card": card, "cta": cta}

    league("england", "List of English football champions", {"Liverpool": "liverpool", "Manchester United": "manchester united", "Arsenal": "arsenal",
           "Everton": "everton", "Manchester City": "manchester city", "Chelsea": "chelsea", "Aston Villa": "aston villa"}, 1, 2,
           {"liverpool": 20, "manchester united": 20, "arsenal": 14, "manchester city": 10},
           meta("English champions", "Who has won the most?", "Every league title ever", "Who Has Won the Most English League Titles? Year by Year",
                "Every English League Title Ever", "English league titles, year by year.", ["PremierLeague"],
                ["premier league winners", "english champions", "most premier league titles", "league titles"], "TITLE"))
    league("spain", "List of Spanish football champions", {"Real Madrid": "real madrid", "Madrid FC": "real madrid", "Barcelona": "barcelona",
           "Atlético Madrid": "atletico madrid", "Atlético Aviación": "atletico madrid", "Athletic Bilbao": "athletic club", "Valencia": "valencia"}, 0, 1,
           {"real madrid": 36, "barcelona": 29},
           meta("LaLiga champions", "Who has won the most?", "Every LaLiga title ever", "Who Has Won the Most LaLiga Titles? Year by Year",
                "Every LaLiga Title Ever", "LaLiga titles, year by year.", ["LaLiga"],
                ["laliga winners", "spanish champions", "most laliga titles", "laliga history"], "TITLE"))
    italy = {"Juventus": "juventus", "Internazionale": "inter", "Ambrosiana-Inter": "inter", "Ambrosiana": "inter", "Milan": "ac milan",
             "Genoa": "genoa", "Torino": "torino", "Bologna": "bologna", "Napoli": "napoli", "Roma": "as roma", "Lazio": "lazio"}
    league("italy", "List of Italian football champions", italy, 0, 1, {"juventus": 36, "inter": 21, "ac milan": 19},
           meta("Italian champions", "Who has won the most?", "Every Scudetto ever", "Who Has Won the Most Scudetti? Year by Year",
                "Every Scudetto Ever", "Italian league titles, year by year.", ["SerieA"],
                ["serie a winners", "scudetto", "italian champions", "most serie a titles"], "TITLE"))
    league("france", "List of French football champions", {"Paris Saint-Germain": "paris saint germain", "Marseille": "marseille", "Monaco": "monaco",
           "AS Monaco": "monaco", "Nantes": "nantes", "Lyon": "lyon", "Lille": "lille", "Bordeaux": "bordeaux"}, 1, 2, {"paris saint germain": 14},
           meta("French champions", "Who has won the most?", "Every French title ever", "Who Has Won the Most Ligue 1 Titles? Year by Year",
                "Every French League Title Ever", "French league titles, year by year.", ["Ligue1"],
                ["ligue 1 winners", "french champions", "most ligue 1 titles", "ligue 1 history"], "TITLE"))
    ucl = {"Real Madrid": "real madrid", "Milan": "ac milan", "Bayern Munich": "bayern munchen", "Liverpool": "liverpool", "Barcelona": "barcelona",
           "Ajax": "Ajax", "Manchester United": "manchester united", "Inter Milan": "inter", "Juventus": "juventus", "Chelsea": "chelsea",
           "Paris Saint-Germain": "paris saint germain"}
    page = "List of European Cup and UEFA Champions League finals"
    until = f"{y}-05-20"
    finals = next(g for g in F.wiki_tables(page, 24 * 5)[0] if len(g) > 60)
    finals = list({r[0]: r for r in finals[1:]}.values())       # finale 1974 rejouée : une seule ligne
    won = [(int(r[0][:4]) + 1, re.sub(r"[†‡*§#&]", "", r[2]).strip(), r[1].strip()) for r in finals]
    table = {r[0]: int(r[1]) for g in F.wiki_tables(page, 24 * 5)[0] for r in g[1:] if g[0][0] == "Club" and r[1].isdigit()}
    for name in ucl:
        n = sum(w == name for _, w, _ in won)
        if n != table[name]:
            raise ValueError(f"UCL {name} : {n} contre {table[name]}")
    base = meta("Champions League", "Who has won the most?", "Every Champions League ever", "Who Has Won the Most Champions Leagues? Year by Year",
                "Every Champions League Title Ever", "European Cup and Champions League titles, year by year.", ["ChampionsLeague", "UCL"],
                ["champions league winners", "ucl winners", "most champions league titles", "european cup winners"], "UCL")
    out["ucl"] = dict(base, events=[[yr, ucl[w]] for yr, w, _ in won if w in ucl], until=until, **{"from": 1956, "to": won[-1][0]})
    countries = {"Spain": "spain", "England": "england", "Italy": "italy", "Germany": "germany", "West Germany": "germany", "Netherlands": "netherlands",
                 "Portugal": "portugal", "France": "france"}
    out["ucl_countries"] = dict(base, title2="Titles by country", two="Champions League titles", yt="Which Country Has Won the Most Champions Leagues? Year by Year",
                                yt_two="Champions League Titles by Country", topic="Champions League titles by country, year by year.",
                                cta="Comment your country", events=[[yr, countries[c]] for yr, _, c in won if c in countries], until=until,
                                **{"from": 1956, "to": won[-1][0]})
    log("  ucl :", dict(collections.Counter(k for _, k in out["ucl"]["events"])), dict(collections.Counter(k for _, k in out["ucl_countries"]["events"])))
    # Ballon d'Or par club (club du joueur l'année du trophée)
    tables = F.wiki_tables("Ballon d'Or", 24 * 5)[0]
    rows = [r for r in max(tables, key=len) if len(r) > 3 and re.match(r"^\d{4}$", r[0]) and r[1] == "1st"]
    byclub = {r[0]: int(re.match(r"\d+", r[2]).group()) for g in tables if g[0][:3] == ["Club", "Players", "Wins"] for r in g[1:]}
    bk = {"Real Madrid": "real madrid", "Barcelona": "barcelona", "Juventus": "juventus", "Milan": "ac milan", "Bayern Munich": "bayern munchen",
          "Manchester United": "manchester united"}
    cnt = collections.Counter(bk[c.strip()] for r in rows for c in [re.sub(r"[†‡*§#&]", "", r[3])] if c.strip() in bk)
    bad = {c: (cnt[k], byclub.get(c)) for c, k in bk.items() if cnt[k] != byclub.get(c)}
    if bad:
        log("  ✗ Ballon d'Or par club écarté, totaux différents :", bad)
    else:
        out["ballon_dor"] = dict(meta("Ballon d'Or", "Winners by club", "Every Ballon d'Or ever", "Which Club Has the Most Ballon d'Or Winners? Year by Year",
                                 "Every Ballon d'Or Ever", "Ballon d'Or winners by club, year by year.", ["BallonDor"],
                                 ["ballon d'or winners", "ballon d'or history", "most ballon d'or"], "B. D'OR"),
                                 events=[[int(r[0]), bk[re.sub(r'[†‡*§#&]', '', r[3]).strip()]] for r in rows if re.sub(r"[†‡*§#&]", "", r[3]).strip() in bk],
                                 until=f"{y}-09-15", **{"from": int(rows[0][0]), "to": int(rows[-1][0])})
        log("  ballon_dor :", dict(cnt))
    # Coupe du monde
    wc = [r for g in F.wiki_tables("List of FIFA World Cup finals", 24 * 5)[0] if len(g) > 20 for r in g[1:]]
    wk = {"Brazil": "brazil", "Germany": "germany", "West Germany": "germany", "Italy": "italy", "Argentina": "argentina", "France": "france",
          "Uruguay": "uruguay", "Spain": "spain", "England": "england"}
    out["world_cup"] = dict(meta("World Cup winners", "Every champion ever", "Every World Cup ever", "Every World Cup Winner Ever: Who Has the Most?",
                            "Every World Cup Title Ever", "every World Cup winner, from 1930 to today.", ["WorldCup"],
                            ["world cup winners", "world cup history", "most world cups", "every world cup winner"], "CUP", "Comment your country"),
                            events=[[int(r[0]), wk[r[1].strip()]] for r in wc if r[1].strip() in wk], until="2030-06-01",
                            **{"from": 1930, "to": int(wc[-1][0])})
    log("  world_cup :", dict(collections.Counter(k for _, k in out["world_cup"]["events"])))
    return out


# --------------------------------------------------------------------------- #
# Faits et sujets
# --------------------------------------------------------------------------- #
def _overrides():
    return json.loads(OVERRIDES.read_text(encoding="utf-8")) if OVERRIDES.exists() else {}


def _dump(path, data, big=None):
    """JSON lisible en diff : une entrée par ligne dans les grosses tables."""
    buf = io.StringIO()
    buf.write("{\n")
    items = list(data.items())
    for i, (k, v) in enumerate(items):
        end = ",\n" if i < len(items) - 1 else "\n"
        if isinstance(v, (dict, list)) and v and (big is None or k == big or len(v) > 3):
            o, c = ("{", "}") if isinstance(v, dict) else ("[", "]")
            rows = [(json.dumps(a, ensure_ascii=False) + ": " if o == "{" else "") + json.dumps(b, ensure_ascii=False, separators=(",", ":"))
                    for a, b in (v.items() if o == "{" else ((None, x) for x in v))]
            buf.write(f"{json.dumps(k)}: {o}\n" + ",\n".join(rows) + f"\n{c}{end}")
        else:
            buf.write(f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}{end}")
    buf.write("}\n")
    json.loads(buf.getvalue())
    path.write_text(buf.getvalue(), encoding="utf-8")


def slug(*keys):
    return re.sub(r"[^a-z0-9]+", "_", "_".join(football_data._norm(k) if not k.isascii() else k.lower() for k in keys)).strip("_")


def adder(fa, subj):
    def add(sid, kind, lanes, priority, **kw):
        s = {"id": sid, "kind": kind, "lanes": lanes, "priority": priority, **kw}
        try:
            d = T.build(s, fa)
        except Exception as e:
            log(f"  ✗ {sid} : {type(e).__name__} {e}")
            return None
        dr = T.drama(d["events"], len(lanes))
        s["suspense"] = dr
        subj.append(s)
        return dr
    return add


def _apply_overrides(subj, ov):
    for s in subj:
        s["priority"] = ov.get("priority", {}).get(s["id"], s["priority"])
        if s["id"] in ov.get("disabled", []):
            s["enabled"] = False


def cmd_build():
    ov = _overrides()
    players = json.loads(PLAYERS_FILE.read_text(encoding="utf-8"))["players"]
    fa = {"_doc": "Généré par scripts/timelines.py build. Ne pas modifier à la main (corrections : overrides.json).", "as_of": F.today(),
          "nations": {}, "clubs": {}, "club_seasons": {}, "world_cup": {}, "titles": {}, "players": players}
    subj = []
    add = adder(fa, subj)

    log("— Sélections")
    played, _ = F.nation_results()
    name = lambda k: F.nation_source_name(k, football_data.team_info(k)["name"])
    nations = TOP_NATIONS + MID_NATIONS
    for a, b in itertools.combinations(nations, 2):
        ms = F.pair_matches(played, name(a), name(b))
        both, top = a in TOP_NATIONS and b in TOP_NATIONS, a in TOP_NATIONS or b in TOP_NATIONS
        key = f"{a}|{b}" if f"{a}|{b}" in NATION_DUELS or f"{b}|{a}" not in NATION_DUELS else f"{b}|{a}"
        if len(ms) < (14 if both else 20):
            continue
        w = [sum(m[1] == i for m in ms) for i in (0, 1)]
        gap = abs(w[0] - w[1]) / max(w)
        known = key in NATION_DUELS
        if gap > (0.40 if both else 0.25 if top else 0.18) and not known:
            continue
        a2, b2 = key.split("|")
        fa["nations"][key] = F.pair_matches(played, name(a2), name(b2))
        add(f"duel_{slug(a2, b2)}", "duel_nations", [a2, b2], 3 if both else 2 if top or known else 1)

    log("— Clubs")
    leagues = {lg: F.full_league(lg) for lg in F.LEAGUES}
    for pr, pairs in CLUB_DUELS.items():
        for key in pairs:
            a, b = key.split("|")
            ms = F.club_pair(leagues[F.CLUBS[a][0]], a, b)
            w = [sum(m[1] == i for m in ms) for i in (0, 1)]
            gap = abs(w[0] - w[1]) / max(w)
            if gap > {3: 0.6, 2: 0.4, 1: 0.35}[pr]:
                log(f"  – {key} : trop déséquilibré {w}")
                continue
            fa["clubs"][key] = [[m[0], m[1], m[2], ""] for m in ms]
            add(f"duel_{slug(a, b)}", "duel_clubs", [a, b], pr if gap < 0.35 else pr - 1 or 1)
    for key, metric, since, pr in GOALS_CLUBS:
        ks = key.split("|")
        for k in ks:
            if k not in fa["club_seasons"]:
                fa["club_seasons"][k] = {str(y): v for y, v in F.club_seasons(leagues[F.CLUBS[k][0]], k).items()}
        add(f"{metric}_{slug(*ks)}{'_' + str(since) if since else ''}", "goals_clubs", ks, pr, metric=metric, since=since)

    log("— Coupe du monde")
    wc = [m for m in played if m[5] == "FIFA World Cup"]
    nat = {}
    for k in nations:
        for d, h, v, gh, gv, _ in wc:
            if name(k) in (h, v):
                gf, ga = (gh, gv) if h == name(k) else (gv, gh)
                s = nat.setdefault(k, {}).setdefault(d[:4], [0, 0])
                s[0] += gf
                s[1] += gf > ga
    scorers = F.world_cup_scorers()
    fa["world_cup"] = {"last": int(wc[-1][0][:4]), "nations": nat, "scorers": {}}
    spell = {"Ronaldo": ("Brazil", "Ronaldo"), "Cristiano Ronaldo": ("Portugal", "Cristiano Ronaldo")}
    for q, p in players.items():
        t = spell.get(p["name"]) or (F.nation_source_name(p["team"], football_data.team_info(p["team"])["name"]) if p["team"] else "", p["name"])
        hit = scorers.get(t)
        if not hit:
            near = [v for (tm, nm), v in scorers.items() if (tm == t[0] or not t[0]) and football_data._norm(nm) == football_data._norm(p["name"])]
            hit = near[0] if len(near) == 1 else None
        if hit:
            fa["world_cup"]["scorers"][q] = {str(y): g for y, g in sorted(hit.items())}
    top = sorted(fa["world_cup"]["scorers"], key=lambda q: -sum(fa["world_cup"]["scorers"][q].values()))
    log("  buteurs :", [(players[q]["short"], sum(fa["world_cup"]["scorers"][q].values())) for q in top[:16]])
    by = lambda i: sorted(nat, key=lambda k: -sum(v[i] for v in nat[k].values()))
    log("  buts :", [(k, sum(v[0] for v in nat[k].values())) for k in by(0)[:8]], "victoires :", [(k, sum(v[1] for v in nat[k].values())) for k in by(1)[:8]])
    for metric, i in (("goals", 0), ("wins", 1)):
        add(f"wc_{metric}_top4", "world_cup", by(i)[:4], 3, metric=metric)
        for a, b in itertools.combinations(by(i)[:8], 2):
            x, yv = (sum(v[i] for v in nat[k].values()) for k in (a, b))
            if abs(x - yv) / max(x, yv) < 0.13:
                add(f"wc_{metric}_{slug(a, b)}", "world_cup", [a, b], 3 if {a, b} <= {"brazil", "germany", "argentina", "france"} else 2, metric=metric)
    # « les meilleurs buteurs » : vrai seulement si nos joueurs sont ceux du classement complet (tous pays, tous joueurs)
    ours = [sum(fa["world_cup"]["scorers"][q].values()) for q in top[:5]]
    world = sorted((sum(v.values()) for v in scorers.values()), reverse=True)
    log("  5 premiers :", ours, "classement complet :", world[:8])
    if ours == world[:5]:
        add("wc_scorers_top5", "world_cup", top[:5], 3, metric="scorers")
    for a, b in itertools.combinations(top[:14], 2):
        x, yv = (sum(fa["world_cup"]["scorers"][q].values()) for q in (a, b))
        if abs(x - yv) <= 2 and players[a]["fame"] + players[b]["fame"] >= 6 and len(fa["world_cup"]["scorers"][a]) + len(fa["world_cup"]["scorers"][b]) >= 8:
            add(f"wc_scorers_{slug(players[a]['short'], players[b]['short'])}", "world_cup", [a, b], 2, metric="scorers")

    log("— Palmarès")
    fa["titles"] = titles_facts()
    add("titles_england", "titles", ["liverpool", "manchester united", "arsenal", "manchester city", "everton"], 3, titles="england")
    add("titles_liverpool_manutd", "titles", ["liverpool", "manchester united"], 3, titles="england")
    add("titles_spain_duel", "titles", ["real madrid", "barcelona"], 3, titles="spain")
    add("titles_spain", "titles", ["real madrid", "barcelona", "atletico madrid", "athletic club"], 2, titles="spain")
    add("titles_italy", "titles", ["juventus", "inter", "ac milan", "genoa", "torino"], 3, titles="italy")
    add("titles_milan_inter", "titles", ["ac milan", "inter"], 3, titles="italy")
    add("titles_france", "titles", ["paris saint germain", "marseille", "monaco", "nantes", "lyon"], 3, titles="france")
    add("titles_ucl", "titles", ["real madrid", "ac milan", "bayern munchen", "liverpool", "barcelona", "Ajax"], 3, titles="ucl")
    add("titles_ucl_countries", "titles", ["spain", "england", "italy", "germany", "netherlands", "portugal"], 3, titles="ucl_countries")
    add("titles_ucl_milan_liverpool_bayern", "titles", ["ac milan", "liverpool", "bayern munchen", "barcelona"], 2, titles="ucl")
    add("titles_world_cup", "titles", ["brazil", "germany", "italy", "argentina", "france", "uruguay", "spain", "england"], 3, titles="world_cup")
    if "ballon_dor" in fa["titles"]:
        add("titles_ballon_dor", "titles", ["real madrid", "barcelona", "juventus", "ac milan"], 3, titles="ballon_dor")
        add("titles_ballon_dor_clasico", "titles", ["real madrid", "barcelona"], 3, titles="ballon_dor")

    log("— Joueurs")
    player_subjects(fa, add)
    log("— Courses en barres (buteurs d'un club, courses par âge)")
    race_subjects(fa, add)

    _apply_overrides(subj, ov)
    for p in players.values():
        p.pop("photo_credit", None)
    _dump(T.FACTS_FILE, fa)
    _dump(T.SUBJECTS_FILE, {"_doc": "Généré par scripts/timelines.py build.", "subjects": subj})
    c = collections.Counter(s["kind"] for s in subj)
    log(f"\n{len(subj)} sujets : {dict(c)} ; facts.json {T.FACTS_FILE.stat().st_size // 1024} Ko")


# niveau 3 = stars mondiales, 2 = très connus ; les autres joueurs ne servent que dans les courses par pays et la Coupe du monde
TIER3 = {"Messi", "Ronaldo", "Neymar", "Mbappé", "Haaland", "Lewandowski", "Kane", "Salah", "Benzema", "Ibrahimović", "Suárez", "R9",
         "Ronaldinho", "Pelé", "Maradona", "Henry", "Yamal", "Vini Jr", "Cruyff", "Rooney"}
TIER2 = {"Griezmann", "Drogba", "Bale", "Hazard", "De Bruyne", "Lampard", "Thomas Müller", "Raúl", "Kaká", "Zidane", "Gerrard", "Son", "Mané",
         "Raphinha", "Saka", "Gyökeres", "Julián Alvarez", "Olise", "Agüero", "Cavani", "Torres", "Gerd Müller", "Van Persie", "Shearer",
         "Del Piero", "Di María", "Osimhen", "Lautaro", "Isak", "Palmer", "Giroud", "Batistuta", "Romário", "Eusébio", "Bellingham", "Villa"}
# grands débats, toujours présents : (joueur, joueur, mesure)
MUST = [("Messi", "Ronaldo", "career"), ("Messi", "Ronaldo", "nation"), ("Messi", "Neymar", "nation"), ("Messi", "Pelé", "nation"),
        ("Neymar", "Pelé", "nation"), ("Ronaldo", "Lewandowski", "career"), ("Mbappé", "Haaland", "career"), ("Mbappé", "Haaland", "club"),
        ("Kane", "Lewandowski", "career"), ("Benzema", "Lewandowski", "career"), ("Messi", "Suárez", "career"), ("Kane", "Rooney", "nation"),
        ("Mbappé", "Henry", "career"), ("Mbappé", "Henry", "nation")]
# « au même âge » : le plus jeune contre ce que l'autre avait fait à son âge
SAME_AGE = [("Haaland", "Messi"), ("Haaland", "Ronaldo"), ("Mbappé", "Messi"), ("Mbappé", "Ronaldo"), ("Yamal", "Messi"), ("Yamal", "Mbappé"),
            ("Yamal", "Neymar"), ("Haaland", "Mbappé"), ("Haaland", "R9"), ("Vini Jr", "Neymar"), ("Vini Jr", "Ronaldo"), ("Bellingham", "Zidane"),
            ("Saka", "Henry"), ("Mbappé", "Neymar"), ("Mbappé", "R9"), ("Yamal", "Haaland"), ("Bellingham", "Lampard"), ("Vini Jr", "Ronaldinho"),
            ("Julián Alvarez", "Agüero"), ("Haaland", "Lewandowski"), ("Haaland", "Henry"), ("Kane", "Shearer")]


def player_subjects(fa, add):
    """Duels, courses à 3-5 et équipes de légendes : des stars, des fins serrées, peu de sujets par joueur."""
    P = fa["players"]
    tot = lambda q, m: sum(x[1] for part in ("club", "nation") if m in ("career", part) for x in P[q][part] or [])
    has = lambda q, m: all(P[q][part] for part in ("club", "nation") if m in ("career", part))
    tier = lambda q: 3 if P[q]["short"] in TIER3 else 2 if P[q]["short"] in TIER2 else 0
    who = {p["short"]: q for q, p in P.items()}
    missing = [x for x in TIER3 | TIER2 if x not in who]
    if missing:
        log("  ⚠ joueurs sans fiche :", missing)
    used, rng, done = collections.Counter(), random.Random(7), set()

    def duel(a, b, m, priority, **kw):
        sid = f"players_{slug(P[a]['short'], P[b]['short'])}_{'same_age' if kw.get('same_age') else m}"
        if add(sid, "duel_players", [a, b], priority, metric=m, **kw):
            used[a] += 1
            used[b] += 1
            done.add(frozenset((a, b)))
            return True

    # 1) grands débats et « au même âge »
    for x, y, m in MUST:
        if x in who and y in who and has(who[x], m) and has(who[y], m):
            duel(who[x], who[y], m, 3)
    for x, y in SAME_AGE:
        if x in who and y in who and has(who[x], "career") and has(who[y], "career"):
            duel(who[x], who[y], "career", 3 if tier(who[x]) + tier(who[y]) == 6 else 2, same_age=True)

    # 2) duels les plus serrés
    cand = []
    for a, b in itertools.combinations([q for q in P if tier(q)], 2):
        level = tier(a) + tier(b)
        for m in ("career", "club", "nation"):
            if not (has(a, m) and has(b, m)) or min(tot(a, m), tot(b, m)) < (45 if m == "nation" else 150):
                continue
            ev = T.player_events([[a], [b]], fa, m, T.best_axis([[a], [b]], fa, m))
            dr = T.drama(ev, 2)
            if not 16 <= len(ev) <= 96 or dr["gap"] > {6: 0.15, 5: 0.08, 4: 0.04}[level]:
                continue
            score = dr["score"] + 0.6 * (level - 4) + (0.25 if m == "career" else 0) + (0.3 if abs(P[a]["birth"] - P[b]["birth"]) <= 5 else 0)
            cand.append((score, a, b, m, level))
    n4 = 0
    for score, a, b, m, level in sorted(cand, key=lambda c: -c[0]):
        if frozenset((a, b)) in done or any(used[q] >= (11 if tier(q) == 3 else 4) for q in (a, b)) or (level == 4 and n4 >= 12):
            continue
        first, second = (a, b) if (tier(a), tot(a, m)) >= (tier(b), tot(b, m)) else (b, a)
        if duel(first, second, m, level - 3):
            n4 += level == 4

    # 3) 3 à 5 joueurs d'une même sélection, puis 3 ou 4 stars toutes époques
    byteam = collections.defaultdict(list)
    for q, p in P.items():
        if p["team"] and p["nation"]:
            byteam[p["team"]].append(q)
    for team, qs in byteam.items():
        qs = sorted((q for q in qs if tot(q, "nation") >= 20), key=lambda q: -tot(q, "nation"))[:5]
        if len(qs) >= 3 and team != "germany":                # Gerd Müller (68 buts) n'a pas de détail par année : course incomplète
            add(f"stars_{slug(team)}", "stars", qs, 3 if team in TOP_NATIONS else 2, metric="nation", theme=f"{football_data.team_info(team)['name']} legends")
    stars, cand = [q for q in P if tier(q) == 3 and has(q, "career") and tot(q, "career") >= 250], []
    for k in (3, 4):
        for g in itertools.combinations(stars, k):
            t = sorted(tot(q, "career") for q in g)
            if (t[-1] - t[0]) / t[-1] > 0.32:
                continue
            ev = T.player_events([[q] for q in g], fa, "career", T.best_axis([[q] for q in g], fa, "career"))
            if 40 <= len(ev) <= 96:
                cand.append((T.drama(ev, k)["score"], g))
    seen, kept = collections.Counter(), []
    for score, g in sorted(cand, key=lambda c: -c[0]):
        if len(kept) >= 18 or any(seen[q] >= 5 for q in g) or any(len(set(g) & set(o)) >= 2 for o in kept):
            continue
        if add(f"stars_{slug(*(P[q]['short'] for q in g))}", "stars", list(g), 2, metric="career"):
            seen.update(g)
            kept.append(g)

    # 4) deux stars contre 3 à 5 légendes réunies : le total se joue aux derniers buts
    goats = {who["Messi"], who["Ronaldo"]}
    duos = list(itertools.combinations([q for q in stars if tot(q, "career") >= 340], 2))
    pool, best = [q for q in P if tier(q) and has(q, "career") and tot(q, "career") >= 120 and q not in goats], []
    for duo in duos:
        target, found, rest = sum(tot(q, "career") for q in duo), [], [q for q in pool if q not in duo]
        for _ in range(900):
            k = rng.choice((3, 3, 4, 5))
            g = rng.sample(rest, k)
            if abs(sum(tot(q, "career") for q in g) - target) / target > 0.02 or sum(tier(q) for q in g) / k < 2.3:
                continue
            ev = T.player_events([list(duo), g], fa, "career", "age")
            dr = T.drama(ev, 2)
            if len(ev) <= 105 and dr["last"] > 0.85:
                found.append((dr["score"] + 0.4 * sum(tier(q) for q in g) / k + 0.3 * len(goats & set(duo)), duo, g))
        best += sorted(found, key=lambda c: -c[0])[:2]
    count, opponents = collections.Counter(), collections.Counter()
    for score, duo, g in sorted(best, key=lambda c: -c[0]):
        if sum(count.values()) >= 56 or any(count[q] >= (9 if q in goats else 5) for q in duo) or any(opponents[q] >= 8 for q in g):
            continue
        sid = f"team_{slug(*(P[q]['short'] for q in duo))}_vs_{slug(*(P[q]['short'] for q in g))}"
        if add(sid, "teams_players", [list(duo), g], 3 if set(duo) & goats else 2, metric="career"):
            count.update(duo)
            opponents.update(g)


RACE_KINDS = ("club_scorers", "age_race")
BIG_CLUBS = {"real madrid", "barcelona", "manchester united", "liverpool", "arsenal", "chelsea", "manchester city", "bayern munchen",
             "juventus", "ac milan", "inter", "paris saint germain", "atletico madrid", "borussia dortmund", "tottenham"}
# courses par âge (format barres) : (joueurs, arrêt au dernier âge complet du plus jeune ?)
AGE_RACES = [
    (("Messi", "Ronaldo", "Neymar", "Mbappé", "Haaland"), False), (("Haaland", "Mbappé", "Messi", "Ronaldo", "Lewandowski"), True),
    (("Haaland", "Mbappé", "Kane", "Salah", "Lewandowski"), False), (("Messi", "Ronaldo", "Pelé", "Lewandowski", "Suárez"), False),
    (("Mbappé", "Henry", "Benzema", "Griezmann", "Giroud"), False),
    (("Kane", "Rooney", "Shearer", "Lineker"), False), (("Haaland", "R9", "Messi", "Ronaldo"), True),
    (("Saka", "Foden", "Palmer", "Bellingham"), False), (("Neymar", "Vini Jr", "Ronaldinho", "R9", "Romário"), True),
    (("Messi", "Maradona", "Agüero", "Batistuta", "Lautaro"), False),
    (("Salah", "Mané", "Drogba", "Eto'o", "Aubameyang"), False), (("Ibrahimović", "Henry", "Van Persie", "Drogba", "Rooney"), False),
    (("Haaland", "Mbappé", "Yamal"), False), (("Musiala", "Wirtz", "Thomas Müller", "Reus"), False),
]


def race_subjects(fa, add):
    """Sujets du format barres (fb_barrace) : les meilleurs buteurs de nos joueurs pour un club (anciens / effectif actuel),
    et des courses par âge de 3 à 5 vedettes."""
    P = fa["players"]
    add_all = add

    def add(sid, kind, lanes, priority, **kw):              # au moins 8 étapes (saisons / âges), course pas jouée d'avance
        try:
            d = T.build({"id": sid, "kind": kind, "lanes": lanes, **kw}, fa)
        except Exception as e:
            log(f"  ✗ {sid} : {type(e).__name__} {e}")
            return None
        steps, tot = len({e["year"] for e in d["events"]}), sorted(T.totals(d["events"], len(lanes)), reverse=True)
        if steps < 8 or (tot[1] < 0.3 * tot[0] and kw.get("club") not in BIG_CLUBS):
            log(f"  – {sid} : {steps} étapes, totaux {tot}")
            return None
        return add_all(sid, kind, lanes, priority, **kw)

    by, now = collections.defaultdict(lambda: collections.defaultdict(int)), {}
    for q, p in P.items():
        for y, g, team in p["club"] or []:
            k = T._club_key(team)
            if k:
                by[k][q] += g
        if p["active"] and p["club"]:
            now[q] = T._club_key(p["club"][-1][2])
    for club, d in sorted(by.items()):
        if not football_data.team_info(club)["has_logo"]:
            continue
        pr = 3 if club in BIG_CLUBS else 2
        legends = sorted((q for q, v in d.items() if v >= 40), key=lambda q: -d[q])[:5]
        if len(legends) >= 3:
            add(f"club_{slug(club)}", "club_scorers", legends, pr, club=club)
        squad = sorted((q for q, v in d.items() if now.get(q) == club and v >= 15), key=lambda q: -d[q])[:5]
        if len(squad) >= 3 and set(squad) != set(legends):
            add(f"club_{slug(club)}_now", "club_scorers", squad, pr, club=club, now=True)
    who = {p["short"]: q for q, p in P.items()}
    for names, same in AGE_RACES:
        qs = [who.get(n) for n in names]
        if None in qs:
            log(f"  – course par âge {names} : joueur(s) sans fiche {[n for n, q in zip(names, qs) if not q]}")
            continue
        if not all(P[q]["club"] and P[q]["nation"] for q in qs):
            continue
        add(f"age_{slug(*names)}{'_same_age' if same else ''}", "age_race", qs, 3 if sum(n in TIER3 for n in names) >= 3 else 2,
            metric="career", **({"same_age": True} if same else {}))


def cmd_races():
    """Régénère seulement les sujets du format barres, à partir du facts.json existant (sans réseau)."""
    fa, ov = T.facts(), _overrides()
    data = json.loads(T.SUBJECTS_FILE.read_text(encoding="utf-8"))
    subj = [s for s in data["subjects"] if s["kind"] not in RACE_KINDS]
    n0 = len(subj)
    race_subjects(fa, adder(fa, subj))
    _apply_overrides(subj[n0:], ov)
    _dump(T.SUBJECTS_FILE, dict(data, subjects=subj))
    log(f"{len(subj) - n0} sujets en barres : {dict(collections.Counter(s['kind'] for s in subj[n0:]))}")


# --------------------------------------------------------------------------- #
# Consultation
# --------------------------------------------------------------------------- #
def cmd_list(kind=None):
    for s in T.subjects():
        if not kind or s["kind"] == kind:
            d = s.get("suspense", {})
            log(f"{s['id']:58} {s['kind']:14} p{s['priority']} dernier dépassement {d.get('last', 0):.0%}, écart {d.get('gap', 0):.1%}, {d.get('changes', 0)} changement(s)")


def cmd_check():
    fa, bad = T.facts(), 0
    for s in T.subjects():
        try:
            d = T.build(s, fa)
            pb = [f"{k} trop long ({len(d[k])})" for k, m in (("title1", 36), ("title2", 40), ("win_line", 40), ("cta", 34)) if len(d[k]) > m]
            if len(d["meta"]["title"]) > 100:
                pb.append(f"titre YouTube {len(d['meta']['title'])} caractères")
            shown = sum(e["year"] >= d["start"] for e in d["events"])
            if not 8 <= shown <= 106:
                pb.append(f"{shown} cartes")
            for lane in d["lanes"]:
                for q in lane.get("players") or ([lane["player"]] if "player" in lane else []):
                    if not (FACES / f"{q}.webp").exists():
                        pb.append(f"visage manquant {q}")
                if "team" in lane and not football_data.team_info(lane["team"])["has_logo"]:
                    pb.append(f"logo manquant {lane['team']}")
        except Exception as e:
            pb = [f"{type(e).__name__} {e}"]
        if pb:
            bad += 1
            log(f"✗ {s['id']} : {' ; '.join(pb)}")
    log(f"{len(T.subjects())} sujets, {bad} problème(s)")
    return bad


def cmd_show(sid):
    d = T.build(T.get_subject(sid))
    log(json.dumps({k: v for k, v in d.items() if k != "events"}, indent=1, ensure_ascii=False))
    for e in d["events"][-6:]:
        log(e)
    log("\n" + T.placeholders(d)["tl_description"])


def cmd_plan(account, days=21, animation=None):
    """plan <compte> [jours] [animation] : l'animation donne ses kind_weights (ex. fb_barrace)."""
    rng, day, fake = random.Random(3), date.today(), []
    T.history = lambda a: fake
    fa = T.facts()
    settings = json.loads((BASE_DIR / "animations" / animation / "config.json").read_text(encoding="utf-8")).get("timeline", {}) if animation else {}
    for i in range(int(days)):
        s = T.ranked(account, settings, day + timedelta(days=i), rng)[0]
        fake.append({"id": s["id"], "kind": s["kind"], "who": sorted(T.people(s)), "date": (day + timedelta(days=i)).isoformat()})
        log((day + timedelta(days=i)).isoformat(), f"{s['kind']:14}", T.build(s, fa)["meta"]["title"])


if __name__ == "__main__":
    cmds = {"players": cmd_players, "build": cmd_build, "races": cmd_races, "list": cmd_list, "check": cmd_check, "show": cmd_show,
            "plan": cmd_plan}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        sys.exit(__doc__)
    sys.exit(cmds[sys.argv[1]](*sys.argv[2:]) or 0)
