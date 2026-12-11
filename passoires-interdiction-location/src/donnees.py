"""Téléchargement et préparation des données : ventes DVF et diagnostics de performance énergétique (DPE).

- Ventes : DVF géolocalisées (Etalab), une vente = un seul logement, sans local commercial
- DPE : base ADEME des logements existants (méthode 2021), toutes les années disponibles
- Départements : grandes métropoles et départements froids, pour avoir assez de logements classés G

Usage : python src/donnees.py            (variable DEPARTEMENTS="75,69" pour restreindre)
"""
from __future__ import annotations

import math
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DEPARTEMENTS = os.environ.get("DEPARTEMENTS", "75,92,93,94,69,59,33,13,38,63").split(",")
ANNEES_DVF = [2022, 2023, 2024, 2025, 2026]
DVF_URL = "https://files.data.gouv.fr/geo-dvf/latest/csv/{annee}/departements/{dep}.csv.gz"
DPE_API = "https://data.ademe.fr/data-fair/api/v1/datasets/dpe03existant/lines"
DPE_COLS = ["numero_dpe", "date_etablissement_dpe", "etiquette_dpe", "etiquette_ges", "type_batiment", "periode_construction",
            "surface_habitable_logement", "code_insee_ban", "coordonnee_cartographique_x_ban", "coordonnee_cartographique_y_ban",
            "conso_5_usages_par_m2_ep", "conso_5_usages_par_m2_ef", "emission_ges_5_usages_par_m2",
            "type_energie_principale_chauffage", "numero_dpe_remplace", "version_dpe"]
LOCAL_COMMERCIAL = "Local industriel. commercial ou assimilé"


# ---------- Téléchargements ----------
def _get(url: str, **kw) -> requests.Response:
    for essai in range(5):
        try:
            r = requests.get(url, timeout=300, **kw)
            if r.status_code == 404:
                return r
            r.raise_for_status()
            return r
        except requests.RequestException:
            if essai == 4:
                raise
            time.sleep(10 * (essai + 1))
    raise RuntimeError(url)


def telecharger_dpe(dep: str) -> Path:
    """Pagination de l'API data-fair de l'ADEME (10 000 lignes par page), sauvegarde en CSV compressé."""
    f = DATA / f"dpe-{dep}.csv.gz"
    if f.exists():
        return f
    url, params, morceaux = DPE_API, {"size": 10000, "qs": f'code_departement_ban:"{dep}"', "select": ",".join(DPE_COLS)}, []
    while url:
        r = _get(url, params=params).json()
        if not r["results"]:
            break
        morceaux.append(pd.DataFrame(r["results"]))
        url, params = r.get("next"), None
    d = pd.concat(morceaux, ignore_index=True).drop(columns=["_score"], errors="ignore")
    d.to_csv(f, index=False)
    print(f"DPE {dep} : {len(d):,} diagnostics")
    return f


def telecharger_dvf(dep: str) -> Path:
    f = DATA / f"ventes-{dep}.csv.gz"
    if f.exists():
        return f
    annees = []
    for a in ANNEES_DVF:
        r = _get(DVF_URL.format(annee=a, dep=dep))
        if r.status_code == 404:
            continue
        tmp = DATA / f"dvf-{dep}-{a}.csv.gz"
        tmp.write_bytes(r.content)
        annees.append(pd.read_csv(tmp, dtype={"code_commune": str, "id_mutation": str}, low_memory=False))
        tmp.unlink()
    ventes = preparer_ventes(pd.concat(annees, ignore_index=True))
    ventes.to_csv(f, index=False)
    print(f"DVF {dep} : {len(ventes):,} ventes de logements ({ventes['date_mutation'].min()} → {ventes['date_mutation'].max()})")
    return f


