"""Volet « territoires » du jumeau de Marseille : cinq usages du LiDAR qui répondent à une obligation ou à un risque.

1. Débroussaillement obligatoire (OLD) : la végétation sous les arbres, lue dans les nuages de points, confrontée aux
   règles de l'arrêté préfectoral des Bouches-du-Rhône du 15 octobre 2025, dans les 50 m autour des constructions du
   zonage. Les résultats publiés sont agrégés par carreau de 200 m : aucun avis n'est publié maison par maison.
2. Parkings de surface et loi APER : surface, véhicules garés le jour du vol, arbres, soleil à hauteur d'ombrière.
3. Toits inclinés : production solaire sur la pente réelle de chaque pan, contrôlée contre PVGIS.
4. Ombre des rues un jour de juillet, et la part qu'en donnent les arbres.
5. Ruissellement (axes d'écoulement et cuvettes sur le relief LiDAR à 5 m) et artificialisation depuis 2017.

Puis un plan d'actions par carreau qui combine les cinq, avec un test de robustesse des pondérations.

Usage : python src/territoires.py  (après batiments.py, jumeau.py et nuages.py)
"""
from __future__ import annotations

import gzip
import hashlib
import json
import subprocess
import time

import numpy as np
import pandas as pd
import shapely
from numba import njit
from scipy import ndimage
from shapely.geometry import LineString, Point, mapping, shape
from shapely.strtree import STRtree

from batiments import PRODUITS, SEUIL_ARBRE, SEUIL_TOIT, cle_carreau, houppiers, rasteriser
from donnees import BATI, COTE, DATA, HALO, N, RASTERS, RES, ROOT, SOURCES, VERS_WGS, boite_tuile, lire_bati, lire_rasters, vers_l93
from nuages import NUAGES

OUT = ROOT / "outputs"
DOCS = ROOT / "docs"
OCCUPATION, PUISSANCE_M2 = 0.6, 0.20            # mêmes hypothèses que le jumeau pour les toits
PUISSANCE_OMBRIERE = 0.18                       # kWc par m² d'ombrière (rangées espacées pour la circulation)
PART_OMBRIERE = 0.5                             # la loi APER demande des ombrières sur la moitié de la superficie
SEUIL_APER, SEUIL_APER_GRAND = 1_500.0, 10_000.0
M2_PAR_PLACE = 25.0                             # place et circulation, ordre de grandeur usuel des parkings de surface
SEUILS_OLD = {"bande": 50.0, "recul_bati": 3.0, "ecart_houppiers": 3.0, "bouquet_m2": 50.0, "bouquet_distance": 20.0, "pente_max": 40.0,
              "arbre_exempte_h": 15.0}
ACC_RESEAU = 200_000.0                          # m² : un axe d'écoulement draine au moins 20 ha
ACC_AXE_BATI = 100_000.0                        # m² : bâtiment exposé s'il touche un axe drainant 10 ha
PROF_CUVETTE, AIRE_CUVETTE = 0.3, 500.0


def carreau_xy(cle: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return cle // 10_000_000, cle % 10_000_000


def charger_carreaux_jumeau() -> pd.DataFrame:
    c = pd.read_csv(OUT / "carreaux.csv.gz")
    xy = c["idcar_200m"].str.extract(r"N(\d+)E(\d+)").astype(np.int64)
    c["y3035"], c["x3035"] = xy[0], xy[1]
    c["cle"] = c["x3035"] * 10_000_000 + c["y3035"]
    return c


def lire_tuiles() -> list[tuple[int, int]]:
    return sorted(tuple(map(int, f.stem.split("_"))) for f in RASTERS.glob("*.npz") if f.stem.count("_") == 1)


def concat(motif: str) -> pd.DataFrame:
    fs = sorted(PRODUITS.glob(motif))
    return pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True) if fs else pd.DataFrame()


# =====================================================================================================================
# 1. Débroussaillement obligatoire
# =====================================================================================================================
def zonage_raster(bbox, zonage) -> np.ndarray:
    from PIL import Image, ImageDraw
    img = Image.new("L", (N, N), 0)
    d = ImageDraw.Draw(img)
    x0, y1 = bbox[0], bbox[3]
    for g in zonage:
        for p in (g.geoms if hasattr(g, "geoms") else [g]):
            if p.is_empty:
                continue
            d.polygon([((x - x0) / RES, (y1 - y) / RES) for x, y in p.exterior.coords], fill=1)
            for t in p.interiors:
                d.polygon([((x - x0) / RES, (y1 - y) / RES) for x, y in t.coords], fill=0)
    return np.asarray(img, bool)


