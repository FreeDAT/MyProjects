"""Données du jumeau numérique de Marseille : toute la commune, 240 km², seize arrondissements.

Deux étapes, lancées séparément pour pouvoir les mettre en cache :

    python src/donnees.py sources     # fichiers légers : Insee, relief, météo, Landsat, transports, espaces verts, emplois
    python src/donnees.py tuiles      # LiDAR HD et bâtiments, tuile d'un kilomètre par tuile

Sources
- IGN, LiDAR HD : modèle numérique de surface (toits et arbres compris) et de hauteur, au pas d'un mètre.
- IGN, BD ORTHO infrarouge couleur : indice de végétation au mètre, pour séparer un arbre d'un mât, l'herbe du bitume.
- IGN, BD TOPO : bâtiments (emprise, usage, logements, hauteur), arrondissements.
- IGN, RGE ALTI : relief à 50 m jusqu'à 15 km autour de la ville, pour l'horizon lointain (collines).
- Insee, Filosofi 2021 : habitants, âges et revenus au carreau de 200 m.
- Insee, Sirene : établissements employeurs géolocalisés et leur tranche d'effectifs.
- PVGIS (Commission européenne) : année météorologique type, heure par heure.
- Landsat 8 et 9 (Planetary Computer) : température de surface des étés 2022 à 2025.
- RTM (transport.data.gouv.fr) : horaires théoriques au format GTFS.
- OpenStreetMap (Overpass) : parcs, jardins publics et espaces naturels.

Chaque tuile LiDAR est gardée sous forme compacte (entiers de 16 bits, au décimètre) : 1,4 km de côté, soit le kilomètre de
la tuile et 200 m de marge pour les ombres portées par les voisins.
"""
from __future__ import annotations

import gzip
import io
import json
import os
import re
import sys
import time
import traceback
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from pyproj import Transformer
from shapely.geometry import LineString, Polygon, box, mapping, shape
from shapely.ops import polygonize, transform as stransform, unary_union

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SOURCES, RASTERS, BATI = DATA / "sources", DATA / "rasters", DATA / "bati"
CODE_COMMUNE = "13055"
CENTRE = (43.2965, 5.3698)                       # Vieux-Port, pour l'année météorologique type
COTE, HALO, RES = 1000, 200, 1.0                 # m
N = int((COTE + 2 * HALO) / RES)                 # pixels par côté d'une tuile avec sa marge
SANS = 65535                                     # valeur « sans donnée » des rasters compacts
WMS = "https://data.geopf.fr/wms-r"
WFS = "https://data.geopf.fr/wfs/ows"
COUCHE_MNH = "IGNF_LIDAR-HD_MNH_ELEVATION.ELEVATIONGRIDCOVERAGE.LAMB93"
COUCHE_MNS = "IGNF_LIDAR-HD_MNS_ELEVATION.ELEVATIONGRIDCOVERAGE.LAMB93"
COUCHE_RELIEF = "ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES"
COUCHE_IRC = "ORTHOIMAGERY.ORTHOPHOTOS.IRC"       # orthophoto infrarouge couleur : proche infrarouge, rouge, vert
INCONNU = -128                                   # indice de végétation absent (pas d'image)
RES_RELIEF, MARGE_RELIEF = 50.0, 15_000.0
URL_CARREAUX = "https://www.insee.fr/fr/statistiques/fichier/8735162/Filosofi2021_carreaux_200m_csv.zip"
PVGIS = "https://re.jrc.ec.europa.eu/api/v5_3"
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
API_TRANSPORT = "https://transport.data.gouv.fr/api/datasets"
API_SIRENE = "https://www.data.gouv.fr/api/1/datasets/5b7ffc618b4c4169d30727e0/"
API_SIRENE_GEO = "https://www.data.gouv.fr/api/1/datasets/61d5e2d372a52d9f9411ff88/"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
            "https://overpass.private.coffee/api/interpreter"]
URL_PBF = "https://download.geofabrik.de/europe/france/provence-alpes-cote-d-azur-latest.osm.pbf"
ENTETES = {"User-Agent": "Mozilla/5.0 (projet data open source)"}
VERS_L93 = Transformer.from_crs("EPSG:4326", "EPSG:2154", always_xy=True)
VERS_WGS = Transformer.from_crs("EPSG:2154", "EPSG:4326", always_xy=True)
PROPRIETES = ["cleabs", "nature", "usage_1", "usage_2", "construction_legere", "etat_de_l_objet", "date_d_apparition",
              "nombre_de_logements", "nombre_d_etages", "materiaux_de_la_toiture", "hauteur", "altitude_minimale_sol",
              "altitude_maximale_toit"]
COLONNES_INSEE = ["idcar_200m", "idcar_1km", "i_est_200", "lcog_geo", "ind", "men", "men_pauv", "men_1ind", "men_5ind", "men_prop",
                  "men_fmp", "ind_snv", "men_surf", "men_coll", "men_mais", "log_av45", "log_45_70", "log_70_90", "log_ap90", "log_inc",
                  "log_soc", "ind_0_3", "ind_4_5", "ind_6_10", "ind_11_17", "ind_18_24", "ind_25_39", "ind_40_54", "ind_55_64",
                  "ind_65_79", "ind_80p"]
# milieu, bas et haut de chaque tranche d'effectifs salariés du répertoire Sirene
TRANCHES = {"01": (1, 2), "02": (3, 5), "03": (6, 9), "11": (10, 19), "12": (20, 49), "21": (50, 99), "22": (100, 199),
            "31": (200, 249), "32": (250, 499), "41": (500, 999), "42": (1000, 1999), "51": (2000, 4999), "52": (5000, 9999),
            "53": (10000, 15000)}


def obtenir(url: str, params: dict | None = None, essais: int = 6, timeout: float = 240, **kw) -> requests.Response:
    for k in range(essais):
        try:
            r = requests.get(url, params=params, timeout=timeout, headers=ENTETES, **kw)
            if r.status_code in (200, 206):
                return r
            print("HTTP", r.status_code, url[:90], r.text[:120].replace("\n", " "), flush=True)
        except requests.RequestException as e:
            print("erreur réseau :", type(e).__name__, url[:70], flush=True)
        time.sleep(4 * (k + 1))
    raise RuntimeError(f"échec : {url[:120]}")


