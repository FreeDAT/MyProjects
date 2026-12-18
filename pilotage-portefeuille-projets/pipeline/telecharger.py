"""Télécharge toutes les éditions du Panorama des grands projets numériques de l'État (DINUM, data.gouv.fr).

Une édition par fichier : le tableur (xlsx) quand il existe, sinon le CSV. Les fichiers bruts sont
conservés dans sources/ (Licence Ouverte), avec un index des éditions.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import requests

RACINE = Path(__file__).resolve().parents[1]
SOURCES = RACINE / "sources"
DATASET = "panorama-des-grands-projets-numeriques-de-letat"


def main() -> None:
    SOURCES.mkdir(exist_ok=True)
    d = requests.get(f"https://www.data.gouv.fr/api/1/datasets/{DATASET}/", timeout=60).json()
    par_edition: dict[str, dict] = {}
    for r in d["resources"]:
        fmt = (r.get("format") or "").lower()
        if fmt not in ("xlsx", "csv"):
            continue
        m = re.search(r"(20\d{2})(\d{2})(\d{2})?", r["title"])
        if not m:
            continue
        cle = m.group(1) + "-" + m.group(2)
        # le tableur est préféré au CSV (encodages variables)
        if cle in par_edition and par_edition[cle]["format"] == "xlsx":
            continue
        par_edition[cle] = {"titre": r["title"], "format": fmt, "url": r["url"]}
    index = {}
    for cle, r in sorted(par_edition.items()):
        nom = f"panorama_{cle}.{r['format']}"
        (SOURCES / nom).write_bytes(requests.get(r["url"], timeout=120).content)
        index[cle] = {"fichier": nom, "titre": r["titre"], "url": r["url"]}
        print(cle, nom)
    (SOURCES / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
