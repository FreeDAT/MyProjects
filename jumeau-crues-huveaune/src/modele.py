"""Jumeau des crues de l'Huveaune : du débit mesuré aux rues inondées.

1. Terrain relatif (REM) : altitude de chaque point au-dessus du fond de la rivière le plus proche, LiDAR à 3 m.
2. Connexion : hauteur d'eau minimale pour que l'eau atteigne chaque point depuis le lit (reconstruction
   morphologique), ce qui exclut les creux isolés.
3. Courbes de tarage synthétiques par bief de 500 m (Manning sur la géométrie du terrain), calées sur les
   hauteurs et débits mesurés aux stations de Roquevaire, Aubagne et Marseille.
4. Débit le long de la rivière : rapports entre stations observés pendant les crues.
5. Scénarios : périodes de retour (loi de Gumbel sur les maximums annuels d'Aubagne), bâtiments et habitants
   touchés selon le débit, validation contre les cotes des plus hautes eaux de la crue centennale du PPRI.

Usage : python src/modele.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw
from pyproj import Transformer
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra
from shapely.geometry import LineString, shape

from donnees import DATA, RES, ROOT, STATIONS, TUILE, ZONE

OUT, DOCS = ROOT / "outputs", ROOT / "docs"
BIEF = 500.0                                      # m
RAYON_LIT = 3                                     # cellules : le tracé BD TOPO peut s'écarter du lit de quelques mètres
TOLERANCE_LIT = 0.5                               # m au-dessus du fond : cellules en eau à l'étiage
COULOIR = 1500.0                                  # m de part et d'autre de la rivière
HAUTEURS = np.round(np.arange(0.05, 20.001, 0.05), 3)
N_DEFAUT = 0.05
EMBOUCHURE = (892350.0, 6243250.0)                # plage du Prado
VERS_WGS = Transformer.from_crs("EPSG:2154", "EPSG:4326", always_xy=True)
VERS_LAEA = Transformer.from_crs("EPSG:2154", "EPSG:3035", always_xy=True)
TAILLE_MENAGE = 2.0                               # repli si un carreau n'a aucun logement recensé
PERIODES = [2, 10, 30, 100]


# ---------- Rivière ----------
def chemin_principal() -> np.ndarray:
    """Plus court chemin dans le réseau des tronçons de l'Huveaune, de la station de Roquevaire à la mer."""
    feats = json.loads((DATA / "huveaune.geojson").read_text())["features"]
    lignes = []
    for f in feats:
        g = shape(f["geometry"])
        for part in (g.geoms if g.geom_type.startswith("Multi") else [g]):
            lignes.append(np.asarray(part.coords)[:, :2])
    noeuds, aretes = {}, []
    cle = lambda p: (round(p[0], 1), round(p[1], 1))
    for k, l in enumerate(lignes):
        a, b = cle(l[0]), cle(l[-1])
        for c in (a, b):
            noeuds.setdefault(c, len(noeuds))
        aretes.append((noeuds[a], noeuds[b], LineString(l).length, k))
    n = len(noeuds)
    i, j, w = zip(*[(a, b, d) for a, b, d, _ in aretes])
    m = coo_matrix((w + w, (i + j, j + i)), shape=(n, n)).tocsr()
    xy = np.array(list(noeuds.keys()))
    st = pd.read_csv(DATA / "stations.csv")
    amont = st.loc[st["nom"] == "Roquevaire", ["x", "y"]].to_numpy()[0]
    src = int(np.argmin(np.linalg.norm(xy - amont, axis=1)))
    dst = int(np.argmin(np.linalg.norm(xy - np.array(EMBOUCHURE), axis=1)))
    _, pred = dijkstra(m, indices=src, return_predecessors=True)
    chemin, k = [dst], dst
    while k != src:
        k = pred[k]
        if k < 0:
            raise RuntimeError("tronçons de l'Huveaune non connectés entre Roquevaire et la mer")
        chemin.append(k)
    chemin = chemin[::-1]
    par_paire = {}
    for a, b, d, idx in aretes:
        for u, v, inverse in ((a, b, False), (b, a, True)):
            if (u, v) not in par_paire or d < par_paire[(u, v)][0]:
                par_paire[(u, v)] = (d, idx, inverse)
    morceaux = []
    for u, v in zip(chemin[:-1], chemin[1:]):
        _, idx, inverse = par_paire[(u, v)]
        l = lignes[idx][::-1] if inverse else lignes[idx]
        morceaux.append(l if not morceaux else l[1:])
    return np.vstack(morceaux)


