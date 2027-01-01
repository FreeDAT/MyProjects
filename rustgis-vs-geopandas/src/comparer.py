"""Compare les résultats des deux moteurs, opération par opération.

Pour chaque opération, on apparie les entités par leur identifiant (bâtiment, adresse,
parcelle, arrondissement) et on mesure l'écart : écarts relatifs de surface, part des
adresses rattachées à la même parcelle, comptages identiques, recouvrement géométrique
(intersection sur union, « IoU ») des polygones produits.

Le verdict suit des seuils fixés à l'avance, écrits ici :

- « identique » : mêmes entités et mêmes valeurs (surfaces à 0,01 % près) ;
- « équivalent » : mêmes entités, surfaces à 0,5 % près pour 99 % d'entre elles et IoU médian
  au-dessus de 0,995 ; l'écart vient de la façon de mesurer (ellipsoïde ou plan) ou du nombre
  de segments d'un arc de tampon ;
- « écart » : sinon. Les différences sont alors listées, pas cachées.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from moteurs import LAEA_MARSEILLE

SEUIL_IDENTIQUE = 1e-4
SEUIL_EQUIVALENT = 5e-3
IOU_EQUIVALENT = 0.995


def _ecart_relatif(a: pd.Series, b: pd.Series) -> np.ndarray:
    a, b = np.asarray(a, float), np.asarray(b, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.abs(a - b) / np.maximum(np.abs(a), np.abs(b))
    return np.where((a == 0) & (b == 0), 0.0, r)


def resume_ecarts(r: np.ndarray) -> dict:
    """Médiane, 99e centile et maximum d'écarts relatifs, et part au-delà de 0,1 %."""
    if len(r) == 0:
        return {"n": 0}
    return {
        "n": int(len(r)),
        "mediane": float(np.median(r)),
        "p99": float(np.quantile(r, 0.99)),
        "max": float(np.max(r)),
        "part_au_dela_0_1_pct": float(np.mean(r > 1e-3)),
    }


def iou(geo_a, geo_b) -> np.ndarray:
    """Intersection sur union de deux séries de géométries appariées (dans le plan LAEA)."""
    import geopandas as gpd

    a = gpd.GeoSeries(list(geo_a), crs=4326).to_crs(LAEA_MARSEILLE).make_valid()
    b = gpd.GeoSeries(list(geo_b), crs=4326).to_crs(LAEA_MARSEILLE).make_valid()
    inter = a.intersection(b, align=False).area.values
    union = a.union(b, align=False).area.values
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(union > 0, inter / union, 1.0)


def _verdict(memes_entites: bool, ecarts: dict | None, iou_median: float | None = None) -> str:
    if not memes_entites:
        return "écart"
    if ecarts is None or ecarts.get("n", 0) == 0:
        return "identique"
    if ecarts["max"] <= SEUIL_IDENTIQUE and (iou_median is None or iou_median >= 1 - SEUIL_IDENTIQUE):
        return "identique"
    if ecarts["p99"] <= SEUIL_EQUIVALENT and (iou_median is None or iou_median >= IOU_EQUIVALENT):
        return "équivalent"
    return "écart"


def _apparier(gp: pd.DataFrame, rg: pd.DataFrame, cles: list[str]) -> tuple[pd.DataFrame, int, int]:
    m = gp.merge(rg, on=cles, how="outer", suffixes=("_gp", "_rg"), indicator=True)
    seul_gp = int((m["_merge"] == "left_only").sum())
    seul_rg = int((m["_merge"] == "right_only").sum())
    return m[m["_merge"] == "both"], seul_gp, seul_rg


def comparer(nom: str, gp: pd.DataFrame, rg: pd.DataFrame, echantillon_iou: int = 3000, graine: int = 0) -> dict:
    """Compare les résultats `gp` (GeoPandas) et `rg` (RustGIS) de l'opération `nom`."""
    sortie: dict = {"entites_geopandas": int(len(gp)), "entites_rustgis": int(len(rg))}

    if nom == "lecture":
        m = gp.merge(rg, on="couche", suffixes=("_gp", "_rg"))
        memes = bool((m["entites_gp"] == m["entites_rg"]).all()) and len(m) == len(gp) == len(rg)
        sortie["par_couche"] = {r.couche: [int(r.entites_gp), int(r.entites_rg)] for r in m.itertuples()}
        sortie["verdict"] = "identique" if memes else "écart"
        return sortie

    if nom == "comptage":
        m, a, b = _apparier(gp, rg, ["code"])
        egaux = m["adresses_gp"] == m["adresses_rg"]
        sortie.update(arrondissements_egaux=int(egaux.sum()), arrondissements=int(len(m)), ecart_total=int((m["adresses_gp"] - m["adresses_rg"]).abs().sum()))
        sortie["verdict"] = "identique" if (egaux.all() and a == b == 0) else "écart"
        return sortie

    if nom == "jointure":
        m, a, b = _apparier(gp, rg, ["id"])
        pa, pb = m["parcelle_gp"], m["parcelle_rg"]
        accord = (pa == pb) | (pa.isna() & pb.isna())
        sortie.update(
            adresses=int(len(m)),
            meme_parcelle=float(accord.mean()) if len(m) else 1.0,
            desaccords=int((~accord).sum()),
            sans_parcelle_geopandas=int(pa.isna().sum()),
            sans_parcelle_rustgis=int(pb.isna().sum()),
            exemples_desaccords=m.loc[~accord, ["id", "parcelle_gp", "parcelle_rg"]].head(10).astype(str).values.tolist(),
        )
        sortie["verdict"] = "identique" if (accord.all() and a == b == 0) else ("équivalent" if accord.mean() >= 0.999 else "écart")
        return sortie

    cles = {"surface": ["id"], "tampon": ["id"], "fusion": ["commune"], "decoupe": ["id"], "intersection": ["id", "code"]}[nom]
    if nom == "intersection":
        # Un bâtiment coupé en deux morceaux par une même limite donne deux lignes de même clé.
        gp = gp.groupby(cles, as_index=False).agg(surface_m2=("surface_m2", "sum"), geometry=("geometry", "first"))
        rg = rg.groupby(cles, as_index=False).agg(surface_m2=("surface_m2", "sum"), geometry=("geometry", "first"))
    m, a, b = _apparier(gp[cles + ["surface_m2"] + (["geometry"] if "geometry" in gp else [])], rg[cles + ["surface_m2"] + (["geometry"] if "geometry" in rg else [])], cles)
    ecarts = resume_ecarts(_ecart_relatif(m["surface_m2_gp"], m["surface_m2_rg"]))
    sortie.update(apparies=int(len(m)), seulement_geopandas=a, seulement_rustgis=b, ecarts_surface=ecarts)
    sortie["surface_totale_m2"] = [float(m["surface_m2_gp"].sum()), float(m["surface_m2_rg"].sum())]

    iou_median = None
    if "geometry_gp" in m and len(m):
        # Seules les entités de l'échantillon (banc.alleger) ont encore leur géométrie.
        m_geo = m[m["geometry_gp"].notna() & m["geometry_rg"].notna()]
        e = m_geo.sample(min(len(m_geo), echantillon_iou), random_state=graine) if len(m_geo) else m.head(0)
        if len(e):
            v = iou(e["geometry_gp"], e["geometry_rg"])
            iou_median = float(np.median(v))
            sortie["iou"] = {"echantillon": int(len(e)), "mediane": iou_median, "min": float(v.min()), "p01": float(np.quantile(v, 0.01))}
    sortie["verdict"] = _verdict(a == b == 0, ecarts, iou_median)
    return sortie
