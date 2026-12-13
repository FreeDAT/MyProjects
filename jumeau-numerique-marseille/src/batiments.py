"""Tuile par tuile, le LiDAR HD est superposé aux emprises de la BD TOPO. Chaque bâtiment de Marseille en reçoit :

- sa hauteur mesurée et la surface de son toit ;
- le soleil que ce toit reçoit sur une année type, ombres des voisins, des arbres et des collines comprises ;
- le nombre d'arbres bien établis (5 m et plus) à moins de 25 m de ses murs.

L'orthophoto infrarouge de l'IGN est superposée à son tour : un pixel haut n'est un arbre que si son indice de végétation
dépasse un seuil, calé sur la ville entre deux références sûres (les toits, et les objets hauts éloignés de tout bâtiment).
Pixel par pixel, ce seuil laisse du bruit (taches isolées, bords de houppiers déchiquetés, ombres) : le masque est donc
régularisé par un modèle d'Ising. Chaque pixel reçoit la cote de végétation que lui donne l'infrarouge (régression
logistique calée sur les références), et paie un coût β pour chaque voisin de classe différente ; la carte la plus probable
est obtenue exactement par une coupe minimale de graphe (Greig, Porteous et Seheult, 1989). β = 0 redonne le seuil simple ;
β est choisi sur des tuiles de réglage et le gain est mesuré sur des tuiles de test, distinctes des tuiles de calage.
Chaque mètre carré tombe ainsi dans une des six classes d'occupation du sol : bâti, arbre, végétation basse, herbe, sol
minéral, objet haut non végétal (véhicule, mât, grue, mur). Chaque carreau de 200 m de l'Insee reçoit ses surfaces par
classe et le nombre de houppiers détectés.

Le calcul du soleil reprend la méthode du jumeau détaillé du 3e arrondissement (horizon de chaque mètre carré de toit dans
72 directions jusqu'à 200 m, soleil heure par heure, ciel diffus selon la part de ciel visible), en y ajoutant l'horizon
lointain des collines, lu sur le relief à 50 m jusqu'à 15 km.

Usage : python src/batiments.py
"""
from __future__ import annotations

import json
import time

import maxflow
import numpy as np
import pandas as pd
from numba import njit, prange
from PIL import Image, ImageDraw
from pyproj import Transformer
from scipy import ndimage
from scipy.spatial import cKDTree
from sklearn.linear_model import LogisticRegression
from shapely import distance as sdistance, points as spoints
from shapely.geometry import MultiPolygon, Polygon

from donnees import CENTRE, COTE, DATA, HALO, INCONNU, N, RASTERS, RES, SOURCES, boite_tuile, lire_bati, lire_irc, lire_rasters

PRODUITS = DATA / "produits"
N_AZ = 72                      # directions d'horizon (tous les 5°)
D_PROCHE = 200.0               # m : horizon lu sur le modèle de surface à 1 m
D_LOIN = 15_000.0              # m : horizon des collines lu sur le relief à 50 m
DZ_TOIT = 0.2                  # m au-dessus du toit, comme un panneau posé
H_TOIT_MIN = 2.0               # m : en dessous, le pixel d'une emprise n'est pas compté comme toit
SEUIL_ARBRE, SEUIL_BAS = 3.0, 0.5
H_ARBRE_ETABLI = 5.0           # m : arbre « bien établi » de la règle 3-30-300
RAYON_ARBRES = 25.0            # m autour des murs
RECUL_MUR = 2                  # m : un sommet d'arbre à moins de 2 m d'une emprise est écarté (bord de toit mal recalé)
SEUIL_TOIT = 1100.0            # kWh/m²/an : toit retenu pour des panneaux (même seuil que le jumeau détaillé)
VERS_3035 = Transformer.from_crs("EPSG:2154", "EPSG:3035", always_xy=True)


