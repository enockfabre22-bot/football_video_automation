"""
hands.py — Des mains qui jouent vraiment : choix des doigts (doigté) puis mouvement, calculés depuis les notes.

1. fingering() : pour chaque note, un doigt (1 = pouce ... 5 = auriculaire). Recherche en faisceau : écartement naturel
   de la main, peu de déplacements, pas deux fois le même doigt de suite, pouce évité sur les touches noires.
2. animate() : position des deux mains à chaque image (paume, 5 bouts de doigts, hauteur), les doigts arrivant
   EXACTEMENT sur leur touche à l'attaque.
3. check() : contrôle chaque attaque (doigt sur la bonne touche, doigts dans l'ordre, longueurs réalistes).

Unités : x = largeurs de touche blanche depuis le la grave (la0 = 0..1) ; y = largeurs de touche blanche depuis le bord
avant du clavier (0) vers le fond (KEY_H). Tout est calculé en « main droite » ; la gauche est son miroir.
"""
import itertools

import numpy as np

KEY_H = 6.0                                       # longueur visible des touches blanches
BLACK_LEN = 0.63                                  # part occupée par les touches noires
BLACK_W = 0.60
BLACK = {1, 3, 6, 8, 10}
SHIFT = {1: -0.10, 3: 0.10, 6: -0.13, 8: 0.0, 10: 0.13}

REST_X = np.array([-2.05, -1.02, 0.0, 0.98, 1.90])          # bouts des doigts, main détendue, par rapport à la paume
REST_Y = np.array([0.95, 1.86, 2.06, 1.90, 1.42])
BLACK_Y = np.array([2.78, 3.05, 3.15, 3.08, 2.92])          # où les doigts appuient sur une touche noire
MAX_SPAN = {(0, 1): 5.2, (0, 2): 6.0, (0, 3): 7.0, (0, 4): 8.7, (1, 2): 2.7, (1, 3): 4.0, (1, 4): 5.4, (2, 3): 2.3,
            (2, 4): 3.9, (3, 4): 2.6}
MIN_SPAN = {(a, b): 0.45 * (b - a) for a in range(5) for b in range(a + 1, 5)}
FIELDS = 5 * 3 + 5                                # par main : 5 x (x, y, z) puis paume x, y, z, présence, énergie


def is_black(p):
    return p % 12 in BLACK


def white_index(p):
    """Nombre de touches blanches entre la0 (21) et p (p blanche) ou sa voisine de gauche (p noire)."""
    q = p - is_black(p)
    octave, deg = divmod(q - 12, 12)
    return octave * 7 + {0: 0, 2: 1, 4: 2, 5: 3, 7: 4, 9: 5, 11: 6}[deg] - 5


def key_x(p):
    return white_index(p) + (1.0 + SHIFT[p % 12] if is_black(p) else 0.5)


# --------------------------------------------------------------------------- #
# Doigté
# --------------------------------------------------------------------------- #
def _groups(notes, tol=0.035):
    out = []
    for n in sorted(notes, key=lambda n: (n.start, n.pitch)):
        if out and n.start - out[-1][0].start <= tol:
            out[-1].append(n)
        else:
            out.append([n])
    return out


def _shape(xs, fs, black):
    """Confort de la main pour des touches xs jouées par les doigts fs : (coût, centre de la paume) ou None si injouable."""
    cost = 0.0
    for (xa, a), (xb, b) in itertools.combinations(zip(xs, fs), 2):
        d = xb - xa
        if d > MAX_SPAN[(a, b)] or d < MIN_SPAN[(a, b)]:
            return None
        if b - a == 1 or (a, b) == (fs[0], fs[-1]):
            e = d - (REST_X[b] - REST_X[a])
            cost += (0.16 if e > 0 else 0.55) * e * e
    wide = len(xs) > 1 and xs[-1] - xs[0] > 5.5
    for f, bl in zip(fs, black):
        cost += (0.0, 0.0, 0.0, 0.12, 0.15)[f]
        if bl:
            cost += (0.15 if wide else 0.75) if f == 0 else (0.05 if wide else 0.35) if f == 4 else 0.0
    return cost, float(np.mean([x - REST_X[f] for x, f in zip(xs, fs)]))


