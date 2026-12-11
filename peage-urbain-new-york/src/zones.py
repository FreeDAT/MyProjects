"""Zones de taxi de New York, zone de péage et carte.

1. Table des 265 zones de taxi (arrondissement, nom).
2. Zone de péage (Manhattan au sud de la 60e rue, incluse) : déduite des données elles-mêmes. Depuis le
   5 janvier 2025, chaque trajet qui entre dans la zone, en sort ou la traverse paie un péage par trajet. Un trajet
   qui commence et finit dans la même zone de taxi ne paie que si cette zone est dans la zone de péage : la part
   de ces trajets internes qui paient classe chaque zone sans ambiguïté. La liste obtenue est comparée à une
   liste établie à la main d'après la carte de la MTA.
3. Catégories utilisées partout : Z (zone de péage), M (reste de Manhattan), B (Brooklyn, Queens, Bronx,
   Staten Island), A (aéroports JFK, LaGuardia, Newark), X (inconnu).
4. Contours des zones simplifiés en GeoJSON pour la carte du tableau de bord.

Usage : python src/zones.py
"""
from __future__ import annotations

import io
import json
import tempfile
import zipfile
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import requests
import shapefile
from pyproj import CRS, Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform

ROOT = Path(__file__).resolve().parents[1]
OUT, DOCS = ROOT / "outputs", ROOT / "docs"
BASE = "https://d37ci6vzurychx.cloudfront.net"
LOOKUP, FORMES = f"{BASE}/misc/taxi_zone_lookup.csv", f"{BASE}/misc/taxi_zones.zip"
MOIS_DETECTION = ["2025-03", "2025-04", "2025-05"]
AEROPORTS = {1, 132, 138}
# d'après la carte de la MTA (Manhattan au sud de la 60e rue) : sert de contrôle de la détection
ZONE_PEAGE_CARTE = {4, 12, 13, 45, 48, 50, 68, 79, 87, 88, 90, 100, 107, 113, 114, 125, 137, 144, 148, 158, 161, 162, 163,
                    164, 170, 186, 209, 211, 224, 229, 230, 231, 232, 233, 234, 246, 249, 261}
ENTETES = {"User-Agent": "Mozilla/5.0 (projet data open source)"}


def _get(url: str) -> bytes:
    r = requests.get(url, timeout=300, headers=ENTETES)
    r.raise_for_status()
    return r.content


def parts_internes(fichiers: list[str]) -> pd.DataFrame:
    """Par zone : trajets internes (départ = arrivée) et part de ceux qui paient le péage."""
    con = duckdb.connect()
    liste = ", ".join(f"'{f}'" for f in fichiers)
    return con.execute(f"""
        SELECT TRY_CAST(PULocationID AS INTEGER) AS id, count(*) AS n_intra,
               avg(CASE WHEN coalesce(cbd_congestion_fee, 0) > 0 THEN 1.0 ELSE 0.0 END) AS part_peage_intra
        FROM read_parquet([{liste}], union_by_name = true)
        WHERE PULocationID = DOLocationID GROUP BY 1
    """).fetchdf()


def categories(lookup: pd.DataFrame, internes: pd.DataFrame | None, seuil: float = 0.5, n_min: int = 30) -> pd.DataFrame:
    z = lookup.rename(columns={"LocationID": "id", "Borough": "arrondissement", "Zone": "zone"})[["id", "arrondissement", "zone"]]
    if internes is not None and len(internes):
        z = z.merge(internes, on="id", how="left")
        mesure = z["n_intra"].fillna(0) >= n_min
        dans = np.where(mesure, z["part_peage_intra"].fillna(0) >= seuil, z["id"].isin(ZONE_PEAGE_CARTE))
    else:                                       # pas de données de 2025 : liste établie d'après la carte
        z["n_intra"], z["part_peage_intra"] = np.nan, np.nan
        dans = z["id"].isin(ZONE_PEAGE_CARTE).to_numpy()
    manhattan = z["arrondissement"].eq("Manhattan").to_numpy()
    z["cat"] = np.select([z["id"].isin(AEROPORTS), manhattan & dans, manhattan,
                          z["arrondissement"].isin(["Brooklyn", "Queens", "Bronx", "Staten Island"])], ["A", "Z", "M", "B"], "X")
    z["liste_carte"] = z["id"].isin(ZONE_PEAGE_CARTE)
    return z


def geojson(zones: pd.DataFrame, contenu_zip: bytes, tolerance: float = 0.0003) -> dict:
    with tempfile.TemporaryDirectory() as d:
        zipfile.ZipFile(io.BytesIO(contenu_zip)).extractall(d)
        shp = next(Path(d).rglob("*.shp"))
        prj = shp.with_suffix(".prj")
        crs = CRS.from_wkt(prj.read_text()) if prj.exists() else CRS.from_epsg(2263)
        vers_wgs84 = Transformer.from_crs(crs, 4326, always_xy=True).transform
        lecteur = shapefile.Reader(str(shp))
        champs = [f[0] for f in lecteur.fields[1:]]
        infos = zones.set_index("id")
        features = []
        for rec in lecteur.shapeRecords():
            attr = dict(zip(champs, rec.record))
            zid = int(attr.get("LocationID") or attr.get("OBJECTID"))
            geom = transform(vers_wgs84, shape(rec.shape.__geo_interface__)).simplify(tolerance, preserve_topology=True)
            g = mapping(geom)
            g = json.loads(json.dumps(g), parse_float=lambda x: round(float(x), 5))
            features.append({"type": "Feature", "geometry": g,
                             "properties": {"id": zid, "zone": infos.at[zid, "zone"] if zid in infos.index else attr.get("zone"),
                                            "cat": infos.at[zid, "cat"] if zid in infos.index else "X"}})
    return {"type": "FeatureCollection", "features": features}


def main() -> None:
    OUT.mkdir(exist_ok=True)
    DOCS.mkdir(exist_ok=True)
    lookup = pd.read_csv(io.BytesIO(_get(LOOKUP)))
    internes = None
    with tempfile.TemporaryDirectory() as d:
        fichiers = []
        for m in MOIS_DETECTION:
            try:
                f = Path(d) / f"yellow_{m}.parquet"
                f.write_bytes(_get(f"{BASE}/trip-data/yellow_tripdata_{m}.parquet"))
                fichiers.append(str(f))
            except Exception as e:
                print(f"Mois {m} indisponible pour la détection : {e}")
        if fichiers:
            internes = parts_internes(fichiers)
    z = categories(lookup, internes)
    z.to_csv(OUT / "zones.csv", index=False)
    detectee, carte = set(z.loc[z["cat"] == "Z", "id"]), ZONE_PEAGE_CARTE
    controle = {"zones_detectees": len(detectee), "zones_liste_carte": len(carte),
                "detectees_hors_liste": sorted(detectee - carte), "liste_non_detectees": sorted(carte - detectee),
                "part_peage_intra_zone_peage": float(z.loc[z["cat"] == "Z", "part_peage_intra"].median()),
                "part_peage_intra_hors_zone": float(z.loc[z["cat"].isin(["M", "B"]), "part_peage_intra"].median())}
    (OUT / "zones_controle.json").write_text(json.dumps(controle, ensure_ascii=False, indent=1))
    print(json.dumps(controle, ensure_ascii=False))
    print(z.loc[z["id"].isin((detectee ^ carte))].to_string())
    try:
        (DOCS / "zones.geojson").write_text(json.dumps(geojson(z, _get(FORMES)), separators=(",", ":")))
    except Exception as e:
        print(f"Carte des zones indisponible : {e}")


if __name__ == "__main__":
    main()
