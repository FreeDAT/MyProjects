"""Chargement des extractions dans SQL Server : staging, qualification, entrepôt, puis rejeu d'idempotence.

Le fichier normalisé est copié dans le conteneur SQL Server (docker cp) et chargé par BULK INSERT.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from pipeline import db
from pipeline.extraire import BULK, DEPARTEMENT

RACINE = Path(__file__).resolve().parents[1]
SCRIPTS = sorted((RACINE / "sql").glob("*.sql"))


def preparer_base() -> None:
    maitre = db.connecter("master")
    with maitre.cursor() as cur:
        cur.execute(f"IF DB_ID('{db.BASE}') IS NULL CREATE DATABASE [{db.BASE}]")
    maitre.close()
    conn = db.connecter()
    for script in SCRIPTS:
        print("script", script.name, flush=True)
        db.executer_script(conn, script)
    conn.close()


def chemin_serveur(fichier: Path) -> str:
    """Rend le fichier lisible par le serveur : copie dans le conteneur, ou chemin partagé."""
    conteneur = os.environ.get("MSSQL_CONTAINER")
    if conteneur:
        cible = f"/tmp/{fichier.name}"
        subprocess.run(["docker", "cp", str(fichier), f"{conteneur}:{cible}"], check=True)
        return cible
    return os.environ.get("MSSQL_BULK_DIR", str(fichier.parent)).rstrip("/") + "/" + fichier.name


def charger_millesime(conn, millesime: str) -> dict:
    fichier = BULK / f"rpls_{DEPARTEMENT}_{millesime}.tsv"
    chemin = chemin_serveur(fichier)
    with conn.cursor() as cur:
        cur.execute("TRUNCATE TABLE stg.rpls_extraction")
        cur.execute(
            f"BULK INSERT stg.rpls_extraction FROM '{chemin}' WITH (DATAFILETYPE = 'widechar', "
            "FIELDTERMINATOR = '\\t', ROWTERMINATOR = '\\r\\n', FIRSTROW = 2, TABLOCK)"
        )
        cur.execute("EXEC qual.usp_qualifier")
    journal = db.requete(conn, "EXEC dw.usp_charger_millesime")[0]
    journal["execute_le"] = str(journal["execute_le"])
    print(millesime, journal, flush=True)
    return journal


def diagnostiquer(conn) -> dict:
    """Valeurs observées des codes de la dernière extraction, pour documenter le référentiel."""
    sortie = {}
    for col in ("dpeenergie", "qpv_code", "conv", "typeconst_code", "origine", "pmr_code", "qualite_xy", "epsg"):
        sortie[col] = db.requete(conn, f"SELECT TOP (15) {col} AS valeur, COUNT(*) AS n FROM stg.rpls_extraction "
                                       f"GROUP BY {col} ORDER BY COUNT(*) DESC")
    sortie["financements"] = db.requete(conn, "SELECT code, libelle, famille FROM dw.dim_financement ORDER BY code")
    return sortie


def main() -> None:
    extraction = json.loads((RACINE / "data" / "extraction.json").read_text(encoding="utf-8"))
    millesimes = sorted(extraction)
    preparer_base()
    conn = db.connecter()
    journal = [charger_millesime(conn, m) for m in millesimes]
    # Rejeu du dernier millésime : un chargement idempotent n'insère, ne modifie ni ne supprime rien.
    rejeu = charger_millesime(conn, millesimes[-1])
    diagnostic = diagnostiquer(conn)
    conn.close()
    (RACINE / "data" / "chargement.json").write_text(
        json.dumps({"journal": journal, "rejeu": rejeu, "diagnostic": diagnostic}, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")
    print(json.dumps(diagnostic, ensure_ascii=False, default=str)[:6000])


if __name__ == "__main__":
    main()