def couloir_riviere():
    return LineString(chemin_principal()).buffer(COULOIR)


# ---------- Terrain ----------
class Grille:
    def __init__(self, z: np.ndarray, x0: float, y_haut: float):
        self.z, self.x0, self.y_haut = z, x0, y_haut
        self.ny, self.nx = z.shape

    def indices(self, x, y):
        c = np.floor((np.asarray(x) - self.x0) / RES).astype(int)
        r = np.floor((self.y_haut - np.asarray(y)) / RES).astype(int)
        return r, c

    def dedans(self, r, c):
        return (r >= 0) & (r < self.ny) & (c >= 0) & (c < self.nx)


def assembler(couloir) -> Grille:
    cote = TUILE * RES
    nx, ny = int(np.ceil((ZONE[2] - ZONE[0]) / cote)), int(np.ceil((ZONE[3] - ZONE[1]) / cote))
    z = np.full((ny * TUILE, nx * TUILE), np.nan, np.float32)
    for f in DATA.glob("mnt_*_*.npy"):
        i, j = map(int, re.findall(r"\d+", f.stem))
        r0 = (ny - 1 - j) * TUILE
        z[r0:r0 + TUILE, i * TUILE:(i + 1) * TUILE] = np.load(f)
    z[z < -5] = np.nan              # bord de mer : mélange de valeurs manquantes et de terre lors du rééchantillonnage
    g = Grille(z, ZONE[0], ZONE[1] + ny * cote)
    xmin, ymin, xmax, ymax = couloir.bounds
    r0, c0 = g.indices(xmin, ymax)
    r1, c1 = g.indices(xmax, ymin)
    r0, c0, r1, c1 = max(r0, 0), max(c0, 0), min(r1 + 1, g.ny), min(c1 + 1, g.nx)
    return Grille(z[r0:r1, c0:c1].copy(), g.x0 + c0 * RES, g.y_haut - r0 * RES)


def profil(g: Grille, chemin: np.ndarray):
    """Cellules du lit, abscisse le long de la rivière et altitude du fond. Le fond est le point bas du LiDAR autour
    du tracé, lissé (10e centile sur 120 m) puis ajusté par une régression isotonique décroissante vers l'aval : un
    creux isolé (fosse, passage sous un pont) ne fait pas descendre tout le profil en aval."""
    from scipy.optimize import isotonic_regression
    ligne = LineString(chemin)
    s = np.arange(0, ligne.length, RES / 2)
    pts = np.array([ligne.interpolate(d).coords[0] for d in s])
    r, c = g.indices(pts[:, 0], pts[:, 1])
    ok = g.dedans(r, c)
    r, c, s = r[ok], c[ok], s[ok]
    garde = np.r_[True, (np.diff(r) != 0) | (np.diff(c) != 0)]
    r, c, s = r[garde], c[garde], s[garde]
    zmin = ndimage.minimum_filter(np.where(np.isnan(g.z), np.inf, g.z), size=2 * RAYON_LIT + 1)[r, c]
    zmin[~np.isfinite(zmin)] = np.nan
    v = ~np.isnan(zmin)
    zmin = np.interp(s, s[v], zmin[v])
    fenetre = max(3, int(round(120 / np.median(np.diff(s))))) if len(s) > 3 else 3
    lisse = pd.Series(zmin).rolling(fenetre, center=True, min_periods=1).quantile(0.1).to_numpy()
    z_lit = isotonic_regression(lisse, increasing=False).x
    return r, c, s, np.asarray(z_lit, float)


