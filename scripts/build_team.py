"""
build_team.py — Cartes de joueurs de « Build your team » (vidéos longues à pochettes, youtube_avantfoot).

Usage (depuis la racine du projet, sur le PC : le détourage n'est pas installé sur le VPS) :
    python scripts/build_team.py photos [--only "Cafu"]   fiche + photo libre détourée de chaque joueur de data/build_team/players.json
    python scripts/build_team.py clubs                    club actuel des joueurs en activité (1re phrase de Wikipédia) : à relancer après chaque mercato
    python scripts/build_team.py sheet                    planche de contrôle des photos (output/tests/build_team_sheet_*.jpg)
    python scripts/build_team.py check                    joueurs utilisables par poste, champs manquants

Résultat : data/build_team/cards.json + assets/build_team/players/<QID>.webp (buste 600 x 640, visage toujours au même endroit).
Photos : Wikimedia Commons, licences libres uniquement ; l'auteur et la licence vont dans la description de la vidéo.
"""
import collections
import json
import re
import sys
import time
import zlib
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE_DIR / "app"))
sys.path.append(str(BASE_DIR / "scripts"))
import football_data  # noqa: E402

DATA = BASE_DIR / "data" / "build_team"
PLAYERS, CARDS = DATA / "players.json", DATA / "cards.json"
PHOTOS = BASE_DIR / "assets" / "build_team" / "players"
QUIZ_DB = BASE_DIR / "data" / "quiz" / "players_db.json"
RACE_DB = BASE_DIR / "data" / "football_timelines" / "players.json"
W, H, FACE_Y, FACE_H = 600, 640, 232, 205      # cadrage : centre du visage, hauteur du visage


def log(*a):
    print(*a, flush=True)


def load(path, key=None):
    d = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return d.get(key, {}) if key else d


def face_box(img):
    """Visage le plus sûr (x, y, largeur, hauteur) en pixels ; mediapipe, installé sur le PC."""
    import mediapipe as mp
    import numpy as np
    from PIL import Image
    flat = Image.new("RGB", img.size, (120, 124, 130))
    flat.paste(img, mask=img.getchannel("A"))
    x = np.array(flat)
    for model in (1, 0):
        with mp.solutions.face_detection.FaceDetection(model_selection=model, min_detection_confidence=0.3) as fd:
            r = fd.process(x)
        if r.detections:
            b = max(r.detections, key=lambda d: d.score[0]).location_data.relative_bounding_box
            return b.xmin * img.width, b.ymin * img.height, b.width * img.width, b.height * img.height
    return None


def save_bust(cut, qid):
    """Buste recadré : le visage a la même taille et la même place sur toutes les cartes."""
    from PIL import Image
    box = face_box(cut)
    if not box or box[3] < 45:
        return "visage introuvable ou trop petit"
    cx, cy = box[0] + box[2] / 2, box[1] + box[3] / 2
    k = FACE_H / box[3]
    if FACE_Y + (cut.height - cy) * k < H:                     # photo coupée trop haut : on agrandit jusqu'au bas de la carte
        k = min((H - FACE_Y) / max(1.0, cut.height - cy), k * 1.45)
    big = cut.resize((max(1, round(cut.width * k)), max(1, round(cut.height * k))), Image.LANCZOS)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    y = round(FACE_Y - cy * k)
    if y + big.height < H:
        y = H - big.height
    out.paste(big, (round(W / 2 - cx * k), y))
    PHOTOS.mkdir(parents=True, exist_ok=True)
    out.save(PHOTOS / f"{qid}.webp", quality=88, method=6)
    return None


def current_club(claims, Q):
    """Club actuel d'après Wikidata : dernier contrat sans date de fin (équipes nationales et réserves exclues)."""
    best = None
    for s in claims.get("P54", []):
        v, q = Q.val(s["mainsnak"]), s.get("qualifiers", {})
        start = Q.wd_time(q, "P580")
        if v and start and Q.wd_time(q, "P582") is None:             # « aucune valeur » = contrat en cours
            best = max(best or (0, ""), (start, v["id"]))
    return best[1] if best else None


