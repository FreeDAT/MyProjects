"""Données : 284 807 paiements par carte de porteurs européens sur deux jours de septembre 2013, dont 492 fraudes
(jeu « Credit Card Fraud Detection » du groupe Machine Learning de l'ULB et de Worldline).

Les variables V1 à V28 sont les composantes principales de variables confidentielles ; Time est le nombre de secondes
écoulées depuis la première transaction, Amount le montant en euros, Class vaut 1 pour une fraude.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import duckdb
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SOURCES = ["https://storage.googleapis.com/download.tensorflow.org/data/creditcard.csv",      # copie du tutoriel TensorFlow
           "https://www.openml.org/data/get_csv/1673544/phpKo8OWT"]                             # OpenML, jeu 1597
V = [f"V{i}" for i in range(1, 29)]

CONTROLES = {
    "lignes": "SELECT COUNT(*) FROM brut",
    "valeurs manquantes": "SELECT COUNT(*) FROM brut WHERE " + " OR ".join(f"{c} IS NULL" for c in V + ["Time", "Amount", "Class"]),
    "classe binaire": "SELECT COUNT(*) FROM brut WHERE Class NOT IN (0, 1)",
    "montants négatifs": "SELECT COUNT(*) FROM brut WHERE Amount < 0",
    "doublons exacts": "SELECT COUNT(*) - COUNT(DISTINCT (" + ", ".join(V + ["Time", "Amount", "Class"]) + ")) FROM brut",
    "fraudes": "SELECT SUM(Class) FROM brut",
}


def telecharger() -> Path:
    DATA.mkdir(exist_ok=True)
    chemin = DATA / "creditcard.csv"
    if chemin.exists() and chemin.stat().st_size > 100_000_000:
        return chemin
    for url in SOURCES:
        for essai in range(3):
            try:
                r = requests.get(url, timeout=300)
                r.raise_for_status()
                chemin.write_bytes(r.content)
                if chemin.stat().st_size > 100_000_000:
                    return chemin
            except requests.RequestException:
                time.sleep(10 * (essai + 1))
    raise SystemExit("Téléchargement impossible")


def preparer(source: Path, cible: Path) -> dict:
    con = duckdb.connect()
    con.execute("SET enable_progress_bar = false")
    con.execute(f"CREATE TABLE brut AS SELECT * FROM read_csv('{source}', header = true)")
    con.execute("UPDATE brut SET Class = CAST(REPLACE(CAST(Class AS VARCHAR), '''', '') AS INTEGER)") if \
        con.execute("SELECT typeof(Class) FROM brut LIMIT 1").fetchone()[0] == "VARCHAR" else None
    controles = {k: int(con.execute(q).fetchone()[0]) for k, q in CONTROLES.items()}
    # doublons exacts retirés ; transactions numérotées dans l'ordre du temps
    con.execute(f"""COPY (SELECT ROW_NUMBER() OVER (ORDER BY Time, Amount) - 1 AS id, *
                          FROM (SELECT DISTINCT * FROM brut) ORDER BY Time, Amount) TO '{cible}' (FORMAT parquet)""")
    controles["lignes_gardees"] = int(con.execute(f"SELECT COUNT(*) FROM '{cible}'").fetchone()[0])
    controles["fraudes_gardees"] = int(con.execute(f"SELECT SUM(Class) FROM '{cible}'").fetchone()[0])
    con.close()
    return controles


def main() -> None:
    controles = preparer(telecharger(), DATA / "transactions.parquet")
    if controles["valeurs manquantes"] or controles["classe binaire"] or controles["montants négatifs"]:
        raise SystemExit(f"Contrôles en échec : {controles}")
    (DATA / "controles.json").write_text(json.dumps(controles, ensure_ascii=False, indent=1))
    print(controles)


if __name__ == "__main__":
    main()
