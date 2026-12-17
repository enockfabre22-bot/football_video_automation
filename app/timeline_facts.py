"""
timeline_facts.py — Les FAITS des courses historiques (animation fb_timeline) : lecture des sources, sans aucune invention.

  sélections  github.com/martj42/international_results (domaine public) : tous les matchs depuis 1872
  clubs       engsoccerdata (championnats depuis l'origine, PC seulement) + football-data.co.uk (saisons récentes, VPS aussi)
  joueurs     tableaux « Career statistics » de Wikipédia (en), acceptés UNIQUEMENT si la somme des lignes = total affiché

Bibliothèque standard seulement : ce module tourne aussi sur le VPS, pour mettre les chiffres à jour le jour du rendu.
Les fichiers téléchargés sont gardés dans data/football_timelines/cache/ (gitignoré).
"""
import csv
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "football_timelines"
CACHE = DATA_DIR / "cache"
AGENT = "football-stats-script/1.0 (python-urllib)"

RESULTS_URL = "https://raw.githubusercontent.com/martj42/international_results/master/results.csv"
SCORERS_URL = "https://raw.githubusercontent.com/martj42/international_results/master/goalscorers.csv"
ENGSOCCER_URL = "https://raw.githubusercontent.com/jalapic/engsoccerdata/master/data-raw/{}.csv"
FOOTDATA_URL = "https://www.football-data.co.uk/mmz4281/{}/{}.csv"
WIKI_API = "https://en.wikipedia.org/w/api.php?"

# championnat -> (fichier engsoccerdata, code football-data.co.uk, première saison à prendre chez football-data.co.uk)
LEAGUES = {"england": ("england", "E0"), "spain": ("spain", "SP1"), "italy": ("italy", "I1"),
           "germany": ("germany", "D1"), "france": ("france", "F1")}
FD_FIRST = 2025                                              # engsoccerdata s'arrête à la saison 2024-25

# clé du registre (data/teams.json) -> (championnat, nom engsoccerdata, nom football-data.co.uk)
CLUBS = {
    "manchester united": ("england", "Manchester United", "Man United"), "liverpool": ("england", "Liverpool", "Liverpool"),
    "manchester city": ("england", "Manchester City", "Man City"), "arsenal": ("england", "Arsenal", "Arsenal"),
    "chelsea": ("england", "Chelsea", "Chelsea"), "tottenham": ("england", "Tottenham Hotspur", "Tottenham"),
    "newcastle": ("england", "Newcastle United", "Newcastle"), "aston villa": ("england", "Aston Villa", "Aston Villa"),
    "everton": ("england", "Everton", "Everton"), "leeds": ("england", "Leeds United", "Leeds"),
    "west ham": ("england", "West Ham United", "West Ham"), "nottingham forest": ("england", "Nottingham Forest", "Nott'm Forest"),
    "sunderland": ("england", "Sunderland", "Sunderland"),
    "real madrid": ("spain", "Real Madrid", "Real Madrid"), "barcelona": ("spain", "FC Barcelona", "Barcelona"),
    "atletico madrid": ("spain", "Atletico Madrid", "Ath Madrid"), "sevilla": ("spain", "Sevilla FC", "Sevilla"),
    "real betis": ("spain", "Real Betis", "Betis"), "valencia": ("spain", "Valencia CF", "Valencia"),
    "athletic club": ("spain", "Athletic Bilbao", "Ath Bilbao"), "real sociedad": ("spain", "Real Sociedad", "Sociedad"),
    "juventus": ("italy", "Juventus", "Juventus"), "ac milan": ("italy", "AC Milan", "Milan"), "inter": ("italy", "Inter", "Inter"),
    "napoli": ("italy", "SSC Napoli", "Napoli"), "as roma": ("italy", "AS Roma", "Roma"), "lazio": ("italy", "Lazio Roma", "Lazio"),
    "fiorentina": ("italy", "ACF Fiorentina", "Fiorentina"), "torino": ("italy", "Torino FC", "Torino"),
    "bayern munchen": ("germany", "Bayern Munchen", "Bayern Munich"),
    "borussia dortmund": ("germany", "Borussia Dortmund", "Dortmund"),
    "borussia monchengladbach": ("germany", "Bor. Monchengladbach", "M'gladbach"),
    "werder bremen": ("germany", "Werder Bremen", "Werder Bremen"), "hamburger sv": ("germany", "Hamburger SV", "Hamburg"),
    "fc schalke 04": ("germany", "FC Schalke 04", "Schalke 04"), "bayer leverkusen": ("germany", "Bayer Leverkusen", "Leverkusen"),
    "vfb stuttgart": ("germany", "VfB Stuttgart", "Stuttgart"), "1 fc koln": ("germany", "1. FC Koln", "FC Koln"),
    "eintracht frankfurt": ("germany", "Eintracht Frankfurt", "Ein Frankfurt"),
    "paris saint germain": ("france", "Paris Saint-Germain", "Paris SG"), "marseille": ("france", "Olympique Marseille", "Marseille"),
    "lyon": ("france", "Olympique Lyon", "Lyon"), "monaco": ("france", "AS Monaco", "Monaco"), "lille": ("france", "Lille OSC", "Lille"),
    "nice": ("france", "OGC Nice", "Nice"), "lens": ("france", "RC Lens", "Lens"), "rennes": ("france", "Stade Rennes", "Rennes"),
    "nantes": ("france", "FC Nantes", "Nantes"),
}
# sélections dont le nom diffère dans international_results
NATION_NAMES = {"turkey": "Turkey", "usa": "United States", "south korea": "South Korea", "ireland": "Republic of Ireland"}


