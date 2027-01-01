"""Télécharge les données publiques du projet (Marseille, seize arrondissements).

- Horaires du réseau RTM (GTFS, transport.data.gouv.fr).
- Rues d'OpenStreetMap (extrait Marseille de BBBike, au format .osm.pbf), pour la marche.
- Contours des IRIS (WFS de la Géoplateforme, IGN et Insee).
- Population 2021 par IRIS (recensement, Insee) et revenu disponible médian 2021 par IRIS (Filosofi).
- Adresses de la Base Adresse Nationale, pour répartir la population dans chaque IRIS.
- Destinations : hôpitaux et sites universitaires (OpenStreetMap, via Overpass), lycées
  (annuaire de l'Éducation nationale).

Tout est écrit dans data/, en GeoJSON (WGS 84) ou en CSV.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import re
import time
import zipfile
from pathlib import Path

import requests

RACINE = Path(__file__).resolve().parent.parent
DATA = RACINE / "data"
CODES = [f"132{i:02d}" for i in range(1, 17)]
ENTETES = {"User-Agent": "portfolio-acces-services-tc (github.com/FreeDAT/MyProjects)"}

GTFS_API = "https://transport.data.gouv.fr/api/datasets"
# Extrait de la ville (BBBike, quelques dizaines de Mo) ; à défaut, la région entière (Geofabrik),
# que RustGIS découpe à la zone d'étude.
OSM = ["https://download.bbbike.org/osm/bbbike/Marseille/Marseille.osm.pbf", "https://download.geofabrik.de/europe/france/provence-alpes-cote-d-azur-latest.osm.pbf"]
WFS_IRIS = (
    "https://data.geopf.fr/wfs/ows?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=STATISTICALUNITS.IRIS:contours_iris"
    "&OUTPUTFORMAT=application/json&SRSNAME=CRS:84&CQL_FILTER=code_insee%3D%27{code}%27"
)
POP_IRIS = "https://www.insee.fr/fr/statistiques/fichier/8268806/base-ic-evol-struct-pop-2021_csv.zip"
FILOSOFI_PAGE = "https://www.insee.fr/fr/statistiques/8229323"
BAN = "https://adresse.data.gouv.fr/data/ban/adresses/latest/csv/adresses-13.csv.gz"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
LYCEES = (
    "https://data.education.gouv.fr/api/explore/v2.1/catalog/datasets/fr-en-annuaire-education/exports/json"
    "?where=code_postal%20like%20%22130%25%22%20and%20nom_commune%20like%20%22Marseille%25%22%20and%20type_etablissement%3D%22Lyc%C3%A9e%22"
    "&select=identifiant_de_l_etablissement,nom_etablissement,statut_public_prive,latitude,longitude"
)


def obtenir(url: str, essais: int = 5, **kw) -> requests.Response:
    for i in range(essais):
        try:
            r = requests.get(url, headers=ENTETES, timeout=(30, 600), **kw)
            r.raise_for_status()
            return r
        except requests.RequestException as erreur:
            if i == essais - 1:
                raise RuntimeError(f"{url} : {erreur}") from erreur
            time.sleep(10 * (i + 1))
    raise AssertionError


def collection(entites: list[dict]) -> dict:
    return {"type": "FeatureCollection", "features": entites}


def point(lon: float, lat: float, props: dict) -> dict:
    return {"type": "Feature", "properties": props, "geometry": {"type": "Point", "coordinates": [lon, lat]}}


def ecrire(nom: str, contenu) -> None:
    chemin = DATA / nom
    if isinstance(contenu, (bytes, bytearray)):
        chemin.write_bytes(contenu)
    else:
        chemin.write_text(json.dumps(contenu, ensure_ascii=False), encoding="utf-8")


def gtfs() -> str:
    for jeu in obtenir(GTFS_API).json():
        if "aix-marseille" not in (jeu.get("title") or "").lower():
            continue
        for res in jeu.get("resources", []):
            if (res.get("format") or "").upper() == "GTFS" and "RTM" in (res.get("title") or ""):
                ecrire("rtm_gtfs.zip", obtenir(res.get("original_url") or res["url"]).content)
                return res["title"]
    raise RuntimeError("GTFS RTM introuvable sur transport.data.gouv.fr")


def rues() -> str:
    for url in OSM:
        try:
            ecrire("marseille.osm.pbf", obtenir(url, essais=2).content)
            return url
        except RuntimeError as erreur:
            print("rues :", erreur)
    raise RuntimeError("aucun extrait OpenStreetMap téléchargé")


def iris() -> int:
    entites = []
    for code in CODES:
        for f in obtenir(WFS_IRIS.format(code=code)).json()["features"]:
            p = f["properties"]
            entites.append({"type": "Feature", "properties": {"code_iris": p["code_iris"], "nom_iris": p["nom_iris"], "commune": p["code_insee"]}, "geometry": f["geometry"]})
    ecrire("iris.geojson", collection(entites))
    return len(entites)


def _csv_du_zip(contenu: bytes, motif: str) -> csv.DictReader:
    z = zipfile.ZipFile(io.BytesIO(contenu))
    nom = next(n for n in z.namelist() if re.search(motif, n, re.I) and n.lower().endswith(".csv"))
    texte = z.read(nom).decode("utf-8-sig")
    return csv.DictReader(io.StringIO(texte), delimiter=";")


def population_et_revenus() -> int:
    pop = {l["IRIS"]: l["P21_POP"] for l in _csv_du_zip(obtenir(POP_IRIS).content, r"pop") if l["IRIS"].startswith("132")}
    page = obtenir(FILOSOFI_PAGE).text
    liens = re.findall(r'href="([^"]*fichier/8229323/[^"]*)"', page)
    lien = next(l for l in liens if "DISP" in l.upper() and "CSV" in l.upper())
    lien = lien if lien.startswith("http") else "https://www.insee.fr" + lien
    revenu = {l["IRIS"]: l.get("DISP_MED21", "") for l in _csv_du_zip(obtenir(lien).content, r"DISP") if l["IRIS"].startswith("132")}
    with (DATA / "iris.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["code_iris", "population", "revenu_median"])
        for code in sorted(pop):
            w.writerow([code, pop[code], revenu.get(code, "")])
    return len(pop)


def adresses() -> int:
    texte = gzip.decompress(obtenir(BAN).content).decode("utf-8")
    entites, vus = [], set()
    for l in csv.DictReader(io.StringIO(texte), delimiter=";"):
        if l.get("code_insee") in CODES and l["id"] not in vus:
            try:
                entites.append(point(float(l["lon"]), float(l["lat"]), {"id": l["id"]}))
                vus.add(l["id"])
            except (KeyError, ValueError):
                continue
    ecrire("adresses.geojson", collection(entites))
    return len(entites)


def overpass(filtre: str) -> list[dict]:
    requete = f'[out:json][timeout:180];area["ref:INSEE"="13055"]["boundary"="administrative"]->.a;({filtre});out center tags;'
    for url in OVERPASS:
        try:
            return obtenir(url, params={"data": requete}).json()["elements"]
        except (RuntimeError, ValueError) as erreur:
            print("overpass :", erreur)
    raise RuntimeError("Overpass indisponible")


def destinations() -> dict:
    volumes = {}
    for nom, filtre in (("hopitaux", 'nwr["amenity"="hospital"](area.a);'), ("universites", 'nwr["amenity"="university"](area.a);')):
        entites = []
        for e in overpass(filtre):
            lon, lat = (e["lon"], e["lat"]) if "lon" in e else (e["center"]["lon"], e["center"]["lat"])
            entites.append(point(lon, lat, {"id": f"{e['type']}/{e['id']}", "nom": e.get("tags", {}).get("name", "")}))
        if not entites:
            raise RuntimeError(f"Overpass : aucun {nom}")
        ecrire(f"{nom}.geojson", collection(entites))
        volumes[nom] = len(entites)
    lycees = [
        point(float(l["longitude"]), float(l["latitude"]), {"id": l["identifiant_de_l_etablissement"], "nom": l["nom_etablissement"], "statut": l["statut_public_prive"]})
        for l in obtenir(LYCEES).json()
        if l.get("latitude") and l.get("longitude")
    ]
    if not lycees:
        raise RuntimeError("annuaire de l'Éducation nationale : aucun lycée à Marseille")
    ecrire("lycees.geojson", collection(lycees))
    volumes["lycees"] = len(lycees)
    return volumes


def main() -> None:
    DATA.mkdir(exist_ok=True)
    source = {"gtfs": gtfs(), "osm": rues(), "iris": iris(), "iris_population": population_et_revenus(), "adresses": adresses(), **destinations()}
    source["telecharge_le"] = time.strftime("%Y-%m-%d", time.gmtime())
    ecrire("source.json", source)
    print(json.dumps(source, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
