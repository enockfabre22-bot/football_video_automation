"""
hands3d.py — Vraies mains 3D (maillage + squelette de 25 articulations) : lecture du modèle, lissage, cinématique inverse.

Modèle : assets/models/hands/right.glb (« generic-hand », @webxr-input-profiles/assets, licence MIT) ; la main gauche est son
miroir. Repère du monde, en largeurs de touche blanche (23,5 mm) : x vers la droite, y vers le haut (0 = dessus des touches
blanches), z vers le pianiste (0 = fond du clavier, 6 = bord avant). Tout est calculé en « main droite ».

solve() : des positions voulues des 5 bouts de doigts (hands.animate) aux rotations de toutes les articulations, pour toutes les
images à la fois (moindres carrés amortis, avec une posture de pianiste comme point d'attraction et des butées anatomiques).
"""
import json
import struct
from pathlib import Path

import numpy as np

MODEL = Path(__file__).resolve().parents[2] / "assets" / "models" / "hands" / "right.glb"
UNIT = 0.0235
JOINTS = ["wrist"] + [f"thumb-{b}" for b in ("metacarpal", "phalanx-proximal", "phalanx-distal", "tip")] + [
    f"{f}-finger-{b}" for f in ("index", "middle", "ring", "pinky")
    for b in ("metacarpal", "phalanx-proximal", "phalanx-intermediate", "phalanx-distal", "tip")]
PARENT = np.array([-1, 0, 1, 2, 3] + [p for f in range(4) for p in (0, 5 + 5 * f, 6 + 5 * f, 7 + 5 * f, 8 + 5 * f)])
TIPS = [4, 9, 14, 19, 24]


# --------------------------------------------------------------------------- #
# Maillage
# --------------------------------------------------------------------------- #
def _read_glb(path):
    data = Path(path).read_bytes()
    n = struct.unpack("<I", data[12:16])[0]
    doc, blob = json.loads(data[20:20 + n]), data[28 + n:]

    def arr(i):
        a = doc["accessors"][i]
        v = doc["bufferViews"][a["bufferView"]]
        t = {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[a["componentType"]]
        k = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
        off = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        out = np.frombuffer(blob, t, a["count"] * k, off)
        return out.reshape(-1, k) if k > 1 else out
    return doc, arr


def _quat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _loop(v, w, f):
    """Une subdivision de Loop (surface lisse) ; les poids du squelette suivent les sommets."""
    n = len(v)
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1)
    opp = np.concatenate([f[:, 2], f[:, 0], f[:, 1]])
    ue, inv, cnt = np.unique(e, axis=0, return_inverse=True, return_counts=True)
    inv = inv.reshape(-1)
    a = np.concatenate([v, w], axis=1)
    osum = np.zeros((len(ue), a.shape[1]))
    np.add.at(osum, inv, a[opp])
    ends = a[ue[:, 0]] + a[ue[:, 1]]
    inner = (cnt == 2)[:, None]
    mid = np.where(inner, 3 / 8 * ends + 1 / 8 * osum, 0.5 * ends)
    deg = np.bincount(ue.reshape(-1), minlength=n).astype(float)
    nb = np.zeros_like(a)
    np.add.at(nb, ue[:, 0], a[ue[:, 1]])
    np.add.at(nb, ue[:, 1], a[ue[:, 0]])
    d = np.maximum(deg, 3)
    beta = (5 / 8 - (3 / 8 + np.cos(2 * np.pi / d) / 4) ** 2) / d
    new = a * (1 - d * beta)[:, None] + nb * beta[:, None]
    be = ue[cnt == 1]                                            # bord (coupe du poignet)
    if len(be):
        bn = np.zeros_like(a)
        np.add.at(bn, be[:, 0], a[be[:, 1]])
        np.add.at(bn, be[:, 1], a[be[:, 0]])
        b = np.unique(be)
        new[b] = 0.75 * a[b] + 0.125 * bn[b]
    m = n + inv.reshape(3, -1)
    faces = np.concatenate([np.stack([f[:, 0], m[0], m[2]], 1), np.stack([f[:, 1], m[1], m[0]], 1),
                            np.stack([f[:, 2], m[2], m[1]], 1), np.stack([m[0], m[1], m[2]], 1)])
    out = np.concatenate([new, mid])
    return out[:, :3], out[:, 3:], faces


