"""Prépare les données : carreaux de l'Insee et adresses des nuages de points LiDAR HD de la zone.

Zone d'étude : un rectangle de 2 km sur 4 km (Lambert-93, x de 892 à 894 km, y de 6 245 à
6 249 km), de Castellane et du Vieux-Port au sud jusqu'à la Belle de Mai et Saint-Mauront au nord.
Il traverse des quartiers de niveaux de vie très différents, dans le centre dense.

- Carreaux de 200 m de l'Insee (Filosofi 2021) : habitants, ménages, ménages pauvres.
  Seuls les carreaux entièrement dans la zone sont gardés (data/carreaux.geojson, WGS 84).
- Nuages de points LiDAR HD classés de l'IGN (.copc.laz, une dalle par km²) : leur adresse est
  lue dans le WFS de la Géoplateforme (data/dalles.json) ; le calcul les télécharge une à une.
"""

from __future__ import annotations

import io
import json
import re
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests

RACINE = Path(__file__).resolve().parent.parent
DATA = RACINE / "data"
ENTETES = {"User-Agent": "portfolio-ombre-lidar (github.com/FreeDAT/MyProjects)"}
WFS = "https://data.geopf.fr/wfs/ows"
URL_CARREAUX = "https://www.insee.fr/fr/statistiques/fichier/8735162/Filosofi2021_carreaux_200m_csv.zip"
ZONE_KM = (892, 6245, 894, 6249)      # x0, y0, x1, y1 en km Lambert-93
COUCHES_DALLES = ["IGNF_LIDAR-HD_METADONNEE:metadata", "IGNF_NUAGES-DE-POINTS-LIDAR-HD:dalle"]


def obtenir(url: str, params: dict | None = None, essais: int = 6, timeout=(30, 900)) -> requests.Response:
    for i in range(essais):
        try:
            r = requests.get(url, params=params, headers=ENTETES, timeout=timeout)
            r.raise_for_status()
            return r
        except requests.RequestException as erreur:
            if i == essais - 1:
                raise RuntimeError(f"{url} : {erreur}") from erreur
            time.sleep(8 * (i + 1))
    raise AssertionError


def dalles_de_la_zone() -> list[tuple[int, int]]:
    """Dalles d'un km, repérées par leur coin sud-ouest en km."""
    x0, y0, x1, y1 = ZONE_KM
    return [(i, j) for j in range(y0, y1) for i in range(x0, x1)]


def url_laz(proprietes: dict) -> str | None:
    """L'adresse du nuage dans les attributs d'une dalle du WFS (le nom de l'attribut varie)."""
    return next((v for v in proprietes.values() if isinstance(v, str) and v.lower().split("?")[0].endswith(".laz")), None)


def nom_attendu(url: str, i: int, j: int) -> bool:
    """Les fichiers IGN portent les km du coin nord-ouest : LHD_FXX_0892_6246_… pour la dalle (892, 6245)."""
    nom = url.split("/")[-1]
    return f"_{i:04d}_{j + 1:04d}_" in nom


def adresses_dalles() -> dict[str, str]:
    x0, y0, x1, y1 = (v * 1000 for v in ZONE_KM)
    trouvees: dict[str, str] = {}
    for couche in COUCHES_DALLES:
        try:
            r = obtenir(WFS, {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": couche, "OUTPUTFORMAT": "application/json",
                              "SRSNAME": "EPSG:2154", "BBOX": f"{x0 - 500},{y0 - 500},{x1 + 500},{y1 + 500},EPSG:2154", "COUNT": 200}, essais=2)
            entites = r.json().get("features", [])
        except (RuntimeError, ValueError) as erreur:
            print(couche, ":", erreur)
            continue
        print(couche, ":", len(entites), "dalles ; exemple :", {k: str(v)[:100] for k, v in (entites[0]["properties"] if entites else {}).items()})
        from shapely.geometry import shape

        for f in entites:
            u = url_laz(f.get("properties", {}))
            if not u or not f.get("geometry"):
                continue
            c = shape(f["geometry"]).centroid
            cle = (int(c.x // 1000), int(c.y // 1000)) if c.x > 1000 else None   # réponse en Lambert-93 attendue
            for i, j in dalles_de_la_zone():
                if (i, j) == cle or nom_attendu(u, i, j):
                    trouvees[f"{i}_{j}"] = u
        if len(trouvees) == len(dalles_de_la_zone()):
            break
    manquantes = [f"{i}_{j}" for i, j in dalles_de_la_zone() if f"{i}_{j}" not in trouvees]
    if manquantes:
        raise RuntimeError(f"dalles LiDAR sans adresse : {manquantes}")
    return trouvees


def carreaux() -> int:
    from pyproj import Transformer
    from shapely.geometry import Polygon, mapping

    vers_l93 = Transformer.from_crs(3035, 2154, always_xy=True)
    vers_wgs = Transformer.from_crs(3035, 4326, always_xy=True)
    x0, y0, x1, y1 = (v * 1000 for v in ZONE_KM)
    entites = []
    with zipfile.ZipFile(io.BytesIO(obtenir(URL_CARREAUX).content)) as z:
        for nom in [n for n in z.namelist() if n.lower().endswith(".csv")]:
            sep = ";" if b";" in z.open(nom).readline() else ","
            for ch in pd.read_csv(io.TextIOWrapper(z.open(nom), encoding="utf-8"), sep=sep, chunksize=500_000, dtype=str):
                ch.columns = [c.lower() for c in ch.columns]
                ch = ch[ch["idcar_200m"].str.startswith("CRS3035") & ch["lcog_geo"].fillna("").str.startswith("132")]
                for _, l in ch.iterrows():
                    n, e = map(float, re.search(r"N(\d+)E(\d+)", l["idcar_200m"]).groups())
                    coins = [(e, n), (e + 200, n), (e + 200, n + 200), (e, n + 200)]
                    l93 = [vers_l93.transform(*c) for c in coins]
                    if all(x0 <= x <= x1 and y0 <= y <= y1 for x, y in l93):
                        poly = Polygon([vers_wgs.transform(*c) for c in coins])
                        props = {"id": l["idcar_200m"], "habitants": float(l["ind"]), "menages": float(l["men"]), "menages_pauvres": float(l["men_pauv"]), "arrondissement": l["lcog_geo"][:5]}
                        entites.append({"type": "Feature", "properties": props, "geometry": mapping(poly)})
    (DATA / "carreaux.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": entites}), encoding="utf-8")
    return len(entites)


def main() -> None:
    DATA.mkdir(exist_ok=True)
    dalles = adresses_dalles()
    (DATA / "dalles.json").write_text(json.dumps(dalles, indent=1), encoding="utf-8")
    source = {"zone_km_l93": ZONE_KM, "dalles": len(dalles), "carreaux": carreaux(), "telecharge_le": time.strftime("%Y-%m-%d", time.gmtime())}
    (DATA / "source.json").write_text(json.dumps(source, indent=1), encoding="utf-8")
    print(json.dumps(source, indent=1))


if __name__ == "__main__":
    main()
