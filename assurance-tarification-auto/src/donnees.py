"""Données : portefeuille d'assurance automobile d'un assureur français (freMTPL2, CASdatasets).

677 991 contrats de responsabilité civile automobile observés sur un an au plus, et leurs 26 444 sinistres chiffrés.
Les fichiers R du paquet CASdatasets sont lus tels quels, chargés dans DuckDB, transformés par sql/modeles.sql
et contrôlés par sql/controles.sql avant toute modélisation.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import duckdb
import pandas as pd
import pyreadr
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SQL = ROOT / "sql"
SOURCE = "https://raw.githubusercontent.com/dutangc/CASdatasets/master/data/{}.rda"
FICHIERS = ("freMTPL2freq", "freMTPL2sev")
SEUIL_GRAVE = 50_000          # € : au-delà, la part du sinistre est mutualisée entre tous les assurés


def telecharger(nom: str) -> Path:
    DATA.mkdir(exist_ok=True)
    chemin = DATA / f"{nom}.rda"
    if chemin.exists() and chemin.stat().st_size > 100_000:
        return chemin
    for essai in range(5):
        try:
            r = requests.get(SOURCE.format(nom), timeout=120)
            r.raise_for_status()
            chemin.write_bytes(r.content)
            return chemin
        except requests.RequestException:
            if essai == 4:
                raise
            time.sleep(10 * (essai + 1))
    return chemin


def lire_r(nom: str) -> pd.DataFrame:
    return next(iter(pyreadr.read_r(telecharger(nom)).values())).reset_index(drop=True)


def requetes_controle(texte: str) -> list[tuple[str, str]]:
    """Découpe sql/controles.sql en (nom, requête)."""
    blocs = re.split(r"^-- name: (.+)$", texte, flags=re.M)[1:]
    return [(blocs[i].strip(), blocs[i + 1].strip().rstrip(";")) for i in range(0, len(blocs), 2)]


def construire(contrats: pd.DataFrame, sinistres: pd.DataFrame, seuil: float = SEUIL_GRAVE) -> tuple[pd.DataFrame, list[dict]]:
    """Charge les tables brutes dans DuckDB, applique les modèles SQL et les contrôles."""
    con = duckdb.connect()
    con.register("raw_contrats_df", contrats)
    con.register("raw_sinistres_df", sinistres)
    con.execute("CREATE TABLE raw_contrats AS SELECT * FROM raw_contrats_df")
    con.execute("CREATE TABLE raw_sinistres AS SELECT * FROM raw_sinistres_df")
    con.execute((SQL / "modeles.sql").read_text().replace("{seuil}", str(float(seuil))))
    controles = [{"controle": nom, "anomalies": int(con.execute(q).fetchone()[0])}
                 for nom, q in requetes_controle((SQL / "controles.sql").read_text())]
    mart = con.execute("SELECT * FROM mart_contrats ORDER BY id_contrat").df()
    con.close()
    return mart, controles


def main() -> None:
    contrats, sinistres = lire_r(FICHIERS[0]), lire_r(FICHIERS[1])
    mart, controles = construire(contrats, sinistres)
    bloquants = [c for c in controles if c["anomalies"] and c["controle"] != "nombre de sinistres déclaré = sinistres chiffrés"]
    if bloquants:
        raise SystemExit(f"Contrôles de qualité en échec : {bloquants}")
    mart.to_parquet(DATA / "contrats.parquet", index=False)
    resume = {"contrats": int(len(mart)), "sinistres": int(len(sinistres)), "exposition_annees": float(mart.exposition.sum()),
              "seuil_ecretement": SEUIL_GRAVE, "sinistres_ecretes": int((sinistres.ClaimAmount > SEUIL_GRAVE).sum()),
              "part_cout_ecrete": float(1 - mart.cout_ecrete.sum() / mart.cout_brut.sum()), "controles": controles}
    (DATA / "qualite.json").write_text(json.dumps(resume, ensure_ascii=False, indent=1))
    print(json.dumps(resume, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