def terrain_relatif(g: Grille, r, c, z_lit):
    """Lit mouillé : cellules à moins de 9 m du tracé et à moins de 50 cm au-dessus du fond. Terrain relatif :
    altitude au-dessus du fond du point de lit le plus proche."""
    trace = np.zeros(g.z.shape, bool)
    trace[r, c] = True
    num = np.full(g.z.shape, -1, np.int32)
    num[r, c] = np.arange(len(r))
    d_trace, (ir, ic) = ndimage.distance_transform_edt(~trace, return_indices=True)
    pres = num[ir, ic]
    del ir, ic
    z0 = np.nan_to_num(g.z, nan=1e4)
    lit = (d_trace <= RAYON_LIT) & (z0 - z_lit[pres] <= TOLERANCE_LIT)
    lit[r, c] |= z0[r, c] - z_lit <= TOLERANCE_LIT
    if lit.sum() < len(r) // 2:            # repli : le tracé lui-même
        lit = trace
    del d_trace
    dist, (ir, ic) = ndimage.distance_transform_edt(~lit, return_indices=True)
    proche = pres[ir, ic]
    del ir, ic, pres
    dist = (dist * RES).astype(np.float32)
    rem = (g.z - z_lit[proche]).astype(np.float32)
    rem[dist > COULOIR] = np.nan
    return rem, proche, dist, lit


def seuil_connexion(rem: np.ndarray, lit: np.ndarray) -> np.ndarray:
    """Hauteur d'eau minimale, au-dessus du fond, pour que l'eau atteigne chaque cellule depuis le lit sans
    passer au-dessus de cette hauteur : reconstruction morphologique par érosion."""
    from skimage.morphology import reconstruction
    masque = np.where(np.isnan(rem), 1000.0, np.maximum(rem, 0.0)).astype(np.float32)
    graine = np.where(lit, masque, masque.max()).astype(np.float32)
    t = reconstruction(graine, masque, method="erosion").astype(np.float32)
    t[np.isnan(rem)] = np.nan
    return t


