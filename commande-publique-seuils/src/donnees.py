"""Données essentielles de la commande publique (DECP), marchés notifiés de 2018 à 2026.

Deux jeux du ministère de l'Économie, aux formats de 2019 et de 2022, exportés avec les seules colonnes utiles,
puis fusionnés et dédoublonnés (un même marché peut être remonté par plusieurs plateformes).

Usage : python src/donnees.py
"""
from __future__ import annotations

import io
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
EXPORT = "https://data.economie.gouv.fr/api/explore/v2.1/catalog/datasets/{jeu}/exports/csv"
JEUX = ["decp-v3-marches-valides", "decp-2022-marches-valides"]
COLONNES = ["id", "nature", "procedure", "codecpv", "acheteur_id", "datenotification", "montant", "offresrecues", "lieuexecution_code"]


def exporter(jeu: str) -> pd.DataFrame:
    r = requests.get(EXPORT.format(jeu=jeu), params={"select": ",".join(COLONNES), "delimiter": ";"}, timeout=1800)
    r.raise_for_status()
    d = pd.read_csv(io.BytesIO(r.content), sep=";", dtype=str)
    d["jeu"] = jeu
    print(f"{jeu} : {len(d):,} lignes")
    return d


def nettoyer(d: pd.DataFrame) -> pd.DataFrame:
    d = d.copy()
    d["montant"] = pd.to_numeric(d["montant"], errors="coerce")
    d["date"] = pd.to_datetime(d["datenotification"], errors="coerce")
    d["offres"] = pd.to_numeric(d["offresrecues"], errors="coerce")
    d = d.dropna(subset=["montant", "date"])
    d = d[(d["date"] >= "2019-01-01") & d["montant"].between(1000, 1e9)]
    d["cpv2"] = d["codecpv"].astype(str).str[:2]
    d["categorie"] = d["cpv2"].map(lambda c: "travaux" if c == "45" else "fournitures et services")
    d["accord_cadre"] = d["nature"].astype(str).str.contains("accord", case=False)
    d = d.drop_duplicates(["acheteur_id", "date", "montant", "codecpv"])
    return d[["id", "acheteur_id", "date", "montant", "categorie", "cpv2", "procedure", "accord_cadre", "offres", "lieuexecution_code", "jeu"]]


def main() -> None:
    DATA.mkdir(exist_ok=True)
    d = nettoyer(pd.concat([exporter(j) for j in JEUX], ignore_index=True))
    d.to_csv(DATA / "marches.csv.gz", index=False)
    print(f"{len(d):,} marchés après nettoyage ; {d['date'].min().date()} → {d['date'].max().date()}")
    print(d.groupby(d["date"].dt.year).size().to_string())


if __name__ == "__main__":
    main()
