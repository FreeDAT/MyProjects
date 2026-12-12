"""Données du jumeau des crues de l'Huveaune : mesures de débit, terrain LiDAR, rivière, bâtiments, habitants, crue de référence.

- Hub'Eau hydrométrie : stations de Roquevaire, Aubagne et Marseille ; débits et hauteurs maximaux journaliers
  (historique) et mesures toutes les 5 à 15 minutes (30 derniers jours).
- IGN, LiDAR HD : modèle numérique de terrain à 3 m (service WMS de la Géoplateforme, valeurs en flottants),
  complété par le RGE ALTI là où le LiDAR manque.
- IGN, BD TOPO : tracé de l'Huveaune et bâtiments (hauteur, usage, nombre de logements).
- Insee, Filosofi 2021 : habitants au carreau de 200 m.
- DDTM des Bouches-du-Rhône : cotes des plus hautes eaux (PHE) de la crue centennale de référence (PPRI).

Usage : python src/donnees.py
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
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
HUBEAU = "https://hubeau.eaufrance.fr/api/v2/hydrometrie"
WMS = "https://data.geopf.fr/wms-r"
WFS = "https://data.geopf.fr/wfs/ows"
COUCHE_LIDAR = "IGNF_LIDAR-HD_MNT_ELEVATION.ELEVATIONGRIDCOVERAGE.LAMB93"
COUCHE_RGE = "ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES"
PHE = ("https://ogc.geo-ide.developpement-durable.gouv.fr/wxs?map=/opt/data/stack/mapfiles/1.4/org_37966/"
       "9f4d8e79-4bd7-4aaf-85d4-e83bd83ae7ae.internet.map&SERVICE=WFS&VERSION=1.1.0&REQUEST=GetFeature"
       "&TYPENAME=ms:L_PHE_Q100_HUVEAUNE_S_013&MAXFEATURES=20000")
URL_CARREAUX = "https://www.insee.fr/fr/statistiques/fichier/8735162/Filosofi2021_carreaux_200m_csv.zip"
STATIONS = {"Y441403001": "Roquevaire", "Y442404001": "Aubagne", "Y442501301": "Marseille"}
ZONE = (891000.0, 6241000.0, 913500.0, 6256000.0)       # Lambert-93 : de Roquevaire à la mer
RES = 3.0                                               # m
TUILE = 2048                                            # pixels par côté de tuile WMS
ENTETES = {"User-Agent": "Mozilla/5.0 (projet data open source)"}
L93 = Transformer.from_crs("EPSG:4326", "EPSG:2154", always_xy=True)


def obtenir(url: str, params: dict | None = None, essais: int = 5, timeout: float = 180) -> requests.Response:
    for k in range(essais):
        try:
            r = requests.get(url, params=params, timeout=timeout, headers=ENTETES)
            if r.status_code in (200, 206):
                return r
            print("HTTP", r.status_code, url[:90])
        except requests.RequestException as e:
            print("erreur réseau :", type(e).__name__)
        time.sleep(5 * (k + 1))
    raise RuntimeError(f"échec : {url[:120]}")


# ---------- Hub'Eau ----------
def stations() -> pd.DataFrame:
    r = obtenir(f"{HUBEAU}/referentiel/stations", {"code_station": ",".join(STATIONS), "format": "json", "size": 20}).json()
    d = pd.DataFrame(r["data"])[["code_station", "code_site", "libelle_station", "longitude_station", "latitude_station", "date_ouverture_station"]]
    d["nom"] = d["code_station"].map(STATIONS)
    d["x"], d["y"] = L93.transform(d["longitude_station"].to_numpy(), d["latitude_station"].to_numpy())
    return d


def paginer(url: str, params: dict) -> list[dict]:
    out, suivant = [], None
    while True:
        r = obtenir(suivant) if suivant else obtenir(url, params)
        j = r.json()
        out += j.get("data", [])
        suivant = j.get("next")
        if not suivant or not j.get("data"):
            return out


def historique(site: str, grandeur: str, depuis: int = 1990) -> pd.Series:
    """Série journalière élaborée (QIXnJ : débit maximal du jour en l/s ; HIXnJ : hauteur maximale en mm), année par année."""
    lignes = []
    for annee in range(depuis, pd.Timestamp.now().year + 1):
        lignes += paginer(f"{HUBEAU}/obs_elab", {"code_entite": site, "grandeur_hydro_elab": grandeur, "size": 20000,
                                                 "date_debut_obs_elab": f"{annee}-01-01", "date_fin_obs_elab": f"{annee}-12-31"})
    if not lignes:
        return pd.Series(dtype=float)
    d = pd.DataFrame(lignes).dropna(subset=["resultat_obs_elab"])
    return d.groupby("date_obs_elab")["resultat_obs_elab"].max().rename(grandeur)


def recentes(station: str, grandeur: str) -> pd.Series:
    lignes = paginer(f"{HUBEAU}/observations_tr", {"code_entite": station, "grandeur_hydro": grandeur, "size": 20000, "sort": "asc"})
    if not lignes:
        return pd.Series(dtype=float)
    d = pd.DataFrame(lignes)
    return d.groupby("date_obs")["resultat_obs"].mean().rename(grandeur)


def hydrometrie() -> None:
    st = stations()
    st.to_csv(DATA / "stations.csv", index=False)
    for _, s in st.iterrows():
        f = DATA / f"journalier_{s['code_station']}.csv"
        depuis = pd.Timestamp.now().year - 1 if f.exists() else 1990     # déjà en cache : on ne relit que les deux dernières années
        h = pd.concat([historique(s["code_site"], g, depuis) for g in ("QIXnJ", "HIXnJ", "QmnJ")], axis=1)
        if f.exists():
            ancien = pd.read_csv(f, index_col=0)
            h = pd.concat([ancien[ancien.index < f"{depuis}-01-01"], h])
        h.to_csv(f)
        r = pd.concat([recentes(s["code_station"], g) for g in ("Q", "H")], axis=1)
        r.to_csv(DATA / f"recent_{s['code_station']}.csv")
        print(f"{s['nom']} : {h['QIXnJ'].notna().sum()} jours de débit maximal, {len(r)} mesures récentes")


# ---------- Rivière ----------
def wfs(couche: str, bbox: tuple[float, float, float, float], page: int = 5000) -> list[dict]:
    out, debut = [], 0
    while True:
        j = obtenir(WFS, {"SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "TYPENAMES": couche, "outputFormat": "application/json",
                          "srsName": "EPSG:2154", "BBOX": f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]},EPSG:2154", "count": page,
                          "startIndex": debut}).json()
        f = j.get("features", [])
        out += f
        if len(f) < page:
            return out
        debut += page


def riviere() -> None:
    f = wfs("BDTOPO_V3:troncon_hydrographique", ZONE)
    garde = [x for x in f if "huveaune" in str(x["properties"].get("cpx_toponyme_de_cours_d_eau") or "").lower()]
    (DATA / "huveaune.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": garde}))
    print(f"{len(garde)} tronçons de l'Huveaune sur {len(f)} tronçons hydrographiques")


# ---------- Terrain ----------
def tuile_mnt(couche: str, x0: float, y0: float) -> np.ndarray:
    cote = TUILE * RES
    r = obtenir(WMS, {"SERVICE": "WMS", "VERSION": "1.3.0", "REQUEST": "GetMap", "LAYERS": couche, "STYLES": "", "CRS": "EPSG:2154",
                      "BBOX": f"{x0},{y0},{x0 + cote},{y0 + cote}", "WIDTH": TUILE, "HEIGHT": TUILE, "FORMAT": "image/x-bil;bits=32"})
    if "bil" not in r.headers.get("content-type", ""):
        raise RuntimeError(f"réponse inattendue : {r.text[:200]}")
    z = np.frombuffer(r.content, dtype="<f4").reshape(TUILE, TUILE).copy()
    z[(z < -100) | (z > 5000)] = np.nan
    return z


def mnt(couloir) -> None:
    """Tuiles de 6 km à 3 m, seulement celles qui touchent le couloir de la rivière."""
    cote = TUILE * RES
    for i, x0 in enumerate(np.arange(ZONE[0], ZONE[2], cote)):
        for j, y0 in enumerate(np.arange(ZONE[1], ZONE[3], cote)):
            f = DATA / f"mnt_{i}_{j}.npy"
            if f.exists():
                continue
            from shapely.geometry import box
            if not couloir.intersects(box(x0, y0, x0 + cote, y0 + cote)):
                continue
            z = tuile_mnt(COUCHE_LIDAR, x0, y0)
            if np.isnan(z).mean() > 0.001:
                z2 = tuile_mnt(COUCHE_RGE, x0, y0)
                z = np.where(np.isnan(z), z2, z)
            np.save(f, z)
            print(f"tuile {i},{j} : {np.nanmin(z):.1f} à {np.nanmax(z):.1f} m, {np.isnan(z).mean():.1%} sans valeur")


# ---------- Bâtiments ----------
def batiments(couloir) -> None:
    f = DATA / "batiments.geojson"
    if f.exists():
        return
    xmin, ymin, xmax, ymax = couloir.bounds
    from shapely.geometry import box
    feats = {}
    for x0 in np.arange(xmin, xmax, 2000):
        for y0 in np.arange(ymin, ymax, 2000):
            b = box(x0, y0, x0 + 2000, y0 + 2000)
            if not couloir.intersects(b):
                continue
            for ft in wfs("BDTOPO_V3:batiment", b.bounds):
                feats[ft["properties"]["cleabs"]] = {"type": "Feature", "geometry": ft["geometry"], "properties": {
                    k: ft["properties"].get(k) for k in ("cleabs", "usage_1", "hauteur", "nombre_de_logements", "nombre_d_etages", "altitude_minimale_sol")}}
    f.write_text(json.dumps({"type": "FeatureCollection", "features": list(feats.values())}))
    print(f"{len(feats)} bâtiments dans le couloir")


# ---------- Crue de référence ----------
def phe() -> None:
    t = obtenir(PHE).text
    pts = re.findall(r"<gml:pos>([\d.]+) ([\d.]+)</gml:pos>\s*</gml:Point>\s*</ms:geometry>\s*<ms:cotefileau>([-\d.]+)</ms:cotefileau>", t)
    d = pd.DataFrame(pts, columns=["x", "y", "cote"]).astype(float)
    d.to_csv(DATA / "phe_q100.csv", index=False)
    print(f"{len(d)} points de cote des plus hautes eaux (crue centennale de référence)")


# ---------- Habitants ----------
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


def commune_marseille() -> None:
    f = DATA / "marseille.geojson"
    if not f.exists():
        f.write_text(obtenir("https://geo.api.gouv.fr/communes/13055", {"geometry": "contour", "format": "geojson"}).text)


def main() -> None:
    DATA.mkdir(exist_ok=True)
    hydrometrie()
    commune_marseille()
    riviere()
    from modele import couloir_riviere
    couloir = couloir_riviere()
    mnt(couloir)
    batiments(couloir)
    phe()
    carreaux()


if __name__ == "__main__":
    main()
