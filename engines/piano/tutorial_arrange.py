"""
tutorial_arrange.py — Transforme n'importe quel MIDI de la bibliothèque en version FACILE pour débutant :
  main droite = la mélodie seule (une note à la fois),
  main gauche = la fondamentale et la quinte de l'accord (notes longues, régulières),
le tout transposé pour jouer presque uniquement sur les touches blanches, sur un petit clavier.

Les temps de sortie sont en secondes, sur un tempo régulier (celui du morceau, ralenti si besoin).
"""
import bisect
from dataclasses import dataclass, field

import numpy as np

import piano_midi
from piano_midi import Note

BLACK = {1, 3, 6, 8, 10}
RH_FLOOR = 60            # la mélodie reste au-dessus du do central
LH_HIGH, LH_LOW = 48, 41 # fondamentales de la main gauche : à partir de do3 (petit clavier) ou de fa2 (mélodie grave)
CHORDS = {"": (0, 4, 7), "m": (0, 3, 7)}


@dataclass
class Easy:
    notes: list                      # Note (hand 0 = mélodie, 1 = accompagnement), temps en secondes depuis 0
    beats: list                      # temps (secondes)
    bars: list                       # débuts de mesure (secondes)
    chords: list = field(default_factory=list)   # (début, fin, nom) des accords
    length: float = 0.0
    transpose: int = 0
    black_ratio: float = 0.0
    bpm: float = 0.0
    grid_ok: bool = True
    info: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# Mélodie : la voix du dessus, sans les notes d'accompagnement
# --------------------------------------------------------------------------- #
def _groups(notes, tol=0.045):
    out, cur = [], []
    for n in sorted(notes, key=lambda n: n.start):
        if cur and n.start - cur[0].start > tol:
            out.append(cur)
            cur = []
        cur.append(n)
    if cur:
        out.append(cur)
    return out


def extract_melody(notes, beat):
    """Ligne du dessus : on ignore ce qui est joué SOUS une note de mélodie encore tenue."""
    tops = []
    for g in _groups(notes):
        n = max(g, key=lambda n: n.pitch)
        tops.append(Note(min(x.start for x in g), n.end, n.pitch, n.velocity, n.track, 0))
    if not tops:
        return []
    starts = np.array([n.start for n in tops])
    pitches = np.array([n.pitch for n in tops], float)
    keep = []
    for i, n in enumerate(tops):
        lo, hi = np.searchsorted(starts, [n.start - 2.2 * beat, n.start + 2.2 * beat])
        around = pitches[lo:hi]
        ref = np.percentile(around, 70)
        # bien plus bas que la ligne chantée autour = accord ou arpège de remplissage
        if len(around) >= 4 and n.pitch < ref - 9:
            continue
        if keep:
            p = keep[-1]
            held = p.end - n.start                       # la note précédente sonne encore
            if held > 0.18 * beat and n.pitch <= p.pitch - 3:
                continue
        keep.append(n)
    return keep


def _simplify(mel, beat):
    """Enlève les notes d'ornement (trop rapides pour un débutant) et allonge les notes en legato."""
    min_gap = max(0.13, 0.22 * beat)
    out = []
    for n in mel:
        if out and n.start - out[-1].start < min_gap:
            p = out[-1]
            strong = lambda x: (abs(x.start / beat - round(x.start / beat)) < 0.08) * 0.5 + (x.end - x.start) / beat
            if strong(n) > strong(p) + 0.2:
                out[-1] = n
            continue
        out.append(n)
    for a, b in zip(out, out[1:] + [None]):
        nxt = b.start if b else a.end + beat
        want = max(a.end, a.start + 0.45 * beat)
        if nxt - want < 0.55 * beat:                     # petit silence : on lie à la note suivante
            want = nxt
        a.end = min(want, nxt, a.start + 4 * beat)
    return out


# --------------------------------------------------------------------------- #
# Accords
# --------------------------------------------------------------------------- #
def _major_key(notes):
    """Tonique de la gamme majeure qui contient le plus de notes (mineur relatif compris)."""
    w = np.zeros(12)
    for n in notes:
        w[n.pitch % 12] += min(2.0, n.end - n.start)
    return max(range(12), key=lambda k: sum(w[(k + d) % 12] for d in (0, 2, 4, 5, 7, 9, 11)) + 0.02 * w[k])


