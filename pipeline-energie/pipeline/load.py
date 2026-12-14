"""Chargement : copie la zone d'atterrissage dans l'entrepôt (schéma raw), de façon idempotente.

Le chargement remplace les jours déjà présents (DELETE puis INSERT dans une transaction) : on peut
rejouer une période sans créer de doublons. L'entrepôt local est DuckDB ; la cible de production
est BigQuery (voir dbt/profiles.yml).

Usage : python -m pipeline.load
"""
from __future__ import annotations

from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
LANDING = ROOT / "data" / "landing" / "eco2mix"
LANDING_TEMP = ROOT / "data" / "landing" / "temperature"
ENTREPOT = ROOT / "data" / "entrepot.duckdb"


def charger_temperatures(landing: Path = LANDING_TEMP, entrepot: Path = ENTREPOT) -> int:
    """Même principe que l'éCO2mix : les jours rechargés remplacent les anciens."""
    fichiers = sorted(landing.glob("date=*/temperature.csv"))
    if not fichiers:
        return 0
    con = duckdb.connect(str(entrepot))
    con.execute("CREATE SCHEMA IF NOT EXISTS raw")
    motif = str(landing / "date=*" / "temperature.csv")
    con.execute("BEGIN")
    con.execute("""CREATE TABLE IF NOT EXISTS raw.temperature (date_obs DATE, code_insee_departement VARCHAR,
                   tmin DOUBLE, tmax DOUBLE, tmoy DOUBLE, jour_partition DATE, charge_le TIMESTAMP)""")
    con.execute(f"""
        CREATE TEMP TABLE nouvelles AS
        SELECT CAST(date_obs AS DATE) AS date_obs, CAST(code_insee_departement AS VARCHAR) AS code_insee_departement,
               tmin, tmax, tmoy, CAST(date AS DATE) AS jour_partition, now() AS charge_le
        FROM read_csv('{motif}', hive_partitioning = true, union_by_name = true,
                      types = {{'code_insee_departement': 'VARCHAR'}})""")
    con.execute("DELETE FROM raw.temperature WHERE jour_partition IN (SELECT DISTINCT jour_partition FROM nouvelles)")
    con.execute("INSERT INTO raw.temperature BY NAME SELECT * FROM nouvelles")
    con.execute("COMMIT")
    n = con.execute("SELECT COUNT(*) FROM raw.temperature").fetchone()[0]
    con.close()
    return n


def charger(landing: Path = LANDING, entrepot: Path = ENTREPOT) -> int:
    entrepot.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(entrepot))
    con.execute("CREATE SCHEMA IF NOT EXISTS raw")
    fichiers = sorted(landing.glob("date=*/eco2mix.csv"))
    if not fichiers:
        raise SystemExit(f"Aucun fichier dans {landing}")
    motif = str(landing / "date=*" / "eco2mix.csv")
    con.execute("BEGIN")
    con.execute(f"""
        CREATE TABLE IF NOT EXISTS raw.eco2mix AS
        SELECT *, CAST(NULL AS DATE) AS jour_partition, CAST(NULL AS TIMESTAMP) AS charge_le
        FROM read_csv_auto('{fichiers[0]}') LIMIT 0""")
    con.execute(f"""
        CREATE TEMP TABLE nouveaux AS
        SELECT * EXCLUDE (date), CAST(date AS DATE) AS jour_partition, now() AS charge_le
        FROM read_csv_auto('{motif}', hive_partitioning = true, union_by_name = true)""")
    con.execute("DELETE FROM raw.eco2mix WHERE jour_partition IN (SELECT DISTINCT jour_partition FROM nouveaux)")
    con.execute("INSERT INTO raw.eco2mix BY NAME SELECT * FROM nouveaux")
    con.execute("COMMIT")
    n = con.execute("SELECT COUNT(*) FROM raw.eco2mix").fetchone()[0]
    con.close()
    return n


if __name__ == "__main__":
    print(f"raw.eco2mix : {charger():,} lignes")
    print(f"raw.temperature : {charger_temperatures():,} lignes")