# ---------- Rasters compacts ----------
def coder(z: np.ndarray, decalage: float = 0.0) -> np.ndarray:
    """Altitude ou hauteur en décimètres sur 16 bits ; 65535 pour une valeur absente."""
    a = np.round((np.clip(np.nan_to_num(z, nan=0.0), -decalage, 6000.0) + decalage) * 10)
    return np.where(np.isnan(z), SANS, a).astype(np.uint16)


def decoder(a: np.ndarray, decalage: float = 0.0) -> np.ndarray:
    z = a.astype(np.float32) / 10 - decalage
    z[a == SANS] = np.nan
    return z


# ---------- Limites administratives ----------
def vers_l93(geom):
    return stransform(lambda x, y, z=None: VERS_L93.transform(x, y), geom)


def commune():
    """Contour de la commune en Lambert-93 (îles comprises)."""
    f = DATA / "commune.geojson"
    if not f.exists():
        DATA.mkdir(exist_ok=True)
        f.write_text(obtenir(f"https://geo.api.gouv.fr/communes/{CODE_COMMUNE}", {"geometry": "contour", "format": "geojson"}).text)
    g = json.loads(f.read_text())
    return vers_l93(shape(g["geometry"] if "geometry" in g else g["features"][0]["geometry"]))


def arrondissements() -> None:
    """Contours des seize arrondissements. Trois services possibles, dans l'ordre ; le premier qui répond est gardé."""
    f = SOURCES / "arrondissements.geojson"
    if f.exists():
        return
    essais = [
        ("geo.api.gouv.fr", lambda: obtenir("https://geo.api.gouv.fr/communes", {"codeParent": CODE_COMMUNE, "type": "arrondissement-municipal",
                                                                                "geometry": "contour", "format": "geojson", "fields": "nom,code"},
                                            essais=2).json()["features"]),
        ("ADMIN EXPRESS", lambda: [en_wgs(x) for x in wfs("ADMINEXPRESS-COG-CARTO.LATEST:arrondissement_municipal", boite_commune())]),
        ("BD TOPO", lambda: [en_wgs(x) for x in wfs("BDTOPO_V3:arrondissement_municipal", boite_commune())]),
    ]
    for nom, appel in essais:
        try:
            feats = appel()
            out = []
            for ft in feats:
                p = ft.get("properties", {})
                code = next((str(v) for v in p.values() if re.fullmatch(r"132(0[1-9]|1[0-6])", str(v))), None)
                if code and ft.get("geometry"):
                    out.append({"type": "Feature", "properties": {"code": code}, "geometry": ft["geometry"]})
            print(f"arrondissements via {nom} : {len(out)} contours ; attributs {list(feats[0].get('properties', {}))[:12] if feats else []}")
            if len(out) >= 16:
                f.write_text(json.dumps({"type": "FeatureCollection", "features": out}))
                return
        except Exception as e:
            print(f"arrondissements via {nom} : échec ({type(e).__name__}: {str(e)[:120]})")
    print("arrondissements : aucun contour, le code de l'Insee au carreau servira")


def en_wgs(ft: dict) -> dict:
    g = stransform(lambda x, y, z=None: VERS_WGS.transform(x, y), shape(ft["geometry"]))
    return {"type": "Feature", "properties": ft.get("properties", {}), "geometry": mapping(g)}


def boite_commune(marge: float = 0.0) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = commune().bounds
    return (x0 - marge, y0 - marge, x1 + marge, y1 + marge)