class Hand:
    """Main droite au repos, dans le repère du monde (unités : touches)."""

    def __init__(self, path=MODEL, smooth=2):
        doc, arr = _read_glb(path)
        conv = np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]], float)       # modèle : doigts vers -y, dos de la main vers +x
        nodes = {n.get("name"): n for n in doc["nodes"]}
        self.P = np.array([conv @ np.array(nodes[j]["translation"]) for j in JOINTS]) / UNIT
        self.A = np.array([conv @ _quat(nodes[j]["rotation"]) for j in JOINTS])
        origin = self.P[0].copy()
        self.P -= origin
        prim = doc["meshes"][0]["primitives"][0]
        at = prim["attributes"]
        v = arr(at["POSITION"]).astype(float) @ conv.T / UNIT - origin
        order = [JOINTS.index(doc["nodes"][i]["name"]) for i in doc["skins"][0]["joints"]]
        w = np.zeros((len(v), 25))
        wj, ww = arr(at["JOINTS_0"]), arr(at["WEIGHTS_0"]).astype(float)
        for k in range(4):
            np.add.at(w, (np.arange(len(v)), np.array(order)[wj[:, k]]), ww[:, k])
        f = arr(prim["indices"]).astype(int).reshape(-1, 3)
        key, first, inv = np.unique(np.round(v * 4000).astype(int), axis=0, return_index=True, return_inverse=True)      # coutures d'UV
        v, w, f = v[first], w[first], inv.reshape(-1)[f]
        f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0])]
        for _ in range(smooth):
            v, w, f = _loop(v, w, f)
        w = np.maximum(w, 0)
        self.V, self.W, self.F = v, w / w.sum(axis=1, keepdims=True), f
        self._anatomy()

    def normals(self):
        n, f = np.zeros_like(self.V), self.F
        fn = np.cross(self.V[f[:, 1]] - self.V[f[:, 0]], self.V[f[:, 2]] - self.V[f[:, 0]])
        for k in range(3):
            np.add.at(n, f[:, k], fn)
        return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)

    def _anatomy(self):
        """Relief discret que le modèle n'a pas : têtes des phalanges et tendons du dos de la main ; repères des ongles."""
        n, add = self.normals(), np.zeros(len(self.V))
        up = np.clip(n[:, 1] * 1.6 - 0.35, 0, 1)                 # dos de la main seulement
        for f in range(4):
            mcp, pip, dip = 6 + 5 * f, 7 + 5 * f, 8 + 5 * f
            for j, h, r in ((mcp, 0.075, 0.30), (pip, 0.050, 0.21), (dip, 0.022, 0.15)):
                d = self.V - self.P[j]
                d[:, 1] = 0
                add += up * h * np.exp(-(d ** 2).sum(1) / (r * r))
            a, b = self.P[mcp], self.P[0] + (self.P[mcp] - self.P[0]) * np.array([0.35, 0, 0.12])
            ab = (b - a)[[0, 2]]
            t = np.clip(((self.V - a)[:, [0, 2]] @ ab) / (ab @ ab), 0, 1)
            dist = np.linalg.norm((self.V - a)[:, [0, 2]] - t[:, None] * ab, axis=1)
            add += up * 0.040 * np.exp(-(dist / 0.13) ** 2) * np.clip(1.15 - t, 0, 1)
        self.V = self.V + n * add[:, None]
        best = np.full(len(self.V), 1e9)
        self.nail = np.full((len(self.V), 2), 9.0)               # (angle autour du doigt, avancée) : contour net dessiné par le shader
        for j in TIPS:
            loc = (self.V - self.P[j]) @ self.A[j]
            d = np.linalg.norm(loc * [1, 1, 0.45], axis=1)
            m = d < best
            best[m] = d[m]
            size = 1.18 if j == 4 else 0.88 if j == 24 else 1.0
            self.nail[m] = np.stack([np.abs(np.arctan2(loc[m, 0], loc[m, 1] + 0.06)), -loc[m, 2] / size], 1)


# --------------------------------------------------------------------------- #
# Cinématique : 23 angles -> articulations
# --------------------------------------------------------------------------- #
# 0-2 position du poignet ; 3-5 lacet, tangage, roulis ; puis 4 doigts x (flexion MCP, écartement, flexion IPP) ;
# pouce : flexion et écartement de la base, rotation propre, flexion MCP, flexion IP
D2R = np.pi / 180
REST = np.array([0, 1.75, 0, 0, 9, 0] + [27, 0, 27, 28, 0, 30, 28, 0, 29, 25, 0, 26] + [8, 6, 0, 10, 14], float)
REST[3:] *= D2R
SIGMA = np.array([1.8, 0.64, 1.25, 11.5, 7, 9] + [15, 7, 14] * 4 + [13, 15, 8, 12, 14], float)        # souplesse de chaque angle
SIGMA[3:] *= D2R
LOW = np.array([-99, 1.0, -99, -35, -14, -22] + [-22, -28, 6] * 4 + [-30, -42, -25, -14, -14], float)
HIGH = np.array([99, 4.2, 99, 35, 14, 22] + [75, 28, 88] * 4 + [38, 42, 25, 48, 62], float)
LOW[3:] *= D2R
HIGH[3:] *= D2R
DIP = 0.52                                                       # la dernière phalange suit la précédente (tendon commun)


