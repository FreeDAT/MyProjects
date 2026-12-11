"""Accessibilité aux médecins généralistes par la méthode E2SFCA (Enhanced Two-Step Floating Catchment Area).

Pourquoi pas simplement « médecins / habitants » par commune ? Parce que les patients consultent au-delà de
leur commune : un village sans médecin à 4 km d'un pôle de santé n'est pas un désert médical, et une ville
bien dotée mais entourée de communes rurales partage ses médecins avec elles. La méthode 2SFCA le prend en compte :

1. Pour chaque lieu de soins j : R_j = médecins_j / somme_k (population_k x poids(d_kj))
   (l'offre est rapportée à toute la population qui peut y accéder)
2. Pour chaque commune i : A_i = somme_j R_j x poids(d_ij)
   (on additionne les « parts de médecin » accessibles)

Les poids décroissent avec la distance (variante « enhanced ») : 1 jusqu'à 5 km, 0,68 jusqu'à 10 km,
0,22 jusqu'à 20 km, 0 au-delà. A_i s'exprime en médecins pour 10 000 habitants, et sa moyenne pondérée
par la population est égale à la densité nationale : l'indicateur redistribue l'offre, il ne la crée pas.

Usage : python src/acces.py
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT, DOCS = ROOT / "data", ROOT / "outputs", ROOT / "docs"
BANDES = [(5.0, 1.0), (10.0, 0.68), (20.0, 0.22)]
PORTEE = BANDES[-1][0]
RAYON_TERRE = 6371.0
NIVEAUX = [(0.5, "très sous-dotée"), (0.75, "sous-dotée"), (1.25, "dans la moyenne"), (np.inf, "bien dotée")]


def en_km(lon, lat) -> np.ndarray:
    """Projection équirectangulaire locale : précise à quelques pour cent sur 20 km, suffisante ici."""
    lon, lat = np.radians(np.asarray(lon, float)), np.radians(np.asarray(lat, float))
    return np.column_stack([RAYON_TERRE * lon * np.cos(lat), RAYON_TERRE * lat])


def poids(d: np.ndarray) -> np.ndarray:
    w = np.zeros_like(d, dtype=float)
    for borne, valeur in reversed(BANDES):
        w[d <= borne] = valeur
    return w


def regrouper_offre(medecins: pd.DataFrame, pas_km: float = 0.5) -> pd.DataFrame:
    """Regroupe les lieux d'exercice sur une grille de 500 m : même résultat, beaucoup moins de calculs."""
    xy = en_km(medecins["lon"], medecins["lat"])
    cle = np.floor(xy / pas_km).astype(np.int64)
    g = pd.DataFrame({"cx": cle[:, 0], "cy": cle[:, 1], "x": xy[:, 0], "y": xy[:, 1]})
    return g.groupby(["cx", "cy"]).agg(x=("x", "mean"), y=("y", "mean"), medecins=("x", "size")).reset_index(drop=True)


def e2sfca_paires(i: np.ndarray, j: np.ndarray, w: np.ndarray, population: np.ndarray, offre: np.ndarray) -> np.ndarray:
    """E2SFCA sur une liste de paires (commune i, lieu de soins j) pondérées par w (distance ou temps de trajet).
    Retourne A_i en médecins pour 10 000 habitants."""
    demande = np.bincount(j, weights=population[i] * w, minlength=len(offre))
    r = np.divide(offre, demande, out=np.zeros(len(offre), float), where=demande > 0)
    return np.bincount(i, weights=r[j] * w, minlength=len(population)) * 1e4