# --------------------------------------------------------------------------- #
# Téléchargement avec cache
# --------------------------------------------------------------------------- #
def download(url, name, max_age_h=20.0, tries=3):
    """Contenu texte d'une adresse ; copie locale réutilisée si elle a moins de max_age_h heures."""
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / name
    if f.exists() and f.stat().st_size and (time.time() - f.stat().st_mtime) < max_age_h * 3600:
        return f.read_text(encoding="utf-8")
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": AGENT})
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
            break
        except (urllib.error.URLError, OSError) as e:
            if i == tries - 1 or getattr(e, "code", 0) == 404:
                raise
            wait = 4 * (i + 1)
            if getattr(e, "code", 0) == 429:                 # la source demande de ralentir : on respecte son délai
                after = (e.headers or {}).get("Retry-After", "")
                wait = min(180, int(after) + 2 if after.isdigit() else 45)
            time.sleep(wait)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    tmp = f.with_suffix(f.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(f)
    return text


def rows(text):
    return csv.DictReader(io.StringIO(text))


def _result(h, v, home_lane):
    """(équipe gagnante ou -1, score vu du gagnant)"""
    if h == v:
        return -1, f"{h}-{v}"
    return (home_lane if h > v else 1 - home_lane), f"{max(h, v)}-{min(h, v)}"


# --------------------------------------------------------------------------- #
# Sélections
# --------------------------------------------------------------------------- #
def nation_source_name(key, display):
    return NATION_NAMES.get(key, display)


def nation_results(max_age_h=20.0):
    """Tous les matchs joués [(date, domicile, extérieur, buts, buts, tournoi)] + les matchs annoncés sans score."""
    played, pending = [], []
    for r in rows(download(RESULTS_URL, "intl_results.csv", max_age_h)):
        if r["home_score"] in ("", "NA"):
            pending.append((r["date"], r["home_team"], r["away_team"]))
        else:
            played.append((r["date"], r["home_team"], r["away_team"], int(r["home_score"]), int(r["away_score"]), r["tournament"]))
    played.sort(key=lambda m: m[0])
    return played, pending


def pair_matches(played, a, b):
    """Confrontations directes : [[date, gagnant 0|1|-1, score, tournoi, buts de a, buts de b]]"""
    out = []
    for d, h, v, gh, gv, comp in played:
        if {h, v} == {a, b}:
            lane, score = _result(gh, gv, 0 if h == a else 1)
            out.append([d, lane, score, comp, gh if h == a else gv, gv if h == a else gh])
    return out


def world_cup_scorers(max_age_h=20.0):
    """{(sélection, joueur): {année: buts}} des phases finales de Coupe du monde."""
    editions = {(d, h, v) for d, h, v, _, _, comp in nation_results(max_age_h)[0] if comp == "FIFA World Cup"}
    out = {}
    for r in rows(download(SCORERS_URL, "intl_goalscorers.csv", max_age_h)):
        if (r["date"], r["home_team"], r["away_team"]) in editions and r["own_goal"].upper() != "TRUE" and r["scorer"] not in ("", "NA"):
            y = out.setdefault((r["team"], r["scorer"]), {})
            y[int(r["date"][:4])] = y.get(int(r["date"][:4]), 0) + 1
    return out


# --------------------------------------------------------------------------- #
# Clubs (championnat)
# --------------------------------------------------------------------------- #
def season_start(day=None):
    day = day or date.today()
    return day.year if day.month >= 7 else day.year - 1


def recent_league(league, first=FD_FIRST, max_age_h=20.0):
    """Matchs de championnat des saisons récentes : [(date, domicile, extérieur, buts, buts)] avec les clés du registre."""
    code = LEAGUES[league][1]
    names = {fd: k for k, (lg, _, fd) in CLUBS.items() if lg == league}
    out, now = [], season_start()
    for s in range(first, now + 1):
        tag = f"{s % 100:02d}{(s + 1) % 100:02d}"
        for r in rows(download(FOOTDATA_URL.format(tag, code), f"fd_{tag}_{code}.csv", max_age_h if s == now else 24 * 400)):
            if not r.get("Date") or not r.get("FTHG"):
                continue
            d = r["Date"].split("/")
            y = d[2] if len(d[2]) == 4 else "20" + d[2]
            out.append((f"{y}-{d[1]}-{d[0]}", names.get(r["HomeTeam"], r["HomeTeam"]), names.get(r["AwayTeam"], r["AwayTeam"]),
                        int(r["FTHG"]), int(r["FTAG"]), s))
    return out


def full_league(league):
    """Tous les matchs de l'histoire du championnat (PC) ; Angleterre : toutes divisions, ailleurs : 1re division."""
    file = LEAGUES[league][0]
    names = {eng: k for k, (lg, eng, _) in CLUBS.items() if lg == league}
    out = []
    for r in rows(download(ENGSOCCER_URL.format(file), f"eng_{file}.csv", 24 * 400)):
        if r["hgoal"] in ("", "NA") or int(r["Season"]) >= FD_FIRST or (league != "england" and r["tier"] != "1"):
            continue
        out.append((r["Date"], names.get(r["home"], r["home"]), names.get(r["visitor"], r["visitor"]),
                    int(r["hgoal"]), int(r["vgoal"]), int(r["Season"]), r["tier"]))
    return sorted(out, key=lambda m: m[0]) + recent_league(league)


def club_pair(matches, a, b):
    out = []
    for m in matches:
        if {m[1], m[2]} == {a, b}:
            lane, score = _result(m[3], m[4], 0 if m[1] == a else 1)
            out.append([m[0], lane, score, "", m[3] if m[1] == a else m[4], m[4] if m[1] == a else m[3]])
    return out


def club_seasons(matches, club):
    """{année de fin de saison: [buts marqués, victoires]} en 1re division."""
    out = {}
    for m in matches:
        if club not in (m[1], m[2]) or (len(m) > 6 and m[6] != "1"):
            continue
        gf, ga = (m[3], m[4]) if m[1] == club else (m[4], m[3])
        s = out.setdefault(m[5] + 1, [0, 0])
        s[0] += gf
        s[1] += gf > ga
    return out


# --------------------------------------------------------------------------- #
# Wikipédia : tableaux
# --------------------------------------------------------------------------- #
class _Tables(HTMLParser):
    """Tableaux « wikitable » -> listes de lignes de cellules (texte, colspan, rowspan) ; notes de bas de page ignorées."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.stack, self.skip, self.cell = [], [], 0, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("sup", "style", "script"):
            self.skip += 1
        elif tag == "table":
            t = {"wiki": "wikitable" in (a.get("class") or ""), "rows": []}
            self.stack.append((t, self.cell))
            self.cell = None
            if t["wiki"]:
                self.tables.append(t)
        elif self.stack and tag == "tr":
            self.stack[-1][0]["rows"].append([])
            self.cell = None
        elif self.stack and tag in ("td", "th"):
            num = lambda k: int(re.sub(r"\D", "", a.get(k) or "") or 1)
            self.cell = [[], num("colspan"), num("rowspan")]
            if not self.stack[-1][0]["rows"]:
                self.stack[-1][0]["rows"].append([])
            self.stack[-1][0]["rows"][-1].append(self.cell)
        elif tag == "br" and self.cell:
            self.cell[0].append(" ")

    def handle_endtag(self, tag):
        if tag in ("sup", "style", "script"):
            self.skip = max(0, self.skip - 1)
        elif tag == "table" and self.stack:
            self.cell = self.stack.pop()[1]
        elif tag in ("td", "th"):
            self.cell = None

    def handle_data(self, data):
        if self.cell is not None and not self.skip:
            self.cell[0].append(data)


def grid(table):
    """Développe colspan / rowspan -> lignes de textes."""
    out, carry = [], {}
    for tr in table["rows"]:
        row, cells, c = [], list(tr), 0
        while cells or c in carry:
            if c in carry:
                n, txt = carry.pop(c)
                row.append(txt)
                if n > 1:
                    carry[c] = (n - 1, txt)
                c += 1
                continue
            parts, cs, rs = cells.pop(0)
            txt = re.sub(r"\s+", " ", "".join(parts)).strip()
            for _ in range(cs):
                row.append(txt)
                if rs > 1:
                    carry[c] = (rs - 1, txt)
                c += 1
        out.append(row)
    return out


def wiki_tables(page, max_age_h=20.0):
    name = "wiki_" + re.sub(r"[^A-Za-z0-9]+", "_", page) + ".json"
    url = WIKI_API + urllib.parse.urlencode({"action": "parse", "page": page, "prop": "text|revid", "format": "json", "redirects": 1})
    d = json.loads(download(url, name, max_age_h))
    if "parse" not in d:
        (CACHE / name).unlink(missing_ok=True)
        raise ValueError(f"page Wikipédia illisible : {page} ({d.get('error', {}).get('info')})")
    p = _Tables()
    p.feed(d["parse"]["text"]["*"])
    return [grid(t) for t in p.tables], d["parse"]["revid"]


# --------------------------------------------------------------------------- #
# Joueurs : buts par saison (clubs) et par année (sélection)
# --------------------------------------------------------------------------- #
NOT_SENIOR = re.compile(r"(\b(B|C|II|III|U-?\d\d|Under-\d\d|Reserves?|Amateure?|Amateurs|Academy|Youth|Olympic|Castilla|Atl[eè]tic|Jong.*)$)"
                        r"|U-?\d\d|under-\d\d|Olympic|\(loan\) B", re.I)
SEASON = re.compile(r"^(\d{4})(?:\s*[–/-]\s*(\d{2,4}))?$")


def _int(txt):
    t = re.sub(r"\[[^\]]*\]", "", txt or "").replace(",", "").replace("+", "").strip()
    if t in ("", "—", "–", "-", "—"):
        return 0
    m = re.match(r"^(\d+)", t)
    if not m:
        raise ValueError(txt)
    return int(m.group(1))


def _year(txt):
    m = SEASON.match(re.sub(r"\[[^\]]*\]", "", txt).strip())
    if not m:
        return None
    y = int(m.group(1))
    if not m.group(2):
        return y
    return y + 1 if int(m.group(2)) % 100 == (y + 1) % 100 else None


def _goals_col(head):
    """Colonne « Goals » du total : la dernière colonne dont l'en-tête est Goals."""
    w = max(len(h) for h in head)
    cols = [i for i in range(w) if any(i < len(h) and h[i].strip().lower() in ("goals", "gls") for h in head)]
    return cols[-1] if cols else None


def player_goals(page, max_age_h=20.0):
    """{"club": [[année, buts, club]], "nation": [[année, buts, sélection]]} (équipes premières, lignes sans but omises),
    ou ValueError si la somme des lignes ne tombe pas sur le total affiché par Wikipédia."""
    tables, rev = wiki_tables(page, max_age_h)
    club = nation = None
    why = []
    for g in tables:
        if len(g) < 4:
            continue
        head = [r for r in g[:3] if any(c.strip().lower() in ("goals", "gls", "season", "year", "club") for c in r)]
        if not head:
            continue
        flat = [c.strip().lower() for r in head for c in r]
        col = _goals_col(head)
        if col is None or not ({"season", "year"} & set(flat)):
            continue
        is_club = "season" in flat and "club" in flat
        is_nation = not is_club and "year" in flat and any(x in flat for x in ("team", "national team", "country"))
        if (is_club and club) or (is_nation and nation) or not (is_club or is_nation):
            continue
        ycol = next(i for i in range(len(head[0])) for h in head if i < len(h) and h[i].strip().lower() == ("season" if is_club else "year"))
        years, total_all, grand, sub, try_err = [], 0, None, 0, None
        for r in g:
            if len(r) <= max(col, ycol):
                continue
            first = r[0].strip().lower()
            y = _year(r[ycol])
            try:
                if y and not first.startswith(("total", "career")):
                    v = _int(r[col])
                    total_all += v
                    if not NOT_SENIOR.search(r[0]) and v:
                        years.append([y, v, re.sub(r"\s*(\[[^\]]*\]|\(loan\))", "", r[0]).strip()])
                elif first.startswith("career") or first in ("total", "totals"):
                    grand = _int(r[col])
                elif re.match(r"^(total|career total)", r[ycol].strip().lower()):
                    sub += _int(r[col])
            except ValueError as e:
                try_err = str(e)
        if grand is None and is_nation and sub:
            grand = sub
        kind = "clubs" if is_club else "sélection"
        if try_err or grand is None or grand != total_all or not years:
            why.append(f"{kind} : somme {total_all}, total affiché {grand}{' (' + try_err + ')' if try_err else ''}")
            continue
        if is_club:
            club = years
        else:
            nation = years
    if not club and not nation:
        raise ValueError("; ".join(why) or "aucun tableau de buts")
    return {"club": club, "nation": nation, "rev": rev, "why": why}


def today():
    return datetime.now().strftime("%Y-%m-%d")
