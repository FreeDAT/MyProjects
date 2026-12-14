"""Téléchargement des fichiers annuels DVF géolocalisés (Etalab) pour toute la France.

Usage : python src/telecharger.py                # toutes les années publiées
        python src/telecharger.py --annees 2024 2025
"""
from __future__ import annotations

import argparse
import re
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
API = "https://www.data.gouv.fr/api/1/datasets/demandes-de-valeurs-foncieres-geolocalisees/"


def ressources() -> dict[int, dict]:
    jeu = requests.get(API, timeout=60).json()
    out = {}
    for r in jeu["resources"]:
        m = re.fullmatch(r"DVF (20\d\d)", r["title"].strip())
        if m:
            out[int(m.group(1))] = r
    return dict(sorted(out.items()))


def telecharger(annee: int, res: dict) -> Path:
    cible = DATA / f"dvf-full-{annee}.csv.gz"
    if cible.exists():
        return cible
    print(f"{res['title']} ({(res.get('filesize') or 0) / 1e6:.0f} Mo)…", flush=True)
    for essai in range(5):
        try:
            with requests.get(res["url"], stream=True, timeout=300) as r:
                r.raise_for_status()
                with open(cible.with_suffix(".part"), "wb") as f:
                    for morceau in r.iter_content(1 << 20):
                        f.write(morceau)
            cible.with_suffix(".part").rename(cible)
            return cible
        except requests.RequestException:
            if essai == 4:
                raise
            time.sleep(20 * (essai + 1))
    return cible


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--annees", nargs="+", type=int)
    args = p.parse_args()
    DATA.mkdir(exist_ok=True)
    dispo = ressources()
    for annee in args.annees or list(dispo):
        telecharger(annee, dispo[annee])
    print("Années :", ", ".join(str(a) for a in (args.annees or dispo)))


if __name__ == "__main__":
    main()
