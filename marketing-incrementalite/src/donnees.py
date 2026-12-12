"""Données : test d'incrémentalité publicitaire de Criteo (Criteo Uplift Prediction Dataset, v2.1).

13,98 millions d'internautes répartis au hasard entre un groupe exposé à la publicité (85 %) et un groupe témoin
privé de publicité (15 %). Pour chacun : 12 variables anonymisées mesurées avant le test, le groupe, l'exposition
effective à une annonce, la visite du site de l'annonceur et l'achat (conversion).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import duckdb
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SOURCES = ["https://github.com/maks-sh/scikit-uplift-data/releases/download/criteo-v1/criteo.csv.gz",   # copie de scikit-uplift
           "http://go.criteo.net/criteo-research-uplift-v2.1.csv.gz"]                                 # source Criteo
VARIABLES = [f"f{i}" for i in range(12)]


def telecharger() -> Path:
    DATA.mkdir(exist_ok=True)
    csv = DATA / "criteo.csv.gz"
    if csv.exists() and csv.stat().st_size > 300_000_000:
        return csv
    for url in SOURCES:
        for essai in range(3):
            try:
                with requests.get(url, stream=True, timeout=300) as r:
                    r.raise_for_status()
                    with open(csv, "wb") as f:
                        for bloc in r.iter_content(1 << 22):
                            f.write(bloc)
                if csv.stat().st_size > 300_000_000:
                    return csv
            except requests.RequestException:
                time.sleep(15 * (essai + 1))
    raise SystemExit("Téléchargement impossible")


CONTROLES = {
    "lignes": "SELECT COUNT(*) FROM t",
    "groupe binaire": "SELECT COUNT(*) FROM t WHERE treatment NOT IN (0, 1)",
    "visite, achat, exposition binaires": "SELECT COUNT(*) FROM t WHERE visit NOT IN (0, 1) OR conversion NOT IN (0, 1) OR exposure NOT IN (0, 1)",
    "aucun témoin exposé": "SELECT COUNT(*) FROM t WHERE treatment = 0 AND exposure = 1",
    "achat sans visite": "SELECT COUNT(*) FROM t WHERE conversion = 1 AND visit = 0",
    "variables manquantes": "SELECT COUNT(*) FROM t WHERE " + " OR ".join(f"{v} IS NULL" for v in VARIABLES),
}


def preparer(source: str, cible: Path) -> dict:
    con = duckdb.connect()
    con.execute("SET enable_progress_bar = false")
    cols = ", ".join(f"CAST({v} AS FLOAT) AS {v}" for v in VARIABLES)
    con.execute(f"CREATE TABLE t AS SELECT {cols}, CAST(treatment AS TINYINT) AS treatment, CAST(conversion AS TINYINT) AS conversion, "
                f"CAST(visit AS TINYINT) AS visit, CAST(exposure AS TINYINT) AS exposure FROM read_csv('{source}', header = true)")
    controles = {k: int(con.execute(q).fetchone()[0]) for k, q in CONTROLES.items()}
    con.execute(f"COPY t TO '{cible}' (FORMAT parquet, COMPRESSION zstd)")
    con.close()
    return controles


def main() -> None:
    cible = DATA / "criteo.parquet"
    if not cible.exists():
        controles = preparer(str(telecharger()), cible)
    else:
        con = duckdb.connect()
        con.execute("SET enable_progress_bar = false")
        con.execute(f"CREATE VIEW t AS SELECT * FROM '{cible}'")
        controles = {k: int(con.execute(q).fetchone()[0]) for k, q in CONTROLES.items()}
    bloquants = {k: v for k, v in controles.items() if k not in ("lignes", "achat sans visite") and v}
    if bloquants or controles["lignes"] < 13_000_000:
        raise SystemExit(f"Contrôles en échec : {controles}")
    (DATA / "controles.json").write_text(json.dumps(controles, ensure_ascii=False, indent=1))
    print(controles)


if __name__ == "__main__":
    main()
