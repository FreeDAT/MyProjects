"""Données du jumeau soleil et chaleur : un carré de 1,2 km autour de Saint-Mauront et de la Belle de Mai (Marseille 3e).

Le quartier est choisi à partir du projet « îlots de chaleur » : c'est la fenêtre de 1,2 km la plus chaude et la plus
modeste de Marseille (température de surface et niveau de vie au carreau de 200 m).

- IGN, LiDAR HD : modèle numérique de surface (bâtiments et arbres compris), de terrain et de hauteur, à 1 m.
- IGN, BD TOPO : bâtiments (hauteur, usage, logements).
- PVGIS (Commission européenne) : année météorologique type heure par heure (rayonnement direct et diffus,
  température) et production photovoltaïque de référence.
- Landsat 8 et 9 (Planetary Computer) : température de surface des étés 2022 à 2025.
- Insee, Filosofi 2021 : habitants au carreau de 200 m.

Usage : python src/donnees.py
"""
from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
COEUR = (892800.0, 6248700.0, 894000.0, 6249900.0)        # Lambert-93, 1,2 km de côté
MARGE = 200.0                                             # m de contexte pour les ombres portées
ZONE = (COEUR[0] - MARGE, COEUR[1] - MARGE, COEUR[2] + MARGE, COEUR[3] + MARGE)
RES = 1.0
WMS = "https://data.geopf.fr/wms-r"
WFS = "https://data.geopf.fr/wfs/ows"
COUCHES = {"mns": "IGNF_LIDAR-HD_MNS_ELEVATION.ELEVATIONGRIDCOVERAGE.LAMB93",
           "mnt": "IGNF_LIDAR-HD_MNT_ELEVATION.ELEVATIONGRIDCOVERAGE.LAMB93",
           "mnh": "IGNF_LIDAR-HD_MNH_ELEVATION.ELEVATIONGRIDCOVERAGE.LAMB93"}
PVGIS = "https://re.jrc.ec.europa.eu/api/v5_3"
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
URL_CARREAUX = "https://www.insee.fr/fr/statistiques/fichier/8735162/Filosofi2021_carreaux_200m_csv.zip"
ENTETES = {"User-Agent": "Mozilla/5.0 (projet data open source)"}
VERS_WGS = Transformer.from_crs("EPSG:2154", "EPSG:4326", always_xy=True)


def centre_wgs() -> tuple[float, float]:
    lon, lat = VERS_WGS.transform((COEUR[0] + COEUR[2]) / 2, (COEUR[1] + COEUR[3]) / 2)
    return float(lat), float(lon)


def obtenir(url: str, params: dict | None = None, timeout: float = 300, essais: int = 5) -> requests.Response:
    for k in range(essais):
        try:
            r = requests.get(url, params=params, timeout=timeout, headers=ENTETES)
            if r.status_code == 200:
                return r
            print("HTTP", r.status_code, url[:80], r.text[:150])
        except requests.RequestException as e:
            print("erreur réseau :", type(e).__name__)
        time.sleep(5 * (k + 1))
    raise RuntimeError(f"échec : {url[:120]}")


def lidar() -> None:
    n = int((ZONE[2] - ZONE[0]) / RES)
    for nom, couche in COUCHES.items():
        f = DATA / f"{nom}.npy"
        if f.exists():
            continue
        r = obtenir(WMS, {"SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap", "LAYERS": couche, "STYLES": "", "CRS": "EPSG:2154",
                          "BBOX": ",".join(map(str, ZONE)), "WIDTH": n, "HEIGHT": n, "FORMAT": "image/x-bil;bits=32"})
        z = np.frombuffer(r.content, dtype="<f4").reshape(n, n).copy()
        z[(z < -100) | (z > 5000)] = np.nan
        np.save(f, z)
        print(f"{nom} : {np.nanmin(z):.1f} à {np.nanmax(z):.1f} m, {np.isnan(z).mean():.2%} sans valeur")


def batiments() -> None:
    f = DATA / "batiments.geojson"
    if f.exists():
        return
    out, debut = [], 0
    while True:
        j = obtenir(WFS, {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": "BDTOPO_V3:batiment",
                          "outputFormat": "application/json", "srsName": "EPSG:2154", "BBOX": ",".join(map(str, ZONE)) + ",EPSG:2154",
                          "count": 5000, "startIndex": debut}).json()
        out += [{"type": "Feature", "geometry": x["geometry"], "properties": {k: x["properties"].get(k) for k in (
            "cleabs", "usage_1", "hauteur", "nombre_de_logements", "nombre_d_etages", "materiaux_de_la_toiture")}} for x in j["features"]]
        if len(j["features"]) < 5000:
            break
        debut += 5000
    f.write_text(json.dumps({"type": "FeatureCollection", "features": out}))
    print(f"{len(out)} bâtiments")