def chord_scores(notes, t0, t1, key):
    """Note de chaque accord parfait entre t0 et t1 (None si rien n'est joué)."""
    w = np.zeros(12)
    low = None
    for n in notes:
        ov = min(n.end, t1) - max(n.start, t0)
        if ov <= 0.02:
            continue
        w[n.pitch % 12] += ov * (1.6 if n.hand == 1 else 0.7)
        if n.hand == 1 and n.start < t0 + 0.4 * (t1 - t0) and (low is None or n.pitch < low):
            low = n.pitch
    if w.sum() <= 0:
        return None
    w = np.sqrt(w / w.max())
    scale = {(key + d) % 12 for d in (0, 2, 4, 5, 7, 9, 11)}
    out = {}
    for root in range(12):
        for kind, iv in CHORDS.items():
            tones = [(root + i) % 12 for i in iv]
            s = 1.1 * w[tones[0]] + w[tones[1]] + 0.9 * w[tones[2]]
            s -= 0.30 * (w.sum() - sum(w[t] for t in tones))
            s -= 0.55 * sum(t not in scale for t in tones)
            if low is not None and low % 12 == root:
                s += 0.9
            out[(root, kind)] = s
    return out


def find_chords(notes, bars, per_bar, key):
    """Un accord par mesure, deux seulement si l'harmonie change nettement au milieu."""
    out, last = [], None
    two = per_bar >= 4 and per_bar % 2 == 0
    for b in bars:
        whole = chord_scores(notes, b, b + per_bar, key)
        if not whole:
            if last:
                out.append([b, b + per_bar, last])
            continue
        best = max(whole, key=whole.get)
        parts = None
        if two:
            h = per_bar / 2
            s1, s2 = chord_scores(notes, b, b + h, key), chord_scores(notes, b + h, b + per_bar, key)
            if s1 and s2:
                c1, c2 = max(s1, key=s1.get), max(s2, key=s2.get)
                relative = len({(c1[0] + i) % 12 for i in CHORDS[c1[1]]} & {(c2[0] + i) % 12 for i in CHORDS[c2[1]]})
                gain = s1[c1] + s2[c2] - s1[best] - s2[best]
                if c1 != c2 and gain > (1.5 if relative >= 2 else 0.9):
                    parts = (c1, c2, h)
        if parts:
            out.append([b, b + parts[2], parts[0]])
            out.append([b + parts[2], b + per_bar, parts[1]])
            last = parts[1]
        else:
            out.append([b, b + per_bar, best])
            last = best
    return out


# --------------------------------------------------------------------------- #
# Arrangement complet
# --------------------------------------------------------------------------- #
def _grid_quality(notes, beats):
    """Part des attaques proches d'une double croche ou d'un triolet (les MIDI « joués » ne tombent pas dessus)."""
    b = np.array(beats)
    err = []
    for n in notes:
        i = bisect.bisect_right(beats, n.start + 1e-6) - 1
        if i < 0 or i + 1 >= len(b):
            continue
        f = (n.start - b[i]) / max(1e-6, b[i + 1] - b[i])
        err.append(min(abs(f * 4 - round(f * 4)) / 4, abs(f * 3 - round(f * 3)) / 3) < 0.035)
    return float(np.mean(err)) if err else 0.0


def _to_beats(t, beats):
    i = min(max(bisect.bisect_right(beats, t + 1e-6) - 1, 0), len(beats) - 2)
    return i + (t - beats[i]) / max(1e-6, beats[i + 1] - beats[i])