def old_dalle(i: int, j: int, zonage, arbre_zonage) -> pd.DataFrame:
    """Une dalle : chaque pixel de la bande de 50 m est rattaché au bâtiment le plus proche, puis on mesure ce que l'arrêté
    demande de supprimer.
    - b1 / c1 : broussailles ou branches basses (échos de végétation entre 0,5 et 3 m) sous les houppiers ;
    - b2 : broussailles hors couvert à moins de 3 m d'un bâtiment ou d'un houppier ;
    - c1 : houppiers à moins de 3 m d'un bâtiment ;
    - c1 : houppiers non séparés de 3 m (bouquets de plusieurs arbres), tolérés au-delà de 20 m s'ils font moins de 50 m² ;
      les grands arbres (plus de 15 m) sans végétation dessous en sont exemptés, comme le prévoit l'arrêté ;
    - c2 : végétation qui surplombe le toit.
    Les pixels de pente supérieure à 40° sont hors obligation (article 1.2)."""
    bbox = boite_tuile(i, j)
    nu = np.load(NUAGES / f"{i}_{j}.npz")
    mnh, mns = lire_rasters(i, j)
    feats = lire_bati(i, j)
    if mns is None or not feats:
        return pd.DataFrame()
    ident = rasteriser(feats, bbox)
    bati = ident > 0
    c0, n = int(HALO / RES), int(COTE / RES)
    sl = (slice(c0, c0 + n), slice(c0, c0 + n))
    zone = zonage_raster(bbox, [zonage[k] for k in arbre_zonage.query(shapely.box(*bbox))])
    # bâtiments du zonage : centroïde dans le zonage
    dans_zone = np.zeros(len(feats) + 1, bool)
    for k, f in enumerate(feats, start=1):
        xs, ys = zip(*f["g"][0][0])
        cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
        r, c = int((bbox[3] - cy) / RES), int((cx - bbox[0]) / RES)
        dans_zone[k] = 0 <= r < N and 0 <= c < N and zone[r, c]
    cibles = bati & dans_zone[ident]
    if not cibles.any():
        return pd.DataFrame()
    dist, (ri, ci) = ndimage.distance_transform_edt(~cibles, return_indices=True)
    proprietaire = ident[ri, ci]
    dist, proprietaire = dist[sl], proprietaire[sl]
    hz = np.nan_to_num(mnh, nan=0.0)[sl]
    sol = (mns - np.nan_to_num(mnh, nan=0.0))[sl]
    bati_c = bati[sl]
    gy, gx = np.gradient(ndimage.uniform_filter(np.nan_to_num(sol, nan=0.0), 5), RES)
    pente = np.degrees(np.arctan(np.hypot(gx, gy)))
    bande = (dist <= SEUILS_OLD["bande"]) & ~bati_c & (pente <= SEUILS_OLD["pente_max"]) & np.isfinite(sol)
    # couches lues dans le nuage de points
    v_bas = nu["v05_2"].astype(np.int32) + nu["v2_3"].astype(np.int32)
    veg_haute = (nu["v3"] > 0) & ~bati_c
    canopee = veg_haute & (hz >= SEUIL_ARBRE)
    arbuste = (v_bas >= 2) & (v_bas >= 0.25 * (v_bas + nu["sol"].astype(np.int32)))
    sous_couvert = canopee & arbuste
    d_can = ndimage.distance_transform_edt(~canopee)
    hors_couvert = arbuste & ~canopee & ((dist <= SEUILS_OLD["recul_bati"]) | (d_can <= SEUILS_OLD["ecart_houppiers"]))
    houppier_proche = canopee & (dist <= SEUILS_OLD["recul_bati"])
    # bouquets : houppiers à moins de 3 m les uns des autres (dilatation d'un mètre de chaque côté)
    lab, nb = ndimage.label(ndimage.binary_dilation(canopee, iterations=1) & ~bati_c, structure=np.ones((3, 3)))
    lab = np.where(canopee, lab, 0)
    r_s, c_s, h_s = houppiers(np.where(canopee, hz, 0).astype(np.float32), bati_c)
    sommets = np.bincount(lab[r_s, c_s], minlength=nb + 1)
    aire = np.bincount(lab.ravel(), minlength=nb + 1)
    h_max = ndimage.maximum(hz, lab, index=np.arange(nb + 1)) if nb else np.zeros(1)
    sous = np.bincount(lab.ravel(), weights=sous_couvert.ravel(), minlength=nb + 1)
    d_min = ndimage.minimum(dist, lab, index=np.arange(nb + 1)) if nb else np.zeros(1)
    exempte = (np.asarray(h_max) > SEUILS_OLD["arbre_exempte_h"]) & (sous <= 0.05 * np.maximum(aire, 1))
    bouquet_tolere = (np.asarray(d_min) >= SEUILS_OLD["bouquet_distance"]) & (aire <= SEUILS_OLD["bouquet_m2"])
    viole = (sommets >= 2) & ~exempte & ~bouquet_tolere
    viole[0] = False
    continu = canopee & viole[lab]
    non_conforme = bande & (sous_couvert | hors_couvert | houppier_proche | continu)
    # surplomb du toit : pixels du bâtiment où le LiDAR voit de la végétation haute au-dessus
    surplomb = bati_c & (nu["veg_sur_bati"] > 0) & cibles[sl]
    k = proprietaire[bande]
    nbat = len(feats) + 1
    somme = lambda m: np.bincount(proprietaire[m], minlength=nbat)
    d = pd.DataFrame({"rang": np.arange(nbat), "bande_m2": np.bincount(k, minlength=nbat), "non_conforme_m2": somme(non_conforme),
                      "sous_couvert_m2": somme(bande & sous_couvert), "hors_couvert_m2": somme(bande & hors_couvert),
                      "houppier_proche_m2": somme(bande & houppier_proche), "continu_m2": somme(bande & continu),
                      "canopee_m2": somme(bande & canopee), "arbuste_m2": somme(bande & arbuste),
                      "surplomb_m2": np.bincount(ident[sl][surplomb], minlength=nbat),
                      # contrôle : végétation haute du nuage de points contre pixels de 3 m et plus du modèle de hauteur
                      "can_mnh_m2": somme(bande & (hz >= SEUIL_ARBRE)), "can_nuage_m2": somme(bande & veg_haute),
                      "can_accord_m2": somme(bande & veg_haute & (hz >= SEUIL_ARBRE))})
    d = d[(d["rang"] > 0) & (d["bande_m2"] > 0)].copy()
    d["cleabs"] = [feats[r - 1]["p"].get("cleabs") for r in d["rang"]]
    d["tuile"] = f"{i}_{j}"
    return d


