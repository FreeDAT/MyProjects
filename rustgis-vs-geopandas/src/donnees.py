"""Télécharge les données réelles de Marseille (seize arrondissements) et les écrit en GeoJSON.

- Bâtiments et parcelles : cadastre Etalab (cadastre.data.gouv.fr), un fichier par arrondissement.
- Adresses : Base Adresse Nationale (adresse.data.gouv.fr), fichier du département 13, filtré.
- Contours des arrondissements : API Découpage administratif (geo.api.gouv.fr).

Les quatre couches gardent un identifiant stable (`id`) pour apparier les résultats des deux
moteurs. Rien n'est modifié dans les géométries : les deux moteurs lisent les mêmes fichiers.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import time
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DATA = RACINE / "data"
CODES = [f"132{i:02d}" for i in range(1, 17)]

CADASTRE = "https://cadastre.data.gouv.fr/data/etalab-cadastre/latest/geojson/communes/13/{code}/cadastre-{code}-{couche}.json.gz"
BAN = "https://adresse.data.gouv.fr/data/ban/adresses/latest/csv/adresses-13.csv.gz"
CONTOUR = "https://geo.api.gouv.fr/communes/{code}?type=arrondissement-municipal&format=geojson&geometry=contour&fields=code,nom"


def telecharger(url: str, essais: int = 5) -> bytes:
    for i in range(essais):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "banc-rustgis-geopandas"}), timeout=120) as r:
                return r.read()
        except Exception as erreur:  # noqa: BLE001
            if i == essais - 1:
                raise RuntimeError(f"{url} : {erreur}") from erreur
            time.sleep(5 * (i + 1))
    raise AssertionError


def _collection(entites: list[dict]) -> dict:
    return {"type": "FeatureCollection", "features": entites}


def cadastre(couche: str) -> list[dict]:
    entites = []
    for code in CODES:
        brut = telecharger(CADASTRE.format(code=code, couche=couche))
        donnees = json.loads(gzip.decompress(brut) if brut[:2] == b"\x1f\x8b" else brut)
        for i, f in enumerate(donnees["features"]):
            p = f.get("properties") or {}
            # Les parcelles ont un identifiant ; les bâtiments du cadastre Etalab n'en ont pas :
            # on leur en donne un, stable pour un même fichier (arrondissement et rang).
            ident = p.get("id") or f.get("id") or f"{code}-B{i:06d}"
            if not f.get("geometry"):
                continue
            entites.append({"type": "Feature", "properties": {"id": str(ident), "commune": str(p.get("commune", code))}, "geometry": f["geometry"]})
    # Un bâtiment à cheval sur deux arrondissements peut figurer dans les deux fichiers.
    vus, uniques = set(), []
    for f in entites:
        if f["properties"]["id"] not in vus:
            vus.add(f["properties"]["id"])
            uniques.append(f)
    return uniques


def adresses() -> list[dict]:
    texte = gzip.decompress(telecharger(BAN)).decode("utf-8")
    entites, vus = [], set()
    for ligne in csv.DictReader(io.StringIO(texte), delimiter=";"):
        if ligne.get("code_insee") not in CODES or ligne["id"] in vus:
            continue
        try:
            lon, lat = float(ligne["lon"]), float(ligne["lat"])
        except (KeyError, ValueError):
            continue
        vus.add(ligne["id"])
        entites.append({"type": "Feature", "properties": {"id": ligne["id"], "commune": ligne["code_insee"]}, "geometry": {"type": "Point", "coordinates": [lon, lat]}})
    return entites


def arrondissements() -> list[dict]:
    entites = []
    for code in CODES:
        f = json.loads(telecharger(CONTOUR.format(code=code)))
        entites.append({"type": "Feature", "properties": {"code": f["properties"]["code"], "nom": f["properties"]["nom"]}, "geometry": f["geometry"]})
    return entites


def main() -> None:
    DATA.mkdir(exist_ok=True)
    couches = {"arrondissements": arrondissements(), "adresses": adresses(), "batiments": cadastre("batiments"), "parcelles": cadastre("parcelles")}
    for nom, entites in couches.items():
        (DATA / f"{nom}.geojson").write_text(json.dumps(_collection(entites), ensure_ascii=False), encoding="utf-8")
        print(f"{nom:16s} {len(entites):>8d} entités")
    source = {
        "cadastre": "Cadastre Etalab, millésime « latest » (cadastre.data.gouv.fr), Licence Ouverte 2.0",
        "adresses": "Base Adresse Nationale (adresse.data.gouv.fr), Licence Ouverte 2.0",
        "arrondissements": "API Découpage administratif (geo.api.gouv.fr)",
        "telecharge_le": time.strftime("%Y-%m-%d", time.gmtime()),
    }
    (DATA / "source.json").write_text(json.dumps(source, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
