"""Points de collecte du verre à Paris, habitants desservis et verre produit.

- Colonnes à verre et stations Trilib' (Ville de Paris, open data)
- Habitants au carreau de 200 m (INSEE, Filosofi 2021), répartis entre les points de collecte à moins de 300 m
- Verre collecté par habitant et par an à Paris (dernière année publiée par la Ville)

Usage : python src/donnees.py
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from pyproj import Transformer
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PARIS = "https://opendata.paris.fr/api/explore/v2.1/catalog/datasets/{jeu}/exports/json"
JEUX = {"colonne à verre": "dechets-menagers-points-dapport-volontaire-colonnes-a-verre",
        "station Trilib'": "dechets-menagers-points-dapport-volontaire-stations-trilib"}
FILOSOFI = "https://www.insee.fr/fr/statistiques/fichier/8735162/Filosofi2021_carreaux_200m_csv.zip"
ENTETES = {"User-Agent": "Mozilla/5.0 (projet data open source)"}


def points() -> pd.DataFrame:
    lignes = []
    for type_point, jeu in JEUX.items():
        r = requests.get(PARIS.format(jeu=jeu), timeout=120, headers=ENTETES)
        r.raise_for_status()
        for x in r.json():
            gp = x.get("geo_point_2d") or {}
            if gp.get("lat") is None:
                continue
            etat = str(x.get("emplacement_statut") or x.get("statut") or x.get("etat") or "")
            if etat and re.search(r"hors|retir|supprim", etat, re.I):
                continue
            lignes.append({"type": type_point, "adresse": x.get("adr") or x.get("adresse"), "arrondissement": x.get("arrdt") or x.get("code_postal"),
                           "lon": gp["lon"], "lat": gp["lat"]})
    p = pd.DataFrame(lignes).drop_duplicates(["lon", "lat"]).reset_index(drop=True)
    print(p["type"].value_counts().to_string())
    return p


def verre_par_habitant() -> tuple[float, str]:
    url = PARIS.format(jeu="quantite-de-dechets-produits-et-tries-par-habitant-et-par-an")
    d = pd.DataFrame(requests.get(url, timeout=120, headers=ENTETES).json())
    v = d[d["type_de_dechets"].str.contains("verre", case=False)].sort_values("annee")
    return float(v["quantite"].iloc[-1]), str(v["annee"].iloc[-1])


def habitants_paris() -> pd.DataFrame:
    """Carreaux de 200 m de Paris (code commune 751xx) : centre en WGS84 et nombre d'habitants."""
    contenu = requests.get(FILOSOFI, timeout=600, headers=ENTETES).content
    morceaux = []
    with zipfile.ZipFile(io.BytesIO(contenu)) as z:
        for nom in [n for n in z.namelist() if n.lower().endswith(".csv")]:
            sep = ";" if b";" in z.open(nom).readline() else ","
            for ch in pd.read_csv(io.TextIOWrapper(z.open(nom), encoding="utf-8"), sep=sep, chunksize=500_000, dtype=str):
                ch.columns = [c.lower() for c in ch.columns]
                morceaux.append(ch[ch["lcog_geo"].astype(str).str.contains(r"751\d\d")][["idcar_200m", "ind"]])
    c = pd.concat(morceaux)
    ne = c["idcar_200m"].str.extract(r"N(\d+)E(\d+)").astype(float)
    lon, lat = Transformer.from_crs("EPSG:3035", "EPSG:4326", always_xy=True).transform(ne[1] + 100, ne[0] + 100)
    return pd.DataFrame({"lon": lon, "lat": lat, "habitants": pd.to_numeric(c["ind"], errors="coerce").fillna(0).to_numpy()})


def metres(lon, lat) -> np.ndarray:
    lon, lat = np.radians(np.asarray(lon, float)), np.radians(np.asarray(lat, float))
    return np.c_[lon * np.cos(np.radians(48.86)), lat] * 6371000


RAYON_M = 300          # un habitant va déposer son verre dans l'un des points à moins de 300 m de chez lui


def rattacher(points_: pd.DataFrame, carreaux: pd.DataFrame, rayon: float = RAYON_M) -> pd.Series:
    """Les habitants de chaque carreau de 200 m sont répartis entre les points situés à moins de `rayon` mètres de
    son centre, avec un poids inversement proportionnel à la distance (plus 50 m, pour ne pas tout donner à un point
    posé au centre du carreau) ; un carreau sans point à cette distance va au point le plus proche. Le rattachement
    au seul point le plus proche laisserait sans habitant un point sur sept là où les points sont plus serrés
    que la grille."""
    arbre = cKDTree(metres(points_["lon"], points_["lat"]))
    xy = metres(carreaux["lon"], carreaux["lat"])
    hab = carreaux["habitants"].to_numpy(float)
    total = np.zeros(len(points_))
    _, plus_proche = arbre.query(xy)
    for k, voisins in enumerate(arbre.query_ball_point(xy, rayon)):
        if not voisins:
            total[plus_proche[k]] += hab[k]
            continue
        d = np.linalg.norm(arbre.data[voisins] - xy[k], axis=1)
        w = 1 / (d + 50)
        total[voisins] += hab[k] * w / w.sum()
    return pd.Series(total, index=points_.index)


def main() -> None:
    DATA.mkdir(exist_ok=True)
    p = points()
    p["habitants"] = rattacher(p, habitants_paris()).round()
    kg, annee = verre_par_habitant()
    p["kg_par_jour"] = p["habitants"] * kg / 365
    p.to_csv(DATA / "points.csv", index=False)
    (DATA / "parametres.json").write_text(json.dumps({"kg_verre_par_habitant_an": kg, "annee": annee,
                                                      "habitants": float(p["habitants"].sum()), "points": len(p)}))
    print(f"{len(p)} points, {p['habitants'].sum():,.0f} habitants, {kg} kg de verre par habitant ({annee})")


if __name__ == "__main__":
    main()