def fingering(notes, mirror, beam=70):
    """
    Retourne [(notes du groupe, doigts 0-4, notes encore tenues {id: doigt})...]. Les notes impossibles à tenir sont lâchées.
    mirror : main gauche (x changé de signe, donc le pouce reste le doigt de gauche dans le calcul).
    """
    sign = -1.0 if mirror else 1.0
    groups = _groups(notes)
    hyps = [(0.0, None, None, {}, ())]            # coût, centre, {touche: doigt} du groupe précédent, tenues {note: doigt}, chemin
    for gi, g in enumerate(groups):
        t = g[0].start
        dt = t - groups[gi - 1][0].start if gi else 9.0
        order = sorted(g, key=lambda n: sign * key_x(n.pitch))
        if len(order) > 5:
            order = order[:2] + order[-3:]
        new = []
        for cost, cx, prev, held, path in hyps:
            alive = {id(n): (n, f) for n, f in held.values() if n.end > t + 0.04 and all(n.pitch != m.pitch for m in order)}
            for drop in range(2):                 # avec les notes tenues, sinon on lâche les anciennes
                keep = {} if drop else alive
                if drop and not alive:
                    break
                free = [f for f in range(5) if f not in {f for _, f in keep.values()}]
                found = False
                for fs in itertools.combinations(free, len(order)):
                    allk = sorted([(sign * key_x(n.pitch), f, is_black(n.pitch)) for n, f in
                                   list(zip(order, fs)) + list(keep.values())])
                    if any(a[1] >= b[1] for a, b in zip(allk, allk[1:])):
                        continue
                    s = _shape([a[0] for a in allk], [a[1] for a in allk], [a[2] for a in allk])
                    if s is None:
                        continue
                    found = True
                    c, x = s
                    wide = allk[-1][0] - allk[0][0] > 5.5                  # octaves : toujours pouce + auriculaire
                    if wide and allk[-1][1] != 4:
                        c += 2.0
                    c += 1.1 * drop
                    if cx is not None:
                        dist = abs(x - cx)
                        c += 0.22 * dist + 0.05 * dist / max(dt, 0.06)
                        for n, f in zip(order, fs):
                            if n.pitch in prev:
                                c += 0.0 if prev[n.pitch] == f else 0.25
                            elif f in prev.values() and dt < 0.45 and not wide:
                                c += 1.3 if dt < 0.22 else 0.7
                    h = dict(keep)
                    h.update({id(n): (n, f) for n, f in zip(order, fs)})
                    new.append((cost + c, x, {n.pitch: f for n, f in zip(order, fs)}, h,
                                path + ((gi, tuple(zip(order, fs)), tuple(keep.values())),)))
                if found and not drop and len(alive) == 0:
                    break
        if not new:                               # écart injouable : on retire la note intérieure ou la plus éloignée
            groups[gi] = order[:-1] if len(order) > 1 else order
            if len(order) == 1:
                raise ValueError("doigté impossible")
            return fingering([n for grp in groups for n in grp], mirror, beam)
        best = {}
        for h in new:                             # une seule hypothèse par (doigts, centre arrondi)
            k = (tuple(sorted(h[2].items())), tuple(sorted(f for _, f in h[3].values())))
            if k not in best or h[0] < best[k][0]:
                best[k] = h
        hyps = sorted(best.values(), key=lambda h: h[0])[:beam]
    return [(assigned, held) for _, assigned, held in hyps[0][4]]


# --------------------------------------------------------------------------- #
# Mouvement
# --------------------------------------------------------------------------- #
def _ease(u):
    u = np.clip(u, 0, 1)
    return u * u * u * (u * (6 * u - 15) + 10)