# ---------- Soleil ----------
def position_soleil(t_utc: pd.DatetimeIndex, lat: float, lon: float) -> tuple[np.ndarray, np.ndarray]:
    """Azimut (degrés, depuis le nord, sens horaire) et hauteur (degrés) du soleil, formules de la NOAA."""
    j = t_utc.dayofyear.to_numpy()
    h = t_utc.hour.to_numpy() + t_utc.minute.to_numpy() / 60
    g = 2 * np.pi / 365 * (j - 1 + (h - 12) / 24)
    eq = 229.18 * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g) - 0.014615 * np.cos(2 * g) - 0.040849 * np.sin(2 * g))
    dec = (0.006918 - 0.399912 * np.cos(g) + 0.070257 * np.sin(g) - 0.006758 * np.cos(2 * g) + 0.000907 * np.sin(2 * g)
           - 0.002697 * np.cos(3 * g) + 0.00148 * np.sin(3 * g))
    ha = np.radians((h * 60 + eq + 4 * lon) / 4 - 180)
    la = np.radians(lat)
    est = -np.cos(dec) * np.sin(ha)
    nord = np.sin(dec) * np.cos(la) - np.cos(dec) * np.cos(ha) * np.sin(la)
    haut = np.sin(dec) * np.sin(la) + np.cos(dec) * np.cos(ha) * np.cos(la)
    return np.degrees(np.arctan2(est, nord)) % 360, np.degrees(np.arcsin(np.clip(haut, -1, 1)))


def lire_tmy(fichier=None) -> pd.DataFrame:
    d = pd.read_csv(fichier or SOURCES / "tmy.csv")
    t = pd.to_datetime(d["time(UTC)"], format="%Y%m%d:%H%M", utc=True)
    d["t"] = t.map(lambda x: x.replace(year=2025))
    d["az"], d["el"] = position_soleil(pd.DatetimeIndex(d["t"]), *CENTRE)
    return d


def paquets(az: np.ndarray, el: np.ndarray, poids: np.ndarray, pas_az: float = 2.0, pas_el: float = 1.0):
    """Regroupe les heures par position du soleil (2° d'azimut, 1° de hauteur) : un test d'ombre par paquet."""
    m = (el > 0.5) & (poids > 0)
    d = pd.DataFrame({"ia": np.floor(az[m] / pas_az).astype(int), "ie": np.floor(el[m] / pas_el).astype(int), "az": az[m], "el": el[m], "w": poids[m]})
    g = d.groupby(["ia", "ie"]).agg(az=("az", "mean"), el=("el", "mean"), w=("w", "sum")).reset_index()
    return g["az"].to_numpy(np.float64), g["el"].to_numpy(np.float64), g["w"].to_numpy(np.float64)


def soleil_annuel() -> dict:
    """Paquets de soleil direct (Wh/m² sur un plan horizontal) et rayonnement diffus de l'année type."""
    tmy = lire_tmy()
    el = tmy["el"].to_numpy()
    az_b, el_b, w_b = paquets(tmy["az"].to_numpy(), el, tmy["Gb(n)"].to_numpy(float) * np.sin(np.radians(np.maximum(el, 0))))
    return {"az": az_b, "el": el_b, "w": w_b, "diffus": float(tmy["Gd(h)"].sum()), "global": float(tmy["G(h)"].sum())}


@njit(parallel=True, cache=True)
def soleil_toits(dsm, lignes, colonnes, bat, loin, az_b, el_b, w_b, n_az, d_max, res, dz):
    """Pour chaque pixel de toit : soleil direct de l'année (somme des paquets au-dessus de l'horizon) et part de ciel visible.
    L'horizon est le plus haut de l'horizon proche (modèle de surface, pas à pas jusqu'à d_max) et de l'horizon lointain du
    bâtiment (demi-degrés, calculé à part sur le relief)."""
    n = lignes.shape[0]
    direct = np.zeros(n, np.float32)
    ciel = np.zeros(n, np.float32)
    ny, nx = dsm.shape
    zmax = dsm.max()
    pas = 360.0 / n_az
    for p in prange(n):
        i, j = lignes[p], colonnes[p]
        z0 = dsm[i, j] + dz
        hz = np.empty(n_az, np.float32)
        s = 0.0
        for k in range(n_az):
            a = 2 * np.pi * k / n_az
            dx, dy = np.sin(a), -np.cos(a)
            best = 0.0
            d = 1.0
            while d * res <= d_max:
                if (zmax - z0) / (d * res) <= best:
                    break
                ii, jj = int(round(i + dy * d)), int(round(j + dx * d))
                if ii < 0 or ii >= ny or jj < 0 or jj >= nx:
                    break
                t = (dsm[ii, jj] - z0) / (d * res)
                if t > best:
                    best = t
                d += 1.0 if d < 40 else (2.0 if d < 100 else 4.0)
            h = np.degrees(np.arctan(best))
            hl = 0.5 * loin[bat[p], k]
            if hl > h:
                h = hl
            hz[k] = h
            c = np.cos(np.radians(h))
            s += c * c
        ciel[p] = s / n_az
        tot = 0.0
        for b in range(az_b.shape[0]):
            q = az_b[b] / pas
            k0 = int(q) % n_az
            k1 = (k0 + 1) % n_az
            f = q - int(q)
            if el_b[b] > (1 - f) * hz[k0] + f * hz[k1]:
                tot += w_b[b]
        direct[p] = tot
    return direct, ciel