def arrange(song, max_seconds=110.0, min_seconds=60.0, slow=0.92, start="auto", ending=True, gentle=True, double=False):
    """
    Version facile du passage le plus connu de `song` (refrain d'abord).
    ending : accord final tenu ; gentle : main gauche allégée sur les premières mesures.
    """
    if start == "auto":
        s0, s1, reason = piano_midi.choose_excerpt(song, max_seconds * slow, min_seconds=min(min_seconds, 45))
        first = song.notes[0].start
        if 0 < s0 - first < 12:                            # le passage connu est presque au début : on part du début
            s0, s1, reason = first, min(song.length, first + max_seconds * slow), "début du morceau"
    else:
        s0, reason = float(start), "début imposé"
        s1 = min(song.length, s0 + max_seconds * slow)
    beats = list(song.beats)
    step = float(np.median(np.diff(beats))) if len(beats) > 2 else 0.5
    while beats[-1] < song.length + 8 * step:
        beats.append(beats[-1] + step)
    if double:                                             # mélodie écrite en doubles croches (Für Elise) : le temps devient la croche
        beats = sorted(beats + [(a + b) / 2 for a, b in zip(beats, beats[1:])])
        step /= 2
    grid = _grid_quality([n for n in song.notes if s0 <= n.start < s1], beats)

    # --- tout passe en temps musical (unité : la noire), départ sur le 1er temps de la mesure
    bar_i = max(0, bisect.bisect_right(song.bars, s0 + 0.02) - 1)
    b0 = _to_beats(song.bars[bar_i], beats)
    first = _to_beats(s0, beats)
    lift = 0.0
    if first - b0 > 0.02:                                  # l'extrait commence par une levée
        lift = first - b0
    bar_beats = [round(_to_beats(b, beats) - b0, 3) for b in song.bars if b >= song.bars[bar_i] - 1e-3]
    b_end = _to_beats(s1, beats) - b0
    spans = np.diff([b for b in bar_beats if b <= b_end + 8])
    per_bar = int(round(float(np.median(spans)))) if len(spans) else 4

    src = []
    for n in song.notes:
        if not (s0 - 0.03 <= n.start < s1 - 0.02):
            continue
        a, b = _to_beats(n.start, beats) - b0, _to_beats(n.end, beats) - b0
        src.append(Note(a, max(b, a + 0.1), n.pitch, n.velocity, n.track, n.hand))

    # tempo : un peu plus lent que l'original, et jamais assez rapide pour paniquer un débutant
    beat_s = step / slow
    rh = [n for n in src if n.hand == 0]
    mel = _simplify(extract_melody(rh, 1.0), 1.0)
    if grid > 0.8:
        for n in mel:
            f = n.start * 4
            q = round(f) / 4 if abs(f - round(f)) <= 0.16 else n.start
            n.end = max(n.end, q + 0.2)
            n.start = q
    if len(mel) < 12:
        raise ValueError("mélodie introuvable dans ce fichier")
    for a, b in zip(mel, mel[1:]):
        a.end = min(a.end, b.start)
    mel = [n for n in mel if n.end - n.start > 0.08]
    rate = len(mel) / max(1e-6, (mel[-1].end - mel[0].start) * beat_s)
    if rate > 2.6:
        beat_s *= min(1.22, rate / 2.6)

    # --- accords
    key = _major_key(src)
    bars = [b for b in bar_beats if b < b_end - 0.25]
    chords = find_chords(src, bars, per_bar, key)

    # --- tonalité la plus simple : le moins de touches noires possible
    best = None
    for tr in range(-6, 6):
        bl = sum((n.pitch + tr) % 12 in BLACK for n in mel) * 2
        for a, b, (root, _) in chords:
            bl += (root + tr) % 12 in BLACK
            bl += (root + 7 + tr) % 12 in BLACK
        cost = (bl, abs(tr))
        if best is None or cost < best[0]:
            best = (cost, tr)
    tr = best[1]

    # --- mélodie : octave entière choisie pour rester juste au-dessus du do central
    p = np.array([n.pitch + tr for n in mel])
    shift = 0
    while np.percentile(p + shift, 6) < RH_FLOOR:
        shift += 12
    while np.percentile(p + shift, 6) >= RH_FLOOR + 12:
        shift -= 12
    out = []
    for n in mel:
        q = n.pitch + tr + shift
        if q < RH_FLOOR - 3:
            q += 12
        out.append(Note(n.start, n.end, int(q), 92, 0, 0))
    ceil = int(np.percentile([n.pitch for n in out], 97))
    for n in out:                                          # envolée isolée d'une octave : on la replie
        while n.pitch > max(ceil, RH_FLOOR + 17) + 2:
            n.pitch -= 12

    # --- main gauche : les doigts restent en place sur l'accord (fondamentale, quinte, tierce, quinte) ;
    #     les premières mesures sont encore plus simples (deux notes par mesure)
    def left_hand(lo, closed):
        notes, clash = [], 0
        rhs = [n for n in out if n.hand == 0]
        for a, b, (root, kind) in chords:
            r = (root + tr) % 12
            low = lo + (r - lo) % 12
            third, fifth = low + (3 if kind == "m" else 4), low + 7
            if closed:                                      # accord replié dans une seule octave (renversements)
                third, fifth = lo + (third - lo) % 12, lo + (fifth - lo) % 12
            dur = b - a
            simple = gentle and len(bars) >= 16 and a < bars[4] - 0.01
            if per_bar == 3 and dur >= 2.9:
                seq = [(0, low)] if simple else [(0, low), (1, third), (2, fifth)]
            elif dur >= 3.9:
                seq = [(0, low), (2, fifth)] if simple else [(0, low), (1, fifth), (2, third), (3, fifth)]
            elif dur >= 1.9:
                seq = [(0, low)] if simple else [(0, low), (1, fifth)]
            else:
                seq = [(0, low)]
            total = max(1, round(dur))
            unit = dur / total
            for i, (o, pitch) in enumerate(seq):
                t, e = a + o * unit, a + (seq[i + 1][0] if i + 1 < len(seq) else total) * unit
                if t >= b_end - 0.1:
                    break
                above = [m.pitch for m in rhs if m.start < e - 0.02 and m.end > t + 0.02]
                if above and min(above) <= pitch + 1:       # la mélodie passe par là : on garde la note grave
                    clash += 1
                    pitch = low
                    if min(above) <= pitch + 1:
                        continue
                notes.append(Note(t, min(e, b), int(pitch), 70, 1, 1))
        return notes, clash / max(1, len(notes))

    for lh in ((LH_HIGH, False), (LH_HIGH, True), (LH_LOW, False)):     # du clavier le plus petit au plus large
        left, clash = left_hand(*lh)
        if clash <= 0.12:
            break
    lh_lo = min(n.pitch for n in left)
    out += left
    names = [(a, b, (root + tr) % 12, kind) for a, b, (root, kind) in chords]

    # vraie fin : la tonique tenue aux deux mains, sur le temps fort suivant
    tonic_end = max(b_end, chords[-1][1])
    home = (key + tr) % 12
    if chords[-1][2][1] == "m" and (chords[-1][2][0] + tr) % 12 == (home + 9) % 12:
        home = (home + 9) % 12
    out = [n for n in out if n.start < tonic_end - 0.05]
    for n in out:
        n.end = min(n.end, tonic_end)
    last_rh = max((n for n in out if n.hand == 0), key=lambda n: n.start)
    end_rh = min((q for q in range(RH_FLOOR, RH_FLOOR + 20) if q % 12 == home), key=lambda q: abs(q - last_rh.pitch))
    base = LH_HIGH if lh_lo >= LH_HIGH else LH_LOW
    low = base + (home - base) % 12
    hold = min(4.0, 3.2 / beat_s)
    for pitch, hand in () if not ending else ((low, 1), (low + 7, 1), (end_rh, 0)):
        if hand == 1 and pitch >= end_rh:
            continue
        out.append(Note(tonic_end, tonic_end + hold, int(pitch), 70, hand, hand))
    if ending:
        names.append((tonic_end, tonic_end + hold, home, ""))

    clean = out

    # --- retour en secondes
    t_first = min(n.start for n in clean)
    sec = lambda b: (b - t_first) * beat_s
    for n in clean:
        n.start, n.end = sec(n.start), sec(n.end)
    clean.sort(key=lambda n: (n.start, n.pitch))
    _dynamics(clean, [sec(b) for b in bars], beat_s)
    length = max(n.end for n in clean)
    black = float(np.mean([n.pitch % 12 in BLACK for n in clean]))
    return Easy(notes=clean,
                beats=[sec(x) for x in np.arange(0, b_end + 1) if sec(x) >= -0.01],
                bars=[sec(b) for b in bars if sec(b) >= -0.01],
                chords=[(sec(a), sec(b), r, k) for a, b, r, k in names],
                length=length, transpose=tr, black_ratio=black, bpm=60.0 / beat_s, grid_ok=grid > 0.6,
                info={"excerpt": [s0, s1], "reason": reason, "grid": round(grid, 2), "per_bar": per_bar,
                      "lift": round(lift, 2), "melody": len(mel), "bass": sum(n.hand for n in clean), "clash": round(clash, 2), "left": lh})


