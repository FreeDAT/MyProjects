"""Télécharge les données publiques du projet : relief, bâtiments, IRIS et cours d'eau de Marseille.

- Modèle numérique de terrain LiDAR HD de l'IGN (sol nu), lu au pas de 5 m par le WMS-R de la
  Géoplateforme (valeurs d'altitude en flottants), sur Marseille et 2 km autour : les collines
  d'Allauch ou de l'Étoile versent vers la ville. Écrit en GeoTIFF Lambert-93 (data/mnt_5m.tif).
- Bâtiments du cadastre Etalab des seize arrondissements.
- Contours des IRIS (Géoplateforme) et population 2021 par IRIS (Insee).
- Tronçons hydrographiques de la BD TOPO (WFS), pour vérifier les talwegs calculés.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import time
import zipfile
from pathlib import Path

import numpy as np
import requests

RACINE = Path(__file__).resolve().parent.parent
DATA = RACINE / "data"
CODES = [f"132{i:02d}" for i in range(1, 17)]
ENTETES = {"User-Agent": "portfolio-ruissellement (github.com/FreeDAT/MyProjects)"}

WMS = "https://data.geopf.fr/wms-r"
COUCHE_MNT = "IGNF_LIDAR-HD_MNT_ELEVATION.ELEVATIONGRIDCOVERAGE.LAMB93"
WFS = "https://data.geopf.fr/wfs/ows"
CONTOUR = "https://geo.api.gouv.fr/communes/13055?format=geojson&geometry=contour"
CADASTRE = "https://cadastre.data.gouv.fr/data/etalab-cadastre/latest/geojson/communes/13/{code}/cadastre-{code}-batiments.json.gz"
POP_IRIS = "https://www.insee.fr/fr/statistiques/fichier/8268806/base-ic-evol-struct-pop-2021_csv.zip"
WFS_IRIS = (
    "https://data.geopf.fr/wfs/ows?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=STATISTICALUNITS.IRIS:contours_iris"
    "&OUTPUTFORMAT=application/json&SRSNAME=CRS:84&CQL_FILTER=code_insee%3D%27{code}%27"
)

PAS = 5.0          # m
TUILE = 5000.0     # m : 1 000 pixels par requête
MARGE = 2000.0     # m autour de la commune
NODATA = -9999.0


def obtenir(url: str, params: dict | None = None, essais: int = 6) -> requests.Response:
    for i in range(essais):
        try:
            r = requests.get(url, params=params, headers=ENTETES, timeout=(30, 600))
            r.raise_for_status()
            return r
        except requests.RequestException as erreur:
            if i == essais - 1:
                raise RuntimeError(f"{url} : {erreur}") from erreur
            time.sleep(10 * (i + 1))
    raise AssertionError


def emprise_l93() -> tuple[float, float, float, float]:
    """Rectangle Lambert-93 de la commune, élargi de MARGE et calé sur la grille des tuiles."""
    from pyproj import Transformer
    from shapely.geometry import shape
    from shapely.ops import transform

    vers = Transformer.from_crs(4326, 2154, always_xy=True).transform
    x0, y0, x1, y1 = transform(vers, shape(obtenir(CONTOUR).json()["geometry"])).bounds
    cal = lambda v, f: f(v / TUILE) * TUILE  # noqa: E731
    return cal(x0 - MARGE, np.floor), cal(y0 - MARGE, np.floor), cal(x1 + MARGE, np.ceil), cal(y1 + MARGE, np.ceil)


def tuile_mnt(x0: float, y0: float) -> np.ndarray:
    n = int(TUILE / PAS)
    r = obtenir(WMS, {"SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap", "LAYERS": COUCHE_MNT, "STYLES": "", "CRS": "EPSG:2154",
                      "BBOX": f"{x0},{y0},{x0 + TUILE},{y0 + TUILE}", "WIDTH": n, "HEIGHT": n, "FORMAT": "image/x-bil;bits=32"})
    if "bil" not in r.headers.get("content-type", ""):
        raise RuntimeError(f"réponse inattendue du WMS : {r.text[:200]}")
    z = np.frombuffer(r.content, dtype="<f4").reshape(n, n).astype("float32")
    z[(z < -100) | (z > 3000)] = NODATA   # mer et absence de donnée
    return z


def mnt() -> dict:
    import rasterio
    from rasterio.transform import from_origin

    x0, y0, x1, y1 = emprise_l93()
    nx, ny = int((x1 - x0) / TUILE), int((y1 - y0) / TUILE)
    n = int(TUILE / PAS)
    grille = np.full((ny * n, nx * n), NODATA, dtype="float32")
    for j in range(ny):
        for i in range(nx):
            z = tuile_mnt(x0 + i * TUILE, y0 + j * TUILE)
            grille[(ny - 1 - j) * n:(ny - j) * n, i * n:(i + 1) * n] = z
    with rasterio.open(DATA / "mnt_5m.tif", "w", driver="GTiff", height=grille.shape[0], width=grille.shape[1], count=1, dtype="float32",
                       crs="EPSG:2154", transform=from_origin(x0, y1, PAS, PAS), nodata=NODATA, compress="deflate") as f:
        f.write(grille, 1)
    valides = grille != NODATA
    return {"emprise_l93": [x0, y0, x1, y1], "pas_m": PAS, "cellules": int(grille.size), "cellules_valides": int(valides.sum()),
            "altitude_min": float(grille[valides].min()), "altitude_max": float(grille[valides].max())}


def batiments() -> int:
    entites = []
    for code in CODES:
        brut = obtenir(CADASTRE.format(code=code, couche="batiments")).content
        for i, f in enumerate(json.loads(gzip.decompress(brut) if brut[:2] == b"\x1f\x8b" else brut)["features"]):
            if f.get("geometry"):
                entites.append({"type": "Feature", "properties": {"id": f"{code}-B{i:06d}"}, "geometry": f["geometry"]})
    (DATA / "batiments.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": entites}), encoding="utf-8")
    return len(entites)


def iris() -> int:
    entites = []
    for code in CODES:
        for f in obtenir(WFS_IRIS.format(code=code)).json()["features"]:
            p = f["properties"]
            entites.append({"type": "Feature", "properties": {"code_iris": p["code_iris"], "nom_iris": p["nom_iris"]}, "geometry": f["geometry"]})
    (DATA / "iris.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": entites}, ensure_ascii=False), encoding="utf-8")
    z = zipfile.ZipFile(io.BytesIO(obtenir(POP_IRIS).content))
    nom = next(n for n in z.namelist() if n.lower().endswith(".csv"))
    with (DATA / "iris.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["code_iris", "population"])
        for l in csv.DictReader(io.StringIO(z.read(nom).decode("utf-8-sig")), delimiter=";"):
            if l["IRIS"].startswith("132"):
                w.writerow([l["IRIS"], l["P21_POP"]])
    return len(entites)


def cours_d_eau(emprise: list[float]) -> int:
    """Tronçons hydrographiques BD TOPO de l'emprise (paginés), en WGS 84."""
    x0, y0, x1, y1 = emprise
    entites, debut = [], 0
    while True:
        r = obtenir(WFS, {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": "BDTOPO_V3:troncon_hydrographique",
                          "OUTPUTFORMAT": "application/json", "SRSNAME": "CRS:84", "BBOX": f"{x0},{y0},{x1},{y1},EPSG:2154", "COUNT": 5000, "STARTINDEX": debut}).json()
        fs = r.get("features", [])
        for f in fs:
            p = f.get("properties", {})
            entites.append({"type": "Feature", "properties": {"nom": p.get("cpx_toponyme_de_cours_d_eau") or p.get("toponyme") or "", "position": p.get("position_par_rapport_au_sol"), "persistance": p.get("persistance")}, "geometry": f["geometry"]})
        if len(fs) < 5000:
            break
        debut += 5000
    (DATA / "cours_eau.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": entites}, ensure_ascii=False), encoding="utf-8")
    return len(entites)


def main() -> None:
    DATA.mkdir(exist_ok=True)
    source = {"mnt": mnt()}
    source.update({"batiments": batiments(), "iris": iris(), "cours_eau": cours_d_eau(source["mnt"]["emprise_l93"]), "telecharge_le": time.strftime("%Y-%m-%d", time.gmtime())})
    (DATA / "source.json").write_text(json.dumps(source, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(source, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