def prefetch(todo, known, Q):
    """Fiches Wikidata et infos des photos en quelques requêtes groupées (Wikimedia bloque vite les requêtes une par une)."""
    import html
    import urllib.parse
    ents, by_name, infos = {}, {}, {}

    def get(tag, **kw):
        url = kw.pop("api", Q.WD) + "?" + urllib.parse.urlencode(dict(kw, format="json"))
        return Q.http_json(url, f"bt_{tag}_{zlib.crc32(url.encode())}.json")

    def fetch(ids, props="labels|claims"):
        ids = [i for i in dict.fromkeys(ids) if i and i not in ents]
        for k in range(0, len(ids), 50):
            ents.update(get("ids", action="wbgetentities", ids="|".join(ids[k:k + 50]), props=props, languages="en").get("entities", {}))
    ask = [e for e in todo if not e.get("qid") and e["name"] not in known]
    for k in range(0, len(ask), 50):
        part = ask[k:k + 50]
        res = get("titles", action="wbgetentities", sites="enwiki", titles="|".join(e.get("wiki") or e["name"] for e in part),
                  props="labels|claims|descriptions|sitelinks", sitefilter="enwiki", languages="en").get("entities", {})
        for q, ent in res.items():
            desc = (ent.get("descriptions", {}).get("en") or {}).get("value", "").lower()
            title = (ent.get("sitelinks", {}).get("enwiki") or {}).get("title")
            e = next((e for e in part if (e.get("wiki") or e["name"]) == title), None)
            if e and ("football" in desc or "soccer" in desc):
                by_name[e["name"]] = q
                ents[q] = ent
    fetch([e.get("qid") or known.get(e["name"]) for e in todo])
    mine = [ents[q] for q in [e.get("qid") or known.get(e["name"]) or by_name.get(e["name"]) for e in todo] if q in ents]
    fetch([Q.val(s["mainsnak"])["id"] for x in mine for p in ("P1532", "P27") for s in x["claims"].get(p, [])[:1] if Q.val(s["mainsnak"])]
          + [current_club(x["claims"], Q) for x in mine])
    names = list(dict.fromkeys(Q.val(s["mainsnak"]) for x in mine for s in x["claims"].get("P18", [])[:3] if Q.val(s["mainsnak"])))
    strip = lambda m, k: html.unescape(re.sub(r"<[^>]+>", "", (m.get(k) or {}).get("value", ""))).strip()      # noqa: E731
    for k in range(0, len(names), 40):
        d = get("img", api=Q.COMMONS, action="query", titles="|".join("File:" + n for n in names[k:k + 40]), prop="imageinfo",
                iiprop="url|extmetadata|size", iiurlwidth=960, iiextmetadatafilter="LicenseShortName|Artist|Credit")
        back = {n["to"]: n["from"] for n in d.get("query", {}).get("normalized", [])}
        for pg in d.get("query", {}).get("pages", {}).values():
            i = (pg.get("imageinfo") or [{}])[0]
            m = i.get("extmetadata", {})
            infos[back.get(pg["title"], pg["title"])[5:]] = {"thumb": i.get("thumburl"), "orig": i.get("url"), "size": i.get("size", 0), "page": i.get("descriptionurl"),
                                                             "license": strip(m, "LicenseShortName"), "artist": strip(m, "Artist") or strip(m, "Credit")}
    log(f"{len(mine)} fiches, {len(infos)} photos décrites, à chercher une par une : {[e['name'] for e in ask if e['name'] not in by_name]}")
    return ents, by_name, infos