def _dynamics(notes, bars, beat):
    """Toucher d'un vrai pianiste : mélodie en avant, phrases qui montent et redescendent."""
    rng = np.random.default_rng(len(notes))
    mel = [n for n in notes if n.hand == 0]
    lo, hi = min(n.pitch for n in mel), max(n.pitch for n in mel)
    for n in notes:
        on_bar = any(abs(n.start - b) < 0.03 for b in bars)
        if n.hand == 0:
            v = 80 + 14 * (n.pitch - lo) / max(1, hi - lo) + (4 if on_bar else 0)
        else:
            v = 58 + (7 if on_bar else 0)
        n.velocity = int(np.clip(v + rng.normal(0, 2.0), 40, 108))


# --------------------------------------------------------------------------- #
# Shorts : une phrase qui se termine bien et reboucle, et sa version difficile
# --------------------------------------------------------------------------- #
def phrase(easy, shortest, longest, max_keys=99):
    """
    Coupe `easy` (arrangé sans accord final) à la barre de mesure où la mélodie respire ou se répète.
    Retourne (Easy dont length = durée de la boucle, note de qualité 0..1) ou (None, 0).
    """
    mel = [n for n in easy.notes if n.hand == 0]
    beat = 60.0 / easy.bpm
    best = (None, -9.0)
    for k, cut in enumerate(easy.bars[1:] + [easy.length], 1):
        if not shortest <= cut <= longest:
            continue
        inside = [n for n in mel if n.start < cut - 0.05]
        after = [n for n in mel if n.start >= cut - 0.05]
        if len(inside) < 8 or len({n.pitch for n in inside}) > max_keys:
            continue
        gaps = np.diff([n.start for n in inside] + [cut])
        rate = len(inside) / cut
        score = min(3.0, (cut - inside[-1].start) / beat) * 0.30                   # la phrase finit sur une respiration
        score += 0.5 if k % 4 == 0 else 0.2 if k % 2 == 0 else 0.0
        same = [a.pitch == b.pitch for a, b in zip(after[:5], inside[:5])]
        score += 0.7 * (sum(same) / 5)                                             # la suite recommence pareil : vraie boucle
        score -= 0.5 * max(0.0, float(gaps.max()) / beat - 4)                      # pas de trou
        score -= 0.6 * max(0.0, 1.2 - rate) + 0.4 * max(0.0, rate - 3.2)           # ni vide, ni trop rapide
        score += 0.25 * min(1.0, len({n.pitch for n in inside}) / 5)
        if score > best[1]:
            best = (cut, score)
    if best[0] is None:
        return None, 0.0
    cut = best[0]
    notes = [Note(n.start, min(n.end, cut), n.pitch, n.velocity, n.track, n.hand) for n in easy.notes if n.start < cut - 0.05]
    out = Easy(notes=notes, beats=[b for b in easy.beats if b < cut - 0.01], bars=[b for b in easy.bars if b < cut - 0.01],
               chords=[(a, min(b, cut), r, k) for a, b, r, k in easy.chords if a < cut - 0.05], length=cut,
               transpose=easy.transpose, black_ratio=float(np.mean([n.pitch % 12 in BLACK for n in notes])), bpm=easy.bpm,
               grid_ok=easy.grid_ok, info=easy.info)
    return out, float(np.clip(best[1] / 2.2, 0, 1))