def meteo() -> None:
    lat, lon = centre_wgs()
    f = DATA / "tmy.csv"
    if not f.exists():
        j = obtenir(f"{PVGIS}/tmy", {"lat": round(lat, 4), "lon": round(lon, 4), "outputformat": "json", "usehorizon": 1}).json()
        d = pd.DataFrame(j["outputs"]["tmy_hourly"])
        d.to_csv(f, index=False)
        print(f"année type : {len(d)} heures, rayonnement global {d['G(h)'].sum() / 1000:.0f} kWh/m²")
    f = DATA / "pvgis_reference.json"
    if not f.exists():
        ref = {}
        for nom, angle in (("horizontal", 0), ("incline_30", 30)):
            j = obtenir(f"{PVGIS}/PVcalc", {"lat": round(lat, 4), "lon": round(lon, 4), "peakpower": 1, "loss": 14, "angle": angle,
                                            "aspect": 0, "outputformat": "json"}).json()
            ref[nom] = j["outputs"]["totals"]["fixed"]
        f.write_text(json.dumps(ref, indent=1))


def landsat() -> None:
    """Température de surface des étés 2022 à 2025 sur une grille de 30 m en Lambert-93, écart à la médiane du
    carré pour chaque scène, puis moyenne des écarts."""
    f = DATA / "lst.npy"
    if f.exists():
        return
    import planetary_computer
    import pystac_client
    import rasterio
    from rasterio.warp import transform as rtransform
    lo0, la0 = VERS_WGS.transform(ZONE[0], ZONE[1])
    lo1, la1 = VERS_WGS.transform(ZONE[2], ZONE[3])
    cat = pystac_client.Client.open(STAC, modifier=planetary_computer.sign_inplace)
    items = []
    for a in (2022, 2023, 2024, 2025):
        items += list(cat.search(collections=["landsat-c2-l2"], bbox=[lo0, la0, lo1, la1], datetime=f"{a}-06-15/{a}-08-31",
                                 query={"eo:cloud_cover": {"lt": 20}, "platform": {"in": ["landsat-8", "landsat-9"]}}).items())
    n = int((ZONE[2] - ZONE[0]) / 30)
    cx = ZONE[0] + 15 + 30 * np.arange(n)
    cy = ZONE[3] - 15 - 30 * np.arange(n)
    gx, gy = np.meshgrid(cx, cy)
    ecarts = []
    for it in items:
        try:
            with rasterio.open(it.assets["lwir11"].href) as st, rasterio.open(it.assets["qa_pixel"].href) as qa:
                xs, ys = rtransform("EPSG:2154", st.crs, gx.ravel().tolist(), gy.ravel().tolist())
                pts = list(zip(xs, ys))
                t = np.array([v[0] for v in st.sample(pts)], float).reshape(n, n)
                q = np.array([v[0] for v in qa.sample(pts)], np.int64).reshape(n, n)
        except Exception as e:
            print("scène ignorée :", it.id, type(e).__name__)
            continue
        ok = (t > 0) & ((q & ((1 << 1) | (1 << 3) | (1 << 4) | (1 << 5))) == 0)
        if ok.mean() < 0.8:
            continue
        lst = np.where(ok, t * 0.00341802 + 149.0 - 273.15, np.nan)
        ecarts.append(lst - np.nanmedian(lst))
        print(it.id, f"médiane {np.nanmedian(lst):.1f} °C")
    if not ecarts:
        raise RuntimeError("aucune scène Landsat exploitable")
    np.save(f, np.nanmean(np.array(ecarts), axis=0).astype(np.float32))
    (DATA / "lst_meta.json").write_text(json.dumps({"scenes": len(ecarts)}))


def carreaux() -> None:
    cible = DATA / "carreaux.csv"
    if cible.exists():
        return
    f = DATA / "filosofi2021_200m.zip"
    if not f.exists():
        f.write_bytes(obtenir(URL_CARREAUX, timeout=900).content)
    vers = Transformer.from_crs("EPSG:2154", "EPSG:3035", always_xy=True)
    xs, ys = vers.transform([ZONE[0], ZONE[2], ZONE[0], ZONE[2]], [ZONE[1], ZONE[1], ZONE[3], ZONE[3]])
    morceaux = []
    with zipfile.ZipFile(f) as z:
        for nom in [n for n in z.namelist() if n.lower().endswith(".csv")]:
            sep = ";" if b";" in z.open(nom).readline() else ","
            for ch in pd.read_csv(io.TextIOWrapper(z.open(nom), encoding="utf-8"), sep=sep, chunksize=500_000, dtype=str):
                ch.columns = [c.lower() for c in ch.columns]
                ch = ch[ch["idcar_200m"].str.startswith("CRS3035")]
                ne = ch["idcar_200m"].str.extract(r"N(\d+)E(\d+)").astype(float)
                dedans = (ne[1] >= min(xs) - 200) & (ne[1] <= max(xs)) & (ne[0] >= min(ys) - 200) & (ne[0] <= max(ys))
                morceaux.append(pd.DataFrame({"x3035": ne.loc[dedans, 1], "y3035": ne.loc[dedans, 0],
                                              "pop": pd.to_numeric(ch.loc[dedans, "ind"], errors="coerce")}))
    pd.concat(morceaux, ignore_index=True).dropna().to_csv(cible, index=False)


def main() -> None:
    DATA.mkdir(exist_ok=True)
    lidar()
    batiments()
    meteo()
    landsat()
    carreaux()


if __name__ == "__main__":
    main()
