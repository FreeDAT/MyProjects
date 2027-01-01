"""Télécharge les données publiques du projet (Marseille, seize arrondissements).

- Points d'apport volontaire (PAV) de la Métropole Aix-Marseille-Provence (data.gouv.fr).
- Rues d'OpenStreetMap (extrait Marseille de BBBike, .osm.pbf), pour la marche.
- Adresses de la Base Adresse Nationale, contours des IRIS (Géoplateforme) et population 2021
  par IRIS (Insee), pour compter les habitants desservis.

Tout est écrit dans data/, en GeoJSON (WGS 84) ou en CSV. Le fichier des PAV est gardé tel que
publié (data/pav_brut.*) puis normalisé dans data/pav.geojson : un point par PAV, avec son flux
(verre, emballages et papiers, ordures ménagères…) tel que le décrit la Métropole.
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
ENTETES = {"User-Agent": "portfolio-proximite-pav (github.com/FreeDAT/MyProjects)"}

PAV_API = "https://www.data.gouv.fr/api/1/datasets/points-dapport-volontaires/"
# Extrait de la ville (BBBike, quelques dizaines de Mo) ; à défaut, la région entière (Geofabrik),
# que RustGIS découpe à la zone d'étude.
OSM = ["https://download.bbbike.org/osm/bbbike/Marseille/Marseille.osm.pbf", "https://download.geofabrik.de/europe/france/provence-alpes-cote-d-azur-latest.osm.pbf"]
WFS_IRIS = (
    "https://data.geopf.fr/wfs/ows?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=STATISTICALUNITS.IRIS:contours_iris"
    "&OUTPUTFORMAT=application/json&SRSNAME=CRS:84&CQL_FILTER=code_insee%3D%27{code}%27"
)
POP_IRIS = "https://www.insee.fr/fr/statistiques/fichier/8268806/base-ic-evol-struct-pop-2021_csv.zip"
BAN = "https://adresse.data.gouv.fr/data/ban/adresses/latest/csv/adresses-13.csv.gz"
CONTOUR_MARSEILLE = "https://geo.api.gouv.fr/communes/13055?format=geojson&geometry=contour"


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


# ---------------------------------------------------------------------------------------------
# PAV : lecture tolérante du fichier publié (fonctions pures, testées)
# ---------------------------------------------------------------------------------------------

def coordonnees(ligne: dict) -> tuple[float, float] | None:
    """(lon, lat) d'une ligne de tableau, quelle que soit la façon dont elle les écrit."""
    cles = {k.lower().strip(): v for k, v in ligne.items() if isinstance(k, str)}
    for lon_k, lat_k in (("longitude", "latitude"), ("lon", "lat"), ("lng", "lat"), ("x_wgs84", "y_wgs84")):
        if cles.get(lon_k) not in (None, "") and cles.get(lat_k) not in (None, ""):
            try:
                return float(str(cles[lon_k]).replace(",", ".")), float(str(cles[lat_k]).replace(",", "."))
            except ValueError:
                pass
    for k in ("geo_point_2d", "geopoint", "coordonnees", "coordinates", "geo_point"):
        v = cles.get(k)
        if isinstance(v, dict) and "lat" in v and "lon" in v:
            return float(v["lon"]), float(v["lat"])
        if isinstance(v, str):
            n = re.findall(r"-?\d+(?:\.\d+)?", v)
            if len(n) >= 2:
                a, b = float(n[0]), float(n[1])
                return (b, a) if a > b else (a, b)  # « lat, lon » : en France la latitude dépasse la longitude
    return None


def flux(props: dict) -> str:
    """Le flux d'un PAV, ramené à quelques catégories à partir des champs publiés."""
    texte = " ".join(str(v) for k, v in props.items() if isinstance(v, str) and re.search(r"type|flux|dechet|déchet|nature|categ|famille|matiere", k, re.I)).lower()
    if not texte:
        texte = " ".join(str(v) for v in props.values() if isinstance(v, str)).lower()
    for motif, nom in ((r"verre", "verre"), (r"textile|tlc|vêtement|vetement", "textiles"), (r"papier|carton|emballage|multimat|recycl|jaune|bleu", "emballages et papiers"), (r"ordure|om\b|ménag|menag|résiduel|residuel|gris", "ordures ménagères"), (r"bio|alimentaire|compost", "biodéchets")):
        if re.search(motif, texte):
            return nom
    return "autre"