def tuiles() -> list[tuple[int, int]]:
    """Tuiles d'un kilomètre (Lambert-93) qui touchent la commune."""
    c = commune()
    x0, y0, x1, y1 = c.bounds
    return [(i, j) for i in range(int(x0 // COTE), int(x1 // COTE) + 1) for j in range(int(y0 // COTE), int(y1 // COTE) + 1)
            if c.intersects(box(i * COTE, j * COTE, (i + 1) * COTE, (j + 1) * COTE))]


# ---------- IGN : WFS et WMS ----------
def wfs(couche: str, bbox: tuple[float, float, float, float], page: int = 5000) -> list[dict]:
    out, debut = [], 0
    while True:
        j = obtenir(WFS, {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": couche, "outputFormat": "application/json",
                          "srsName": "EPSG:2154", "BBOX": ",".join(f"{v:.1f}" for v in bbox) + ",EPSG:2154", "count": page, "startIndex": debut}).json()
        f = j.get("features", [])
        out += f
        if len(f) < page:
            return out
        debut += page


def image_wms(couche: str, bbox: tuple[float, float, float, float], largeur: int, hauteur: int) -> np.ndarray:
    r = obtenir(WMS, {"SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap", "LAYERS": couche, "STYLES": "", "CRS": "EPSG:2154",
                      "BBOX": ",".join(f"{v:.1f}" for v in bbox), "WIDTH": largeur, "HEIGHT": hauteur, "FORMAT": "image/x-bil;bits=32"})
    if "bil" not in r.headers.get("content-type", "") or len(r.content) != largeur * hauteur * 4:
        raise RuntimeError(f"réponse inattendue ({r.headers.get('content-type')}, {len(r.content)} octets) : {r.content[:160]!r}")
    z = np.frombuffer(r.content, dtype="<f4").reshape(hauteur, largeur).copy()
    z[(z < -500) | (z > 9000)] = np.nan
    return z


def indice_vegetation(img: np.ndarray) -> np.ndarray:
    """Indice de végétation (NDVI × 100, sur 8 bits) d'une image infrarouge couleur : canal 1 proche infrarouge, canal 2 rouge.
    Un pixel uniformément blanc ou noir n'a pas d'image : il vaut INCONNU."""
    pir, rouge = img[..., 0].astype(np.float32), img[..., 1].astype(np.float32)
    out = np.round(100 * (pir - rouge) / (pir + rouge + 1e-6)).astype(np.int8)
    vide = (img.max(axis=2) == img.min(axis=2)) & ((img[..., 0] >= 254) | (img[..., 0] <= 1))
    out[vide] = INCONNU
    return out


def image_irc(bbox: tuple[float, float, float, float], largeur: int, hauteur: int, essais: int = 4) -> np.ndarray:
    from PIL import Image
    r = obtenir(WMS, {"SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap", "LAYERS": COUCHE_IRC, "STYLES": "", "CRS": "EPSG:2154",
                      "BBOX": ",".join(f"{v:.1f}" for v in bbox), "WIDTH": largeur, "HEIGHT": hauteur, "FORMAT": "image/jpeg"}, essais=essais)
    if "image" not in r.headers.get("content-type", ""):
        raise RuntimeError(f"réponse inattendue ({r.headers.get('content-type')}) : {r.content[:160]!r}")
    return np.asarray(Image.open(io.BytesIO(r.content)).convert("RGB"))


def lire_irc(i: int, j: int) -> np.ndarray | None:
    f = RASTERS / f"{i}_{j}_irc.npz"
    if not f.exists():
        return None
    with np.load(f) as z:
        return z["ndvi"]


def anneaux_plats(geom: dict) -> list[list[list[list[float]]]]:
    """Polygones d'une géométrie GeoJSON, en deux dimensions et au centimètre."""
    if not geom:
        return []
    polys = [geom["coordinates"]] if geom["type"] == "Polygon" else list(geom["coordinates"]) if geom["type"] == "MultiPolygon" else []
    return [[[[round(p[0], 2), round(p[1], 2)] for p in anneau] for anneau in poly] for poly in polys]


def batiments_boite(bbox: tuple[float, float, float, float]) -> list[dict]:
    out = []
    for ft in wfs("BDTOPO_V3:batiment", bbox):
        g = anneaux_plats(ft.get("geometry"))
        if g:
            out.append({"p": {k: ft["properties"].get(k) for k in PROPRIETES}, "g": g})
    return out


def boite_tuile(i: int, j: int) -> tuple[float, float, float, float]:
    x0, y0 = i * COTE - HALO, j * COTE - HALO
    return (x0, y0, x0 + N * RES, y0 + N * RES)


def lire_bati(i: int, j: int) -> list[dict]:
    with gzip.open(BATI / f"{i}_{j}.json.gz", "rt") as f:
        return json.load(f)


def lire_rasters(i: int, j: int) -> tuple[np.ndarray, np.ndarray | None]:
    """Hauteur au-dessus du sol et altitude de la surface (None sans bâtiment), en mètres, nord en haut."""
    with np.load(RASTERS / f"{i}_{j}.npz") as z:
        return decoder(z["mnh"]), (decoder(z["mns"], 100.0) if "mns" in z.files else None)


def telecharger_tuile(i: int, j: int, infrarouge: bool = True) -> str:
    fb, fr, fi = BATI / f"{i}_{j}.json.gz", RASTERS / f"{i}_{j}.npz", RASTERS / f"{i}_{j}_irc.npz"
    bbox = boite_tuile(i, j)
    msg_irc = ""
    if infrarouge and not fi.exists():
        try:
            ndvi = indice_vegetation(image_irc(bbox, N, N))
            tmp = RASTERS / f"{i}_{j}_irc.tmp.npz"
            np.savez_compressed(tmp, ndvi=ndvi)
            os.replace(tmp, fi)
            msg_irc = f", infrarouge lu ({(ndvi == INCONNU).mean():.0%} sans image)"
        except Exception as e:
            msg_irc = f", infrarouge en échec ({type(e).__name__})"
    if fb.exists() and fr.exists():
        return "cache" + msg_irc
    if fb.exists():
        feats = lire_bati(i, j)
    else:
        feats = batiments_boite(bbox)
        tmp = fb.with_suffix(".tmp")
        with gzip.open(tmp, "wt") as f:
            json.dump(feats, f, separators=(",", ":"))
        os.replace(tmp, fb)
    mnh = image_wms(COUCHE_MNH, bbox, N, N)
    champs = {"mnh": coder(mnh)}
    if feats:
        champs["mns"] = coder(image_wms(COUCHE_MNS, bbox, N, N), 100.0)
    tmp = RASTERS / f"{i}_{j}.tmp.npz"
    np.savez_compressed(tmp, **champs)
    os.replace(tmp, fr)
    return f"{len(feats)} bâtiments, {np.isnan(mnh).mean():.0%} sans hauteur{'' if feats else ', sans surface'}" + msg_irc


def etape_tuiles(fils: int = 6) -> None:
    RASTERS.mkdir(parents=True, exist_ok=True)
    BATI.mkdir(parents=True, exist_ok=True)
    liste = tuiles()
    print(f"{len(liste)} tuiles d'un kilomètre touchent la commune", flush=True)
    # l'orthophoto infrarouge est d'abord essayée sur un petit carré : si la couche ne répond pas, on s'en passe
    infrarouge = False
    try:
        x, y = VERS_L93.transform(CENTRE[1], CENTRE[0])
        essai = image_irc((x - 300, y + 600, x + 300, y + 1200), 300, 300, essais=2)
        ndvi = indice_vegetation(essai)
        infrarouge = bool((ndvi != INCONNU).mean() > 0.5 and essai.std() > 5)
        print(f"orthophoto infrarouge : moyennes des canaux {essai.reshape(-1, 3).mean(0).round(0).tolist()}, indice de végétation de "
              f"{int(np.percentile(ndvi, 5))} à {int(np.percentile(ndvi, 95))} (5e au 95e centile) → {'utilisée' if infrarouge else 'écartée'}", flush=True)
    except Exception as e:
        print(f"orthophoto infrarouge indisponible ({type(e).__name__} : {str(e)[:120]})", flush=True)
    t0, echecs, faits = time.time(), [], 0
    with ThreadPoolExecutor(fils) as ex:
        futurs = {ex.submit(telecharger_tuile, i, j, infrarouge): (i, j) for i, j in liste}
        for k, fu in enumerate(as_completed(futurs), 1):
            try:
                msg = fu.result()
                faits += not msg.startswith("cache")
            except Exception as e:
                echecs.append(list(futurs[fu]))
                msg = f"échec : {e}"[:200]
            if k % 15 == 0 or msg.startswith("échec") or k == len(liste):
                print(f"{k}/{len(liste)} {futurs[fu]} {msg} ({(time.time() - t0) / 60:.1f} min)", flush=True)
        (RASTERS / "tuiles.json").write_text(json.dumps({"tuiles": len(liste), "telechargees": faits, "echecs": echecs, "date": time.strftime("%Y-%m-%d"),
                                                 "infrarouge": len(list(RASTERS.glob("*_irc.npz")))}))
    taille = sum(p.stat().st_size for d in (RASTERS, BATI) for p in d.glob("*")) / 1e6
    print(f"{len(liste) - len(echecs)} tuiles disponibles, {len(echecs)} en échec, {taille:.0f} Mo sur disque")
    if len(echecs) > 0.05 * len(liste):
        raise SystemExit("trop de tuiles en échec : relancer l'étape")


# ---------- Sources légères ----------
def carreaux() -> None:
    cible = SOURCES / "carreaux.parquet"
    if cible.exists():
        return
    f = DATA / "filosofi2021_200m.zip"
    if not f.exists():
        f.write_bytes(obtenir(URL_CARREAUX, timeout=900).content)
    morceaux = []
    with zipfile.ZipFile(f) as z:
        for nom in [n for n in z.namelist() if n.lower().endswith(".csv")]:
            sep = ";" if b";" in z.open(nom).readline() else ","
            for ch in pd.read_csv(io.TextIOWrapper(z.open(nom), encoding="utf-8"), sep=sep, chunksize=500_000, dtype=str):
                ch.columns = [c.lower() for c in ch.columns]
                # un carreau à cheval sur deux communes porte plusieurs codes : le premier est celui de sa commune principale
                ch = ch[ch["idcar_200m"].str.startswith("CRS3035") & ch["lcog_geo"].fillna("").str.startswith("132")]
                morceaux.append(ch[[c for c in COLONNES_INSEE if c in ch.columns]])
    d = pd.concat(morceaux, ignore_index=True)
    for c in d.columns:
        if c not in ("idcar_200m", "idcar_1km", "lcog_geo"):
            d[c] = pd.to_numeric(d[c], errors="coerce")
    ne = d["idcar_200m"].str.extract(r"N(\d+)E(\d+)").astype(float)
    d["x3035"], d["y3035"] = ne[1], ne[0]
    d["arrondissement"] = d["lcog_geo"].str[:5]
    d.to_parquet(cible, index=False)
    f.unlink()
    print(f"{len(d)} carreaux habités à Marseille, {d['ind'].sum():,.0f} habitants")


def relief() -> None:
    f = SOURCES / "relief.npz"
    if f.exists():
        return
    x0, y0, x1, y1 = boite_commune(MARGE_RELIEF)
    bbox = tuple(np.floor(np.array([x0, y0]) / RES_RELIEF) * RES_RELIEF) + tuple(np.ceil(np.array([x1, y1]) / RES_RELIEF) * RES_RELIEF)
    w, h = int((bbox[2] - bbox[0]) / RES_RELIEF), int((bbox[3] - bbox[1]) / RES_RELIEF)
    z = image_wms(COUCHE_RELIEF, bbox, w, h)
    np.savez_compressed(f, z=np.nan_to_num(z, nan=0.0).astype(np.float32), bbox=np.array(bbox), mer=np.isnan(z))
    print(f"relief {w} × {h} pixels de {RES_RELIEF:.0f} m, de {np.nanmin(z):.0f} à {np.nanmax(z):.0f} m, {np.isnan(z).mean():.0%} en mer")


def meteo() -> None:
    lat, lon = CENTRE
    f = SOURCES / "tmy.csv"
    if not f.exists():
        j = obtenir(f"{PVGIS}/tmy", {"lat": lat, "lon": lon, "outputformat": "json", "usehorizon": 1}).json()
        d = pd.DataFrame(j["outputs"]["tmy_hourly"])
        d.to_csv(f, index=False)
        print(f"année type : {len(d)} heures, rayonnement global {d['G(h)'].sum() / 1000:.0f} kWh/m²")
    f = SOURCES / "pvgis_reference.json"
    if not f.exists():
        j = obtenir(f"{PVGIS}/PVcalc", {"lat": lat, "lon": lon, "peakpower": 1, "loss": 14, "angle": 0, "aspect": 0, "outputformat": "json"}).json()
        f.write_text(json.dumps({"horizontal": j["outputs"]["totals"]["fixed"]}, indent=1))
        print("référence PVGIS, plan horizontal :", j["outputs"]["totals"]["fixed"])


def landsat() -> None:
    """Température de surface des étés 2022 à 2025 sur une grille de 30 m en Lambert-93 couvrant la commune : pour chaque
    scène sans nuage, écart à la médiane des terres de la grille, puis moyenne des écarts."""
    f = SOURCES / "lst.npz"
    if f.exists():
        return
    import planetary_computer
    import pystac_client
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_origin
    from rasterio.vrt import WarpedVRT
    x0, y0, x1, y1 = boite_commune(600.0)
    x0, y0 = np.floor(x0 / 30) * 30, np.floor(y0 / 30) * 30
    w, h = int(np.ceil((x1 - x0) / 30)), int(np.ceil((y1 - y0) / 30))
    transform = from_origin(x0, y0 + h * 30, 30, 30)
    lo0, la0 = VERS_WGS.transform(x0, y0)
    lo1, la1 = VERS_WGS.transform(x0 + w * 30, y0 + h * 30)

    def lire(href, methode):
        with rasterio.open(href) as src, WarpedVRT(src, crs="EPSG:2154", transform=transform, width=w, height=h, resampling=methode, nodata=0) as vrt:
            return vrt.read(1)

    cat = pystac_client.Client.open(STAC, modifier=planetary_computer.sign_inplace)
    items = []
    for a in (2022, 2023, 2024, 2025):
        items += list(cat.search(collections=["landsat-c2-l2"], bbox=[lo0, la0, lo1, la1], datetime=f"{a}-06-15/{a}-08-31",
                                 query={"eo:cloud_cover": {"lt": 10}, "platform": {"in": ["landsat-8", "landsat-9"]}}).items())
    ecarts, dates = [], []
    for it in sorted(items, key=lambda x: x.datetime):
        try:
            dn = lire(it.assets["lwir11"].href, Resampling.bilinear).astype(np.float32)
            qa = lire(it.assets["qa_pixel"].href, Resampling.nearest).astype(np.uint16)
        except Exception as e:
            print("scène ignorée :", it.id, type(e).__name__)
            continue
        terre = (qa > 1) & ((qa & (1 << 7)) == 0)
        ok = terre & (dn > 0) & ((qa & ((1 << 1) | (1 << 3) | (1 << 4) | (1 << 5))) == 0)
        if terre.sum() == 0 or ok.sum() / terre.sum() < 0.8:
            print(f"scène écartée {it.id} : {ok.sum() / max(terre.sum(), 1):.0%} des terres sans nuage")
            continue
        st = np.where(ok, dn * 0.00341802 + 149.0 - 273.15, np.nan)
        ecarts.append(st - np.nanmedian(st))
        dates.append(str(it.datetime.date()))
        print(f"{it.id} : médiane {np.nanmedian(st):.1f} °C", flush=True)
    if not ecarts:
        raise RuntimeError("aucune scène Landsat exploitable")
    np.savez_compressed(f, ecart=np.nanmean(np.array(ecarts), axis=0).astype(np.float32), bbox=np.array([x0, y0, x0 + w * 30, y0 + h * 30]),
                        scenes=len(ecarts), dates=np.array(dates))
    print(f"Landsat : {len(ecarts)} scènes, grille {w} × {h}")


def gtfs() -> None:
    f = SOURCES / "rtm_gtfs.zip"
    if f.exists():
        return
    for jeu in obtenir(API_TRANSPORT, timeout=120).json():
        if "aix-marseille" not in (jeu.get("title") or "").lower():
            continue
        for res in jeu.get("resources", []):
            if (res.get("format") or "").upper() == "GTFS" and "RTM" in (res.get("title") or ""):
                f.write_bytes(obtenir(res.get("original_url") or res["url"], timeout=300).content)
                with zipfile.ZipFile(f) as z:
                    print(f"GTFS « {res['title']} » : {len(z.namelist())} fichiers, {f.stat().st_size / 1e6:.1f} Mo")
                return
    raise RuntimeError("GTFS RTM introuvable sur transport.data.gouv.fr")


FICHIER_EV = "espaces_verts_terre.json"    # nom changé avec la définition : le cache des sources est alors ignoré


def categorie_osm(t: dict) -> str | None:
    """« parc » (parc, jardin public), « nature » (bois, garrigue, réserve) ou rien, d'après les attributs d'OpenStreetMap."""
    if t.get("access") in ("private", "no", "customers") or t.get("garden:type") in ("residential", "private"):
        return None
    loisir, sol, naturel = t.get("leisure"), t.get("landuse"), t.get("natural")
    if loisir == "garden" and not (t.get("name") or t.get("access") in ("yes", "public", "permissive")):
        return None                                   # un jardin sans nom ni accès déclaré est le plus souvent privé
    if loisir in ("park", "garden") or sol in ("recreation_ground", "village_green"):
        return "parc"
    # pas les réserves ni les parcs nationaux : leur périmètre est réglementaire et celui des Calanques couvre surtout la mer
    if sol == "forest" or naturel in ("wood", "scrub", "heath", "grassland"):
        return "nature"
    return None


def osm_overpass(boite_wgs: tuple[float, float, float, float]) -> dict:
    lo0, la0, lo1, la1 = boite_wgs
    b = f"({la0:.4f},{lo0:.4f},{la1:.4f},{lo1:.4f})"
    filtres = ['["leisure"~"^(park|garden)$"]', '["landuse"~"^(forest|recreation_ground|village_green)$"]',
               '["natural"~"^(wood|scrub|heath|grassland)$"]']
    requete = "[out:json][timeout:240];(" + "".join(f"way{q}{b};relation{q}{b};" for q in filtres) + ");out geom;"
    elements = None
    for url in OVERPASS:
        try:
            r = requests.post(url, data={"data": requete}, timeout=300, headers={"User-Agent": "jumeau-numerique-marseille (github.com/FreeDAT/MyProjects)"})
            if r.status_code == 200 and "json" in r.headers.get("content-type", ""):
                elements = r.json()["elements"]
                print(f"OpenStreetMap via {url.split('/')[2]} : {len(elements)} objets")
                break
            print("Overpass", r.status_code, url.split("/")[2], re.sub(r"<[^>]+>|\s+", " ", r.text)[:260])
        except requests.RequestException as e:
            print("Overpass :", type(e).__name__, url.split("/")[2])
        time.sleep(10)
    if elements is None:
        raise RuntimeError("Overpass injoignable")

    def ligne(geo):
        return [VERS_L93.transform(p["lon"], p["lat"]) for p in geo]

    out = {"parc": [], "nature": []}
    for e in elements:
        cat = categorie_osm(e.get("tags", {}))
        if cat is None:
            continue
        polys = []
        if e["type"] == "way" and len(e.get("geometry", [])) >= 4:
            pts = ligne(e["geometry"])
            if pts[0] == pts[-1]:
                polys = [Polygon(pts)]
        elif e["type"] == "relation":
            lignes = [LineString(ligne(m["geometry"])) for m in e.get("members", [])
                      if m.get("type") == "way" and m.get("role") != "inner" and len(m.get("geometry", [])) >= 2]
            polys = list(polygonize(unary_union(lignes))) if lignes else []
        out[cat] += [p.buffer(0) for p in polys]
    return out


def osm_extrait(boite_wgs: tuple[float, float, float, float]) -> dict:
    """Même sélection, lue dans l'extrait régional d'OpenStreetMap (Geofabrik) quand Overpass ne répond pas."""
    import osmium
    import shapely.wkb
    lo0, la0, lo1, la1 = boite_wgs
    tmp = DATA / "tmp"
    tmp.mkdir(exist_ok=True)
    f = tmp / "region.osm.pbf"
    telecharger(URL_PBF, f)
    print(f"extrait OpenStreetMap : {f.stat().st_size / 1e6:.0f} Mo", flush=True)
    fabrique = osmium.geom.WKBFactory()
    out = {"parc": [], "nature": []}

    class Lecteur(osmium.SimpleHandler):
        def area(self, a):
            t = a.tags
            if not ("leisure" in t or "landuse" in t or "natural" in t):
                return
            cat = categorie_osm({x.k: x.v for x in t})
            if cat is None:
                return
            try:
                g = shapely.wkb.loads(fabrique.create_multipolygon(a), hex=True)
            except Exception:
                return
            x0, y0, x1, y1 = g.bounds
            if x1 < lo0 or x0 > lo1 or y1 < la0 or y0 > la1:
                return
            out[cat].append(vers_l93(g).buffer(0))

    Lecteur().apply_file(str(f), locations=True, idx="flex_mem")
    f.unlink()
    return out


def espaces_verts() -> None:
    """Parcs et jardins publics, bois et espaces naturels d'OpenStreetMap, en Lambert-93.
    Les parcs et jardins comptent à partir de 0,5 ha, les espaces naturels (bois, garrigue) à partir de 5 ha d'un seul tenant."""
    f = SOURCES / FICHIER_EV
    if f.exists():
        return
    x0, y0, x1, y1 = boite_commune(1500.0)
    lo0, la0 = VERS_WGS.transform(x0, y0)
    lo1, la1 = VERS_WGS.transform(x1, y1)
    try:
        polys, source = osm_overpass((lo0, la0, lo1, la1)), "OpenStreetMap (Overpass)"
    except Exception as e:
        print("Overpass :", str(e)[:120], "→ lecture de l'extrait régional")
        polys, source = osm_extrait((lo0, la0, lo1, la1)), "OpenStreetMap (extrait Geofabrik)"

    def fusion(liste, seuil):
        u = unary_union([p for p in liste if not p.is_empty]) if liste else Polygon()
        return [g for g in (u.geoms if hasattr(u, "geoms") else [u]) if g.area >= seuil]

    gp, gn = fusion(polys["parc"], 5_000), fusion(polys["nature"], 50_000)
    out = {"source": source, "date": time.strftime("%Y-%m-%d"), "parcs": [mapping(g.simplify(1.0)) for g in gp], "nature": [mapping(g.simplify(2.0)) for g in gn]}
    f.write_text(json.dumps(out, separators=(",", ":")))
    print(f"espaces verts ({source}) : {len(gp)} parcs et jardins d'au moins 0,5 ha ({sum(g.area for g in gp) / 1e4:.0f} ha), "
          f"{len(gn)} espaces naturels d'au moins 5 ha ({sum(g.area for g in gn) / 1e6:.0f} km²)")


def telecharger(url: str, chemin: Path) -> None:
    with requests.get(url, stream=True, timeout=600, headers=ENTETES) as r:
        r.raise_for_status()
        with open(chemin, "wb") as f:
            for bloc in r.iter_content(1 << 22):
                f.write(bloc)


def emplois() -> None:
    """Établissements actifs de Marseille qui emploient des salariés (répertoire Sirene de l'Insee), avec leur position et
    leur tranche d'effectifs. Le nombre d'emplois de chaque établissement n'est connu que par sa tranche : on garde le bas,
    le haut et le milieu de la tranche."""
    f = SOURCES / "emplois.parquet"
    if f.exists():
        return
    import duckdb
    tmp = DATA / "tmp"
    tmp.mkdir(exist_ok=True)
    res = obtenir(API_SIRENE, timeout=120).json()["resources"]
    stock = next(x for x in res if x["url"].endswith(".parquet") and "Fichier StockEtablissement -" in x["title"])
    geo = [x for x in obtenir(API_SIRENE_GEO, timeout=120).json()["resources"] if x["url"].endswith(".parquet")]
    if not geo:
        raise RuntimeError("fichier de géolocalisation Sirene introuvable au format parquet")
    print("Sirene :", stock["title"], "|", geo[0]["title"], flush=True)
    telecharger(stock["url"], tmp / "stock.parquet")
    telecharger(geo[0]["url"], tmp / "geo.parquet")
    con = duckdb.connect()
    cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{tmp / 'geo.parquet'}')").fetchall()]
    print("colonnes de la géolocalisation :", cols)
    cx = next(c for c in cols if c.lower() in ("x", "x_l93", "x_lambert"))
    cy = next(c for c in cols if c.lower() in ("y", "y_l93", "y_lambert"))
    cq = next((c for c in cols if c.lower() == "qualite_xy"), None)
    ce = next((c for c in cols if c.lower() == "epsg"), None)
    d = con.execute(f"""
        SELECT e.siret, e.trancheEffectifsEtablissement AS tranche, e.codeCommuneEtablissement AS commune,
               e.activitePrincipaleEtablissement AS naf, TRY_CAST(g.{cx} AS DOUBLE) AS x, TRY_CAST(g.{cy} AS DOUBLE) AS y
               {', CAST(g.' + cq + ' AS VARCHAR) AS qualite' if cq else ''} {', CAST(g.' + ce + ' AS VARCHAR) AS epsg' if ce else ''}
        FROM read_parquet('{tmp / 'stock.parquet'}') e
        LEFT JOIN read_parquet('{tmp / 'geo.parquet'}') g ON LPAD(CAST(g.siret AS VARCHAR), 14, '0') = LPAD(CAST(e.siret AS VARCHAR), 14, '0')
        WHERE e.codeCommuneEtablissement BETWEEN '13201' AND '13216' AND e.etatAdministratifEtablissement = 'A'
          AND e.trancheEffectifsEtablissement IN ({','.join(repr(t) for t in TRANCHES)})""").df()
    d["bas"], d["haut"] = d["tranche"].map(lambda t: TRANCHES[t][0]), d["tranche"].map(lambda t: TRANCHES[t][1])
    d["milieu"] = (d["bas"] + d["haut"]) / 2
    d.to_parquet(f, index=False)
    for p in tmp.glob("*.parquet"):
        p.unlink()
    print(f"{len(d)} établissements employeurs actifs à Marseille, {d['x'].notna().mean():.1%} géolocalisés ; emplois salariés entre "
          f"{d['bas'].sum():,.0f} et {d['haut'].sum():,.0f} (milieu des tranches : {d['milieu'].sum():,.0f})")
    if "epsg" in d:
        print("projections :", d["epsg"].value_counts().head(3).to_dict(), "| qualité :", d.get("qualite", pd.Series(dtype=str)).value_counts().head(5).to_dict())


def diagnostic_bd_topo() -> None:
    """Une petite requête pour connaître les attributs réellement servis (la liste change selon les versions)."""
    x, y = VERS_L93.transform(CENTRE[1], CENTRE[0])
    f = wfs("BDTOPO_V3:batiment", (x - 150, y - 150, x + 150, y + 150))
    if f:
        print(f"BD TOPO : {len(f)} bâtiments autour du Vieux-Port ; attributs : {list(f[0]['properties'])}")
        d = pd.DataFrame([x["properties"] for x in f])
        for c in ("usage_1", "nature", "etat_de_l_objet", "construction_legere"):
            if c in d:
                print(f"  {c} : {d[c].value_counts(dropna=False).head(6).to_dict()}")


# ---------------------------------------------------------------------------------------------------------------------
# Sources du volet « territoires »
# ---------------------------------------------------------------------------------------------------------------------
def couches_wfs(motif: str) -> list[str]:
    """Noms des couches du WFS de la Géoplateforme qui contiennent le motif (les noms changent d'une version à l'autre)."""
    txt = obtenir(WFS, {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetCapabilities"}, timeout=300).text
    return sorted(set(n for n in re.findall(r"<(?:wfs:)?Name>([^<]+)</(?:wfs:)?Name>", txt) if motif.lower() in n.lower()))


def ecrire_geojson(feats: list[dict], f: Path) -> None:
    f.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")))


def zonage_old() -> None:
    """Zonage informatif des obligations légales de débroussaillement (IGN, base DÉBROUSSAILLEMENT) : massifs exposés et
    bande de 200 m. La commune reste couverte par l'arrêté préfectoral des Bouches-du-Rhône du 15 octobre 2025."""
    f = SOURCES / "zonage_old.geojson"
    if f.exists():
        return
    couches = couches_wfs("DEBROUSSAILLEMENT")
    print("couches WFS « débroussaillement » :", couches)
    if not couches:
        raise RuntimeError("couche DÉBROUSSAILLEMENT introuvable dans le WFS")
    bbox = boite_commune(1000.0)
    feats = []
    for c in couches:
        try:
            fs = wfs(c, bbox)
        except Exception as e:
            print("couche ignorée :", c, type(e).__name__)
            continue
        for ft in fs:
            ft["properties"]["_couche"] = c
        feats += fs
        print(f"{c} : {len(fs)} objets ; attributs {list(fs[0]['properties'])[:12] if fs else []}")
    if not feats:
        raise RuntimeError("zonage DÉBROUSSAILLEMENT vide sur la commune")
    ecrire_geojson(feats, f)


def hydrographie() -> None:
    """Tronçons hydrographiques de la BD TOPO : référence indépendante pour les axes d'écoulement calculés sur le relief."""
    f = SOURCES / "hydrographie.geojson"
    if f.exists():
        return
    couches = [c for c in couches_wfs("troncon_hydrographique") if c.startswith("BDTOPO")]
    print("couches hydrographiques :", couches)
    fs = wfs(couches[0], boite_commune(500.0))
    print(f"{len(fs)} tronçons ; attributs {list(fs[0]['properties'])[:15] if fs else []}")
    ecrire_geojson([{"type": "Feature", "geometry": ft["geometry"], "properties": {k: ft["properties"].get(k) for k in
                     ("nature", "persistance", "position_par_rapport_au_sol", "fictif", "cpx_toponyme_de_cours_d_eau", "etat_de_l_objet")}} for ft in fs], f)


def categorie_parking(t: dict) -> bool:
    """Parc de stationnement de surface : pas souterrain, pas en ouvrage, pas couvert."""
    if t.get("amenity") != "parking":
        return False
    if t.get("parking") in ("underground", "multi-storey", "rooftop") or t.get("location") in ("underground", "rooftop"):
        return False
    return t.get("covered") not in ("yes",) and t.get("building") is None


def parkings() -> None:
    """Parkings de surface d'OpenStreetMap (polygones) avec leurs attributs utiles : capacité déclarée, accès, nom."""
    f = SOURCES / "parkings.geojson"
    if f.exists():
        return
    x0, y0, x1, y1 = boite_commune(300.0)
    lo0, la0 = VERS_WGS.transform(x0, y0)
    lo1, la1 = VERS_WGS.transform(x1, y1)
    garder = ("parking", "capacity", "access", "name", "operator", "fee", "surface", "landuse")
    feats = []
    requete = (f'[out:json][timeout:240];(way["amenity"="parking"]({la0:.4f},{lo0:.4f},{la1:.4f},{lo1:.4f});'
               f'relation["amenity"="parking"]({la0:.4f},{lo0:.4f},{la1:.4f},{lo1:.4f}););out geom;')
    elements = None
    for url in OVERPASS:
        try:
            r = requests.post(url, data={"data": requete}, timeout=300, headers={"User-Agent": "jumeau-numerique-marseille (github.com/FreeDAT/MyProjects)"})
            if r.status_code == 200 and "json" in r.headers.get("content-type", ""):
                elements = r.json()["elements"]
                source = f"OpenStreetMap (Overpass, {url.split('/')[2]})"
                break
            print("Overpass", r.status_code, url.split("/")[2])
        except requests.RequestException as e:
            print("Overpass :", type(e).__name__, url.split("/")[2])
        time.sleep(10)
    if elements is not None:
        for e in elements:
            t = e.get("tags", {})
            if not categorie_parking(t):
                continue
            polys = []
            if e["type"] == "way" and len(e.get("geometry", [])) >= 4:
                pts = [VERS_L93.transform(p["lon"], p["lat"]) for p in e["geometry"]]
                if pts[0] == pts[-1]:
                    polys = [Polygon(pts)]
            elif e["type"] == "relation":
                lignes = [LineString([VERS_L93.transform(p["lon"], p["lat"]) for p in m["geometry"]]) for m in e.get("members", [])
                          if m.get("type") == "way" and m.get("role") != "inner" and len(m.get("geometry", [])) >= 2]
                polys = list(polygonize(unary_union(lignes))) if lignes else []
            for g in polys:
                g = g.buffer(0)
                if g.area >= 100:
                    feats.append({"type": "Feature", "geometry": mapping(g), "properties": {"osm": f"{e['type'][0]}{e['id']}", **{k: t.get(k) for k in garder}}})
    else:
        import osmium
        import shapely.wkb
        tmp = DATA / "tmp"
        tmp.mkdir(exist_ok=True)
        pbf = tmp / "region.osm.pbf"
        telecharger(URL_PBF, pbf)
        fabrique = osmium.geom.WKBFactory()

        class Lecteur(osmium.SimpleHandler):
            def area(self, a):
                t = {x.k: x.v for x in a.tags}
                if not categorie_parking(t):
                    return
                try:
                    g = shapely.wkb.loads(fabrique.create_multipolygon(a), hex=True)
                except Exception:
                    return
                bx = g.bounds
                if bx[2] < lo0 or bx[0] > lo1 or bx[3] < la0 or bx[1] > la1:
                    return
                g = vers_l93(g).buffer(0)
                if g.area >= 100:
                    feats.append({"type": "Feature", "geometry": mapping(g), "properties": {"osm": f"a{a.id}", **{k: t.get(k) for k in garder}}})

        Lecteur().apply_file(str(pbf), locations=True, idx="flex_mem")
        pbf.unlink()
        source = "OpenStreetMap (extrait Geofabrik)"
    ecrire_geojson(feats, f)
    print(f"parkings de surface ({source}) : {len(feats)}, dont {sum(1 for x in feats if x['properties'].get('capacity'))} avec une capacité déclarée")


def pvgis_incline() -> None:
    """Référence PVGIS pour un plan incliné à 30° plein sud : contrôle du soleil calculé sur les pans de toit."""
    f = SOURCES / "pvgis_incline.json"
    if f.exists():
        return
    lat, lon = CENTRE
    out = {}
    for nom, angle, aspect in (("sud_30", 30, 0), ("est_30", 30, -90), ("ouest_30", 30, 90)):
        j = obtenir(f"{PVGIS}/PVcalc", {"lat": lat, "lon": lon, "peakpower": 1, "loss": 14, "angle": angle, "aspect": aspect, "outputformat": "json"}).json()
        out[nom] = j["outputs"]["totals"]["fixed"]
    f.write_text(json.dumps(out, indent=1))
    print("PVGIS, plans inclinés :", {k: v["H(i)_y"] for k, v in out.items()})


def occupation_annuelle() -> None:
    """Occupation du sol annuelle à 10 m (Impact Observatory, Sentinel-2), 2017 à 2023, ramenée sur une grille Lambert-93."""
    f = SOURCES / "occupation_annuelle.npz"
    if f.exists():
        return
    import planetary_computer
    import pystac_client
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_origin
    from rasterio.vrt import WarpedVRT
    x0, y0, x1, y1 = boite_commune(200.0)
    x0, y0 = np.floor(x0 / 10) * 10, np.floor(y0 / 10) * 10
    w, h = int(np.ceil((x1 - x0) / 10)), int(np.ceil((y1 - y0) / 10))
    transform = from_origin(x0, y0 + h * 10, 10, 10)
    lo0, la0 = VERS_WGS.transform(x0, y0)
    lo1, la1 = VERS_WGS.transform(x0 + w * 10, y0 + h * 10)
    cat = pystac_client.Client.open(STAC, modifier=planetary_computer.sign_inplace)
    annees, couches = [], []
    for a in range(2017, 2024):
        items = list(cat.search(collections=["io-lulc-annual-v02"], bbox=[lo0, la0, lo1, la1], datetime=f"{a}-01-01/{a}-12-31").items())
        if not items:
            print("pas d'occupation du sol pour", a)
            continue
        img = np.zeros((h, w), np.uint8)
        for it in items:
            with rasterio.open(it.assets["data"].href) as src, WarpedVRT(src, crs="EPSG:2154", transform=transform, width=w, height=h,
                                                                       resampling=Resampling.nearest, nodata=0) as vrt:
                v = vrt.read(1)
            img = np.where(img == 0, v, img)
        annees.append(a)
        couches.append(img)
        print(f"occupation du sol {a} : {len(items)} tuiles, bâti {(img == 7).mean():.1%} de la grille", flush=True)
    np.savez_compressed(f, classes=np.array(couches), annees=np.array(annees), bbox=np.array([x0, y0, x0 + w * 10, y0 + h * 10]))


def consommation_cerema() -> None:
    """Consommation annuelle d'espaces naturels, agricoles et forestiers de la commune (Cerema, fichiers fonciers) : la
    référence officielle du « zéro artificialisation nette »."""
    f = SOURCES / "conso_enaf.json"
    if f.exists():
        return
    import sqlite3
    res = obtenir("https://www.data.gouv.fr/api/1/datasets/6a01b9280dd2d45907e5fc61/", timeout=120).json()["resources"]
    print("ressources Cerema :", [(r["title"], r.get("format"), r.get("filesize")) for r in res])
    tmp = DATA / "tmp"
    tmp.mkdir(exist_ok=True)
    choix = [r for r in res if (r.get("format") or "").lower() in ("csv", "gpkg")]
    choix.sort(key=lambda r: ((r.get("format") or "").lower() != "csv", -(r.get("filesize") or 0)))
    ligne = None
    for r in choix:
        chemin = tmp / ("conso." + r["format"].lower())
        try:
            telecharger(r["url"], chemin)
            if chemin.suffix == ".csv":
                d = pd.read_csv(chemin, sep=None, engine="python", dtype=str)
            else:
                con = sqlite3.connect(chemin)
                tables = [t for (t,) in con.execute("select table_name from gpkg_contents")]
                d = None
                for t in tables:
                    cols = [c[1] for c in con.execute(f'pragma table_info("{t}")')]
                    cle = next((c for c in cols if c.lower() in ("idcom", "codgeo", "insee_com", "code_insee")), None)
                    if cle:
                        d = pd.read_sql(f'select * from "{t}" where "{cle}" = ?', con, params=(CODE_COMMUNE,)).astype(str)
                        d = d.rename(columns={cle: "idcom"})
                        break
                con.close()
                if d is None:
                    continue
            cle = next((c for c in d.columns if c.lower() in ("idcom", "codgeo", "insee_com", "code_insee")), None)
            sel = d[d[cle].astype(str) == CODE_COMMUNE] if cle else d.iloc[0:0]
            print(f"{r['title']} : {len(d)} lignes, colonnes {list(d.columns)[:40]}")
            if len(sel):
                ligne = sel.iloc[0].to_dict()
                break
        finally:
            chemin.unlink(missing_ok=True)
    if ligne is None:
        raise RuntimeError("commune absente des données Cerema")
    f.write_text(json.dumps({k: (None if v in ("None", "nan") else v) for k, v in ligne.items() if k.lower() not in ("geom", "geometry")}, ensure_ascii=False, indent=1))
    print("Cerema :", {k: v for k, v in list(ligne.items())[:30]})


def etape_sources() -> None:
    SOURCES.mkdir(parents=True, exist_ok=True)
    commune()
    obligatoires = {"carreaux": carreaux, "relief": relief, "meteo": meteo}
    facultatives = {"arrondissements": arrondissements, "bd_topo": diagnostic_bd_topo, "gtfs": gtfs, "espaces_verts": espaces_verts,
                    "landsat": landsat, "emplois": emplois, "parkings": parkings, "pvgis_incline": pvgis_incline, "zonage_old": zonage_old,
                    "hydrographie": hydrographie, "occupation_annuelle": occupation_annuelle, "conso_enaf": consommation_cerema}
    etat = {}
    for nom, fn in {**obligatoires, **facultatives}.items():
        t0 = time.time()
        try:
            fn()
            etat[nom] = "ok"
        except Exception as e:
            etat[nom] = f"échec : {type(e).__name__} : {str(e)[:200]}"
            traceback.print_exc()
            if nom in obligatoires:
                raise
        print(f"[{nom}] {etat[nom]} ({time.time() - t0:.0f} s)", flush=True)
    (SOURCES / "etat.json").write_text(json.dumps(etat, ensure_ascii=False, indent=1))
    manifeste = sorted(f"{p.name} {p.stat().st_size}" for p in SOURCES.glob("*") if p.name != "manifeste.txt")
    (DATA / "manifeste_sources.txt").write_text("\n".join(manifeste))


if __name__ == "__main__":
    etape = sys.argv[1] if len(sys.argv) > 1 else "tout"
    if etape in ("sources", "tout"):
        etape_sources()
    if etape in ("tuiles", "tout"):
        etape_tuiles()
