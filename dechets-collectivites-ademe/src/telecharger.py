"""Téléchargement des enquêtes collecte et traitement de l'ADEME (base SINOE, data.ademe.fr).

Jeux utilisés (API data-fair de l'ADEME, sans clé) :
- Indicateurs COLLECTE - Performance : kg par habitant et par an, par collectivité et par flux
- Indicateurs COLLECTE - Tonnage des flux : tonnes par collectivité et par flux
- Indicateurs ACTEUR : typologie d'habitat et population desservie de chaque collectivité
- Destination des DMA collectés par type de traitement : tonnes par département et par filière

Usage : python src/telecharger.py
"""
from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
API = "https://data.ademe.fr/data-fair/api/v1/datasets/{id}/lines"
JEUX = {
    "performance": "k9lr0llpdxbho37mz43fmrud",
    "tonnage": "zn-zvnx0pwxl6ovla7u1bx-9",
    "acteurs": "34yfa-k9q2kzkmsw8j6l42-5",
    "destination": "sinoe-(r)-destination-des-dma-collectes-par-type-de-traitement",
}
ENTETES = {"User-Agent": "Mozilla/5.0 (projet data open source)"}


def lignes(id_jeu: str, taille: int = 10000) -> pd.DataFrame:
    """Toutes les lignes d'un jeu, en suivant la pagination `next` de data-fair."""
    url, params, morceaux = API.format(id=requests.utils.quote(id_jeu, safe="")), {"size": taille}, []
    while url:
        for essai in range(6):
            try:
                r = requests.get(url, params=params, timeout=180, headers=ENTETES)
                r.raise_for_status()
                break
            except requests.RequestException:
                if essai == 5:
                    raise
                time.sleep(10 * (essai + 1))
        j = r.json()
        morceaux.append(pd.DataFrame(j["results"]))
        url, params = j.get("next"), None
    d = pd.concat(morceaux, ignore_index=True)
    return d.drop(columns=[c for c in d.columns if c.startswith("_")])


def main() -> None:
    DATA.mkdir(exist_ok=True)
    for nom, id_jeu in JEUX.items():
        d = lignes(id_jeu)
        d.to_csv(DATA / f"{nom}.csv.gz", index=False)
        print(f"{nom:12s} {len(d):>7,d} lignes")


if __name__ == "__main__":
    main()