def _pose(active, sign):
    """Pose de la main (repos des 5 doigts + paume) pour les touches jouées : les doigts libres suivent l'écartement."""
    fs = [f for _, f in active]
    xs = np.array([sign * key_x(n.pitch) for n, _ in active])
    ys = np.array([BLACK_Y[f] if is_black(n.pitch) else REST_Y[f] for n, f in active])
    ext = xs.max() - xs.min() - (REST_X[fs[-1]] - REST_X[fs[0]]) if len(fs) > 1 else 0.0
    palm = float(np.mean(xs - REST_X[fs]))
    if len(fs) > 1:                               # grand écart : paume entre les doigts extrêmes
        palm = float(0.5 * ((xs[0] - REST_X[fs[0]]) + (xs[-1] - REST_X[fs[-1]])))
    disp = np.interp(np.arange(5), fs, xs - REST_X[fs] - palm)
    lift = np.mean(ys - REST_Y[fs])
    palm_y = 0.80 * lift
    dy = np.interp(np.arange(5), fs, ys - REST_Y[fs] - palm_y)
    return np.concatenate([REST_X + disp, REST_Y + 0.6 * dy, [palm, palm_y, ext]])


def playable(notes):
    """
    Ne garde que ce que deux mains peuvent jouer : sans les notes hors de portée ni les ornements suivis d'un saut impossible.
    Retirer une note change le doigté des voisines : on recommence jusqu'à ce que plus rien ne bouge.
    """
    keep = []
    for hand in (0, 1):
        mine = [n for n in notes if n.hand == hand]
        while mine:
            plan = fingering(mine, bool(hand))
            poses = [_pose(sorted(list(a) + list(held), key=lambda nf: nf[1]), -1.0 if hand else 1.0)[10] for a, held in plan]
            good = []
            for i, (a, _) in enumerate(plan):
                if i + 1 < len(plan):
                    dt = plan[i + 1][0][0][0].start - a[0][0].start
                    gap = abs(poses[i + 1] - poses[i])
                    if (dt < 0.10 and gap > 2.5) or (dt < 0.13 and gap > 4.5) or (dt < 0.20 and gap > 6.5):
                        continue
                good += [n for n, _ in a]
            if len(good) == len(mine):
                break
            mine = good
        keep += mine
    return sorted(keep, key=lambda n: (n.start, n.pitch))