@njit(parallel=True, cache=True)
def horizon_lointain(relief, x0, y1, res, xs, ys, zs, n_az, d_min, d_max):
    """Hauteur angulaire (demi-degrés) des collines vues depuis chaque point, de d_min à d_max, sur le relief à 50 m."""
    n = xs.shape[0]
    out = np.zeros((n, n_az), np.uint8)
    ny, nx = relief.shape
    for p in prange(n):
        for k in range(n_az):
            a = 2 * np.pi * k / n_az
            dx, dy = np.sin(a), np.cos(a)
            best = 0.0
            d = d_min
            while d <= d_max:
                c = int((xs[p] + dx * d - x0) / res)
                r = int((y1 - (ys[p] + dy * d)) / res)
                if r < 0 or r >= ny or c < 0 or c >= nx:
                    break
                t = (relief[r, c] - zs[p]) / d
                if t > best:
                    best = t
                d += 50.0 if d < 2000 else (100.0 if d < 6000 else 250.0)
            out[p, k] = min(180, int(round(2 * np.degrees(np.arctan(best)))))
    return out


# ---------- Géométrie ----------
def polygone(g: list) -> MultiPolygon | Polygon:
    """Emprise d'un bâtiment ; une géométrie invalide (anneau qui se recoupe) est réparée, une géométrie vide reste vide."""
    polys = [Polygon(p[0], p[1:]) for p in g if len(p[0]) >= 4]
    if not polys:
        return Polygon()
    geom = polys[0] if len(polys) == 1 else MultiPolygon(polys)
    return geom if geom.is_valid else geom.buffer(0)


def num(p: pd.DataFrame, colonne: str) -> pd.Series:
    return pd.to_numeric(p[colonne], errors="coerce") if colonne in p else pd.Series(np.nan, index=p.index)


def texte(p: pd.DataFrame, colonne: str) -> pd.Series:
    return p[colonne] if colonne in p else pd.Series(None, index=p.index, dtype=object)


def rasteriser(feats: list[dict], bbox: tuple[float, float, float, float], n: int = N) -> np.ndarray:
    """Numéro (à partir de 1) du bâtiment qui couvre chaque pixel d'un mètre, 0 hors bâti ; cours intérieures remises à 0."""
    x0, y1 = bbox[0], bbox[3]
    img = Image.new("I", (n, n), 0)
    d = ImageDraw.Draw(img)
    px = lambda anneau: [((p[0] - x0) / RES, (y1 - p[1]) / RES) for p in anneau]
    trous = []
    for k, f in enumerate(feats, start=1):
        for poly in f["g"]:
            if len(poly[0]) >= 3:
                d.polygon(px(poly[0]), fill=k)
            trous += [px(a) for a in poly[1:] if len(a) >= 3]
    for a in trous:
        d.polygon(a, fill=0)
    return np.asarray(img, dtype=np.int32)