# ---------- Préparation ----------
def preparer_ventes(d: pd.DataFrame) -> pd.DataFrame:
    """Ventes d'un seul logement (appartement ou maison), sans local commercial, prix au m² plausible."""
    d = d[d["nature_mutation"] == "Vente"]
    logement = d["type_local"].isin(["Appartement", "Maison"])
    n_log = logement.groupby(d["id_mutation"]).transform("sum")
    n_local = (d["type_local"] == LOCAL_COMMERCIAL).groupby(d["id_mutation"]).transform("sum")
    v = d[logement & (n_log == 1) & (n_local == 0)].drop_duplicates("id_mutation")
    v = v.dropna(subset=["valeur_fonciere", "surface_reelle_bati", "longitude", "latitude"])
    v = v[v["surface_reelle_bati"].between(9, 300)].copy()
    v["prix_m2"] = v["valeur_fonciere"] / v["surface_reelle_bati"]
    v = v[v["prix_m2"].between(500, 25000)]
    cols = ["id_mutation", "date_mutation", "valeur_fonciere", "code_commune", "type_local", "surface_reelle_bati",
            "nombre_pieces_principales", "longitude", "latitude", "prix_m2"]
    return v[cols].reset_index(drop=True)


def lambert93_vers_wgs84(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Projection inverse Lambert-93 (IGN), RGF93 assimilé à WGS84 (écart inférieur au mètre)."""
    n, c, xs, ys, e, l0 = 0.7256077650532670, 11754255.4261, 700000.0, 12655612.0499, 0.0818191910428158, math.radians(3)
    r = np.hypot(x - xs, y - ys)
    lon = l0 + np.arctan((x - xs) / (ys - y)) / n
    lat_iso = -np.log(np.abs(r / c)) / n
    phi = 2 * np.arctan(np.exp(lat_iso)) - np.pi / 2
    for _ in range(8):
        phi = 2 * np.arctan(((1 + e * np.sin(phi)) / (1 - e * np.sin(phi))) ** (e / 2) * np.exp(lat_iso)) - np.pi / 2
    return np.degrees(lon), np.degrees(phi)


def charger_dpe(deps: list[str] = DEPARTEMENTS) -> pd.DataFrame:
    morceaux = []
    for dep in deps:
        f = DATA / f"dpe-{dep}.csv.gz"
        if not f.exists():
            f = DATA / f"dpe-{dep}.csv"
        p = pd.read_csv(f, dtype={"code_insee_ban": str}, low_memory=False)
        p["departement"] = dep
        morceaux.append(p)
    p = pd.concat(morceaux, ignore_index=True)
    p = p[p["etiquette_dpe"].isin(list("ABCDEFG"))].dropna(subset=["surface_habitable_logement", "conso_5_usages_par_m2_ep"])
    p["date_dpe"] = pd.to_datetime(p["date_etablissement_dpe"], errors="coerce")
    p = p.dropna(subset=["date_dpe"])
    ok = p["coordonnee_cartographique_x_ban"].notna() & p["coordonnee_cartographique_y_ban"].notna()
    p["lon"], p["lat"] = np.nan, np.nan
    p.loc[ok, "lon"], p.loc[ok, "lat"] = lambert93_vers_wgs84(p.loc[ok, "coordonnee_cartographique_x_ban"].to_numpy(float),
                                                               p.loc[ok, "coordonnee_cartographique_y_ban"].to_numpy(float))
    if "conso_5_usages_par_m2_ef" not in p:
        p["conso_5_usages_par_m2_ef"] = np.nan
    return p.reset_index(drop=True)


def charger_ventes(deps: list[str] = DEPARTEMENTS) -> pd.DataFrame:
    v = pd.concat([pd.read_csv(DATA / f"ventes-{d}.csv.gz", dtype={"code_commune": str, "id_mutation": str}).assign(departement=d)
                   for d in deps], ignore_index=True)
    v["date"] = pd.to_datetime(v["date_mutation"])
    return v


def main() -> None:
    DATA.mkdir(exist_ok=True)
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(telecharger_dpe, DEPARTEMENTS))
    for dep in DEPARTEMENTS:
        telecharger_dvf(dep)


if __name__ == "__main__":
    main()
