"""Téléchargement de la base du comparateur de territoires de l'INSEE (format long, ~4 millions de lignes).

Usage : python -m pipeline.telecharger
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
URL = "https://www.insee.fr/fr/statistiques/fichier/2521169/comparateur_csv.zip"


def telecharger(url: str = URL, dossier: Path = RAW) -> list[str]:
    dossier.mkdir(parents=True, exist_ok=True)
    r = requests.get(url, timeout=300, headers={"User-Agent": "Mozilla/5.0 (projet data open source)"})
    r.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        z.extractall(dossier)
        return z.namelist()


if __name__ == "__main__":
    print("Fichiers :", telecharger())