def cmd_photos(only=None):
    import quiz_build_players as Q
    from PIL import Image
    Q.CACHE.mkdir(parents=True, exist_ok=True)
    quiz, race, cards = load(QUIZ_DB, "players"), load(RACE_DB), load(CARDS)
    race = race.get("players", race)
    known = {p["name"]: q for q, p in race.items()} | {p["name"]: q for q, p in quiz.items()}
    aliases = json.loads((BASE_DIR / "data" / "team_aliases.json").read_text(encoding="utf-8")).get("wikidata", {})
    bad = []
    have = {c["name"] for q, c in cards.items() if (PHOTOS / f"{q}.webp").exists()}
    ents, by_name, infos = prefetch([e for e in load(PLAYERS, "players") if (e["name"] == only if only else e["name"] not in have)], known, Q)
    one = lambda q: ents.get(q) or Q.entities([q])[q]                                                  # noqa: E731
    here = {p["name"] for p in quiz.values() if p.get("photo")}                       # photos déjà sur le PC d'abord
    for e in sorted(load(PLAYERS, "players"), key=lambda e: (e["name"] not in here, -e["pts"])):
        name = e["name"]
        if only and name != only:
            continue
        old = next((c for c in cards.values() if c["name"] == name), None)
        if old and not only and (PHOTOS / f"{old['qid']}.webp").exists():
            cards[old["qid"]].update(short=e["short"], pos=e["pos"], pts=e["pts"], iso=e.get("iso") or old["iso"])
            Q.ensure_flag(cards[old["qid"]]["iso"])
            if e.get("club"):
                cards[old["qid"]]["club"] = e["club"]
            continue
        try:
            q = e.get("qid") or known.get(name) or by_name.get(name) or Q.search_player(e, False)
            if not q:
                bad.append((name, "introuvable"))
                continue
            claims = one(q)["claims"]
            nat = [Q.val(s["mainsnak"])["id"] for s in (claims.get("P1532") or claims.get("P27") or []) if Q.val(s["mainsnak"])]
            ne = one(nat[0]) if nat else {}
            iso = Q.ISO_OVERRIDE.get(nat[0]) if nat else None
            iso = iso or next((Q.val(s["mainsnak"]).lower() for s in ne.get("claims", {}).get("P297", []) if Q.val(s["mainsnak"])), None)
            if nat and nat[0] == "Q713750":                                  # Allemagne de l'Ouest
                iso = "de"
            iso = e.get("iso") or iso                                                # iso = sélection corrigée à la main
            club = e.get("club")
            if not club and "COACH" not in e["pos"]:
                cq = current_club(claims, Q)
                if cq:
                    club = Q.club_key(Q.label(one(cq)), cq, aliases)
            cut, credit = None, None
            if quiz.get(q, {}).get("photo") and not e.get("photo"):          # photo = fichier Commons choisi à la main
                im = Image.open(BASE_DIR / "assets" / "quiz" / quiz[q]["photo"]).convert("RGB")
                a = Image.open(BASE_DIR / "assets" / "quiz" / quiz[q]["photo"].replace(".jpg", "_alpha.png")).convert("L")
                im.putalpha(a)
                cut, credit = im, quiz[q]["credit"]
            for fname in ([] if cut else [e["photo"]] if e.get("photo") else [Q.val(st["mainsnak"]) for st in claims.get("P18", [])[:3]]):
                info = infos.get(fname) or (Q.commons_file_info(fname, 960, False) if fname else {})
                if not info.get("orig") or not Q.FREE_LICENSE.search(info.get("license", "")):
                    continue
                cut = Q.cutout(Q.shrink(Q.http_bytes(info["orig"] if info.get("size", 0) < 25_000_000 else info["thumb"])))
                time.sleep(2.5)
                if cut is not None:
                    credit = {"author": info["artist"][:120], "license": info["license"], "url": info["page"]}
                    break
            if cut is None:
                bad.append((name, f"pas de photo libre ({q})"))
                continue
            why = save_bust(cut, q)
            if why:
                bad.append((name, f"{why} ({q})"))
                continue
            birth = Q.val(claims["P569"][0]["mainsnak"])["time"][1:5] if claims.get("P569") else ""
            cards[q] = {"qid": q, "name": name, "short": e["short"], "pos": e["pos"], "pts": e["pts"], "club": club, "iso": iso,
                        "nation": Q.label(ne), "birth": birth, "credit": credit and {k: credit.get(k) for k in ("author", "license", "url")}}
            if iso:
                Q.ensure_flag(iso)
            log(f"✓ {name:26} {q:10} {birth} {Q.label(ne)[:16]:16} {club}")
        except Exception as ex:
            bad.append((name, f"erreur : {ex}"))
        CARDS.write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    names = {e["name"] for e in load(PLAYERS, "players")}
    cards = {q: c for q, c in cards.items() if c["name"] in names}
    CARDS.write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    for n, w in bad:
        log(f"✗ {n} : {w}")
    log(f"{len(cards)} cartes, {len(bad)} manquantes")


CLUB_RE = re.compile(r"\b(?:club|side)s? ([A-Z0-9][^,.]*?)(?=,| and | on loan|\.| where| as | in \d|$)")
CLUB_KEYS = {"Tottenham Hotspur": "tottenham", "Inter Milan": "inter", "Athletic Bilbao": "athletic club", "Wolverhampton Wanderers": "wolves"}