def pro_version(easy):
    """Même phrase, version brillante : mélodie harmonisée en double note, main gauche deux fois plus rapide."""
    beat = 60.0 / easy.bpm
    out = []
    chord_at = lambda t: next((c for c in easy.chords if c[0] - 0.01 <= t < c[1]), easy.chords[-1])
    for n in easy.notes:
        if n.hand == 1:
            continue
        out.append(Note(n.start, n.end, n.pitch, min(112, n.velocity + 5), 0, 0))
        _, _, root, kind = chord_at(n.start)
        tones = {(root + i) % 12 for i in CHORDS[kind]}
        under = [q for q in range(n.pitch - 3, n.pitch - 10, -1) if q % 12 in tones]
        if under and n.end - n.start > 0.35 * beat:
            out.append(Note(n.start, n.end, under[0], 70, 0, 0))
    lo, closed = easy.info["left"]
    rhs = list(out)
    for a, b, root, kind in easy.chords:
        low = lo + (root - lo) % 12
        seq = [low, low + 7, low + (3 if kind == "m" else 4), low + 7]
        if closed:
            seq = [lo + (q - lo) % 12 for q in seq]
        step, i, t = beat / 2, 0, a
        while t < b - 0.05:
            pitch = seq[i % 4]
            if not any(m.start < t + step - 0.02 and m.end > t + 0.02 and m.pitch <= pitch + 1 for m in rhs):
                out.append(Note(t, min(b, t + step), pitch, 72 if i % 4 == 0 else 60, 1, 1))
            t += step
            i += 1
    out.sort(key=lambda n: (n.start, n.pitch))
    return Easy(notes=out, beats=easy.beats, bars=easy.bars, chords=easy.chords, length=easy.length, transpose=easy.transpose,
                black_ratio=easy.black_ratio, bpm=easy.bpm, grid_ok=easy.grid_ok, info=easy.info)


def pedal_for(easy):
    """Pédale reprise à chaque accord (liant sans mélanger les harmonies)."""
    ev = []
    for a, b, *_ in easy.chords:
        ev.append((max(0.0, a - 0.01), 0))
        ev.append((max(0.0, a) + 0.07, 100))
    ev.append((easy.length + 2.4, 0))
    return sorted(ev)