def animate(notes, duration, fps):
    """
    notes : Note (temps vidéo, .hand 0 = droite, 1 = gauche). Retourne (tableau [images, 2 mains, FIELDS], infos).
    Ajoute n.finger à chaque note jouée et raccourcit n.end quand la main doit partir plus tôt.
    """
    frames = int(round(duration * fps)) + 2
    T = np.arange(frames) / fps
    out = np.zeros((frames, 2, FIELDS), np.float32)
    info = {"notes": len(notes), "non_jouees": 0}
    for hand in (0, 1):
        mine = [n for n in notes if n.hand == hand]
        if not mine:
            continue
        sign = -1.0 if hand else 1.0
        plan = fingering(mine, bool(hand))
        played = {id(n) for a, _ in plan for n, _ in a}
        info["non_jouees"] += sum(id(n) not in played for n in mine)
        keys = []                                 # (instant, pose)
        for assigned, held in plan:
            act = sorted(list(assigned) + list(held), key=lambda nf: nf[1])
            keys.append((assigned[0][0].start, _pose(act, sign)))
            for n, f in assigned:
                n.finger = f + 1
        # --- paume et doigts au repos : on tient la pose, puis on part juste à temps pour la suivante
        base = np.zeros((frames, 13))
        hop = np.zeros(frames)
        t0, p0 = keys[0]
        base[:] = p0
        near = [(t, p) for t, p in keys]
        departs = []
        for (ta, pa), (tb, pb), (assigned, held), (_, held_b) in zip(near, near[1:], plan, plan[1:]):
            dist = abs(pb[10] - pa[10]) + 0.6 * abs(pb[11] - pa[11])
            dur = float(np.clip(0.11 + 0.055 * dist, 0.10, 0.42))
            still = {id(n) for n, _ in held_b}
            rel = max([n.end for n, _ in list(assigned) + list(held) if id(n) not in still] + [ta + 0.05])
            start = max(min(rel, tb - 0.4 * dur), tb - dur, ta + 0.03)
            start = min(start, tb - min(0.06 + 0.024 * dist, 0.86 * (tb - ta)))      # grand saut : départ anticipé, jamais de téléportation
            end = tb - min(0.012, 0.1 * (tb - start))
            for n, _ in list(assigned) + list(held):      # la main s'en va : la note est lâchée au plus tard à cet instant
                if id(n) not in still and dist > 0.6:
                    n.end = max(n.start + 0.05, min(n.end, start + 0.35 * (end - start)))
            departs.append((start, end))
            u = _ease((T - start) / (end - start))[:, None]
            m = T >= start
            base[m] = (pa + (pb - pa) * u)[m]
            bump = np.sin(np.pi * np.clip((T - start) / (end - start), 0, 1))
            hop = np.maximum(hop, bump * min(1.0, dist / 5.0) * 0.9)
            if tb - ta > 2.2:                     # longue pause : la main se repose un peu en arrière
                a = np.clip((T - max(rel, ta + 0.5)) / 0.7, 0, 1) * np.clip((start - T) / 0.6 + 0.2, 0, 1)
                base[:, 11] -= 0.75 * _ease(np.where((T > ta) & (T < tb), a, 0))
        # entrée en scène et sortie
        if t0 > 0.6:
            wait = _ease((t0 - 0.25 - T) / 0.6)
            base[:, 11] -= 1.3 * wait
            base[:, :5] += (REST_X - base[:, :5]) * wait[:, None]                 # main détendue avant d'entrer
            base[:, 5:10] += (REST_Y - base[:, 5:10]) * wait[:, None]
        tl = max(n.end for n in mine)
        base[:, 11] -= 1.3 * _ease((T - tl - 0.25) / 0.9)
        # petite respiration : jamais figée
        base[:, 10] += 0.035 * np.sin(T * 1.7 + hand)
        base[:, 11] += 0.030 * np.sin(T * 2.3 + 2 * hand)
        palm_x, palm_y = base[:, 10], base[:, 11]

        # --- bouts des doigts
        tips = np.zeros((frames, 5, 3))
        energy = np.zeros(frames)
        for f in range(5):
            press = sorted([(n.start, n.end, n) for a, _ in plan for n, g in a if g == f], key=lambda p: p[0])
            ix = palm_x + base[:, f]
            iy = palm_y + base[:, 5 + f] + 0.10
            iz = np.full(frames, 0.30)
            for k, (ts, te, n) in enumerate(press):
                prev_end = press[k - 1][1] if k else -9
                nxt = press[k + 1][0] if k + 1 < len(press) else 1e9
                te = max(ts + 0.05, min(te, nxt - 0.035))
                n.end = te if te < n.end else n.end
                a = min(0.13, max(0.03, ts - prev_end))
                r = min(0.12, max(0.03, nxt - te))
                tx, ty = sign * key_x(n.pitch), BLACK_Y[f] if is_black(n.pitch) else REST_Y[f]
                w = np.minimum(_ease((T - ts + a) / a), 1 - _ease((T - te) / r))
                w = np.where((T >= ts - a) & (T <= te + r), w, 0)
                ix = ix + (tx - ix) * w
                iy = iy + (ty - iy) * w
                # le doigt se lève avant de frapper, puis descend en 45 ms
                up = np.exp(-(((T - (ts - 0.075)) / 0.035) ** 2)) * (0.22 if a > 0.07 else 0.08)
                down = np.where((T >= ts - 0.045) & (T <= te), np.clip((T - ts + 0.045) / 0.045, 0, 1), 0)
                down = np.maximum(down, np.where((T > te) & (T < te + r), 1 - _ease((T - te) / r), 0))
                iz = np.minimum(iz + up, 0.60) * (1 - down)
                energy = np.maximum(energy, np.where(T >= ts, np.exp(-np.maximum(T - ts, 0) / 0.12), 0))
            ix = np.clip(ix, palm_x + base[:, f] - 0.75, palm_x + base[:, f] + 0.75)      # le doigt voyage AVEC la main
            iy = np.clip(iy, palm_y + base[:, 5 + f] - 0.6, palm_y + base[:, 5 + f] + 0.7)
            tips[:, f, 0], tips[:, f, 1], tips[:, f, 2] = ix, iy, iz
        for _ in range(2):                        # doigts libres : jamais collés ni croisés avec leurs voisins
            for f in (1, 2, 3, 4, 3, 2):
                for g, s in ((f - 1, 1), (f + 1, -1)):
                    if 1 <= g <= 4:
                        free = np.clip(tips[:, f, 2] / 0.22, 0, 1)
                        push = np.maximum(0, 0.62 - s * (tips[:, f, 0] - tips[:, g, 0]))
                        tips[:, f, 0] += s * push * free
        tips[:, :, 2] += 0.55 * hop[:, None] * (tips[:, :, 2] > 0.15)
        out[:, hand, :15] = tips.reshape(frames, 15)
        out[:, hand, 0:15:3] *= sign
        out[:, hand, 15] = sign * palm_x
        out[:, hand, 16] = palm_y
        out[:, hand, 17] = hop
        out[:, hand, 18] = 1.0
        out[:, hand, 19] = energy
    return out, info