def cmd_clubs():
    """Écusson des joueurs en activité : club cité au début de leur page Wikipédia (aucun si l'on n'a pas le logo)."""
    import quiz_build_players as Q
    import urllib.parse
    import urllib.request
    cards = load(CARDS)
    mine = {c["name"]: c for c in cards.values()}
    todo = [e for e in load(PLAYERS, "players") if e["name"] in mine and not e.get("club") and "COACH" not in e["pos"]]
    for k in range(0, len(todo), 20):
        part = todo[k:k + 20]
        url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(dict(
            action="query", prop="extracts", exintro=1, explaintext=1, exsentences=2, exlimit=20, redirects=1, format="json",
            titles="|".join(e.get("wiki") or e["name"] for e in part)))
        with urllib.request.urlopen(urllib.request.Request(url, headers=Q.UA), timeout=60) as r:
            d = json.load(r)["query"]
        back = {x["from"]: x["to"] for x in d.get("normalized", []) + d.get("redirects", [])}
        pages = {x["title"]: x.get("extract", "") for x in d["pages"].values()}
        for e in part:
            t = e.get("wiki") or e["name"]
            for _ in range(3):
                t = back.get(t, t)
            x = re.sub(r"\([^)]*\)", "", pages.get(t, "")).replace("\n", " ")
            if "football" not in x and "soccer" not in x:
                log(f"✗ {e['name']} : page « {t} » à préciser (champ wiki)")
                continue
            m = None if " former " in x.split(".")[0] else CLUB_RE.search(x)
            name = m.group(1).strip() if m else None
            key = name and (CLUB_KEYS.get(name) or football_data.resolve_key(name))
            key = key if key and football_data.team_info(key).get("logo") else None
            c = mine[e["name"]]
            if key != c["club"] or not key:
                log(f"{e['name']:24} {c['club']} -> {key}   ({name})")
            c["club"] = key
        time.sleep(1.5)
    CARDS.write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")


def cmd_sheet():
    from PIL import Image, ImageDraw, ImageFont
    cards = sorted(load(CARDS).values(), key=lambda c: (c["pos"][0], -c["pts"], c["name"]))
    font = ImageFont.truetype(str(BASE_DIR / "assets" / "fonts" / "Poppins-SemiBold.ttf"), 15)
    for n in range(0, len(cards), 84):
        im = Image.new("RGB", (14 * 130, 6 * 170), (36, 92, 66))
        d = ImageDraw.Draw(im)
        for i, c in enumerate(cards[n:n + 84]):
            x, y = i % 14 * 130, i // 14 * 170
            p = Image.open(PHOTOS / f"{c['qid']}.webp").resize((126, 134))
            im.paste(p, (x, y), p)
            d.text((x + 2, y + 134), f"{c['pos'][0]} {c['pts']} {c['short'][:13]}", font=font, fill="white")
            d.text((x + 2, y + 150), f"{c['iso']} {str(c['club'])[:13]}", font=font, fill=(255, 220, 90))
        out = BASE_DIR / "output" / "tests" / f"build_team_sheet_{n // 84}.jpg"
        out.parent.mkdir(parents=True, exist_ok=True)
        im.save(out, quality=90)
        log(out)


def cmd_check():
    cards, n = load(CARDS), 0
    by = collections.defaultdict(list)
    for q, c in cards.items():
        if not (PHOTOS / f"{q}.webp").exists() or not c.get("iso") or not c.get("credit"):
            log("✗", c["name"], "photo, drapeau ou crédit manquant")
            n += 1
        if c.get("club") and not football_data.resolve_key(c["club"]):
            log("✗", c["name"], "club inconnu", c["club"])
            n += 1
        for p in c["pos"]:
            by[p].append(c)
    for p, l in by.items():
        log(f"{p:6}{len(l):>3}  " + " ".join(f"{k}pts:{v}" for k, v in sorted(collections.Counter(c["pts"] for c in l).items(), reverse=True)))
    log(f"{len(cards)} cartes, {n} problème(s)")
    return n


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "photos":
        cmd_photos(sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None)
    elif cmd == "clubs":
        cmd_clubs()
    elif cmd == "sheet":
        cmd_sheet()
    else:
        sys.exit(1 if cmd_check() else 0)
