"""Jumeau 3D du quartier : ombres, soleil sur les toits et dans les rues, chaleur au sol, et deux scénarios.

1. Horizon de chaque mètre carré dans 72 directions, sur le modèle de surface LiDAR (bâtiments et arbres) : depuis
   le toit pour les bâtiments, à 1,5 m du sol ailleurs (hauteur d'un piéton).
2. Position du soleil heure par heure sur une année type (PVGIS) : rayonnement direct reçu quand le soleil passe
   au-dessus de l'horizon, rayonnement diffus pondéré par la part de ciel visible.
3. Toits : rayonnement annuel et potentiel photovoltaïque ; contrôle contre PVGIS sur les toits dégagés.
4. Rues : heures de plein soleil par jour en juillet entre 10 h et 18 h.
5. Chaleur : température de surface Landsat à 30 m, expliquée par les arbres, le bâti et le soleil reçu.
6. Scénario « arbres » : 600 arbres plantés là où les rues sont le plus exposées, ombres recalculées.

Usage : python src/soleil.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from numba import njit, prange
from PIL import Image, ImageDraw
from pyproj import Transformer
from shapely.geometry import shape

from donnees import COEUR, DATA, RES, ROOT, ZONE, centre_wgs

OUT, DOCS = ROOT / "outputs", ROOT / "docs"
N_AZ = 72                      # directions d'horizon (tous les 5°)
D_MAX = 200.0                  # m
H_PIETON = 1.5
SEUIL_TOIT = 1100.0            # kWh/m²/an : toit retenu pour des panneaux
OCCUPATION = 0.6               # part d'un toit retenu réellement couverte de panneaux
PUISSANCE_M2 = 0.20            # kWc par m² de panneau
N_ARBRES, RAYON_ARBRE, H_ARBRE, ESPACEMENT = 600, 3.0, 8.0, 9.0
VERS_WGS = Transformer.from_crs("EPSG:2154", "EPSG:4326", always_xy=True)
VERS_LAEA = Transformer.from_crs("EPSG:2154", "EPSG:3035", always_xy=True)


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


def lire_tmy() -> pd.DataFrame:
    d = pd.read_csv(DATA / "tmy.csv")
    d["t"] = pd.to_datetime(d["time(UTC)"], format="%Y%m%d:%H%M", utc=True)
    d["t"] = d["t"].map(lambda x: x.replace(year=2025))
    lat, lon = centre_wgs()
    d["az"], d["el"] = position_soleil(pd.DatetimeIndex(d["t"]), lat, lon)
    d["local"] = pd.DatetimeIndex(d["t"]).tz_convert("Europe/Paris")
    return d


def paquets(az: np.ndarray, el: np.ndarray, poids: np.ndarray, pas_az: float = 2.0, pas_el: float = 1.0):
    """Regroupe les heures par position du soleil (2° d'azimut, 1° de hauteur) : une ombre par paquet."""
    m = (el > 0.5) & (poids > 0)
    ia, ie = np.floor(az[m] / pas_az).astype(int), np.floor(el[m] / pas_el).astype(int)
    d = pd.DataFrame({"ia": ia, "ie": ie, "az": az[m], "el": el[m], "w": poids[m]})
    g = d.groupby(["ia", "ie"]).agg(az=("az", "mean"), el=("el", "mean"), w=("w", "sum")).reset_index()
    return g["az"].to_numpy(np.float64), g["el"].to_numpy(np.float64), g["w"].to_numpy(np.float64)


# ---------- Horizon et ensoleillement (numba) ----------
@njit(parallel=True, cache=True)
def horizons(dsm, z_obs, n_az, d_max, res):
    """Hauteur angulaire de l'horizon (en demi-degrés, 0 à 180) dans n_az directions, pour chaque cellule."""
    ny, nx = dsm.shape
    out = np.zeros((n_az, ny, nx), np.uint8)
    zmax = np.nanmax(dsm)
    for i in prange(ny):
        for j in range(nx):
            z0 = z_obs[i, j]
            if np.isnan(z0):
                continue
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
                    zz = dsm[ii, jj]
                    if not np.isnan(zz):
                        t = (zz - z0) / (d * res)
                        if t > best:
                            best = t
                    d += 1.0 if d < 40 else (2.0 if d < 100 else 4.0)
                out[k, i, j] = min(180, int(round(2 * np.degrees(np.arctan(best)))))
    return out


@njit(parallel=True, cache=True)
def soleil_recu(hor, az_b, el_b, w_b, masque):
    """Somme des poids des positions du soleil situées au-dessus de l'horizon de chaque cellule."""
    n_az, ny, nx = hor.shape
    out = np.zeros((ny, nx), np.float32)
    pas = 360.0 / n_az
    for i in prange(ny):
        for j in range(nx):
            if not masque[i, j]:
                continue
            tot = 0.0
            for b in range(len(az_b)):
                p = az_b[b] / pas
                k0 = int(p) % n_az
                k1 = (k0 + 1) % n_az
                f = p - int(p)
                hz = 0.5 * ((1 - f) * hor[k0, i, j] + f * hor[k1, i, j])
                if el_b[b] > hz:
                    tot += w_b[b]
            out[i, j] = tot
    return out


def ciel_visible(hor: np.ndarray) -> np.ndarray:
    """Part de ciel visible pour une surface horizontale : moyenne des cos² de l'horizon."""
    return np.mean(np.cos(np.radians(hor.astype(np.float32) / 2)) ** 2, axis=0).astype(np.float32)


# ---------- Géométrie ----------
def raster_batiments(feats: list[dict], ny: int, nx: int) -> np.ndarray:
    """Numéro du bâtiment (1, 2, …) de chaque cellule de 1 m, 0 hors bâti."""
    im = Image.new("I", (nx, ny), 0)
    dr = ImageDraw.Draw(im)
    for k, f in enumerate(feats):
        g = shape(f["geometry"])
        for p in (g.geoms if g.geom_type.startswith("Multi") else [g]):
            xy = np.asarray(p.exterior.coords)[:, :2]
            dr.polygon([((x - ZONE[0]) / RES, (ZONE[3] - y) / RES) for x, y in xy], fill=k + 1)
    return np.array(im, dtype=np.int32)


def coeur() -> tuple[slice, slice]:
    r0, c0 = int((ZONE[3] - COEUR[3]) / RES), int((COEUR[0] - ZONE[0]) / RES)
    n = int((COEUR[2] - COEUR[0]) / RES)
    return slice(r0, r0 + n), slice(c0, c0 + n)


def planter(sol_rue: np.ndarray, heures: np.ndarray, arbres_existants: np.ndarray, n: int = N_ARBRES):
    """Arbres sur les cellules de rue les plus exposées, à 9 m les uns des autres et à 3 m au moins des façades."""
    from scipy import ndimage
    loin = ndimage.distance_transform_edt(sol_rue) * RES >= 3.0
    cand = sol_rue & loin & ~arbres_existants
    rs, cs = coeur()
    cadre = np.zeros_like(cand)
    cadre[rs, cs] = True
    cand &= cadre
    ordre = np.argsort(-np.where(cand, heures, -1).ravel())
    pris = np.zeros(cand.shape, bool)
    out = []
    e = int(ESPACEMENT / RES)
    for idx in ordre:
        i, j = divmod(int(idx), cand.shape[1])
        if not cand[i, j]:
            break
        if pris[max(0, i - e):i + e + 1, max(0, j - e):j + e + 1].any():
            continue
        pris[i, j] = True
        out.append((i, j))
        if len(out) >= n:
            break
    return out


def couronnes(points, forme) -> np.ndarray:
    m = np.zeros(forme, bool)
    r = int(np.ceil(RAYON_ARBRE / RES))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    disque = (yy ** 2 + xx ** 2) * RES ** 2 <= RAYON_ARBRE ** 2
    for i, j in points:
        for di, dj in zip(*np.nonzero(disque)):
            a, b = i + di - r, j + dj - r
            if 0 <= a < forme[0] and 0 <= b < forme[1]:
                m[a, b] = True
    return m


# ---------- Chaleur ----------
def blocs30(a: np.ndarray, fn=np.nanmean) -> np.ndarray:
    n = a.shape[0] // 30
    return fn(fn(a[:n * 30, :n * 30].reshape(n, 30, n, 30), axis=3), axis=1)


def regression(y: np.ndarray, X: dict) -> dict:
    """Moindres carrés avec erreurs-types robustes (HC1)."""
    noms = list(X)
    A = np.column_stack([np.ones(len(y))] + [X[k] for k in noms])
    ok = np.isfinite(y) & np.all(np.isfinite(A), axis=1)
    A, y = A[ok], y[ok]
    beta, *_ = np.linalg.lstsq(A, y, rcond=None)
    e = y - A @ beta
    n, p = A.shape
    inv = np.linalg.inv(A.T @ A)
    V = inv @ (A.T * e ** 2) @ A @ inv * n / (n - p)
    se = np.sqrt(np.diag(V))
    r2 = 1 - (e ** 2).sum() / ((y - y.mean()) ** 2).sum()
    return {"n": int(n), "r2": float(r2), **{k: {"coef": float(beta[i + 1]), "se": float(se[i + 1])} for i, k in enumerate(noms)},
            "constante": float(beta[0])}


# ---------- Programme ----------
def main() -> None:
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    mns, mnt, mnh = (np.load(DATA / f"{k}.npy") for k in ("mns", "mnt", "mnh"))
    mnt = np.where(np.isnan(mnt), np.nanmedian(mnt), mnt)
    mns = np.where(np.isnan(mns), mnt + np.nan_to_num(mnh), mns)
    ny, nx = mns.shape
    feats = json.loads((DATA / "batiments.geojson").read_text())["features"]
    num = raster_batiments(feats, ny, nx)
    bati = num > 0
    arbres = (np.nan_to_num(mnh) > 2.5) & ~bati
    sol = ~bati
    z_obs = np.where(bati, mns + 0.2, mnt + H_PIETON)
    print(f"Grille {ny} x {nx} à {RES:.0f} m : {bati.mean():.0%} de bâti, {arbres.mean():.1%} d'arbres")

    hor = horizons(mns.astype(np.float64), z_obs.astype(np.float64), N_AZ, D_MAX, RES)
    svf = ciel_visible(hor)
    tmy = lire_tmy()
    dni, dhi = tmy["Gb(n)"].to_numpy(float), tmy["Gd(h)"].to_numpy(float)
    az_b, el_b, w_b = paquets(tmy["az"].to_numpy(), tmy["el"].to_numpy(), dni * np.sin(np.radians(np.maximum(tmy["el"].to_numpy(), 0))))
    tout = np.ones((ny, nx), bool)
    direct = soleil_recu(hor, az_b, el_b, w_b, tout) / 1000                      # kWh/m²/an, plan horizontal
    annuel = direct + svf * dhi.sum() / 1000
    juillet = (tmy["local"].dt.month == 7) & tmy["local"].dt.hour.between(10, 17) & (tmy["Gb(n)"] > 200)
    az_j, el_j, w_j = paquets(tmy["az"].to_numpy(), tmy["el"].to_numpy(), juillet.to_numpy(float) / 31)
    heures_juillet = soleil_recu(hor, az_j, el_j, w_j, sol)                      # heures de plein soleil par jour

    # Contrôle : toits dégagés contre PVGIS
    ref = json.loads((DATA / "pvgis_reference.json").read_text())
    degage = bati & (svf > 0.97)
    controle = {"toits_degages_m2": int(degage.sum()), "rayonnement_toits_degages": float(np.median(annuel[degage])) if degage.any() else None,
                "pvgis_horizontal": ref["horizontal"]["H(i)_y"], "tmy_global": float(tmy["G(h)"].sum() / 1000)}
    print(json.dumps(controle, indent=1))

    # Toits : potentiel photovoltaïque par bâtiment
    rs, cs = coeur()
    rendement = ref["horizontal"]["E_y"] / ref["horizontal"]["H(i)_y"]           # kWh produits par kWc et par kWh/m² reçu
    props = pd.DataFrame([f["properties"] for f in feats])
    idx = num[bati]
    surf = np.bincount(idx, minlength=len(feats) + 1)[1:] * RES ** 2
    ray = np.bincount(idx, weights=annuel[bati], minlength=len(feats) + 1)[1:] / np.maximum(surf, 1)
    bon = bati & (annuel >= SEUIL_TOIT)
    surf_bonne = np.bincount(num[bon], minlength=len(feats) + 1)[1:] * RES ** 2
    ray_bon = np.bincount(num[bon], weights=annuel[bon], minlength=len(feats) + 1)[1:]
    production = OCCUPATION * PUISSANCE_M2 * ray_bon * RES ** 2 * rendement / 1000   # MWh/an
    dans = np.zeros(len(feats), bool)
    centres = np.array([shape(f["geometry"]).representative_point().coords[0] for f in feats])
    dans[:] = (centres[:, 0] >= COEUR[0]) & (centres[:, 0] <= COEUR[2]) & (centres[:, 1] >= COEUR[1]) & (centres[:, 1] <= COEUR[3])
    hab = habitants(feats, centres, props)
    toits = {"batiments": int(dans.sum()), "surface_toits_m2": float(surf[dans].sum()), "surface_favorable_m2": float(surf_bonne[dans].sum()),
             "part_favorable": float(surf_bonne[dans].sum() / max(surf[dans].sum(), 1)), "production_mwh": float(production[dans].sum()),
             "puissance_kwc": float(OCCUPATION * PUISSANCE_M2 * surf_bonne[dans].sum()), "rendement_kwh_par_kwc": float(rendement * np.median(ray[dans & (surf > 0)])),
             "habitants": float(hab[dans].sum()), "kwh_par_habitant": float(production[dans].sum() * 1000 / max(hab[dans].sum(), 1))}
    print(json.dumps(toits, indent=1))

    # Rues : soleil en juillet, puis scénario d'arbres
    rue = sol & ~arbres
    c_rue = np.zeros_like(rue)
    c_rue[rs, cs] = rue[rs, cs]
    pts = planter(rue, heures_juillet, arbres)
    cour = couronnes(pts, mns.shape)
    sol_sc = mnt + H_ARBRE
    mns2 = np.where(cour & ~bati, np.maximum(mns, sol_sc), mns)
    hor2 = horizons(mns2.astype(np.float64), z_obs.astype(np.float64), N_AZ, D_MAX, RES)
    heures2 = soleil_recu(hor2, az_j, el_j, w_j, sol)
    del hor2
    rue_ref = c_rue
    arbres_sc = {"arbres": len(pts), "rayon_m": RAYON_ARBRE, "hauteur_m": H_ARBRE,
                 "heures_rue_avant": float(heures_juillet[rue_ref].mean()), "heures_rue_apres": float(heures2[rue_ref].mean()),
                 "part_rue_plus_de_6h_avant": float((heures_juillet[rue_ref] >= 6).mean()), "part_rue_plus_de_6h_apres": float((heures2[rue_ref] >= 6).mean())}

    # Chaleur au sol : Landsat à 30 m
    lst = np.load(DATA / "lst.npy")
    n30 = lst.shape[0]
    canopee = blocs30(arbres.astype(float))[:n30, :n30]
    bati30 = blocs30(bati.astype(float))[:n30, :n30]
    soleil30 = blocs30(np.where(sol, annuel, np.nan))[:n30, :n30]
    svf30 = blocs30(np.where(sol, svf, np.nan))[:n30, :n30]
    k0 = int(MARGE_30())
    sl = slice(k0, n30 - k0)
    reg = regression(lst[sl, sl].ravel(), {"canopee": canopee[sl, sl].ravel(), "bati": bati30[sl, sl].ravel(), "ciel_visible": svf30[sl, sl].ravel()})
    corr = float(pd.Series(lst[sl, sl].ravel()).corr(pd.Series(soleil30[sl, sl].ravel())))
    canopee2 = blocs30((arbres | (cour & ~bati)).astype(float))[:n30, :n30]
    delta = reg["canopee"]["coef"] * (canopee2 - canopee)[sl, sl]
    chaleur = {"pixels_30m": int(np.isfinite(lst[sl, sl]).sum()), "regression": reg, "correlation_lst_soleil_recu": corr,
               "canopee_avant": float(canopee[sl, sl].mean()), "canopee_apres": float(canopee2[sl, sl].mean()),
               "refroidissement_moyen_c": float(np.nanmean(delta)), "refroidissement_max_c": float(np.nanmin(delta)),
               "scenes": json.loads((DATA / "lst_meta.json").read_text())["scenes"]}
    print(json.dumps({"arbres": arbres_sc, "chaleur": chaleur}, indent=1))

    exporter(mns, num, bati, annuel, heures_juillet, heures2, hor, lst, pts, feats, ray, surf, surf_bonne, production, dans, hab)
    res = {"zone": {"coeur_lambert93": COEUR, "resolution_m": RES, "cellules": int(ny * nx), "batiments_zone": len(feats),
                    "part_bati": float(bati[rs, cs].mean()), "part_arbres": float(arbres[rs, cs].mean())},
           "controle": controle, "toits": toits, "arbres": arbres_sc, "chaleur": chaleur,
           "rues": {"heures_juillet_moyenne": float(heures_juillet[rue_ref].mean()), "ciel_visible_moyen": float(svf[rue_ref].mean())}}
    texte = re.sub(r"\b(NaN|-?Infinity)\b", "null", json.dumps(res, ensure_ascii=False, indent=1, default=float))
    (OUT / "resultats.json").write_text(texte)
    (DOCS / "donnees.json").write_text(texte)


def MARGE_30() -> int:
    return int(round((COEUR[0] - ZONE[0]) / 30))


def habitants(feats, centres, props) -> np.ndarray:
    car = pd.read_csv(DATA / "carreaux.csv")
    pop = {(int(x), int(y)): p for x, y, p in zip(car["x3035"], car["y3035"], car["pop"])}
    lx, ly = VERS_LAEA.transform(centres[:, 0], centres[:, 1])
    cle = list(zip((np.floor(np.asarray(lx) / 200) * 200).astype(int), (np.floor(np.asarray(ly) / 200) * 200).astype(int)))
    res = props["usage_1"].fillna("").str.contains("Résidentiel").to_numpy()
    log = pd.to_numeric(props["nombre_de_logements"], errors="coerce").fillna(0).to_numpy()
    d = pd.DataFrame({"cle": cle, "w": np.where(res, log, 0.0), "res": res})
    tot = d.groupby("cle")["w"].transform("sum").to_numpy()
    nres = d.groupby("cle")["res"].transform("sum").to_numpy()
    p = d["cle"].map(pop).fillna(0).to_numpy()
    return np.where(tot > 0, p * d["w"] / np.where(tot > 0, tot, 1), np.where(res & (nres > 0), p / np.maximum(nres, 1), 0.0))


def png(nom: str, rgba: np.ndarray) -> None:
    Image.fromarray(rgba.astype(np.uint8), "RGBA").save(DOCS / nom, optimize=False)


def palette(v: np.ndarray, bornes, couleurs, masque) -> np.ndarray:
    out = np.zeros(v.shape + (4,), np.uint8)
    for k, c in enumerate(couleurs):
        m = masque & (v >= bornes[k]) & (v < bornes[k + 1])
        out[m] = c
    return out


def exporter(mns, num, bati, annuel, heures, heures2, hor, lst, pts, feats, ray, surf, surf_bonne, production, dans, hab) -> None:
    rs, cs = coeur()
    sous = lambda a: a[rs, cs]
    sol = sous(~bati)
    png("rayonnement.png", palette(sous(annuel), [0, 600, 900, 1100, 1300, 1500, 1e9],
                                   [(49, 54, 149, 210), (69, 117, 180, 210), (171, 217, 233, 210), (254, 224, 144, 210), (244, 109, 67, 210), (165, 0, 38, 210)], np.ones_like(sol)))
    pal_h = ([0, 1, 2, 4, 6, 7, 99], [(30, 64, 175, 190), (96, 165, 250, 190), (253, 230, 138, 190), (251, 146, 60, 190), (220, 38, 38, 190), (127, 29, 29, 200)])
    png("rues_juillet.png", palette(sous(heures), *pal_h, sol))
    png("rues_juillet_arbres.png", palette(sous(heures2), *pal_h, sol))
    # Ombres du 21 juin et du 21 décembre, heure par heure (heure de Paris)
    lat, lon = centre_wgs()
    ombres = {}
    for jour, heures_loc in (("2025-06-21", range(7, 21)), ("2025-12-21", range(9, 17))):
        for h in heures_loc:
            t = pd.DatetimeIndex([pd.Timestamp(f"{jour} {h:02d}:00", tz="Europe/Paris").tz_convert("UTC")])
            az, el = position_soleil(t, lat, lon)
            if el[0] <= 1:
                continue
            m = soleil_recu(hor, az.astype(np.float64), el.astype(np.float64), np.ones(1), np.ones(hor.shape[1:], bool)) > 0
            o = np.zeros(sol.shape + (4,), np.uint8)
            o[~sous(m)] = (17, 24, 39, 150)
            png(f"ombre_{jour[5:7]}_{h:02d}.png", o)
            ombres.setdefault(jour, []).append(h)
    # Chaleur au sol (30 m)
    k = MARGE_30()
    l = lst[k:lst.shape[0] - k, k:lst.shape[0] - k]
    rg = np.clip((l + 3) / 6, 0, 1)
    img = np.zeros(l.shape + (4,), np.uint8)
    img[..., 0], img[..., 1], img[..., 2] = (255 * rg).astype(np.uint8), (80 + 120 * (1 - np.abs(rg - 0.5) * 2)).astype(np.uint8), (255 * (1 - rg)).astype(np.uint8)
    img[..., 3] = np.where(np.isfinite(l), 170, 0)
    png("chaleur.png", img)
    coins = [(COEUR[0], COEUR[3]), (COEUR[2], COEUR[3]), (COEUR[2], COEUR[1]), (COEUR[0], COEUR[1])]
    lo, la = VERS_WGS.transform([x for x, _ in coins], [y for _, y in coins])
    (DOCS / "image.json").write_text(json.dumps({"coins": [[round(a, 6), round(b, 6)] for a, b in zip(lo, la)], "ombres": ombres}))
    # Arbres du scénario
    xy = [(ZONE[0] + (j + 0.5) * RES, ZONE[3] - (i + 0.5) * RES) for i, j in pts]
    lo, la = VERS_WGS.transform([x for x, _ in xy], [y for _, y in xy])
    (DOCS / "arbres.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [round(a, 6), round(b, 6)]}} for a, b in zip(lo, la)]}))
    # Bâtiments avec leur toit
    sortie = []
    for k_, f in enumerate(feats):
        if not dans[k_] or surf[k_] <= 0:
            continue
        g = shape(f["geometry"]).simplify(0.3)
        anneaux = []
        for p in (g.geoms if g.geom_type.startswith("Multi") else [g]):
            x, y = np.asarray(p.exterior.coords)[:, 0], np.asarray(p.exterior.coords)[:, 1]
            a, b = VERS_WGS.transform(x, y)
            anneaux.append([[[round(u, 6), round(v, 6)] for u, v in zip(a, b)]])
        sortie.append({"type": "Feature", "geometry": {"type": "MultiPolygon", "coordinates": anneaux}, "properties": {
            "h": round(float(f["properties"].get("hauteur") or 6), 1), "r": round(float(ray[k_])), "s": round(float(surf[k_])),
            "f": round(float(surf_bonne[k_])), "p": round(float(production[k_]), 1), "hab": round(float(hab[k_]), 1)}})
    (DOCS / "batiments.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": sortie}, separators=(",", ":")))


if __name__ == "__main__":
    main()
