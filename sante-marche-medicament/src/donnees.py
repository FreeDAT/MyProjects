"""Données : Open Medic (Assurance Maladie), médicaments délivrés en pharmacie de ville et remboursés par tous les
régimes, par substance active (code ATC de niveau 5) et par année : nombre de consommants, montant remboursé,
base de remboursement, nombre de boîtes ; et la même chose par tranche d'âge et sexe."""
from __future__ import annotations

import io
import json
import re
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
BASE = "https://open-data-assurance-maladie.ameli.fr/medicaments/"
ANNEES = range(2018, 2026)
FICHIERS = {"atc5": "NB_{a}_atc5.CSV.gz", "atc5_age_sexe": "NB_{a}_atc5_age_sexe.CSV.gz", "atc2": "NB_{a}_atc2.CSV.gz"}
NIVEAU = {"atc5": "ATC5", "atc5_age_sexe": "ATC5", "atc2": "ATC2"}


def obtenir(url: str) -> requests.Response:
    for essai in range(5):
        try:
            r = requests.get(url, timeout=120)
            r.raise_for_status()
            return r
        except requests.RequestException:
            if essai == 4:
                raise
            time.sleep(5 * (essai + 1))
    raise RuntimeError(url)


def liens(annee: int, niveau: str) -> dict[str, str]:
    """La page de téléchargement d'une année liste ses fichiers derrière des liens à jeton."""
    page = obtenir(f"{BASE}download2.php?Dir_Rep={annee}_{niveau}").text
    out = {}
    for l in re.findall(r'download_file\.php\?[^"\']+', page):
        l = l.replace("&amp;", "&")
        out[l.rsplit("/", 1)[-1]] = BASE + l
    return out


def lire_csv(contenu: bytes) -> pd.DataFrame:
    """CSV au format français : point-virgule, virgule décimale, point des milliers, encodage Latin-1."""
    df = pd.read_csv(io.BytesIO(contenu), sep=";", encoding="latin-1", compression="infer",
                     dtype=str)
    for c in df.columns:
        if c.strip().lower() in ("nbc", "rem", "bse", "boites", "age", "sexe"):
            df[c] = pd.to_numeric(df[c].str.replace(".", "", regex=False).str.replace(",", ".", regex=False), errors="coerce")
    noms = {"atc5": "ATC5", "atc2": "ATC2", "cip13": "CIP13", "rem": "REM", "bse": "BSE", "boites": "BOITES"}
    df.columns = [noms.get(c.strip().lower(), c.strip().lower()) for c in df.columns]      # les en-têtes changent de casse selon les années
    return df


def main() -> None:
    DATA.mkdir(exist_ok=True)
    tables, absents = {k: [] for k in FICHIERS}, []
    for a in ANNEES:
        dispo = {}
        for niveau in ("ATC5", "ATC2"):
            try:
                dispo.update(liens(a, niveau))
            except requests.RequestException:
                pass
        for cle, motif in FICHIERS.items():
            nom = motif.format(a=a)
            url = next((u for n, u in dispo.items() if n.lower() == nom.lower()), None)
            if url is None:
                absents.append(nom)
                continue
            contenu = obtenir(url).content
            df = lire_csv(contenu if not contenu[:2] == b"\x1f\x8b" else __import__("gzip").decompress(contenu))
            tables[cle].append(df.assign(annee=a))
    if not tables["atc5"]:
        raise SystemExit("Aucune année disponible")
    for cle, morceaux in tables.items():
        if morceaux:
            pd.concat(morceaux, ignore_index=True).to_parquet(DATA / f"{cle}.parquet", index=False)
    resume = {"annees": sorted({int(d.annee.iloc[0]) for d in tables["atc5"]}), "absents": absents,
              "lignes": {k: int(sum(len(d) for d in v)) for k, v in tables.items()}}
    (DATA / "sources.json").write_text(json.dumps(resume, indent=1))
    print(resume)


if __name__ == "__main__":
    main()