# ---------- Hydraulique ----------
def courbes_de_tarage(g: Grille, rem, seuil, proche, s, z_lit):
    """Débit (pour n = 1) de chaque bief en fonction de la hauteur d'eau, par Manning sur la géométrie du terrain."""
    bief_pt = (s // BIEF).astype(int)
    nb = int(bief_pt.max()) + 1
    gy, gx = np.gradient(np.nan_to_num(g.z), RES)
    pente_cell = np.sqrt(1 + gx ** 2 + gy ** 2).astype(np.float32)
    del gx, gy
    bief = bief_pt[proche]
    ok = np.isfinite(seuil) & (seuil < HAUTEURS[-1])
    b, t, re_, pc = bief[ok], seuil[ok], rem[ok], pente_cell[ok]
    a = RES * RES
    q1 = np.zeros((nb, len(HAUTEURS)))
    infos = []
    for k in range(nb):
        m = b == k
        pts = np.where(bief_pt == k)[0]
        longueur = max(s[pts[-1]] - s[pts[0]], RES) if len(pts) else BIEF
        # pente moyenne sur 2 km autour du bief : le profil isotonique procède par marches, trop locales pour Manning
        centre = (s[pts[0]] + s[pts[-1]]) / 2 if len(pts) else (k + 0.5) * BIEF
        autour = (s >= centre - 1000) & (s <= centre + 1000)
        pente = max(-np.polyfit(s[autour], z_lit[autour], 1)[0], 5e-4) if autour.sum() > 10 else 5e-4
        o = np.argsort(t[m])
        ts, rs, ps = t[m][o], np.maximum(re_[m][o], 0), pc[m][o]
        cr, cp = np.r_[0, np.cumsum(rs)], np.r_[0, np.cumsum(ps)]
        nn = np.searchsorted(ts, HAUTEURS)
        volume = (HAUTEURS * nn - cr[nn]) * a
        surface = cp[nn] * a
        aire, perim = volume / longueur, np.maximum(surface / longueur, 1e-6)
        q1[k] = aire * (aire / perim) ** (2 / 3) * np.sqrt(pente)
        q1[k] = np.maximum.accumulate(q1[k])
        infos.append({"bief": k, "s_debut": float(s[pts[0]]) if len(pts) else k * BIEF, "longueur": float(longueur), "pente": float(pente),
                      "z_lit": float(z_lit[pts[0]]) if len(pts) else np.nan})
    return q1, pd.DataFrame(infos), bief


def hauteur(q1_bief: np.ndarray, n: float, q: np.ndarray) -> np.ndarray:
    return np.interp(np.asarray(q, float) * n, q1_bief, HAUTEURS, right=np.nan)


def calibrer(st: pd.DataFrame, q1: np.ndarray, biefs_st: dict) -> dict:
    """Coefficient de Manning de chaque station : log n = moyenne(log Q1(ΔH) − log Q observé), sur les crues."""
    out = {}
    for _, x in st.iterrows():
        code = x["code_station"]
        j = pd.read_csv(DATA / f"journalier_{code}.csv", index_col=0)
        rc = pd.read_csv(DATA / f"recent_{code}.csv", index_col=0)
        paires = pd.concat([j[["HIXnJ", "QIXnJ"]].set_axis(["H", "Q"], axis=1), rc[["H", "Q"]]]).dropna()
        paires = paires[paires.index >= "2015-01-01"]
        if len(paires) < 30:
            out[code] = {"n": N_DEFAUT, "paires": int(len(paires)), "r2": None}
            continue
        base = paires.loc[paires["Q"] <= paires["Q"].quantile(0.3), "H"].median()
        dh, q = (paires["H"] - base) / 1000, paires["Q"] / 1000
        m = (q > 5) & (dh > 0.2)
        k = biefs_st[code]
        q1h = np.interp(dh[m], HAUTEURS, q1[k])
        v = q1h > 0
        if v.sum() < 8:
            out[code] = {"n": N_DEFAUT, "paires": int(v.sum()), "r2": None}
            continue
        ln = np.log(q1h[v]) - np.log(q[m][v])
        n_brut = float(np.exp(np.median(ln)))
        n = float(np.clip(n_brut, 0.02, 0.2))
        pred = np.log(q1h[v] / n)
        obs = np.log(q[m][v].to_numpy())
        r2 = 1 - ((obs - pred) ** 2).sum() / ((obs - obs.mean()) ** 2).sum()
        out[code] = {"n": n, "n_brut": n_brut, "paires": int(v.sum()), "r2": float(r2), "q_max_cale": float(q[m].max()),
                     "erreur_mediane_debit": float(np.median(np.abs(np.exp(pred - obs) - 1)))}
    return out


def rapports_de_debit(st: pd.DataFrame) -> dict:
    """Débit de chaque station rapporté à Aubagne, médiane sur les jours de crue (Aubagne > 10 m³/s)."""
    q = {x["code_station"]: pd.read_csv(DATA / f"journalier_{x['code_station']}.csv", index_col=0)["QIXnJ"] / 1000 for _, x in st.iterrows()}
    ref = q["Y442404001"]
    out = {"Y442404001": 1.0}
    for code, serie in q.items():
        if code == "Y442404001":
            continue
        d = pd.concat([serie, ref], axis=1, keys=["s", "a"]).dropna()
        d = d[d["a"] > 10]
        out[code] = float((d["s"] / d["a"]).median()) if len(d) >= 5 else 1.0
    return out


def facteurs_biefs(infos: pd.DataFrame, s_st: dict, rapports: dict) -> np.ndarray:
    codes = sorted(s_st, key=s_st.get)
    xs = np.array([s_st[c] for c in codes])
    ys = np.log([rapports[c] for c in codes])
    milieu = infos["s_debut"].to_numpy() + infos["longueur"].to_numpy() / 2
    return np.exp(np.interp(milieu, xs, ys))


def n_biefs(infos: pd.DataFrame, s_st: dict, cal: dict) -> np.ndarray:
    codes = sorted(s_st, key=s_st.get)
    milieu = infos["s_debut"].to_numpy() + infos["longueur"].to_numpy() / 2
    return np.exp(np.interp(milieu, [s_st[c] for c in codes], np.log([cal[c]["n"] for c in codes])))


def gumbel(maxima: np.ndarray) -> tuple[float, float]:
    """Paramètres de Gumbel par les L-moments."""
    x = np.sort(maxima)
    n = len(x)
    b0, b1 = x.mean(), np.sum((np.arange(n) / (n - 1)) * x) / n
    alpha = (2 * b1 - b0) / np.log(2)
    return float(b0 - 0.5772 * alpha), float(alpha)


def quantile_gumbel(u: float, a: float, t: float) -> float:
    return u - a * np.log(-np.log(1 - 1 / t))


def periodes_de_retour() -> dict:
    j = pd.read_csv(DATA / "journalier_Y442404001.csv", index_col=0, parse_dates=True)
    q = j["QIXnJ"].dropna() / 1000
    an = q.groupby(q.index.year).agg(["max", "size", "idxmax"])
    an = an[an["size"] >= 300]
    u, a = gumbel(an["max"].to_numpy())
    rng = np.random.default_rng(1)
    boot = [quantile_gumbel(*gumbel(rng.choice(an["max"].to_numpy(), len(an))), 100) for _ in range(1000)]
    from scipy.stats import genextreme
    c, loc, sc = genextreme.fit(an["max"].to_numpy())
    return {"annees": int(len(an)), "u": u, "alpha": a,
            "quantiles": {str(t): quantile_gumbel(u, a, t) for t in PERIODES},
            "q100_ic": [float(np.percentile(boot, 5)), float(np.percentile(boot, 95))],
            "q100_gev": float(genextreme.ppf(0.99, c, loc, sc)),
            "maxima": [{"annee": int(y), "q": float(r["max"]), "jour": str(r["idxmax"])[:10]} for y, r in an.iterrows()]}


# ---------- Bâtiments ----------
def cellules_batiments(g: Grille, feats: list[dict]):
    """Cellules de 3 m couvertes par chaque bâtiment (au moins sa cellule centrale)."""
    ids, rr, cc = [], [], []
    for k, f in enumerate(feats):
        geo = shape(f["geometry"])
        for poly in (geo.geoms if geo.geom_type.startswith("Multi") else [geo]):
            xy = np.asarray(poly.exterior.coords)[:, :2]
            r, c = g.indices(xy[:, 0], xy[:, 1])
            r0, c0 = r.min(), c.min()
            w, h = c.max() - c0 + 1, r.max() - r0 + 1
            im = Image.new("1", (int(w), int(h)), 0)
            ImageDraw.Draw(im).polygon(list(zip((c - c0).tolist(), (r - r0).tolist())), fill=1)
            m = np.array(im)
            pr, pc = np.nonzero(m)
            if len(pr) == 0:
                ce = poly.representative_point()
                pr, pc = [g.indices(ce.x, ce.y)[0] - r0], [g.indices(ce.x, ce.y)[1] - c0]
            pr, pc = np.asarray(pr) + r0, np.asarray(pc) + c0
            ok = g.dedans(pr, pc)
            ids += [k] * int(ok.sum())
            rr += pr[ok].tolist()
            cc += pc[ok].tolist()
    return np.array(ids), np.array(rr), np.array(cc)


def habitants(feats: list[dict]) -> np.ndarray:
    """Habitants de chaque bâtiment résidentiel : population du carreau Insee répartie selon les logements."""
    car = pd.read_csv(DATA / "carreaux.csv")
    pop = {(int(x), int(y)): p for x, y, p in zip(car["x3035"], car["y3035"], car["pop"])}
    cen = np.array([shape(f["geometry"]).representative_point().coords[0] for f in feats])
    lx, ly = VERS_LAEA.transform(cen[:, 0], cen[:, 1])
    cle = list(zip((np.floor(np.asarray(lx) / 200) * 200).astype(int), (np.floor(np.asarray(ly) / 200) * 200).astype(int)))
    props = pd.DataFrame([f["properties"] for f in feats])
    res = props["usage_1"].fillna("").str.contains("Résidentiel")
    log = pd.to_numeric(props["nombre_de_logements"], errors="coerce").fillna(0)
    poids = np.where(res, np.maximum(log, 0), 0.0)
    d = pd.DataFrame({"cle": cle, "poids": poids, "res": res})
    tot = d.groupby("cle")["poids"].transform("sum")
    nres = d.groupby("cle")["res"].transform("sum")
    p = d["cle"].map(pop).fillna(0).to_numpy()
    hab = np.where(tot > 0, p * d["poids"] / tot.replace(0, 1), np.where(d["res"] & (nres > 0), p / nres.replace(0, 1), 0))
    return np.asarray(hab, float)


# ---------- Programme ----------
def main() -> None:
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    chemin = chemin_principal()
    couloir = LineString(chemin).buffer(COULOIR)
    g = assembler(couloir)
    print(f"Grille {g.ny} x {g.nx} à {RES:.0f} m, {np.isfinite(g.z).mean():.1%} renseignée ; rivière de {LineString(chemin).length / 1000:.1f} km")
    r, c, s, z_lit = profil(g, chemin)
    brut = ndimage.minimum_filter(np.where(np.isnan(g.z), np.inf, g.z), size=3)[r, c]
    pas = np.searchsorted(s, np.arange(0, s[-1], 100))
    pd.DataFrame({"s_m": s[pas].round(0), "fond_brut": np.where(np.isfinite(brut[pas]), brut[pas], np.nan).round(2), "fond": z_lit[pas].round(2)}).to_csv(OUT / "profil.csv", index=False)
    rem, proche, dist, lit = terrain_relatif(g, r, c, z_lit)
    seuil = seuil_connexion(rem, lit)
    q1, infos, bief = courbes_de_tarage(g, rem, seuil, proche, s, z_lit)
    st = pd.read_csv(DATA / "stations.csv")
    xy_lit = np.c_[g.x0 + (c + 0.5) * RES, g.y_haut - (r + 0.5) * RES]
    s_st, biefs_st = {}, {}
    for _, x in st.iterrows():
        k = int(np.argmin(np.linalg.norm(xy_lit - [x["x"], x["y"]], axis=1)))
        s_st[x["code_station"]], biefs_st[x["code_station"]] = float(s[k]), int(s[k] // BIEF)
    cal = calibrer(st, q1, biefs_st)
    rap = rapports_de_debit(st)
    f_b, n_b = facteurs_biefs(infos, s_st, rap), n_biefs(infos, s_st, cal)
    pr = periodes_de_retour()
    print(json.dumps({"calage": cal, "rapports": rap, "gumbel": pr["quantiles"], "q100_ic": pr["q100_ic"]}, indent=1))

    def hauteurs_biefs(q_aubagne: float) -> np.ndarray:
        return np.array([hauteur(q1[k], n_b[k], f_b[k] * q_aubagne) for k in range(len(infos))]).ravel()

    # Validation : cotes des plus hautes eaux de la crue centennale
    phe = pd.read_csv(DATA / "phe_q100.csv")
    pr_, pc_ = g.indices(phe["x"], phe["y"])
    ok = g.dedans(pr_, pc_)
    phe, pr_, pc_ = phe[ok], pr_[ok], pc_[ok]
    d_phe = dist[pr_, pc_]
    garde = (d_phe <= 300) & np.isfinite(seuil[pr_, pc_])
    phe, pr_, pc_ = phe[garde].reset_index(drop=True), pr_[garde], pc_[garde]
    k_phe = proche[pr_, pc_]
    b_phe = (s[k_phe] // BIEF).astype(int)

    def erreurs(q_a: float):
        h = hauteurs_biefs(q_a)[b_phe]
        return z_lit[k_phe] + h - phe["cote"].to_numpy(), seuil[pr_, pc_] < h

    grille_q = np.unique(np.r_[np.geomspace(5, 5000, 200), list(pr["quantiles"].values())])
    med = np.array([np.nanmedian(erreurs(q)[0]) if np.isfinite(erreurs(q)[0]).mean() > 0.5 else np.nan for q in grille_q])
    v = np.isfinite(med)
    q_phe = float(np.interp(0, med[v], grille_q[v])) if v.any() and med[v].min() < 0 < med[v].max() else float("nan")
    e100, dedans100 = erreurs(pr["quantiles"]["100"])
    e_phe, dedans_phe = erreurs(q_phe) if np.isfinite(q_phe) else (e100, dedans100)
    validation = {"points": int(len(phe)), "q100_gumbel": pr["quantiles"]["100"],
                  "erreur_mediane_q100": float(np.nanmedian(e100)), "ecart_absolu_median_q100": float(np.nanmedian(np.abs(e100))),
                  "dans_zone_q100": float(np.nanmean(dedans100)), "q_reproduisant_phe": q_phe,
                  "ecart_absolu_median_phe": float(np.nanmedian(np.abs(e_phe))), "part_a_50cm_phe": float(np.nanmean(np.abs(e_phe) <= 0.5)),
                  "part_a_1m_phe": float(np.nanmean(np.abs(e_phe) <= 1.0)), "dans_zone_phe": float(np.nanmean(dedans_phe))}
    print(json.dumps(validation, indent=1))

    # Bâtiments : débit à Aubagne à partir duquel chacun a 20 cm d'eau
    feats = json.loads((DATA / "batiments.geojson").read_text())["features"]
    ids, br, bc = cellules_batiments(g, feats)
    ok = np.isfinite(seuil[br, bc])
    ids, br, bc = ids[ok], br[ok], bc[ok]
    hc = np.maximum(seuil[br, bc], rem[br, bc] + 0.2)
    kb = bief[br, bc]
    qa = np.full(len(ids), np.inf)
    for k in np.unique(kb):
        m = kb == k
        qa[m] = np.interp(hc[m], HAUTEURS, q1[k], right=np.inf) / n_b[k] / f_b[k]
    q_crit = np.full(len(feats), np.inf)
    np.minimum.at(q_crit, ids, qa)
    hab = habitants(feats)
    props = pd.DataFrame([f["properties"] for f in feats])
    logements = pd.to_numeric(props["nombre_de_logements"], errors="coerce").fillna(0).to_numpy()
    expo = []
    for q in np.geomspace(5, 1500, 120):
        m = q_crit <= q
        expo.append({"q": float(q), "batiments": int(m.sum()), "logements": float(logements[m].sum()), "habitants": float(hab[m].sum())})
    expo = pd.DataFrame(expo)
    scen = {}
    for nom, q in [(f"T{t}", pr["quantiles"][str(t)]) for t in PERIODES] + [("PHE", q_phe), ("record", max(m["q"] for m in pr["maxima"]))]:
        if not np.isfinite(q):
            continue
        m = q_crit <= q
        h = hauteurs_biefs(q)
        inonde = np.isfinite(seuil) & (seuil < h[bief])
        scen[nom] = {"q_aubagne": float(q), "batiments": int(m.sum()), "logements": float(logements[m].sum()),
                     "habitants": float(hab[m].sum()), "surface_km2": float(inonde.sum() * RES * RES / 1e6)}
    print(json.dumps(scen, indent=1))

    # Exports pour le tableau de bord
    exporter(g, seuil, rem, bief, chemin, feats, q_crit, hab, logements)
    res = {"grille": {"lignes": g.ny, "colonnes": g.nx, "resolution_m": RES, "riviere_km": float(LineString(chemin).length / 1000),
                      "cellules": int(np.isfinite(rem).sum())},
           "stations": [{"code": x["code_station"], "nom": x["nom"], "lon": float(x["longitude_station"]), "lat": float(x["latitude_station"]),
                         "s": s_st[x["code_station"]], "bief": biefs_st[x["code_station"]], **cal[x["code_station"]], "rapport": rap[x["code_station"]]}
                        for _, x in st.iterrows()],
           "periodes_de_retour": pr, "validation": validation, "scenarios": scen,
           "batiments": {"total_couloir": len(feats), "jamais_touches_1500": int((~np.isfinite(q_crit) | (q_crit > 1500)).sum())}}
    page = dict(res)
    page["biefs"] = {"s": infos["s_debut"].round(0).tolist(), "n": np.round(n_b, 4).tolist(), "f": np.round(f_b, 4).tolist(),
                     "q1": np.round(q1, 2).tolist()}
    page["hauteurs"] = HAUTEURS.tolist()
    page["exposition"] = expo.round(1).to_dict("records")
    page["recent"] = {x["code_station"]: recent_page(x["code_station"]) for _, x in st.iterrows()}
    texte = lambda o, **kw: re.sub(r"\b(NaN|-?Infinity)\b", "null", json.dumps(o, ensure_ascii=False, default=float, **kw))
    (OUT / "resultats.json").write_text(texte(res, indent=1))
    expo.to_csv(OUT / "exposition.csv", index=False)
    (DOCS / "donnees.json").write_text(texte(page, separators=(",", ":")))


def recent_page(code: str) -> list:
    rc = pd.read_csv(DATA / f"recent_{code}.csv", index_col=0)
    rc = rc[rc.index >= (pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=30)).strftime("%Y-%m-%d")]
    return [[t[:16], None if pd.isna(q) else round(q / 1000, 2)] for t, q in zip(rc.index, rc["Q"])][::3]


def exporter(g: Grille, seuil, rem, bief, chemin, feats, q_crit, hab, logements) -> None:
    """Deux images à 9 m (seuil de connexion et terrain relatif, en cm sur 16 bits, numéro de bief), le tracé et
    les bâtiments susceptibles d'être touchés, en coordonnées géographiques."""
    f = 3
    ny, nx = g.ny // f * f, g.nx // f * f
    bloc = lambda a, fn: fn(fn(a[:ny, :nx].reshape(ny // f, f, nx // f, f), axis=3), axis=1)
    t = bloc(np.where(np.isfinite(seuil), seuil, 1e4), np.min)
    rm = bloc(np.where(np.isfinite(rem), rem, 1e4), np.min)
    b = bief[:ny:f, :nx:f]
    valide = t < 20
    tc = np.clip(np.round(t * 100), 0, 65534).astype(np.uint16)
    rc = np.clip(np.round((rm + 5) * 100), 0, 65534).astype(np.uint16)     # décalé de 5 m : terrain sous le fond possible
    img1 = np.dstack([tc >> 8, tc & 255, np.clip(b, 0, 254), np.where(valide, 255, 0)]).astype(np.uint8)
    img2 = np.dstack([rc >> 8, rc & 255, np.zeros_like(tc), np.where(valide, 255, 0)]).astype(np.uint8)
    Image.fromarray(img1, "RGBA").save(DOCS / "seuil.png")
    Image.fromarray(img2, "RGBA").save(DOCS / "terrain.png")
    coins = [(g.x0, g.y_haut), (g.x0 + nx * RES, g.y_haut), (g.x0 + nx * RES, g.y_haut - ny * RES), (g.x0, g.y_haut - ny * RES)]
    lon, lat = VERS_WGS.transform([x for x, _ in coins], [y for _, y in coins])
    (DOCS / "image.json").write_text(json.dumps({"coins": [[round(a, 6), round(b_, 6)] for a, b_ in zip(lon, lat)], "largeur": nx // f, "hauteur": ny // f}))
    lo, la = VERS_WGS.transform(chemin[:, 0], chemin[:, 1])
    (DOCS / "riviere.geojson").write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": {
        "type": "LineString", "coordinates": [[round(a, 6), round(b_, 6)] for a, b_ in zip(lo, la)][::3]}}))
    sortie = []
    for k, ft in enumerate(feats):
        if not np.isfinite(q_crit[k]) or q_crit[k] > 1500:
            continue
        geo = shape(ft["geometry"]).simplify(0.5)
        polys = geo.geoms if geo.geom_type.startswith("Multi") else [geo]
        anneaux = []
        for p in polys:
            x, y = np.asarray(p.exterior.coords)[:, 0], np.asarray(p.exterior.coords)[:, 1]
            a, b_ = VERS_WGS.transform(x, y)
            anneaux.append([[[round(u, 6), round(v, 6)] for u, v in zip(a, b_)]])
        haut = ft["properties"].get("hauteur") or 6
        sortie.append({"type": "Feature", "properties": {"q": round(float(q_crit[k]), 1), "h": round(float(haut), 1),
                                                         "hab": round(float(hab[k]), 1), "log": int(logements[k])},
                       "geometry": {"type": "MultiPolygon", "coordinates": anneaux}})
    (DOCS / "batiments.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": sortie}, separators=(",", ":")))
    print(f"{len(sortie)} bâtiments exportés pour la carte 3D")


if __name__ == "__main__":
    main()