def cle_carreau(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Carreau de 200 m de la grille européenne (EPSG:3035) contenant chaque point Lambert-93, codé x * 10^7 + y."""
    ex, ny = VERS_3035.transform(x, y)
    return (np.floor(np.asarray(ex) / 200) * 200).astype(np.int64) * 10_000_000 + (np.floor(np.asarray(ny) / 200) * 200).astype(np.int64)


BETAS = (0.0, 0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0)      # coûts d'un désaccord entre voisins testés pour le modèle d'Ising
COTE_MAX = 8.0                                          # cote logistique bornée : aucun pixel n'est certain à lui seul
VOISINS = np.array([[0, 0, 0], [0, 0, 1], [0, 1, 0]])  # voisin de droite et voisin du dessous : 4-voisinage, chaque paire une fois


def cote_vegetation(ndvi: np.ndarray, a: float, b: float) -> np.ndarray:
    """Logarithme de la cote « végétal contre non végétal » de chaque pixel ; nulle (aucune information) hors de l'image."""
    l = np.clip(a + b * ndvi.astype(np.float32), -COTE_MAX, COTE_MAX)
    l[ndvi == INCONNU] = 0.0
    return l


def ising(cote: np.ndarray, beta: float) -> np.ndarray:
    """Carte binaire la plus probable a posteriori d'un modèle d'Ising : minimise Σ coût d'attache aux données + β × (nombre
    de paires de voisins de classes différentes). L'énergie est sous-modulaire : la coupe minimale donne l'optimum exact."""
    if beta <= 0:
        return cote > 0
    g = maxflow.Graph[float]()
    ids = g.add_grid_nodes(cote.shape)
    g.add_grid_edges(ids, weights=beta, structure=VOISINS, symmetric=True)
    # côté puits = végétal : un pixel végétal paie max(0, -cote), un pixel non végétal paie max(0, cote)
    g.add_grid_tedges(ids, np.maximum(0.0, -cote), np.maximum(0.0, cote))
    g.maxflow()
    return g.get_grid_segments(ids)


def vegetal(ndvi: np.ndarray | None, modele: dict | None, forme: tuple) -> np.ndarray:
    """Vrai là où l'orthophoto infrarouge voit de la végétation, après régularisation d'Ising ; sans image ou sans modèle,
    tout est supposé végétal ; hors de l'image (bord, nuage), aussi."""
    if ndvi is None or not modele or modele.get("a") is None:
        return np.ones(forme, bool)
    v = ising(cote_vegetation(ndvi, modele["a"], modele["b"]), modele.get("beta", 0.0))
    return v | (ndvi == INCONNU)


def houppiers(mnh: np.ndarray, bati: np.ndarray, veg: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Sommets d'arbres : maxima locaux (fenêtre de 5 m) du modèle de hauteur lissé, à 3 m et plus, sur de la végétation et
    à 2 m au moins de toute emprise de bâtiment. Renvoie les lignes, colonnes et hauteurs des sommets."""
    exclu = ndimage.binary_dilation(bati, iterations=RECUL_MUR)
    if veg is not None:
        exclu |= ~veg
    chm = np.where(exclu, 0.0, np.nan_to_num(mnh, nan=0.0)).astype(np.float32)
    lisse = ndimage.gaussian_filter(chm, 1.0)
    sommet = (lisse == ndimage.maximum_filter(lisse, size=5)) & (lisse >= SEUIL_ARBRE) & (chm >= SEUIL_ARBRE)
    r, c = np.nonzero(sommet)
    return r, c, chm[r, c]


def references(i: int, j: int, strict: bool):
    """Pixels de référence d'une tuile : toits (à l'intérieur des emprises, 3 m et plus) et objets hauts hors bâti (5 m et
    plus), presque tous des arbres. Strictes pour caler la cote (loin des bords) ; larges pour régler et tester (bords de
    houppiers, petits arbres et rebords de toits compris, là où le lissage peut se tromper)."""
    mnh, mns = lire_rasters(i, j)
    ndvi = lire_irc(i, j)
    if mns is None or ndvi is None:
        return None
    bati = rasteriser(lire_bati(i, j), boite_tuile(i, j)) > 0
    hz = np.nan_to_num(mnh, nan=0.0)
    connu = ndvi != INCONNU
    toit = ndimage.binary_erosion(bati, iterations=2 if strict else 1) & (hz >= 3) & connu
    arbre = (ndimage.distance_transform_edt(~bati) >= (10 if strict else 3)) & (hz >= 5) & connu
    return ndvi, toit, arbre


def justesse(v: np.ndarray, toit: np.ndarray, arbre: np.ndarray) -> tuple[float, float]:
    return float((~v[toit]).sum()), float(v[arbre].sum())


def calibrer_vegetation(liste: list[tuple[int, int]], max_tuiles: int = 60, cadre: int = 700) -> dict:
    """Trois jeux de tuiles distincts, pris en alternance : calage (cote logistique de l'indice de végétation, références
    strictes), réglage (choix de β, références larges, sur un cadre central de 700 m) et test (seuil simple contre Ising).
    Critère : justesse équilibrée, moyenne des taux de bon classement des toits et des arbres."""
    avec = [(i, j) for i, j in liste if (RASTERS / f"{i}_{j}_irc.npz").exists()]
    if not avec:
        return {"a": None, "tuiles_avec_infrarouge": 0}
    pas = max(1, len(avec) // max_tuiles)
    choix = avec[::pas]
    calage, reglage, test = choix[0::3], choix[1::3], choix[2::3]
    if len(choix) < 3:                                                 # très peu de tuiles : on cale et on teste sur les mêmes
        calage = reglage = test = choix
    h_toit, h_arbre = np.zeros(201), np.zeros(201)
    for i, j in calage:
        r = references(i, j, strict=True)
        if r is None:
            continue
        ndvi, toit, arbre = r
        h_toit += np.bincount(ndvi[toit].astype(np.int64) + 100, minlength=201)[:201]
        h_arbre += np.bincount(ndvi[arbre].astype(np.int64) + 100, minlength=201)[:201]
    if h_toit.sum() < 1000 or h_arbre.sum() < 1000:
        return {"a": None, "tuiles_avec_infrarouge": len(avec)}
    # régression logistique de la classe sur l'indice, classes équilibrées : la cote est nulle au seuil de meilleure justesse
    v = np.arange(201) - 100.0
    poids = np.r_[h_toit / h_toit.sum(), h_arbre / h_arbre.sum()]
    garde = poids > 0
    m = LogisticRegression(C=1e6, max_iter=1000).fit(np.r_[v, v][garde, None] / 100, np.r_[np.zeros(201), np.ones(201)][garde], sample_weight=1e4 * poids[garde])
    a, b = float(m.intercept_[0]), float(m.coef_[0, 0] / 100)
    mediane = lambda h: int(np.searchsorted(np.cumsum(h) / h.sum(), 0.5)) - 100

    def evaluer(tuiles, betas, coupe):
        bons = {beta: np.zeros(4) for beta in betas}             # toits bien classés, arbres bien classés, pixels végétaux, dont en miettes
        n = np.zeros(2)
        for i, j in tuiles:
            r = references(i, j, strict=False)
            if r is None:
                continue
            ndvi, toit, arbre = r
            if coupe:
                k0 = (ndvi.shape[0] - cadre) // 2
                sl = (slice(k0, k0 + cadre), slice(k0, k0 + cadre))
                ndvi, toit, arbre = ndvi[sl], toit[sl], arbre[sl]
            cote = cote_vegetation(ndvi, a, b)
            n += (toit.sum(), arbre.sum())
            for beta in betas:
                v = ising(cote, beta)
                miettes = 0.0
                if not coupe:                                        # végétation en taches de moins de 5 m² : le bruit que l'on veut ôter
                    lab, nb = ndimage.label(v, structure=np.ones((3, 3)))
                    taille = np.bincount(lab.ravel(), minlength=nb + 1)
                    taille[0] = 0
                    miettes = float(taille[taille < 5].sum())
                bons[beta] += (*justesse(v, toit, arbre), float(v.sum()), miettes)
        return {beta: (0.5 * (x[0] / max(n[0], 1) + x[1] / max(n[1], 1)), x[0] / max(n[0], 1), x[1] / max(n[1], 1), x[3] / max(x[2], 1))
                for beta, x in bons.items()}

    t0 = time.time()
    reg = evaluer(reglage, BETAS, coupe=True)
    meilleur = max(r[0] for r in reg.values())
    beta = min(bt for bt, r in reg.items() if r[0] >= meilleur - 0.0005)   # à un demi-millième près, le lissage le plus faible
    tst = evaluer(test, sorted({0.0, beta}), coupe=False)
    print(f"modèle d'Ising : réglage {[(bt, round(r[0], 4)) for bt, r in reg.items()]}, β = {beta} ({time.time() - t0:.0f} s)", flush=True)
    return {"a": a, "b": b, "seuil": int(np.ceil(-a / b)) if b > 0 else None, "beta": beta,
            "reglage": [{"beta": bt, "justesse": r[0]} for bt, r in reg.items()],
            "test_seuil": {"justesse": tst[0.0][0], "toits_bien_classes": tst[0.0][1], "arbres_bien_classes": tst[0.0][2], "part_en_miettes": tst[0.0][3]},
            "test_ising": {"justesse": tst[beta][0], "toits_bien_classes": tst[beta][1], "arbres_bien_classes": tst[beta][2], "part_en_miettes": tst[beta][3]},
            "mediane_toits": mediane(h_toit), "mediane_arbres": mediane(h_arbre), "pixels_de_toit": float(h_toit.sum()), "pixels_d_arbre": float(h_arbre.sum()),
            "tuiles_avec_infrarouge": len(avec), "tuiles_calage": len(calage), "tuiles_reglage": len(reglage), "tuiles_test": len(test)}


def sommes_par_carreau(mnh: np.ndarray, ident: np.ndarray, bbox, arbres_rc: tuple, veg: np.ndarray | None = None,
                       veg_haut: np.ndarray | None = None) -> pd.DataFrame:
    """Surfaces par classe d'occupation du sol dans chaque carreau, sur le kilomètre central de la tuile (la marge appartient
    aux tuiles voisines). Sans orthophoto infrarouge, tout ce qui dépasse 0,5 m hors bâti est compté végétal, et rien n'est
    compté en herbe."""
    c0 = int(HALO / RES)
    n = int(COTE / RES)
    coupe = lambda a: a[c0:c0 + n, c0:c0 + n].ravel()
    h, idt = coupe(mnh), coupe(ident)
    connu = veg is not None
    v = coupe(veg) if connu else np.ones(h.shape, bool)
    vh = coupe(veg_haut) if veg_haut is not None else v            # pour ce qui est haut : végétation à 2 m près (dévers de l'orthophoto)
    xs = bbox[0] + HALO + RES * (np.arange(n) + 0.5)
    ys = bbox[3] - HALO - RES * (np.arange(n) + 0.5)
    X, Y = np.meshgrid(xs, ys)
    cle = cle_carreau(X.ravel(), Y.ravel())
    valide = ~np.isnan(h)
    hz = np.where(valide, h, 0.0)
    bati = valide & (idt > 0)
    hors = valide & ~bati
    haut, moyen, ras = hz >= SEUIL_ARBRE, (hz >= SEUIL_BAS) & (hz < SEUIL_ARBRE), hz < SEUIL_BAS
    classes = {"px": np.ones_like(valide), "valides": valide, "bati": bati, "arbre": hors & haut & vh, "bas": hors & moyen & vh,
               "herbe": hors & ras & v & connu, "objets": hors & ~ras & ~vh, "mineral": hors & ras & ~(v & connu),
               "arbre_brut": hors & haut, "bati_haut": bati & (hz >= H_TOIT_MIN), "infrarouge": valide & connu}
    u, inv = np.unique(cle, return_inverse=True)
    out = pd.DataFrame({"cle": u})
    for nom, m in classes.items():
        out[nom] = np.bincount(inv, weights=m.astype(np.float64), minlength=len(u))
    out["h_bati"] = np.bincount(inv, weights=np.where(classes["bati_haut"], hz, 0.0), minlength=len(u))
    out["h_arbre"] = np.bincount(inv, weights=np.where(classes["arbre"], hz, 0.0), minlength=len(u))
    r, c, ha = arbres_rc
    coeur = (r >= c0) & (r < c0 + n) & (c >= c0) & (c < c0 + n)
    cle_a = cle_carreau(bbox[0] + RES * (c[coeur] + 0.5), bbox[3] - RES * (r[coeur] + 0.5))
    for nom, m in (("arbres", np.ones(coeur.sum(), bool)), ("arbres_etablis", ha[coeur] >= H_ARBRE_ETABLI)):
        s_ = pd.Series(m.astype(float)).groupby(cle_a).sum()
        out[nom] = out["cle"].map(s_).fillna(0.0)
    return out


def arbres_autour(polys: list, centres: np.ndarray, xy_arbres: np.ndarray, rayon: float = RAYON_ARBRES) -> np.ndarray:
    """Nombre de sommets d'arbres à moins de `rayon` mètres des murs de chaque bâtiment."""
    out = np.zeros(len(polys), np.int32)
    if len(xy_arbres) == 0 or len(polys) == 0:
        return out
    arbre = cKDTree(xy_arbres)
    etendue = np.array([max(p.bounds[2] - p.bounds[0], p.bounds[3] - p.bounds[1]) for p in polys])
    for k, voisins in enumerate(arbre.query_ball_point(centres, etendue + rayon)):
        if voisins:
            out[k] = int((sdistance(polys[k], spoints(xy_arbres[voisins])) <= rayon).sum())
    return out


