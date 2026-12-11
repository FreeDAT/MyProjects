"""Temps de trajet routier plutôt que vol d'oiseau : test sur la région Provence-Alpes-Côte d'Azur.

En montagne, 10 km à vol d'oiseau peuvent représenter 30 minutes de route. On calcule les temps de trajet
réels en voiture avec OSRM (moteur d'itinéraires sur les routes OpenStreetMap), puis l'E2SFCA en temps :
poids 1 jusqu'à 10 min, 0,66 jusqu'à 15 min, 0,33 jusqu'à 20 min, 0 au-delà (20 minutes, comme l'APL).

Prérequis : un serveur OSRM sur localhost:5000 (voir le workflow GitHub Actions).
Usage : python src/routier.py
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from scipy.spatial import cKDTree
from scipy.stats import spearmanr

sys.path.insert(0, str(Path(__file__).resolve().parent))
from acces import e2sfca_paires, en_km, poids, regrouper_offre  # noqa: E402
from acces import PARENTS, commune_parente  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT = ROOT / "data", ROOT / "outputs"
OSRM = "http://localhost:5000"
DEPARTEMENTS = ["04", "05", "06", "13", "83", "84"]
BANDES_MIN = [(10.0, 1.0), (15.0, 0.66), (20.0, 0.33)]
RAYON_RECHERCHE_KM = 30.0
CIBLES_MAX = 300          # lieux de soins les plus proches interrogés par commune (au-delà, hors des 20 minutes)


def poids_temps(minutes: np.ndarray) -> np.ndarray:
    w = np.zeros_like(minutes, dtype=float)
    for borne, valeur in reversed(BANDES_MIN):
        w[minutes <= borne] = valeur
    return w


def centres_offre(medecins: pd.DataFrame) -> pd.DataFrame:
    """Lieux de soins regroupés sur une grille de 500 m, avec leur position en degrés."""
    cle = np.floor(en_km(medecins["lon"], medecins["lat"]) / 0.5).astype(np.int64)
    g = pd.DataFrame({"cx": cle[:, 0], "cy": cle[:, 1], "lon": medecins["lon"].to_numpy(), "lat": medecins["lat"].to_numpy()})
    return g.groupby(["cx", "cy"]).agg(lon=("lon", "mean"), lat=("lat", "mean"), medecins=("lon", "size")).reset_index(drop=True)


def temps_depuis(commune: tuple[float, float], cibles: np.ndarray) -> np.ndarray:
    coords = ";".join(f"{x:.5f},{y:.5f}" for x, y in [commune, *cibles])
    r = requests.get(f"{OSRM}/table/v1/driving/{coords}", params={"sources": "0", "annotations": "duration"}, timeout=120)
    r.raise_for_status()
    d = np.array(r.json()["durations"][0][1:], dtype=float)   # secondes ; None (inaccessible) → nan
    return d / 60


def paires_routieres(communes: pd.DataFrame, offre: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    c_xy, o_xy = en_km(communes["lon"], communes["lat"]), en_km(offre["lon"], offre["lat"])
    dist, idx = cKDTree(o_xy).query(c_xy, k=min(CIBLES_MAX, len(o_xy)), distance_upper_bound=RAYON_RECHERCHE_KM)

    def une(i):
        j = idx[i][np.isfinite(dist[i])].astype(np.int64)
        if not len(j):
            return i, j, np.array([])
        return i, j, temps_depuis((communes["lon"].iat[i], communes["lat"].iat[i]), offre[["lon", "lat"]].to_numpy()[j])

    I, J, T, D = [], [], [], []
    with ThreadPoolExecutor(8) as ex:
        for i, j, t in ex.map(une, range(len(communes))):
            I.append(np.full(len(j), i)); J.append(j); T.append(t)
            D.append(np.linalg.norm(c_xy[i] - o_xy[j], axis=1) if len(j) else np.array([]))
    return np.concatenate(I), np.concatenate(J), np.concatenate(T), np.concatenate(D)


def a_la_geographie_apl(c: pd.DataFrame, apl: pd.DataFrame) -> pd.DataFrame:
    """Marseille entière si l'APL n'est pas publiée par arrondissement (moyenne pondérée par la population)."""
    if not set(PARENTS.values()) & set(apl["code_commune"]):
        return c
    c = c.assign(code_commune=commune_parente(c["code_commune"]))
    cols = ["acces_routier", "acces_vol_oiseau"]
    g = c.assign(**{k: c[k] * c["population"] for k in cols}).groupby(["code_commune", "dep"])[cols + ["population"]].sum()
    for k in cols:
        g[k] /= g["population"]
    return g.reset_index()


def main() -> None:
    communes = pd.read_csv(DATA / "communes.csv", dtype={"code_commune": str, "dep": str})
    medecins = pd.read_csv(DATA / "medecins.csv", dtype={"code_commune": str})
    c = communes[communes["dep"].isin(DEPARTEMENTS)].reset_index(drop=True)
    med_region = medecins[medecins["code_commune"].str[:2].isin(DEPARTEMENTS)]
    offre = centres_offre(med_region)
    i, j, t, d = paires_routieres(c, offre)
    ok = np.isfinite(t)
    pop, n = c["population"].to_numpy(float), offre["medecins"].to_numpy(float)
    c["acces_routier"] = e2sfca_paires(i[ok], j[ok], poids_temps(t[ok]), pop, n)
    c["acces_vol_oiseau"] = e2sfca_paires(i, j, poids(d), pop, n)
    tmin = pd.Series(t[ok]).groupby(i[ok]).min()
    c["temps_medecin_min"] = c.index.map(tmin)
    c["distance_medecin_km"] = c.index.map(pd.Series(d).groupby(i).min())
    # communes en bordure : un médecin hors région à moins de 20 km (l'offre hors PACA n'est pas comptée)
    hors = medecins[~medecins["code_commune"].str[:2].isin(DEPARTEMENTS)]
    dist_hors = cKDTree(en_km(hors["lon"], hors["lat"])).query(en_km(c["lon"], c["lat"]))[0]
    c["bordure"] = dist_hors < 20
    c["detour"] = c["temps_medecin_min"] / c["distance_medecin_km"].clip(lower=0.5)
    res = {"communes": int(len(c)), "paires_calculees": int(ok.sum()), "communes_en_bordure": int(c["bordure"].sum())}
    interieur = c[~c["bordure"]]
    res["ecart_par_departement"] = (interieur.assign(ecart=interieur["acces_routier"] / interieur["acces_vol_oiseau"].where(interieur["acces_vol_oiseau"] > 0) - 1)
                                    .groupby("dep").agg(communes=("ecart", "size"), ecart_median=("ecart", "median"),
                                                        temps_median_medecin=("temps_medecin_min", "median"),
                                                        minutes_par_km=("detour", "median")).round(3).reset_index().to_dict("records"))
    res["population_a_plus_de_15_min"] = int(interieur.loc[interieur["temps_medecin_min"] > 15, "population"].sum())
    if (DATA / "apl.csv").exists():
        apl = pd.read_csv(DATA / "apl.csv", dtype={"code_commune": str})
        m = a_la_geographie_apl(interieur, apl).merge(apl, on="code_commune", how="inner")
        res["spearman_apl"] = {"vol_oiseau": float(spearmanr(m["acces_vol_oiseau"], m["apl"]).statistic),
                               "routier": float(spearmanr(m["acces_routier"], m["apl"]).statistic),
                               "communes": int(len(m))}
        for dep, g in m.groupby("dep"):
            res["spearman_apl"][dep] = {"vol_oiseau": float(spearmanr(g["acces_vol_oiseau"], g["apl"]).statistic),
                                        "routier": float(spearmanr(g["acces_routier"], g["apl"]).statistic), "communes": int(len(g))}
    OUT.mkdir(exist_ok=True)
    c.round(3).to_csv(OUT / "routier_paca.csv", index=False)
    (OUT / "routier_paca.json").write_text(json.dumps(res, ensure_ascii=False, indent=2))
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