def paires_proches(pop_xy: np.ndarray, offre_xy: np.ndarray, portee: float = PORTEE) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Toutes les paires (commune, lieu de soins) à moins de `portee` km, avec leur distance."""
    paires = cKDTree(pop_xy).query_ball_point(offre_xy, r=portee)
    j = np.repeat(np.arange(len(offre_xy)), [len(p) for p in paires])
    i = np.concatenate([np.asarray(p, dtype=np.int64) for p in paires]) if len(j) else np.array([], dtype=np.int64)
    return i, j, np.linalg.norm(pop_xy[i] - offre_xy[j], axis=1)


def e2sfca(pop_xy: np.ndarray, population: np.ndarray, offre_xy: np.ndarray, offre: np.ndarray) -> np.ndarray:
    """Retourne A_i, en médecins pour 10 000 habitants, pour chaque point de population (distances à vol d'oiseau)."""
    i, j, d = paires_proches(pop_xy, offre_xy)
    return e2sfca_paires(i, j, poids(d), population, offre)


def niveau(rapport: np.ndarray) -> np.ndarray:
    return np.select([rapport < s for s, _ in NIVEAUX], [n for _, n in NIVEAUX], default="bien dotée")


def calculer(communes: pd.DataFrame, medecins: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    c = communes.copy()
    c_xy = en_km(c["lon"], c["lat"])
    offre = regrouper_offre(medecins)
    o_xy = offre[["x", "y"]].to_numpy()
    c["acces_2sfca"] = e2sfca(c_xy, c["population"].to_numpy(float), o_xy, offre["medecins"].to_numpy(float))
    if "population_standardisee" in c:
        # demande pondérée par les besoins de soins selon l'âge (population standardisée publiée par la DREES)
        std = c["population_standardisee"].fillna(c["population"]).to_numpy(float)
        c["acces_2sfca_age"] = e2sfca(c_xy, std, o_xy, offre["medecins"].to_numpy(float))
    c["distance_medecin_km"] = cKDTree(o_xy).query(c_xy)[0]
    c["medecins_commune"] = c["code_commune"].map(medecins["code_commune"].value_counts()).fillna(0).astype(int)
    c["densite_commune"] = np.where(c["population"] > 0, c["medecins_commune"] / c["population"].clip(lower=1) * 1e4, np.nan)
    national = len(medecins) / c["population"].sum() * 1e4
    c["rapport_national"] = c["acces_2sfca"] / national
    c["niveau"] = niveau(c["rapport_national"].to_numpy())
    p = c["population"].sum()
    resume = {
        "medecins": int(len(medecins)), "communes": int(len(c)), "population": int(p),
        "densite_nationale": round(national, 2),
        "moyenne_ponderee_2sfca": round(float(np.average(c["acces_2sfca"], weights=c["population"])), 2),
        "population_par_niveau": {n: int(c.loc[c["niveau"] == n, "population"].sum()) for _, n in NIVEAUX},
        "part_population_par_niveau": {n: round(float(c.loc[c["niveau"] == n, "population"].sum() / p), 4) for _, n in NIVEAUX},
        "population_a_plus_de_10_km": int(c.loc[c["distance_medecin_km"] > 10, "population"].sum()),
        "communes_sans_medecin": int((c["medecins_commune"] == 0).sum()),
        "communes_sans_medecin_mais_bien_desservies": int(((c["medecins_commune"] == 0) & (c["rapport_national"] >= 0.75)).sum()),
        "communes_avec_medecin_mais_sous_dotees": int(((c["medecins_commune"] > 0) & (c["rapport_national"] < 0.5)).sum()),
    }
    return c, resume


def par_departement(c: pd.DataFrame) -> pd.DataFrame:
    g = c.assign(pa=c["acces_2sfca"] * c["population"], tres=c["population"] * (c["rapport_national"] < 0.5),
                 loin=c["population"] * (c["distance_medecin_km"] > 10))
    d = g.groupby("dep").agg(population=("population", "sum"), medecins=("medecins_commune", "sum"), pa=("pa", "sum"),
                             tres=("tres", "sum"), loin=("loin", "sum"), communes=("code_commune", "size"))
    d["acces_2sfca"] = d["pa"] / d["population"]
    d["part_tres_sous_dotee"] = d["tres"] / d["population"]
    d["part_a_plus_de_10_km"] = d["loin"] / d["population"]
    return d.drop(columns=["pa", "tres", "loin"]).round(4).sort_values("acces_2sfca").reset_index()


def exporter(c: pd.DataFrame, d: pd.DataFrame, resume: dict) -> None:
    OUT.mkdir(exist_ok=True); DOCS.mkdir(exist_ok=True)
    cols = ["code_commune", "nom", "dep", "population", "medecins_commune", "acces_2sfca", "rapport_national", "niveau", "distance_medecin_km"]
    cols += [x for x in ("acces_2sfca_age", "lon", "lat") if x in c]
    c[cols].round(3).sort_values("code_commune").to_csv(OUT / "communes_acces.csv.gz", index=False)
    d.to_csv(OUT / "departements.csv", index=False)
    grandes = c[c["population"] >= 20000]
    resume["grandes_villes_les_moins_dotees"] = grandes.nsmallest(10, "acces_2sfca")[["nom", "dep", "population", "acces_2sfca"]].round(2).to_dict("records")
    resume["departements_les_moins_dotes"] = d.head(5)[["dep", "acces_2sfca", "part_tres_sous_dotee"]].to_dict("records")
    resume["departements_les_mieux_dotes"] = d.tail(5)[["dep", "acces_2sfca", "part_tres_sous_dotee"]].to_dict("records")
    (OUT / "resume.json").write_text(json.dumps(resume, ensure_ascii=False, indent=2))
    carte = {"colonnes": ["code", "nom", "dep", "lon", "lat", "pop", "med", "acces", "dist"],
             "communes": [[r.code_commune, r.nom, r.dep, round(r.lon, 4), round(r.lat, 4), int(r.population), int(r.medecins_commune),
                           round(r.acces_2sfca, 2), round(r.distance_medecin_km, 1)] for r in c.itertuples()],
             "departements": d.to_dict("records"), "resume": resume}
    (DOCS / "donnees.json").write_text(json.dumps(carte, ensure_ascii=False, separators=(",", ":")))


PARENTS = {"75": "75056", "69": "69123", "13": "13055"}


def commune_parente(code: pd.Series) -> pd.Series:
    """Arrondissements municipaux de Paris, Lyon et Marseille → code de la commune."""
    arr = code.str.match(r"^(751\d\d|6938\d|132\d\d)$")
    return code.where(~arr, code.str[:2].map(PARENTS))


def ajouter_demande_standardisee(communes: pd.DataFrame, apl: pd.DataFrame) -> pd.DataFrame:
    """Applique à chaque commune le rapport population standardisée / population de la DREES."""
    a = apl.dropna(subset=["population_standardisee", "population_apl"])
    ratio = (a["population_standardisee"] / a["population_apl"]).groupby(a["code_commune"]).first()
    r = communes["code_commune"].map(ratio).fillna(commune_parente(communes["code_commune"]).map(ratio))
    return communes.assign(population_standardisee=communes["population"] * r)


def main() -> None:
    communes = pd.read_csv(DATA / "communes.csv", dtype={"code_commune": str, "dep": str})
    medecins = pd.read_csv(DATA / "medecins.csv", dtype={"code_commune": str})
    if (DATA / "apl.csv").exists():
        apl = pd.read_csv(DATA / "apl.csv", dtype={"code_commune": str})
        if "population_standardisee" in apl:
            communes = ajouter_demande_standardisee(communes, apl)
    c, resume = calculer(communes, medecins)
    d = par_departement(c)
    exporter(c, d, resume)
    print(json.dumps(resume, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