# --------------------------------------------------------------------------- #
# Contrôle
# --------------------------------------------------------------------------- #
def check(notes, anim, fps):
    """Vérifie les mains image par image. Retourne un dictionnaire de mesures (0 partout = irréprochable)."""
    bad_x, bad_y, crossed, stretched, worst = 0, 0, 0, 0, 0.0
    for n in notes:
        f = getattr(n, "finger", None)
        if f is None:
            continue
        k = int(np.ceil(n.start * fps - 1e-6))
        if k >= len(anim):
            continue
        x, y, z = anim[k, n.hand, 3 * (f - 1):3 * (f - 1) + 3]
        err = abs(x - key_x(n.pitch))
        worst = max(worst, float(err))
        bad_x += err > (0.22 if is_black(n.pitch) else 0.34)
        bad_y += not ((KEY_H * (1 - BLACK_LEN) + 0.2 < y) if is_black(n.pitch) else (0.3 < y < KEY_H * (1 - BLACK_LEN))) or z > 0.08
    for hand, sign in ((0, 1), (1, -1)):
        if not anim[0, hand, 18]:
            continue
        xs = sign * anim[:, hand, 0:15:3]
        crossed += int((np.diff(xs[:, 1:], axis=1) < 0.30).any(axis=1).sum())
        knuckle = sign * anim[:, hand, 15:16] + REST_X * 0.78
        stretched += int((np.abs(xs - knuckle) > 3.4).any(axis=1).sum())
    speed = np.abs(np.diff(anim[:, :, 15], axis=0)).max() * fps
    both = anim[:, 0, 18] * anim[:, 1, 18] > 0
    gap = (anim[:, 0, 0:15:3].min(axis=1) - anim[:, 1, 0:15:3].max(axis=1))[both]
    return {"attaques_a_cote": int(bad_x), "attaques_mal_posees": int(bad_y), "ecart_max": round(worst, 3),
            "images_doigts_croises": crossed, "images_main_etiree": stretched, "vitesse_max": round(float(speed), 1),
            "images_mains_superposees": int((gap < -0.3).sum()) if len(gap) else 0}