def debroussaillement(bats: pd.DataFrame, c: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    f = SOURCES / "zonage_old.geojson"
    dalles = sorted(tuple(map(int, p.stem.split("_"))) for p in NUAGES.glob("*.npz"))
    if not f.exists() or not dalles:
        return {"disponible": False}, pd.DataFrame({"cle": c["cle"]})
    zonage = [shape(x["geometry"]).buffer(0) for x in json.loads(f.read_text())["features"]]
    arbre = STRtree(zonage)
    t0 = time.time()
    morceaux = [old_dalle(i, j, zonage, arbre) for i, j in dalles]
    d = pd.concat([m for m in morceaux if len(m)], ignore_index=True)
    cols = [k for k in d.columns if k.endswith("_m2")]
    d = d.groupby("cleabs")[cols].sum().reset_index()
    d = d.merge(bats[["cleabs", "cle", "habitants", "x", "y", "usage", "leger"]], on="cleabs", how="left")
    d["part"] = d["non_conforme_m2"] / d["bande_m2"]
    d["classe"] = np.select([d["part"] < 0.05, d["part"] < 0.25], ["conforme probable", "à vérifier"], "prioritaire")
    habite = d["habitants"].fillna(0) > 0
    info_nu = json.loads((NUAGES / "nuages.json").read_text()) if (NUAGES / "nuages.json").exists() else {}
    dates = sorted({str(v) for p in NUAGES.glob("*.npz") for v in np.load(p)["date"]} - {""})
    par_classe = {k: {"batiments": int((d["classe"] == k).sum()), "batiments_habites": int(((d["classe"] == k) & habite).sum()),
                      "habitants": float(d.loc[d["classe"] == k, "habitants"].sum())} for k in ("conforme probable", "à vérifier", "prioritaire")}
    tot = d[cols].sum()
    info = {"disponible": True, "dalles": len(dalles), "dalles_utiles": info_nu.get("dalles_utiles"), "dates_vol": dates[:3] + dates[-3:] if len(dates) > 6 else dates,
            "batiments": int(len(d)), "habitants": float(d["habitants"].sum()), "bande_ha": float(tot["bande_m2"] / 1e4),
            "non_conforme_ha": float(tot["non_conforme_m2"] / 1e4), "part_non_conforme": float(tot["non_conforme_m2"] / max(tot["bande_m2"], 1)),
            "motifs_ha": {k.replace("_m2", ""): float(tot[k] / 1e4) for k in ("sous_couvert_m2", "hors_couvert_m2", "houppier_proche_m2", "continu_m2")},
            "surplomb_batiments": int((d["surplomb_m2"] >= 5).sum()), "par_classe": par_classe, "seuils": SEUILS_OLD,
            "controle_canopee": {"part_mnh_retrouvee_dans_le_nuage": float(tot["can_accord_m2"] / max(tot["can_mnh_m2"], 1)),
                                 "part_nuage_retrouvee_dans_le_mnh": float(tot["can_accord_m2"] / max(tot["can_nuage_m2"], 1))},
            "agenda_controle": {"batiments_prioritaires_habites": par_classe["prioritaire"]["batiments_habites"],
                                "part_batiments_a_visiter": float((d["classe"] != "conforme probable").mean())},
            "duree_min": round((time.time() - t0) / 60, 1)}
    # agrégation au carreau (seule échelle publiée)
    g = d.groupby("cle").agg(old_batiments=("cleabs", "count"), old_prioritaires=("classe", lambda s: int((s == "prioritaire").sum())),
                             old_bande_m2=("bande_m2", "sum"), old_non_conforme_m2=("non_conforme_m2", "sum"),
                             old_habitants=("habitants", "sum")).reset_index()
    g["old_part"] = g["old_non_conforme_m2"] / g["old_bande_m2"]
    print("débroussaillement :", json.dumps(info, ensure_ascii=False)[:1500], flush=True)
    return info, g


# =====================================================================================================================
# 2. Parkings et loi APER
# =====================================================================================================================
def echantillonner_lst(geoms, lst) -> np.ndarray:
    if lst is None:
        return np.full(len(geoms), np.nan)
    e, (x0, y0, x1, y1) = lst["ecart"], lst["bbox"]
    res = (x1 - x0) / e.shape[1]
    out = []
    for g in geoms:
        a, b_, c_, d_ = g.bounds
        xs = np.arange(np.floor((a - x0) / res), np.ceil((c_ - x0) / res)) * res + x0 + res / 2
        ys = np.arange(np.floor((y1 - d_) / res), np.ceil((y1 - b_) / res))
        pts = [(x, y1 - (r + 0.5) * res) for r in ys for x in xs]
        dedans = [(x, y) for x, y in pts if g.contains(Point(x, y))] or [g.representative_point().coords[0]]
        v = [e[int((y1 - y) / res), int((x - x0) / res)] for x, y in dedans if 0 <= int((y1 - y) / res) < e.shape[0] and 0 <= int((x - x0) / res) < e.shape[1]]
        out.append(float(np.nanmean(v)) if v else np.nan)
    return np.array(out)


def vehicules_nuages(geoms: list, osm: list) -> pd.DataFrame:
    """Véhicules garés dans chaque parking, comptés dans le nuage de points là où il a été lu (dalles du débroussaillement) :
    les modèles de surface de l'IGN excluent les échos non classés, donc les véhicules. Taches d'au moins 4 m² de pixels
    portant au moins deux échos non classés de 1 à 2,8 m, larges d'au plus 5,5 m ; une tache compte pour sa surface
    divisée par 9,5 m²."""
    lignes = []
    arbre = STRtree(geoms)
    for f in sorted(NUAGES.glob("*.npz")):
        i, j = map(int, f.stem.split("_"))
        with np.load(f) as d:
            if "nc1_3" not in d.files:
                continue
            nc = d["nc1_3"]
        x0, y1 = i * COTE, j * COTE + COTE
        boite = shapely.box(x0, y1 - COTE, x0 + COTE, y1)
        idx = [k for k in arbre.query(boite) if geoms[k].intersects(boite)]
        if not idx:
            continue
        from PIL import Image, ImageDraw
        n = int(COTE / RES)
        img = Image.new("I", (n, n), 0)
        dr = ImageDraw.Draw(img)
        for q, k in enumerate(idx, start=1):
            for p_ in (geoms[k].geoms if hasattr(geoms[k], "geoms") else [geoms[k]]):
                dr.polygon([((x - x0) / RES, (y1 - y) / RES) for x, y in p_.exterior.coords], fill=q)
        idp = np.asarray(img, np.int32)
        m = (nc >= 2) & (idp > 0)
        lab, nb = ndimage.label(m, structure=np.ones((3, 3)))
        cpt = np.zeros(len(idx) + 1)
        if nb:
            aires = np.bincount(lab.ravel(), minlength=nb + 1)
            for t, sl in enumerate(ndimage.find_objects(lab), start=1):
                if aires[t] < 4 or aires[t] > 400:
                    continue
                r, c = np.nonzero(lab[sl] == t)
                if aires[t] >= 6:
                    vp = np.linalg.eigvalsh(np.cov(np.vstack([r, c])))
                    if np.sqrt(12 * max(vp[0], 0) + 1) * RES > 5.5:
                        continue
                q = np.bincount(idp[sl][lab[sl] == t]).argmax()
                cpt[q] += max(1, round(aires[t] * RES * RES / 9.5))
        couvert = np.bincount(idp.ravel(), minlength=len(idx) + 1)
        for q, k in enumerate(idx, start=1):
            lignes.append({"osm": osm[k], "voitures_nuage": cpt[q], "px_nuage": couvert[q]})
    if not lignes:
        return pd.DataFrame(columns=["osm", "voitures_nuage", "px_nuage"])
    return pd.DataFrame(lignes).groupby("osm").sum().reset_index()


def parkings(lst, rendement: float, ref_lst: float) -> tuple[dict, pd.DataFrame, list]:
    f = SOURCES / "parkings.geojson"
    p = concat("*_parkings.parquet")
    if not f.exists() or not len(p):
        return {"disponible": False}, pd.DataFrame(), []
    feats = {x["properties"]["osm"]: x for x in json.loads(f.read_text())["features"]}
    p = p.groupby("osm")[["px", "libre_px", "arbre_px", "voitures", "soleil_somme", "soleil_px", "ciel_somme"]].sum().reset_index()
    p = p[p["px"] > 0]
    geoms = [shape(feats[o]["geometry"]) for o in p["osm"]]
    p["aire_m2"] = [g.area for g in geoms]
    p["capacite"] = pd.to_numeric([feats[o]["properties"].get("capacity") for o in p["osm"]], errors="coerce")
    p["acces"] = [feats[o]["properties"].get("access") for o in p["osm"]]
    p["nom"] = [feats[o]["properties"].get("name") for o in p["osm"]]
    p["part_arbres"] = p["arbre_px"] / p["px"]
    p["soleil"] = p["soleil_somme"] / p["soleil_px"].where(p["soleil_px"] > 0)
    p["places_estimees"] = p["aire_m2"] / M2_PAR_PLACE
    vn = vehicules_nuages(geoms, list(p["osm"]))
    p = p.merge(vn, on="osm", how="left")
    p["lu_nuage"] = p["px_nuage"].fillna(0) >= 0.95 * p["aire_m2"]           # parking entièrement couvert par le nuage lu
    p["voitures"] = np.where(p["lu_nuage"], p["voitures_nuage"].fillna(0), np.nan)
    p["occupation"] = p["voitures"] / p["capacite"].where(p["capacite"] > 0)
    p["occupation_estimee"] = p["voitures"] / p["places_estimees"]
    p["lst"] = echantillonner_lst(geoms, lst) - ref_lst if lst is not None else np.nan
    p["aper"] = np.select([p["aire_m2"] > SEUIL_APER_GRAND, p["aire_m2"] > SEUIL_APER], ["plus de 10 000 m²", "1 500 à 10 000 m²"], "non concerné")
    p["exempte_arbres"] = (p["aper"] != "non concerné") & (p["part_arbres"] >= 0.5)
    obl = (p["aper"] != "non concerné") & ~p["exempte_arbres"]
    p["ombriere_m2"] = np.where(obl, PART_OMBRIERE * p["aire_m2"], 0.0)
    p["ombriere_kwc"] = PUISSANCE_OMBRIERE * p["ombriere_m2"]
    p["ombriere_mwh"] = p["ombriere_kwc"] * p["soleil"].fillna(0) * rendement / 1000
    x, y = np.array([g.representative_point().x for g in geoms]), np.array([g.representative_point().y for g in geoms])
    p["cle"] = cle_carreau(x, y)
    cap = p.dropna(subset=["capacite"])
    cap = cap[(cap["capacite"] >= 10) & (cap["px"] >= 0.9 * cap["aire_m2"])]
    sous = p[obl]
    info = {"disponible": True, "parkings": int(len(p)), "surface_ha": float(p["aire_m2"].sum() / 1e4),
            "aper": {k: {"parkings": int((p["aper"] == k).sum()), "surface_ha": float(p.loc[p["aper"] == k, "aire_m2"].sum() / 1e4)}
                     for k in ("plus de 10 000 m²", "1 500 à 10 000 m²")},
            "exemptes_arbres": int(p["exempte_arbres"].sum()), "obliges": int(obl.sum()),
            "ombrieres_ha": float(sous["ombriere_m2"].sum() / 1e4), "ombrieres_mwc": float(sous["ombriere_kwc"].sum() / 1000),
            "ombrieres_gwh": float(sous["ombriere_mwh"].sum() / 1000), "soleil_median": float(sous["soleil"].median()) if len(sous) else None,
            "vehicules": {"parkings_lus": int(p["lu_nuage"].sum()), "places_estimees_lues": float(p.loc[p["lu_nuage"], "places_estimees"].sum()),
                          "voitures": float(np.nansum(p["voitures"])), "occupation_mediane": float(p.loc[p["lu_nuage"], "occupation_estimee"].median()) if p["lu_nuage"].any() else None,
                          "note": "véhicules lus dans le nuage de points (échos non classés), seulement là où il a été téléchargé"},
            "canopee_moyenne": float(p["arbre_px"].sum() / p["px"].sum()),
            "lst_mediane_aper": float(sous["lst"].median()) if len(sous) else None,
            "controle_capacite": {"parkings": int(len(cap)),
                                  "correlation_places": float(np.corrcoef(np.log(cap["places_estimees"]), np.log(cap["capacite"]))[0, 1]) if len(cap) > 5 else None,
                                  "rapport_median_places": float((cap["places_estimees"] / cap["capacite"]).median()) if len(cap) else None,
                                  "parkings_avec_vehicules_lus": int(cap["lu_nuage"].sum()),
                                  "correlation_voitures": float(np.corrcoef(np.log1p(cap.loc[cap["lu_nuage"], "voitures"]), np.log(cap.loc[cap["lu_nuage"], "capacite"]))[0, 1]) if cap["lu_nuage"].sum() > 5 else None,
                                  "part_voitures_sous_capacite": float((cap.loc[cap["lu_nuage"], "voitures"] <= 1.1 * cap.loc[cap["lu_nuage"], "capacite"]).mean()) if cap["lu_nuage"].any() else None,
                                  "occupation_mediane": float(cap.loc[cap["lu_nuage"], "occupation"].median()) if cap["lu_nuage"].any() else None}}
    couches = []
    for g, (_, r) in zip(geoms, p.iterrows()):
        gw = shapely.transform(g, lambda xy: np.c_[VERS_WGS.transform(xy[:, 0], xy[:, 1])])
        couches.append({"type": "Feature", "geometry": mapping(shapely.simplify(gw, 0.000005)),
                        "properties": {"a": round(r["aire_m2"]), "k": {"plus de 10 000 m²": 2, "1 500 à 10 000 m²": 1}.get(r["aper"], 0),
                                       "e": int(r["exempte_arbres"]), "t": round(100 * r["part_arbres"]), "v": None if pd.isna(r["voitures"]) else int(round(r["voitures"])),
                                       "c": None if pd.isna(r["capacite"]) else int(r["capacite"]), "s": None if pd.isna(r["soleil"]) else round(r["soleil"]),
                                       "m": round(r["ombriere_mwh"]), "l": None if pd.isna(r["lst"]) else round(float(r["lst"]), 1), "n": r["nom"]}})
    print("parkings :", json.dumps(info, ensure_ascii=False), flush=True)
    return info, p, couches


# =====================================================================================================================
# 3. Toits inclinés
# =====================================================================================================================
def toits_inclines(b: pd.DataFrame, rendement: float) -> dict:
    out = {"disponible": "e_fav_h" in b}
    if not out["disponible"]:
        return out
    r = b[b["retenu"]] if "retenu" in b else b
    ref = json.loads((SOURCES / "pvgis_incline.json").read_text()) if (SOURCES / "pvgis_incline.json").exists() else {}
    pans = concat("*_controle_pans.parquet")
    controle = {}
    for nom in ("sud", "est", "ouest"):
        x = pans[pans["orientation"] == nom] if len(pans) else pd.DataFrame()
        cle = f"{nom}_30"
        if len(x) >= 50 and cle in ref:
            controle[nom] = {"pixels": int(len(x)), "jumeau_median": float(x["annuel"].median()), "pvgis": float(ref[cle]["H(i)_y"]),
                             "ecart": float(x["annuel"].median() / ref[cle]["H(i)_y"] - 1)}
    gwh_incl = float((OCCUPATION * PUISSANCE_M2 * r["e_fav"] * rendement / 1000).sum() / 1000)
    gwh_plat = float((OCCUPATION * PUISSANCE_M2 * r["e_fav_h"] * rendement / 1000).sum() / 1000)
    w = b["toit_px"] if "toit_px" in b else b["aire"]
    out.update({"part_toits_inclines": float(np.average(b["part_incline"].fillna(0), weights=w)) if "part_incline" in b else None,
                "pente_moyenne_inclines": float(b.loc[b["part_incline"] > 0.5, "pente"].median()) if "pente" in b else None,
                "gwh_incline": gwh_incl, "gwh_plat": gwh_plat, "ecart": gwh_incl / gwh_plat - 1 if gwh_plat else None,
                "batiments_moins_favorables": int(((b["fav_px"] < b["fav_px_h"] * 0.8) & (b["part_incline"] > 0.5)).sum()),
                "controle_pvgis": controle})
    print("toits inclinés :", json.dumps(out, ensure_ascii=False), flush=True)
    return out


# =====================================================================================================================
# 4. Ombre des rues
# =====================================================================================================================
def ombre_rues(c: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    o = concat("*_ombre.parquet")
    if not len(o):
        return {"disponible": False}, pd.DataFrame({"cle": c["cle"]})
    o = o.groupby("cle").sum(numeric_only=True).reset_index()
    for k in ("ombre_15h", "ombre_15h_sans_arbres", "heures_ombre", "heures_ombre_sans_arbres"):
        o[k] = o[k] / o["rue_px"]
    if "mineral_px" in o:
        for k in ("ombre_15h_min", "ombre_15h_min_sans_arbres", "heures_ombre_min", "heures_ombre_min_sans_arbres"):
            o[k] = o[k] / o["mineral_px"].where(o["mineral_px"] > 0)
    o["ombre_arbres_15h"] = o["ombre_15h"] - o["ombre_15h_sans_arbres"]
    # la ville habitée seulement : hors des carreaux habités, le « sol minéral ras » est surtout de la roche des massifs
    m = c[["cle", "ind", "niveau_vie"]].merge(o, on="cle", how="inner")
    w = m["rue_px"]
    moy = lambda k: float(np.average(m[k], weights=w))
    info = {"disponible": True, "rues_km2": float(w.sum() / 1e6), "rues_km2_commune": float(o["rue_px"].sum() / 1e6),
            "ombre_15h": moy("ombre_15h"), "ombre_15h_sans_arbres": moy("ombre_15h_sans_arbres"),
            "heures_ombre": moy("heures_ombre"), "heures_ombre_sans_arbres": moy("heures_ombre_sans_arbres"),
            "habites_ombre_15h": float(np.average(m["ombre_15h"], weights=m["ind"])) if len(m) else None,
            "part_sous_arbres": float(m["sous_arbre_px"].sum() / w.sum()) if "sous_arbre_px" in m else None,
            "carreaux_moins_de_5pct": int((m["ombre_15h"] < 0.05).sum()), "habitants_moins_de_5pct": float(m.loc[m["ombre_15h"] < 0.05, "ind"].sum()),
            "jour": "21 juillet", "heures": "10 h à 19 h (heure légale), tête à 1,5 m", "perimetre": "rues, places et cours des carreaux habités"}
    info["part_ombre_des_arbres"] = (info["ombre_15h"] - info["ombre_15h_sans_arbres"]) / info["ombre_15h"] if info["ombre_15h"] else None
    if "mineral_px" in m:
        wm = m["mineral_px"].fillna(0)
        mm = lambda k: float(np.average(m[k].fillna(0), weights=wm))
        info["rues_minerales"] = {"km2": float(wm.sum() / 1e6), "ombre_15h": mm("ombre_15h_min"), "ombre_15h_sans_arbres": mm("ombre_15h_min_sans_arbres"),
                                  "heures_ombre": mm("heures_ombre_min"), "heures_ombre_sans_arbres": mm("heures_ombre_min_sans_arbres"),
                                  "habitants_ombre_15h": float(np.average(m["ombre_15h_min"].fillna(0), weights=m["ind"])),
                                  "carreaux_moins_de_10pct": int((m["ombre_15h_min"] < 0.10).sum()),
                                  "habitants_moins_de_10pct": float(m.loc[m["ombre_15h_min"] < 0.10, "ind"].sum())}
        r_ = info["rues_minerales"]
        r_["part_ombre_des_arbres"] = (r_["ombre_15h"] - r_["ombre_15h_sans_arbres"]) / r_["ombre_15h"] if r_["ombre_15h"] else None
    print("ombre des rues :", json.dumps(info, ensure_ascii=False), flush=True)
    o["ombre_rue_15h"] = o["ombre_15h_min"] if "ombre_15h_min" in o else o["ombre_15h"]
    o["ombre_rue_arbres_15h"] = (o["ombre_15h_min"] - o["ombre_15h_min_sans_arbres"]) if "ombre_15h_min" in o else o["ombre_arbres_15h"]
    return info, o[["cle", "rue_px", "ombre_15h", "ombre_15h_sans_arbres", "ombre_arbres_15h", "heures_ombre", "heures_ombre_sans_arbres", "ombre_rue_15h", "ombre_rue_arbres_15h"]]


# =====================================================================================================================
# 5a. Ruissellement
# =====================================================================================================================
@njit(cache=True)
def remplir(z, eps):
    """Comblement des dépressions par inondation prioritaire (Barnes et al., 2014), avec une pente minimale eps pour que
    l'eau quitte les zones planes. Les bords de la grille et les pixels voisins d'une valeur manquante (mer, hors relevé)
    sont des exutoires."""
    ny, nx = z.shape
    out = z.copy()
    fait = np.zeros((ny, nx), np.bool_)
    cap = ny * nx + 1
    tas_z = np.empty(cap, np.float64)
    tas_i = np.empty(cap, np.int64)
    n = 0
    for i in range(ny):
        for j in range(nx):
            if np.isnan(z[i, j]):
                fait[i, j] = True
                continue
            bord = i == 0 or j == 0 or i == ny - 1 or j == nx - 1
            if not bord:
                for di in range(-1, 2):
                    for dj in range(-1, 2):
                        if np.isnan(z[i + di, j + dj]):
                            bord = True
            if bord:
                # insertion dans le tas
                k = n
                n += 1
                tas_z[k], tas_i[k] = z[i, j], i * nx + j
                while k > 0:
                    pa = (k - 1) // 2
                    if tas_z[pa] <= tas_z[k]:
                        break
                    tas_z[pa], tas_z[k] = tas_z[k], tas_z[pa]
                    tas_i[pa], tas_i[k] = tas_i[k], tas_i[pa]
                    k = pa
                fait[i, j] = True
    while n > 0:
        zc, ic = tas_z[0], tas_i[0]
        n -= 1
        tas_z[0], tas_i[0] = tas_z[n], tas_i[n]
        k = 0
        while True:
            g, d, m = 2 * k + 1, 2 * k + 2, k
            if g < n and tas_z[g] < tas_z[m]:
                m = g
            if d < n and tas_z[d] < tas_z[m]:
                m = d
            if m == k:
                break
            tas_z[m], tas_z[k] = tas_z[k], tas_z[m]
            tas_i[m], tas_i[k] = tas_i[k], tas_i[m]
            k = m
        i, j = ic // nx, ic % nx
        for di in range(-1, 2):
            for dj in range(-1, 2):
                a, b = i + di, j + dj
                if (di == 0 and dj == 0) or a < 0 or b < 0 or a >= ny or b >= nx or fait[a, b]:
                    continue
                fait[a, b] = True
                if out[a, b] <= zc + eps:
                    out[a, b] = zc + eps
                k = n
                n += 1
                tas_z[k], tas_i[k] = out[a, b], a * nx + b
                while k > 0:
                    pa = (k - 1) // 2
                    if tas_z[pa] <= tas_z[k]:
                        break
                    tas_z[pa], tas_z[k] = tas_z[k], tas_z[pa]
                    tas_i[pa], tas_i[k] = tas_i[k], tas_i[pa]
                    k = pa
    return out


@njit(cache=True)
def directions_d8(z):
    """Indice (i * nx + j) de la cellule vers laquelle chaque cellule s'écoule (plus forte pente), -1 pour un exutoire."""
    ny, nx = z.shape
    aval = np.full(ny * nx, -1, np.int64)
    for i in range(ny):
        for j in range(nx):
            if np.isnan(z[i, j]):
                continue
            best, cible = 0.0, -1
            for di in range(-1, 2):
                for dj in range(-1, 2):
                    a, b = i + di, j + dj
                    if (di == 0 and dj == 0) or a < 0 or b < 0 or a >= ny or b >= nx or np.isnan(z[a, b]):
                        continue
                    p = (z[i, j] - z[a, b]) / (1.4142135 if di != 0 and dj != 0 else 1.0)
                    if p > best:
                        best, cible = p, a * nx + b
            aval[i * nx + j] = cible
    return aval


@njit(cache=True)
def accumuler(ordre, aval, poids):
    acc = poids.copy()
    for k in range(ordre.shape[0]):
        c = ordre[k]
        if aval[c] >= 0:
            acc[aval[c]] += acc[c]
    return acc


def mosaique_mnt() -> dict:
    fs = sorted(PRODUITS.glob("*_mnt.npz"))
    ij = [tuple(map(int, f.stem.split("_")[:2])) for f in fs]
    i0, i1 = min(a for a, _ in ij), max(a for a, _ in ij)
    j0, j1 = min(b for _, b in ij), max(b for _, b in ij)
    k = int(COTE / 5)
    ny, nx = (j1 - j0 + 1) * k, (i1 - i0 + 1) * k
    z = np.full((ny, nx), np.nan, np.float64)
    bati = np.zeros((ny, nx), np.float32)
    mineral = np.zeros((ny, nx), np.float32)
    for f, (i, j) in zip(fs, ij):
        d = np.load(f)
        r0, c0 = (j1 - j) * k, (i - i0) * k
        z[r0:r0 + k, c0:c0 + k] = d["z"]
        bati[r0:r0 + k, c0:c0 + k] = d["bati"]
        mineral[r0:r0 + k, c0:c0 + k] = d["mineral"]
    return {"z": z, "bati": bati, "mineral": mineral, "x0": i0 * COTE, "y1": (j1 + 1) * COTE, "res": 5.0}


def reseau(acc, aval, z, nx, x0, y1, res, seuil) -> list[dict]:
    """Axes d'écoulement drainant au moins `seuil` m², en tronçons entre deux confluences."""
    dans = acc >= seuil
    idx = np.flatnonzero(dans)
    if not len(idx):
        return []
    donneurs = np.zeros(acc.shape[0], np.int32)
    a = aval[idx]
    ok = a >= 0
    np.add.at(donneurs, a[ok], 1)
    ordre = idx[np.argsort(-np.nan_to_num(z.ravel()[idx], nan=-1e9))]
    seg = np.full(acc.shape[0], -1, np.int64)
    n_seg = 0
    for c in ordre:
        if seg[c] < 0:
            seg[c] = n_seg
            n_seg += 1
        d = aval[c]
        if d >= 0 and dans[d] and seg[d] < 0 and donneurs[d] == 1:
            seg[d] = seg[c]
    lignes = []
    cellules = pd.DataFrame({"c": ordre, "s": seg[ordre]})
    for s, g in cellules.groupby("s", sort=False):
        cs = list(g["c"])
        if aval[cs[-1]] >= 0:
            cs.append(aval[cs[-1]])
        if len(cs) < 2:
            continue
        pts = [(x0 + res * (c % nx + 0.5), y1 - res * (c // nx + 0.5)) for c in cs]
        lignes.append({"pts": pts, "acc": float(acc[cs[-2]]), "cellules": cs})
    return lignes


def ruissellement(bats: pd.DataFrame) -> tuple[dict, pd.DataFrame, list, list]:
    if not list(PRODUITS.glob("*_mnt.npz")):
        return {"disponible": False}, pd.DataFrame(), [], []
    t0 = time.time()
    m = mosaique_mnt()
    z, ny, nx = m["z"], *m["z"].shape
    # relief urbain : les bâtiments font obstacle, l'eau suit les rues
    z_urbain = np.where(m["bati"] >= 0.5, z + 20.0, z)
    plein = remplir(z_urbain, 1e-4)
    aval = directions_d8(plein)
    cellule = m["res"] ** 2
    poids = np.where(np.isnan(z), 0.0, cellule).ravel()
    ordre = np.argsort(-np.nan_to_num(plein.ravel(), nan=-1e9), kind="stable")
    acc = accumuler(ordre, aval, poids)
    impermeable = accumuler(ordre, aval, (np.clip(m["bati"] + m["mineral"], 0, 1) * cellule).ravel().astype(np.float64))
    lignes = reseau(acc, aval, plein, nx, m["x0"], m["y1"], m["res"], ACC_RESEAU)
    # cuvettes : dépressions du relief naturel (sans les bâtiments) d'au moins 30 cm et 500 m²
    plein_nat = remplir(z, 0.0)
    prof = np.where(np.isnan(z), 0.0, plein_nat - z)
    lab, nb = ndimage.label(prof >= PROF_CUVETTE, structure=np.ones((3, 3)))
    aires = np.bincount(lab.ravel(), minlength=nb + 1) * cellule
    gardees = np.flatnonzero(aires >= AIRE_CUVETTE)
    gardees = gardees[gardees > 0]
    # bâtiments exposés : sur un axe drainant 10 ha (à 10 m près) ou dans une cuvette
    bx, by = bats["x"].to_numpy(), bats["y"].to_numpy()
    cc = ((bx - m["x0"]) / m["res"]).astype(int).clip(0, nx - 1)
    rr = ((m["y1"] - by) / m["res"]).astype(int).clip(0, ny - 1)
    axe = (acc.reshape(ny, nx) >= ACC_AXE_BATI)
    pres_axe = ndimage.binary_dilation(axe, iterations=2)
    dans_cuvette = np.isin(lab, gardees)
    e = pd.DataFrame({"cle": bats["cle"], "hab": bats["habitants"].fillna(0), "axe": pres_axe[rr, cc], "cuvette": dans_cuvette[rr, cc]})
    # contrôle : les cours d'eau de la BD TOPO sont-ils retrouvés sur le relief ?
    controle = {}
    fh = SOURCES / "hydrographie.geojson"
    if fh.exists() and lignes:
        # référence : cours d'eau naturels à l'air libre (ni canal, ni conduite, ni tronçon souterrain ou fictif)
        feats_h = json.loads(fh.read_text())["features"]
        natures = pd.Series([str(x["properties"].get("nature")) for x in feats_h]).value_counts().to_dict()
        positions = pd.Series([str(x["properties"].get("position_par_rapport_au_sol")) for x in feats_h]).value_counts().to_dict()
        garde = lambda pr: (not pr.get("fictif") and not __import__("re").search(r"canal|conduit|aqueduc|délaissé", str(pr.get("nature")).lower())
                            and str(pr.get("position_par_rapport_au_sol")) in ("0", "Au sol", "None", "1"))
        hydro = [vers_l93(shape(x["geometry"])) if abs(shape(x["geometry"]).bounds[0]) < 180 else shape(x["geometry"]) for x in feats_h if garde(x["properties"])]
        hydro = [h for h in hydro if not h.is_empty]
        # réseau du relief naturel (sans bâtiments en obstacle), drainant au moins 20 ha
        plein_n = remplir(z, 1e-4)
        aval_n = directions_d8(plein_n)
        ordre_n = np.argsort(-np.nan_to_num(plein_n.ravel(), nan=-1e9), kind="stable")
        acc_n = accumuler(ordre_n, aval_n, poids)
        cadre = shapely.box(m["x0"], m["y1"] - ny * m["res"], m["x0"] + nx * m["res"], m["y1"])
        if hydro:
            ref_dans = shapely.union_all(hydro).intersection(cadre)
            controle = {"natures": natures, "positions": positions, "bd_topo_km": float(ref_dans.length / 1000), "seuils": []}
            # courbe rappel-précision selon la surface drainée minimale de l'axe : la BD TOPO garde aussi de petits ravins
            for seuil in (20_000.0, 50_000.0, 200_000.0, 1_000_000.0):
                rg = shapely.union_all([LineString(l["pts"]) for l in reseau(acc_n, aval_n, plein_n, nx, m["x0"], m["y1"], m["res"], seuil)])
                if rg.is_empty:
                    continue
                controle["seuils"].append({"draine_ha": seuil / 1e4, "reseau_km": float(rg.length / 1000),
                                           "rappel_25m": float(ref_dans.intersection(rg.buffer(25)).length / max(ref_dans.length, 1)),
                                           "rappel_50m": float(ref_dans.intersection(rg.buffer(50)).length / max(ref_dans.length, 1)),
                                           "precision_25m": float(rg.intersection(ref_dans.buffer(25)).length / max(rg.length, 1))})
            rg = shapely.union_all([LineString(l["pts"]) for l in lignes])
            controle["relief_urbain"] = {"reseau_km": float(rg.length / 1000), "rappel_25m": float(ref_dans.intersection(rg.buffer(25)).length / max(ref_dans.length, 1)),
                                         "precision_25m": float(rg.intersection(ref_dans.buffer(25)).length / max(rg.length, 1))}
    g = e.groupby("cle").agg(ruis_bat_axe=("axe", "sum"), ruis_bat_cuvette=("cuvette", "sum"),
                             ruis_hab_axe=("hab", lambda s: float(s[e.loc[s.index, "axe"]].sum())),
                             ruis_hab_cuvette=("hab", lambda s: float(s[e.loc[s.index, "cuvette"]].sum()))).reset_index()
    info = {"disponible": True, "grille": [int(ny), int(nx)], "pas_m": m["res"], "axes_km": float(sum(LineString(l["pts"]).length for l in lignes) / 1000),
            "batiments_sur_axe": int(e["axe"].sum()), "habitants_sur_axe": float(e.loc[e["axe"], "hab"].sum()),
            "cuvettes": int(len(gardees)), "cuvettes_ha": float(aires[gardees].sum() / 1e4),
            "batiments_en_cuvette": int(e["cuvette"].sum()), "habitants_en_cuvette": float(e.loc[e["cuvette"], "hab"].sum()),
            "controle_bd_topo": controle, "duree_min": round((time.time() - t0) / 60, 1),
            "seuils": {"axe_reseau_ha": ACC_RESEAU / 1e4, "axe_batiment_ha": ACC_AXE_BATI / 1e4, "profondeur_cuvette_m": PROF_CUVETTE, "aire_cuvette_m2": AIRE_CUVETTE}}
    # couches pour la carte
    couche_axes = []
    imp = impermeable / np.maximum(acc, 1)
    for l in lignes:
        if l["acc"] < ACC_RESEAU:
            continue
        lo, la = VERS_WGS.transform(*zip(*l["pts"]))
        geom = shapely.simplify(LineString(list(zip(lo, la))), 0.00002)
        couche_axes.append({"type": "Feature", "geometry": mapping(geom),
                            "properties": {"a": round(l["acc"] / 1e4, 1), "i": round(float(imp[l["cellules"][-2]]) * 100)}})
    couche_cuv = []
    if len(gardees):
        for k in gardees[np.argsort(-aires[gardees])][:3000]:
            msk = lab == k
            rr_, cc_ = np.nonzero(msk)
            pts = shapely.multipoints(np.c_[m["x0"] + m["res"] * (cc_ + 0.5), m["y1"] - m["res"] * (rr_ + 0.5)])
            poly = shapely.buffer(pts, m["res"] * 0.75, quad_segs=1).simplify(2.0)
            poly = shapely.transform(poly, lambda xy: np.c_[VERS_WGS.transform(xy[:, 0], xy[:, 1])])
            couche_cuv.append({"type": "Feature", "geometry": mapping(poly), "properties": {"a": round(float(aires[k])), "p": round(float(prof[msk].max()), 1)}})
    print("ruissellement :", json.dumps(info, ensure_ascii=False), flush=True)
    return info, g, couche_axes, couche_cuv


# =====================================================================================================================
# 5b. Artificialisation
# =====================================================================================================================
def artificialisation(c: pd.DataFrame, px_lidar: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    f = SOURCES / "occupation_annuelle.npz"
    if not f.exists():
        return {"disponible": False}, pd.DataFrame({"cle": c["cle"]})
    d = np.load(f)
    cl, annees, bb = d["classes"], list(d["annees"]), d["bbox"]
    ny, nx = cl.shape[1:]
    xs = bb[0] + 10 * (np.arange(nx) + 0.5)
    ys = bb[3] - 10 * (np.arange(ny) + 0.5)
    X, Y = np.meshgrid(xs, ys)
    from shapely import contains_xy
    com = vers_l93(shape(json.loads((DATA / "commune.geojson").read_text())["geometry"]))
    dedans = contains_xy(com, X, Y)
    bati = cl == 7
    valide = (cl > 0).all(axis=0) & dedans
    serie = {int(a): float(bati[k][valide].mean()) for k, a in enumerate(annees)}
    # nouveau bâti : non bâti les deux premières années, bâti les deux dernières (filtre le bruit d'une année)
    nouveau = valide & ~bati[0] & ~bati[1] & bati[-1] & bati[-2]
    perdu = valide & bati[0] & bati[1] & ~bati[-1] & ~bati[-2]
    cle = cle_carreau(X[valide], Y[valide])
    t = pd.DataFrame({"cle": cle, "cellules": 1.0, "bati_debut": bati[0][valide].astype(float), "bati_fin": bati[-1][valide].astype(float),
                      "nouveau": nouveau[valide].astype(float)}).groupby("cle").sum().reset_index()
    t["artif_nouveau_m2"] = 100 * t["nouveau"]
    t["artif_bati_fin"] = t["bati_fin"] / t["cellules"]
    # contrôle : bâti de l'occupation du sol (dernière année) contre bâti et sol minéral du LiDAR, par carreau
    m = t.merge(px_lidar, on="cle", how="inner")
    m = m[m["cellules"] >= 300]
    lid = (m["bati"] + m["mineral"]) / m["valides"]
    info = {"disponible": True, "annees": [int(annees[0]), int(annees[-1])], "serie_part_batie": serie,
            "nouveau_bati_ha": float(nouveau.sum() * 100 / 1e4), "bati_disparu_ha": float(perdu.sum() * 100 / 1e4),
            "correlation_lidar": float(np.corrcoef(m["artif_bati_fin"], lid)[0, 1]) if len(m) > 10 else None, "source": "Impact Observatory, Sentinel-2, 10 m"}
    fc = SOURCES / "conso_enaf.json"
    if fc.exists():
        ce = json.loads(fc.read_text())
        flux = {}
        for k, v in ce.items():
            mm = __import__("re").fullmatch(r"naf(\d\d)art(\d\d)", k)
            if mm and v not in (None, ""):
                try:
                    flux[2000 + int(mm.group(1))] = float(v)
                except ValueError:
                    pass
        periode = [a for a in flux if annees[0] <= a < annees[-1]]
        info["cerema"] = {"flux_m2": flux, "periode": [min(periode), max(periode) + 1] if periode else None,
                          "consommation_ha_periode": float(sum(flux[a] for a in periode) / 1e4) if periode else None,
                          "consommation_ha_2011_2021": float(sum(v for a, v in flux.items() if 2011 <= a < 2021) / 1e4)}
    print("artificialisation :", json.dumps(info, ensure_ascii=False), flush=True)
    return info, t[["cle", "artif_nouveau_m2", "artif_bati_fin"]]


# =====================================================================================================================
# Plan d'actions
# =====================================================================================================================
def rang(v: pd.Series) -> pd.Series:
    return v.rank(pct=True).fillna(0)


def plan_actions(t: pd.DataFrame, tirages: int = 2000, graine: int = 7) -> tuple[dict, pd.DataFrame]:
    """Quatre leviers par carreau habité, chacun mesuré par le besoin et la population concernée :
    - ombrager les rues : chaleur de surface, rues sans ombre à 15 h, enfants et personnes âgées ;
    - parkings : surface obligée par la loi APER et chaleur du parking ;
    - désimperméabiliser : bâtiments et habitants sur un axe d'écoulement ou dans une cuvette, sols imperméables ;
    - débroussailler : surface non conforme et habitants concernés.
    La priorité d'un carreau est une moyenne pondérée des rangs ; on tire 2 000 pondérations au hasard (Dirichlet) et on
    garde la probabilité d'être dans les 10 % prioritaires."""
    d = t.copy()
    f = lambda k: d[k] if k in d else pd.Series(0.0, index=d.index)
    leviers = {
        "ombre": rang(f("temperature").fillna(0)) * rang(1 - f("ombre_rue_15h").fillna(1)) * rang(f("fragiles").fillna(0)),
        "parkings": rang(f("aper_m2").fillna(0)) * (f("aper_m2").fillna(0) > 0) * (0.5 + 0.5 * rang(f("temperature").fillna(0))),
        "eau": rang(f("ruis_hab_axe").fillna(0) + f("ruis_hab_cuvette").fillna(0)) * (0.5 + 0.5 * rang((f("emprise") + f("mineral")).fillna(0))),
        "feu": rang(f("old_non_conforme_m2").fillna(0)) * (f("old_non_conforme_m2").fillna(0) > 0) * (0.5 + 0.5 * rang(f("old_habitants").fillna(0)))}
    L = pd.DataFrame(leviers)
    rng = np.random.default_rng(graine)
    W = rng.dirichlet(np.ones(L.shape[1]), size=tirages)
    S = L.to_numpy() @ W.T
    seuil = np.quantile(S, 0.9, axis=0)
    p_top = (S >= seuil).mean(axis=1)
    base = L.mean(axis=1)
    d["priorite"] = base
    d["p_top10"] = p_top
    d["levier"] = L.idxmax(axis=1).where(L.max(axis=1) > 0, "aucun")
    for k in L:
        d[f"levier_{k}"] = L[k]
    top = d["priorite"] >= d["priorite"].quantile(0.9)
    info = {"carreaux": int(len(d)), "leviers": list(L.columns), "tirages": tirages,
            "carreaux_surs": int((p_top >= 0.8).sum()), "carreaux_top10": int(top.sum()),
            "part_top10_robuste": float((p_top[top.to_numpy()] >= 0.5).mean()) if top.any() else None,
            "habitants_top10": float(d.loc[top, "ind"].sum()) if "ind" in d else None,
            "levier_dominant_top10": d.loc[top, "levier"].value_counts().to_dict(),
            "correlations_leviers": L.corr(method="spearman").round(2).to_dict()}
    print("plan d'actions :", json.dumps(info, ensure_ascii=False), flush=True)
    return info, d


# =====================================================================================================================
def tuiles_vectorielles(couches: dict) -> dict:
    """Une seule source PMTiles à plusieurs couches pour la carte du volet (parkings, axes d'écoulement, cuvettes)."""
    tmp = DATA / "tmp_territoires"
    tmp.mkdir(exist_ok=True)
    args, sha = [], hashlib.sha256(b"-Z10-z16")
    for nom, feats in couches.items():
        if not feats:
            continue
        f = tmp / f"{nom}.geojson"
        txt = json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":"))
        f.write_text(txt)
        sha.update(txt.encode())
        args += ["-L", f"{nom}:{f}"]
    cible, meta = DOCS / "territoires.pmtiles", DOCS / "territoires_tuiles.json"
    emp = sha.hexdigest()
    if cible.exists() and meta.exists() and json.loads(meta.read_text()).get("sha256") == emp:
        return json.loads(meta.read_text())
    if not args:
        return {}
    subprocess.run(["tippecanoe", "-o", str(cible), "-Z10", "-z16", "--drop-densest-as-needed", "--no-tiny-polygon-reduction", "-f", "-P",
                    "--no-progress-indicator", "-n", "Marseille, volet territoires", "-A", "IGN, OpenStreetMap", *args], check=True)
    info = {"sha256": emp, "octets": cible.stat().st_size, "couches": [k for k, v in couches.items() if v]}
    meta.write_text(json.dumps(info))
    return info


def propre(o):
    if isinstance(o, dict):
        return {str(k): propre(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [propre(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if not np.isfinite(o) else round(float(o), 6)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def main() -> None:
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    c = charger_carreaux_jumeau()
    bats = pd.read_parquet(DATA / "batiments_jumeau.parquet")
    b_complet = concat("*_bat.parquet").drop_duplicates("cleabs")
    b = bats.merge(b_complet[["cleabs", "toit_px"]], on="cleabs", how="left") if "toit_px" not in bats else bats
    ref = json.loads((SOURCES / "pvgis_reference.json").read_text())["horizontal"]
    rendement = ref["E_y"] / ref["H(i)_y"]
    lst = np.load(SOURCES / "lst.npz") if (SOURCES / "lst.npz").exists() else None
    ref_lst = float(json.loads((OUT / "resultats.json").read_text())["ville"].get("temperature_mediane") or 0.0) if (OUT / "resultats.json").exists() else 0.0
    px = concat("*_car.parquet").groupby("cle")[["valides", "bati", "mineral", "arbre"]].sum().reset_index()

    info_old, g_old = debroussaillement(bats, c)
    info_park, p, couche_park = parkings(lst, rendement, 0.0)
    info_toits = toits_inclines(b, rendement)
    info_ombre, g_ombre = ombre_rues(c)
    info_ruis, g_ruis, couche_axes, couche_cuv = ruissellement(bats)
    info_artif, g_artif = artificialisation(c, px)

    t = c[["cle", "idcar_200m", "arrondissement", "lon", "lat", "ind", "fragiles", "niveau_vie", "temperature", "canopee", "emprise", "mineral"]].copy()
    for g in (g_old, g_ombre, g_ruis, g_artif):
        if len(g) and "cle" in g:
            t = t.merge(g, on="cle", how="left")
    if len(p):
        ap = p[p["aper"] != "non concerné"].groupby("cle").agg(aper_m2=("aire_m2", "sum"), ombriere_mwh=("ombriere_mwh", "sum")).reset_index()
        t = t.merge(ap, on="cle", how="left")
    info_plan, t = plan_actions(t)

    # déciles de niveau de vie : ombre des rues et ruissellement
    m = t.dropna(subset=["niveau_vie"]).sort_values("niveau_vie")
    m = m.assign(decile=np.minimum(np.ceil(10 * m["ind"].cumsum() / m["ind"].sum()).astype(int), 10))
    moy = lambda x, k, w="ind": float(np.average(x[k].fillna(0), weights=x[w])) if k in x and x[w].sum() > 0 else None
    deciles = [{"decile": int(k), "ombre_15h": moy(x, "ombre_rue_15h"), "ombre_arbres_15h": moy(x, "ombre_rue_arbres_15h"), "ombre_sol_15h": moy(x, "ombre_15h"),
                "hab_axe": float(x["ruis_hab_axe"].fillna(0).sum() / x["ind"].sum()) if "ruis_hab_axe" in x else None}
               for k, x in m.groupby("decile")]
    arrs = []
    for a, x in t.groupby(t["arrondissement"].astype(str).str[-2:].astype(int)):
        arrs.append({"n": int(a), "habitants": float(x["ind"].sum()), "ombre_15h": moy(x, "ombre_rue_15h"),
                     "old_prioritaires": int(x["old_prioritaires"].fillna(0).sum()) if "old_prioritaires" in x else 0,
                     "ruis_hab": float((x.get("ruis_hab_axe", 0) + x.get("ruis_hab_cuvette", 0)).fillna(0).sum()) if "ruis_hab_axe" in x else None,
                     "aper_ha": float(x["aper_m2"].fillna(0).sum() / 1e4) if "aper_m2" in x else 0.0,
                     "artif_ha": float(x["artif_nouveau_m2"].fillna(0).sum() / 1e4) if "artif_nouveau_m2" in x else None,
                     "top10": int((x["priorite"] >= t["priorite"].quantile(0.9)).sum())})
    tuiles = tuiles_vectorielles({"parkings": couche_park, "axes": couche_axes, "cuvettes": couche_cuv})
    res = {"debroussaillement": info_old, "parkings": info_park, "toits_inclines": info_toits, "ombre_rues": info_ombre,
           "ruissellement": info_ruis, "artificialisation": info_artif, "plan": info_plan, "deciles": deciles, "arrondissements": arrs, "tuiles": tuiles,
           "date": time.strftime("%Y-%m-%d")}
    (OUT / "territoires.json").write_text(json.dumps(propre(res), ensure_ascii=False, indent=1))
    garde = [k for k in ("idcar_200m", "arrondissement", "lon", "lat", "ind", "ombre_rue_15h", "ombre_rue_arbres_15h", "ombre_15h", "ombre_arbres_15h", "heures_ombre", "old_batiments", "old_prioritaires",
                         "old_part", "ruis_bat_axe", "ruis_hab_axe", "ruis_bat_cuvette", "ruis_hab_cuvette", "aper_m2", "ombriere_mwh", "artif_nouveau_m2",
                         "priorite", "p_top10", "levier", "levier_ombre", "levier_parkings", "levier_eau", "levier_feu") if k in t]
    t[garde].round(4).to_csv(OUT / "territoires_carreaux.csv.gz", index=False)
    champs = {"ombre_rue_15h": 3, "ombre_rue_arbres_15h": 3, "ombre_15h": 3, "ombre_arbres_15h": 3, "old_part": 3, "old_prioritaires": 0, "ruis_hab_axe": 0, "ruis_hab_cuvette": 0, "aper_m2": 0,
              "artif_nouveau_m2": 0, "priorite": 3, "p_top10": 3, "ind": 0, "temperature": 2}
    web = {**res, "carreaux": {"lon": t["lon"].round(5).tolist(), "lat": t["lat"].round(5).tolist(),
                               "levier": t["levier"].tolist(), **{k: t[k].round(d).tolist() for k, d in champs.items() if k in t}}}
    (DOCS / "territoires.json").write_text(json.dumps(propre(web), ensure_ascii=False, separators=(",", ":")))
    print("volet territoires écrit :", OUT / "territoires.json")


if __name__ == "__main__":
    main()