def _rot(axis, a):
    c, s, o, z = np.cos(a), np.sin(a), np.ones_like(a), np.zeros_like(a)
    m = {"x": [o, z, z, z, c, -s, z, s, c], "y": [c, z, s, z, o, z, -s, z, c], "z": [c, -s, z, s, c, z, z, z, o]}[axis]
    return np.stack(m, -1).reshape(a.shape + (3, 3))


def fk(hand, q):
    """q [images, 23] -> rotations [images, 25, 3, 3] (par rapport au repos) et positions des articulations."""
    n = len(q)
    R, P = np.zeros((n, 25, 3, 3)), np.zeros((n, 25, 3))
    R[:, 0] = _rot("y", q[:, 3]) @ _rot("x", -q[:, 4]) @ _rot("z", -q[:, 5])
    P[:, 0] = q[:, :3]
    zero = np.zeros(n)

    def local(j, flex, spread=zero, twist=None):
        d = _rot("y", -spread) @ _rot("x", -flex)
        if twist is not None:
            d = d @ _rot("z", twist)
        return hand.A[j] @ d @ hand.A[j].T
    for j in range(1, 25):
        p = PARENT[j]
        P[:, j] = P[:, p] + (R[:, p] @ (hand.P[j] - hand.P[p])[:, None])[..., 0]
        if j < 5:
            d = {1: lambda: local(1, q[:, 18], q[:, 19], q[:, 20]), 2: lambda: local(2, q[:, 21]), 3: lambda: local(3, q[:, 22]), 4: lambda: None}[j]()
        else:
            f, b = divmod(j - 5, 5)
            i = 6 + 3 * f
            d = {1: lambda: local(j, q[:, i], q[:, i + 1]), 2: lambda: local(j, q[:, i + 2]), 3: lambda: local(j, DIP * q[:, i + 2])}.get(b, lambda: None)()
        R[:, j] = R[:, p] if d is None else R[:, p] @ d
    return R, P


def solve(hand, tips, palm, weight=None, lift=None, iters=18, guide=None):
    """
    tips [images, 5, 3] : centre voulu du bout de chaque doigt ; palm [images, 2] : x et z voulus du milieu des articulations (MCP).
    weight [images, 5, 3] : importance de chaque cible (fort = doigt posé sur sa touche, faible = doigt détendu).
    lift [images] : poignet soulevé pendant les déplacements. guide [images, 23] : second passage, les angles du premier lissés dans
    le temps (départ et point d'attraction : plus d'à-coups, et une posture mal partie se raccroche à ses voisines). Retourne (R, P, erreurs en touches [images, 5], angles).
    """
    n = len(tips)
    rest = np.repeat(REST[None], n, 0)
    q = rest.copy()
    knuckle = hand.P[[6, 11, 16, 21]].mean(0)
    rest[:, 0], rest[:, 2] = palm[:, 0] - knuckle[0], palm[:, 1] - knuckle[2]
    if lift is not None:
        rest[:, 1] += lift
    q[:, :3] = rest[:, :3]
    sigma = SIGMA
    if guide is not None:
        q, rest, sigma = guide.copy(), guide, SIGMA * 0.25
    eps = 1e-4
    weight = np.full((n, 5, 3), 60.0) if weight is None else weight

    def residual(q):
        _, P = fk(hand, q)
        r = [((P[:, TIPS] - tips) * weight).reshape(n, -1), (q - rest) / sigma]
        r.append(np.maximum(0, q - HIGH) / SIGMA * 12 + np.minimum(0, q - LOW) / SIGMA * 12)
        ab, fl = q[:, [7, 10, 13, 16]], q[:, [8, 11, 14, 17]]
        r.append(np.diff(fl, axis=1) / (22 * D2R))                 # les doigts voisins se plient ensemble
        r.append(np.diff(ab, axis=1) / (9 * D2R))
        return np.concatenate(r, 1)
    for it in range(iters):
        r0 = residual(q)
        J = np.stack([(residual(q + eps * np.eye(23)[k]) - r0) / eps for k in range(23)], -1)
        A = np.einsum("nij,nik->njk", J, J) + np.eye(23) * (30.0 if it < 3 else 1.0)
        dq = np.linalg.solve(A, -np.einsum("nij,ni->nj", J, r0)[..., None])[..., 0]
        lim = np.full(23, 0.45)
        lim[:3] = 1.5
        q = q + np.clip(dq, -lim, lim)
    R, P = fk(hand, q)
    return R, P, np.linalg.norm(P[:, TIPS] - tips, axis=-1), q


def skin(hand, R, P):
    """Maillage d'UNE image : sommets déformés."""
    T = P - np.einsum("jab,jb->ja", R, hand.P)
    each = np.einsum("jab,vb->vja", R, hand.V) + T
    return np.einsum("vj,vja->va", hand.W, each)
