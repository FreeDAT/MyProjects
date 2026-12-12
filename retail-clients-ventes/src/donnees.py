"""Données : programme de fidélité de X5 Retail Group (concours RetailHero, copie de scikit-uplift).

45,8 millions de lignes de tickets de 400 162 porteurs de carte, du 21 novembre 2018 au 18 mars 2019, dans 13 882
magasins ; référentiel des clients (âge, genre, date de la carte). Montants en roubles. Les lignes sont chargées
dans DuckDB et transformées en entrepôt en étoile (sql/entrepot.sql), contrôlé par sql/controles.sql.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import duckdb
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA, SQL = ROOT / "data", ROOT / "sql"
SOURCE = "https://github.com/maks-sh/scikit-uplift-data/releases/download/x5-v1/{}"
FICHIERS = {"clients.csv.gz": 7_000_000, "purchases.csv.gz": 600_000_000}


def telecharger(nom: str, taille_min: int) -> Path:
    DATA.mkdir(exist_ok=True)
    chemin = DATA / nom
    if chemin.exists() and chemin.stat().st_size > taille_min:
        return chemin
    for essai in range(4):
        try:
            with requests.get(SOURCE.format(nom), stream=True, timeout=300) as r:
                r.raise_for_status()
                with open(chemin, "wb") as f:
                    for bloc in r.iter_content(1 << 22):
                        f.write(bloc)
            if chemin.stat().st_size > taille_min:
                return chemin
        except requests.RequestException:
            time.sleep(15 * (essai + 1))
    raise SystemExit(f"Téléchargement impossible : {nom}")


def requetes(texte: str) -> list[tuple[str, str]]:
    b = re.split(r"^-- name: (.+)$", texte, flags=re.M)[1:]
    return [(b[i].strip(), b[i + 1].strip().rstrip(";")) for i in range(0, len(b), 2)]


def construire(con: duckdb.DuckDBPyConnection) -> list[dict]:
    con.execute((SQL / "entrepot.sql").read_text())
    return [{"controle": n, "anomalies": int(con.execute(q).fetchone()[0])} for n, q in requetes((SQL / "controles.sql").read_text())]


def main() -> None:
    clients, lignes = (telecharger(n, t) for n, t in FICHIERS.items())
    con = duckdb.connect()
    con.execute("SET enable_progress_bar = false")
    con.execute(f"CREATE TABLE raw_clients AS SELECT * FROM read_csv('{clients}', header = true)")
    con.execute(f"CREATE TABLE raw_lignes AS SELECT * FROM read_csv('{lignes}', header = true)")
    controles = construire(con)
    for table in ("dim_client", "fait_transactions", "dim_magasin", "fait_ventes_jour"):
        con.execute(f"COPY {table} TO '{DATA / (table + '.parquet')}' (FORMAT parquet, COMPRESSION zstd)")
    volumes = {"lignes": int(con.execute("SELECT COUNT(*) FROM raw_lignes").fetchone()[0]),
               "produits": int(con.execute("SELECT COUNT(DISTINCT product_id) FROM raw_lignes").fetchone()[0]),
               "transactions": int(con.execute("SELECT COUNT(*) FROM fait_transactions").fetchone()[0]),
               "clients": int(con.execute("SELECT COUNT(*) FROM dim_client").fetchone()[0]),
               "magasins": int(con.execute("SELECT COUNT(*) FROM dim_magasin").fetchone()[0])}
    bloquants = [c for c in controles if c["anomalies"] and c["controle"] in
                 ("lignes sans client, ticket, magasin ou date", "tickets gardés avec plusieurs montants totaux", "clients des tickets absents du référentiel")]
    if bloquants:
        raise SystemExit(f"Contrôles en échec : {bloquants}")
    (DATA / "qualite.json").write_text(json.dumps({"volumes": volumes, "controles": controles}, ensure_ascii=False, indent=1))
    print(json.dumps({"volumes": volumes, "controles": controles}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
