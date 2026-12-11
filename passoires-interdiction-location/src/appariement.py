"""Appariement ventes DVF × DPE sans identifiant commun, entièrement vectorisé.

Une vente est reliée à un DPE si : moins de 30 m entre la parcelle et l'adresse du DPE, surface à ±3 %,
DPE établi entre 24 mois avant et 1 mois après la vente, et un seul DPE candidat (pour ne pas confondre
deux logements semblables d'un même immeuble).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

DISTANCE, ECART_SURFACE, JOURS_AVANT, JOURS_APRES = 30.0, 0.03, 730, 31
COLONNES_DPE = ["numero_dpe", "etiquette_dpe", "etiquette_ges", "periode_construction", "conso_5_usages_par_m2_ep",
                "conso_5_usages_par_m2_ef", "emission_ges_5_usages_par_m2", "type_energie_principale_chauffage",
                "surface_habitable_logement", "date_dpe", "version_dpe", "etiquette_publiee"]


def projeter(lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """Coordonnées en mètres, avec le cosinus de la latitude de chaque point : précis au mètre sur 30 m."""
    lon, lat = np.radians(np.asarray(lon, float)), np.radians(np.asarray(lat, float))
    return np.c_[lon * np.cos(lat), lat] * 6371000


def apparier(ventes: pd.DataFrame, dpe: pd.DataFrame, distance: float = DISTANCE, ecart: float = ECART_SURFACE,
             unique: bool = True) -> pd.DataFrame:
    dpe = dpe.dropna(subset=["lon", "lat"]).reset_index(drop=True)
    arbre = cKDTree(projeter(dpe["lon"], dpe["lat"]))
    xy = projeter(ventes["longitude"], ventes["latitude"])
    voisins = arbre.query_ball_point(xy, distance, return_sorted=False)
    tailles = np.fromiter((len(v) for v in voisins), int, len(voisins))
    i = np.repeat(np.arange(len(ventes)), tailles)
    j = np.fromiter((k for v in voisins for k in v), int, tailles.sum())
    s_v = ventes["surface_reelle_bati"].to_numpy(float)[i]
    s_d = dpe["surface_habitable_logement"].to_numpy(float)[j]
    d_v = ventes["date"].to_numpy("datetime64[D]")[i]
    d_d = dpe["date_dpe"].to_numpy("datetime64[D]")[j]
    jours = (d_v - d_d).astype(int)
    ok = (np.abs(s_d / s_v - 1) <= ecart) & (jours <= JOURS_AVANT) & (jours >= -JOURS_APRES)
    i, j = i[ok], j[ok]
    if unique:
        n = np.bincount(i, minlength=len(ventes))
        garde = n[i] == 1
        i, j = i[garde], j[garde]
    else:  # le plus proche en surface
        ordre = np.lexsort((np.abs(dpe["surface_habitable_logement"].to_numpy()[j] / ventes["surface_reelle_bati"].to_numpy()[i] - 1), i))
        i, j = i[ordre], j[ordre]
        premier = np.r_[True, i[1:] != i[:-1]]
        i, j = i[premier], j[premier]
    m = ventes.iloc[i].reset_index(drop=True)
    for c in COLONNES_DPE:
        if c in dpe:
            m[c] = dpe[c].to_numpy()[j]
    return m