def dans_marseille(props: dict, lon: float, lat: float, contour=None) -> bool:
    texte = " ".join(str(v) for v in props.values() if isinstance(v, (str, int)))
    if re.search(r"\b132(0[1-9]|1[0-6])\b|\b130(0[1-9]|1[0-6])\b|marseille", texte, re.I):
        return True
    return contour is not None and contour.contains(__import__("shapely.geometry", fromlist=["Point"]).Point(lon, lat))


def pav() -> dict:
    from shapely.geometry import shape

    contour = shape(obtenir(CONTOUR_MARSEILLE).json()["geometry"])
    meta = obtenir(PAV_API).json()
    ressources = sorted(meta.get("resources", []), key=lambda r: {"geojson": 0, "json": 1, "csv": 2}.get((r.get("format") or "").lower(), 9))
    for r in ressources:
        fmt = (r.get("format") or "").lower()
        if fmt not in ("geojson", "json", "csv"):
            continue
        brut = obtenir(r["url"]).content
        ecrire(f"pav_brut.{fmt}", brut)
        entites = []
        if fmt in ("geojson", "json"):
            doc = json.loads(brut)
            lignes = doc["features"] if isinstance(doc, dict) and "features" in doc else doc
            for i, f in enumerate(lignes):
                props = f.get("properties", f) if isinstance(f, dict) else {}
                geo = f.get("geometry") if isinstance(f, dict) else None
                xy = tuple(geo["coordinates"][:2]) if geo and geo.get("type") == "Point" else coordonnees(props)
                if xy and dans_marseille(props, *xy, contour):
                    entites.append(point(xy[0], xy[1], {"id": str(props.get("id") or props.get("identifiant") or i), "flux": flux(props)}))
        else:
            texte = brut.decode("utf-8-sig", errors="replace")
            sep = ";" if texte.count(";") > texte.count(",") else ","
            for i, ligne in enumerate(csv.DictReader(io.StringIO(texte), delimiter=sep)):
                xy = coordonnees(ligne)
                if xy and dans_marseille(ligne, *xy, contour):
                    entites.append(point(xy[0], xy[1], {"id": str(ligne.get("id") or ligne.get("identifiant") or i), "flux": flux(ligne)}))
        if entites:
            ecrire("pav.geojson", collection(entites))
            return {"ressource": r.get("title"), "format": fmt, "url": r["url"], "pav": len(entites), "mis_a_jour": r.get("last_modified")}
    raise RuntimeError(f"aucune ressource lisible : {[(r.get('title'), r.get('format')) for r in ressources]}")


# ---------------------------------------------------------------------------------------------
# Autres couches
# ---------------------------------------------------------------------------------------------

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
            entites.append({"type": "Feature", "properties": {"code_iris": p["code_iris"], "nom_iris": p["nom_iris"]}, "geometry": f["geometry"]})
    ecrire("iris.geojson", collection(entites))
    z = zipfile.ZipFile(io.BytesIO(obtenir(POP_IRIS).content))
    nom = next(n for n in z.namelist() if n.lower().endswith(".csv"))
    lignes = csv.DictReader(io.StringIO(z.read(nom).decode("utf-8-sig")), delimiter=";")
    with (DATA / "iris.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["code_iris", "population"])
        for l in lignes:
            if l["IRIS"].startswith("132"):
                w.writerow([l["IRIS"], l["P21_POP"]])
    return len(entites)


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


def main() -> None:
    DATA.mkdir(exist_ok=True)
    source = {"pav": pav(), "osm": rues(), "iris": iris(), "adresses": adresses(), "telecharge_le": time.strftime("%Y-%m-%d", time.gmtime())}
    ecrire("source.json", source)
    print(json.dumps(source, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