# ---------- Une tuile ----------
def traiter(i: int, j: int, relief: dict, soleil: dict, modele_veg: dict | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    bbox = boite_tuile(i, j)
    mnh, mns = lire_rasters(i, j)
    feats = lire_bati(i, j) if mns is not None else []
    ident = rasteriser(feats, bbox)
    bati = ident > 0
    ndvi = lire_irc(i, j) if modele_veg and modele_veg.get("a") is not None else None
    veg = vegetal(ndvi, modele_veg, mnh.shape) if ndvi is not None else None
    # l'orthophoto n'est pas redressée objet par objet : un houppier y est décalé de quelques mètres. Pour ce qui est haut,
    # on accepte donc de la végétation à 2 m près ; au sol (herbe ou minéral), l'image est exacte.
    veg_haut = ndimage.binary_dilation(veg, iterations=2) if veg is not None else None
    r_a, c_a, h_a = houppiers(mnh, bati, veg_haut)
    car = sommes_par_carreau(mnh, ident, bbox, (r_a, c_a, h_a), veg, veg_haut)
    if not feats:
        return pd.DataFrame(), car

    polys = [polygone(f["g"]) for f in feats]
    centres = np.array([[p.centroid.x, p.centroid.y] if not p.is_empty else [np.nan, np.nan] for p in polys])
    x0c, y0c = i * COTE, j * COTE
    ici = (centres[:, 0] >= x0c) & (centres[:, 0] < x0c + COTE) & (centres[:, 1] >= y0c) & (centres[:, 1] < y0c + COTE)
    if not ici.any():
        return pd.DataFrame(), car
    nb = len(feats)
    hz = np.nan_to_num(mnh, nan=0.0)
    toit = bati & (hz >= H_TOIT_MIN)
    surface = np.nan_to_num(mns, nan=0.0).astype(np.float64)
    px = np.bincount(ident[bati], minlength=nb + 1)[1:]
    toit_px = np.bincount(ident[toit], minlength=nb + 1)[1:]
    h_somme = np.bincount(ident[toit], weights=hz[toit], minlength=nb + 1)[1:]
    z_somme = np.bincount(ident[toit], weights=surface[toit], minlength=nb + 1)[1:]
    h_lidar = np.where(toit_px > 0, h_somme / np.maximum(toit_px, 1), np.nan)
    z_toit = np.where(toit_px > 0, z_somme / np.maximum(toit_px, 1), np.nan)

    # soleil sur les toits des bâtiments de la tuile
    garde = ici & (toit_px > 0)
    local = np.full(nb + 1, -1, np.int64)
    local[1:][garde] = np.arange(garde.sum())
    sel = toit & (local[ident] >= 0)
    lignes, colonnes = np.nonzero(sel)
    irr = np.full(nb, np.nan)
    fav_px, e_fav, ciel_moy = np.zeros(nb), np.zeros(nb), np.full(nb, np.nan)
    if len(lignes):
        loin = horizon_lointain(relief["z"], relief["x0"], relief["y1"], relief["res"], centres[garde, 0], centres[garde, 1],
                                z_toit[garde].astype(np.float64), N_AZ, D_PROCHE, D_LOIN)
        b_loc = local[ident[lignes, colonnes]]
        direct, ciel = soleil_toits(surface, lignes.astype(np.int64), colonnes.astype(np.int64), b_loc, loin, soleil["az"], soleil["el"],
                                    soleil["w"], N_AZ, D_PROCHE, RES, DZ_TOIT)
        annuel = direct / 1000 + ciel * soleil["diffus"] / 1000                 # kWh/m²/an, plan horizontal
        ng = int(garde.sum())
        n_px = np.bincount(b_loc, minlength=ng)
        bon = annuel >= SEUIL_TOIT
        irr[garde] = np.bincount(b_loc, weights=annuel, minlength=ng) / np.maximum(n_px, 1)
        ciel_moy[garde] = np.bincount(b_loc, weights=ciel, minlength=ng) / np.maximum(n_px, 1)
        fav_px[garde] = np.bincount(b_loc[bon], minlength=ng)
        e_fav[garde] = np.bincount(b_loc[bon], weights=annuel[bon], minlength=ng)

    etabli = h_a >= H_ARBRE_ETABLI
    xy_arbres = np.c_[bbox[0] + RES * (c_a[etabli] + 0.5), bbox[3] - RES * (r_a[etabli] + 0.5)]
    idx = np.nonzero(ici)[0]
    n_arbres = arbres_autour([polys[k] for k in idx], centres[idx], xy_arbres)

    p = pd.DataFrame([feats[k]["p"] for k in idx])
    bat = pd.DataFrame({
        "cleabs": p["cleabs"].to_numpy(), "tuile": f"{i}_{j}", "rang": idx, "x": centres[idx, 0].round(1), "y": centres[idx, 1].round(1),
        "aire": np.array([polys[k].area for k in idx]).round(1), "px": px[idx], "toit_px": toit_px[idx],
        "h_lidar": h_lidar[idx].round(2), "z_toit": z_toit[idx].round(1), "irr": irr[idx].round(1), "ciel": ciel_moy[idx].round(3),
        "fav_px": fav_px[idx], "e_fav": e_fav[idx].round(0), "arbres25": n_arbres, "cle": cle_carreau(centres[idx, 0], centres[idx, 1]),
        "usage_1": texte(p, "usage_1").to_numpy(), "usage_2": texte(p, "usage_2").to_numpy(), "nature": texte(p, "nature").to_numpy(),
        "leger": texte(p, "construction_legere").to_numpy(), "etat": texte(p, "etat_de_l_objet").to_numpy(),
        "logements": num(p, "nombre_de_logements").to_numpy(), "etages": num(p, "nombre_d_etages").to_numpy(),
        "hauteur_bdtopo": num(p, "hauteur").to_numpy(),
        "annee": pd.to_numeric(texte(p, "date_d_apparition").astype(str).str[:4], errors="coerce").to_numpy(),
        "toiture": texte(p, "materiaux_de_la_toiture").astype(str).to_numpy()})
    return bat, car


def charger_relief() -> dict:
    with np.load(SOURCES / "relief.npz") as r:
        z, bbox = r["z"].astype(np.float64), r["bbox"]
    return {"z": z, "x0": float(bbox[0]), "y1": float(bbox[3]), "res": float((bbox[2] - bbox[0]) / z.shape[1])}


def main() -> None:
    PRODUITS.mkdir(parents=True, exist_ok=True)
    relief, soleil = charger_relief(), soleil_annuel()
    print(f"année type : {soleil['global'] / 1000:.0f} kWh/m² de rayonnement global, dont {soleil['diffus'] / 1000:.0f} de diffus ; "
          f"{len(soleil['w'])} paquets de positions du soleil")
    liste = sorted(tuple(map(int, f.stem.split("_"))) for f in RASTERS.glob("*.npz") if f.stem.count("_") == 1 and ".tmp" not in f.name)
    calage = calibrer_vegetation(liste)
    print("végétation sur l'orthophoto infrarouge :", json.dumps(calage), flush=True)
    t0, nb_bat, nb_toit = time.time(), 0, 0
    for k, (i, j) in enumerate(liste, 1):
        bat, car = traiter(i, j, relief, soleil, calage)
        car.assign(tuile=f"{i}_{j}").to_parquet(PRODUITS / f"{i}_{j}_car.parquet", index=False)
        if len(bat):
            bat.to_parquet(PRODUITS / f"{i}_{j}_bat.parquet", index=False)
            nb_bat += len(bat)
            nb_toit += int(bat["toit_px"].sum())
        if k % 20 == 0 or k == len(liste):
            print(f"{k}/{len(liste)} tuiles, {nb_bat:,} bâtiments, {nb_toit / 1e6:.1f} km² de toits ({(time.time() - t0) / 60:.1f} min)", flush=True)
    (PRODUITS / "produits.json").write_text(json.dumps({"tuiles": len(liste), "batiments": nb_bat, "toits_m2": nb_toit, "vegetation": calage}))


if __name__ == "__main__":
    main()
