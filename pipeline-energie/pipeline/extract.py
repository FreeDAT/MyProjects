"""Extraction : récupère la consommation et la production d'électricité (éCO2mix, RTE) et les températures
quotidiennes par département (Météo-France, publiées sur ODRÉ) jour par jour depuis l'API ODRÉ, et les
dépose dans une zone d'atterrissage partitionnée par date.

data/landing/eco2mix/date=AAAA-MM-JJ/eco2mix.csv
data/landing/temperature/date=AAAA-MM-JJ/temperature.csv

Chaque jour est un fichier indépendant : relancer l'extraction d'une date remplace le fichier (idempotence),
ce qui permet à l'orchestrateur de rejouer n'importe quel jour sans doublon.

Usage :
    python -m pipeline.extract --debut 2026-08-01 --fin 2026-08-31 [--source eco2mix|temperature|tout]
"""
from __future__ import annotations

import argparse
import io
import time
from datetime import date, datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
LANDING = ROOT / "data" / "landing" / "eco2mix"
LANDING_TEMP = ROOT / "data" / "landing" / "temperature"
API = "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/eco2mix-national-cons-def/exports/csv"
API_TEMP = "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/temperature-quotidienne-departementale/exports/csv"
COLONNES_TEMP = ["date_obs", "code_insee_departement", "tmin", "tmax", "tmoy"]
COLONNES = ["date_heure", "consommation", "prevision_j1", "nucleaire", "eolien", "solaire", "hydraulique", "gaz",
            "charbon", "fioul", "bioenergies", "pompage", "ech_physiques", "taux_co2"]


def jours(debut: date, fin: date):
    d = debut
    while d <= fin:
        yield d
        d += timedelta(days=1)


def appeler(url: str, params: dict, tentatives: int = 3) -> pd.DataFrame:
    for essai in range(1, tentatives + 1):
        try:
            r = requests.get(url, params=params, timeout=300)
            r.raise_for_status()
            return pd.read_csv(io.StringIO(r.text), sep=";", dtype={"code_insee_departement": str})
        except requests.RequestException:
            if essai == tentatives:
                raise
            time.sleep(5 * essai)
    raise RuntimeError("inaccessible")


def telecharger_temperatures(debut: date, fin: date) -> pd.DataFrame:
    """Températures minimale, maximale et moyenne de chaque département, un relevé par jour."""
    params = {"select": ",".join(COLONNES_TEMP), "delimiter": ";", "order_by": "date_obs",
              "where": f"date_obs >= date'{debut}' AND date_obs <= date'{fin}'"}
    return appeler(API_TEMP, params)


def ecrire_partitions_temperature(df: pd.DataFrame, landing: Path = LANDING_TEMP) -> dict[str, int]:
    df = df.dropna(subset=["tmoy"])
    lignes = {}
    for jour, bloc in df.groupby(df["date_obs"].astype(str).str[:10]):
        dossier = landing / f"date={jour}"
        dossier.mkdir(parents=True, exist_ok=True)
        bloc.to_csv(dossier / "temperature.csv", index=False)
        lignes[jour] = len(bloc)
    return lignes


def telecharger_periode(debut: date, fin: date, tentatives: int = 3) -> pd.DataFrame:
    """Un seul appel API pour toute la période, avec reprise en cas d'erreur réseau."""
    # Bornes en UTC des journées françaises demandées (le champ « date » de l'API est du texte, non filtrable)
    paris = ZoneInfo("Europe/Paris")
    t0 = datetime.combine(debut, dtime(0), paris).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    t1 = datetime.combine(fin + timedelta(days=1), dtime(0), paris).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    params = {"select": ",".join(COLONNES), "delimiter": ";",
              "where": f"date_heure >= date'{t0}' AND date_heure < date'{t1}'", "order_by": "date_heure"}
    for essai in range(1, tentatives + 1):
        try:
            r = requests.get(API, params=params, timeout=120)
            r.raise_for_status()
            return pd.read_csv(io.StringIO(r.text), sep=";")
        except requests.RequestException:
            if essai == tentatives:
                raise
            time.sleep(5 * essai)
    raise RuntimeError("inaccessible")


def ecrire_partitions(df: pd.DataFrame, landing: Path = LANDING) -> dict[str, int]:
    df = df.dropna(subset=["consommation"]).copy()
    df["jour"] = pd.to_datetime(df["date_heure"], utc=True).dt.tz_convert("Europe/Paris").dt.date.astype(str)
    lignes = {}
    for jour, bloc in df.groupby("jour"):
        dossier = landing / f"date={jour}"
        dossier.mkdir(parents=True, exist_ok=True)
        bloc.drop(columns="jour").to_csv(dossier / "eco2mix.csv", index=False)
        lignes[jour] = len(bloc)
    return lignes


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--debut", type=lambda s: datetime.strptime(s, "%Y-%m-%d").date(), required=True)
    p.add_argument("--fin", type=lambda s: datetime.strptime(s, "%Y-%m-%d").date(), required=True)
    p.add_argument("--source", choices=["eco2mix", "temperature", "tout"], default="tout")
    a = p.parse_args()
    if a.source in ("temperature", "tout"):
        t = ecrire_partitions_temperature(telecharger_temperatures(a.debut, a.fin))
        print(f"Températures : {len(t)} jours, {sum(t.values()):,} relevés départementaux")
        if a.source == "temperature":
            return
    lignes = ecrire_partitions(telecharger_periode(a.debut, a.fin))
    print(f"{len(lignes)} jours extraits, {sum(lignes.values()):,} relevés au pas de 30 minutes")
    manquants = [str(j) for j in jours(a.debut, a.fin) if str(j) not in lignes]
    if manquants:
        print("Jours sans données :", ", ".join(manquants[:10]), "…" if len(manquants) > 10 else "")


if __name__ == "__main__":
    main()
